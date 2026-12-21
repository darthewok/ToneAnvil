"""Unified LLM client (Ollama, LM Studio, OpenAI, Gemini, Anthropic) + ABC adaptation."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

import httpx

from app.db import AppSettings, AudioAsset, default_style_bible, slugify
from app.services.gdd_parser import (
    GDDParseError,
    LOOP_CATEGORIES,
    apply_creative_direction_to_result,
    clean_audio_prompt,
    extract_audio_section,
    extract_overview_section,
    normalize_category,
    parse_gdd_heuristic,
)


class LLMClientError(Exception):
    """Raised when an LLM request fails."""


def _format_exc(exc: Exception) -> str:
    msg = str(exc).strip()
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    # Defense-in-depth: remove reasoning/thinking blocks emitted by Qwen3 / DeepSeek-R1 etc.
    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.I).strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if m:
        text = m.group(1).strip()
    # Find outermost JSON object
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    # Repair trailing commas before } or ]
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return text


def _focus_gdd_for_llm(text: str, max_chars: int = 24000) -> str:
    """For long GDDs, extract Overview + FULL Audio section (+ Technical if room) so no manifest rows are truncated."""
    if len(text) <= max_chars:
        return text

    overview = extract_overview_section(text)[:3000]
    audio = extract_audio_section(text)
    tech_m = re.search(r"^(#{1,3})\s+.*(?:Technical|Implementation).*$", text, re.I | re.M)
    tech = ""
    if tech_m:
        lvl = len(tech_m.group(1))
        nxt = re.search(rf"^#{{1,{lvl}}}\s+", text[tech_m.end() :], re.M)
        end_idx = tech_m.end() + nxt.start() if nxt else len(text)
        tech = text[tech_m.start() : end_idx].strip()[:2000]

    if audio:
        parts: list[str] = []
        if overview:
            parts.append(overview)
        max_audio = max(max_chars - len(overview) - 100, max_chars - 2500)
        parts.append(audio[:max_audio] if len(audio) > max_audio else audio)
        joined = "\n\n---\n\n".join(parts)
        if tech and len(joined) + len(tech) + 7 <= max_chars:
            joined = f"{joined}\n\n---\n\n{tech}"
        return joined

    return text[: max_chars // 2] + "\n...\n" + text[-(max_chars // 2) :]


def is_llm_configured(settings: AppSettings) -> bool:
    provider = (settings.llm_provider or "none").lower()
    if provider == "none":
        return False
    if provider in ("ollama", "lmstudio"):
        return bool(settings.llm_base_url and settings.llm_model)
    return bool(settings.llm_api_key and settings.llm_model)


async def chat_completion(
    settings: AppSettings,
    *,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    timeout: float = 300.0,
    json_mode: bool = False,
    max_tokens: int = 4096,
) -> str:
    """Send a chat completion request to the configured provider."""
    provider = (settings.llm_provider or "none").lower()
    if provider == "none":
        raise LLMClientError("No LLM provider is configured in Settings.")

    http_timeout = httpx.Timeout(connect=10.0, read=timeout, write=30.0, pool=10.0)
    async with httpx.AsyncClient(timeout=http_timeout) as client:
        if provider == "ollama":
            root = _strip_v1_root(settings.llm_base_url or "", "http://localhost:11434")
            payload: dict[str, Any] = {
                "model": settings.llm_model,
                "stream": False,
                "think": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "options": {
                    "temperature": temperature,
                    "num_ctx": 16384,
                    "num_predict": max_tokens,
                },
            }
            if json_mode:
                payload["format"] = "json"
            resp = await client.post(f"{root}/api/chat", json=payload)
            # Older Ollama versions may reject the `think` parameter with 400 - retry without it
            if resp.status_code == 400 and "think" in resp.text.lower():
                payload.pop("think", None)
                resp = await client.post(f"{root}/api/chat", json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"ollama HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            try:
                content = data["message"]["content"]
                if not content and data["message"].get("thinking"):
                    content = data["message"]["thinking"]
                return str(content or "")
            except (KeyError, TypeError) as exc:
                raise LLMClientError(f"Unexpected ollama response: {data}") from exc

        if provider in ("lmstudio", "openai"):
            base_url = (settings.llm_base_url or "").rstrip("/")
            if provider == "openai" and not base_url:
                base_url = "https://api.openai.com/v1"
            elif provider == "lmstudio" and not base_url:
                base_url = "http://localhost:1234/v1"

            headers = {"Content-Type": "application/json"}
            if settings.llm_api_key:
                headers["Authorization"] = f"Bearer {settings.llm_api_key}"
            elif provider == "lmstudio":
                headers["Authorization"] = "Bearer local"

            payload = {
                "model": settings.llm_model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if json_mode and provider == "openai":
                payload["response_format"] = {"type": "json_object"}
            resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"{provider} HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            try:
                return str(data["choices"][0]["message"]["content"] or "")
            except (KeyError, IndexError) as exc:
                raise LLMClientError(f"Unexpected {provider} response: {data}") from exc

        if provider == "gemini":
            if not settings.llm_api_key:
                raise LLMClientError("Gemini API key is required.")
            model = settings.llm_model or "gemini-2.5-flash"
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={settings.llm_api_key}"
            )
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {"temperature": temperature},
            }
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            try:
                return data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError) as exc:
                raise LLMClientError(f"Unexpected Gemini response: {data}") from exc

        if provider == "anthropic":
            if not settings.llm_api_key:
                raise LLMClientError("Anthropic API key is required.")
            model = settings.llm_model or "claude-3-5-sonnet-latest"
            headers = {
                "x-api-key": settings.llm_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            payload = {
                "model": model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            }
            resp = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"Anthropic HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            try:
                return data["content"][0]["text"]
            except (KeyError, IndexError) as exc:
                raise LLMClientError(f"Unexpected Anthropic response: {data}") from exc

        raise LLMClientError(f"Unsupported LLM provider: {provider}")


async def test_llm_connection(settings: AppSettings) -> dict[str, Any]:
    """Ping the configured LLM provider and return latency + status."""
    t0 = time.perf_counter()
    try:
        reply = await chat_completion(
            settings,
            system_prompt="You are a connection health probe. Reply with 'OK'.",
            user_prompt="Reply with exactly OK.",
            temperature=0.0,
            timeout=20.0,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": True,
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "latency_ms": ms,
            "reply": (reply or "").strip()[:120],
            "error": None,
        }
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": False,
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "latency_ms": ms,
            "reply": None,
            "error": _format_exc(exc),
        }


def _strip_v1_root(base_url: str, default_root: str) -> str:
    url = (base_url or default_root).strip().rstrip("/")
    if url.lower().endswith("/v1"):
        url = url[:-3].rstrip("/")
    return url or default_root


async def detect_local_llm_models(
    provider: str,
    base_url: Optional[str] = None,
    timeout: float = 8.0,
) -> dict[str, Any]:
    """Auto-detect installed/loaded models from Ollama or LM Studio (or OpenAI-compatible)."""
    prov = (provider or "ollama").lower()
    default_url = (
        "http://localhost:11434/v1"
        if prov == "ollama"
        else "http://localhost:1234/v1"
    )
    eff_base = (base_url or default_url).strip().rstrip("/")
    root = _strip_v1_root(eff_base, "http://localhost:11434" if prov == "ollama" else "http://localhost:1234")

    models: list[dict[str, Any]] = []
    loaded_models: list[str] = []

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if prov == "ollama":
                # 1. Check currently loaded VRAM models via /api/ps
                loaded_set: set[str] = set()
                try:
                    ps_resp = await client.get(f"{root}/api/ps")
                    if ps_resp.status_code == 200:
                        for item in ps_resp.json().get("models", []):
                            mname = item.get("name") or item.get("model")
                            if mname:
                                loaded_set.add(str(mname))
                except Exception:
                    pass

                # 2. List all installed models via /api/tags, fallback to /v1/models
                tags_resp = await client.get(f"{root}/api/tags")
                if tags_resp.status_code == 200:
                    for item in tags_resp.json().get("models", []):
                        mname = str(item.get("name") or item.get("model") or "")
                        if not mname:
                            continue
                        is_loaded = mname in loaded_set
                        models.append(
                            {
                                "id": mname,
                                "name": mname,
                                "size_bytes": item.get("size"),
                                "loaded": is_loaded,
                            }
                        )
                    loaded_models = sorted(loaded_set)
                else:
                    v1_resp = await client.get(f"{eff_base}/models")
                    v1_resp.raise_for_status()
                    for item in v1_resp.json().get("data", []):
                        mid = str(item.get("id") or "")
                        if mid:
                            models.append(
                                {
                                    "id": mid,
                                    "name": mid,
                                    "size_bytes": None,
                                    "loaded": mid in loaded_set,
                                }
                            )
                    loaded_models = sorted(loaded_set)
            else:
                # LM Studio / OpenAI-compatible
                loaded_set = set()
                # Try LM Studio v0 API first for loaded state metadata
                v0_ok = False
                if prov == "lmstudio":
                    try:
                        v0_resp = await client.get(f"{root}/api/v0/models")
                        if v0_resp.status_code == 200:
                            data = v0_resp.json()
                            items = data.get("data", data) if isinstance(data, dict) else data
                            if isinstance(items, list):
                                for item in items:
                                    mid = str(item.get("id") or "")
                                    if not mid:
                                        continue
                                    is_loaded = str(item.get("state", "")).lower() == "loaded"
                                    if is_loaded:
                                        loaded_set.add(mid)
                                    models.append(
                                        {
                                            "id": mid,
                                            "name": mid,
                                            "size_bytes": item.get("size_bytes") or item.get("size"),
                                            "loaded": is_loaded,
                                        }
                                    )
                                v0_ok = True
                    except Exception:
                        pass

                if not v0_ok:
                    v1_resp = await client.get(f"{eff_base}/models")
                    v1_resp.raise_for_status()
                    for item in v1_resp.json().get("data", []):
                        mid = str(item.get("id") or "")
                        if mid:
                            models.append(
                                {
                                    "id": mid,
                                    "name": mid,
                                    "size_bytes": None,
                                    "loaded": False,
                                }
                            )
                loaded_models = sorted(loaded_set)

        return {
            "ok": True,
            "provider": prov,
            "models": models,
            "loaded_models": loaded_models,
            "error": None,
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": prov,
            "models": [],
            "loaded_models": [],
            "error": str(exc),
        }


async def unload_local_llm(
    provider: str,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Stop / unload local LLM models from VRAM to free GPU memory for audio engines."""
    prov = (provider or "ollama").lower()
    default_root = "http://localhost:11434" if prov == "ollama" else "http://localhost:1234"
    root = _strip_v1_root(base_url or default_root, default_root)

    if prov == "ollama":
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                targets: list[str] = []
                if model and model.strip():
                    targets = [model.strip()]
                else:
                    ps_resp = await client.get(f"{root}/api/ps")
                    if ps_resp.status_code == 200:
                        for item in ps_resp.json().get("models", []):
                            mname = item.get("name") or item.get("model")
                            if mname:
                                targets.append(str(mname))

                if not targets:
                    return {
                        "ok": True,
                        "unloaded": [],
                        "message": "No Ollama models were loaded in VRAM.",
                        "error": None,
                    }

                unloaded: list[str] = []
                for mname in targets:
                    r = await client.post(
                        f"{root}/api/generate",
                        json={"model": mname, "prompt": "", "keep_alive": 0},
                    )
                    if r.status_code < 400:
                        unloaded.append(mname)

                # Verify remaining loaded models via /api/ps
                remaining: list[str] = []
                try:
                    ps_after = await client.get(f"{root}/api/ps")
                    if ps_after.status_code == 200:
                        remaining = [
                            str(item.get("name") or item.get("model"))
                            for item in ps_after.json().get("models", [])
                            if item.get("name") or item.get("model")
                        ]
                except Exception:
                    pass

                msg = (
                    f"Unloaded {len(unloaded)} model(s) from Ollama VRAM."
                    if not remaining
                    else f"Requested unload for {len(unloaded)} model(s); still loaded: {', '.join(remaining)}."
                )
                return {
                    "ok": True,
                    "unloaded": unloaded,
                    "message": msg,
                    "error": None,
                }
        except Exception as exc:
            return {
                "ok": False,
                "unloaded": [],
                "message": "Failed to unload Ollama model(s).",
                "error": str(exc),
            }

    if prov == "lmstudio":
        # 1. Try LM Studio HTTP unload endpoint
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                payload = {"instance_id": model.strip()} if model and model.strip() else {}
                resp = await client.post(f"{root}/api/v1/models/unload", json=payload)
                if resp.status_code < 400:
                    return {
                        "ok": True,
                        "unloaded": [model.strip()] if model and model.strip() else ["all"],
                        "message": "Unloaded LM Studio model(s) via API; VRAM freed.",
                        "error": None,
                    }
        except Exception:
            pass

        # 2. Fallback to `lms unload` CLI if installed
        lms_bin = shutil.which("lms")
        if lms_bin:
            cmd = [lms_bin, "unload", model.strip()] if model and model.strip() else [lms_bin, "unload", "--all"]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
                if proc.returncode == 0:
                    return {
                        "ok": True,
                        "unloaded": [model.strip()] if model and model.strip() else ["all"],
                        "message": "Unloaded LM Studio model(s) via lms CLI; VRAM freed.",
                        "error": None,
                    }
                return {
                    "ok": False,
                    "unloaded": [],
                    "message": "lms unload failed.",
                    "error": (proc.stderr or proc.stdout or "").strip() or f"Exit code {proc.returncode}",
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "unloaded": [],
                    "message": "Failed to run lms unload.",
                    "error": str(exc),
                }

        return {
            "ok": False,
            "unloaded": [],
            "message": "LM Studio unload endpoint not reachable and 'lms' CLI not found on PATH.",
            "error": "Could not unload LM Studio model automatically; eject it in LM Studio UI.",
        }

    return {
        "ok": False,
        "unloaded": [],
        "message": f"VRAM unload is only supported for local providers (ollama, lmstudio), not '{prov}'.",
        "error": f"Unsupported provider for VRAM unload: {prov}",
    }


