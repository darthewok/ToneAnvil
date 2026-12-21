"""Tests for Indie Game GDD parsing (Emberveil Chronicles, sparse GDD, invalid uploads, re-parse merge/replace)."""

from __future__ import annotations

from pathlib import Path

SAMPLE_GDD = Path(__file__).resolve().parents[2] / "samples" / "emberveil_chronicles_gdd.md"


def test_parse_emberveil_chronicles_gdd_upload(client):
    assert SAMPLE_GDD.exists(), f"Missing sample GDD at {SAMPLE_GDD}"
    content = SAMPLE_GDD.read_bytes()

    resp = client.post(
        "/api/projects/from-gdd",
        files={"file": (SAMPLE_GDD.name, content, "text/markdown")},
        data={"use_llm": "false"},
    )
    assert resp.status_code == 200
    body = resp.json()
    proj = body["project"]
    bible = proj["style_bible"]
    assets = proj["assets"]

    assert proj["name"] == "Emberveil Chronicles"
    assert "chamber-folk" in bible["art_audio_direction"].lower() or "orchestral" in bible["art_audio_direction"].lower()
    assert any("electronic drums" in d.lower() for d in bible["donts"])
    assert any("synth leads" in d.lower() for d in bible["donts"])
    assert len(bible["mood_zones"]) >= 3
    assert bible["mood_zones"][0]["key_centre"] == "D major"
    assert "96" in bible["mood_zones"][0]["tempo"]
    assert bible["target_lufs_mobile"] == -16.0
    assert bible["target_lufs_desktop"] == -14.0
    assert any("duck" in note.lower() for note in bible["implementation_notes"])

    names = [a["name"] for a in assets]
    by_slug = {a["slug"]: a for a in assets}

    # Exploration Loop (Foundation)
    exploration = next(a for a in assets if a["derivation_mode"] == "foundation")
    assert exploration["category"] == "exploration_loop"
    assert exploration["is_loop"] is True
    assert exploration["duration_sec"] >= 60.0
    assert exploration["bpm"] == 96
    assert exploration["keyscale"] == "D major"

    # Combat / Boss Loop in D minor 132 BPM
    combat = next(a for a in assets if a["category"] == "combat_loop")
    assert combat["is_loop"] is True
    assert combat["duration_sec"] >= 30.0
    assert combat["bpm"] == 132
    assert combat["keyscale"] == "D minor"

    # Transitions
    transitions = [a for a in assets if a["category"] == "transition"]
    assert len(transitions) == 2

    # Fanfares (Level-Up, Quest Complete, Boss Victory)
    fanfares = [a for a in assets if a["category"] == "fanfare"]
    assert len(fanfares) == 3

    # All 10 named SFX
    sfx_assets = [a for a in assets if a["category"] == "sfx"]
    assert len(sfx_assets) == 10
    assert "SFX_UI_Confirm" in names
    assert "SFX_Sword_Parry" in names
    assert "SFX_Shrine_Activate" in names
    assert all(a["engine"] == "tangoflux" for a in sfx_assets)
    assert by_slug["sfx-ui-confirm"]["duration_sec"] == 0.3


