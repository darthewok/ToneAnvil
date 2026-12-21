"""Async HTTP client for the local ACE Music V1 Flash service (:23765)."""

from __future__ import annotations

import asyncio
import inspect
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

import httpx

from app.config import ACE_BASE_URL, ACE_REPO_DIR, TMP_DIR


class AceClientError(Exception):
    """Raised when communicating with or running ACE Music V1 Flash fails."""


async def _notify(progress_cb: Callable[..., Any] | None, pct: float, msg: str) -> None:
    if progress_cb is None:
        return
    res = progress_cb(max(0.0, min(100.0, float(pct))), msg)
    if inspect.isawaitable(res):
        await res


def _parse_timesig(value: str | int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    text = str(value).strip()
    if not text:
        return None
    if "/" in text:
        text = text.split("/", 1)[0].strip()
    try:
        n = int(text)
        return n if n > 0 else None
    except ValueError:
        return None


class AceClient:
    """Async client for ACE Music V1 Flash HTTP API (default http://127.0.0.1:23765)."""

    def __init__(self, base_url: str = ACE_BASE_URL, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def health(self) -> dict[str, Any]:
        """Check ACE Flash service readiness, backend, and GPU VRAM."""
        url = self.base_url
        try:
            health_timeout = httpx.Timeout(connect=0.8, read=2.0, write=2.0, pool=1.0)
            async with httpx.AsyncClient(base_url=url, timeout=health_timeout) as client:
                info_resp = await client.get("/api/info")
                if info_resp.status_code != 200:
                    return {
                        "available": False,
                        "url": url,
                        "status": f"http_{info_resp.status_code}",
                        "model": None,
                        "backend": None,
                        "vram_gb": None,
                        "error": f"Unexpected HTTP {info_resp.status_code} from /api/info",
                    }
                info = info_resp.json()
                readiness = str(info.get("readiness") or "unknown")
                lm_backend = info.get("lm_backend")
                audio_backend = info.get("audio_backend")
                backend_str = (
                    f"{audio_backend}/{lm_backend}"
                    if audio_backend and lm_backend
                    else (audio_backend or lm_backend)
                )

                vram_gb: float | None = None
                model_name: str | None = "ACE Music V1 Flash"
                try:
                    launch_resp = await client.get("/api/launch")
                    if launch_resp.status_code == 200:
                        launch = launch_resp.json()
                        gpus = (launch.get("hardware") or {}).get("gpus") or []
                        totals = [
                            g.get("total_bytes")
                            for g in gpus
                            if isinstance(g.get("total_bytes"), (int, float)) and g.get("total_bytes") > 0
                        ]
                        if totals:
                            vram_gb = round(max(totals) / (1024**3), 1)
                except Exception:
                    pass

                return {
                    "available": readiness == "ready",
                    "url": url,
                    "status": readiness,
                    "model": model_name,
                    "backend": backend_str,
                    "vram_gb": vram_gb,
                    "error": None if readiness == "ready" else f"ACE Flash readiness is '{readiness}'",
                }
        except httpx.ConnectError:
            return {
                "available": False,
                "url": url,
                "status": "offline",
                "model": None,
                "backend": None,
                "vram_gb": None,
                "error": f"Cannot connect to ACE Flash at {url}",
            }
        except Exception as exc:
            return {
                "available": False,
                "url": url,
                "status": "error",
                "model": None,
                "backend": None,
                "vram_gb": None,
                "error": str(exc),
            }

    async def generate(
        self,
        *,
        caption: str,
        lyrics: str = "",
        duration: float = 30.0,
        bpm: int | None = None,
        keyscale: str | None = None,
        timesignature: str = "4",
        score: str | None = None,
        batch: int = 1,
        abc: bool = False,
        seed: int | None = None,
        output_dir: Path,
        progress_cb: Callable[..., Any] | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> list[dict[str, Any]]:
        """Generate one or more audio tracks via ACE Flash and download WAV/FLAC + ABC score."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        if not caption or not caption.strip():
            raise AceClientError("caption is required for ACE Flash generation")

        payload: dict[str, Any] = {
            "caption": caption.strip(),
            "duration": max(0.08, min(600.0, float(duration))),
            "batch": max(1, int(batch)),
        }
        if lyrics and lyrics.strip():
            payload["lyrics"] = lyrics.strip()
        if bpm is not None and int(bpm) > 0:
            payload["bpm"] = int(bpm)
        if keyscale and keyscale.strip():
            payload["keyscale"] = keyscale.strip()
        ts = _parse_timesig(timesignature)
        if ts is not None:
            payload["timesignature"] = ts
        if score and score.strip():
            payload["score"] = score.strip()
        elif abc:
            payload["abc"] = True
        if seed is not None and int(seed) >= 0:
            payload["seed"] = int(seed)

        await _notify(progress_cb, 2.0, "Submitting generation session to ACE Flash...")

        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.timeout, read=120.0),
        ) as client:
            try:
                start_resp = await client.post("/api/sessions", json=payload)
            except httpx.ConnectError as exc:
                raise AceClientError(
                    f"ACE Music V1 Flash is not reachable at {self.base_url}"
                ) from exc
            except Exception as exc:
                raise AceClientError(f"Failed to submit ACE Flash session: {exc}") from exc

            if start_resp.status_code not in (200, 201, 202):
                try:
                    err_body = start_resp.json().get("error") or start_resp.text
                except Exception:
                    err_body = start_resp.text
                raise AceClientError(
                    f"ACE Flash /api/sessions error ({start_resp.status_code}): {err_body}"
                )

            session_data = start_resp.json()
            session_ids: list[str] = session_data.get("batch") or [session_data["id"]]
            total_items = len(session_ids)
            results: list[dict[str, Any]] = []

            for idx, sid in enumerate(session_ids):
                base_pct = (idx / total_items) * 90.0
                span_pct = 90.0 / total_items
                item_result = await self._poll_and_download(
                    client=client,
                    session_id=sid,
                    output_dir=output_dir,
                    want_abc=bool(abc or score),
                    supplied_score=score,
                    target_duration=float(payload["duration"]),
                    base_pct=base_pct,
                    span_pct=span_pct,
                    item_index=idx + 1,
                    total_items=total_items,
                    progress_cb=progress_cb,
                    cancel_event=cancel_event,
                )
                results.append(item_result)

        await _notify(progress_cb, 100.0, f"ACE Flash generated {len(results)} take(s)")
        return results

    async def _poll_and_download(
        self,
        *,
        client: httpx.AsyncClient,
        session_id: str,
        output_dir: Path,
        want_abc: bool,
        supplied_score: str | None,
        target_duration: float,
        base_pct: float,
        span_pct: float,
        item_index: int,
        total_items: int,
        progress_cb: Callable[..., Any] | None,
        cancel_event: asyncio.Event | None,
    ) -> dict[str, Any]:
        seen = 0
        abc_score: str | None = supplied_score.strip() if supplied_score and supplied_score.strip() else None
        seed_val: int | None = None
        metadata: dict[str, Any] = {}
        audio_sec: float | None = None
        last_error: str | None = None
        label = f"[{item_index}/{total_items}] " if total_items > 1 else ""

        while True:
            if cancel_event is not None and cancel_event.is_set():
                try:
                    await client.post(f"/api/sessions/{session_id}/stop", json={})
                except Exception:
                    pass
                raise AceClientError("Generation cancelled by user")

            ev_resp = await client.get(
                f"/api/sessions/{session_id}/events",
                params={"since": seen, "progress": 1},
            )
            if ev_resp.status_code != 200:
                raise AceClientError(
                    f"Failed polling ACE session {session_id} ({ev_resp.status_code}): {ev_resp.text}"
                )
            page = ev_resp.json()
            status = str(page.get("status") or "")
            events = page.get("events") or []

            for ev in events:
                seq = ev.get("seq")
                if isinstance(seq, int) and seq > seen:
                    seen = seq
                etype = ev.get("event")
                if etype == "status":
                    if ev.get("seed") is not None:
                        seed_val = int(ev["seed"])
                elif etype == "metadata":
                    if isinstance(ev.get("metadata"), dict):
                        metadata.update(ev["metadata"])
                elif etype in ("abc", "abc_final"):
                    text = ev.get("text")
                    if isinstance(text, str) and text.strip():
                        abc_score = text.strip()
                elif etype == "audio":
                    end_samples = ev.get("end")
                    sr = ev.get("sample_rate") or 48000
                    if isinstance(end_samples, (int, float)) and sr:
                        audio_sec = float(end_samples) / float(sr)
                elif etype == "error":
                    last_error = str(ev.get("message") or "Unknown ACE Flash error")

            # Compute smooth progress
            frac = 0.1
            prog = page.get("progress")
            if isinstance(prog, dict):
                cur = prog.get("current")
                tot = prog.get("total")
                stage = prog.get("stage") or "generating"
                if isinstance(cur, (int, float)) and isinstance(tot, (int, float)) and tot > 0:
                    stage_f = min(1.0, max(0.0, float(cur) / float(tot)))
                    if stage == "dit":
                        frac = 0.45 + 0.45 * stage_f
                    else:
                        frac = 0.10 + 0.35 * stage_f
                msg = f"{label}ACE Flash ({stage})"
            elif audio_sec is not None and target_duration > 0:
                frac = 0.5 + 0.45 * min(1.0, audio_sec / target_duration)
                msg = f"{label}Rendered {audio_sec:.1f}s / {target_duration:.1f}s"
            else:
                msg = f"{label}ACE Flash status: {status or 'running'}"

            await _notify(progress_cb, base_pct + span_pct * frac, msg)

            if status in ("complete", "stopped", "paused"):
                break
            if status == "failed":
                raise AceClientError(last_error or f"ACE Flash session {session_id} failed")

            await asyncio.sleep(0.5)

        # Fetch session details for seed/options if missing
        if seed_val is None:
            try:
                sess_resp = await client.get(f"/api/sessions/{session_id}")
                if sess_resp.status_code == 200:
                    opts = sess_resp.json().get("options") or {}
                    if opts.get("seed") is not None:
                        seed_val = int(opts["seed"])
            except Exception:
                pass

        # Fetch ABC score via /score endpoint if requested and not yet captured
        if want_abc and not abc_score:
            try:
                sc_resp = await client.post(f"/api/sessions/{session_id}/score", json={})
                if sc_resp.status_code == 200:
                    sc_text = sc_resp.json().get("abc")
                    if isinstance(sc_text, str) and sc_text.strip():
                        abc_score = sc_text.strip()
            except Exception:
                pass

        # Download WAV (preferred lossless uncompressed for FFmpeg DSP; fallback to FLAC)
        await _notify(progress_cb, base_pct + span_pct * 0.95, f"{label}Downloading audio...")
        audio_path: Path | None = None
        for fmt in ("wav", "flac"):
            dl_resp = await client.get(f"/api/sessions/{session_id}/{fmt}")
            if dl_resp.status_code == 200 and dl_resp.content:
                audio_path = output_dir / f"ace_{session_id[:12]}.{fmt}"
                audio_path.write_bytes(dl_resp.content)
                break

        if audio_path is None:
            raise AceClientError(f"Failed to download audio for ACE session {session_id}")

        return {
            "audio_path": str(audio_path),
            "abc_score": abc_score,
            "seed": seed_val,
            "duration_sec": round(audio_sec, 3) if audio_sec is not None else None,
            "metadata": metadata,
        }

    async def shutdown(self) -> bool:
        """Gracefully shut down the ACE Flash service and release GPU VRAM."""
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=10.0) as client:
                resp = await client.post("/api/shutdown", json={})
                return resp.status_code in (200, 202)
        except Exception:
            return False

    async def start_service(self) -> dict[str, Any]:
        """Start the local ACE Music V1 Flash service if not already running."""
        current = await self.health()
        if current["available"]:
            return {"ok": True, "message": f"ACE Flash already ready at {self.base_url}"}

        exe_candidates = [
            ACE_REPO_DIR / "target" / "release" / "acemusic.exe",
            Path.home() / ".local" / "bin" / "acemusic.exe",
        ]
        which_exe = shutil.which("acemusic")
        if which_exe:
            exe_candidates.append(Path(which_exe))

        exe_path = next((p for p in exe_candidates if p.exists()), None)
        if exe_path is None:
            return {
                "ok": False,
                "message": f"acemusic.exe not found (checked {ACE_REPO_DIR / 'target' / 'release'})",
            }

        models_dir = ACE_REPO_DIR / "models"
        songs_dir = TMP_DIR / "ace_songs"
        songs_dir.mkdir(parents=True, exist_ok=True)

        env = os.environ.copy()
        venv_python = ACE_REPO_DIR / ".venv" / "Scripts" / "python.exe"
        if venv_python.exists() and not env.get("ACEMUSIC_PYTHON"):
            env["ACEMUSIC_PYTHON"] = str(venv_python)
        if not env.get("HIP_VISIBLE_DEVICES"):
            # On dual-GPU AMD systems (iGPU at 0, discrete RX 9070 XT at 1), select discrete GPU
            env["HIP_VISIBLE_DEVICES"] = "1"
        env.setdefault("ACEMUSIC_AUTO_CONFIG", "0")
        env.setdefault("ACEMUSIC_COMPILE", "0")

        cmd = [
            str(exe_path),
            "service",
            "start",
            "--backend",
            "pytorch",
            "--lm-backend",
            "nanovllm",
            "--bits",
            "4",
            "--models",
            str(models_dir),
            "--out",
            str(songs_dir),
        ]
        try:
            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(
                cmd,
                cwd=str(ACE_REPO_DIR),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            return {
                "ok": True,
                "message": f"Launched ACE Flash service ({exe_path.name}); models are warming up.",
            }
        except Exception as exc:
            return {"ok": False, "message": f"Failed to launch ACE Flash: {exc}"}
