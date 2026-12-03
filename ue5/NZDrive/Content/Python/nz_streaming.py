"""NZ-Drive world streaming helper (World Partition). Owner: world-streaming agent.

The contract is ue5/NZDrive/Content/Python/NZ_STREAMING.md. Every generator that puts something in the
level goes through this module instead of spawning directly. The grid itself is published in
ue5/NZDrive/Content/NZData/map_manifest.json -> "streaming", so offline scripts can tile to it.

The pure-geometry part (grids, cell_of, cell_key, bucket, split_polyline) works without Unreal, e.g.
    import sys; sys.path.insert(0, "ue5/NZDrive/Content/Python"); import nz_streaming as S
    S.cell_of(-856458.0, 415409.0)            -> (-43, 20)
    S.cell_key(*S.cell_of(-856458.0, 415409.0)) -> "Main_x-43_y20"

The Unreal part (spawn_*, adopt, register, partition_landscape, ...) needs the editor and the
NZStreamingLibrary C++ functions (Source/NZDrive/World/NZStreamingLibrary.*).
"""
import json
import math
import os
from contextlib import contextmanager

try:
    import unreal  # noqa: F401
except Exception:  # offline use (numpy / GDAL scripts)
    unreal = None

CONTRACT_VERSION = 1

_HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.normpath(os.path.join(_HERE, "..", "NZData", "map_manifest.json"))

# Defaults; overridden by map_manifest.json "streaming" if present (same numbers, single source of truth).
GRIDS = {
    "Main":    {"origin_cm": (0.0, 0.0), "cell_cm": 20000, "loading_range_cm": 60000, "block_on_slow_streaming": False,
                "max_actor_extent_cm": 20000},
    "Terrain": {"origin_cm": (-944692.56, -612257.184), "cell_cm": 204250, "loading_range_cm": 300000,
                "block_on_slow_streaming": True, "max_actor_extent_cm": 204250},
}
MAP_EXTENT_CM = (-944692.56, -612257.184, 944692.56, 612257.184)


def _load_manifest_grids():
    try:
        with open(MANIFEST, "r") as f:
            s = json.load(f).get("streaming") or {}
        for name, g in (s.get("grids") or {}).items():
            GRIDS[name] = {
                "origin_cm": tuple(float(v) for v in g["origin_cm"]),
                "cell_cm": int(g["cell_cm"]),
                "loading_range_cm": int(g["loading_range_cm"]),
                "block_on_slow_streaming": bool(g.get("block_on_slow_streaming", False)),
                "max_actor_extent_cm": float(g.get("max_actor_extent_cm", g["cell_cm"])),
            }
    except Exception:
        pass


_load_manifest_grids()

# ---------------------------------------------------------------------------------------------
# Content kinds. A generator names the kind; this table decides grid, HLOD layer and size limits.
# The world-streaming agent may retune grids / layers here without generators changing.
# ---------------------------------------------------------------------------------------------
HLOD_DIR = "/Game/Streaming/HLOD"
KINDS = {
    # kind:        grid,      spatially_loaded, hlod layer (asset name or None), max instance mesh extent (cm)
    "terrain":    ("Terrain", True,  None,               None),    # stand-in beyond 3 km: geography's always-loaded 32 m inner tiles (kind far)
    "water":      ("Terrain", True,  "HL_NZ_Water",      None),
    "road":       ("Main",    True,  "HL_NZ_Built",      20000),   # road surface tiles, kerbs, footpaths, aprons, islands, markings mesh tiles
    "structure":  ("Main",    True,  "HL_NZ_Built",      20000),   # bridges, retaining walls, culverts, barriers, guardrail runs
    "building":   ("Main",    True,  "HL_NZ_Built",      20000),   # buildings, lots (driveways, fences, hedges as built geometry)
    "vegetation": ("Main",    True,  "HL_NZ_Vegetation", 6000),    # trees, shelterbelts, shrubs, large rocks
    "prop":       ("Main",    True,  None,               3000),    # signs, poles, marker posts, letterboxes, furniture, parked cars, small rocks
    "grass":      ("Main",    True,  None,               1000),    # scattered ground cover not produced by landscape grass
    "global":     (None,      False, None,               None),    # sky, sun, fog, PPV, reflection captures, PlayerStart, managers
    "far":        (None,      False, None,               None),    # far-terrain proxy tiles, far lake surface (always loaded, no collision)
}