GDD_SYSTEM_PROMPT = """You are an expert Indie Game Audio Director.
Extract an Audio Style Bible and complete Audio Asset Manifest from the Game Design Document (GDD).
Return COMPACT STRICT JSON ONLY (no extra commentary) matching:
{
  "name": "Game Title",
  "theme": "Short theme summary",
  "style_bible": {
    "art_audio_direction": "1-2 sentence musical identity",
    "instrumentation": {"melodic": "...", "harmonic": "...", "power": "...", "texture": "..."},
    "dos": ["..."],
    "donts": ["..."],
    "target_lufs_mobile": -16.0,
    "target_lufs_desktop": -14.0,
    "implementation_notes": ["..."]
  },
  "assets": [
    {
      "name": "Exploration Loop",
      "category": "exploration_loop" | "combat_loop" | "fanfare" | "transition" | "sfx",
      "engine": "ace_flash" | "tangoflux",
      "derivation_mode": "foundation" | "abc_adapted" | "independent",
      "prompt": "Concise 1-sentence vivid musical/foley prompt",
      "duration_sec": 90.0,
      "bpm": 96,
      "keyscale": "D major",
      "is_loop": true,
      "trigger": "Short trigger"
    }
  ]
}
Rules:
- Exactly ONE Exploration / Main Theme loop has derivation_mode="foundation" and engine="ace_flash".
- Exploration loops ("exploration_loop"), combat/boss loops ("combat_loop"), transitions ("transition"), and level-up/victory fanfares ("fanfare") use engine="ace_flash" and derivation_mode="abc_adapted" (except the Foundation).
- UI, Vehicle, Creature, Ambience & Foley SFX use category="sfx", engine="tangoflux", derivation_mode="independent" (omit bpm/keyscale for SFX).
- Extract EVERY row/item from EVERY audio asset table or list (Music, Stingers, Vehicle/Combat SFX, Creature/Character SFX, UI/Gameplay SFX, Ambience). Do NOT omit, merge, or summarize rows, and do NOT create assets for budget or mixing guidelines.
- When the GDD specifies exact Asset IDs (e.g., bgm_menu, engine_loop, SFX_UI_Confirm), preserve those exact IDs in the "name" field.
- Duration guardrails: looping SFX (e.g., engine_loop, tire_screech) MUST use category="sfx", engine="tangoflux", is_loop=true and keep their short specified duration (1.0–5.0s). Preserve explicit music loop durations >= 10s (and convert bar counts using BPM, e.g. 64 bars @ 92 BPM -> 120s). NEVER use incidental fade/crossfade durations (e.g. "fades after 2s") for a music loop.
- ACE Flash music prompts MUST be vivid, genre-specific, and unmistakably anchored to the game's setting and theme (e.g., "Cozy cel-shaded forest ruin exploration with acoustic lute and warm woodwinds...", NEVER generic "Sparse orchestral loop"): name concrete genre/style, carrying instruments, mood/groove, and "instrumental". Strip technical mixing notes (dBFS, LUFS, headroom, fade durations, MB budgets).
- If USER CREATIVE DIRECTION is provided, treat it as a STRICT OVERRIDE over conflicting GDD genres or instruments (replace excluded instruments rather than keeping both).
"""


