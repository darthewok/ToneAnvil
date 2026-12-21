# Emberveil Chronicles — Game Design Document

**Game Title:** Emberveil Chronicles  
**Genre:** Indie Fantasy Action-Adventure RPG  
**Theme:** Warm hand-painted woodland ruins, ancient lantern magic, and nimble sword-and-spell combat  
**Platforms:** PC (Steam), Handhelds (Steam Deck / Switch-class)

---

## 1. Game Overview

Players explore the mist-draped Emberveil Valley, restoring forgotten sun-shrines and battling stonebound guardians. The world shifts organically between serene ruin exploration, tense boss encounters, rewarding progression fanfares, and tactile combat/UI interactions.

---

## 2. Audio Design

### 2.1 Audio Style Guide

Cohesive chamber-folk and cinematic indie orchestral soundtrack built around acoustic harp, warm cello, wooden flute, and nimble hand percussion, transitioning cleanly into driving bowed strings and brass during combat.

#### Instrumentation Layers

| Layer | Instruments | Role |
| --- | --- | --- |
| Melodic | Celtic wooden flute, acoustic lute, solo violin | Carries the signature 4-bar valley motif |
| Harmonic | Warm cello ensemble, acoustic harp arpeggios | Provides gentle harmonic bed and chord motion |
| Power | Low taiko drums, French horns, staccato cellos | Drives combat and boss encounter intensity |
| Texture | Bowed chimes, wind swells, soft ambient pads | Adds ancient lantern magic shimmer |

#### Mood Zones

| Game State | Mood | Key Centre | Tempo |
| --- | --- | --- | --- |
| Valley Exploration | Wonder, sunlit mystery, gentle motion | D major | 96 BPM |
| Combat / Boss Encounter | Urgent, heroic, driving rhythmic pulse | D minor | 132 BPM |
| Sanctuary / Shrine Rest | Peaceful, restorative, intimate | G major | 82 BPM |

#### Mix Priorities

| Priority | Element | Target |
| --- | --- | --- |
| 1 | UI & Combat Impact SFX | Cuts cleanly through music at all times |
| 2 | Fanfares & Transitions | Ducks exploration/combat loops cleanly |
| 3 | Exploration & Combat Loops | Wide warm bed leaving midrange space for foley |

**Do's & Don'ts:**
- Exploration loop never resolves to a hard cadence for fatigue-free looping
- Mixed for clarity on handheld/mobile speakers first, then widened for desktop/console
- All SFX mono-compatible and mixed in stereo
- No vocals with lyrics; no electronic drums; no synth leads

**Loudness & Implementation:**
- Normalize to -16 LUFS integrated for handheld/mobile and -14 LUFS integrated for desktop/console, true peak limited to -1.0 dBFS.
- **Implementation note:** Duck backing music by -6 dB during level-up fanfares and shrine dialogue.

### 2.2 Music Requirements

**1. Exploration Loop (Overworld Main Theme)**
64-bar seamless loop in D major at 96 BPM in 4/4. Acoustic harp ostinato, warm solo wooden flute melody, soft cello sustain, and light frame drum pulse. Never resolves to a hard cadence so it loops smoothly across long exploration sessions.

**2. Combat / Boss Loop (Guardian Battle)**
32-bar seamless loop in D minor at 132 BPM in 4/4. Driving staccato cellos, energetic taiko percussion, urgent French horn counter-melody, and heroic violin motif adapted from the main valley theme.

**3. Area Transition Sting**
4-second musical transition in D major at 96 BPM. Rising harp glissando and warm flute swell bridging overworld exploration into a newly discovered shrine or biome.

**4. Boss Encounter Intro**
5-second dramatic transition in D minor at 132 BPM. Low brass swell, booming taiko roll, and sharp string tremolo heralding a guardian boss arrival.

#### Fanfares & Victory Cues

| Cue | Trigger | Length | Orchestration |
| --- | --- | --- | --- |
| Level-Up | Player gains a character level | 3.5 s | Bright rising harp arpeggio, triumphant flute and horn flourish |
| Quest Complete | Shrine restored or quest finished | 5.0 s | Warm full-ensemble cadence with sparkling chimes and cello swell |
| Boss Victory | Guardian boss defeated | 7.5 s | Heroic brass and string victory fanfare resolving into gentle valley motif |

### 2.3 Sound Effects Manifest

| SFX Name | Trigger | Length | Character | Notes |
| --- | --- | --- | --- | --- |
| `SFX_UI_Confirm` | Menu button confirmed | 0.3 s | Crisp warm wooden chime with soft tactile click | Bypass spatial attenuation |
| `SFX_UI_Hover` | Cursor moves over UI item | 0.15 s | Subtle soft parchment tick | Keep subtle (-12 dB relative) |
| `SFX_Footstep_Stone` | Player steps on ancient stone | 0.35 s | Clean dry boot-on-flagstone tap with subtle grit | Randomize pitch +/- 8% in engine |
| `SFX_Sword_Swing` | Light melee slash | 0.4 s | Fast airy blade whoosh with crisp steel shimmer | Mono source, 3D panned |
| `SFX_Sword_Parry` | Timed shield/blade parry | 0.55 s | Resonant metallic clang with bright ringing overtone | Trigger 40ms hitstop |
| `SFX_Spell_Lantern_Cast` | Player casts Emberveil lantern spell | 0.9 s | Warm whoosh of ember fire and crystalline chime bloom | Stereo burst |
| `SFX_Enemy_Hit_Stone` | Attack lands on stone guardian | 0.5 s | Heavy granite thud with crumbling pebble debris | Spatial 3D attenuation |
| `SFX_Item_Pickup` | Player collects relic or ember shard | 0.75 s | Sparkling harmonic bell chime with gentle magic sparkle | — |
| `SFX_Chest_Open` | Treasure chest unlocked and opened | 1.4 s | Heavy wooden creak, brass latch click, warm golden shimmer | Duck exploration loop -3 dB |
| `SFX_Shrine_Activate` | Ancient sun-shrine ignited | 2.2 s | Deep resonant stone hum rising into radiant harmonic chord | Plays before Quest Complete fanfare |
