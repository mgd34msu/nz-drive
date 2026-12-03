# NZ-Drive streaming contract (v1)

Owner: world-streaming agent. Every generator that puts content in the level follows this. It is deliberately small; the numbers live in `ue5/NZDrive/Content/NZData/map_manifest.json` → `"streaming"`, and the code lives in `ue5/NZDrive/Content/Python/nz_streaming.py`. If you need something this does not cover, ask; do not work around it.

## 1. What the level is

- `/Game/Maps/Queenstown_CrownRange` becomes a **World Partition** level: one file per actor (`Content/__ExternalActors__/...`), runtime hash `WorldPartitionRuntimeSpatialHash`. Generators no longer rewrite one giant `.umap`; each actor is its own package.
- The world-streaming agent creates the level, configures the grids and HLOD layers, runs the generators (phases in `setup_nz_world.py`), validates, builds HLODs and saves. **Generators never create, load or save levels.** They are called with the world already open.
- Nothing is kept loaded whole. Only kinds `global` and `far` are always loaded.

## 2. Grids (cm, UE world space, the frame of `roads_engineered.json`)

| Grid | Origin (cm) | Cell | Loading range | Block on slow streaming | Holds |
|---|---|---|---|---|---|
| `Main` | (0, 0) | 200 m (`20000`) | 600 m (`60000`) | no | roads, structures, buildings, props, vegetation, scattered grass |
| `Terrain` | (−944692.56, −612257.184) = landscape corner (−HX, −HY) | 2042.5 m (`204250`) = 4×4 landscape components | 3 km (`300000`) | yes | landscape streaming proxies, near water |

- **Cell index:** `ix = floor((x − origin_x) / cell)`, `iy = floor((y − origin_y) / cell)`. **Cell key:** `{grid}_x{ix}_y{iy}`, e.g. `Main_x-43_y20` (Queenstown CBD). `Main` covers ix −48…47, iy −31…30; `Terrain` covers ix 0…9, iy 0…5.
- 400 m is a multiple of the 200 m `Main` cell. Anyone currently bucketing at 400 m from (0, 0): switch the parameter to 200 m, or better, call `nz_streaming.spawn_instances`, which buckets for you. Do not keep 400 m buckets: an actor larger than a cell is promoted to a coarser level and loads from much farther away.
- `Main` and `Terrain` are separate runtime grids on purpose: the landscape grid follows the 510.6 m component layout from the landscape corner; content grids are round numbers from (0, 0). Content never needs to line up with landscape cells.
- Why these numbers: at 300 km/h (83 m/s) a car crosses a 200 m cell in 2.4 s. A 600 m range means everything within 500 m is guaranteed loaded at full detail (600 m minus the 100 m an actor may overhang its cell), which leaves 200 m (2.4 s at top speed) to stream a new row of cells before anything inside the 300 m full-detail band can be missing. About 40 `Main` cells (1.6 km², 0.7 % of the map) are loaded at a time. Beyond 600 m the HLOD stand-ins show (built content to 8 km, trees to 6 km); the terrain stand-in is always loaded.

Offline scripts (numpy, GDAL, Blender) read `map_manifest.json` → `streaming.grids`, or `import nz_streaming` (works without Unreal) and use `cell_of`, `cell_key`, `cell_bounds`, `bucket`, `split_polyline`.

## 3. Kinds

Every actor belongs to one kind. The kind decides grid, HLOD stand-in and size limit; you pass the kind, the helper does the rest.

| Kind | Grid | HLOD stand-in beyond the loading range | Max actor footprint |
|---|---|---|---|
| `terrain` | Terrain | geography's 32 m inner terrain tiles (kind `far`, always loaded, sunk 12 m under the landscape) | 2×2 landscape components |
| `water` | Terrain | same meshes instanced, always loaded (`HL_NZ_Water`) | one Terrain cell |
| `road` | Main | the same Nanite meshes instanced (`HL_NZ_Built`, to 8 km) | 200 m × 200 m |
| `structure` | Main | `HL_NZ_Built` | 200 m × 200 m |
| `building` | Main | `HL_NZ_Built` | 200 m × 200 m |
| `vegetation` | Main | instanced (`HL_NZ_Vegetation`, to 6 km) | one cell; one tree ≤ 60 m |
| `prop` | Main | none (invisible past 600 m) | one cell; one mesh ≤ 30 m |
| `grass` | Main | none | one cell; one mesh ≤ 10 m |
| `global` | always loaded | — | sky, sun, fog, post process, reflection captures, PlayerStart, managers only |
| `far` | always loaded | — | far-terrain proxy tiles and far lake surface; Nanite, no collision; ≤ 400 MB GPU total |