_ASSET_PREFIXES = ("sfx-", "bgm-", "mus-", "music-", "ped-", "ui-")
_MATCH_STOPWORDS = {"sfx", "bgm", "mus", "music", "ped", "loop", "sound", "audio", "theme", "track", "cue", "the", "and", "for"}


def _strip_asset_prefix(slug: str) -> str:
    for prefix in _ASSET_PREFIXES:
        if slug.startswith(prefix) and len(slug) > len(prefix):
            return slug[len(prefix) :]
    return slug


def _significant_tokens(name_or_slug: str) -> set[str]:
    slug = slugify(name_or_slug)
    return {
        tok
        for tok in slug.split("-")
        if len(tok) >= 3 and tok not in _MATCH_STOPWORDS
    }


def _asset_matches_existing(candidate: dict[str, Any], existing: list[dict[str, Any]]) -> bool:
    """Return True if a deterministically parsed asset is already represented in LLM output."""
    cand_name = str(candidate.get("name") or "")
    cand_slug = slugify(str(candidate.get("slug") or cand_name))
    cand_bare = _strip_asset_prefix(cand_slug)
    cand_tokens = _significant_tokens(cand_slug)
    cand_is_sfx = str(candidate.get("category") or "") == "sfx" or str(candidate.get("engine") or "") == "tangoflux"

    for ex in existing:
        ex_name = str(ex.get("name") or "")
        ex_slug = slugify(str(ex.get("slug") or ex_name))
        if cand_slug and cand_slug == ex_slug:
            return True
        ex_bare = _strip_asset_prefix(ex_slug)
        if cand_bare and cand_bare == ex_bare:
            return True
        ex_is_sfx = str(ex.get("category") or "") == "sfx" or str(ex.get("engine") or "") == "tangoflux"
        if cand_is_sfx != ex_is_sfx:
            continue
        ex_tokens = _significant_tokens(ex_slug)
        if cand_tokens and ex_tokens:
            if cand_tokens.issubset(ex_tokens) or ex_tokens.issubset(cand_tokens):
                return True
    return False


