"""GDD text extraction (.md, .txt, .pdf, .docx) and deterministic fallback parser."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any, Optional

from app.db import default_style_bible, slugify

SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".pdf", ".docx"}

VALID_CATEGORIES = (
    "exploration_loop",
    "combat_loop",
    "fanfare",
    "transition",
    "sfx",
)
LOOP_CATEGORIES = ("exploration_loop", "combat_loop")
MUSIC_CATEGORIES = ("exploration_loop", "combat_loop", "fanfare", "transition")


def normalize_category(
    raw: str | None,
    *,
    is_loop: bool = False,
    title: str = "",
) -> str:
    """Map free-text or legacy category names to the 5 universal game audio categories."""
    val = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    title_low = (title or "").strip().lower()

    if val in VALID_CATEGORIES:
        return val
    if val in ("sfx", "foley", "ui_sfx", "sound_effect"):
        return "sfx"
    if val in ("fanfare", "victory", "level_up", "celebration", "achievement"):
        return "fanfare"
    if val in ("transition", "cue", "sting", "stinger", "intro", "outro"):
        return "transition"
    if val in ("combat_loop", "boss_loop", "battle_loop", "combat", "boss"):
        return "combat_loop"
    if val in ("exploration_loop", "music_loop", "overworld_loop", "ambient_loop", "main_theme"):
        if any(k in title_low for k in ("combat", "boss", "battle", "chase", "danger", "action")):
            return "combat_loop"
        return "exploration_loop"

    if any(k in title_low for k in ("fanfare", "level up", "level-up", "victory", "quest complete", "achievement")):
        return "fanfare"
    if any(k in title_low for k in ("sfx", "footstep", "click", "hover", "impact", "pickup", "foley")):
        return "sfx"
    if is_loop:
        if any(k in title_low for k in ("combat", "boss", "battle", "chase", "danger", "action")):
            return "combat_loop"
        return "exploration_loop"
    return "transition"

# Technical / mixing / implementation phrases that should be stripped from audio prompts
_TECHNICAL_PROMPT_PATTERNS = [
    re.compile(r"\bleaves?\s+headroom\s+for\s+[^.;!]+[.;!]?", re.I),
    re.compile(r"\bthen\s+fades?\s+(?:out\s+)?after\s+\d+(?:\.\d+)?\s*(?:s|sec|seconds?|ms)\b[^.;!]*[.;!]?", re.I),
    re.compile(r"\bcrossfades?\s+(?:from|to|into|with)\s+[^.;!]*\d+(?:\.\d+)?(?:[–\-]\d+(?:\.\d+)?)?\s*(?:s|sec|seconds?|ms)[^.;!]*[.;!]?", re.I),
    re.compile(r"\bducked?\s+(?:music\s+)?(?:by\s+)?[−\-]?\d+(?:\.\d+)?\s*dB[^.;!]*[.;!]?", re.I),
    re.compile(r"\bavoid\s+harsh\s+clipping[^.;!]*[.;!]?", re.I),
    re.compile(r"\bnormalized\s+to\s+[−\-]?\d+(?:\.\d+)?\s*(?:dBFS|LUFS)[^.;!]*[.;!]?", re.I),
    re.compile(r"\b(?:total\s+(?:music|sfx)\s+assets|audio\s+budget)[^.;!]*[.;!]?", re.I),
    re.compile(r"\btested\s+(?:on\s+mobile|for\s+clipping)[^.;!]*[.;!]?", re.I),
    re.compile(r"\bno\s+binaural\s+or\s+3d\s+spatialization[^.;!]*[.;!]?", re.I),
    re.compile(r"\bdelivered\s+in\s+stereo[^.;!]*[.;!]?", re.I),
]

# Sub-phrase timing clauses to strip before extracting a music asset's primary duration
_INCIDENTAL_TIMING_PATTERNS = [
    re.compile(r"\bfades?\s+(?:out\s+|in\s+)?(?:after|over)\s+\d+(?:\.\d+)?\s*(?:s|sec|seconds?|ms)\b", re.I),
    re.compile(r"\bcrossfades?\s+[^.;\n]*?over\s+\d+(?:\.\d+)?(?:[–\-]\d+(?:\.\d+)?)?\s*(?:s|sec|seconds?|ms)\b", re.I),
    re.compile(r"\bwithin\s+\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds?)\b", re.I),
    re.compile(r"\bducked?\s+[^.;\n]*?for\s+\d+(?:\.\d+)?\s*(?:s|sec|seconds?|ms)\b", re.I),
    re.compile(r"\bretrigger\s+stinger:[^.\n]+", re.I),
]


class GDDParseError(Exception):
    """Raised when a GDD file or text cannot be read or is invalid."""


def extract_text_from_upload(filename: Optional[str], content: bytes) -> str:
    """Extract plain text from uploaded .md, .txt, .pdf, or .docx bytes."""
    if not content:
        raise GDDParseError("Uploaded file is empty.")

    ext = Path(filename or "gdd.txt").suffix.lower()
    if ext and ext not in SUPPORTED_EXTENSIONS:
        raise GDDParseError(
            f"Unsupported file type '{ext}'. Supported formats: .md, .txt, .pdf, .docx"
        )

    if ext in ("", ".md", ".markdown", ".txt"):
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = content.decode(encoding)
                if text.strip():
                    return text
            except UnicodeDecodeError:
                continue
        raise GDDParseError("Could not decode text file as UTF-8 or Latin-1.")

    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise GDDParseError("PDF support requires 'pypdf' to be installed.") from exc
        try:
            reader = PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n\n".join(p.strip() for p in pages if p.strip())
            if not text.strip():
                raise GDDParseError("PDF contains no extractable text (it may be scanned images).")
            return text
        except GDDParseError:
            raise
        except Exception as exc:
            raise GDDParseError(f"Failed to read PDF: {exc}") from exc

    if ext == ".docx":
        try:
            import docx
        except ImportError as exc:
            raise GDDParseError("DOCX support requires 'python-docx' to be installed.") from exc
        try:
            document = docx.Document(io.BytesIO(content))
            parts: list[str] = []
            for p in document.paragraphs:
                if p.text.strip():
                    parts.append(p.text.strip())
            for table in document.tables:
                rows_text: list[str] = []
                for idx, row in enumerate(table.rows):
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    rows_text.append("| " + " | ".join(cells) + " |")
                    if idx == 0:
                        rows_text.append("| " + " | ".join(["---"] * len(cells)) + " |")
                if rows_text:
                    parts.append("\n".join(rows_text))
            text = "\n\n".join(parts)
            if not text.strip():
                raise GDDParseError("DOCX document contains no extractable text.")
            return text
        except GDDParseError:
            raise
        except Exception as exc:
            raise GDDParseError(f"Failed to read DOCX: {exc}") from exc

    raise GDDParseError(f"Unsupported file type '{ext}'.")


def clean_audio_prompt(raw: str) -> str:
    """Strip mixing/technical/implementation notes so audio models receive clean musical cues."""
    text = raw or ""
    for pat in _TECHNICAL_PROMPT_PATTERNS:
        text = pat.sub("", text)
    # Remove leading bullet dashes/labels like "- Arrangement:" or "- Tempo: ..."
    text = re.sub(r"(?:^|\s)-\s*(?:Length|Tempo|Trigger|Dynamic layer)\s*:\s*[^.;\n]+[.;]?", " ", text, flags=re.I)
    text = re.sub(r"\s-\s*(?:Arrangement|Triggered when)\s*:\s*", " ", text, flags=re.I)
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"\s+([.,;:])", r"\1", text)
    return text.strip(" -;.")


def _clean_heading_text(raw: str) -> str:
    """Strip markdown emphasis and code backticks while preserving internal underscores in IDs."""
    text = re.sub(r"[*`]+", "", (raw or "")).strip()
    return text.strip("_").strip()


def _parse_markdown_tables(text: str) -> list[dict[str, Any]]:
    """Parse all GitHub-style markdown tables from text, tracking each table's heading."""
    lines = text.splitlines()
    tables: list[dict[str, Any]] = []
    current_heading = ""
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        h_match = re.match(r"^#{1,6}\s+(.+)$", stripped)
        if h_match:
            current_heading = _clean_heading_text(h_match.group(1))
            i += 1
            continue
        b_match = re.match(r"^\*\*([^*]+?)\*\*:?$", stripped)
        if b_match and "|" not in stripped:
            current_heading = _clean_heading_text(b_match.group(1))
            i += 1
            continue
        if i < len(lines) - 1:
            next_line = lines[i + 1].strip()
            if "|" in stripped and re.match(r"^\|?[\s:-]+\|[\s|:-]+$", next_line):
                headers = [h.strip() for h in stripped.strip("|").split("|")]
                rows: list[dict[str, str]] = []
                j = i + 2
                while j < len(lines) and "|" in lines[j] and lines[j].strip():
                    cols = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                    row_dict = {
                        headers[k].lower(): (cols[k] if k < len(cols) else "")
                        for k in range(len(headers))
                    }
                    rows.append(row_dict)
                    j += 1
                tables.append(
                    {
                        "heading": current_heading,
                        "headers": [h.lower() for h in headers],
                        "rows": rows,
                    }
                )
                i = j
                continue
        i += 1
    return tables