# HLOD layer definitions (created by ensure_hlod_layers() in the 'world' step; generators never create layers).
#   name:              (type,              cell_cm, loading_range_cm, spatially_loaded, parent)
HLOD_LAYERS = {
    "HL_NZ_Far":        ("MeshApproximate", 0,      0,       False, None),   # reserved (skyline merge), not used yet
    "HL_NZ_Built":      ("Instancing",      160000, 800000,  True,  None),   # roads, structures, buildings to 8 km
    "HL_NZ_Vegetation": ("Instancing",      160000, 600000,  True,  None),   # trees to 6 km
    "HL_NZ_Water":      ("Instancing",      0,      0,       False, None),   # always
    "HL_NZ_Terrain":    ("MeshMerge",       0,      0,       False, None),   # landscape uses its own landscape HLOD builder; always
}


# ---------------------------------------------------------------------------------------------
# Pure geometry (no Unreal needed)
# ---------------------------------------------------------------------------------------------
def grid_of_kind(kind):
    if kind not in KINDS:
        raise ValueError(f"nz_streaming: unknown kind '{kind}', expected one of {sorted(KINDS)}")
    return KINDS[kind][0]


def cell_of(x_cm, y_cm, grid="Main"):
    g = GRIDS[grid]
    c = float(g["cell_cm"])
    return int(math.floor((x_cm - g["origin_cm"][0]) / c)), int(math.floor((y_cm - g["origin_cm"][1]) / c))


def cell_key(ix, iy, grid="Main"):
    return f"{grid}_x{ix}_y{iy}"


def cell_bounds(ix, iy, grid="Main"):
    """(min_x, min_y, max_x, max_y) in cm."""
    g = GRIDS[grid]
    c = float(g["cell_cm"])
    x0 = g["origin_cm"][0] + ix * c
    y0 = g["origin_cm"][1] + iy * c
    return (x0, y0, x0 + c, y0 + c)


def cell_centre(ix, iy, grid="Main"):
    b = cell_bounds(ix, iy, grid)
    return (0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))


def cells_in_rect(min_x, min_y, max_x, max_y, grid="Main"):
    a = cell_of(min_x, min_y, grid)
    b = cell_of(max_x, max_y, grid)
    return [(ix, iy) for ix in range(a[0], b[0] + 1) for iy in range(a[1], b[1] + 1)]


def bucket(items, xy, grid="Main"):
    """Group items by cell. xy(item) -> (x_cm, y_cm). Returns {(ix, iy): [items]}."""
    out = {}
    for it in items:
        x, y = xy(it)
        out.setdefault(cell_of(x, y, grid), []).append(it)
    return out


def split_polyline(points, grid="Main", closed=False):
    """Cut a polyline [(x, y, z), ...] (cm) at cell boundaries of `grid`.

    Returns [((ix, iy), [pts...]), ...] in order. Boundary crossing points are inserted (z interpolated) and
    shared by both neighbours, so pieces meet exactly. Use for roads, kerbs, fences, guardrail, power lines,
    rivers: one mesh / spline actor per piece.
    """
    pts = [tuple(float(v) for v in p) for p in points]
    if closed and pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    if len(pts) < 2:
        return [(cell_of(pts[0][0], pts[0][1], grid), pts)] if pts else []
    g = GRIDS[grid]
    c = float(g["cell_cm"])
    ox, oy = g["origin_cm"]
    pieces = []
    cur_cell = cell_of(pts[0][0], pts[0][1], grid)
    cur = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        # parametric crossings of vertical and horizontal cell lines between a and b
        ts = []
        for axis, o in ((0, ox), (1, oy)):
            pa, pb = a[axis], b[axis]
            if pa == pb:
                continue
            ka, kb = math.floor((pa - o) / c), math.floor((pb - o) / c)
            lo, hi = (ka + 1, kb) if kb > ka else (kb + 1, ka)
            for k in range(lo, hi + 1):
                t = (o + k * c - pa) / (pb - pa)
                if 0.0 < t < 1.0:
                    ts.append(t)
        for t in sorted(set(ts)):
            p = tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
            cur.append(p)
            # cell just after the crossing
            q = tuple(a[i] + (b[i] - a[i]) * min(1.0, t + 1e-6) for i in range(3))
            nxt = cell_of(q[0], q[1], grid)
            if nxt != cur_cell:
                pieces.append((cur_cell, cur))
                cur_cell, cur = nxt, [p]
        cur.append(b)
    pieces.append((cur_cell, cur))
    return [(k, ps) for k, ps in pieces if len(ps) >= 2]