`HL_NZ_Far` (a merged, simplified skyline layer beyond 8 km) is reserved; it is not built yet. Beyond 8 km only the always-loaded terrain stand-ins and `far` content are drawn.

## 4. Rules

1. **Spawn through the helper.** In the level phase use `nz_streaming.spawn_actor`, `spawn_static_mesh`, `spawn_instances` (or `register` an actor you had to spawn yourself, immediately). Never leave an actor unregistered.
2. **Nothing may span the map.** A spatially loaded actor's 2D bounds must fit within one cell of its grid (200 m × 200 m for `Main`; a 10 % overhang is tolerated). No single mesh, HISM/ISM or spline actor may cover several cells.
   - Instanced content: one host actor per (cell, mesh). `spawn_instances` buckets by instance location.
   - Linear content (road surface, kerb, footpath, guardrail, wire rope, fence, hedge, power line, river): cut at cell boundaries with `nz_streaming.split_polyline(points, "Main")`. It inserts the crossing point into both pieces so they meet exactly. Then one mesh or spline actor per piece.
   - Unique meshes (road tiles, building tiles, bridges): one actor per mesh, mesh ≤ 200 m across. A bridge longer than 200 m is split into spans.
3. **Cell = bounds centre.** An actor lands in the `Main` cell that contains the centre of its bounds. You do not choose the cell; keep actors small and it follows.
4. **No hard references between spatially loaded actors.** World Partition loads referenced actors together, so a road actor that points at its neighbours pulls the whole chain into one cell. Shared data goes in assets (`UDataAsset`, JSON under `NZData/`) or soft references.
5. **Nothing reads the loaded world as a database.** Minimap, road names, speed limits, traffic paths, spawn points, the water height, teleport targets: read data files (`roads_engineered.json`, `map_manifest.json`, the geography water raster), never `TActorIterator` over content actors, because most of them are not loaded. `TActorIterator` is fine for `global` actors.
6. **No whole-map runtime generation.** Nothing at BeginPlay or Construction Script builds content for the entire map (for example scattering every tree, or HISM grass over the whole landscape). Landscape grass (grass types in the landscape material) is fine: it is generated around the camera per loaded component. Procedural scatter happens offline or in the build and is written per cell.
7. **Collision.** Drivable surfaces (landscape, road tiles, bridge decks) carry collision. They are on grids with ≥ 600 m range; the `Terrain` grid blocks the game rather than let the car fall through.
8. **Always-loaded budget.** `global` + `far` together stay under 400 MB GPU and 300 MB system memory. Anything else marked `is_spatially_loaded = False` is a bug; `validate_world()` reports it.
9. **Naming.** The helper labels actors `{name}_{cellkey}` and files them in outliner folder `NZ/{kind}/{cellkey}`. Use stable names (`Road_SH6_Frankton`, `Bld_Tile`, `Civil_GuardrailW`), no indices that change between builds, so actor packages stay stable.
10. **Materials and textures.** Texture streaming and virtual textures are on; large terrain/road textures should be virtual textures or have mips; never set `NeverStream` on content textures. Nanite on for everything opaque above about 2,000 triangles.

## 5. API (`nz_streaming.py`)