def _parse_duration_sec(raw: str, default: float = 2.0) -> float:
    """Parse duration strings like '90-second', '1.5 s', '0.5–1.5 s', '0.25 s', '400 ms'."""
    if not raw:
        return default
    range_match = re.search(
        r"(\d+(?:\.\d+)?)\s*[–\-]\s*(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)\b", raw, re.I
    )
    if range_match:
        lo = float(range_match.group(1))
        hi = float(range_match.group(2))
        return round((lo + hi) / 2.0, 2)
    single_match = re.search(
        r"(\d+(?:\.\d+)?)\s*[-]?\s*(?:s|sec|second|seconds)\b", raw, re.I
    )
    if single_match:
        return float(single_match.group(1))
    ms_match = re.search(r"(\d+(?:\.\d+)?)\s*ms\b", raw, re.I)
    if ms_match:
        return round(float(ms_match.group(1)) / 1000.0, 3)
    return default


def _extract_music_duration(
    body: str,
    *,
    is_loop: bool,
    is_foundation: bool,
    bpm: Optional[int],
    timesignature: str = "4",
) -> float:
    """Extract duration for a music loop/cue with bar-count support and loop guardrails."""
    cleaned = body or ""
    for pat in _INCIDENTAL_TIMING_PATTERNS:
        cleaned = pat.sub("", cleaned)

    # 1. Explicit bar count (e.g. "64-bar loop", "32-bar seamless loop")
    bar_match = re.search(r"(\d{1,3})\s*[-]?\s*bars?\b", cleaned, re.I)
    if bar_match and is_loop:
        bars = int(bar_match.group(1))
        beats_per_bar = int(timesignature) if timesignature.isdigit() else 4
        eff_bpm = bpm or 96
        computed = bars * beats_per_bar * (60.0 / eff_bpm)
        if is_foundation:
            return round(min(120.0, max(60.0, computed)), 1)
        return round(min(90.0, max(30.0, computed)), 1)

    # 2. Explicit seconds on cleaned text
    default_dur = 90.0 if is_foundation else (30.0 if is_loop else 4.0)
    parsed = _parse_duration_sec(cleaned, default=default_dur)

    # 3. Guardrail: music loops must be >= 30s (never 1s/2s from fade/crossfade notes)
    if is_loop and parsed < 30.0:
        return 90.0 if is_foundation else 30.0
    return parsed


def _parse_bpm(raw: str, default: Optional[int] = None) -> Optional[int]:
    m = re.search(r"(\d{2,3})\s*BPM", raw or "", re.I)
    if m:
        return int(m.group(1))
    return default


def _parse_key(raw: str, default: Optional[str] = None) -> Optional[str]:
    m = re.search(r"\b([A-G][#b]?\s+(?:major|minor))\b", raw or "", re.I)
    if m:
        parts = m.group(1).split()
        root = parts[0].upper() if len(parts[0]) == 1 else parts[0][0].upper() + parts[0][1:]
        return f"{root} {parts[1].lower()}"
    return default


def _parse_timesig(raw: str, default: str = "4") -> str:
    m = re.search(r"\b([234567])/4\b", raw or "")
    if m:
        return m.group(1)
    return default


def _extract_section(text: str, heading_pattern: str) -> str:
    """Extract content under a markdown heading matching heading_pattern."""
    pattern = re.compile(
        rf"^(#{{1,4}})\s+.*{heading_pattern}.*$", re.IGNORECASE | re.MULTILINE
    )
    match = pattern.search(text)
    if not match:
        return ""
    level = len(match.group(1))
    start = match.end()
    next_heading = re.compile(rf"^#{{1,{level}}}\s+", re.MULTILINE).search(text, start)
    end = next_heading.start() if next_heading else len(text)
    return text[start:end].strip()


_PRIMARY_AUDIO_HEADING_RE = re.compile(
    r"\b(?:Audio\s+(?:Design|Assets?|Manifest|Breakdown|Specifications?|Direction|Architecture|Pipeline)|"
    r"Detailed\s+Audio|"
    r"Sound\s+(?:Design|(?:&|and)\s*Music)|"
    r"Music\s+(?:&|and)\s*(?:Sound|Audio|SFX)|"
    r"Soundtrack\s+(?:&|and)\s*(?:SFX|Audio))\b",
    re.I,
)
_FALLBACK_AUDIO_HEADING_RE = re.compile(
    r"\b(?:Audio|Music|Sound\s+Effects?|SFX|Soundtrack|Foley|BGM)\b",
    re.I,
)
_NON_AUDIO_HEADING_RE = re.compile(
    r"\b(?:Art\s+Asset|3D\s+Model|Textures?|Controls?\s*&\s*Settings?|UI,\s*HUD|Typography|Shaders?)\b",
    re.I,
)
_OVERVIEW_HEADING_RE = re.compile(
    r"\b(?:Game\s+Overview|Executive\s+Summary|Project\s+Overview|Core\s+Concept|Overview|Introduction|Summary)\b",
    re.I,
)


def _iter_heading_sections(text: str, max_level: int = 3) -> list[tuple[int, str, int, int]]:
    """Return (level, title, start_idx, end_idx) for headings up to max_level."""
    heading_re = re.compile(rf"^(#{{1,{max_level}}})\s+(.+)$", re.MULTILINE)
    matches = list(heading_re.finditer(text))
    sections: list[tuple[int, str, int, int]] = []
    for m in matches:
        lvl = len(m.group(1))
        title = _clean_heading_text(m.group(2))
        start = m.start()
        end = len(text)
        for nxt in matches:
            if nxt.start() > m.start() and len(nxt.group(1)) <= lvl:
                end = nxt.start()
                break
        sections.append((lvl, title, start, end))
    return sections