# ---------------------------------------------------------------------------------------------
# Unreal side
# ---------------------------------------------------------------------------------------------
def _ue():
    if unreal is None:
        raise RuntimeError("nz_streaming: Unreal functions need the editor (import unreal failed)")
    return unreal


def _lib():
    return _ue().NZStreamingLibrary


def _world():
    u = _ue()
    return u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()


def _log(msg):
    _ue().log(f"[NZStreaming] {msg}")


_hlod_cache = {}


def hlod_layer(name):
    if not name:
        return None
    if name not in _hlod_cache:
        _hlod_cache[name] = _ue().EditorAssetLibrary.load_asset(f"{HLOD_DIR}/{name}")
    return _hlod_cache[name]


_stats = {}


def _note(kind, n=1):
    _stats[kind] = _stats.get(kind, 0) + n


def _folder(kind, grid, cell):
    if grid is None:
        return f"NZ/{kind}"
    return f"NZ/{kind}/{cell_key(cell[0], cell[1], grid)}"


def _scratch_outside(x_cm, y_cm, radius_cm=0.0):
    """Scratch levels (nz_assembly.py): True if a thing at (x, y) with this radius lies wholly outside the area."""
    if not os.environ.get("NZ_SCRATCH"):
        return False
    try:
        import nz_assembly
        return not nz_assembly.in_scratch_bounds(x_cm, y_cm, radius_cm)
    except Exception:
        return False


def register(actor, kind, name=None, cell=None):
    """Make an already-spawned actor follow the contract: grid, spatial loading, HLOD layer, folder, label.

    The actor must already satisfy the size rule for its kind (see NZ_STREAMING.md); register() does not
    move or split it (use split_for_streaming for legacy multi-cell actors).
    """
    grid, spatial, layer, _ = KINDS[kind]
    if grid is not None and cell is None:
        loc = actor.get_actor_location()
        org, ext = actor.get_actor_bounds(False)
        cx, cy = (org.x, org.y) if (ext.x > 0 or ext.y > 0) else (loc.x, loc.y)
        cell = cell_of(cx, cy, grid)
    folder = _folder(kind, grid, cell)
    _lib().set_actor_streaming(actor, grid or "None", spatial, hlod_layer(layer), folder)
    if name:
        actor.set_actor_label(f"{name}_{cell_key(cell[0], cell[1], grid)}" if grid else name)
    _note(kind)
    return actor


def spawn_actor(actor_class, location, rotation=None, *, kind, name, cell=None):
    """Spawn any actor class (C++ or Blueprint) under the contract. Returns the actor (None when a scratch
    level is being built and the location is outside its area)."""
    u = _ue()
    if _scratch_outside(location.x, location.y, 2000.0):
        return None  # scratch level: outside the area under test
    eas = u.get_editor_subsystem(u.EditorActorSubsystem)
    a = eas.spawn_actor_from_class(actor_class, location, rotation or u.Rotator(0.0, 0.0, 0.0))
    return register(a, kind, name, cell)


