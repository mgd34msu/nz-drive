"""NZ-Drive level assembly runner. Owner: world-streaming agent. Contract: NZ_STREAMING.md, sections 11 and 12.

The level phase of setup_nz_world.py is split into hooks by marker lines of the form

    # @nz-hook <name> <kind[,kind...]> <owner>

(at the indentation of main()'s body). Each hook is the code from its marker to the next marker. This
runner executes the hooks one by one in a shared namespace. A hook that raises is logged and skipped; the
run continues.

Two modes:
  * Integration (default, no NZ_SCRATCH): builds the main level. Only hooks listed in nz_hooks.json
    "integration" run. The world-streaming agent and the coordinator control that list.
  * Scratch (NZ_SCRATCH=<agent>_<name>): builds /Game/Scratch/<NZ_SCRATCH> from a small area only. It never
    touches the main level.
      NZ_AREA=<name from map_manifest.json streaming.test_areas>  or  NZ_BOUNDS=x0,y0,x1,y1 (cm)
      NZ_ONLY=road,structure,building,vegetation,prop,water   kinds to include (terrain and global always)
      NZ_HOOKS=+hook,-hook                                    force a hook in or out by name
      NZ_TERRAIN_MARGIN_CM=50000                              terrain margin around the bounds
      NZ_SCRATCH_SAVE=1                                       set to 0 to dry-run
    In scratch mode the terrain is imported cropped, keeping full-map landscape coordinates.
    nz_streaming.spawn_* skip content outside the bounds. Everything else a hook spawns is cropped to the
    bounds afterwards: instances outside are removed, components outside destroyed, empty actors deleted.
"""
import json
import os
import re
import time
import traceback

import unreal

_HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS_JSON = os.path.join(_HERE, "nz_hooks.json")
MARK = re.compile(r"^    # @nz-hook (\S+) (\S+) (\S+)\s*$")
ALWAYS_KINDS = {"global", "terrain", "far"}
NO_CROP_KINDS = {"global", "far"}


def _log(m):
    unreal.log(f"[NZAssembly] {m}")


def _warn(m):
    unreal.log_warning(f"[NZAssembly] {m}")


# --------------------------------------------------------------------------------------------- configuration
def scratch_name():
    return os.environ.get("NZ_SCRATCH", "").strip()


def scratch_level_path():
    n = re.sub(r"[^A-Za-z0-9_]", "_", scratch_name())
    return f"/Game/Scratch/{n}"


def _manifest():
    with open(os.path.join(_HERE, "..", "NZData", "map_manifest.json")) as f:
        return json.load(f)


def scratch_bounds():
    """(x0, y0, x1, y1) cm of the scratch area, or None outside scratch mode."""
    if not scratch_name():
        return None
    b = os.environ.get("NZ_BOUNDS", "").strip()
    if b:
        v = [float(t) for t in re.split(r"[,\s]+", b) if t]
        return (min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3]))
    area = os.environ.get("NZ_AREA", "").strip()
    areas = (_manifest().get("streaming") or {}).get("test_areas") or {}
    if area in areas:
        return tuple(float(t) for t in areas[area]["bounds_cm"])
    raise RuntimeError(f"NZ_SCRATCH needs NZ_BOUNDS=x0,y0,x1,y1 or NZ_AREA=<one of {sorted(areas)}>")


def wanted_kinds():
    k = {t.strip() for t in os.environ.get("NZ_ONLY", "").split(",") if t.strip()}
    return k | ALWAYS_KINDS


def _hook_overrides():
    inc, exc = set(), set()
    for t in os.environ.get("NZ_HOOKS", "").split(","):
        t = t.strip()
        if t.startswith("-"):
            exc.add(t[1:])
        elif t.startswith("+"):
            inc.add(t[1:])
        elif t:
            inc.add(t)
    return inc, exc


def runner_active():
    """Scratch builds always use the hook runner; the main level uses it when NZ_HOOK_RUNNER=1 or nz_hooks.json
    "runner_for_integration" is true (until then the level phase runs inline as before; hook markers are comments)."""
    if scratch_name() or os.environ.get("NZ_HOOK_RUNNER") == "1":
        return True
    try:
        with open(HOOKS_JSON) as f:
            return bool(json.load(f).get("runner_for_integration", False))
    except Exception:
        return False


def _require_integration_flag():
    try:
        with open(HOOKS_JSON) as f:
            return bool(json.load(f).get("require_integration_flag", False))
    except Exception:
        return False


def integration_hooks():
    try:
        with open(HOOKS_JSON) as f:
            return list(json.load(f).get("integration", []))
    except Exception as ex:
        _warn(f"cannot read {HOOKS_JSON}: {ex}; running every hook")
        return None