def extract_audio_section(text: str) -> str:
    """Extract the primary audio section(s) from a GDD regardless of exact heading phrasing."""
    sections = _iter_heading_sections(text, max_level=3)
    for _lvl, title, start, end in sections:
        if _PRIMARY_AUDIO_HEADING_RE.search(title) and not _NON_AUDIO_HEADING_RE.search(title):
            return text[start:end].strip()

    collected: list[str] = []
    covered_spans: list[tuple[int, int]] = []
    for _lvl, title, start, end in sections:
        if not _FALLBACK_AUDIO_HEADING_RE.search(title):
            continue
        if _NON_AUDIO_HEADING_RE.search(title):
            continue
        if any(s <= start and end <= e for s, e in covered_spans):
            continue
        covered_spans.append((start, end))
        collected.append(text[start:end].strip())
    return "\n\n".join(collected)


def extract_overview_section(text: str) -> str:
    """Extract the overview / executive summary section from a GDD."""
    for _lvl, title, start, end in _iter_heading_sections(text, max_level=3):
        if _OVERVIEW_HEADING_RE.search(title):
            return text[start:end].strip()
    return text[:2000].strip()


def _extract_bold_blocks(section_text: str) -> list[tuple[str, str]]:
    """Extract '**Heading.** Body...' or '**1. Heading**\n- bullet...' blocks."""
    results: list[tuple[str, str]] = []
    for para in re.split(r"\n\s*\n", section_text):
        para_clean = para.strip()
        if not para_clean:
            continue
        m = re.match(r"^\*\*([^*]+?)\.?\*\*\s*(.+)$", para_clean, re.S)
        if m:
            title = m.group(1).strip().rstrip(".:")
            body = re.sub(r"\s+", " ", m.group(2).strip())
            results.append((title, body))
    return results


def _extract_numbered_or_bulleted_sfx(sfx_sec: str) -> list[dict[str, str]]:
    """Extract SFX items from numbered/bulleted markdown lists like '1. **UI Confirm** - ...'."""
    items: list[dict[str, str]] = []
    for line in sfx_sec.splitlines():
        s = line.strip()
        # Match "1. **Name** - desc" or "- **Name**: desc"
        m = re.match(
            r"^(?:\d+\.|[-*])\s*\*\*([^*]+?)\*\*\s*(?:[—–\-:]|\s)\s*(.+)$",
            s,
        )
        if not m:
            continue
        name = m.group(1).strip().rstrip(".:")
        rest = m.group(2).strip()
        if any(skip in name.lower() for skip in ("sfx budget", "audio budget", "budget", "note")):
            continue
        # Split trigger phrase ("plays when ...", "plays on ...", "plays as ...", "plays each ...")
        trigger = ""
        desc = rest
        trig_m = re.search(r"[;,]\s*(plays?\s+.+)$", rest, re.I)
        if trig_m:
            trigger = trig_m.group(1).strip().rstrip(".")
            desc = rest[: trig_m.start()].strip().rstrip(";,")
        items.append({"name": name, "character": desc, "trigger": trigger, "raw": rest})
    return items


def _extract_excluded_terms(text: str) -> list[str]:
    """Extract instrument/style keywords after 'no ...', 'without ...', or 'avoid ...'."""
    if not text:
        return []
    excluded: list[str] = []
    for m in re.finditer(r"\b(?:no|without|avoid)\s+([^.;!\n]+)", text, re.I):
        chunk = m.group(1)
        for part in re.split(r",|\bor\b|\band\b", chunk, flags=re.I):
            cleaned = part.strip(" .:;-").lower()
            if cleaned and len(cleaned) >= 3:
                excluded.append(cleaned)
    return excluded


def _strip_conflicting_terms(text: str, excluded_terms: list[str]) -> str:
    """Remove phrases containing user-excluded instruments/genres so ACE Flash gets no contradictions."""
    if not text or not excluded_terms:
        return text
    # Expand common umbrella exclusions
    keywords: set[str] = set()
    for term in excluded_terms:
        keywords.add(term)
        for tok in term.split():
            if len(tok) >= 4 and tok not in ("with", "from", "that", "this", "very", "more", "music", "sound"):
                keywords.add(tok)
        if "string" in term:
            keywords.update({"strings", "string", "cello", "viola", "violin", "violins", "orchestral", "orchestra"})
        if "operatic" in term:
            keywords.update({"operatic", "opera", "choir", "orchestral"})
        if "synth" in term:
            keywords.update({"synth", "synthesizer", "electronic"})
        if "brass" in term:
            keywords.update({"brass", "trumpet", "trombone", "horn", "horns", "tuba"})

    # Filter comma/semicolon clauses that mention excluded keywords
    clauses = re.split(r"([,;.]\s+)", text)
    kept: list[str] = []
    i = 0
    while i < len(clauses):
        clause = clauses[i]
        sep = clauses[i + 1] if i + 1 < len(clauses) else ""
        low = clause.lower()
        # Don't strip explicit "no X" / "avoid X" clauses themselves
        if re.search(r"\b(?:no|without|avoid)\b", low):
            kept.append(clause + sep)
        elif any(re.search(rf"\b{re.escape(kw)}\b", low) for kw in keywords):
            pass
        else:
            kept.append(clause + sep)
        i += 2
    out = "".join(kept).strip(" ,;.")
    out = re.sub(r"\s{2,}", " ", out)
    return out