def spawn_static_mesh(mesh, transform, *, kind, name, materials=None, collision=True, cast_shadow=True,
                      cull_distance_cm=0.0):
    """One StaticMeshActor (Nanite-capable) under the contract. Use for unique meshes: a road tile, a
    building tile, a bridge. The mesh must fit the kind's size rule."""
    u = _ue()
    if os.environ.get("NZ_SCRATCH"):
        try:
            r = float(mesh.get_bounds().sphere_radius) * max(abs(transform.scale3d.x), abs(transform.scale3d.y), 1.0)
        except Exception:
            r = 20000.0
        if _scratch_outside(transform.translation.x, transform.translation.y, r):
            return None  # scratch level: outside the area under test
    eas = u.get_editor_subsystem(u.EditorActorSubsystem)
    a = eas.spawn_actor_from_class(u.StaticMeshActor, transform.translation, transform.rotation.rotator())
    a.set_actor_scale3d(transform.scale3d)
    smc = a.static_mesh_component
    smc.set_static_mesh(mesh)
    for i, m in enumerate(materials or []):
        if m:
            smc.set_material(i, m)
    smc.set_cast_shadow(bool(cast_shadow))
    if not collision:
        smc.set_collision_profile_name("NoCollision")
        smc.set_collision_enabled(u.CollisionEnabled.NO_COLLISION)
    if cull_distance_cm and cull_distance_cm > 0:
        smc.set_editor_property("ld_max_draw_distance", float(cull_distance_cm))
    return register(a, kind, name)


def spawn_instances(mesh, transforms, *, kind, name, materials=None, collision=False, cast_shadow=True,
                    cull_distance_cm=0.0, hierarchical=True):
    """Instanced mesh under the contract: transforms are bucketed by the Main/Terrain cell of each instance
    location and one host actor (one HISM/ISM component) is spawned per cell. Returns [actors]."""
    u = _ue()
    grid, spatial, layer, _ = KINDS[kind]
    if os.environ.get("NZ_SCRATCH"):  # scratch level: only instances inside the area under test
        transforms = [t for t in transforms if not _scratch_outside(t.translation.x, t.translation.y)]
    if grid is None:
        buckets = {None: list(transforms)}
    else:
        buckets = bucket(transforms, lambda t: (t.translation.x, t.translation.y), grid)
    mats = [m for m in (materials or [])]
    out = []
    w = _world()
    for cell, xfs in buckets.items():
        if not xfs:
            continue
        label = f"{name}_{cell_key(cell[0], cell[1], grid)}" if cell is not None else name
        a = _lib().spawn_instanced_actor(w, mesh, mats, xfs, label, float(cull_distance_cm or 0.0),
                                         bool(collision), bool(cast_shadow), bool(hierarchical))
        if a:
            _lib().set_actor_streaming(a, grid or "None", spatial, hlod_layer(layer), _folder(kind, grid, cell))
            out.append(a)
            _note(kind)
    return out


def split_for_streaming(actor, kind):
    """Legacy adapter: split an actor that spans several cells (one HISM for the whole map, a road spline
    actor with hundreds of spline-mesh components) into per-cell actors. Instanced components are split by
    instance location, other primitive components by bounds centre. Gameplay-only remainder (spline data,
    metadata) stays on the original actor, which becomes always loaded if it still spans several cells.
    Returns the new actors (already registered)."""
    grid, spatial, layer, _ = KINDS[kind]
    if grid is None:
        return [register(actor, kind)]
    g = GRIDS[grid]
    u = _ue()
    news = _lib().split_actor_for_streaming(actor, float(g["cell_cm"]), u.Vector2D(*g["origin_cm"]),
                                            hlod_layer(layer), grid, f"NZ/{kind}")
    _note(kind, len(news))
    return list(news)


def _all_actors():
    u = _ue()
    return list(u.get_editor_subsystem(u.EditorActorSubsystem).get_all_level_actors())


@contextmanager
def adopt(kind, split=True):
    """Wrap a legacy spawner that does not use this module (e.g. a C++ NZLandscapeBuilder call):

        with nz_streaming.adopt("vegetation"):
            unreal.NZLandscapeBuilder.populate_alpine_biome(world, ...)

    Every actor that appears inside the block is split per cell (split=True) or registered as is."""
    before = set(a.get_path_name() for a in _all_actors())
    yield
    new = [a for a in _all_actors() if a.get_path_name() not in before]
    n_out = 0
    for a in new:
        if split and KINDS[kind][0] is not None:
            n_out += len(split_for_streaming(a, kind))
        else:
            register(a, kind)
            n_out += 1
    _log(f"adopt({kind}): {len(new)} new actors -> {n_out} streamed actors")