# --------------------------------------------------------------------------------------------- frame guard
REPO = os.path.normpath(os.path.join(_HERE, "..", "..", "..", ".."))


def manifest_frame_version(manifest=None):
    """Frame of the manifest the build uses: NZ_GEO_MANIFEST (pre-switch tests against the next manifest) wins."""
    alt = os.environ.get("NZ_GEO_MANIFEST")
    if alt:
        p = alt if os.path.isabs(alt) else os.path.join(_HERE, "..", "NZData", alt)
        with open(p) as f:
            manifest = json.load(f)
    m = manifest if manifest is not None else _manifest()
    return int(((m.get("frame") or {}).get("frame_version")) or 1)


def read_frame_version(path):
    """Frame version a data product was built in: top-level "frame_version", or "frame": {"frame_version"} (JSON
    objects), or a sidecar "<path>.frame.json" / "<dir>/FRAME.json" for non-JSON products. None if unstamped
    (unstamped data is v54, frame 1)."""
    for side in (path + ".frame.json", os.path.join(path, "FRAME.json") if os.path.isdir(path) else None):
        if side and os.path.exists(side):
            with open(side) as f:
                return int(json.load(f).get("frame_version"))
    if path.endswith(".json") and os.path.isfile(path):
        with open(path) as f:
            head = f.read(4096)
        # cheap path for big files: look for the stamp near the top before parsing everything
        m = re.search(r'"frame_version"\s*:\s*(\d+)', head)
        if m:
            return int(m.group(1))
        try:
            with open(path) as f:
                d = json.load(f)
            if isinstance(d, dict):
                if "frame_version" in d:
                    return int(d["frame_version"])
                if isinstance(d.get("frame"), dict) and "frame_version" in d["frame"]:
                    return int(d["frame"]["frame_version"])
        except Exception:
            pass
    return None


def hook_data_files():
    try:
        with open(HOOKS_JSON) as f:
            return json.load(f).get("data_files", {})
    except Exception:
        return {}


def check_frames(hook_names, manifest=None):
    """Every data product a hook that is about to run declares (nz_hooks.json "data_files") must be in the frame
    the manifest declares. Returns a list of problems (empty = consistent)."""
    want = manifest_frame_version(manifest)
    files = hook_data_files()
    probs = []
    for h in hook_names:
        for rel in files.get(h, []):
            p = rel if os.path.isabs(rel) else os.path.join(REPO, rel)
            if not os.path.exists(p):
                continue
            v = read_frame_version(p)
            v_eff = 1 if v is None else v
            if v_eff != want:
                probs.append(f"hook '{h}': {rel} is frame {v if v is not None else '1 (unstamped)'}, manifest is frame {want}")
    return probs


# --------------------------------------------------------------------------------------------- hook parsing
def parse_hooks(src_path):
    """[(name, kinds:set, owner, first_line_no, code)] from setup_nz_world.py."""
    lines = open(src_path).read().split("\n")
    marks = []
    for i, l in enumerate(lines):
        m = MARK.match(l)
        if m:
            marks.append((i, m.group(1), set(m.group(2).split(",")), m.group(3)))
    hooks = []
    for j, (i, name, kinds, owner) in enumerate(marks):
        if name == "end":
            break
        end = marks[j + 1][0] if j + 1 < len(marks) else len(lines)
        body = lines[i + 1:end]
        ded = []
        for l in body:
            if l.startswith("    "):
                ded.append(l[4:])
            elif l.strip() == "":
                ded.append("")
            else:  # left the function body
                break
        hooks.append((name, kinds, owner, i + 2, "\n".join(ded)))
    return hooks


def _actor_paths():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    return {a.get_path_name(): a for a in eas.get_all_level_actors() if a}


# --------------------------------------------------------------------------------------------- scratch crop
def crop_actor(a, b):
    lib = getattr(unreal, "NZStreamingLibrary", None)
    if lib is not None and hasattr(lib, "crop_actor_to_bounds"):
        return lib.crop_actor_to_bounds(a, unreal.Vector2D(b[0], b[1]), unreal.Vector2D(b[2], b[3]))
    # fallback without the C++ helper: keep or delete whole actors
    org, ext = a.get_actor_bounds(False)
    if org.x + ext.x < b[0] or org.x - ext.x > b[2] or org.y + ext.y < b[1] or org.y - ext.y > b[3]:
        unreal.get_editor_subsystem(unreal.EditorActorSubsystem).destroy_actor(a)
        return False
    return True


def _new_scratch_level():
    path = scratch_level_path()
    unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    return path