# Set to True to re-enable heuristic fallback and manifest completeness backfill when use_llm=True.
HEURISTIC_GDD_PARSER_ENABLED = False


async def parse_gdd_with_llm_or_fallback(
    text: str,
    settings: AppSettings,
    *,
    filename: Optional[str] = None,
    use_llm: bool = True,
    creative_direction: str = "",
) -> dict[str, Any]:
    """Parse a GDD using the configured LLM (or heuristic only when explicitly requested or enabled)."""
    if not use_llm:
        heuristic = parse_gdd_heuristic(
            text, filename=filename, creative_direction=creative_direction
        )
        return {**heuristic, "mode": "heuristic", "warnings": list(heuristic.get("warnings", []))}

    heuristic: Optional[dict[str, Any]] = None
    if HEURISTIC_GDD_PARSER_ENABLED:
        heuristic = parse_gdd_heuristic(
            text, filename=filename, creative_direction=creative_direction
        )

    if not is_llm_configured(settings):
        if not HEURISTIC_GDD_PARSER_ENABLED or heuristic is None:
            raise GDDParseError(
                "No LLM provider is configured in Settings (heuristic GDD parser is currently disabled)."
            )
        warnings = list(heuristic.get("warnings", []))
        warnings.append("No LLM configured; parsed using ToneAnvil's built-in GDD parser.")
        return {**heuristic, "mode": "heuristic", "warnings": warnings}

    try:
        focused = _focus_gdd_for_llm(text, max_chars=24000)
        cd_block = (
            f"\n\nUSER CREATIVE DIRECTION / THEME GUARDRAILS (highest priority - weave strongly into Style Bible and every asset prompt):\n{creative_direction.strip()}\n"
            if creative_direction and creative_direction.strip()
            else ""
        )
        raw = await chat_completion(
            settings,
            system_prompt=GDD_SYSTEM_PROMPT,
            user_prompt=f"Parse this Game Design Document into JSON:{cd_block}\n\n{focused}",
            temperature=0.1,
            timeout=300.0,
            json_mode=True,
            max_tokens=8192,
        )
        parsed = json.loads(_strip_json_fences(raw))
        if not isinstance(parsed, dict) or not isinstance(parsed.get("assets"), list) or not parsed.get("assets"):
            raise ValueError("LLM response missing non-empty 'assets' list.")

        fallback_title = (
            heuristic["name"]
            if heuristic is not None
            else (
                Path(filename or "Untitled Game")
                .stem.replace("_", " ")
                .replace("-", " ")
                .title()
            )
        )
        fallback_theme = heuristic["theme"] if heuristic is not None else ""
        llm_name = str(parsed.get("name") or fallback_title).strip() or fallback_title
        llm_theme = str(parsed.get("theme") or fallback_theme).strip()

        # Merge Style Bible over heuristic baseline (if enabled) or clean default Style Bible
        merged_bible = (
            dict(heuristic["style_bible"])
            if heuristic is not None
            else default_style_bible(game_title=llm_name, theme=llm_theme)
        )
        if isinstance(parsed.get("style_bible"), dict):
            llm_bible = parsed["style_bible"]
            for k, v in llm_bible.items():
                if v not in (None, "", [], {}):
                    if k == "instrumentation" and isinstance(v, dict):
                        inst = dict(merged_bible.get("instrumentation") or {})
                        inst.update({ik: iv for ik, iv in v.items() if iv})
                        merged_bible["instrumentation"] = inst
                    else:
                        merged_bible[k] = v

        # Normalize & enforce duration/prompt guardrails on LLM output
        normalized_assets: list[dict[str, Any]] = []
        for idx, asset in enumerate(parsed["assets"]):
            if not isinstance(asset, dict):
                continue
            item = dict(asset)
            item.setdefault("order_index", idx)
            item.setdefault("name", f"Asset {idx + 1}")
            item.setdefault("abc_score", "")
            item.setdefault("timesignature", "4")
            cat = normalize_category(
                str(item.get("category") or ""),
                is_loop=bool(item.get("is_loop", False)),
                title=str(item.get("name") or ""),
            )
            item["category"] = cat
            eng = str(item.get("engine") or ("tangoflux" if cat == "sfx" else "ace_flash")).lower()
            if eng not in ("ace_flash", "tangoflux"):
                eng = "tangoflux" if cat == "sfx" else "ace_flash"
            item["engine"] = eng
            is_loop = bool(item.get("is_loop", False)) or cat in LOOP_CATEGORIES
            item["is_loop"] = is_loop
            raw_dur = item.get("duration_sec")
            try:
                dur = float(raw_dur) if raw_dur not in (None, "") else 0.0
            except (TypeError, ValueError):
                dur = 0.0
            if dur <= 0.05:
                dur = 90.0 if item.get("derivation_mode") == "foundation" else (45.0 if cat in LOOP_CATEGORIES else 2.0)
            if cat in LOOP_CATEGORIES and dur < 10.0:
                dur = 90.0 if item.get("derivation_mode") == "foundation" else 30.0
            item["duration_sec"] = dur
            item.setdefault("crossfade_sec", (0.25 if cat == "sfx" else 2.0) if is_loop else 0.0)
            item.setdefault("target_lufs", merged_bible.get("target_lufs_mobile", -16.0))
            item["prompt"] = clean_audio_prompt(str(item.get("prompt") or item["name"]))
            normalized_assets.append(item)

        if not normalized_assets:
            raise ValueError("LLM returned no valid asset objects.")

        # Deterministic manifest completeness backfill (only when heuristic parser is enabled)
        warnings: list[str] = []
        if HEURISTIC_GDD_PARSER_ENABLED and heuristic is not None and heuristic.get("has_explicit_manifest"):
            has_foundation = any(a.get("derivation_mode") == "foundation" for a in normalized_assets)
            recovered = 0
            for h_asset in heuristic.get("assets") or []:
                if _asset_matches_existing(h_asset, normalized_assets):
                    continue
                cloned = dict(h_asset)
                if cloned.get("derivation_mode") == "foundation" and has_foundation:
                    cloned["derivation_mode"] = "abc_adapted"
                elif cloned.get("derivation_mode") == "foundation":
                    has_foundation = True
                cloned["order_index"] = len(normalized_assets)
                normalized_assets.append(cloned)
                recovered += 1
            if recovered > 0:
                warnings.append(
                    f"Recovered {recovered} explicit asset(s) from the GDD manifest that the LLM omitted."
                )

        if not any(a.get("derivation_mode") == "foundation" for a in normalized_assets):
            for cat_pref in LOOP_CATEGORIES:
                match = next((a for a in normalized_assets if a.get("category") == cat_pref), None)
                if match is not None:
                    match["derivation_mode"] = "foundation"
                    break
            else:
                normalized_assets[0]["derivation_mode"] = "foundation"

        res = {
            "name": llm_name,
            "theme": llm_theme,
            "style_bible": merged_bible,
            "assets": normalized_assets,
            "mode": "llm",
            "warnings": warnings,
        }
        return apply_creative_direction_to_result(res, creative_direction)
    except Exception as exc:
        if not HEURISTIC_GDD_PARSER_ENABLED or heuristic is None:
            raise GDDParseError(
                f"LLM GDD parse failed ({_format_exc(exc)}); heuristic fallback is currently disabled."
            ) from exc
        warnings = list(heuristic.get("warnings", []))
        warnings.append(f"LLM parse failed ({_format_exc(exc)}); fell back to built-in GDD parser.")
        return {**heuristic, "mode": "heuristic", "warnings": warnings}