def enrich_music_prompt(
    asset: dict[str, Any],
    *,
    game_title: str,
    theme: str,
    style_bible: dict[str, Any],
    creative_direction: str = "",
) -> str:
    """Build a rich, ACE-Music-V1-Flash-ready caption anchored to genre, theme, instruments, mood & mix."""
    raw_prompt = clean_audio_prompt(str(asset.get("prompt") or ""))
    cd = (creative_direction or "").strip()
    excluded = _extract_excluded_terms(cd)

    if excluded:
        raw_prompt = _strip_conflicting_terms(raw_prompt, excluded)

    # Extract concise genre/world identity from theme + Style Bible
    theme_clean = clean_audio_prompt(theme or style_bible.get("theme") or "")
    direction_clean = clean_audio_prompt(style_bible.get("art_audio_direction") or "")
    if excluded:
        direction_clean = _strip_conflicting_terms(direction_clean, excluded)

    # Build genre/theme lead phrase
    lead_parts: list[str] = []
    if cd:
        lead_parts.append(cd.rstrip("."))
    if theme_clean:
        # Take the core setting phrase (first ~120 chars before semicolon/period if long)
        short_theme = theme_clean.split(".")[0][:130].strip()
        if short_theme and short_theme.lower() not in (cd.lower() if cd else ""):
            lead_parts.append(f"{short_theme} soundtrack")
    if direction_clean and not cd:
        short_dir = direction_clean.split(".")[0][:140].strip()
        if short_dir and short_dir.lower() not in " ".join(lead_parts).lower():
            lead_parts.append(short_dir)

    lead = ". ".join(p.rstrip(".") for p in lead_parts if p).strip()

    # Clean generic weak opener if we have a strong theme lead
    if lead and re.match(r"^(?:sparse\s+)?orchestral\s+loop\b", raw_prompt, re.I):
        raw_prompt = re.sub(r"^(?:sparse\s+)?orchestral\s+loop\s*(?:with\s+)?", "", raw_prompt, flags=re.I).strip()

    # Pull concrete instrumentation from Style Bible when the prompt is brief
    inst = style_bible.get("instrumentation") or {}
    inst_bits: list[str] = []
    for k in ("melodic", "harmonic", "power", "texture"):
        val = clean_audio_prompt(str(inst.get(k) or ""))
        if excluded:
            val = _strip_conflicting_terms(val, excluded)
        if val:
            inst_bits.append(val.split(";")[0][:70].strip())
    inst_summary = ", ".join(b for b in inst_bits[:3] if b)

    sections: list[str] = []
    if lead:
        sections.append(lead)
    if raw_prompt and raw_prompt.lower() not in lead.lower():
        sections.append(raw_prompt.rstrip("."))
    if inst_summary and len(" ".join(sections)) < 220:
        if inst_summary.lower() not in " ".join(sections).lower():
            sections.append(f"Featured instruments: {inst_summary}")

    # Instrumental-only + loop/cue energy guidance (per ACE Flash PROMPTING.md)
    cat = normalize_category(
        str(asset.get("category") or ""),
        is_loop=bool(asset.get("is_loop", False)),
        title=str(asset.get("name") or ""),
    )
    is_loop = bool(asset.get("is_loop", False)) or cat in LOOP_CATEGORIES
    joined_low = " ".join(sections).lower()

    if "instrumental" not in joined_low:
        if is_loop:
            sections.append(
                "Instrumental, no vocals; atmospheric steady forward groove designed as a seamless non-resolving loop without a hard final cadence"
            )
        elif cat == "fanfare":
            sections.append(
                "Instrumental, no vocals; celebratory rising musical fanfare with crisp triumphant resolution"
            )
        else:
            sections.append("Instrumental, no vocals; focused cinematic game transition musical cue")
    elif is_loop and "non-resolving" not in joined_low and "seamless" not in joined_low:
        sections.append("Steady forward groove, seamless non-resolving loop without a hard final cadence")

    # Build clean production + tempo + key tail (always preserved, keeping BPM/Key casing intact)
    prod_bits = ["Wide cinematic stereo production"]
    bpm = asset.get("bpm")
    keyscale = asset.get("keyscale")
    if bpm:
        prod_bits.append(f"{bpm} BPM")
    if keyscale:
        prod_bits.append(f"in {keyscale}")
    tail = ", ".join(prod_bits) + "."

    # Clean exclusions from Style Bible donts (skip mixing/dBFS/already-present items)
    donts = [
        d
        for d in (style_bible.get("donts") or [])
        if d and "dbfs" not in d.lower() and "clipping" not in d.lower()
    ]
    missing_donts = [d for d in donts[:2] if d.lower() not in " ".join(sections).lower()]
    if missing_donts and not cd:
        tail = tail.rstrip(".") + f". Exclude: {', '.join(missing_donts)}."

    body_text = ". ".join(s.strip().rstrip(".") for s in sections if s and s.strip())
    max_body = max(200, 680 - len(tail) - 2)
    if len(body_text) > max_body:
        body_text = body_text[: max_body - 3].rsplit(" ", 1)[0].rstrip(".,;:")
    final = f"{body_text}. {tail}" if body_text else tail
    return final


def apply_creative_direction_to_result(
    parsed: dict[str, Any], creative_direction: str
) -> dict[str, Any]:
    """Enrich all ACE Flash music prompts with theme/style and weave Creative Direction as high-priority override."""
    cd = (creative_direction or "").strip()
    bible = parsed.get("style_bible") or {}
    game_title = str(parsed.get("name") or bible.get("game_title") or "")
    theme = str(parsed.get("theme") or bible.get("theme") or "")

    if cd:
        excluded = _extract_excluded_terms(cd)
        existing_dir = (bible.get("art_audio_direction") or "").strip()
        if excluded:
            existing_dir = _strip_conflicting_terms(existing_dir, excluded)
        if cd.lower() not in existing_dir.lower():
            bible["art_audio_direction"] = (
                f"{cd}. {existing_dir}".strip(". ") if existing_dir else cd
            )
        dos = list(bible.get("dos") or [])
        cd_entry = f"Creative direction: {cd}"
        if cd_entry not in dos:
            dos.insert(0, cd_entry)
        bible["dos"] = dos
        if excluded:
            donts = list(bible.get("donts") or [])
            for ex in excluded:
                phrase = f"No {ex}"
                if not any(ex in d.lower() for d in donts):
                    donts.append(phrase)
            bible["donts"] = donts
        parsed["style_bible"] = bible

    for asset in parsed.get("assets") or []:
        if str(asset.get("engine") or "").lower() == "ace_flash" or asset.get("category") in MUSIC_CATEGORIES:
            asset["prompt"] = enrich_music_prompt(
                asset,
                game_title=game_title,
                theme=theme,
                style_bible=bible,
                creative_direction=cd,
            )
        else:
            prompt = clean_audio_prompt(str(asset.get("prompt") or ""))
            if cd and cd.lower() not in prompt.lower():
                asset["prompt"] = f"{prompt}. Creative direction: {cd}".strip(". ")
            else:
                asset["prompt"] = prompt
    return parsed