# --------------------------------------------------------------------------------------------- runner
def run_level(g, **seed):
    """Run the level phase hook by hook. g = setup_nz_world globals(); seed = locals main() computed earlier."""
    t_start = time.time()
    src = g["__file__"]
    hooks = parse_hooks(src)
    scratch = bool(scratch_name())
    bounds = scratch_bounds() if scratch else None
    kinds = wanted_kinds()
    inc, exc = _hook_overrides()
    integ = None if scratch else integration_hooks()

    ns = dict(g)
    ns.update(seed)
    ns["_NZ_IN_RUNNER"] = True
    ns["__name__"] = "nz_level_assembly"
    # defaults for names one hook defines and later hooks read, so a skipped hook does not break the next one
    ns.setdefault("road_excl_pts", [])
    ns.setdefault("civil_done", False)
    ns["world_ctx"] = None

    if not scratch and os.environ.get("NZ_INTEGRATION") != "1" and _require_integration_flag():
        _warn("REFUSED: the main level is assembled only by an integration run (NZ_INTEGRATION=1, "
              "scripts/build_and_verify.sh). To test content, build a scratch level: scripts/nz_scratch.sh (NZ_STREAMING.md section 11).")
        return False
    if scratch:
        os.environ["NZ_WORLD_PARTITION"] = os.environ.get("NZ_SCRATCH_WP", "0")
        _log(f"SCRATCH {scratch_level_path()} bounds={bounds} kinds={sorted(kinds)} hooks+={sorted(inc)} hooks-={sorted(exc)}")
    else:
        _log(f"INTEGRATION hooks enabled: {integ if integ is not None else 'ALL'}")

    # frame guard: refuse to mix data products built in different game frames (GOAL.md "Scale rule")
    def _will_run(name, hk):
        if name in exc:
            return False
        if name in inc:
            return True
        if scratch:
            return bool(hk & kinds) or name in ("level", "finalize")
        return integ is None or name in integ or "global" in hk
    to_run = [n for n, hk, o, l, c in hooks if _will_run(n, hk)]
    fprobs = check_frames(to_run, seed.get("manifest"))
    if fprobs:
        for p in fprobs:
            unreal.log_error(f"[NZAssembly] FRAME MISMATCH: {p}")
        raise RuntimeError("FRAME MISMATCH: " + "; ".join(fprobs))
    _log(f"frame check: {len(to_run)} hooks, all declared data in frame {manifest_frame_version(seed.get('manifest'))}")

    report = []
    for name, hk, owner, line0, code in hooks:
        if name in exc:
            run = False
        elif name in inc:
            run = True
        elif scratch:
            run = bool(hk & kinds)
        else:
            run = integ is None or name in integ or "global" in hk
        if scratch and name in ("level", "finalize"):
            run = False  # replaced below
        if scratch and name == "level":
            import nz_streaming as _nzs
            ns["_nzs"] = _nzs
            ns["_nz_wp"] = os.environ.get("NZ_SCRATCH_WP", "0") == "1"
            if ns["_nz_wp"]:  # World Partition scratch level (streaming tests)
                ns["level_path"] = scratch_level_path()
                _nzs.new_world(ns["level_path"])
            else:
                ns["level_path"] = _new_scratch_level()
            ns["actor_sys"] = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
            report.append((name, "scratch-level", 0.0, 0))
            continue
        if not run:
            report.append((name, "skipped", 0.0, 0))
            continue
        before = _actor_paths() if scratch else None
        t0 = time.time()
        status = "ok"
        try:
            exec(compile("\n" * (line0 - 1) + code, src, "exec"), ns)
        except Exception as ex:  # a broken hook must not abort the build
            status = f"FAILED {type(ex).__name__}: {ex}"
            tb = traceback.format_exc().replace("Traceback (most recent call last)", "hook stack")
            for l in tb.rstrip().split("\n")[-12:]:
                _warn(f"  {name}: {l}")
        if ns.get("world_ctx") is None:
            ns["world_ctx"] = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        n_new = 0
        if scratch and before is not None:
            after = _actor_paths()
            new = [a for p, a in after.items() if p not in before]
            n_new = len(new)
            if not (hk & NO_CROP_KINDS):
                kept = sum(1 for a in new if crop_actor(a, bounds))
                n_new = kept
        dt = time.time() - t0
        report.append((name, status, dt, n_new))
        _log(f"hook {name} ({','.join(sorted(hk))}, {owner}): {status} in {dt:.1f} s" + (f", {n_new} actors kept" if scratch else ""))
        if dt > 60.0:
            _warn(f"SLOW HOOK {name} ({owner}): {dt:.0f} s" + (" on a scratch build; make it skip work outside nz_assembly.in_scratch_bounds()" if scratch else ""))
        if scratch and status != "ok" and "terrain" in hk:
            # the ground everything stands on: a scratch level without it is worthless
            unreal.log_error(f"[NZAssembly] SCRATCH ABORTED: terrain hook '{name}' failed ({status}); nothing saved, no capture")
            raise RuntimeError(f"SCRATCH ABORTED: terrain hook '{name}' failed: {status}")

    saved = None
    if scratch:
        # PlayerStart inside the area (first camera of a named area, else the centre at the hero spawn height)
        try:
            area = (_manifest().get("streaming") or {}).get("test_areas", {}).get(os.environ.get("NZ_AREA", ""))
            if area and area.get("cameras"):
                x, y, z, yaw = area["cameras"][0]["teleport"]
            else:
                x, y = 0.5 * (bounds[0] + bounds[2]), 0.5 * (bounds[1] + bounds[3])
                z, yaw = 60000.0, 0.0
            for a in _actor_paths().values():
                if a.get_class().get_name() == "PlayerStart":
                    a.set_actor_location_and_rotation(unreal.Vector(x, y, z + 300.0), unreal.Rotator(roll=0.0, pitch=0.0, yaw=yaw), False, True)
        except Exception as ex:
            _warn(f"PlayerStart relocation failed: {ex}")
        if os.environ.get("NZ_SCRATCH_SAVE", "1") != "0" and ns.get("_nz_wp"):
            try:
                ns["_nzs"].finalize_world()
            except Exception as ex:
                _warn(f"finalize_world failed: {ex}")
            saved = ns["_nzs"].save_world()
            _log(f"SCRATCH SAVED {scratch_level_path()} ok={saved} (World Partition)")
        elif os.environ.get("NZ_SCRATCH_SAVE", "1") != "0":
            w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
            saved = unreal.EditorLoadingAndSavingUtils.save_map(w, scratch_level_path())
            _log(f"SCRATCH SAVED {scratch_level_path()} ok={saved}")
    _log("hook summary: " + "; ".join(f"{n}={s.split(':')[0]}({d:.1f}s)" for n, s, d, k in report))
    failed = [n for n, s, d, k in report if s.startswith("FAILED")]
    if failed:
        # nz_scratch.sh skips the capture when a hook of a kind the caller asked for failed
        req = {n for n, hk, o, l, c in hooks if hk & (kinds - {"global", "far"})} if scratch else set()
        _warn(f"FAILED HOOKS: {','.join(failed)}" + (f" | REQUESTED KIND FAILED: {','.join(sorted(set(failed) & req))}" if set(failed) & req else ""))
    _log(f"level assembly done in {time.time() - t_start:.0f} s")
    return saved


