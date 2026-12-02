# NZ-DRIVE — Unreal Engine 5.5 Edition (Southern New Zealand)

True **Forza Horizon 6–grade** Unreal Engine 5.5 architecture (**Nanite + Lumen GI & Reflections + Virtual Shadow Maps + Volumetric Clouds + Chaos Vehicles + PCG + SingleLayerWater**) built on **1:1 real-world Southern New Zealand** elevation & OpenStreetMap data (**Queenstown, Lake Wakatipu, Lake Hayes, Arrowtown & Crown Range Zigzag**).

## 1. Install Unreal Engine 5.5 on Linux (No Source Compile Needed!)
Epic distributes official precompiled Linux `.zip` binaries (~22 GB, unpacks to ~40 GB — you have 286 GB free):
1. Sign in with a free Epic Games account and download **Unreal Engine 5.5 for Linux** from:
   `https://www.unrealengine.com/en-US/linux`
2. Extract it into `~/UnrealEngine-5.5`:
   ```bash
   mkdir -p ~/UnrealEngine-5.5
   unzip ~/Downloads/Linux_Unreal_Engine_5.5*.zip -d ~/UnrealEngine-5.5
   ```
3. Run the automated build, asset import & world assembly launcher:
   ```bash
   cd /home/buzzkill/Projects/nz-drive
   ./ue5/run_ue5.sh --setup
   ```
   This compiles our C++ `NZDrive` module, runs `setup_nz_world.py` to import all real Poly Haven photogrammetry PBR textures + `ferrari.glb` / `aventador.glb`, generates the Lumen/Clearcoat/SingleLayerWater/Auto-Landscape master materials, spawns the real-world Southern Alps atmosphere + Lake Wakatipu + 1:1 OSM spline highways, and opens Unreal Editor!

## 2. One-Click 1:1 Real-World Queenstown–Crown Range Landscape Import
All exact 1:1 metric assets are already exported into `ue5/NZDrive/Content/NZData/`:
- **Heightmap**: `Queenstown_Height_16bit.png` (canonical UE5 `2017×2017` 16-bit PNG, `307.8m` Lake Wakatipu to `2,039.7m` Remarkables)
- **Weightmaps**: `weight_grass.png`, `weight_rock.png`, `weight_snow.png` (Laplacian alpine snow gullies!), `weight_road.png`
- **4K Aerial**: `Queenstown_Aerial_4K.jpg`
- **1:1 OSM Roads**: `roads_ue5.json` (`1,464` Catmull-Rom smoothed roads at exact NZTA widths: `7.6m` highway, `6.8m` Crown Range, `5.2m` gravel)

Inside Unreal Editor (`Queenstown_CrownRange.umap`):
1. Press **`Shift + 2`** (Landscape Mode) → **Import from File** → pick `Content/NZData/Queenstown_Height_16bit.png`.
2. Enter the exact 1:1 scale printed in `Content/NZData/map_manifest.json`:
   - **Scale**: `X = 937.20`, `Y = 607.40`, `Z = 338.26`
   - **Location Z**: `117375.0`
   - **Material**: `/Game/Materials/M_NZ_Landscape`
3. Click **Import** → Press **`Alt + P`** to drive!

## 3. Taking It All the Way to Forza Horizon 6 Photorealism (Free Built-In Fab / Megascans)
Inside Unreal Editor, open **Window → Fab** (100% free Quixel Megascans for UE5) and drop into a UE5 **PCG Graph** bound to our Landscape + `weight_grass.png` / `weight_rock.png`:
- **Nordic / Alpine Meadow Grass & Golden Tussock** (Nanite foliage swaying in wind — recreates FH6 Shot #5!)
- **Nordic Conifer / Pine Trees** (Nanite trees placed along `weight_grass` below 950m)
- **Icelandic / Alpine Slate Cliffs & Boulders** (Nanite cliffs along steep slopes)
- **Highway Steel W-Beam Guardrail** mesh assigned to `ANZRoadSplineActor::GuardrailMesh`

## 4. Exporting Any Other Southern NZ Region (Devil's Staircase, Wānaka, Dunedin, or Raw LINZ LiDAR)
```bash
# Devil's Staircase (SH6 Kingston -> Queenstown)
cargo run --release -p nz-map-baker -- --region devils-staircase --ue5-export ue5/NZDrive/Content/NZData

# Cardrona Valley & Lake Wānaka
cargo run --release -p nz-map-baker -- --region wanaka --ue5-export ue5/NZDrive/Content/NZData

# Fuse raw LINZ OpenTopography 1m LiDAR .laz point clouds!
cargo run --release -p nz-map-baker -- --region queenstown --lidar-laz --ue5-export ue5/NZDrive/Content/NZData
```

## 5. Performance Tuning for AMD Radeon 760M (Linux Vulkan SM6)
`Config/DefaultEngine.ini` is already pre-tuned for your Framework laptop's AMD 760M RDNA3 iGPU:
- **Vulkan SM6** + **Nanite** + **Software Lumen GI/Reflections** + **Virtual Shadow Maps** + **TSR (`r.ScreenPercentage=75`)**.
- If you move to a dedicated RTX / RX 7900 GPU later, toggle `r.Lumen.HardwareRayTracing=True` and `r.ScreenPercentage=100` in `DefaultEngine.ini`!
