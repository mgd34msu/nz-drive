# NZ-Drive goal (v55 onward)

Keep working on NZ-Drive (Unreal Engine 5.9, `~/Projects/nz-drive`) until unedited screenshots rendered by the game at its Showcase preset pass a blind review as captures from a current big-budget open-world driving game (Forza Horizon 5, The Crew Motorfest, Gran Turismo 7). Do not stop, report the work as finished, or ask whether to continue until the gate in section 8 is met on one version. The next version is v55.

## 1. Roles

Fable orchestrates and reviews. It sets priorities, writes the briefs, looks at every capture at full resolution, runs the blind reviews, accepts or rejects each piece of work, and commits each version. Opus subagents do all implementation. An agent saying something is fixed counts for nothing; only what is visible in a fresh capture counts.

## 2. Why the approach changes

Every reviewed version from v40 to v54 scored zero believable shots, and the ledger moved from 105 to 102 giveaways, which is noise. Fixing whatever reviewers complained about last, by tuning generated assets, has stopped producing gains. Three things change:

- **Real data replaces invented data.** The map is a real place and open data describes it far better than procedural scatter does.
- **Assets that have hit their ceiling are replaced, not tuned.** The car has been adjusted for fifteen versions and its cockpit, driver and wheels are still placeholder quality.
- **Progress is measured with instruments that can detect it**, and the gate is checked against real games so it is known to be passable.

## 3. Strategy, in order

**Viewpoint rule.** The game is played from the driver's seat of a car, on the ground, close up. Everything is judged from both the driver's seat and the third-person chase camera at road level, with equal weight, and effort goes where that view looks first, in this order of distance from the car:

- **0 to 30 m, the road corridor:** the cockpit and bonnet, the road surface and markings, kerb or shoulder, verge grass, drains, marker posts, signs, barriers, fences, hedges, gates, letterboxes, driveways, footpaths, power poles, parked cars. This band fills most of the frame and must hold up at arm's length.
- **30 to 300 m:** buildings and their lots, paddocks, tree rows, side roads.
- **Beyond 300 m:** hillsides, forest, mountains, lake.

The near band is built from ground-level evidence: street-level photographs of the real roads and council street-asset records. Aerial data is top-down and cannot show what a driver sees; it is used only to locate things in the middle and far bands.

0. **The road network is the backbone.** The 1:1 road data (`roads_engineered.json`: 145 roads, 119 km of centreline) is the fixed frame of the game. Its geometry is never moved, smoothed or simplified to make something else easier, and real features in it (crossings, junctions, signs) are never deleted to hide a defect. Terrain, kerbs, footpaths, lots, fences, buildings and vegetation are built outward from the road edges and must agree with them to within centimetres. Any other data source is aligned to the roads, not the reverse.
1. **Ground truth as measurement, never as a picture.** Aerial imagery is an analysis input only: it is used to work out what is where (land cover, hedges, tree rows, driveways, lot treatment, building roofs). Aerial photographs are never draped on the terrain or shown as a texture at any distance; everything the player sees is real-time 3D geometry and proper materials. Bring in LINZ aerial imagery (public `nz-imagery` bucket, 0.1 to 0.3 m, CC-BY 4.0), LINZ 1 m LiDAR terrain and surface models (public `nz-elevation` bucket), and council GIS layers (parcels, footpaths, kerbs). Derive from them: terrain colour at distance, fine terrain shape, a land-cover map that decides what grows where (pasture, lawn, tussock, scrub, conifer, willow and poplar, scree, rock, riverbed), and real tree positions and heights from the canopy height (surface minus terrain).
2. **Terrain and vegetation from that data**, everywhere on the map, so a random camera looks as good as a fixed one.
3. **Towns from parcels.** Every building on a real lot with boundary, driveway, lawn and garden; streets with kerb, footpath, berm, poles and parked cars; a real town centre.
4. **Cars.** Production-quality models with full interiors, a believable driver, correct wheels and lights, identical state in every capture. The garage includes many generations of Porsche (requested by the user): the 911 line from the original through G-series, 964, 993, 996, 997, 991 and 992, the 356, and as many of the 914, 924/944/968, 928, 959, Boxster and Cayman generations, Carrera GT, 918 Spyder and Taycan as can be sourced at that quality under a usable licence. The vehicle pipeline is data-driven so adding a car is a data entry plus a model, not new code. A car that cannot meet the standard is left out rather than shipped as a placeholder.
5. **Roads.** Surface wear and variation, irregular edges, correct New Zealand markings, one material across all segments.
6. **HUD**, then water, bridges, props, traffic and people.