```python
import nz_streaming as S
S.cell_of(x_cm, y_cm, grid="Main") -> (ix, iy)
S.cell_key(ix, iy, grid="Main") -> "Main_x-43_y20"
S.cell_bounds(ix, iy, grid="Main") -> (min_x, min_y, max_x, max_y)
S.bucket(items, xy=lambda it: (x, y), grid="Main") -> {(ix, iy): [items]}
S.split_polyline(points_xyz, grid="Main", closed=False) -> [((ix, iy), [pts]), ...]

# in the editor, during the level phase (world already open):
S.spawn_actor(actor_class, location, rotation=None, kind=..., name=...) -> actor
S.spawn_static_mesh(mesh, transform, kind=..., name=..., materials=None, collision=True, cast_shadow=True, cull_distance_cm=0) -> actor
S.spawn_instances(mesh, transforms, kind=..., name=..., materials=None, collision=False, cast_shadow=True, cull_distance_cm=0, hierarchical=True) -> [actors]   # one per cell
S.register(actor, kind, name=None)               # adopt an actor you spawned yourself
with S.adopt(kind):                              # legacy C++ spawners: everything spawned inside is split per cell
    unreal.NZLandscapeBuilder.some_spawner(...)
S.partition_landscape(landscape, grid_size_components=2)   # geography, after ImportHeightmap16Bit
```

C++ actors can follow the same rules directly: set `RuntimeGrid` (`Main`/`Terrain`), `bIsSpatiallyLoaded`, the HLOD layer, and keep bounds within one cell. `UNZStreamingLibrary` (`Source/NZDrive/World/NZStreamingLibrary.h`) exposes `SetActorStreaming`, `SpawnInstancedActor` and `SplitActorForStreaming` for C++ builders.

## 6. Landscape (answer to geography)

The level phase creates the World Partition world first; geography keeps importing with `UNZLandscapeBuilder::ImportHeightmap16Bit` into that open world, with the actor at (−HX, −HY), and then calls `nz_streaming.partition_landscape(land, 2)`. That runs the engine's `FLandscapeConfigHelper::PartitionLandscape` and turns the landscape into `ALandscapeStreamingProxy` actors of 2×2 components (1021 m, 19 × 12 proxies, the last column one component wide), puts them on the `Terrain` grid (2042.5 m cells, 3 km range, aligned to the landscape corner). Geography does not create or save levels.

The far-terrain proxy beyond the map edge is kind `far`: Nanite static-mesh tiles, always loaded, no collision. Inside the map extent the terrain stand-in beyond the 3 km Terrain range is geography's 32 m inner tiles, always loaded (kind `far`) and sunk 12 m under the landscape, in integration builds as well as scratch builds. The engine's landscape HLOD is not used: its builder bakes textures, which needs rendering and recompiles shaders in the commandlet (2026-12-02: over 30 minutes of shader compiling for one 4.8 × 2.3 km test). Instancing stand-ins build with `-NullRHI`, with no shaders. Near water: kind `water`, split on the `Terrain` grid; far Lake Wakatipu outside the extent: kind `far`.

## 7. HLOD (stand-ins)

Built headless by the world-streaming agent after all generators have run:

```
UnrealEditor-Cmd NZDrive.uproject /Game/Maps/Queenstown_CrownRange -run=WorldPartitionBuilderCommandlet \
  -Builder=WorldPartitionHLODsBuilder -AllowCommandletRendering -unattended -nosplash
```

(through `scripts/ue_lock.sh`; the landscape stand-in bakes textures, which needs rendering, so not `-NullRHI`). Generators only choose the kind. For good stand-ins:

- `road`, `structure`, `building`: the stand-in instances your own meshes, so they must be Nanite (or have a cheap last LOD). Collision-only or hidden meshes go in kind `prop` so they get no stand-in.
- `vegetation`: every tree mesh needs Nanite or a cheap last LOD; the stand-in instances it to 6 km. Instanced *skinned* trees (Megaplants `UInstancedSkinnedMeshComponent`) get no stand-in from the engine's instancing builder; use static Nanite meshes for anything that must be visible past 600 m.
- `water`: the Instancing stand-in reuses the water meshes and material.

## 8. Runtime (game)