def test_gdd_upload_validation_and_sparse_fallback(client):
    # Unsupported extension
    bad = client.post(
        "/api/projects/from-gdd",
        files={"file": ("game.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad.status_code == 400
    assert "Unsupported file type" in bad.json()["detail"]

    # Empty text & no file
    empty = client.post("/api/projects/from-gdd", data={"text": "   "})
    assert empty.status_code == 400

    # Sparse GDD without Audio Design section
    sparse = client.post(
        "/api/projects/from-gdd",
        data={
            "text": "# Neon Drifters\n**Theme:** Cybernetic sky-pirates sailing through floating cloud-islands.\nCo-op action RPG with melee combos and airship upgrades.",
            "use_llm": "false",
        },
    )
    assert sparse.status_code == 200
    body = sparse.json()
    assert body["project"]["name"] == "Neon Drifters"
    assets = body["project"]["assets"]
    assert len(assets) >= 8
    assert {a["category"] for a in assets} == {
        "exploration_loop",
        "combat_loop",
        "fanfare",
        "transition",
        "sfx",
    }
    assert any("standard indie game audio suite" in w.lower() for w in body["parse_info"]["warnings"])


def test_reparse_preview_merge_and_replace(client):
    created = client.post(
        "/api/projects/from-gdd",
        data={"text": "# Test Adventure\n**Theme:** Sunken temple ruins\n", "use_llm": "false"},
    ).json()["project"]
    pid = created["id"]

    # Preview reparse with Emberveil GDD
    content = SAMPLE_GDD.read_bytes()
    prev = client.post(
        f"/api/projects/{pid}/reparse-gdd/preview",
        files={"file": (SAMPLE_GDD.name, content, "text/markdown")},
        data={"use_llm": "false"},
    )
    assert prev.status_code == 200
    pdata = prev.json()
    assert len(pdata["diff"]["to_add"]) > 0

    # Apply merge
    merged = client.post(
        f"/api/projects/{pid}/reparse-gdd/apply",
        json={
            "mode": "merge",
            "style_bible": pdata["style_bible"],
            "parsed_assets": pdata["parsed_assets"],
            "gdd_filename": pdata["gdd_filename"],
        },
    )
    assert merged.status_code == 200
    assert len(merged.json()["assets"]) > len(created["assets"])

    # Apply replace
    replaced = client.post(
        f"/api/projects/{pid}/reparse-gdd/apply",
        json={
            "mode": "replace",
            "style_bible": pdata["style_bible"],
            "parsed_assets": pdata["parsed_assets"],
        },
    )
    assert replaced.status_code == 200
    assert len(replaced.json()["assets"]) == len(pdata["parsed_assets"])


FRONTIER_EXCERPT = """# Dustlight Drifter

## 1. Game Overview
### Core Concept
**Game Title:** Dustlight Drifter
**Theme:** Sun-baked desert frontier — ancient canyon monoliths, clockwork automatons, and acoustic campfire warmth.

## 8. Audio Design

### Audio Style Guide
The audio identity of Dustlight Drifter is **Acoustic Frontier Orchestral** — warm desert strings fused with subtle analog clockwork textures.

**Instrumentation palette:**
- **Strings:** legato cello and viola beds for expanse; staccato violins for boss duel energy.
- **Brass:** muted trumpet and French horn swells for major discovery moments.
- **Percussion:** frame drums, brush snares, and whip-crack accents; driving taiko hits for combat.
- **Electronic textures:** warm analog synth pads, glassy mallet bells, and a low sub-bass drone.

**Mix priorities:** Music sits at -14 LUFS integrated during exploration; SFX bus peaks at -6 dBFS.

**Implementation note:** No licensed music, no vocals with lyrics.

### Music Requirements
The soundtrack is structured as an adaptive score with five distinct states, crossfaded over 0.8–1.2 seconds.

**1. Exploration Loop (Overworld)**
- Tempo: 92 BPM, 4/4, minor key (D minor).
- Length: 64-bar loop, seamlessly loopable.
- Arrangement: sparse — cello ostinato, muted trumpet motif, soft snare shuffle, and a low synth pad. Leaves headroom for SFX and exploration.
- Dynamic layer: a subtle high-string shimmer enters when entering canyon vistas, then fades after 2 seconds.

**2. Area Transition Sting**
- Triggered when entering a new desert zone.
- Adds a pulsing eighth-note arpeggio and a rising timpani roll, 4 s.

**3. Combat / Boss Loop (Automaton Duel)**
- Triggered when engaging a canyon guardian; crossfades from the exploration loop over 1.0 seconds.
- Tempo: 100 BPM, D minor, 32-bar seamless loop with full brass, driving timpani and the duel motif in augmentation.
- Retrigger stinger: a 2-second brass hit and cymbal swell when a boss enters phase 2.

**4. Level-Up Fanfare**
- Tempo lifts to 100 BPM, 4 s bright acoustic guitar and brass fanfare when the player levels up.

**5. Victory Fanfare**
- 6–8 second orchestral fanfare with timpani, cymbal swell, and full brass resolution upon clearing a dungeon.

**Audio budget:** Total music assets ≤ 12 MB compressed.

### Sound Effects Manifest (10 named SFX events)
1. **UI Confirm** — crisp wooden chime with a soft tactile click; 300 ms, plays on every menu confirm.
2. **UI Hover** — short parchment tick; 120 ms, plays on cursor hover.
3. **Footstep Sand** — soft dry crunch on desert sand; 350 ms, plays per player step.
4. **Sword Slash** — fast steel whoosh with desert wind tail; 400 ms, plays on melee swing.
5. **Shield Parry** — resonant bronze clang with bright shimmer; 600 ms, plays on timed parry.
6. **Clockwork Charge** — rising gear-whir and harmonic chime; 800 ms, plays when gadget charges.
7. **Level Up Chime** — ascending four-note harp arpeggio; 500 ms, plays on XP threshold.
8. **Checkpoint Lantern** — warm flame whoosh and resonant bell; 1.2 s, plays on checkpoint activation.
9. **Chest Unlock** — heavy brass latch click and warm shimmer; 1.4 s, plays when opening a relic chest.
10. **Boss Roar Impact** — deep sub-bass thud with stone debris; 900 ms, plays on boss slam.

**SFX budget:** Total SFX assets ≤ 6 MB compressed.
"""


def test_parse_frontier_gdd_durations_full_sfx_and_creative_direction(client):
    cd = "Acoustic nylon guitar and dusty hand percussion; no operatic strings"
    resp = client.post(
        "/api/projects/from-gdd",
        data={
            "text": FRONTIER_EXCERPT,
            "use_llm": "false",
            "creative_direction": cd,
        },
    )
    assert resp.status_code == 200, resp.text
    proj = resp.json()["project"]
    assets = proj["assets"]
    bible = proj["style_bible"]

    # Total 15 assets: 5 music + 10 SFX (and NO 'Audio budget' or 'SFX budget' asset!)
    assert len(assets) == 15, f"Expected 15 assets, got {len(assets)}: {[a['name'] for a in assets]}"
    assert not any("budget" in a["name"].lower() for a in assets)

    sfx_assets = [a for a in assets if a["category"] == "sfx"]
    assert len(sfx_assets) == 10

    # Exploration Loop: 64-bar @ 92 BPM -> clamped to [60, 120]s (NOT 2.0s from "fades after 2 seconds"!)
    exp_loop = next(a for a in assets if a["derivation_mode"] == "foundation")
    assert exp_loop["category"] == "exploration_loop"
    assert exp_loop["is_loop"] is True
    assert 60.0 <= exp_loop["duration_sec"] <= 120.0
    assert exp_loop["bpm"] == 92
    assert exp_loop["keyscale"] == "D minor"
    assert "fades after 2 seconds" not in exp_loop["prompt"].lower()
    assert "leaves headroom" not in exp_loop["prompt"].lower()

    # Combat / Boss Loop: 32-bar @ 100 BPM -> ~76.8s seamless loop (NOT 1.0s from crossfade!)
    combat_loop = next(a for a in assets if a["category"] == "combat_loop")
    assert combat_loop["is_loop"] is True
    assert combat_loop["duration_sec"] >= 30.0
    assert combat_loop["bpm"] == 100

    # All music loops obey >= 30s guardrail
    for a in assets:
        if a["category"] in ("exploration_loop", "combat_loop"):
            assert a["duration_sec"] >= 30.0, f"Loop {a['name']} too short: {a['duration_sec']}"

    # Creative direction woven into Style Bible and every asset prompt,
    # AND conflicting excluded terms ("operatic", "strings", "cello") stripped from music prompts!
    assert cd.lower() in bible["art_audio_direction"].lower()
    assert all(cd.lower() in a["prompt"].lower() for a in assets)
    assert len(exp_loop["prompt"]) >= 180
    assert "frontier" in exp_loop["prompt"].lower() or "desert" in exp_loop["prompt"].lower()
    assert "instrumental" in exp_loop["prompt"].lower()
    assert "cello" not in exp_loop["prompt"].lower()
    assert "sparse orchestral loop" not in exp_loop["prompt"].lower()

    # Also verify WITHOUT creative direction: Exploration Loop is still richly themed
    r_no_cd = client.post(
        "/api/projects/from-gdd",
        data={"text": FRONTIER_EXCERPT, "use_llm": "false"},
    )
    assert r_no_cd.status_code == 200
    exp_no_cd = next(
        a for a in r_no_cd.json()["project"]["assets"] if a["derivation_mode"] == "foundation"
    )
    assert len(exp_no_cd["prompt"]) >= 200
    assert "frontier" in exp_no_cd["prompt"].lower() or "desert" in exp_no_cd["prompt"].lower()
    assert "instrumental" in exp_no_cd["prompt"].lower()
    assert "92 bpm" in exp_no_cd["prompt"].lower()
    assert "d minor" in exp_no_cd["prompt"].lower()

    # Instrumentation bullets & LUFS parsed
    assert "cello" in bible["instrumentation"]["harmonic"].lower()
    assert bible["target_lufs_mobile"] == -14.0


def test_ollama_native_chat_gdd_parse_and_non_empty_timeout_error(client, monkeypatch):
    import json
    import httpx

    captured_payloads = []

    class FakeResp:
        def __init__(self, status_code: int, data: dict):
            self.status_code = status_code
            self._data = data
            self.text = json.dumps(data)

        def json(self):
            return self._data

    client.patch(
        "/api/settings",
        json={
            "llm_provider": "ollama",
            "llm_base_url": "http://localhost:11434/v1",
            "llm_model": "qwen3.5:4b",
        },
    )

    # 1. Verify empty httpx.ReadTimeout("") produces a named error (never empty "()")
    class TimeoutClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            raise httpx.ReadTimeout("")

    monkeypatch.setattr(httpx, "AsyncClient", TimeoutClient)
    r_timeout = client.post(
        "/api/projects/from-gdd",
        data={"text": FRONTIER_EXCERPT, "use_llm": "true"},
    )
    assert r_timeout.status_code == 400
    detail = r_timeout.json()["detail"]
    assert "ReadTimeout" in detail
    assert "()" not in detail
    assert "disabled" in detail.lower()

    # 2. Verify Ollama native /api/chat (think: false, format: json) + <think> stripping -> mode == "llm"
    class SuccessOllamaClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, **kwargs):
            captured_payloads.append((url, json))
            llm_json = {
                "name": "Dustlight Drifter",
                "theme": "Acoustic Frontier",
                "style_bible": {
                    "art_audio_direction": "Acoustic Frontier Orchestral with muted brass and warm synth pads.",
                    "target_lufs_mobile": -14.0,
                },
                "assets": [
                    {
                        "name": "Exploration Loop",
                        "category": "exploration_loop",
                        "engine": "ace_flash",
                        "derivation_mode": "foundation",
                        "prompt": "Warm desert cello ostinato and muted trumpet exploration loop.",
                        "duration_sec": 90.0,
                        "bpm": 92,
                        "keyscale": "D minor",
                        "is_loop": True,
                        "trigger": "Overworld exploration",
                    },
                    {
                        "name": "UI Confirm",
                        "category": "sfx",
                        "engine": "tangoflux",
                        "derivation_mode": "independent",
                        "prompt": "Crisp wooden chime with soft tactile click.",
                        "duration_sec": 0.3,
                        "is_loop": False,
                        "trigger": "Menu confirm",
                    },
                ],
            }
            import json as _json

            return FakeResp(
                200,
                {"message": {"content": f"<think>planning</think>\n{_json.dumps(llm_json)}"}},
            )

    concise_two_asset_gdd = """# Dustlight Drifter

**Game Title:** Dustlight Drifter
**Theme:** Acoustic Frontier

## Audio Design
### Music Requirements
**1. Exploration Loop**
- 92 BPM, D minor, 64-bar seamless loop. Warm desert cello ostinato and muted trumpet.

### Sound Effects Manifest
1. **UI Confirm** — crisp wooden chime; 300 ms, plays on menu confirm.
"""

    monkeypatch.setattr(httpx, "AsyncClient", SuccessOllamaClient)
    r_ok = client.post(
        "/api/projects/from-gdd",
        data={"text": concise_two_asset_gdd, "use_llm": "true"},
    )
    assert r_ok.status_code == 200
    ok_body = r_ok.json()
    assert ok_body["parse_info"]["mode"] == "llm"
    assert ok_body["parse_info"]["warnings"] == []
    assert len(ok_body["project"]["assets"]) == 2
    assert captured_payloads[0][0] == "http://localhost:11434/api/chat"
    assert captured_payloads[0][1]["think"] is False
    assert captured_payloads[0][1]["format"] == "json"
    assert captured_payloads[0][1]["options"]["num_ctx"] == 16384
    assert captured_payloads[0][1]["options"]["num_predict"] == 8192


def _build_kaos_karz_style_gdd() -> str:
    """Build a >20k-char multi-section GDD mirroring Kaos Karz's 11.3 Required Audio Assets (22 Assets)."""
    filler_sections = []
    for idx in range(1, 11):
        rows = "\n".join(
            f"| item_{idx}_{k} | Spec value {k} for system {idx} with gameplay details and physics parameters. |"
            for k in range(1, 18)
        )
        filler_sections.append(
            f"## {idx}. Gameplay System {idx}\n\n"
            f"| Field | Value |\n| --- | --- |\n{rows}\n"
        )
    filler_sections.append(
        "## 10. Detailed Art Asset Breakdown\n\n"
        "### 10.2 3D Models Inventory\n\n"
        "| File | Size | Role |\n| --- | :---: | --- |\n"
        "| `car_valkyrie.glb` | 2,146 KB | Starter Vehicle |\n"
        "| `prop_barrel.glb` | 917 KB | Destructible |\n"
    )
    audio_section = """## 11. Detailed Audio Asset Breakdown

### 11.1 Audio Architecture & Mixing (`scripts/audio_manager.gd`)
- **BGM Player:** 1 persistent player with forward looping.
- **SFX Pool:** 14-voice round-robin pool.

### 11.2 Target Audio Specifications
- **Format:** 44.1 kHz, 16-bit PCM WAV.
- **Tonal Direction:** Retro-apocalyptic industrial chrome meets heroic power-metal — punchy, high-contrast arcade vehicular combat energy.

### 11.3 Required Audio Assets (22 Assets)

#### Music & Stingers (4 Assets)

| Asset ID | Loop | Duration / Tempo | Description | In-Game Trigger |
| --- | :---: | --- | --- | --- |
| `bgm_menu` | Yes | ~14.2s · 135 BPM (32 beats, E minor) | Epic gothic metal-synth showcase loop featuring choir pads and guitar chugs. | Main Menu / Career Hub |
| `bgm_race` | Yes | ~21.9s · 175 BPM (16 bars, E minor) | Relentless heroic power-metal racing anthem with double-kick drums. | Active Race |
| `bgm_victory` | No | 5.2s | Triumphant ascending heroic fanfare with brass harmonies. | Race Won |
| `bgm_wasted` | No | 4.2s | Crushing doom stinger featuring low power chord and sub-bass drop. | Wrecked / Time Expired |

#### Vehicle & Combat SFX (7 Assets)

| Asset ID | Loop | Duration | Description | In-Game Trigger |
| --- | :---: | --- | --- | --- |
| `engine_loop` | Yes | 2.00s | Continuous aggressive V8 muscle car idle/cruise rumble. | Player 3D engine emitter |
| `nitro_roar` | No | 1.50s | Explosive afterburner boost with rising turbine sweep. | Nitro boost ignition |
| `tire_screech` | Yes | 1.00s | High-friction rubber skid loop over gritty asphalt noise. | Player 3D drift emitter |
| `crash_heavy` | No | 0.95s | Brutal high-speed vehicle smash with metallic clang. | Hard collision |
| `crash_light` | No | 0.45s | Snappy minor impact/scrape with brief metallic knock. | Light collision |
| `glass_shatter` | No | 0.85s | Crisp exploding storefront glass pane bursting into shards. | Glass shopfront destruction |
| `explosion` | No | 1.55s | Massive vehicular/fuel-barrel detonation with low boom. | Car wreck or barrel blast |

#### Creature Splat Signatures (4 Assets)

| Asset ID | Loop | Duration | Description | In-Game Trigger |
| --- | :---: | --- | --- | --- |
| `ped_terminator` | No | 0.65s | Heavy industrial metallic clang with robotic power-down beep. | Player splats Cyber-Terminator |
| `ped_unicorn` | No | 0.70s | Bright sparkling ascending C-major rainbow chime cascade. | Player splats Cosmic Unicorn |
| `ped_clown` | No | 0.65s | Absurd nasal clown horn honk with cartoon slide whistle. | Player splats Undead Clown |
| `ped_vampbear` | No | 0.65s | Spooky diminished gothic organ stab with plush-toy squeak. | Player splats Vampire Teddy |

#### Gameplay & UI Feedback (7 Assets)

| Asset ID | Loop | Duration | Description | In-Game Trigger |
| --- | :---: | --- | --- | --- |
| `checkpoint` | No | 0.55s | Crisp ascending 3-note heroic power-lead chime. | Checkpoint / Lap completion |
| `powerup_buff` | No | 0.85s | Energetic rising 6-note C-major arcade arpeggio. | Collecting a Buff powerup |
| `powerup_nerf` | No | 0.75s | Cheeky downward-gliding warning siren with warbling vibrato. | Collecting a Nerf powerup |
| `upgrade` | No | 0.65s | Mechanical hydraulic whirr snapping into a heroic fifth chime. | In-race APO upgrade |
| `repair` | No | 0.75s | Rapid burst of metallic welding sparks resolving into G-major chord. | Nanite Repair |
| `timer_tick` | No | 0.14s | Tight urgent high-pitched clock beep. | Countdown <= 15s |
| `ui_click` | No | 0.10s | Snappy tactile industrial switch click. | Buttons and UI toggles |

## 12. Technical Architecture & QA Verification

| Autoload / Scene | Path | Responsibility |
| --- | --- | --- |
| `GameData` | `scripts/game_data.gd` | Static catalogs and scene transitions. |
| `AudioManager` | `scripts/audio_manager.gd` | Stream preloading and SFX pool. |
"""
    header = (
        "# Game Design Document — *Kaos Karz: Chrome Apocalypse*\n\n"
        "## 1. Executive Summary\n\n"
        "| Field | Value |\n| --- | --- |\n"
        "| **Title** | *Kaos Karz: Chrome Apocalypse* |\n"
        "| **Genre** | 3D Arcade Vehicular Combat Racer |\n"
        "| **Player Fantasy** | Tear through 10 hazardous biomes in armored war-machines. |\n\n"
    )
    return header + "\n".join(filler_sections) + "\n" + audio_section


def test_parse_multi_table_audio_breakdown_gdd(client, monkeypatch):
    import json
    import httpx
    from app.services.llm_client import _focus_gdd_for_llm

    gdd_text = _build_kaos_karz_style_gdd()
    assert len(gdd_text) > 15000

    expected_ids = [
        "bgm_menu", "bgm_race", "bgm_victory", "bgm_wasted",
        "engine_loop", "nitro_roar", "tire_screech", "crash_heavy",
        "crash_light", "glass_shatter", "explosion",
        "ped_terminator", "ped_unicorn", "ped_clown", "ped_vampbear",
        "checkpoint", "powerup_buff", "powerup_nerf", "upgrade",
        "repair", "timer_tick", "ui_click",
    ]

    # 1. _focus_gdd_for_llm keeps all 22 Asset IDs
    focused = _focus_gdd_for_llm(gdd_text, max_chars=24000)
    for aid in expected_ids:
        assert aid in focused, f"Missing {aid} in focused GDD text"

    # 2. Heuristic parse extracts all 22 assets with accurate metadata
    resp = client.post(
        "/api/projects/from-gdd",
        data={"text": gdd_text, "use_llm": "false"},
    )
    assert resp.status_code == 200, resp.text
    proj = resp.json()["project"]
    assert proj["name"] == "Kaos Karz: Chrome Apocalypse"
    assets = proj["assets"]
    assert len(assets) == 22, f"Expected 22 assets, got {len(assets)}: {[a['name'] for a in assets]}"
    by_name = {a["name"]: a for a in assets}
    for aid in expected_ids:
        assert aid in by_name, f"Missing {aid} in heuristic manifest"

    assert by_name["bgm_menu"]["category"] == "exploration_loop"
    assert by_name["bgm_menu"]["derivation_mode"] == "foundation"
    assert by_name["bgm_menu"]["duration_sec"] == 14.2
    assert by_name["bgm_menu"]["bpm"] == 135
    assert by_name["bgm_menu"]["keyscale"] == "E minor"
    assert by_name["bgm_menu"]["is_loop"] is True

    assert by_name["bgm_race"]["category"] == "combat_loop"
    assert by_name["bgm_race"]["duration_sec"] == 21.9
    assert by_name["bgm_race"]["bpm"] == 175
    assert by_name["bgm_race"]["is_loop"] is True

    assert by_name["bgm_victory"]["category"] == "fanfare"
    assert by_name["bgm_victory"]["duration_sec"] == 5.2
    assert by_name["bgm_wasted"]["category"] == "transition"
    assert by_name["bgm_wasted"]["duration_sec"] == 4.2

    assert by_name["engine_loop"]["category"] == "sfx"
    assert by_name["engine_loop"]["engine"] == "tangoflux"
    assert by_name["engine_loop"]["is_loop"] is True
    assert by_name["engine_loop"]["duration_sec"] == 2.0

    assert by_name["tire_screech"]["category"] == "sfx"
    assert by_name["tire_screech"]["engine"] == "tangoflux"
    assert by_name["tire_screech"]["is_loop"] is True
    assert by_name["tire_screech"]["duration_sec"] == 1.0

    # Ensure 3D models & autoload tables were NOT included
    assert not any(".glb" in a["name"].lower() for a in assets)
    assert not any("gamedata" in a["name"].lower() for a in assets)

    # 3. With HEURISTIC_GDD_PARSER_ENABLED = False, LLM mode returns pure LLM output (no heuristic backfill)
    client.patch(
        "/api/settings",
        json={
            "llm_provider": "ollama",
            "llm_base_url": "http://localhost:11434/v1",
            "llm_model": "qwen3.5:4b",
        },
    )

    partial_assets = [
        {"name": "bgm_menu", "category": "exploration_loop", "engine": "ace_flash", "derivation_mode": "foundation", "prompt": "Gothic metal menu loop.", "duration_sec": 14.2, "bpm": 135, "keyscale": "E minor", "is_loop": True},
        {"name": "bgm_race", "category": "combat_loop", "engine": "ace_flash", "derivation_mode": "abc_adapted", "prompt": "Power-metal race loop.", "duration_sec": 21.9, "bpm": 175, "keyscale": "E minor", "is_loop": True},
        {"name": "engine_loop", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "V8 engine rumble loop.", "duration_sec": 2.0, "is_loop": True},
        {"name": "tire_screech", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Rubber skid loop.", "duration_sec": 1.0, "is_loop": True},
        {"name": "crash_heavy", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Heavy car crash.", "duration_sec": 0.95, "is_loop": False},
        {"name": "explosion", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Fuel barrel blast.", "duration_sec": 1.55, "is_loop": False},
        {"name": "ped_terminator", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Robot clang.", "duration_sec": 0.65, "is_loop": False},
        {"name": "ped_unicorn", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Unicorn chime.", "duration_sec": 0.70, "is_loop": False},
        {"name": "ped_clown", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Clown honk.", "duration_sec": 0.65, "is_loop": False},
        {"name": "ped_vampbear", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Organ stab.", "duration_sec": 0.65, "is_loop": False},
        {"name": "checkpoint", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Checkpoint chime.", "duration_sec": 0.55, "is_loop": False},
        {"name": "powerup_buff", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Buff arpeggio.", "duration_sec": 0.85, "is_loop": False},
        {"name": "timer_tick", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Clock beep.", "duration_sec": 0.14, "is_loop": False},
        {"name": "ui_click", "category": "sfx", "engine": "tangoflux", "derivation_mode": "independent", "prompt": "Switch click.", "duration_sec": 0.10, "is_loop": False},
    ]

    class FakeResp:
        def __init__(self, data: dict):
            self.status_code = 200
            self._data = data
            self.text = json.dumps(data)

        def json(self):
            return self._data

    class PartialOllamaClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            return FakeResp(
                {"message": {"content": json.dumps({"name": "Kaos Karz: Chrome Apocalypse", "assets": partial_assets})}}
            )

    monkeypatch.setattr(httpx, "AsyncClient", PartialOllamaClient)
    r_llm = client.post(
        "/api/projects/from-gdd",
        data={"text": gdd_text, "use_llm": "true"},
    )
    assert r_llm.status_code == 200, r_llm.text
    llm_body = r_llm.json()
    assert llm_body["parse_info"]["mode"] == "llm"
    assert llm_body["parse_info"]["warnings"] == []
    llm_assets = llm_body["project"]["assets"]
    assert len(llm_assets) == 14, f"Expected pure LLM 14 assets (no backfill), got {len(llm_assets)}"
    llm_by_name = {a["name"]: a for a in llm_assets}
    assert llm_by_name["engine_loop"]["duration_sec"] == 2.0
    assert llm_by_name["tire_screech"]["duration_sec"] == 1.0
