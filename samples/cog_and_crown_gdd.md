# Cog & Crown — Game Design Document

**Game Title:** Cog & Crown  
**Genre:** Roguelike Tabletop Autobattler  
**Theme:** Warm brass-and-parchment clockwork workshop tavern where miniature clockwork knights, alchemists, and arcane golems clash on a mechanical board  
**Platforms:** PC (Steam), Handhelds (Steam Deck)

---

## 1. Game Overview

In **Cog & Crown**, players draft clockwork figurines from a rotating tavern shop, merge matching units to tier them up, position them on a 4x4 brass-geared board, and watch automated tactical battles unfold round by round against rival guildmasters and the Clockwork Tyrant.

### Core Loop
1. **Tavern Draft Phase** — Spend gold coins, reroll shop dice, buy and merge units, and position synergies.
2. **Auto-Battle Phase** — Horns sound and the mechanical board locks in; units automatically dash, clash, cast spells, and trigger relics.
3. **Reward & Upgrade Phase** — Claim gold, level up the tavern workshop, or earn a crown victory after clearing the boss round.

---

## 2. Audio Design

### 2.1 Audio Style Guide

Warm acoustic-mechanical workshop soundtrack combining plucked strings, woodwinds, and subtle clockwork ticking during Tavern Draft exploration, shifting into punchy brass, driving percussion, and energetic bowed strings during Auto-Battle and Boss rounds.

#### Instrumentation Layers

| Layer | Instruments | Role |
| --- | --- | --- |
| Melodic | Acoustic lute, concertina accordion, oboe | Carries the memorable 4-bar tavern & guild motif |
| Harmonic | Plucked harpsichord, warm viola/cello ensemble | Grounds chord motion and tabletop warmth |
| Power | Snare drum, field timpani, French horns, staccato cellos | Fuels auto-battle intensity and boss tension |
| Texture | Soft clockwork escapement ticks, music-box celesta, brass chimes | Adds whimsical clockwork workshop character |

#### Mood Zones

| Game State | Mood | Key Centre | Tempo |
| --- | --- | --- | --- |
| Tavern Draft (Exploration) | Cozy, clever, curious, rhythmic | G major | 102 BPM |
| Board Clash (Combat) | Brisk, kinetic, tactical skirmish | G minor | 128 BPM |
| Clockwork Tyrant (Boss) | Grand, relentless, high-stakes | D minor | 138 BPM |

#### Mix Priorities

| Priority | Element | Target |
| --- | --- | --- |
| 1 | UI Shop Actions & Combat Impacts | Crisp, tactile transients that read clearly over music |
| 2 | Fanfares & Round Transitions | Ducks background loop cleanly for clear milestone feedback |
| 3 | Exploration & Combat Loops | Balanced midrange leaving room for board foley |

**Do's & Don'ts:**
- Exploration loop never resolves to a hard cadence for fatigue-free looping during long drafting turns
- Mixed for clarity on handheld/mobile speakers first, then widened for desktop/console
- All SFX mono-compatible and mixed in stereo
- No vocals with lyrics; no electronic drums; no synth leads

**Loudness & Implementation:**
- Normalize to -16 LUFS integrated for handheld/mobile and -14 LUFS integrated for desktop/console, true peak limited to -1.0 dBFS.
- **Implementation note:** Duck backing music by -6 dB during Unit Upgrade and Victory fanfares.

### 2.2 Music Requirements

**1. Tavern Draft Loop (Exploration)**
60-second seamless loop in G major at 102 BPM in 4/4. Acoustic lute ostinato, playful concertina melody, warm plucked cello, and gentle clockwork celesta ticks. Never resolves to a hard cadence so players can strategize comfortably during drafting.

**2. Board Clash Loop (Combat)**
40-second seamless loop in G minor at 128 BPM in 4/4. Driving staccato cellos, brisk marching snare, heroic French horn motif adapted from the Tavern Draft theme, and energetic woodwind runs.

**3. Clockwork Tyrant Boss Loop**
45-second seamless loop in D minor at 138 BPM in 4/4. Heavy brass fanfare ostinato, booming timpani, relentless mechanical percussion pulse, and soaring string counter-melody for the final boss encounter.

**4. Battle Horn Transition**
4-second musical transition in G major at 102 BPM. Crisp brass horn call and snare pickup bridging the Tavern Draft phase into automated combat.

**5. Boss Arena Intro**
5-second dramatic transition in D minor at 138 BPM. Heavy clockwork chime toll, low brass swell, and accelerating timpani roll announcing the Clockwork Tyrant.

#### Fanfares & Victory Cues

| Cue | Trigger | Length | Orchestration |
| --- | --- | --- | --- |
| Unit Upgrade | Three matching units merge into a higher tier | 3.5 s | Bright rising celesta arpeggio, warm brass chord, sparkling woodwind flourish |
| Round Victory | Player wins an auto-battle round | 4.5 s | Upbeat acoustic lute and horn victory cadence with crisp cymbal shimmer |
| Run Crown Victory | Player defeats the Clockwork Tyrant to win the run | 7.0 s | Triumphant full-ensemble brass and string celebration resolving warmly |

### 2.3 Sound Effects Manifest

| SFX Name | Trigger | Length | Character | Notes |
| --- | --- | --- | --- | --- |
| `SFX_Unit_Place_Board` | Figurine placed onto board tile | 0.35 s | Solid wooden miniature clack with subtle brass gear click | Slight pitch jitter +/- 5% |
| `SFX_Unit_Merge_Upgrade` | Two/three units fuse to upgrade | 0.85 s | Mechanical ratchet wind-up into bright crystalline chime | Duck BGM -3 dB |
| `SFX_Shop_Reroll_Dice` | Player rerolls the tavern shop | 0.65 s | Tactile wooden dice tumble across parchment table | Mono source |
| `SFX_Coin_Buy` | Player purchases a unit or relic | 0.4 s | Crisp clink of heavy brass coins on wood | — |
| `SFX_Sword_Clash` | Melee clockwork knights collide | 0.45 s | Sharp steel blade clash with metallic spring ring | Spatial 2D pan by board X |
| `SFX_Fireball_Cast` | Alchemist unit launches spell | 0.7 s | Snappy flame whoosh with warm arcane pop | Spatial 2D pan by board X |
| `SFX_Shield_Block` | Tank unit blocks incoming hit | 0.4 s | Dense brass buckler thud with muted clang | — |
| `SFX_Unit_KO_Pop` | Defeated miniature pops off board | 0.5 s | Crisp spring-loaded clockwork pop and tiny gear scatter | — |
| `SFX_UI_Hover` | Cursor hovers over shop card | 0.2 s | Soft dry parchment brush tick | Keep subtle (-12 dB) |
| `SFX_UI_Confirm` | Ready / Fight button pressed | 0.35 s | Warm brass latch click with crisp wooden chime | Bypass spatialization |