def partition_landscape(landscape, grid_size_components=2, kind="terrain"):
    """Split an ALandscape (imported in the World Partition level) into ALandscapeStreamingProxy actors of
    grid_size_components x grid_size_components components, on the Terrain grid, with the terrain HLOD layer."""
    grid, spatial, layer, _ = KINDS[kind]
    n = _lib().partition_landscape(landscape, int(grid_size_components), grid, hlod_layer(layer))
    _note(kind, n)
    _log(f"landscape partitioned into {n} streaming proxies ({grid_size_components}x{grid_size_components} components)")
    return n


def stats():
    return dict(_stats)


# --- world-streaming agent only: world creation, layers, validation, save --------------------------------
def grid_specs():
    u = _ue()
    specs = []
    for name, g in GRIDS.items():
        s = u.NZStreamingGridSpec()
        s.set_editor_property("name", name)
        s.set_editor_property("cell_size_cm", int(g["cell_cm"]))
        s.set_editor_property("loading_range_cm", float(g["loading_range_cm"]))
        s.set_editor_property("origin_cm", u.Vector2D(*g["origin_cm"]))
        s.set_editor_property("block_on_slow_streaming", bool(g["block_on_slow_streaming"]))
        specs.append(s)
    return specs


def ensure_hlod_layers():
    u = _ue()
    for name in ("HL_NZ_Far", "HL_NZ_Water", "HL_NZ_Terrain", "HL_NZ_Built", "HL_NZ_Vegetation"):
        typ, cell, rng, spatial, parent = HLOD_LAYERS[name]
        layer = _lib().ensure_hlod_layer(f"{HLOD_DIR}/{name}", typ, int(cell), float(rng), bool(spatial),
                                         hlod_layer(parent) if parent else None)
        _hlod_cache[name] = layer
        if layer:
            u.EditorAssetLibrary.save_loaded_asset(layer, False)
    return [_hlod_cache[n] for n in HLOD_LAYERS]


def new_world(level_path):
    """Create (replace) a World Partition level at level_path and configure the grids. Returns the world."""
    u = _ue()
    les = u.get_editor_subsystem(u.LevelEditorSubsystem)
    u.EditorLoadingAndSavingUtils.new_blank_map(False)  # nothing of the old level may stay loaded
    rel = level_path[len("/Game"):] if level_path.startswith("/Game") else level_path
    for d in (f"/Game/__ExternalActors__{rel}", f"/Game/__ExternalObjects__{rel}"):
        if u.EditorAssetLibrary.does_directory_exist(d):
            u.EditorAssetLibrary.delete_directory(d)
    if u.EditorAssetLibrary.does_asset_exist(level_path):
        u.EditorAssetLibrary.delete_asset(level_path)
    # files the asset registry did not know about (e.g. a crashed earlier build)
    content = os.path.normpath(os.path.join(_HERE, ".."))
    for sub in ("__ExternalActors__", "__ExternalObjects__"):
        p = os.path.join(content, sub, rel.lstrip("/"))
        if os.path.isdir(p):
            import shutil
            shutil.rmtree(p, ignore_errors=True)
    ok = les.new_level(level_path, True)
    if not ok:
        raise RuntimeError(f"nz_streaming.new_world: new_level({level_path}, partitioned) failed")
    w = _world()
    ensure_hlod_layers()
    if not _lib().configure_world_partition(w, grid_specs()):
        raise RuntimeError("nz_streaming.new_world: configure_world_partition failed")
    _log(f"world partition level {level_path} created; grids {list(GRIDS)}")
    return w


# Legacy content that predates the contract, matched by class name or label prefix (first match wins).
# action: "global" (always loaded), "far" (always loaded stand-in), "split" (per-cell), "skip".
_GLOBAL_CLASSES = {
    "DirectionalLight", "SkyAtmosphere", "VolumetricCloud", "SkyLight", "SphereReflectionCapture",
    "BoxReflectionCapture", "ExponentialHeightFog", "PostProcessVolume", "PlayerStart", "WorldDataLayers",
}
_ENGINE_SKIP = {"WorldDataLayers", "WorldSettings", "AbstractNavData", "LevelBounds", "LandscapeGizmoActiveActor",
                "BrushShape", "Brush", "DefaultPhysicsVolume", "GameplayDebuggerCategoryReplicator"}