After the first pass through this list, the ledger decides the order.

**Scale rule.** The geography matches real life, and the heights of mountains and hills are crucial. Heights are real heights above sea level (NZVD2016) from LiDAR, with vertical scale exactly 1: every summit, ridge, saddle, terrace, lake and river level, bridge deck and road is at its real altitude, checked against official heights and survey marks and reported in a table. Horizontally the world stays in its existing frame (a spherical equirectangular projection about the map centre), which is within 0.17 percent of true scale in each axis (32 m east-west and 21 m north-south across the whole map); the user has accepted an error of a fraction of a percent across the full game, so the frame is not changed. All data is placed in that one frame, consistently, so everything lines up with everything else. Up to v54 the terrain was up to 13 m wrong in height and displaced 9 m; that is what the LiDAR terrain fixes.

**Streaming rule.** The world is never loaded whole. Up to v54 the game was a single 190 MB level with everything in memory at once and only draw-distance culling, which is why one instance used about 25 GB; a 1:1 world with 350 km of road, 12,400 buildings and metre-scale terrain cannot work that way. The level uses World Partition (or equivalent tile streaming): terrain, roads, buildings, structures, signs, props and vegetation are split into grid cells that load around the player and unload behind, with merged low-detail stand-ins (HLOD) for what is far away, and textures and Nanite geometry streamed. Every generator writes its output per cell. Only small global things stay always loaded (sky, lights, the game mode, the far-terrain proxy). Memory in play is budgeted and measured: the Playable preset stays under 12 GB of system plus GPU memory while driving anywhere on the map, with no hitch when cells load at speed.

## 4. Two quality presets

- **Showcase** is used for every reviewed screenshot: the normal in-game renderer with `-game`, quality as high as it goes, no frame-rate minimum. No path tracer, no Movie Render Queue, no editing after capture. Wait for streaming, grass and temporal accumulation to settle before each capture. It stays selectable in photo mode.
- **Playable** is what a player uses on this machine (Radeon 760M integrated graphics). It must hold 30 fps at 1080p and keep working. It is not reviewed for looks, and nothing in Showcase is lowered to help it.

## 5. Capture set (every version, Showcase, 1920x1080 or higher)

Files are named `ue5_vNN_<name>.png` and written to `screenshots/versions/vNN/`. The set is produced by `scripts/build_and_verify.sh` and `scripts/generate_capture_batches.py`. `screenshots/README.md` describes the folder layout: `wip/` holds only current test captures an agent has opened at full size and would defend; rejected, debug and measurement frames stay under `data/work/<area>/`.

- Every position in groups a and b is captured twice: from the driver's seat (the cockpit camera, looking down the road through the windscreen, with the dashboard, wheel and the driver's hands in frame) and from the chase camera. Both views are reviewed and both must pass; neither is secondary.
- a) Ten fixed cameras, positions unchanged: arrowtown_village, crown_range, frankton_lake, frankton_roundabout, frankton_ysplit, kawarau_bridge, mcdonnell_alps, queenstown_city, showcase_34, queenstown_centre. The centre camera must be in the real town centre (Shotover Street, Beach Street, Marine Parade); in v54 it was on Queenstown Hill.
- b) Twelve chase-camera shots at road positions sampled with the version number as seed, at least four inside town boundaries.
- c) Three shots in motion at 120 km/h or more: highway, town street, mountain bends. The car must be upright and on the road.
- The car in every capture of groups a, b, c, e, f and g is the default player car, a Porsche (the 991.2 Carrera S until a better one supersedes it), not the Ferrari. The 991.2 is Racing Yellow by default (user request, 2026-12-02).
- d) For the Porsche 991.2 Carrera S, the Porsche 992 Turbo S and one other garage car chosen by the version seed: front three-quarter, side profile, wheel close-up, cockpit.
- e) frankton_lake and queenstown_centre at golden hour and at dusk with headlights and streetlights on.
- f) Kawarau Falls Bridge from off the bridge.
- g) The car partly in the lake.