- **Streaming source.** The player controller is the streaming source.
- **`UNZStreamingSubsystem`** (`Source/NZDrive/World/NZStreamingSubsystem.*`, world-streaming agent):
  - **Fall guard.** While the cells within 50 m of the player pawn are not loaded, it holds the pawn: gravity off, velocity zero. `IsWaitingForStreaming()` is true meanwhile. Console variable `nz.Stream.FallGuard` (default 1).
  - **Prestreaming.** `AddPrestreamPoint(Location, Seconds)` streams a destination before the car goes there.
  - **Profiler.** `-NZStreamProfile=<json>` parks the car, drives a route at a fixed speed, logs frame times and memory, and takes shots.
- **`UNZStreamingLibrary`:**
  - `IsStreamingCompleteAt(World, Location, RadiusCm)`: non-blocking.
  - `FlushStreamingAt(World, Location, RadiusCm, TimeoutS)`: blocking. It adds a prestream point, loads until done, then flushes texture and Nanite streaming. Use it for capture and fast travel.
- In a world that is not partitioned (scratch levels, the v54 level), both return at once, so the hooks below are safe everywhere.

### Proposed hooks for the vehicles/HUD owner (smallest change; I do not edit these files)

1. `ANZHorizonGameMode::BeginNextBatchShot`, before every `Car->TeleportToLocation(...)`, `TeleportRolling(...)` and `FastTravelToSpot(...)`:
   `UNZStreamingLibrary::FlushStreamingAt(this, TargetLocation, 60000.f, 60.f);`
   This loads the destination's cells first, so the ground line trace in `TeleportToLocation` hits terrain.
2. `ANZHorizonGameMode::Tick`, in the capture condition, add `&& UNZStreamingLibrary::IsStreamingCompleteAt(this, Car->GetActorLocation(), 60000.f)` to `BatchFrames >= ReadyFrames && bMotionReady`.
   The per-shot watchdog stays as it is: 700 frames.
3. `ANZChaosVehiclePawn::TeleportToLocation` (fast travel and recovery): call `FlushStreamingAt` with the target before the line trace. For a non-blocking version, call `UNZStreamingSubsystem::AddPrestreamPoint` and wait for `IsStreamingCompleteAt` before placing the car.
4. HUD: while `GetWorld()->GetSubsystem<UNZStreamingSubsystem>()->IsWaitingForStreaming()` is true, draw a "Loading…" banner.

## 9. Checks

`nz_streaming.validate_world()` runs after the generators in every build and lists: spatially loaded actors larger than their grid allows, instanced components whose instances span several cells, always-loaded actors that are not `global`/`far`. Fix what it reports in your generator.

## 10. Existing generators that cannot stream as designed (what each owner must change)

Until they change, `nz_streaming.finalize_world()` splits their output per cell after the fact (`stream_unregistered`, matched by actor label), so the game streams now. This is a stop-gap: splitting after the fact costs build time and memory, and it cannot fix a single mesh that is larger than a cell.

| Generator (owner) | Problem | Change needed |
|---|---|---|
| `UNZLandscapeBuilder::PopulateAlpineBiome` (vegetation/geography) | one actor, one HISM per mesh for the whole map (grass, shrubs, trees, boulders) | scatter offline or per cell and call `nz_streaming.spawn_instances(mesh, xforms, kind="vegetation" / "grass")`; small ground cover belongs in landscape grass types instead of HISM |
| `UNZLandscapeBuilder::PopulateMegaplantsBiome` (vegetation) | one actor of `UInstancedSkinnedMeshComponent`s for the whole map; skinned instances get no HLOD stand-in, so these trees vanish beyond 600 m | per-cell spawning, and static Nanite tree meshes (ISM) for anything that must show at distance |
| `UNZLandscapeBuilder::SpawnTownLotDressing` (buildings) | one actor (`NZ_TownLotDressing_HISM`) for all lots in all towns | per-cell `spawn_instances`, kind `building` for driveways/fences/hedges, `prop` for furniture and parked cars |
| `UNZLandscapeBuilder::SpawnUrbanBuildingsHISM`, `SpawnPropsHISM` (buildings, roads, civil) | one actor per mesh over the whole map | `spawn_instances` |
| `ANZRoadSplineActor::BuildRoadFromPoints` (roads) | one actor per road; spline-mesh segments span many km | the road-network tiles (`nz_roads.spawn_roadnet`, 200 m tiles via `spawn_static_mesh`) replace it; until then the split moves segments to cell actors and leaves the spline data on an always-loaded remnant |
| `nz_buildings.spawn` (buildings) | 1.1 km tiles | tiles of ≤ 200 m (or one actor per building), via `spawn_static_mesh` |
| `nz_civil.spawn_all` (civil) | buckets at 400 m | `CELL_CM = 20000` (or read `streaming.grids.Main`) |
| v54 `Lake_Wakatipu_Water`, `Lake_Hayes_Water` planes (geography) | single 8 km quads | per-cell water (kind `water`) plus far lake (kind `far`); until then they are always loaded as `far` |
| `nz_geography.import_landscape` (geography) | must not save levels; must partition | call `nz_streaming.partition_landscape(land, 2)` after import; `finalize_world` does it if you do not |