LEGACY_RULES = [
    # (label prefix, kind)
    ("Lake_", "far"),                      # v54 lake planes (8 km single quads): always loaded until geography's per-cell water
    ("Road_", "road"),
    ("RoadNet_", "road"),
    ("NZ_JunctionAprons", "road"),
    ("NZ_RoundaboutIslands", "road"),
    ("NZ_Markings_", "road"),
    ("Civil_Bridge", "structure"),
    ("NZCivil_", "prop"),
    ("NZ_Signs_", "prop"),
    ("NZ_QLDC_", "prop"),
    ("NZ_Roundabout_Chevron", "prop"),
    ("NZB_", "building"),
    ("NZ_Urban_", "building"),
    ("NZ_TownLotDressing", "prop"),
    ("NZ_Alpine_Biome", "vegetation"),
    ("NZ_QuixelMegaplants", "vegetation"),
]


def _is_registered(a):
    try:
        return str(a.get_folder_path()).startswith("NZ/")
    except Exception:
        return False


def stream_unregistered(default_kind="prop"):
    """World-streaming agent: after all generators ran, bring every actor that is not yet registered under
    the contract (legacy spawners) onto the grids. Returns {kind: n_actors_after}."""
    u = _ue()
    out = {}
    for a in _all_actors():
        if a is None or _is_registered(a):
            continue
        cls = a.get_class().get_name()
        label = a.get_actor_label()
        if cls in _ENGINE_SKIP or cls.startswith("WorldPartition") or cls.startswith("HLOD"):
            continue
        if cls in _GLOBAL_CLASSES:
            register(a, "global")
            out["global"] = out.get("global", 0) + 1
            continue
        if cls in ("Landscape", "LandscapeStreamingProxy", "LandscapeProxy"):
            continue  # handled by partition_landscape
        kind = None
        for prefix, k in LEGACY_RULES:
            if label.startswith(prefix):
                kind = k
                break
        if kind is None:
            u.log_warning(f"[NZStreaming] unregistered actor '{label}' ({cls}) -> default kind '{default_kind}'")
            kind = default_kind
        if KINDS[kind][0] is None:
            register(a, kind)
            out[kind] = out.get(kind, 0) + 1
        else:
            n = len(split_for_streaming(a, kind))
            out[kind] = out.get(kind, 0) + n
    _log(f"stream_unregistered: {out}")
    return out


def validate_world(fail=False):
    """Report actors that break the contract (spatially loaded actor larger than its grid allows, instanced
    component spanning several cells, unexpected always-loaded actors). Returns the list of problems."""
    lim = {k: float(v["max_actor_extent_cm"]) * 1.5 for k, v in GRIDS.items()}  # 1.5: slack for mesh overhang
    probs = list(_lib().validate_streaming(_world(), list(lim.keys()), list(lim.values())))
    for p in probs[:200]:
        _ue().log_warning(f"[NZStreaming] CONTRACT: {p}")
    _log(f"validate_world: {len(probs)} problems")
    if fail and probs:
        raise RuntimeError(f"nz_streaming: {len(probs)} streaming contract violations")
    return probs


def world_partition_enabled():
    """The level phase builds a World Partition level when NZ_WORLD_PARTITION=1 (default flips to 1 once the
    streamed level is verified; see NZ_STREAMING.md)."""
    return os.environ.get("NZ_WORLD_PARTITION", "0") == "1"


def finalize_world():
    """World-streaming agent, end of the level phase: partition any landscape still whole, put legacy actors
    on the grids, report contract violations."""
    u = _ue()
    for a in _all_actors():
        if a and a.get_class().get_name() == "Landscape":
            if len(a.get_components_by_class(u.LandscapeComponent)) > 0:
                partition_landscape(a, int(os.environ.get("NZ_LANDSCAPE_GRID_COMPONENTS", "2")))
    stream_unregistered()
    return validate_world()


def save_world():
    """Save the World Partition level and every external actor package."""
    u = _ue()
    w = _world()
    ok = u.EditorLoadingAndSavingUtils.save_current_level()
    ok2 = u.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    _log(f"saved world {w.get_path_name()} (level={ok}, packages={ok2}); spawned by kind {stats()}")
    return bool(ok and ok2)