# --------------------------------------------------------------------------------------------- generator helpers
def in_scratch_bounds(x_cm, y_cm, margin_cm=0.0):
    """True outside scratch mode; inside it, whether (x, y) lies in the scratch bounds (+margin)."""
    b = scratch_bounds() if scratch_name() else None
    if b is None:
        return True
    return b[0] - margin_cm <= x_cm <= b[2] + margin_cm and b[1] - margin_cm <= y_cm <= b[3] + margin_cm


def terrain_bounds():
    b = scratch_bounds()
    m = float(os.environ.get("NZ_TERRAIN_MARGIN_CM", "50000"))
    return (b[0] - m, b[1] - m, b[2] + m, b[3] + m)


def import_landscape_scratch(world_ctx, manifest, mat_landscape):
    """Scratch levels: the same landscape nz_geography.import_landscape builds, cropped to the scratch bounds plus
    NZ_TERRAIN_MARGIN_CM, at full-map landscape coordinates (same world position, same material mapping)."""
    nzdata = os.path.normpath(os.path.join(_HERE, "..", "NZData"))
    path = os.path.join(nzdata, manifest["heightmap_file"])
    loc = unreal.Vector(0.0, 0.0, manifest["landscape_origin_z_cm"])
    scale = unreal.Vector(manifest["landscape_scale_x"], manifest["landscape_scale_y"], manifest["landscape_scale_z"])
    w = int(manifest.get("heightmap_width", manifest.get("heightmap_size", 2017)))
    h = int(manifest.get("heightmap_height", manifest.get("heightmap_size", 2017)))
    tb = terrain_bounds()
    if (w - 1) % 254 == 0 and (h - 1) % 254 == 0:   # 2 m LiDAR layout (UNZLandscapeBuilder::ImportHeightmap16BitEx)
        args = (127, 2, 0, 0.5, 1.25)
    else:                                            # legacy layout (UNZLandscapeBuilder::ImportHeightmap16Bit)
        args = (63, 2, 0, 0.5, 3.0)
    land = unreal.NZStreamingLibrary.import_landscape_region(
        world_ctx, path, loc, scale, mat_landscape, args[0], args[1],
        unreal.Vector2D(tb[0], tb[1]), unreal.Vector2D(tb[2], tb[3]), args[2], args[3], args[4])
    _log(f"scratch landscape {os.path.basename(path)} cropped to {tuple(round(v) for v in tb)}: {bool(land)}")
    return land
