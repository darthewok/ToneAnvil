# ToneAnvil — Architecture & Studio Overview

> **Indie Game Audio Studio**: ToneAnvil helps solo developers and small indie teams turn a Game Design Document (GDD) into a cohesive, game-ready audio pack — complete with an Audio Style Bible, ABC-conditioned music loops, transitions, fanfares, and local UI & Foley SFX.

---

## 1. Universal Game Audio Categories

Every project organizes assets into 5 universal video game audio categories:

1. **Exploration Loop** (`exploration_loop`) — Overworld, town, or ambient loops (ACE Music V1 Flash, exported to `music/`)
2. **Combat / Boss Loop** (`combat_loop`) — Battle, chase, and boss themes derived from the Exploration motif (ACE Music V1 Flash, exported to `music/`)
3. **Level-Up / Victory Fanfare** (`fanfare`) — Level-up, quest completion, and boss victory flourishes (ACE Music V1 Flash, exported to `cues/`)
4. **Transitions** (`transition`) — Area transitions, encounter intros, and musical stings (ACE Music V1 Flash, exported to `cues/`)
5. **UI & Foley SFX** (`sfx`) — Menu interactions, footsteps, impacts, pickups, and environmental foley (TangoFlux, exported to `sfx/`)

---

## 2. Core Audio Architecture

### 2.1 Dual Local Audio Engines (Zero Audio BYOK)

1. **ACE Music V1 Flash (`http://127.0.0.1:23765`)** — Musical loops, transitions, and fanfares (48 kHz stereo).
   - **Cohesion Pipeline (ABC Score Conditioning)**:
     1. Generate **2–3 Exploration / Main Theme variations** via `POST /api/sessions` with `batch: 3, abc: true`. ACE Flash outputs both 48 kHz stereo audio and an editable **ABC musical score** (melody, chords, key, tempo, meter).
     2. Audition variations (with seamless loop seam preview) and click **Lock as Foundation**.
     3. For every derived musical asset (Combat/Boss Loops, Transitions, Level-Up / Victory Fanfares), the LLM or built-in adapter transforms the Foundation's `abc_score` + Audio Style Bible into an adapted ABC score (e.g., transposing D major → D minor, shifting 96 → 132 BPM, preserving the signature motif) + refined prompt caption.
2. **TangoFlux (`declare-lab/TangoFlux`)** — Self-contained local Python/PyTorch worker for non-musical foley & UI SFX (44.1 kHz stereo up to 30s).
   - Every asset row lets you toggle between `ACE Flash` and `TangoFlux` at any time.

### 2.2 Sequential GPU Job Queue

- The backend enforces a **single sequential GPU job queue** so ACE Flash and TangoFlux never compete for VRAM simultaneously.
- TangoFlux lazy-loads on demand and unloads automatically when ACE Flash runs or after an idle timeout (with `auto` | `cuda` | `cpu` selection in Settings).

---

## 3. Unified AI (LLM) Layer — Local & BYOK

Accessible via the **Settings** drawer with **Test Connection** and local VRAM unload controls:
- **Local**: Ollama (`http://localhost:11434/v1`), LM Studio (`http://localhost:1234/v1`), or any OpenAI-compatible endpoint.
- **BYOK Cloud**: Google Gemini, OpenAI, Anthropic.
- **Offline Fallback**: Deterministic built-in GDD parser and ABC score adapter when no LLM is configured.

### LLM Tasks
1. **GDD Parsing → Audio Style Bible + Asset Manifest**:
   - Supports `.md`, `.txt`, `.pdf` (`pypdf`), `.docx` (`python-docx`), and pasted text.
   - Extracts:
     - **Audio Style Bible**: game title, theme, art/audio direction, instrumentation layers (melodic, harmonic, power, texture), do's & don'ts, mood zones (key & BPM), mix priorities, target loudness (LUFS), and engine **Implementation Notes** (ducking, spatialization, randomization hints).
     - **Asset Manifest**: complete structured list across all 5 categories with `slug`, `name`, `category`, `engine`, `derivation_mode`, `prompt`, `lyrics_tags`, `duration_sec`, `bpm`, `keyscale`, `timesignature`, `is_loop`, `crossfade_sec`, `target_lufs`, `trigger`, and `implementation_notes`.
   - Handles both detailed audio GDDs (like `samples/emberveil_chronicles_gdd.md`) and sparse GDDs (proposing a complete starter indie game audio suite via `build_default_game_manifest`).