def _key_to_abc(keyscale: Optional[str]) -> str:
    if not keyscale:
        return "D"
    parts = keyscale.strip().split()
    root = parts[0].upper() if len(parts[0]) == 1 else parts[0][0].upper() + parts[0][1:]
    if len(parts) > 1 and parts[1].lower().startswith("min"):
        return f"{root}m"
    return root


def adapt_abc_heuristic(
    foundation_abc: str,
    style_bible: dict[str, Any],
    asset: AudioAsset,
    instructions: str = "",
) -> dict[str, str]:
    """Deterministically adapt a Foundation ABC score to a target asset's key, BPM, and length."""
    target_key = _key_to_abc(asset.keyscale)
    target_bpm = asset.bpm or 96
    target_meter = f"{asset.timesignature or '4'}/4"

    base_abc = (foundation_abc or "").strip()
    if not base_abc:
        # Synthesize a clean motif in ABC notation if foundation had no ABC yet
        base_abc = (
            "X:1\n"
            f"T:{asset.name}\n"
            f"M:{target_meter}\n"
            "L:1/8\n"
            f"Q:1/4={target_bpm}\n"
            f"K:{target_key}\n"
            "|: D2 F2 A2 d2 | c2 A2 F2 E2 | D2 F2 A2 B2 | A6 z2 :|\n"
        )
    else:
        lines = base_abc.splitlines()
        out_lines: list[str] = []
        has_q = False
        has_k = False
        has_t = False
        for line in lines:
            if line.startswith("T:"):
                out_lines.append(f"T:{asset.name} (Adapted from Foundation)")
                has_t = True
            elif line.startswith("Q:"):
                out_lines.append(f"Q:1/4={target_bpm}")
                has_q = True
            elif line.startswith("K:"):
                out_lines.append(f"K:{target_key}")
                has_k = True
            elif line.startswith("M:"):
                out_lines.append(f"M:{target_meter}")
            else:
                out_lines.append(line)
        if not has_t:
            out_lines.insert(1 if out_lines else 0, f"T:{asset.name} (Adapted from Foundation)")
        if not has_q:
            out_lines.insert(min(3, len(out_lines)), f"Q:1/4={target_bpm}")
        if not has_k:
            out_lines.insert(min(4, len(out_lines)), f"K:{target_key}")

        # Trim body bars for short cues / fanfares so ABC reflects cue length
        header_lines = [l for l in out_lines if re.match(r"^[A-Za-z]:", l)]
        body_lines = [l for l in out_lines if not re.match(r"^[A-Za-z]:", l) and l.strip()]
        if asset.duration_sec <= 6.0 and len(body_lines) > 2:
            body_lines = body_lines[:2]
        elif asset.duration_sec <= 15.0 and len(body_lines) > 4:
            body_lines = body_lines[:4]
        base_abc = "\n".join(header_lines + body_lines) + "\n"

    direction = style_bible.get("art_audio_direction", "")
    donts = ", ".join(style_bible.get("donts", [])[:2])
    caption = asset.prompt or f"{asset.name} derived from Foundation theme."
    if asset.keyscale and asset.keyscale.lower() not in caption.lower():
        caption += f" Key: {asset.keyscale}."
    if asset.bpm and str(asset.bpm) not in caption:
        caption += f" Tempo: {asset.bpm} BPM."
    if instructions:
        caption += f" {instructions.strip()}"
    if donts and "avoid:" not in caption.lower():
        caption += f" Avoid: {donts}."

    lyrics_tags = asset.lyrics_tags or (
        "[Instrumental] [Seamless Loop]"
        if asset.is_loop
        else ("[Instrumental] [Fanfare]" if asset.category == "fanfare" else "[Instrumental] [Cue]")
    )

    notes = (
        f"Adapted Foundation ABC score to {asset.keyscale or target_key} at {target_bpm} BPM "
        f"for {asset.duration_sec}s {'seamless loop' if asset.is_loop else 'one-shot cue'}."
    )
    if direction:
        notes += " Aligned with Style Bible instrumentation."

    return {
        "abc_score": base_abc,
        "caption": caption.strip(),
        "lyrics_tags": lyrics_tags,
        "notes": notes,
    }


