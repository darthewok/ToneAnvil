# ToneAnvil

**Local-First Indie Game Audio Studio - turn a Game Design Document (GDD) into a cohesive, engine-ready game audio pack.**

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/Frontend-React%2019%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![FFmpeg](https://img.shields.io/badge/DSP-FFmpeg-007808?logo=ffmpeg&logoColor=white)
![Local Audio](https://img.shields.io/badge/Audio-100%25%20Local-navy)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

ToneAnvil helps solo developers and small indie teams go from a plain-text Game Design Document (`.md`, `.txt`, `.pdf`, `.docx`) to a mastered, consistent pack of music loops, combat themes, transitions, fanfares, and UI/foley SFX - with **zero cloud audio API fees**.

![ToneAnvil Architecture Flow](docs/toneanvil_architecture_flow.png)

---

## The Problem It Solves

Generating AI game audio one prompt at a time produces a **"Frankenstein audio pack"**:

- **Keys and tempos drift** from one track to the next.
- **Instrumentation clashes** across exploration, combat, and victory cues.
- **Loop seams click or cut mid-bar**, making tracks unusable in a game engine without manual DAW surgery.
- **Loudness jumps wildly** between background music, fanfares, and sound effects.
- **Per-generation cloud fees** add up fast during iteration.
- **Missing engine metadata** forces you to manually track BPM, loop flags, triggers, and ducking notes in spreadsheets.

ToneAnvil treats game audio as a **single coherent system** anchored to your game's design document and a locked musical motif.

---

## How ToneAnvil Solves It

1. **GDD → Audio Style Bible + 5-Category Asset Manifest**  
   Import a `.md`, `.txt`, `.pdf`, `.docx`, or pasted GDD. ToneAnvil extracts one shared **Audio Style Bible** (theme, instrumentation layers, do's & don'ts, mood zones, key/BPM, target LUFS, mix priorities, and engine implementation notes) plus a structured manifest across 5 universal game audio categories:
   - `Exploration Loop` (`music/`)
   - `Combat / Boss Loop` (`music/`)
   - `Level-Up / Victory Fanfare` (`cues/`)
   - `Transitions` (`cues/`)
   - `UI & Foley SFX` (`sfx/`)

2. **ABC Score Conditioning ("Lock as Foundation")**  
   Generate 2–3 Main Theme / Exploration variations locally with **ACE Music V1 Flash**. It outputs both 48 kHz stereo audio and an editable **ABC musical score** (melody, chords, key, tempo, meter). Audition takes with a **Loop Seam Preview** button (jumps to `duration_sec - 3.0s`), pick your favorite, and click **Lock as Foundation**. Every derived cue - combat themes, boss transitions, victory fanfares - adapts that locked ABC score and Style Bible (for example, transposing D major at 96 BPM → D minor at 132 BPM) so the entire soundtrack shares real musical DNA.

3. **Dual Local Audio Engines on One Sequential GPU Queue**  
   **ACE Music V1 Flash** handles musical loops, transitions, and fanfares, while **TangoFlux** handles UI & foley SFX. A **single sequential GPU job queue** coordinates both engines with automatic VRAM unloading so they never compete for GPU memory.

4. **Automated FFmpeg DSP Mastering**  
   Every generated take passes through `audio_dsp.py`:
   - **Loop mode (`is_loop = true`)**: Generates `duration_sec + crossfade_sec` (beat-aligned when `bpm` is set) and crossfades the tail over the head with an equal-power `qsin` curve for seamless looping.
   - **One-shot mode (`is_loop = false`)**: Trims/pads cleanly to target duration with an anti-click 8 ms fade-in and configurable tail fade-out.
   - **Loudness normalization**: Two-pass BS.1770 FFmpeg `loudnorm` targeting `-16` LUFS (mobile/handheld) or `-14` LUFS (desktop/console) with `-1.0 dBFS` true peak.

5. **Engine-Ready Deliverables Export**  
   Publish directly to a local folder (`exports/<project_slug>/` or any custom path such as your Godot/Unity/Unreal `assets/` directory) or download a one-click ZIP archive containing mastered 48 kHz 24-bit WAVs, 44.1 kHz MP3s, optional M4A/AAC, `.abc` notation files, `audio_manifest.json`, and `style_bible.json`.

---

## System Architecture

```mermaid
flowchart LR
    UI["Frontend (React 19 + Vite + WaveSurfer.js)"] -->|REST + SSE| API["FastAPI Backend (:4210)"]
    API --> DB[("SQLite / SQLModel")]
    API --> GDD["GDD Parser (.md/.txt/.pdf/.docx)"]
    GDD --> LLM["Unified LLM Layer\nOllama / LM Studio / Gemini / OpenAI / Anthropic / Offline Fallback"]
    API --> Q["Sequential GPU Job Queue"]
    Q -->|Music & Cues + ABC Score| ACE["ACE Music V1 Flash (:23765)"]
    Q -->|UI & Foley SFX| TF["TangoFlux Subprocess Worker\n(Lazy-load + VRAM Unload)"]
    ACE --> DSP["FFmpeg DSP Pipeline\nLoop Crossfade + 2-Pass Loudnorm"]
    TF --> DSP
    DSP --> EXP["Deliverables Pack\nmusic/ cues/ sfx/ scores/ JSON + ZIP"]
```

### Repository Structure

```text
ToneAnvil_v1.1/
├── app_start.bat                  # One-click Windows launcher (ACE Flash + FastAPI + browser)
├── app_stop.bat                   # Clean shutdown & VRAM release
├── local.env.example              # Template for local engine paths & optional overrides
├── PLAN.md                        # Detailed studio design notes
├── docs/
│   └── toneanvil_architecture_flow.png
├── samples/
│   ├── emberveil_chronicles_gdd.md # Sample indie fantasy RPG GDD
│   └── cog_and_crown_gdd.md        # Sample steampunk/strategy GDD
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                # FastAPI app, static UI mount, health check
│   │   ├── config.py              # Paths, ports (4210 / 23765), env overrides
│   │   ├── db.py                  # SQLModel tables (Project, AudioAsset, AudioTake, AppSettings)
│   │   ├── routes/                # projects, assets, jobs (SSE), settings
│   │   └── services/              # gdd_parser, llm_client, ace_client, tangoflux_worker, audio_dsp, publisher, job_queue
│   └── tests/                     # pytest unit & integration tests
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   └── src/                       # React 19 UI, WaveSurfer.js player, Studio workbench
├── data/                          # Runtime SQLite DB & takes (gitignored)
├── exports/                       # Default exported audio packs (gitignored)
└── tmp/                           # Runtime logs & PID files (gitignored)
```

---

## Audio Models & AI Stack

### ACE Music V1 Flash (Music Loops, Transitions & Fanfares)
- **Output**: 48 kHz stereo audio **plus** native editable **ABC musical notation**.
- **Role**: Exploration/main theme variations, combat & boss loops, transitions, and victory/level-up fanfares.
- **How it runs**: Local HTTP service (`acemusic.exe`) on `http://127.0.0.1:23765`, started automatically by `app_start.bat` with:
  ```text
  acemusic service start --backend pytorch --lm-backend nanovllm --bits 4
  ```
- **Why it fits ToneAnvil**: Generating an editable ABC score alongside the audio enables motif-preserving adaptation across tracks instead of rolling the dice on disconnected text prompts.

### TangoFlux (`declare-lab/TangoFlux`) (UI & Foley SFX)
- **Output**: 44.1 kHz stereo audio, up to 30 seconds per clip.
- **Role**: Menu clicks, footsteps, weapon impacts, pickups, ambient textures, and environmental foley.
- **How it runs**: Isolated persistent Python subprocess worker (via `TONEANVIL_TANGOFLUX_PYTHON`, `backend/.venv-tangoflux`, or `ACE_REPO/.venv`) - or in-process if `tangoflux` and `torch` are installed in `backend/.venv`.
- **VRAM discipline**: Lazy-loads only when an SFX job runs and automatically unloads before ACE Flash runs or after idle timeout (configurable `auto` | `cuda` | `cpu` device selection in **Settings**).
- You can toggle any individual asset row between `ACE Flash` and `TangoFlux` at any time.

### Unified LLM Layer (Optional - Built-in Offline Fallback Included)
Configure in the **Settings** drawer (with **Test Connection** and local VRAM unload controls):
- **Local**: Ollama (`http://localhost:11434/v1`), LM Studio (`http://localhost:1234/v1`), or any OpenAI-compatible server.
- **BYOK Cloud**: Google Gemini, OpenAI, or Anthropic.
- **Offline Fallback**: Deterministic built-in GDD parser and ABC score adapter - ToneAnvil works out of the box even with no LLM configured.

---

## System Requirements

| Requirement | Minimum | Recommended |
|---|---|---|
| **OS** | Windows 10/11 (64-bit) for `.bat` launchers (Linux/macOS supported via manual commands) | Windows 11 (64-bit) or Linux (64-bit) |
| **GPU & VRAM** | 8 GB VRAM CUDA or AMD ROCm GPU for ACE Flash (TangoFlux can fall back to CPU) | 12–16 GB+ VRAM NVIDIA CUDA or AMD ROCm GPU |
| **System RAM** | 16 GB | 32 GB |
| **Storage** | 15 GB free (model weights + environments + exports) | 20 GB+ free on SSD |
| **Python** | 3.11+ | 3.11 or 3.12 |
| **Node.js / pnpm** | Node.js 20+ (npm or pnpm) | Node.js 20+ with pnpm |
| **Audio DSP** | `ffmpeg` & `ffprobe` on `PATH` | Latest stable FFmpeg |
| **Local Engines** | ACE Music V1 Flash (`acemusic`) | ACE Music V1 Flash + dedicated TangoFlux venv |

> **Multi-GPU note:** On dual-GPU systems (e.g., integrated GPU at index `0` + discrete AMD/NVIDIA GPU at index `1`), set `HIP_VISIBLE_DEVICES=1` or `CUDA_VISIBLE_DEVICES=0` in your `local.env`. TangoFlux's `auto` mode automatically selects the GPU with the largest VRAM.

---

## Installation & Quick Start

### 1. Prerequisites
Ensure Python 3.11+, Node.js 20+, `pnpm`, and `ffmpeg` are installed and available on your `PATH`:

```powershell
python --version
node --version
pnpm --version
ffmpeg -version
```

### 2. Clone & Configure Environment
```powershell
git clone https://github.com/darthewok/ToneAnvil.git ToneAnvil
cd ToneAnvil
copy local.env.example local.env
```

Edit `local.env` with your local paths to **ACE Music V1 Flash** and (optionally) your **TangoFlux** Python environment:

```ini
TONEANVIL_ACE_REPO=C:\path\to\ACE-Music-V1-Flash-main
TONEANVIL_TANGOFLUX_PYTHON=C:\path\to\ToneAnvil\backend\.venv-tangoflux\Scripts\python.exe
```

> **Note:** On multi-GPU AMD ROCm machines, uncomment `HIP_VISIBLE_DEVICES=1` in `local.env`. Leave it commented on single-GPU rigs.

### 3. Install Backend Dependencies
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cd ..
```

### 4. Install & Build Frontend
```powershell
cd frontend
pnpm install
pnpm build
cd ..
```

### 5. Set Up Local Audio Engines
- **ACE Music V1 Flash**: Install/build `ACE-Music-V1-Flash` so `target\release\acemusic.exe` and its `.venv` exist at `TONEANVIL_ACE_REPO`. If `acemusic.exe` isn't found yet, ToneAnvil still launches and shows ACE Flash as offline in the UI until configured.
- **TangoFlux (optional, for local SFX)**: Install `tangoflux`, `torch`, `soundfile`, and `numpy` in a dedicated `backend\.venv-tangoflux` environment (or point `TONEANVIL_TANGOFLUX_PYTHON` to an existing venv). Keep the main FastAPI venv lean so TangoFlux can cleanly release 100% of VRAM on unload.

### 6. Launch & Stop
**Windows (recommended):**
```powershell
.\app_start.bat   # Starts ACE Flash (if installed) + FastAPI (:4210) + opens browser
.\app_stop.bat    # Cleanly stops FastAPI + ACE Flash and frees VRAM
```

**Manual start (Windows / Linux / macOS):**
```bash
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 4210
```
Then open `http://127.0.0.1:4210`.

---

## Usage Guide

1. **Create a Project & Import a GDD**  
   Open **New Project** and upload or paste a Game Design Document (try the included `samples/emberveil_chronicles_gdd.md` or `samples/cog_and_crown_gdd.md`). ToneAnvil parses it into an editable **Audio Style Bible** and a 5-category **Asset Manifest**.
2. **Configure Your LLM (Optional)**  
   Open the **Settings** drawer to connect Ollama, LM Studio, Gemini, OpenAI, or Anthropic - or leave it blank to use the deterministic offline parser and ABC adapter. Run **Test Connection** to verify.
3. **Generate & Lock Your Musical Foundation**  
   Generate 2–3 **Exploration Loop** / Main Theme variations via ACE Music V1 Flash. Audition each take in the WaveSurfer player, check the seamless transition using **Loop Seam Preview**, edit the **ABC score** if desired, and click **Lock as Foundation**.
4. **Adapt & Generate Derived Music + SFX**  
   Generate **Combat/Boss Loops**, **Transitions**, and **Fanfares** adapted from your locked Foundation ABC score, plus **UI & Foley SFX** via TangoFlux. Toggle any row between `ACE Flash` and `TangoFlux`, or batch-generate directly into the sequential GPU queue with live SSE progress.
5. **Review Mastering & Loop Settings**  
   Fine-tune `duration_sec`, `is_loop`, `crossfade_sec`, `target_lufs`, `bpm`, `keyscale`, and `implementation_notes` per asset. Re-run any take without affecting locked tracks.
6. **Publish Your Deliverables Pack**  
   Click **Publish** to write directly to `exports/<project_slug>/` (or a custom engine folder) or download a ZIP pack structured like this:

```text
<project_slug>/
├── music/                  # Exploration & Combat/Boss loops (48 kHz 24-bit WAV + MP3/AAC)
├── cues/                   # Transitions & Level-Up / Victory fanfares
├── sfx/                    # UI & Foley sound effects
├── scores/                 # .abc notation files (Foundation + adapted cues)
├── audio_manifest.json     # Full machine-readable integration manifest
└── style_bible.json        # Parsed & edited Audio Style Bible
```

---

## Testing

Run the backend unit and integration tests from `backend/`:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

---

## License

Released under the [MIT License](LICENSE).

---

*Built for indie developers who want cohesive, shippable game audio without wrestling disconnected prompts or monthly audio bills.*
