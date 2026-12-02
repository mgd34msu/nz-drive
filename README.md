# NZ-DRIVE — 1:1 Southern New Zealand Open-World Driving Game (Unreal Engine 5.9)

An open-world driving game built in **Unreal Engine 5.9 (C++ / Vulkan)** recreating **231 km² (`18.89 km × 12.25 km`)** of **Southern New Zealand** at exact **1:1 real-world metric scale** — from **Queenstown**, **Lake Wakatipu** (`310.5 m ASL`), and **Frankton** across **Lake Hayes**, **Arrowtown**, **Arthurs Point**, and up to the **2,039.6 m** peaks of **The Remarkables** and **Crown Range**.

---

## Highlights

- **Exact 1:1 Real-World Terrain & Elevation**: `2017×2017` 16-bit DEM (`307.8 m – 2,039.6 m ASL`) with carved roadbeds, submerged Lake Wakatipu & Lake Hayes lakebeds, cool fractured alpine granite, and vertical snow couloirs.
- **Waka Kotahi (NZTA) Civil-Engineered Road Network**:
  - Fragmented OpenStreetMap ways stitched into **119 continuous highways**, **5 closed circular roundabouts** (Frankton, Five Mile, Airport, Hawthorne, Stalker Rd) with raised concrete kerbs & planted central islands, and **101 coplanar junction aprons**.
  - **7 real NZ concrete highway bridges** (Kawarau Falls Bridge, Shotover River Bridge, Arthurs Point Bridge, Gibbston Highway, etc.) with raised kerbs, precast parapets, and riverbed piers.
  - Exact arc-length Hermite spline curves, adaptive subdivision, progressive **±5.5° highway curve banking (superelevation)**, drop-off-only W-beam guardrails, and global multi-road spatial clearance.
- **Real-World 1:1 OSM Road Signage**: **259 authentic Waka Kotahi NZ road signs** (`GIVE WAY`, `STOP`, `50/60/80/100 km/h` speed-zone transitions, `ROUNDABOUT AHEAD`, `PEDESTRIAN CROSSING`, and 3-aspect `TRAFFIC SIGNALS`) extracted from live OpenStreetMap data and placed strictly at their real-world kerbside locations facing left-hand-drive NZ traffic.
- **Real-World 1:1 OSM 3D Cities & Architecture**: **12,228 real Queenstown, Frankton, Five Mile, Remarkables Park, Lake Hayes Estate & Arrowtown buildings** extruded from exact OSM polygon footprints with pitched Colorsteel roofs, alpine cedar/schist & commercial glass facades, and deep hillside foundations batched into 62 district tiles.
- **Southern Alps Biome & Mirror Lakes**: 231 km² GPU `LandscapeGrassType` alpine meadows, sweeping golden Otago snow-tussock waves, wildflowers, lakeside Queenstown Russell lupins, mixed pyramidal Douglas Firs & broad-crowned Alpine Pines, and translucent mirror-reflective alpine water.
- **Chaos Supercar Physics, Hydrodynamics & Procedural Audio**:
  - Tuned Chaos Wheeled Vehicle suspension, 60 ms dual-clutch shifts, speed-squared downforce, yaw stability assist, and real-time procedural `USynthComponent` Ferrari 120° V6 exhaust, alpine wind, tire screech, and lake wading splash audio.
  - Zero solid water collision wall — driving into Lake Wakatipu or Lake Hayes simulates real hydrodynamic drag, heave-damped Archimedes buoyancy, hydrostatic righting torque, engine hydrolock, and automatic road recovery.
- **Forza-Style Minimalist HUD**: Live heading-up rotating 1:1 circular GPS road minimap, circular tachometer/speedometer, `ELEV ___M ASL` altimeter, interactive **Garage (`G`)** & **Fast Travel (`M`)** menus, and **Photo Mode (`P`)**.

---

## Quick Launch (Linux / Vulkan)

```bash
/home/buzzkill/UnrealEngine-5.9/Engine/Binaries/Linux/UnrealEditor \
  /home/buzzkill/Projects/nz-drive/ue5/NZDrive/NZDrive.uproject \
  /Game/Maps/Queenstown_CrownRange \
  -game -windowed -ResX=1600 -ResY=900 -vulkan
```

*(Replace `-windowed` with `-fullscreen`, or press `F11` / `Alt+Enter` in-game.)*

## Rebuilding the World & Running Automated Verification

```bash
# 1. Engineer continuous NZ roads, bridges, roundabouts & carve 16-bit DEM
.venv/bin/python3 scripts/engineer_nz_roads.py

# 2. Extract real-world 1:1 OSM signage & generate 12,228 real OSM 3D buildings
.venv/bin/python3 scripts/extract_nz_signage.py
.venv/bin/python3 scripts/generate_nz_buildings.py

# 3. Generate procedural botanical & Waka Kotahi civil-engineering assets
.venv/bin/python3 scripts/generate_aaa_assets.py
.venv/bin/python3 scripts/generate_nz_civil_assets.py

# 4. Compile C++, assemble Queenstown_CrownRange.umap, capture screenshots & run live -NZPhysicsTest
./scripts/build_and_verify.sh v21 "props asphalt buildings landscape level" 0 1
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

- `ue5/NZDrive/Source/NZDrive/` — C++ game module (Chaos supercar & water physics, procedural synth audio, Waka Kotahi road/bridge spline builder, alpine biome scatterer, Forza HUD & game mode).
- `ue5/NZDrive/Content/Python/setup_nz_world.py` — Automated UE5.9 world assembly, PBR material graphs, lighting, roads, signage & 3D city district spawning.
- `scripts/` — Geospatial road engineering, DEM carving, real-world OSM signage extraction, 1:1 OSM 3D building generation, procedural asset generation & automated verification pipeline.