The car's state is identical in every capture: lights off in daylight, same paint response, all materials loaded. Anything not captured is listed at the top of that version's review log with the reason.

## 6. Measurement

- **Inspection.** Fable looks at every capture of every version and writes down each giveaway before any reviewer is used.
- **Controls.** The reviewer prompt below is run on real in-game captures from the three reference games. If real captures fail it, the controls' pass rate becomes the bar in section 8. Controls are re-run whenever the prompt or reviewer model changes.
- **A/B against the previous version.** For each reviewed camera, a fresh reviewer with no context is shown the old and new capture in random order and asked which looks more like a shipped big-budget game and why. A version is progress only if it wins a clear majority and loses none badly. Any camera that got worse is fixed before moving on.
- **Verdict panel.** A fresh reviewer per shot, given only the image and this prompt, verbatim:

  > You are looking at a single screenshot. It is claimed to be an in-game capture from a big-budget open-world driving game released in the last three years by a major studio, comparable to Forza Horizon 5, The Crew Motorfest or Gran Turismo 7. Decide whether that claim is believable. Assume it may be false. Examine the whole frame at full resolution: the car, road surface, road edges, vegetation, terrain, buildings, water, sky, lighting, shadows, image sharpness, and anything that looks placeholder, repeated, flat, floating, clipped or broken. List every specific thing that would make an experienced player doubt the claim, and say where it is in the frame. Classify each as GIVEAWAY (on its own shows this is not such a game), WEAK (below that standard but not conclusive) or NIT. Then give a verdict: BELIEVABLE or NOT BELIEVABLE. Give NOT BELIEVABLE if there is any GIVEAWAY or more than three WEAK items. Do not be generous; a real release from such a studio has none of these.

  The panel runs at least every third version and whenever Fable judges that half the shots have no giveaway left: the ten fixed cameras plus six seeded shots from groups b to g, one reviewer each. No added context, no re-runs for a better answer. Full text goes in `screenshots/reviews/vNN.md` and the counts in `screenshots/reviews/ledger.md`.

## 7. What has to be true in the frame

- **Terrain.** Hillsides carry the colour variation of the real place at every distance; no tile pattern, no stretching, no smooth bare mounds, no stair-stepping. Cliffs, rock and scree where the real terrain has them. Snow with soft broken edges.
- **Ground cover.** What grows follows the land-cover map: grazed green pasture in paddocks, mown lawn in sections, tussock on dry hill country, bare gravel on riverbeds. Dense three-dimensional grass near the camera, no clumps dotted on a carpet, no hard line where cover stops, nothing growing on sealed road.
- **Trees.** Positioned where real trees stand: shelterbelts, poplar rows, willows on banks, wilding conifer stands, forest blocks with undergrowth. Full crowns, clean silhouettes, several species, distant trees matching near ones.
- **Towns.** Buildings on lots with fences or hedges, driveways meeting the road, lawns and gardens. Kerb and channel, footpaths of real width, berms, power poles and lines, signs, letterboxes, parked cars, people. No house repeated in one frame, no placeholder blocks. Queenstown centre has continuous shopfronts; Arrowtown reads as its historic main street.
- **New Zealand civil engineering.** The roads look, feel and interconnect the way New Zealand roads are actually designed and built, to the published standards, and where a real structure exists the game has that structure.
  - *Network:* every real road in the data is built (all classes, about 350 km and 1,464 ways, not the 145 arterial roads of v54), and every junction is a real junction of its real type.
  - *Geometry:* lane and shoulder widths, crossfall and superelevation, kerb and channel profiles, footpaths and berms, traffic islands, medians, slip lanes, turning bays and cul-de-sac heads follow Austroads, Waka Kotahi and NZS 4404 practice for the road's class.
  - *Junctions and roundabouts:* priority control, give-way and stop treatments, splitter islands, central islands with aprons, entry deflection, circulating lane widths and lane arrows as built in New Zealand, left-hand traffic throughout.
  - *Markings and delineation:* line types, widths, colours and dash patterns, limit lines, give-way triangles, arrows, flush medians, no-stopping lines, raised reflective markers, edge marker posts and chevron boards to the Waka Kotahi Traffic Control Devices Manual and MOTSAM.
  - *Signs:* correct New Zealand sign designs, sizes, mounting heights, lateral offsets and facings (regulatory, warning, advisory speed, direction and state-highway shields, street-name blades, one-lane-bridge priority signs), placed where the real ones are.
  - *Bridges and structures:* each real bridge modelled on the real structure (Kawarau Falls, Lower Shotover, Edith Cavell at Arthurs Point, the Arrow and Kawarau gorge crossings and the rest), with real deck width, barriers, piers, abutments and approach guardrail; one-lane bridges are one lane. Culverts, retaining walls, guardrail and wire-rope barrier where real roads have them.
  - *Surface:* chip seal on most roads, asphalt where it is really used (town centres, roundabouts, bridges), gravel where the road is unsealed.
