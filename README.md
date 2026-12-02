# NZ-DRIVE — 1:1 Southern New Zealand Open-World Driving Game (Unreal Engine 5.9)

An open-world driving game built in **Unreal Engine 5.9 (C++ / Vulkan)** recreating **231 km² (`18.89 km × 12.25 km`)** of **Southern New Zealand** at exact **1:1 real-world metric scale** — from **Queenstown**, **Lake Wakatipu** (`310.5 m ASL`), and **Frankton** across **Lake Hayes**, **Arrowtown**, **Arthurs Point**, and up to the **2,039.6 m** peaks of **The Remarkables** and **Crown Range**.

---

## Highlights

- **Exact 1:1 Real-World Terrain & Elevation**: `2017×2017` 16-bit DEM (`307.8 m – 2,039.6 m ASL`) with carved roadbeds, submerged Lake Wakatipu & Lake Hayes lakebeds, cool fractured alpine granite, and vertical snow couloirs.
- **Waka Kotahi (NZTA) Civil-Engineered Road Network**:
  - Fragmented OpenStreetMap ways stitched into **119 continuous highways**, **5 closed circular roundabouts** (Frankton, Five Mile, Airport, Hawthorne, Stalker Rd) with raised concrete kerbs & planted central islands, and **101 coplanar junction aprons**.
  - **7 real NZ concrete highway bridges** (Kawarau Falls Bridge, Shotover River Bridge, Arthurs Point Bridge, Gibbston Highway, etc.) with raised kerbs, precast parapets, and riverbed piers.
  - Exact arc-length Hermite spline curves, adaptive subdivision, progressive **±5.5° highway curve banking (superelevation)**, drop-off-only W-beam guardrails, and global multi-road spatial clearance.
- **Real-World 1:1 OSM Road Signage & QLDC Streetlights**: **259 Waka Kotahi NZ road signs** (`GIVE WAY`, `STOP`, `50/60/80/100 km/h`, `ROUNDABOUT AHEAD`, `PEDESTRIAN CROSSING`, `TRAFFIC SIGNALS`) from OpenStreetMap, plus **577 official Queenstown Lakes District Council (QLDC) GIS RAMM streetlight poles** placed strictly at their real-world GPS coordinates.
- **Real-World OSM Town Building Footprints**: **2,391 building placements** strictly at real OpenStreetMap building footprints on flat graded pads across Queenstown, Frankton, Five Mile, Remarkables Park, Kelvin Heights, Lake Hayes Estate & Arrowtown, using Fab architectural models and raised urban concrete kerbs & footpaths.
- **Southern Alps Biome & Lakes**: 231 km² `LandscapeGrassType` alpine meadows, Otago snow-tussock, lakeside lupins, Quixel Megaplants Nanite Foliage species (Norway Spruce, Himalayan Cedar, Black Poplar, Silver Birch, Rowan, Bracken Fern, Heather), conifers, and alpine lake water.
- **Chaos Vehicle Physics, Hydrodynamics & Recorded Multi-RPM Audio**:
  - Chaos Wheeled Vehicle suspension, dual-clutch shifts, downforce, yaw stability assist, and stereo 48 kHz lock-free playback of recorded multi-RPM engine loops & studio tire skid audio.
  - Lake Wakatipu and Lake Hayes water interaction with hydrodynamic drag, Archimedes buoyancy, hydrostatic righting torque, engine hydrolock, and automatic road recovery.
- **Driving HUD & Quality Presets**: Heading-up rotating 1:1 GPS road minimap, segmented LED tachometer/speedometer, interactive **Garage (`G`)** & **Fast Travel (`M`)** menus, **Photo Mode (`P`)**, and real-time **`Showcase` / `Playable` (`F8`)** quality presets (`Playable` holds 30+ FPS at 1080p on Radeon 760M; `Showcase` enables Lumen GI, Lumen Reflections, 4x2048px shadows, ContactShadows, Nanite 1.0px, full-res clouds, and TSR).

---

## Quick Launch (Linux / Vulkan)

```bash
/home/buzzkill/UnrealEngine-5.9/Engine/Binaries/Linux/UnrealEditor \
  /home/buzzkill/Projects/nz-drive/ue5/NZDrive/NZDrive.uproject \
  /Game/Maps/Queenstown_CrownRange \
  -game -windowed -ResX=1920 -ResY=1080 -vulkan
```

*(Replace `-windowed` with `-fullscreen`, or press `F11` / `Alt+Enter` in-game.)*

## Rebuilding the World & Running Automated Verification

```bash
# 1. Engineer continuous NZ roads, bridges, roundabouts & carve 16-bit DEM
.venv/bin/python3 scripts/engineer_nz_roads.py

# 2. Extract real-world OSM signage, QLDC GIS streetlights & place urban buildings
.venv/bin/python3 scripts/extract_nz_signage.py
.venv/bin/python3 scripts/fetch_qldc_streetlights.py
.venv/bin/python3 scripts/place_nz_urban_buildings.py
.venv/bin/python3 scripts/grade_urban_building_pads.py

# 3. Compile C++, assemble Queenstown_CrownRange.umap & capture 1920x1080 verification shots
./scripts/build_and_verify.sh v40 "props asphalt landscape level" 0 1
```

---

## Controls

| Action | Keyboard / Gamepad |
|---|---|
| **Drive / Brake / Steer** | `W A S D` or Arrow Keys (`RT` / `LT` + Left Stick) |
| **Handbrake** | `Space` (`B` / Circle) |
| **Cycle Camera** | `V` |
| **Garage / Swap Car / Paint** | `G` (menu), `[` / `]` (cycle car), `C` (factory paint) |
| **Fast Travel Map** | `M` (`1`–`6` to jump to Queenstown, Frankton, Crown Range, Arrowtown, etc.) |
| **Photo Mode / Time of Day** | `P` / `T` |
| **Headlights / Reset to Road** | `L` / `R` |
| **Fullscreen** | `F11` or `Alt+Enter` |

---

## Project Structure

- `ue5/NZDrive/Source/NZDrive/` — C++ game module (Chaos vehicle & water physics, recorded multi-RPM engine audio, road/bridge spline builder, biome scatterer, HUD & game mode).
- `ue5/NZDrive/Content/Python/setup_nz_world.py` — Automated UE5.9 world assembly, PBR material graphs, lighting, roads, signage, QLDC streetlights & town building spawning.
- `scripts/` — Geospatial road engineering, DEM carving, real-world OSM signage & QLDC streetlight extraction, Fab building preparation & automated verification pipeline.