## 11. Scratch levels: test your content on a small area (use this, not the main level)

Each agent tests on its own scratch level, built from a small area in minutes. The main level is built only by the integration run (section 12).

```
scripts/ue_lock.sh scripts/nz_scratch.sh <agent>_<name> <area | x0,y0,x1,y1> [kinds] [batch.json | auto | none]
# e.g.
scripts/ue_lock.sh scripts/nz_scratch.sh roads_junctions frankton_roundabout road,prop
scripts/ue_lock.sh scripts/nz_scratch.sh civil_bridge kawarau_bridge structure,road,prop
NZ_HOOKS=+mynewhook scripts/ue_lock.sh scripts/nz_scratch.sh veg_rows rural_speargrass vegetation
```

- **Output.** The level is `/Game/Scratch/<agent>_<name>` (replaced on each run). Logs and memory samples go to `data/work/streaming/scratch/<agent>_<name>/`. Captures go to `screenshots/wip/<agent>_<name>_<n>_<chase|cockpit>.png`.
- **Area.** A named standard area, or explicit bounds in Unreal cm. The named areas are 1 × 1 km. Their bounds and three road cameras each are in `map_manifest.json` → `streaming.test_areas`:

  | Name | Area |
  |---|---|
  | `qt_centre` | Queenstown town centre: Shotover, Beach, Camp, Stanley, Rees Streets, Marine Parade |
  | `qt_hill` | Queenstown Hill: Hallenstein, Dublin, Melbourne Streets |
  | `frankton_roundabout` | Frankton roundabout |
  | `kawarau_bridge` | Kawarau Falls bridge |
  | `arrowtown` | Buckingham Street |
  | `rural_speargrass` | Speargrass Flat Road |
  | `crown_zigzag` | Crown Range zigzag |
  | `arthurs_point` | Edith Cavell bridge |

  Use the named areas whenever you can, so captures are comparable between agents and versions.
- **Kinds.** `road`, `structure`, `building`, `vegetation`, `prop`, `water`. Only the hooks whose kinds you list run. Terrain (cropped to the area plus 500 m, `NZ_TERRAIN_MARGIN_CM`), the far terrain and the lighting always run. Other agents' content is included only if you ask for its kind.
- **Hooks.** `NZ_HOOKS=+name,-name` forces a hook in or out by name (section 12).
- **Capture.** With `auto` (the default), the capture runs 6 Showcase shots: the area's 3 road cameras, each from the chase and the cockpit camera. It uses the normal `-NZBatchShots` path (`NZ_QUALITY`, `NZ_TIME` and `NZ_CAR` change it). To use your own cameras, pass your own batch file; its cameras must lie inside the area. `none` builds the level without capturing.
- **What happens to content outside the area:**
  - `nz_streaming.spawn_*` skip it, and `spawn_*` may return `None` on a scratch build.
  - Anything a legacy spawner creates outside the area is cropped after its hook: instances and components outside are removed, and empty actors are deleted.
  - Generators that can cheaply skip work outside the area should call `nz_assembly.in_scratch_bounds(x_cm, y_cm, margin_cm)`, which is always true in a full build.