- **Roads.** Chip seal with wheel-path polish, patches, cracks and sealed joints varying along the road. Worn markings that follow the Waka Kotahi manual. Irregular seal edge with a varying gravel shoulder. One material across all segments and junctions. Bridges modelled on the real structures.
- **Car.** Paint its named colour on every panel in every light. Lit lamps only when they should be. Round tyres with sidewall detail, real brake hardware, lined arches, a modelled and textured interior with working instruments, clean glass, a driver who looks like a person. Every garage car to the same standard, including each Porsche generation, each with its own correct proportions, wheels, lamps, interior, factory colours and handling data.
- **Lighting, sky and water.** Shadows with colour and detail, never crushed or milky. Clean clouds. Exposure consistent between locations and at dusk. Water with waves, depth colour, shoreline blend and foam, no dither or banding. The river flows.
- **HUD.** Reads as a finished product: one typeface, crisp at 1080p, deliberate spacing, no overlaps.
- **Never acceptable.** Default, checker or untextured materials; clipping; floating or sunken objects; z-fighting; a road that ends or changes abruptly; a flipped or airborne car in a driving shot.

## 8. Completion gate

All on one version, with no changes between capture and review:

- The full capture set from section 5 exists at the Showcase preset.
- Every shot has been through the verdict panel with three separate reviewers, and the share of BELIEVABLE verdicts is at least the share the real-game controls got from the same panel. If the controls pass every time, every shot must pass all three reviewers.
- Nothing from the "never acceptable" list appears in any shot.
- The Playable preset holds 30 fps at 1080p on this machine, measured and logged.
- The review log holds every verdict in full.

If the gate is not met: fix, make a new version, recapture everything, run it again.

## 9. Working rules

- One version per loop: brief, implement, capture the full set, inspect, A/B, accept or send back, commit. Commit messages state what is still wrong. "AAA" does not appear in file names, commit messages or the README until the gate has passed.
- Do not dress only what the cameras see and do not special-case capture positions.
- A defect that was fixed and has returned goes to the top of the list.
- This is a private game the user is making for themselves, not for distribution. Any data or asset that can be legitimately obtained is used (open data, council records with or without a stated licence, models the user has downloaded); licence terms are not a reason to hold work back or to ask the user. Sources are still recorded in `CREDITS.md`. Assets ripped from commercial games, or obtained by getting round a login or paywall, are still not used.
- **Plateau rule.** If three consecutive versions show no gain on the A/B and the ledger, stop iterating the same way: write down what is limiting it (assets, data, hardware, time), change the approach, and tell the user what was found. Work on unblocked areas continues meanwhile.
- Stop only for something that needs the user: a purchase, an account or credential, or a licence decision. Report it and continue with everything else.

## 10. Rules for implementation agents