2. **Foundation ABC Adaptation**:
   - Given the locked Main Theme `abc_score`, Style Bible, and target asset spec, generates a musically coherent adapted `abc_score` + refined caption + instrumental tags.

---

## 4. FFmpeg DSP Pipeline (Looping, Duration, Loudness)

Every generated take passes through `audio_dsp.py` using `ffmpeg`:
1. **Loop Mode (`is_loop = true`)**:
   - Generates `duration_sec + crossfade_sec` (beat-aligned when `bpm` is set).
   - Crossfades the tail over the head (`qsin` equal-power curve) for click-free seamless looping at exact `duration_sec`.
   - Frontend WaveSurfer player provides a **Loop Seam Preview** button seeking to `duration_sec - 3.0s`.
2. **One-Shot Mode (`is_loop = false`)**:
   - Trims or pads cleanly to `duration_sec` with an anti-click 8 ms fade-in and configurable tail fade-out.
3. **Loudness & Delivery Mastering**:
   - Two-pass FFmpeg `loudnorm` targeting `target_lufs` (−16 LUFS mobile/handheld / −14 LUFS desktop/console, −1.0 dBFS true peak).
   - Exports 48 kHz 24-bit PCM `.wav` master + 44.1 kHz `.mp3` + optional `.m4a` (AAC).

---

## 5. Deliverables Structure & Export

Publishing to a local folder (`ToneAnvil/exports/<project_slug>/` or a custom path) or downloading the ZIP pack produces a clean, engine-ready tree:

```text
<deliverables_folder>/
├── music/                  # Exploration & Combat/Boss loops (48kHz 24-bit WAV + MP3/AAC)
├── cues/                   # Transitions & Level-Up / Victory fanfares
├── sfx/                    # UI & Foley sound effects
├── scores/                 # .abc notation files (Foundation + adapted cues)
├── audio_manifest.json     # Full machine-readable integration manifest
└── style_bible.json        # Parsed/edited Audio Style Bible
```

---

## 6. Folder Structure (`ToneAnvil/`)

```text
ToneAnvil/
├── PLAN.md                       # Architecture & overview
├── app_start.bat                 # Start ACE Flash + FastAPI + open browser
├── app_stop.bat                  # Stop FastAPI + ACE Flash + free VRAM
├── samples/
│   └── emberveil_chronicles_gdd.md # Sample indie fantasy RPG GDD for demos & testing
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py               # FastAPI app, lifespan, static UI mount, health check
│   │   ├── config.py             # Paths, ports (4210 / 23765), defaults
│   │   ├── db.py                 # SQLite / SQLModel tables (Project, AudioAsset, AudioTake, AppSettings)
│   │   ├── routes/
│   │   │   ├── projects.py       # Project CRUD, GDD upload/re-parse, publish, ZIP export
│   │   │   ├── assets.py         # Asset CRUD, Foundation lock, ABC adaptation, Take management
│   │   │   ├── jobs.py           # Foundation & batch/single generation, cancel, SSE stream
│   │   │   └── settings.py       # LLM BYOK/Local config, test connection, engine health
│   │   └── services/
│   │       ├── gdd_parser.py     # .md / .txt / .pdf / .docx text extraction & heuristic parser
│   │       ├── llm_client.py     # Unified Gemini / OpenAI / Anthropic / Ollama-LMStudio client
│   │       ├── ace_client.py     # Async client for ACE Music V1 Flash (:23765)
│   │       ├── tangoflux_worker.py # Self-contained local TangoFlux SFX worker
│   │       ├── audio_dsp.py      # FFmpeg crossfade looping, trim/fade, 2-pass loudnorm
│   │       ├── publisher.py      # Deliverables folder writer + audio_manifest.json + ZIP
│   │       └── job_queue.py      # Sequential GPU job queue + SSE broadcaster
│   └── tests/                    # pytest unit & integration tests
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   └── src/
│       ├── styles/theme.css      # Bright ivory & navy editorial workbench palette
│       ├── api/                  # Typed API client + SSE progress hook
│       ├── components/           # TopBar, AudioPlayer, FoundationPicker, ManifestTable, etc.
│       └── pages/                # ProjectsPage, ProjectStudioPage
├── data/                         # SQLite DB (toneanvil.db) + raw/processed takes
├── exports/                      # Default local deliverables folder
└── tmp/                          # Runtime logs & PID files
```