- **Failures.**
  - A content hook that raises is logged (`[NZAssembly] hook <name> ... FAILED`) and skipped; the build continues.
  - A failed **terrain** hook aborts the scratch build (`SCRATCH ABORTED`, exit 4, nothing saved, no capture).
  - If any hook of a kind you asked for failed, the level is saved but the capture is skipped (exit 7), unless `NZ_CAPTURE_ON_FAILURE=1`.
  - The summary line gives every hook's time. Hooks over 60 s log `SLOW HOOK`: make them skip work outside `nz_assembly.in_scratch_bounds()`.
  - The whole scratch build is killed after `NZ_SCRATCH_BUILD_TIMEOUT` (default 600 s).
- **Manifest overrides.** `NZ_GEO_MANIFEST` may be a bare file name in `Content/NZData/`. It is resolved and checked before Unreal starts (exit 6 if it is missing).
- **Budget.** A scratch build plus 6 shots must take under 8 minutes of lock time and stay under 12 GB of memory. The build runs with `-NullRHI` and starts on the engine's empty map, never the main level.
- **Landscape.** The scratch landscape is imported from the same heightmap at the same world position and the same landscape coordinates (`UNZStreamingLibrary::ImportLandscapeRegion`), so landscape materials map exactly as in the full level.

## 12. Hooks and the integration run

The level phase of `setup_nz_world.py` is a list of hooks. Each hook starts at a marker line at main()'s indentation:

```
    # @nz-hook <name> <kind[,kind]> <owner>
```

and runs to the next marker. `nz_assembly.py` executes the hooks in order, in one shared namespace (later hooks see earlier hooks' variables), and catches each hook's errors.

| Hook | Kinds | Owner |
|---|---|---|
| assets, level, lighting | global | streaming |
| terrain, cliffs | terrain | geography |
| water | water | geography |
| far_terrain | far | geography |
| road_assets | global | roads |
| roads | road | roads |
| civil | prop, structure | civil |
| buildings | building | buildings |
| veg_setup | global | vegetation |
| biome, megaplants | vegetation | vegetation |
| player_start, finalize | global | streaming |

- **Adding content.** Put it in your own module (for example `nz_roads.py`) and call it from your hook. A new piece of content gets a new hook: add a marker line with a new name, your kinds and your owner name. Keep hooks independent: a hook may read names that earlier `global` hooks define (assets, `world_ctx`, `actor_sys`, `manifest`, `road_excl_pts`), but must not need another agent's content hook to have run.
- **Integration run.** Only the hooks listed in `ue5/NZDrive/Content/Python/nz_hooks.json` → `integration` run, plus every `global` hook. The world-streaming agent and the coordinator own that list. A half-finished hook stays out of it, and its owner tests it on scratch levels with `NZ_HOOKS=+<name>`. When it is ready, ask for it to be added.
- **Who builds the main level.** Only the integration run (`scripts/build_and_verify.sh`, which sets `NZ_INTEGRATION=1`) builds the main level, not individual agents' test cycles. When `nz_hooks.json` → `require_integration_flag` is true, a level phase without `NZ_INTEGRATION=1` and without `NZ_SCRATCH` refuses to run.

## 13. Frame version guard (GOAL.md "Scale rule")

- **Stamp every product.** Every data product a hook reads carries the game-frame version it was built in:
  - JSON objects: a top-level `"frame_version": N`;
  - anything else (PNG, OBJ, mesh folders): a sidecar `<file>.frame.json` or `<dir>/FRAME.json` containing `{"frame_version": N}`.
- **Unstamped data** counts as frame 1 (v54 spherical equirectangular).
- **Declare your inputs.** Each hook's inputs are listed in `nz_hooks.json` → `data_files` (repo-relative paths). Hook owners keep their own list complete.
- **What the build checks.** Before any hook runs, `nz_assembly.py` compares every declared product of every hook that will run against `map_manifest.json` → `frame.frame_version`. It does this for scratch and integration builds alike.
- **On a mismatch** the build stops with `FRAME MISMATCH: hook '<name>': <file> is frame X, manifest is frame Y`.
- **Generators that load other files** can call `nz_assembly.read_frame_version(path)` themselves.
- **Grids do not change.** The streaming grids, cell keys and landscape layout are the same in frame 2: same origin, axes, units and extent numbers. Only content positions move, by up to about 16 m.