- **One heavy job at a time, machine-wide.** This laptop has 31 GB of RAM shared with the integrated GPU, and one Showcase Unreal instance uses about 25 GB of it. On 2026-12-02 several agents' jobs running beside Unreal exhausted memory, the GPU driver failed, and the terminal and compositor crashed, losing the session for nine hours. Every Unreal compile, editor run and game launch, every Blender run, and any other job that may use more than about 2 GB of RAM (large raster or mesh processing) goes through `scripts/ue_lock.sh <command...>`. It waits for the lock, waits for enough free memory (set `NZ_MIN_AVAIL_GB=6` for a Blender or raster job; the default of 18 is for Unreal), and kills the job if memory runs out. Never start such a job outside it, in the background or otherwise. Process large rasters in tiles or with memory-mapped files, not whole arrays in RAM. Hold the lock for a whole build-and-capture cycle, not per command, and release it promptly.
- **Two lanes.** The default lane is for anything that starts Unreal. Blender and Python jobs that stay under 4 GB and never start Unreal use the light lane (`NZ_LOCK_CLASS=light scripts/ue_lock.sh <command>`): they queue only among themselves, may run beside one Unreal job, start only with 10 GB available, and are killed first if memory runs short. Both lanes are first come, first served; `NZ_LOCK_PRIORITY` is set only when the orchestrator says so, for one job. In-game tests run on small scratch levels (`scripts/nz_scratch.sh`, `NZ_STREAMING.md` section 11), never by rebuilding the main level; each locked job stays under about 10 minutes. A level-phase hook does nothing unless its owner's environment variable is set, until the orchestrator adds it to the integration list, and never generates assets.
- **Never edit a shared script in place.** `scripts/ue_lock.sh`, `scripts/nz_scratch.sh` and `scripts/build_and_verify.sh` are read by running and queued jobs; bash reads a script as it goes, so an in-place edit kills those jobs with a syntax error (this killed the Porsche import on 2026-12-02). Write the new version to a temporary file, check it with `bash -n`, and replace the old one with `mv`.
- **Small scripts do not queue.** A Python script whose peak memory you have measured below 1 GB (texture generation, look-ups, JSON and geometry bookkeeping) runs directly, without `ue_lock.sh`, one at a time per agent. The light lane is for Blender and for raster or mesh processing between 1 and 4 GB. If you have not measured it, it goes in the lane.
- **Asset-only Unreal jobs must not load the main level.** The editor opens the project's startup map (the 190 MB monolithic Queenstown_CrownRange level, 10 to 14 GB resident) unless told otherwise. Any job that only imports or builds assets (meshes, materials, textures, data assets) passes `/Engine/Maps/Entry` as the map argument straight after the .uproject path, and `-NullRHI` unless it needs to render. Only jobs that edit or capture a level load one, and then a scratch level, not the main level.
- **One background task per job, and no watchers.** Launch a queued job as a single background command. Its own exit wakes you, so do not start a separate wait, log follower or poll beside it, and do not wait for the "acquired" line. When it exits, read its log once. At most one job of yours may be queued or running at a time: queue the next one only after the previous one has exited. Never wait with `until ! pgrep -f "name"` (the waiting shell matches itself and never exits). Do not queue the same job twice. Background shells pile up in the user's task list and hide what is really running.
- The scratchpad under `/tmp` is wiped by a reboot. Keep anything you need to resume (cycle scripts, capture batch files, backups) under `data/work/<your area>/`, which git ignores.
- Edit only the files your brief assigns. Put new logic in new modules and hook them in with minimal edits to shared files (`setup_nz_world.py` is shared by everyone). Never release the lock with C++ that does not compile. If a build fails in a file you do not own, release the lock, wait three minutes and retry; after five failures report it.
- Test captures go to the top level of `screenshots/wip/` with a prefix naming your area, only after you have opened them at full size and judged them worth showing; overwrite or delete your own superseded captures, and keep rejected, debug and measurement frames under `data/work/<area>/`. Do not write `ue5_vNN_*` files, do not commit, do not push; Fable runs the version capture and commits.
- Fetch scripts are re-runnable and cache what they download under `data/` (ignored by git). Python packages go in `.venv`. System packages may be installed with pacman only when a task cannot be done otherwise (Blender, GDAL), and are listed in the report.
- Never put the user's name, email or project details in requests to outside services.
- Report back: what changed and in which files, the paths of the captures that show it, what you verified by looking at those captures, what is still wrong, and anything that needs the user.