ABC_ADAPT_SYSTEM_PROMPT = """You are a senior video game composer adapting a locked Exploration / Main Theme Foundation ABC musical score for a derived game audio cue.
Return STRICT JSON ONLY:
{
  "abc_score": "Valid ABC notation string (X:1, T:, M:, L:, Q:, K:, and music bars)",
  "caption": "Refined ACE Music V1 Flash prompt caption matching the Audio Style Bible",
  "lyrics_tags": "[Instrumental] [Section tags]",
  "notes": "1-2 sentence summary of harmonic/melodic adaptation"
}
Preserve the signature melodic motif from the Foundation ABC score while adapting key, tempo (Q:1/4=BPM), density, and cadence to the target asset.
"""


async def adapt_abc_from_foundation(
    *,
    foundation_abc: str,
    style_bible: dict[str, Any],
    asset: AudioAsset,
    settings: AppSettings,
    instructions: str = "",
    use_llm: bool = True,
) -> dict[str, Any]:
    """Generate an adapted ABC score + refined caption using LLM or heuristic fallback."""
    if not use_llm or not is_llm_configured(settings):
        res = adapt_abc_heuristic(foundation_abc, style_bible, asset, instructions=instructions)
        return {**res, "mode": "heuristic"}

    user_prompt = json.dumps(
        {
            "foundation_abc": foundation_abc,
            "style_bible": style_bible,
            "target_asset": {
                "name": asset.name,
                "category": asset.category,
                "duration_sec": asset.duration_sec,
                "bpm": asset.bpm,
                "keyscale": asset.keyscale,
                "timesignature": asset.timesignature,
                "is_loop": asset.is_loop,
                "prompt": asset.prompt,
                "trigger": asset.trigger,
            },
            "extra_instructions": instructions,
        },
        indent=2,
    )
    try:
        raw = await chat_completion(
            settings,
            system_prompt=ABC_ADAPT_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.25,
            timeout=180.0,
            json_mode=True,
            max_tokens=4096,
        )
        parsed = json.loads(_strip_json_fences(raw))
        if not parsed.get("abc_score"):
            raise ValueError("LLM response missing abc_score")
        return {
            "abc_score": str(parsed["abc_score"]).strip() + "\n",
            "caption": str(parsed.get("caption") or asset.prompt),
            "lyrics_tags": str(parsed.get("lyrics_tags") or asset.lyrics_tags or "[Instrumental]"),
            "notes": str(parsed.get("notes") or "Adapted from Foundation via LLM."),
            "mode": "llm",
        }
    except Exception as exc:
        res = adapt_abc_heuristic(foundation_abc, style_bible, asset, instructions=instructions)
        res["notes"] += f" (LLM fallback: {_format_exc(exc)})"
        return {**res, "mode": "heuristic"}
