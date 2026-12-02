# NZ-DRIVE — Southern New Zealand Real-World Driving Game

A native **Rust + OpenGL 4.6 Core** high-fidelity open-world driving game set on the real-world geography of **Southern New Zealand** (Queenstown, Lake Wakatipu, Lake Hayes, Arrowtown, Arthurs Point & Crown Range Zigzag), inspired by *Forza Horizon*.

## Real-World Geospatial Data Pipeline (`nz-map-baker`)
Every mountain peak, lake shoreline, road curve, town building, and forest stand is baked directly from open public New Zealand geospatial data:
- **Elevation**: AWS Open Data / LINZ Terrarium DEM tiles + optional raw **LINZ `NZ21_Otago` LiDAR `.laz` point-cloud fusion** (`--lidar-laz`) via OpenTopography S3 (exact NZTM2000 EPSG:2193 -> WGS84 inverse projection, ASPRS Ground + Vegetation Canopy separation).
- **Aerial Imagery**: High-resolution stitched 4096×4096 aerial orthophotography aligned to the terrain metric grid.
- **OpenStreetMap (Overpass API)**: 1,464+ real NZ roads (SH6, Frankton Rd, Crown Range Rd, Malaghans Rd, Arrowtown-Lake Hayes Rd, gravel backcountry tracks), Lake Wakatipu & Lake Hayes water polygons, 9,900+ real Queenstown/Arrowtown building footprints, and forest polygons.

### Baking Additional Southern NZ Regions
```bash
# Default Queenstown, Arrowtown & Crown Range (18.9 km x 12.2 km)
cargo run --release -p nz-map-baker -- --region queenstown

# With raw LINZ OpenTopography LiDAR .laz point-cloud refinement:
cargo run --release -p nz-map-baker -- --region queenstown --lidar-laz --lidar-tiles 6

# Other built-in Southern NZ presets:
cargo run --release -p nz-map-baker -- --region devils-staircase
cargo run --release -p nz-map-baker -- --region wanaka
cargo run --release -p nz-map-baker -- --region dunedin

# Any custom bounding box in New Zealand:
cargo run --release -p nz-map-baker -- --region custom --bbox -45.05,168.65,-44.94,168.89
```

## Hybrid Ray-Traced OpenGL 4.6 Renderer (`nz-drive`)
- **OpenGL 4.6 Compute Shader Min-Max Heightfield BVH Pyramid** (`minmax_pyramid.comp`) enabling real-time **kilometer-scale ray-traced Southern Alps mountain shadows** with soft penumbra.
- **True Off-Screen Ray-Traced Reflections** against the real Southern Alps heightfield & aerial texture on **Lake Wakatipu** (with Beer-Lambert glacial turquoise depth absorption, Gerstner/FBM capillary waves, and Fresnel) and on **dual-layer metallic clearcoat car paint & tinted glass**.
- **Ray-Marched Rayleigh + Mie Atmospheric Scattering**, Southern Hemisphere solar arc, volumetric sun shafts (god rays), HDR bloom, speed radial motion blur, and ACES filmic tone mapping.
- **Dynamic Time-of-Day** from Alpine Dawn -> Day -> Golden Hour -> Starlit Night with working car headlight cones and lit town windows.

## 20 Real-World Cars (1969–2024, 14 Brands)
Switch cars anytime in the **Garage (`G`)** or quick-cycle with **`[` / `]`**, and cycle factory paints with **`C`**:
- 1969 Ford Mustang Boss 429 • 1971 Nissan Skyline 2000GT-R (Hakosuka) • 1973 Porsche 911 Carrera RS 2.7
- 1984 Ferrari 288 GTO • 1987 Toyota Sprinter Trueno GT-Apex (AE86) • 1989 Mazda MX-5 Miata (NA)
- 1994 Toyota Supra RZ (A80) • 1995 Subaru Impreza WRX STI (GC8) • 1997 Land Rover Defender 110
- 1998 Mitsubishi Lancer Evolution V GSR • 1999 Nissan Skyline GT-R V-Spec (R34) • 2002 Mazda RX-7 Spirit R (FD3S)
- 2005 Honda NSX-R (NA2) • 2008 BMW M3 (E92) • 2015 Holden HSV GTS Maloo LSA
- 2019 Ford Ranger Raptor • 2022 Porsche 911 GT3 (992) • 2023 Lamborghini Huracán Sterrato
- 2024 Ferrari 296 GTB • 2024 Koenigsegg Jesko Attack

## Running the Game
```bash
cargo run --release -p nz-drive
```
Optional CLI flags:
```bash
cargo run --release -p nz-drive -- --car porsche_992_gt3 --spawn 1 --time 17.5
```

## Controls
| Key | Action |
|---|---|
| `W / A / S / D` or Arrow Keys | Drive / Steer / Brake / Reverse |
| `Space` | Handbrake (initiate drifts!) |
| `G` | Open / Close 20-Car Multi-Era Garage |
| `[` / `]` | Quick-swap Previous / Next Car |
| `C` | Cycle Factory Paint Color |
| `M` | Fast Travel Menu (Queenstown, Crown Range, SH6, Arrowtown, Arthurs Point, Lake Hayes) |
| `V` | Cycle Camera (Chase Far, Chase Close, Hood, 3/4 Showcase) |
| `P` | Photo Mode (orbit with `WASD`/`Q`/`E`, save PNG with `F12`) |
| `T` / `-` / `=` | Cycle / Scrub Time of Day |
| `L` | Toggle Headlights (Auto / On / Off) |
| `F3` | Toggle Hybrid Ray Tracing ON / OFF |
| `1` / `2` | Toggle ABS / Traction Control (TCS) |
| `R` | Reset Car onto Road |
| `U` | Mute / Unmute Procedural Engine Audio |
| `F11` / `F12` | Toggle Fullscreen / Save PNG Screenshot |
| `Esc` | Close Menu / Quit |