def parse_gdd_heuristic(
    text: str,
    filename: Optional[str] = None,
    creative_direction: str = "",
) -> dict[str, Any]:
    """Deterministically parse a game design document into Style Bible + Asset Manifest.

    Works offline without an LLM, and handles both detailed audio GDDs (table-based
    or numbered-list-based) as well as sparse GDDs without an audio section.
    """
    if not text or not text.strip():
        raise GDDParseError("GDD text is empty.")

    warnings: list[str] = []

    # 1. Game Title & Theme
    game_title = ""
    m_title = re.search(r"\*\*(?:Game\s+)?Title:\*\*\s*(.+)", text, re.I)
    if m_title:
        game_title = _clean_heading_text(re.sub(r"\s*\([^)]*\)\s*$", "", m_title.group(1).strip()))
    else:
        m_tbl_title = re.search(r"^\|\s*\*?\*?(?:Game\s+)?Title\*?\*?\s*\|\s*([^|]+)\|", text, re.I | re.M)
        if m_tbl_title:
            game_title = _clean_heading_text(m_tbl_title.group(1))
        else:
            m_h1 = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
            if m_h1:
                h1 = m_h1.group(1).strip()
                h1 = re.sub(r"^(?:Game\s+Design\s+Document|GDD)\s*[—–\-:]\s*", "", h1, flags=re.I)
                h1 = re.sub(r"\s*\([^)]*\)\s*$", "", h1)
                h1 = re.sub(r"\s*[—–\-]\s*Game\s+Design\s+Document\s*$", "", h1, flags=re.I)
                game_title = _clean_heading_text(h1)
    if not game_title:
        game_title = (
            Path(filename or "Untitled Game")
            .stem.replace("_", " ")
            .replace("-", " ")
            .title()
        )

    theme = ""
    m_theme = re.search(r"\*\*(?:Theme|Tonal\s+Direction):\*\*\s*(.+)", text, re.I)
    if m_theme:
        theme = _clean_heading_text(m_theme.group(1))
    else:
        m_genre = re.search(r"^\|\s*\*?\*?(?:Player\s+Fantasy|Genre)\*?\*?\s*\|\s*([^|]+)\|", text, re.I | re.M)
        if m_genre:
            theme = _clean_heading_text(m_genre.group(1))

    bible = default_style_bible(game_title=game_title, theme=theme)

    # 2. Audio section extraction
    audio_section = extract_audio_section(text)
    audio_style_sec = _extract_section(
        audio_section or text,
        r"(?:Audio\s+Style\s+Guide|Target\s+Audio\s+Specifications?|Audio\s+Architecture|Audio\s+Direction|Sound\s+Palette)",
    )
    music_req_sec = _extract_section(
        audio_section or text,
        r"(?:Music\s+Requirements|Music\s+Tracks|Adaptive\s+Score)",
    )
    sfx_sec = _extract_section(
        audio_section or text,
        r"(?:Sound\s+Effects\s+Manifest|SFX\s+Manifest)",
    )

    m_tonal = re.search(r"^[-*]\s*\*\*Tonal\s+Direction:?\*\*:?\s*(.+)$", audio_section or text, re.I | re.M)
    if m_tonal:
        bible["art_audio_direction"] = _clean_heading_text(m_tonal.group(1))
    elif audio_style_sec:
        first_para = audio_style_sec.split("\n\n")[0].strip()
        bible["art_audio_direction"] = re.sub(r"\s+", " ", first_para).replace("**", "")
    elif theme:
        bible["art_audio_direction"] = f"Cohesive game soundtrack matching theme: {theme}"

    # 3. Parse tables in audio section
    tables = _parse_markdown_tables(audio_section or text)
    for tbl in tables:
        hdrs = tbl["headers"]
        if "layer" in hdrs and "instruments" in hdrs:
            for row in tbl["rows"]:
                layer = row.get("layer", "").lower()
                inst = row.get("instruments", "")
                role = row.get("role", "")
                val = f"{inst} ({role})" if role else inst
                if "melodic" in layer:
                    bible["instrumentation"]["melodic"] = val
                elif "harmonic" in layer:
                    bible["instrumentation"]["harmonic"] = val
                elif "power" in layer:
                    bible["instrumentation"]["power"] = val
                elif "texture" in layer:
                    bible["instrumentation"]["texture"] = val
        elif "game state" in hdrs and "mood" in hdrs:
            for row in tbl["rows"]:
                bible["mood_zones"].append(
                    {
                        "game_state": row.get("game state", ""),
                        "mood": row.get("mood", ""),
                        "key_centre": row.get("key centre", row.get("key", "")),
                        "tempo": row.get("tempo", ""),
                    }
                )
        elif "priority" in hdrs and "element" in hdrs:
            for row in tbl["rows"]:
                bible["mix_priorities"].append(
                    {
                        "priority": row.get("priority", ""),
                        "element": row.get("element", ""),
                        "target": row.get("target", ""),
                    }
                )

    # 3b. Bullet-list instrumentation fallback
    if audio_style_sec and not any(bible["instrumentation"].values()):
        for line in audio_style_sec.splitlines():
            bm = re.match(r"^[-*]\s*\*\*([^*:]+):?\*\*:?\s*(.+)$", line.strip())
            if not bm:
                continue
            label = bm.group(1).strip().lower()
            val = bm.group(2).strip()
            if any(k in label for k in ("string", "harmonic", "chord", "pad")):
                bible["instrumentation"]["harmonic"] = val
            elif any(k in label for k in ("brass", "percussion", "power", "drum")):
                prev = bible["instrumentation"]["power"]
                bible["instrumentation"]["power"] = f"{prev}; {val}" if prev else val
            elif any(k in label for k in ("electronic", "texture", "synth", "fx")):
                bible["instrumentation"]["texture"] = val
            elif any(k in label for k in ("motif", "melod", "lead", "woodwind", "guitar")):
                prev = bible["instrumentation"]["melodic"]
                bible["instrumentation"]["melodic"] = f"{prev}; {val}" if prev else val

    # 3c. Prose mix priorities fallback
    if audio_style_sec and not bible["mix_priorities"]:
        m_mix = re.search(r"\*\*Mix priorities:?\*\*\s*(.+)", audio_style_sec, re.I)
        if m_mix:
            bible["mix_priorities"].append(
                {"priority": "1", "element": "Mix Balance", "target": m_mix.group(1).strip()}
            )

    # 4. Do's & Don'ts
    dos: list[str] = []
    donts: list[str] = []
    lower_audio = (audio_section or text).lower()
    if "no electronic drums" in lower_audio:
        donts.append("No electronic drums")
    if "no synth leads" in lower_audio:
        donts.append("No synth leads")
    if "no vocals with lyrics" in lower_audio or "no lyrics" in lower_audio:
        donts.append("No vocals with lyrics")
    if "no licensed music" in lower_audio:
        donts.append("No licensed music")
    if "fully orchestral" in lower_audio:
        dos.append("Fully orchestral palette anchored by strings, brass, woodwinds, harp, and tuned percussion")
    if "mobile speakers first" in lower_audio:
        dos.append("Mixed for clarity on handheld/mobile speakers first, then widened for desktop/console")
    if "mono-compatible" in lower_audio:
        dos.append("All SFX mono-compatible and mixed in stereo")
    if "never resolves to a hard cadence" in lower_audio:
        dos.append("Exploration loop never resolves to a hard cadence for fatigue-free looping")
    if not dos:
        dos = [
            "Maintain melodic and tonal cohesion across exploration, combat, transitions, and fanfare cues",
            "Clear frequency separation between backing music and foreground UI/foley SFX",
        ]
    if not donts:
        donts = ["No vocals with lyrics"]
    bible["dos"] = dos
    bible["donts"] = donts

    # 5. Loudness targets
    m_mob = re.search(r"([−\-]?\d+(?:\.\d+)?)\s*LUFS\s+integrated\s+for\s+(?:mobile|handheld)", text, re.I)
    if m_mob:
        bible["target_lufs_mobile"] = float(m_mob.group(1).replace("−", "-"))
    m_desk = re.search(r"([−\-]?\d+(?:\.\d+)?)\s*LUFS\s+integrated\s+for\s+(?:desktop|pc|console)", text, re.I)
    if m_desk:
        bible["target_lufs_desktop"] = float(m_desk.group(1).replace("−", "-"))
    if not m_mob and not m_desk:
        m_any_lufs = re.search(r"([−\-]\d+(?:\.\d+)?)\s*LUFS", audio_section or text, re.I)
        if m_any_lufs:
            val = float(m_any_lufs.group(1).replace("−", "-"))
            bible["target_lufs_mobile"] = val
            bible["target_lufs_desktop"] = val

    # 6. Implementation notes (engine integration, ducking, spatialization, loudness)
    implementation_notes: list[str] = []
    if re.search(r"true peak limited to [−\-]1(?:\.0)?\s*dBFS", text, re.I):
        implementation_notes.append(
            "Normalize all audio to -16 LUFS handheld / -14 LUFS desktop, true peak limited to -1.0 dBFS."
        )
    if re.search(r"duck(?:ed|ing)?\s+(?:music|bgm|loop)", text, re.I):
        implementation_notes.append(
            "Duck backing music by -6 dB during level-up/victory fanfares and dialogue cues."
        )
    for m_imp in re.finditer(r"\*\*(?:Implementation|Engine|Mix)\s+note:?\*\*\s*(.+)", audio_section or "", re.I):
        note = m_imp.group(1).strip()
        if note and note not in implementation_notes:
            implementation_notes.append(note)
    bible["implementation_notes"] = implementation_notes

    # Determine base key & BPM from mood zones or audio section
    base_key = "D major"
    base_bpm = 96
    if bible["mood_zones"]:
        z0 = bible["mood_zones"][0]
        base_key = _parse_key(z0.get("key_centre", ""), base_key) or base_key
        base_bpm = _parse_bpm(z0.get("tempo", ""), base_bpm) or base_bpm
    else:
        base_key = _parse_key(music_req_sec or audio_section or text, "C major") or "C major"
        base_bpm = _parse_bpm(music_req_sec or audio_section or text, 110) or 110

    # Short, theme-focused style anchor (stripped of mixing/technical jargon)
    theme_short = clean_audio_prompt(theme)[:140] if theme else ""
    style_short = clean_audio_prompt(bible["art_audio_direction"])[:160]
    theme_anchor = style_short or theme_short or f"{game_title} game soundtrack"
    clean_donts = [d for d in bible["donts"] if "dbfs" not in d.lower() and "clipping" not in d.lower()]
    dont_suffix = f" Avoid: {', '.join(clean_donts[:2])}." if clean_donts else ""

    assets: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    order = 0

    def add_asset(**kwargs: Any) -> None:
        nonlocal order
        kwargs["order_index"] = order
        order += 1
        s = str(kwargs.get("slug") or "")
        if s:
            seen_slugs.add(s)
        assets.append(kwargs)

    # 7. Parse Music Requirements blocks
    _SKIP_MUSIC_TITLES = (
        "fanfares",
        "victory cues",
        "loudness",
        "audio budget",
        "sfx budget",
        "budget",
        "mix priorities",
        "implementation",
        "delivery",
    )
    if music_req_sec:
        bold_blocks = _extract_bold_blocks(music_req_sec)
        for raw_title, body in bold_blocks:
            title = re.sub(r"^\d+\.\s*", "", raw_title).strip()
            t_low = title.lower()
            if any(skip in t_low for skip in _SKIP_MUSIC_TITLES):
                continue

            key = _parse_key(body, base_key) or base_key
            bpm = _parse_bpm(body, base_bpm) or base_bpm
            tsig = _parse_timesig(body, "4")

            is_stinger = any(w in t_low for w in ("stinger", "fanfare", "pickup", "cue", "transition", "victory", "level-up", "level up", "intro"))
            is_loop = (not is_stinger) and (
                any(w in t_low for w in ("loop", "bed", "music state", "layer", "exploration", "combat", "boss", "overworld", "theme"))
                or "seamlessly loop" in body.lower()
                or "seamless loop" in body.lower()
                or "loops seamlessly" in body.lower()
            )
            is_combat = any(w in t_low for w in ("combat", "boss", "battle", "chase", "danger", "action"))
            is_foundation = is_loop and (
                any(w in t_low for w in ("exploration", "overworld", "main theme", "hub", "town", "village"))
                or not is_combat
            ) and not any(a["derivation_mode"] == "foundation" for a in assets)

            dur = _extract_music_duration(
                body,
                is_loop=is_loop,
                is_foundation=is_foundation,
                bpm=bpm,
                timesignature=tsig,
            )

            if is_loop:
                category = "combat_loop" if is_combat else "exploration_loop"
            elif any(w in t_low for w in ("fanfare", "victory", "level-up", "level up", "quest complete", "achievement")):
                category = "fanfare"
            else:
                category = "transition"

            derivation_mode = "foundation" if is_foundation else "abc_adapted"

            clean_body = clean_audio_prompt(body)
            add_asset(
                slug=slugify(title),
                name=title,
                category=category,
                engine="ace_flash",
                derivation_mode=derivation_mode,
                prompt=clean_body or title,
                lyrics_tags="[Instrumental] [Seamless Loop]" if is_loop else ("[Instrumental] [Fanfare]" if category == "fanfare" else "[Instrumental] [Cue]"),
                abc_score="",
                duration_sec=dur,
                bpm=bpm,
                keyscale=key,
                timesignature=tsig,
                is_loop=is_loop,
                crossfade_sec=2.0 if is_loop else 0.0,
                target_lufs=bible["target_lufs_mobile"],
                trigger=title,
                implementation_notes="",
            )

        # Parse Fanfares / Stingers table inside music_req_sec
        for tbl in _parse_markdown_tables(music_req_sec):
            hdrs = tbl["headers"]
            if ("tier" in hdrs or "cue" in hdrs or "event" in hdrs) and (
                "orchestration" in hdrs or "instrumentation" in hdrs or "character" in hdrs or "description" in hdrs
            ):
                label_col = next((h for h in ("cue", "event", "tier", "name") if h in hdrs), hdrs[0])
                orch_col = next((h for h in ("orchestration", "instrumentation", "character", "description") if h in hdrs), "")
                for row in tbl["rows"]:
                    cue_name = row.get(label_col, "Fanfare").strip()
                    if not cue_name:
                        continue
                    trig = row.get("trigger", "")
                    dur = _parse_duration_sec(row.get("length", row.get("duration", "4 s")), default=4.0)
                    orch = row.get(orch_col, "") if orch_col else ""
                    bpm_tier = _parse_bpm(orch, base_bpm) or base_bpm
                    cat = "transition" if any(w in cue_name.lower() for w in ("transition", "portal", "enter", "intro")) else "fanfare"
                    add_asset(
                        slug=slugify(cue_name),
                        name=cue_name if "fanfare" in cue_name.lower() or cat == "transition" else f"{cue_name} Fanfare",
                        category=cat,
                        engine="ace_flash",
                        derivation_mode="abc_adapted",
                        prompt=clean_audio_prompt(
                            f"{cue_name} celebratory game cue ({trig}) for {game_title}. {orch}. {theme_anchor}{dont_suffix}"
                        ),
                        lyrics_tags="[Instrumental] [Fanfare]" if cat == "fanfare" else "[Instrumental] [Cue]",
                        abc_score="",
                        duration_sec=dur,
                        bpm=bpm_tier,
                        keyscale=base_key,
                        timesignature="4",
                        is_loop=False,
                        crossfade_sec=0.0,
                        target_lufs=bible["target_lufs_mobile"],
                        trigger=trig or cue_name,
                        implementation_notes="Duck backing music -6 dB during playback.",
                    )

    # 8. Parse Sound Effects Manifest (tables first, then numbered/bulleted lists)
    if sfx_sec:
        sfx_added = 0
        for tbl in _parse_markdown_tables(sfx_sec):
            hdrs = tbl["headers"]
            name_col = next((h for h in hdrs if "sfx" in h or "event" in h or "name" in h), None)
            if name_col and ("trigger" in hdrs or "character" in hdrs or "description" in hdrs):
                for row in tbl["rows"]:
                    raw_name = row.get(name_col, "").strip().strip("`")
                    if not raw_name:
                        continue
                    trig = row.get("trigger", "")
                    char = row.get("character", row.get("description", ""))
                    dur = _parse_duration_sec(row.get("length", row.get("duration", "1.0 s")), default=1.0)
                    notes = row.get("notes", row.get("implementation", "")).strip()
                    add_asset(
                        slug=slugify(raw_name),
                        name=raw_name,
                        category="sfx",
                        engine="tangoflux",
                        derivation_mode="independent",
                        prompt=clean_audio_prompt(
                            f"{game_title} game SFX ({theme_short or game_title}): {char}. Clean studio sound effect."
                        ),
                        lyrics_tags="",
                        abc_score="",
                        duration_sec=dur,
                        bpm=None,
                        keyscale=None,
                        timesignature="4",
                        is_loop=False,
                        crossfade_sec=0.0,
                        target_lufs=bible["target_lufs_mobile"],
                        trigger=trig,
                        implementation_notes=notes,
                    )
                    sfx_added += 1

        if sfx_added == 0:
            for item in _extract_numbered_or_bulleted_sfx(sfx_sec):
                raw_name = item["name"]
                dur = _parse_duration_sec(item["raw"], default=0.8)
                char = clean_audio_prompt(item["character"])
                trig = item["trigger"]
                add_asset(
                    slug=slugify(f"sfx-{raw_name}") if not raw_name.lower().startswith("sfx") else slugify(raw_name),
                    name=raw_name,
                    category="sfx",
                    engine="tangoflux",
                    derivation_mode="independent",
                    prompt=clean_audio_prompt(
                        f"{game_title} game SFX ({theme_short or game_title}): {char}. Clean studio sound effect."
                    ),
                    lyrics_tags="",
                    abc_score="",
                    duration_sec=dur,
                    bpm=None,
                    keyscale=None,
                    timesignature="4",
                    is_loop=False,
                    crossfade_sec=0.0,
                    target_lufs=bible["target_lufs_mobile"],
                    trigger=trig,
                    implementation_notes="",
                )

    # 8b. General Audio Asset Table extraction (handles multi-table manifests like
    #     "Music & Stingers", "Vehicle & Combat SFX", "Creature Splat Signatures", etc.)
    if audio_section:
        _ID_COL_RE = re.compile(
            r"\b(?:asset\s*id|asset|sfx\s*name|sfx|track\s*id|track|sound\s*id|sound|cue|event|name|title|id)\b",
            re.I,
        )
        _DETAIL_COL_RE = re.compile(
            r"(?:description|character|orchestration|instrumentation|trigger|usage|duration|length|loop|notes|prompt|category|type)",
            re.I,
        )
        _NON_AUDIO_FILE_RE = re.compile(r"\.(?:glb|gltf|png|jpg|jpeg|fbx|obj|ttf|otf|gd|gdshader|tscn)\b", re.I)

        for tbl in _parse_markdown_tables(audio_section):
            hdrs = tbl["headers"]
            # Skip style-bible metadata and non-audio architecture tables
            if ("layer" in hdrs and "instruments" in hdrs) or (
                "game state" in hdrs and "mood" in hdrs
            ) or ("priority" in hdrs and "element" in hdrs):
                continue
            if any("autoload" in h or "scene" in h for h in hdrs):
                continue
            if "file" in hdrs and "size" in hdrs:
                continue

            name_col = next((h for h in hdrs if _ID_COL_RE.search(h)), None)
            if not name_col:
                continue
            other_hdrs = [h for h in hdrs if h != name_col]
            if not any(_DETAIL_COL_RE.search(h) for h in other_hdrs):
                continue
            # Skip tables whose first column looks like 3D/texture filenames
            sample_vals = [r.get(name_col, "") for r in tbl["rows"][:5]]
            if sample_vals and all(_NON_AUDIO_FILE_RE.search(v) for v in sample_vals if v.strip()):
                continue

            tbl_heading_low = str(tbl.get("heading") or "").lower()
            heading_is_music = (
                any(k in tbl_heading_low for k in ("music", "stinger", "bgm", "soundtrack", "score", "fanfare"))
                and not any(k in tbl_heading_low for k in ("sfx", "foley", "sound effect"))
            )
            heading_is_sfx = any(
                k in tbl_heading_low
                for k in ("sfx", "foley", "sound effect", "splat", "ui feedback", "vehicle", "combat sfx", "ambien")
            )

            dur_col = next((h for h in hdrs if "duration" in h or "length" in h or "tempo" in h), None)
            loop_col = next((h for h in hdrs if "loop" in h), None)
            desc_col = next(
                (h for h in hdrs if any(k in h for k in ("description", "character", "orchestration", "instrumentation", "prompt"))),
                None,
            )
            trig_col = next((h for h in hdrs if "trigger" in h or "usage" in h), None)
            cat_col = next((h for h in hdrs if "category" in h or "type" in h), None)
            notes_col = next((h for h in hdrs if "notes" in h or "implementation" in h), None)

            for row in tbl["rows"]:
                raw_name = _clean_heading_text(row.get(name_col, "")).strip()
                if not raw_name or raw_name.lower() in ("total", "summary", "—", "-"):
                    continue
                if _NON_AUDIO_FILE_RE.search(raw_name):
                    continue
                row_slug = slugify(raw_name)
                if row_slug in seen_slugs:
                    continue

                desc = row.get(desc_col, "").strip() if desc_col else ""
                trig = row.get(trig_col, "").strip() if trig_col else ""
                dur_raw = row.get(dur_col, "").strip() if dur_col else ""
                loop_raw = row.get(loop_col, "").strip().lower() if loop_col else ""
                cat_raw = row.get(cat_col, "").strip().lower() if cat_col else ""
                notes = row.get(notes_col, "").strip() if notes_col else ""

                name_low = raw_name.lower()
                combined_low = f"{name_low} {desc.lower()} {trig.lower()}"

                # Decide music vs sfx: row category > prefix override > table heading > keyword fallback
                if name_low.startswith(("bgm_", "mus_", "music_")):
                    is_music = True
                elif name_low.startswith(("sfx_", "ped_", "ui_")):
                    is_music = False
                elif cat_raw and any(k in cat_raw for k in ("music", "bgm", "fanfare", "stinger", "transition", "exploration", "combat_loop")):
                    is_music = True
                elif cat_raw and any(k in cat_raw for k in ("sfx", "foley", "ui", "sound")):
                    is_music = False
                elif heading_is_music:
                    is_music = True
                elif heading_is_sfx:
                    is_music = False
                else:
                    is_music = any(k in name_low for k in ("theme", "bgm", "fanfare", "stinger")) and not any(
                        k in name_low for k in ("click", "beep", "tick", "crash", "explosion", "splat", "engine", "tire", "screech", "roar", "shatter")
                    )

                if loop_raw in ("yes", "true", "y", "loop", "seamless") or "seamless" in loop_raw:
                    is_loop = True
                elif loop_raw in ("no", "false", "n"):
                    is_loop = False
                else:
                    is_loop = "loop" in name_low or "seamless" in desc.lower()

                parsed_dur = _parse_duration_sec(dur_raw, default=0.0) if dur_raw else 0.0

                if is_music:
                    if is_loop:
                        is_combat_row = any(
                            k in combined_low for k in ("race", "combat", "boss", "battle", "chase", "danger", "action", "intense")
                        )
                        category = "combat_loop" if is_combat_row else "exploration_loop"
                    elif any(
                        k in combined_low for k in ("victory", "win", "fanfare", "level", "triumph", "quest", "achieve")
                    ):
                        category = "fanfare"
                    else:
                        category = "transition"

                    has_foundation = any(a.get("derivation_mode") == "foundation" for a in assets)
                    derivation_mode = "foundation" if (is_loop and not has_foundation) else "abc_adapted"

                    bpm_row = _parse_bpm(f"{dur_raw} {desc}", base_bpm) or base_bpm
                    key_row = _parse_key(f"{dur_raw} {desc}", base_key) or base_key
                    if is_loop:
                        dur = parsed_dur if parsed_dur >= 10.0 else (90.0 if derivation_mode == "foundation" else 30.0)
                    else:
                        dur = parsed_dur if parsed_dur > 0.05 else 4.0

                    prompt_text = desc or f"{raw_name} ({trig})" if trig else raw_name
                    add_asset(
                        slug=row_slug,
                        name=raw_name,
                        category=category,
                        engine="ace_flash",
                        derivation_mode=derivation_mode,
                        prompt=clean_audio_prompt(prompt_text),
                        lyrics_tags="[Instrumental] [Seamless Loop]" if is_loop else ("[Instrumental] [Fanfare]" if category == "fanfare" else "[Instrumental] [Cue]"),
                        abc_score="",
                        duration_sec=dur,
                        bpm=bpm_row,
                        keyscale=key_row,
                        timesignature=_parse_timesig(f"{dur_raw} {desc}", "4"),
                        is_loop=is_loop,
                        crossfade_sec=2.0 if is_loop else 0.0,
                        target_lufs=bible["target_lufs_mobile"],
                        trigger=trig or raw_name,
                        implementation_notes=notes,
                    )
                else:
                    dur = parsed_dur if parsed_dur > 0.05 else (2.0 if is_loop else 0.8)
                    sfx_desc = clean_audio_prompt(desc) if desc else raw_name
                    prompt_text = f"{game_title} game SFX ({theme_short or game_title}): {sfx_desc}. Clean studio sound effect."
                    if trig:
                        prompt_text = f"{prompt_text} Trigger: {trig}."
                    add_asset(
                        slug=row_slug,
                        name=raw_name,
                        category="sfx",
                        engine="tangoflux",
                        derivation_mode="independent",
                        prompt=clean_audio_prompt(prompt_text),
                        lyrics_tags="",
                        abc_score="",
                        duration_sec=dur,
                        bpm=None,
                        keyscale=None,
                        timesignature="4",
                        is_loop=is_loop,
                        crossfade_sec=0.25 if is_loop else 0.0,
                        target_lufs=bible["target_lufs_mobile"],
                        trigger=trig or raw_name,
                        implementation_notes=notes,
                    )

    # 9. Sparse GDD fallback - propose a complete universal indie game audio suite
    has_explicit_manifest = bool(assets)
    if not assets:
        warnings.append(
            "No explicit Audio Design section found in GDD; generated a standard indie game audio suite."
        )
        assets = build_default_game_manifest(
            game_title, theme or theme_anchor, base_key, base_bpm, bible["target_lufs_mobile"]
        )

    # Ensure exactly one foundation asset exists
    if not any(a["derivation_mode"] == "foundation" for a in assets):
        for cat_pref in ("exploration_loop", "combat_loop"):
            match = next((a for a in assets if a["category"] == cat_pref), None)
            if match is not None:
                match["derivation_mode"] = "foundation"
                break
        else:
            assets[0]["derivation_mode"] = "foundation"

    result = {
        "name": game_title,
        "theme": theme,
        "style_bible": bible,
        "assets": assets,
        "warnings": warnings,
        "has_explicit_manifest": has_explicit_manifest,
    }
    return apply_creative_direction_to_result(result, creative_direction)


def build_default_game_manifest(
    game_title: str,
    style_desc: str = "",
    keyscale: str = "C major",
    bpm: int = 110,
    target_lufs: float = -16.0,
) -> list[dict[str, Any]]:
    """Build a universal indie game audio suite for blank or sparse-GDD projects."""
    desc = style_desc or f"Cohesive indie game soundtrack for {game_title}"
    items = [
        ("exploration-loop", "Exploration Loop", "exploration_loop", "ace_flash", "foundation", 90.0, True, f"Main world exploration seamless loop for {game_title}. {desc}", "Overworld & exploration"),
        ("combat-boss-loop", "Combat / Boss Loop", "combat_loop", "ace_flash", "abc_adapted", 45.0, True, f"High-intensity combat and boss battle loop derived from exploration motif for {game_title}. {desc}", "Active combat or boss encounter"),
        ("area-transition", "Area Transition Sting", "transition", "ace_flash", "abc_adapted", 4.0, False, f"Atmospheric musical transition sting for entering a new region in {game_title}. {desc}", "Region or scene change"),
        ("encounter-transition", "Boss Encounter Intro", "transition", "ace_flash", "abc_adapted", 5.0, False, f"Dramatic rising transition sting heralding a boss encounter in {game_title}. {desc}", "Boss encounter begins"),
        ("level-up-fanfare", "Level-Up Fanfare", "fanfare", "ace_flash", "abc_adapted", 3.5, False, f"Bright uplifting level-up fanfare derived from main theme for {game_title}. {desc}", "Player levels up"),
        ("victory-fanfare", "Victory / Stage Clear Fanfare", "fanfare", "ace_flash", "abc_adapted", 7.0, False, f"Triumphant stage clear and boss victory fanfare for {game_title}. {desc}", "Quest or boss completed"),
        ("sfx-ui-confirm", "SFX_UI_Confirm", "sfx", "tangoflux", "independent", 0.35, False, "Crisp warm tactile UI button confirmation chime.", "Menu option confirmed"),
        ("sfx-ui-hover", "SFX_UI_Hover", "sfx", "tangoflux", "independent", 0.2, False, "Subtle soft wooden/crystalline UI focus hover tick.", "Cursor moves over UI item"),
        ("sfx-footstep-stone", "SFX_Footstep_Stone", "sfx", "tangoflux", "independent", 0.4, False, "Clean grounded stone footstep foley transient, dry studio recording.", "Player steps on stone"),
        ("sfx-attack-impact", "SFX_Attack_Impact", "sfx", "tangoflux", "independent", 0.6, False, "Punchy melee weapon strike whoosh and crisp impact hit.", "Player attack connects"),
        ("sfx-item-pickup", "SFX_Item_Pickup", "sfx", "tangoflux", "independent", 0.8, False, "Sparkling melodic chime and soft shimmer for collecting an item.", "Player collects loot or relic"),
    ]
    result = []
    for idx, (slug, name, cat, eng, mode, dur, is_loop, prompt, trig) in enumerate(items):
        result.append(
            {
                "order_index": idx,
                "slug": slug,
                "name": name,
                "category": cat,
                "engine": eng,
                "derivation_mode": mode,
                "prompt": prompt,
                "lyrics_tags": "[Instrumental] [Seamless Loop]" if is_loop else ("[Instrumental] [Fanfare]" if cat == "fanfare" else ("[Instrumental] [Cue]" if eng == "ace_flash" else "")),
                "abc_score": "",
                "duration_sec": dur,
                "bpm": bpm if eng == "ace_flash" else None,
                "keyscale": keyscale if eng == "ace_flash" else None,
                "timesignature": "4",
                "is_loop": is_loop,
                "crossfade_sec": 2.0 if is_loop else 0.0,
                "target_lufs": target_lufs,
                "trigger": trig,
                "implementation_notes": "",
            }
        )
    return result
