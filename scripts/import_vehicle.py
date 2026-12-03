#!/usr/bin/env python3
"""
Generic NZ-Drive vehicle importer (offline half).  CONTRACT v1 - other agents build packages to this; keep in sync.

    .venv/bin/python3 scripts/import_vehicle.py <car.json> [more ...]
    .venv/bin/python3 scripts/import_vehicle.py --all     # data/assets/models/cars/*.json + data/assets/models/porsche/*/car.json

INPUT MODEL: glTF 2.0 (.gltf + .bin or .glb; no Draco; FBX/.blend must be converted to glTF first, e.g. with the
portable Blender in data/tools). Any scale/axes are accepted (see "axes", "scale_to_cm" / dimensions.wheelbase_cm).
Node naming: the four wheels must be separate nodes (or one node per axle, see "axles"); everything that spins with a
wheel (tyre, rim, disc, nuts) must be under that wheel's node; calipers either under a separate node matched by
"fixed_nodes" or split off automatically ("split_fixed_components_roles"). Lens/glass/paint etc. are told apart by
material name and/or node name rules ("materials"). Double-sided duplicate shells and inverted winding are fixed here.
For RHD (New Zealand) either supply a right-hand-drive interior or name the cabin nodes in "rhd.mirror_nodes".

CAR JSON (all keys optional unless marked *):
  id*                    lower_snake id, unique (asset names derive from it)
  source*: {file*, licence*, author, url, provisional}   file: repo-root relative (or relative to the car JSON);
                         licence/author/url are copied into garage_cars.json
  specs_from: {file, id}  fill display/dimensions/physics/paints from a spec sheet (e.g. porsche/garage.json); car JSON wins
  display: {year, make, model, generation, category, pi}
  dimensions: {wheelbase_cm, length_cm, width_cm, height_cm}   wheelbase_cm scales the model to real size
  scale_to_cm: number     explicit source-unit -> cm factor (overrides wheelbase scaling)
  axes: {forward, up}     source axes as "+X|-X|+Y|-Y|+Z|-Z"; default: derived from the wheel layout (needs 4 wheel nodes)
  exclude_nodes / exclude_materials: [regex]   dropped (ground planes, shadow decals, aerials, logos you must not ship)
  wheels*: {nodes: {FL,FR,RL,RR: regex} | axles: {front, rear: regex}, fixed_nodes: regex,
            split_fixed_components_roles: [role], split_fixed_role: "caliper", auto_unsteer: bool,
            yaw_fix_deg: {FL: deg}, generate_brakes: {disc_radius_frac, disc_inset_frac}}
  materials: [{node?: regex, material?: regex, role*, keep_texture?: bool, params?: {}}]  first match wins;
             unmatched parts get a role from name keywords; regexes are case-insensitive, matched on any ancestor node
  region_overrides: [{material?|node?, min*: [x,y,z], max*: [x,y,z], role*}]   car-space box, re-roles triangles
  role_params: {role: {base_color: [r,g,b] linear, metallic, roughness, clear_coat, clear_coat_roughness, specular,
                texture: path}}
  rhd: {mirror_nodes: regex}     cabin nodes mirrored across Y=0 (decal UV islands are un-mirrored)
  steering: {node: regex}        steering-wheel nodes -> rim centre/radius/plane (used to fit the driver's hands)
  driver: {hip_cm, hip_z_cm, hip_to_wheel_cm, hip_to_pedal_cm, pedal_cm, recline_deg}   H-point and pose inputs
  camera_eye_cm: [x,y,z]         driver's-seat camera eye point (car space); default = fitted driver's eyes
  cockpit_eye_cm: [x,y,z]        fallback eye point when neither of the above exists
  extra_quads: [{role, slot, texture: path|"generated:cluster"|"generated:plate:<TEXT>", corners: 4x[x,y,z]}]
             plate / instrument faces; corners bottom-left, top-left, top-right, bottom-right as seen from outside
  needles: [{node*: regex, kind*: rpm|speed|fuel|temp|oil_pressure|steer, pivot_cm: [x,y,z] car space (default: part
             bbox centre), axis: [x,y,z] car-space axis pointing OUT of the dial towards the driver (default [-1,0,0]),
             min_value, max_value, min_angle_deg, max_angle_deg}]   each matched part becomes its own mesh (origin at the
             pivot) rotated live: angle = lerp(min_angle, max_angle, (value-min_value)/(max_value-min_value)), positive
             = CLOCKWISE as the driver sees it, 0 deg = the pose the part has in the model. rpm 1/min, speed km/h,
             steer = steering input -1..1. If "needles" is absent, package_info.cluster_and_mirrors_car_space.needles
             (node, axis_towards_driver, pivot_cm, range, value_at_rest, sweep_deg_clockwise, unit) is used.
  steering: {node, separate: bool, centre_cm, axis, lock_deg}   separate=true (default when package_info has
             steering_centre_cm) exports the wheel as its own mesh turned with the steering input (+-lock_deg, 420)
  mirrors: [{node*: regex, kind: interior|left|right}]   reflective glass shown as a live rear-view capture (real image)
  readout_nodes: [{node*: regex, kind*: speed|gear}]   existing model faces that become live readouts (planar UV);
             default from package_info.cluster_and_mirrors_car_space.readouts (Readout_* nodes; Tach -> gear)
  rhd.premirrored_in_model: true   the package already has right-hand drive; nothing is mirrored here
  caliper role: uses the textured surface master when the model supplies a caliper texture (keeps lettering)
  digital_readouts: [{kind*: speed|gear, corners*: 4x[x,y,z]}]   flat quads (slightly in front of the screen) that show
             live speed / gear text; corners in order bottom-left, top-left, top-right, bottom-right as seen by the driver
  extra_boxes: [{role, min, max}]  light-blocking firewall / floor
  arch_liners: bool (default true), arch_liner_gap_cm
  cluster_style: {layout: central_tach|twin_dial|five_dial|tft, dial_face, needle, max_rpm, redline_rpm, max_speed, units}
  lamps: {head: [[x,y,z],[x,y,z]], tail: [...]}   default: detected from lamp_head / lamp_tail parts
  paints: [{name, color: [r,g,b] linear, finish: solid|metallic|pearl|matte}]   first = default
  default_paint: name           pick the default from the paints / spec-sheet factory colours
  physics: {mass_kg, power_hp, torque_nm, redline_rpm, idle_rpm, top_speed_kph, drivetrain: RWD|AWD|FWD,
            front_torque_ratio, engine_position: front|mid|rear, gear_ratios: [], final_drive, max_steer_deg,
            drag_coefficient, tyre_grip}
  audio: {engine, cylinders}

MATERIAL ROLES (shared library in /Game/Vehicles/Shared, defined once in nz_vehicle_import.py):
  paint, rim, rim_inner, caliper, brake_disc, tyre (model's own textured tyre), tyre_tread / tyre_sidewall (generated
  from "tyre" parts that have no texture), glass, lens_clear, mirror, lamp_head, lamp_tail, lamp_indicator,
  lamp_reverse, leather, leather_accent, alcantara, carbon, plastic_black, plastic_gloss, plastic_grey, metal_black,
  metal_brushed, chrome, carpet, liner (generated arch liners), grille, trim_red, gauge, plate, badge, decal (masked,
  model texture), skin / eye / hair / cloth (driver), "drop" (delete). An unknown role fails the import.

OUTPUT: data/assets/vehicles_build/<id>/ SM_<Id>_Body/_Wheel_XX/_Caliper_XX .obj, textures/, manifest.json,
garage_entry.json, driver_fit.json; ue5/NZDrive/Content/NZData/garage_cars.json (all cars, read by FNZCarCatalog).
Unreal half: Content/Python/nz_vehicle_import.py (shared role materials, MIs, meshes; fails loudly on any section
without a role material, writing data/work/vehicles/import_check.json).

Car space (all outputs): +X forward, +Y right, +Z up, cm. Origin: midway between the axles, centred between the
left and right hubs, Z = 0 at the tyre contact patch.
"""
import argparse
import base64
import glob
import io
import json
import math
import os
import re
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nz_car_textures as nztex  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD_ROOT = os.path.join(ROOT, "data/assets/vehicles_build")
GARAGE_JSON = os.path.join(ROOT, "ue5/NZDrive/Content/NZData/garage_cars.json")
WHEEL_KEYS = ("FL", "FR", "RL", "RR")

KNOWN_ROLES = {
    "paint", "rim", "caliper", "glass", "lens_clear", "skin", "eye", "hair", "cloth", "decal", "tyre", "tyre_tread",
    "tyre_sidewall", "brake_disc", "leather", "leather_accent", "alcantara", "carbon", "plastic_black", "rim_inner",
    "plastic_gloss", "plastic_grey", "metal_black", "metal_brushed", "chrome", "mirror", "carpet", "liner", "grille",
    "trim_red", "lamp_tail", "lamp_indicator", "lamp_reverse", "lamp_head", "gauge", "plate", "badge",
    "mirror_live", "readout",
}

# Roles understood by the shared material library (nz_vehicle_import.py). Order = keyword auto-detect priority.
AUTO_ROLE_KEYWORDS = [
    ("glass", ("windscreen", "windshield", "glass", "window")),
    ("mirror", ("mirror_glass", "mt_mirror")),
    ("tyre", ("tyre", "tire")),
    ("caliper", ("caliper",)),
    ("brake_disc", ("disc", "rotor")),
    ("rim", ("rim", "alloy", "wheel")),
    ("lamp_tail", ("taillight", "tail_light", "reflector_bl", "reflector_tl", "brake_light")),
    ("lamp_indicator", ("turn", "blinker", "indicator", "reflector_rl")),
    ("lamp_head", ("headlight", "projector", "light_emissive")),
    ("paint", ("body", "paint", "carpaint", "mirrorcover")),
    ("carbon", ("carbon",)),
    ("leather", ("leather", "seat")),
    ("carpet", ("carpet",)),
    ("chrome", ("chrome",)),
    ("metal_brushed", ("metal", "brushed", "alu")),
    ("plastic_black", ("plastic", "abs", "black", "trim", "interior")),
]


# ---------------------------------------------------------------------------------------------- glTF
COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def load_gltf(path):
    base = os.path.dirname(path)
    if path.lower().endswith(".glb"):
        with open(path, "rb") as f:
            magic, ver, total = struct.unpack("<III", f.read(12))
            j = None
            bins = []
            while f.tell() < total:
                clen, ctype = struct.unpack("<II", f.read(8))
                chunk = f.read(clen)
                if ctype == 0x4E4F534A:
                    j = json.loads(chunk)
                elif ctype == 0x004E4942:
                    bins.append(chunk)
        buffers = []
        for i, b in enumerate(j.get("buffers", [])):
            if "uri" in b:
                buffers.append(_load_uri(b["uri"], base))
            else:
                buffers.append(bins[0])
    else:
        with open(path, "r") as f:
            j = json.load(f)
        buffers = [_load_uri(b["uri"], base) for b in j.get("buffers", [])]
    if "KHR_draco_mesh_compression" in j.get("extensionsUsed", []):
        raise SystemExit(f"{path}: Draco-compressed glTF is not supported; decompress it first (e.g. gltf-transform)")
    return j, buffers, base


def _load_uri(uri, base):
    if uri.startswith("data:"):
        return base64.b64decode(uri.split(",", 1)[1])
    with open(os.path.join(base, uri.replace("%20", " ")), "rb") as f:
        return f.read()


def read_accessor(j, buffers, idx):
    acc = j["accessors"][idx]
    n = acc["count"]
    nc = NCOMP[acc["type"]]
    dt = COMP[acc["componentType"]]
    if "bufferView" not in acc:
        out = np.zeros((n, nc), np.float64)
    else:
        bv = j["bufferViews"][acc["bufferView"]]
        data = buffers[bv.get("buffer", 0)]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        isz = np.dtype(dt).itemsize * nc
        stride = bv.get("byteStride", isz) or isz
        if stride == isz:
            out = np.frombuffer(data, dtype=dt, count=n * nc, offset=off).reshape(n, nc).astype(np.float64)
        else:
            raw = np.frombuffer(data, dtype=np.uint8, count=(n - 1) * stride + isz, offset=off)
            idxs = np.arange(n)[:, None] * stride + np.arange(isz)[None, :]
            out = np.frombuffer(raw[idxs].tobytes(), dtype=dt).reshape(n, nc).astype(np.float64)
        if acc.get("normalized"):
            if dt in (np.uint8, np.uint16):
                out /= float(np.iinfo(dt).max)
            elif dt in (np.int8, np.int16):
                out = np.maximum(out / float(np.iinfo(dt).max), -1.0)
    if "sparse" in acc:
        sp = acc["sparse"]
        ii = sp["indices"]
        bvi = j["bufferViews"][ii["bufferView"]]
        sidx = np.frombuffer(buffers[bvi.get("buffer", 0)], dtype=COMP[ii["componentType"]], count=sp["count"],
                             offset=bvi.get("byteOffset", 0) + ii.get("byteOffset", 0)).astype(np.int64)
        vv = sp["values"]
        bvv = j["bufferViews"][vv["bufferView"]]
        svals = np.frombuffer(buffers[bvv.get("buffer", 0)], dtype=dt, count=sp["count"] * nc,
                              offset=bvv.get("byteOffset", 0) + vv.get("byteOffset", 0)).reshape(-1, nc)
        out = out.copy()
        out[sidx] = svals
    return out if nc > 1 else out.reshape(-1)


def quat_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def node_mat(n):
    if "matrix" in n:
        return np.array(n["matrix"], np.float64).reshape(4, 4).T
    M = np.eye(4)
    S = np.diag(n.get("scale", [1, 1, 1]))
    R = quat_mat(n["rotation"]) if "rotation" in n else np.eye(3)
    M[:3, :3] = R @ S
    M[:3, 3] = n.get("translation", [0, 0, 0])
    return M


def image_bytes(j, buffers, base, img_idx):
    im = j["images"][img_idx]
    if "bufferView" in im:
        bv = j["bufferViews"][im["bufferView"]]
        off = bv.get("byteOffset", 0)
        return buffers[bv.get("buffer", 0)][off:off + bv["byteLength"]]
    return _load_uri(im["uri"], base)


def gather_prims(j, buffers):
    nodes = j["nodes"]
    mats = j.get("materials", [])
    prims = []

    def walk(ni, parent_M, path):
        n = nodes[ni]
        M = parent_M @ node_mat(n)
        name = n.get("name", f"node{ni}")
        p = path + [name]
        if "mesh" in n:
            mesh = j["meshes"][n["mesh"]]
            mesh_name = mesh.get("name", "")
            for pr in mesh["primitives"]:
                if pr.get("mode", 4) != 4 or "POSITION" not in pr["attributes"]:
                    continue
                a = pr["attributes"]
                V = read_accessor(j, buffers, a["POSITION"])
                N = read_accessor(j, buffers, a["NORMAL"]) if "NORMAL" in a else None
                UV = read_accessor(j, buffers, a["TEXCOORD_0"]) if "TEXCOORD_0" in a else None
                T = (read_accessor(j, buffers, pr["indices"]).astype(np.int64).reshape(-1, 3)
                     if "indices" in pr else np.arange(len(V)).reshape(-1, 3))
                R = M[:3, :3]
                Vw = V @ R.T + M[:3, 3]
                if N is None:
                    N = np.zeros_like(V)
                Nw = N @ np.linalg.inv(R).T
                if np.linalg.det(R) < 0:
                    T = T[:, [0, 2, 1]]
                mi = pr.get("material", -1)
                md = mats[mi] if 0 <= mi < len(mats) else {}
                prims.append({
                    "node": name, "path": p, "mesh": mesh_name,
                    "mat": md.get("name", f"mat{mi}"), "mat_idx": mi,
                    "V": Vw, "N": Nw, "UV": UV, "T": T,
                })
        for c in n.get("children", []):
            walk(c, M, p)

    scene = j["scenes"][j.get("scene", 0)]
    for r in scene["nodes"]:
        walk(r, np.eye(4), [])
    return prims


# ---------------------------------------------------------------------------------------------- helpers
def rx(pattern):
    return re.compile(pattern, re.IGNORECASE)


def path_match(prim, regex):
    return any(regex.search(x) for x in prim["path"]) or (prim["mesh"] and regex.search(prim["mesh"]))


AXIS = {"+X": [1, 0, 0], "-X": [-1, 0, 0], "+Y": [0, 1, 0], "-Y": [0, -1, 0], "+Z": [0, 0, 1], "-Z": [0, 0, -1]}


def tri_normals(V, T):
    g = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    ln = np.linalg.norm(g, axis=1, keepdims=True)
    return g / np.maximum(ln, 1e-12), ln[:, 0] * 0.5


def compact(V, N, UV, T):
    used = np.unique(T)
    remap = -np.ones(len(V), np.int64)
    remap[used] = np.arange(len(used))
    return V[used], N[used], (UV[used] if UV is not None else None), remap[T]


def strip_coincident(V, N, UV, T, centre):
    """Coincident duplicate triangles (double-sided shells baked into the model): keep ONE per position set,
    the one whose winding faces away from the car centre, and make its vertex normals agree with its winding."""
    if len(T) == 0:
        return V, N, UV, T, 0
    q = np.round(V * 20.0).astype(np.int64)
    _, vid = np.unique(q, axis=0, return_inverse=True)  # exact welded position ids (no hashing collisions)
    vid = vid.reshape(-1)
    keys = np.sort(vid[T], axis=1)
    g, _ = tri_normals(V, T)
    cent = V[T].mean(axis=1)
    out = cent - centre
    out[:, 0] *= 0.45
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)
    score = np.sum(g * out, axis=1)
    order = np.lexsort((-score, keys[:, 2], keys[:, 1], keys[:, 0]))
    ks = keys[order]
    first = np.ones(len(order), bool)
    first[1:] = np.any(ks[1:] != ks[:-1], axis=1)
    keep = np.sort(order[first])
    removed = len(T) - len(keep)
    if removed == 0:
        return V, N, UV, T, 0
    T2 = T[keep]
    g2 = g[keep]
    acc = np.zeros(len(V))
    for c in range(3):
        np.add.at(acc, T2[:, c], np.sum(N[T2[:, c]] * g2, axis=1))
    N = N.copy()
    N[acc < 0] *= -1.0
    return V, N, UV, T2, removed


def smooth_normals(V, N, T, angle_deg=40.0):
    """Area-weighted normals across welded positions, but keep hard edges sharper than angle_deg."""
    q = np.round(V * 20.0).astype(np.int64)
    _, wid = np.unique(q, axis=0, return_inverse=True)
    wid = wid.reshape(-1)
    fn, area = tri_normals(V, T)
    acc = np.zeros((wid.max() + 1, 3))
    for c in range(3):
        np.add.at(acc, wid[T[:, c]], fn * area[:, None])
    acc /= np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-12)
    cosmax = math.cos(math.radians(angle_deg))
    N2 = N.copy()
    for c in range(3):
        vi = T[:, c]
        sm = acc[wid[vi]]
        ok = np.sum(sm * fn, axis=1) > cosmax
        N2[vi[ok]] = sm[ok]
    return N2


def unweld_for_uv(V, N, T):
    """Give every triangle corner its own vertex (needed when generated UVs differ per face)."""
    idx = T.reshape(-1)
    return V[idx], N[idx], np.arange(len(idx)).reshape(-1, 3)


def box_uv(V, N, T, tile_cm):
    V, N, T = unweld_for_uv(V, N, T)
    fn, _ = tri_normals(V, T)
    ax = np.argmax(np.abs(fn), axis=1)
    UV = np.zeros((len(V), 2))
    for a, (i, k) in enumerate(((1, 2), (0, 2), (0, 1))):
        m = ax == a
        vi = T[m].reshape(-1)
        UV[vi, 0] = V[vi, i] / tile_cm
        UV[vi, 1] = V[vi, k] / tile_cm
    return V, N, UV, T


# ---------------------------------------------------------------------------------------------- OBJ
def write_obj(path, slots):
    """slots: list of (slot_name, V, N, UV, T) in car space (+X fwd, +Y right, +Z up, cm).
    The UE OBJ importer mirrors Y and expects the opposite winding, exactly as the v54 exporters did."""
    with open(path, "w") as f:
        f.write("# NZ-Drive generic vehicle importer\n")
        vo = 1
        ntri = 0
        for name, V, N, UV, T in slots:
            if len(T) == 0:
                continue
            if UV is None:
                UV = np.zeros((len(V), 2))
            f.write(f"g {name}\nusemtl {name}\n")
            f.write("".join(f"v {p[0]:.4f} {-p[1]:.4f} {p[2]:.4f}\n" for p in V))
            f.write("".join(f"vt {t[0]:.6f} {1.0 - t[1]:.6f}\n" for t in UV))
            f.write("".join(f"vn {n[0]:.5f} {-n[1]:.5f} {n[2]:.5f}\n" for n in N))
            f.write("".join(f"f {a + vo}/{a + vo}/{a + vo} {c + vo}/{c + vo}/{c + vo} {b + vo}/{b + vo}/{b + vo}\n" for a, b, c in T))
            vo += len(V)
            ntri += len(T)
    return ntri


# ---------------------------------------------------------------------------------------------- main build
def srgb_hex_to_linear(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return [round(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4, 4) for v in c]


def merge_spec_sheet(spec):
    """Fill display / dimensions / physics / paints from a spec sheet such as data/assets/models/porsche/garage.json
    ("specs_from": {"file": ..., "id": ...}); anything already in the car JSON wins."""
    ref = spec.get("specs_from")
    if not ref:
        return spec
    sheet = json.load(open(os.path.join(ROOT, ref["file"])))
    cars = sheet["cars"] if isinstance(sheet, dict) else sheet
    g = next(c for c in cars if c.get("id") == ref["id"])
    name = g.get("display_name", ref["id"])
    make = name.split()[0]
    years = re.findall(r"(19|20)(\d\d)", g.get("model_years", ""))
    disp = {"make": make, "model": name[len(make):].strip(), "generation": ref["id"],
            "year": int("".join(years[0])) if years else 2000, "category": g.get("body_style", "").upper()}
    spec["display"] = {**disp, **spec.get("display", {})}
    dm = g.get("dimensions", {})
    dims = {k.replace("_mm", "_cm"): v / 10.0 for k, v in dm.items() if isinstance(v, (int, float))}
    spec["dimensions"] = {**dims, **spec.get("dimensions", {})}
    e = g.get("engine", {})
    gb = g.get("gearbox", {})
    ph = {"mass_kg": g.get("kerb_weight_kg"), "power_hp": (e.get("power_ps") or 0) * 0.9863 or None,
          "torque_nm": e.get("torque_nm"), "redline_rpm": e.get("redline_rpm") or (e.get("power_rpm") and e["power_rpm"] * 1.08),
          "drivetrain": g.get("drivetrain", "RWD"), "engine_position": e.get("position", "front"),
          "gear_ratios": gb.get("ratios"), "final_drive": gb.get("final_drive"), "top_speed_kph": g.get("top_speed_kmh")}
    if ph["drivetrain"] == "AWD":
        ph["front_torque_ratio"] = 0.3
    spec["physics"] = {**{k: v for k, v in ph.items() if v is not None}, **spec.get("physics", {})}
    if "paints" not in spec and g.get("factory_colours"):
        spec["paints"] = [{"name": c["name"], "color": srgb_hex_to_linear(c["srgb_hex"]),
                           "finish": "metallic" if "metallic" in c["name"].lower() else ("pearl" if "pearl" in c["name"].lower() else "solid")}
                          for c in g["factory_colours"] if c.get("srgb_hex")]
    dp = spec.get("default_paint")
    if dp and spec.get("paints"):
        spec["paints"].sort(key=lambda c: 0 if c["name"] == dp else 1)
    return spec


def build_car(spec_path, verbose=True):
    spec = merge_spec_sheet(json.load(open(spec_path)))
    cid = spec["id"]
    Id = "".join(w.capitalize() for w in re.split(r"[^A-Za-z0-9]+", cid) if w)
    out_dir = os.path.join(BUILD_ROOT, cid)
    tex_dir = os.path.join(out_dir, "textures")
    os.makedirs(tex_dir, exist_ok=True)
    shared_dir = nztex.generate_shared()
    src = spec["source"]["file"]
    src_path = src
    if not os.path.isabs(src):
        cands = [os.path.join(ROOT, src), os.path.join(os.path.dirname(os.path.abspath(spec_path)), src), os.path.join(ROOT, "data", src)]
        src_path = next((c for c in cands if os.path.exists(c)), cands[0])
    j, buffers, base = load_gltf(src_path)
    mats = j.get("materials", [])
    prims = gather_prims(j, buffers)
    log = lambda *a: verbose and print(f"[import_vehicle:{cid}]", *a)
    log(f"{len(prims)} primitives, {sum(len(p['T']) for p in prims):,} tris from {os.path.relpath(src_path, ROOT)}")

    # --- exclusions
    excl = [rx(e) for e in spec.get("exclude_nodes", [])]
    excl_m = [rx(e) for e in spec.get("exclude_materials", [])]
    prims = [p for p in prims if not any(path_match(p, e) for e in excl) and not any(e.search(p["mat"]) for e in excl_m)]

    # --- wheel groups (one node per wheel, or "axles": one node per axle that is split left/right later)
    wspec = spec["wheels"]
    wrx = {k: rx(v) for k, v in wspec.get("nodes", {}).items()}
    arx = {k: rx(v) for k, v in wspec.get("axles", {}).items()}  # {"front": regex, "rear": regex}
    for p in prims:
        p["wheel"] = None
        for k in WHEEL_KEYS:
            if k in wrx and path_match(p, wrx[k]):
                p["wheel"] = k
                break
        if p["wheel"] is None:
            for ax, r_ in arx.items():
                if path_match(p, r_):
                    p["wheel"] = "axle_" + ax
                    break
    if not arx:
        for k in WHEEL_KEYS:
            if not any(p["wheel"] == k for p in prims):
                raise SystemExit(f"{cid}: no primitives under wheel node pattern {k}={wspec['nodes'][k]!r}")

    # --- axes: from the wheel layout unless given (source-space forward / up)
    def centre_of(k, src_V=True):
        vv = np.vstack([p["V"] for p in prims if p["wheel"] == k])
        return 0.5 * (vv.min(0) + vv.max(0))
    if arx:
        if "forward" not in spec.get("axes", {}):
            raise SystemExit(f"{cid}: axle-merged wheels need explicit \"axes\" (forward/up)")
        cF, cR = centre_of("axle_front"), centre_of("axle_rear")
        cFL = cFR = cF
        cRL = cRR = cR
    else:
        cFL, cFR, cRL, cRR = (centre_of(k) for k in WHEEL_KEYS)
    if "forward" in spec.get("axes", {}):
        f = np.array(AXIS[spec["axes"]["forward"]], float)
        u = np.array(AXIS[spec["axes"]["up"]], float)
        r = np.cross(f, u)
    else:
        f = (cFL + cFR) * 0.5 - (cRL + cRR) * 0.5
        f /= np.linalg.norm(f)
        r = (cFR + cRR) * 0.5 - (cFL + cRL) * 0.5
        r -= f * np.dot(r, f)
        r /= np.linalg.norm(r)
        u = np.cross(r, f)  # right-handed glTF: right = forward x up  ->  up = right x forward
    B = np.stack([f, r, u])  # rows: car X, Y, Z in source coords
    wheelbase_src = abs(np.dot((cFL + cFR) * 0.5 - (cRL + cRR) * 0.5, f))
    if "scale_to_cm" in spec:
        scale = float(spec["scale_to_cm"])
    elif spec.get("dimensions", {}).get("wheelbase_cm"):
        scale = float(spec["dimensions"]["wheelbase_cm"]) / wheelbase_src
    else:
        scale = 100.0
    for p in prims:
        p["V"] = (p["V"] @ B.T) * scale
        Nn = p["N"] @ B.T
        p["N"] = Nn / np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-12)
        if np.linalg.norm(p["N"], axis=1).min() < 0.5:  # missing normals -> face normals
            fn, _ = tri_normals(p["V"], p["T"])
            NN = np.zeros_like(p["V"])
            for c in range(3):
                np.add.at(NN, p["T"][:, c], fn)
            p["N"] = NN / np.maximum(np.linalg.norm(NN, axis=1, keepdims=True), 1e-12)
        # the B mapping is a reflection when going RH(glTF) -> car space written for UE's LH importer convention
        if np.linalg.det(B) > 0:
            pass

    # --- split axle meshes into left / right wheels (car space: -Y = left)
    if arx:
        out = []
        for p in prims:
            if p["wheel"] in ("axle_front", "axle_rear"):
                cy = p["V"][p["T"]].mean(axis=1)[:, 1]
                pre = "F" if p["wheel"] == "axle_front" else "R"
                for side, m in (("L", cy < 0), ("R", cy >= 0)):
                    if m.any():
                        q = dict(p)
                        q["T"] = p["T"][m]
                        q["wheel"] = pre + side
                        out.append(q)
            else:
                out.append(p)
        prims = out
    # --- un-steer wheels modelled turned (rotate about the vertical axis through the wheel's own centre)
    yaw_fix = dict(spec.get("wheels", {}).get("yaw_fix_deg", {}))
    if spec.get("wheels", {}).get("auto_unsteer"):
        for k in WHEEL_KEYS:
            tv = [p["V"][np.unique(p["T"])] for p in prims if p["wheel"] == k and len(p["T"])]
            if not tv:
                continue
            P = np.vstack(tv)
            w_, vecs = np.linalg.eigh(np.cov((P - P.mean(0)).T))
            ax = vecs[:, 0]  # thinnest direction of a wheel = its axle
            ang = math.degrees(math.atan2(ax[0], ax[1]))  # deviation of the axle from +Y in the ground plane
            ang = (ang + 90.0) % 180.0 - 90.0
            if abs(ang) > 0.3 and k not in yaw_fix:
                yaw_fix[k] = ang
                log(f"auto-unsteer {k}: {ang:+.2f} deg")
    for k, deg in yaw_fix.items():
        grp = [p for p in prims if p["wheel"] == k]
        if not grp:
            continue
        vv = np.vstack([p["V"][np.unique(p["T"])] for p in grp])
        c = 0.5 * (vv.min(0) + vv.max(0))
        a = math.radians(deg)
        R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        for p in grp:
            p["V"] = (p["V"] - c) @ R.T + c
            p["N"] = p["N"] @ R.T
    if spec.get("wheels", {}).get("auto_unsteer"):
        # a steered wheel's centre is swung forward/back around the kingpin: put both wheels of an axle on one line
        cen = {}
        for k in WHEEL_KEYS:
            vv = [p["V"][np.unique(p["T"])] for p in prims if p["wheel"] == k and len(p["T"])]
            if vv:
                P = np.vstack(vv)
                cen[k] = 0.5 * (P.min(0) + P.max(0))
        for a, b in (("FL", "FR"), ("RL", "RR")):
            if a in cen and b in cen:
                xm = 0.5 * (cen[a][0] + cen[b][0])
                for k in (a, b):
                    dx = xm - cen[k][0]
                    for p in prims:
                        if p["wheel"] == k:
                            p["V"] = p["V"] + np.array([dx, 0.0, 0.0])

    # --- roles
    rules = []
    for rr in spec.get("materials", []):
        rules.append((rx(rr["node"]) if "node" in rr else None, rx(rr["material"]) if "material" in rr else None, rr))

    def auto_role(p):
        key = (p["mat"] + " " + p["node"]).lower()
        for role, kws in AUTO_ROLE_KEYWORDS:
            if any(k in key for k in kws):
                return role
        return "plastic_black"

    for p in prims:
        p["role"] = None
        p["params"] = {}
        for nrx, mrx, rr in rules:
            if (nrx is None or path_match(p, nrx)) and (mrx is None or mrx.search(p["mat"])):
                p["role"] = rr["role"]
                p["params"] = rr.get("params", {})
                p["keep_texture"] = rr.get("keep_texture", True)
                break
        if p["role"] is None:
            p["role"] = auto_role(p)
            p["keep_texture"] = True
    prims = [p for p in prims if p["role"] != "drop"]

    # --- hubs, ground, origin
    hub = {}
    tyre_r = {}
    tyre_w = {}
    rim_r = {}
    for k in WHEEL_KEYS:
        tv = [p for p in prims if p["wheel"] == k and p["role"] == "tyre"]
        vv = np.vstack([p["V"][np.unique(p["T"])] for p in (tv or [p for p in prims if p["wheel"] == k]) if len(p["T"])])
        c = 0.5 * (vv.min(0) + vv.max(0))
        hub[k] = c
        tyre_r[k] = 0.5 * float(vv[:, 2].max() - vv[:, 2].min())
        tyre_w[k] = float(vv[:, 1].max() - vv[:, 1].min())
        d = np.sqrt((vv[:, 0] - c[0]) ** 2 + (vv[:, 2] - c[2]) ** 2)
        rim_r[k] = float(np.percentile(d, 1.0))
    ground = float(np.mean([hub[k][2] - tyre_r[k] for k in WHEEL_KEYS]))
    origin = np.array([0.5 * (0.5 * (hub["FL"][0] + hub["FR"][0]) + 0.5 * (hub["RL"][0] + hub["RR"][0])),
                       float(np.mean([hub[k][1] for k in WHEEL_KEYS])), ground])
    for p in prims:
        p["V"] = p["V"] - origin
    for k in WHEEL_KEYS:
        hub[k] = hub[k] - origin

    # --- brake hardware for models that have none: vented disc behind the spokes + caliper at the rear of the disc
    gb = spec.get("wheels", {}).get("generate_brakes")
    if gb:
        def ring(r0, r1, y0, y1, segs=72):
            V, T = [], []
            for i in range(segs):
                a = 2 * math.pi * i / segs
                ca, sa = math.cos(a), math.sin(a)
                V += [[ca * r0, y0, sa * r0], [ca * r1, y0, sa * r1], [ca * r0, y1, sa * r0], [ca * r1, y1, sa * r1]]
            for i in range(segs):
                a, b = 4 * i, 4 * ((i + 1) % segs)
                T += [[a, b, a + 1], [b, b + 1, a + 1], [a + 2, a + 3, b + 2], [b + 2, a + 3, b + 3],
                      [a + 1, b + 1, a + 3], [b + 1, b + 3, a + 3]]
            return np.array(V, float), np.array(T)

        def block_arc(r0, r1, y0, y1, a0, a1, segs=10):
            V, T = [], []
            for i in range(segs + 1):
                a = math.radians(a0 + (a1 - a0) * i / segs)
                ca, sa = math.cos(a), math.sin(a)
                V += [[ca * r0, y0, sa * r0], [ca * r1, y0, sa * r1], [ca * r0, y1, sa * r0], [ca * r1, y1, sa * r1]]
            for i in range(segs):
                a, b = 4 * i, 4 * (i + 1)
                T += [[a, b, a + 1], [b, b + 1, a + 1], [a + 2, a + 3, b + 2], [b + 2, a + 3, b + 3],
                      [a + 1, b + 1, a + 3], [b + 1, b + 3, a + 3], [a, a + 2, b], [b, a + 2, b + 2]]
            T += [[0, 1, 2], [1, 3, 2], [4 * segs, 4 * segs + 2, 4 * segs + 1], [4 * segs + 1, 4 * segs + 2, 4 * segs + 3]]
            return np.array(V, float), np.array(T)

        for k in WHEEL_KEYS:
            h = hub[k]
            inward = -1.0 if h[1] > 0 else 1.0
            ro = gb.get("disc_radius_frac", 0.80) * rim_r[k]
            yc = h[1] + inward * gb.get("disc_inset_frac", 0.22) * tyre_w[k]
            for role, (V, T), fixed in (
                ("brake_disc", ring(0.42 * ro, ro, yc - 1.4, yc + 1.4), False),
                ("caliper", block_arc(ro - 5.0, ro + 1.8, yc - 4.0 + inward * 0.0, yc + 4.0, 125.0, 172.0), True),
            ):
                V = V.copy()
                V[:, 0] += h[0]
                V[:, 2] += h[2]
                if (V[:, 1] - yc).any() and role == "brake_disc":
                    pass
                fn, _ = tri_normals(V, T)
                N = np.zeros_like(V)
                for c in range(3):
                    np.add.at(N, T[:, c], fn)
                N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
                prims.append({"node": f"gen_{role}_{k}", "path": [f"gen_{role}_{k}"], "mesh": "", "mat": "generated",
                              "mat_idx": -1, "V": V, "N": N, "UV": None, "T": T, "wheel": k, "role": role,
                              "params": {}, "keep_texture": False, "fixed": fixed})
        log("generated discs and calipers for all four wheels")

    allV = np.vstack([p["V"] for p in prims if p["wheel"] is None])
    bmin, bmax = allV.min(0), allV.max(0)
    centre = np.array([0.0, 0.0, 0.45 * bmax[2]])
    if os.environ.get("NZ_DUMP_NODES"):
        for p in prims:
            if len(p["T"]):
                c = p["V"][p["T"]].mean(axis=1)
                print(f"  node={p['node'][:34]:34s} mat={p['mat'][:22]:22s} role={str(p['role']):16s} wheel={p['wheel']} tris={len(p['T']):6d} "
                      f"min={c.min(0).round(1)} max={c.max(0).round(1)}")
    log(f"scale={scale:.3f} hubs " + " ".join(f"{k}=({hub[k][0]:.1f},{hub[k][1]:.1f},{hub[k][2]:.1f})" for k in WHEEL_KEYS)
        + f" tyreR={tyre_r['FL']:.1f}/{tyre_r['RL']:.1f} body=({bmin.round(1)})..({bmax.round(1)})")

    # --- right-hand drive: mirror the cabin nodes across the centre line (NZ cars are RHD). Exterior stays as
    # modelled; mirrored decal islands get their U flipped back so printed text still reads correctly.
    rhd = spec.get("rhd", {})
    if rhd.get("mirror_nodes"):
        mrx = rx(rhd["mirror_nodes"])
        n_m = 0
        for p in prims:
            if p["wheel"] is None and path_match(p, mrx):
                p["V"] = p["V"] * np.array([1.0, -1.0, 1.0])
                p["N"] = p["N"] * np.array([1.0, -1.0, 1.0])
                p["T"] = p["T"][:, [0, 2, 1]]
                p["mirrored"] = True
                n_m += 1
        log(f"RHD: mirrored {n_m} cabin primitives")

    # --- steering wheel geometry (after any RHD mirror): centre, rim radius, plane normal (pointing at the driver)
    steer = None
    if spec.get("steering", {}).get("node"):
        srx = rx(spec["steering"]["node"])
        pts = [p["V"][np.unique(p["T"])] for p in prims if p["wheel"] is None and path_match(p, srx) and len(p["T"])]
        if pts:
            P = np.vstack(pts)
            c = 0.5 * (P.min(0) + P.max(0))
            w, vecs = np.linalg.eigh(np.cov((P - c).T))
            nrm = vecs[:, 0]
            if nrm[0] > 0:
                nrm = -nrm  # face the driver (rearwards)
            d = P - c
            d_in = d - np.outer(d @ nrm, nrm)
            rad = float(np.percentile(np.linalg.norm(d_in, axis=1), 98))
            steer = {"centre_cm": [round(float(v), 2) for v in c], "normal": [round(float(v), 4) for v in nrm],
                     "radius_cm": round(rad, 2)}
            log(f"steering wheel centre {steer['centre_cm']} radius {rad:.1f} normal {steer['normal']}")

    # --- region overrides (wrong source material on a part, e.g. a beige diffuser)
    for ov in spec.get("region_overrides", []):
        lo, hi = np.array(ov["min"], float), np.array(ov["max"], float)
        mrx = rx(ov["material"]) if "material" in ov else None
        nrx = rx(ov["node"]) if "node" in ov else None
        newp = []
        for p in prims:
            if p["wheel"] is None and (mrx is None or mrx.search(p["mat"])) and (nrx is None or path_match(p, nrx)):
                cent = p["V"][p["T"]].mean(axis=1)
                m = np.all((cent >= lo) & (cent <= hi), axis=1)
                if m.any():
                    q = dict(p)
                    q["T"] = p["T"][m]
                    q["role"] = ov["role"]
                    q["params"] = ov.get("params", {})
                    q["keep_texture"] = False
                    p["T"] = p["T"][~m]
                    newp.append(q)
                    log(f"region override: {int(m.sum())} tris of {p['mat']} -> {ov['role']}")
        prims += newp

    # --- split fixed brake parts (calipers) out of spinning wheel groups
    fixed_rx = rx(wspec["fixed_nodes"]) if wspec.get("fixed_nodes") else None
    split_roles = set(wspec.get("split_fixed_components_roles", []))
    for p in prims:
        p["fixed"] = bool(p.get("fixed")) or bool(p["wheel"] and fixed_rx and path_match(p, fixed_rx))
    if split_roles:
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        newp = []
        for p in prims:
            if not p["wheel"] or p["role"] not in split_roles or p["fixed"]:
                continue
            q = np.round(p["V"] * 50.0).astype(np.int64)
            _, wid = np.unique(q, axis=0, return_inverse=True)
            wid = wid.reshape(-1)
            Tw = wid[p["T"]]
            nv = wid.max() + 1
            rows = np.concatenate([Tw[:, 0], Tw[:, 1]])
            cols = np.concatenate([Tw[:, 1], Tw[:, 2]])
            ncomp, lab = connected_components(coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nv, nv)), directed=False)
            flab = lab[Tw[:, 0]]
            h = hub[p["wheel"]]
            fixed_mask = np.zeros(len(p["T"]), bool)
            for ci in range(ncomp):
                fm = flab == ci
                if not fm.any():
                    continue
                cv = p["V"][np.unique(p["T"][fm])]
                ang = np.arctan2(cv[:, 2] - h[2], cv[:, 0] - h[0])
                hist = np.histogram(ang, bins=36, range=(-math.pi, math.pi))[0] > 0
                rad = np.sqrt((cv[:, 0] - h[0]) ** 2 + (cv[:, 2] - h[2]) ** 2)
                if hist.sum() <= 14 and rad.mean() > 0.35 * tyre_r[p["wheel"]]:
                    fixed_mask |= fm
            if fixed_mask.any():
                q2 = dict(p)
                q2["T"] = p["T"][fixed_mask]
                q2["fixed"] = True
                q2["role"] = wspec.get("split_fixed_role", "caliper")
                q2["keep_texture"] = False
                p["T"] = p["T"][~fixed_mask]
                newp.append(q2)
        prims += newp
        log(f"split {sum(len(q['T']) for q in newp):,} caliper tris out of spinning brake meshes")

    # --- per-primitive geometry clean-up
    tex_mats = {}
    removed_total = 0
    flipped_prims = []
    smooth_roles = set(spec.get("smooth_roles", ["leather", "plastic_black", "plastic_grey", "carpet", "leather_accent"]))
    for p in prims:
        if len(p["T"]) == 0:
            continue
        V, N, UV, T = compact(p["V"], p["N"], p["UV"], p["T"])
        V, N, UV, T, rem = strip_coincident(V, N, UV, T, centre if p["wheel"] is None else hub[p["wheel"]] + np.array([0, -30.0 if hub[p["wheel"]][1] > 0 else 30.0, 0]))
        removed_total += rem
        if rem == 0 and len(T):
            # no double shells. (1) a clearly exterior part wound inside-out gets its winding flipped (TwoSidedSign
            # would otherwise show the dark primer); (2) normals that oppose the winding are flipped to match it.
            gf, ga = tri_normals(V, T)
            ref = centre if p["wheel"] is None else hub[p["wheel"]]
            cen = V[T].mean(axis=1) - ref
            cen[:, 0] *= 0.45
            cen /= np.maximum(np.linalg.norm(cen, axis=1, keepdims=True), 1e-6)
            s_w = float(np.sum(ga * np.einsum("ij,ij->i", gf, cen)) / max(ga.sum(), 1e-9))
            if p["wheel"] is None and s_w < -0.3:
                T = T[:, [0, 2, 1]]
                gf = -gf
                flipped_prims.append(p["node"])
            if np.sum(ga * np.einsum("ij,ij->i", N[T].mean(axis=1), gf)) < 0.0:
                N = -N
        if len(T):
            gf, _ = tri_normals(V, T)
            disagree = np.mean(np.einsum("ij,ij->i", N[T].mean(axis=1), gf) < 0.0)
        else:
            disagree = 0.0
        if p["role"] in smooth_roles:
            N = smooth_normals(V, N, T, spec.get("smooth_angle_deg", 38.0))
        elif disagree > 0.002:
            # source normals inconsistent with the kept winding (inverted shells): rebuild them from geometry
            N = smooth_normals(V, N, T, spec.get("rebuild_normals_angle_deg", 50.0))
        p["V"], p["N"], p["UV"], p["T"] = V, N, UV, T
        md = mats[p["mat_idx"]] if 0 <= p["mat_idx"] < len(mats) else {}
        pbr = md.get("pbrMetallicRoughness", {})
        has_tex = (("baseColorTexture" in pbr) or ("normalTexture" in md) or ("metallicRoughnessTexture" in pbr)) \
            and p.get("keep_texture", True) and UV is not None
        p["src_tex"] = md if has_tex else None
    log(f"stripped {removed_total:,} coincident duplicate tris; flipped winding on {len(flipped_prims)} primitives")

    # --- texture extraction for textured source materials
    def save_tex(tex_info, suffix, mat_name):
        if tex_info is None:
            return None
        ti = j["textures"][tex_info["index"]]
        src_i = ti.get("source")
        if src_i is None:
            return None
        fn = f"T_{Id}_{re.sub('[^A-Za-z0-9]', '', mat_name)}_{suffix}.png"
        fp = os.path.join(tex_dir, fn)
        if not os.path.exists(fp):
            Image.open(io.BytesIO(image_bytes(j, buffers, base, src_i))).convert("RGBA" if suffix == "D" else "RGB").save(fp)
        return fp

    # --- generated UVs for detail-textured roles without source textures; tyre / disc special mapping
    box_tiles = {"leather": 2.5, "leather_accent": 2.5, "carbon": 6.0, "liner": 14.0, "grille": 4.0,
                 "lamp_tail": 1.6, "lamp_indicator": 1.6, "lamp_head": 2.2, "carpet": 12.0, "plastic_black": 18.0,
                 "plastic_grey": 18.0, "metal_brushed": 10.0}
    out_slots = {}  # mesh key -> list of slots

    def add(mesh_key, slot, V, N, UV, T):
        out_slots.setdefault(mesh_key, []).append((slot, V, N, UV, T))

    slot_info = {}
    # package-style cluster data (package_info.cluster_and_mirrors_car_space) -> contract lists
    pk = spec.get("package_info", {}).get("cluster_and_mirrors_car_space", {})
    KIND = {"rpm": "rpm", "km/h": "speed", "degC": "temp", "bar": "oil_pressure", "fraction": "fuel"}
    if "needles" not in spec and pk.get("needles"):
        spec["needles"] = []
        for n in pk["needles"]:
            k = KIND.get(n.get("unit", ""))
            if not k:
                continue  # clock hands etc. stay static in the body
            r0, r1 = n["range"]
            sweep = float(n.get("sweep_deg_clockwise", 270.0))
            a0 = sweep * (r0 - n.get("value_at_rest", r0)) / max(r1 - r0, 1e-6)
            spec["needles"].append({"node": "^" + n["node"] + "$", "kind": k, "pivot_cm": n["pivot_cm"], "axis": n["axis_towards_driver"],
                                    "min_value": r0, "max_value": r1, "min_angle_deg": a0, "max_angle_deg": a0 + sweep})
    if "mirrors" not in spec and pk.get("mirrors"):
        spec["mirrors"] = [{"node": "^" + m["node"] + "$", "kind": "interior" if "Interior" in m["node"] else "wing"} for m in pk["mirrors"]]
    if "readout_nodes" not in spec and pk.get("readouts"):
        spec["readout_nodes"] = [{"node": "^" + r["node"] + "$", "kind": "gear" if "Tach" in r["node"] else "speed"}
                                 for r in pk["readouts"] if r["node"].startswith("Readout_")]
    # steering wheel as a separately rotating part (a needle driven by the steering input)
    st = spec.get("steering", {})
    if st.get("node") and st.get("separate", spec.get("package_info", {}).get("steering_centre_cm") is not None):
        pi_ = spec.get("package_info", {})
        spec.setdefault("needles", []).append({"node": st["node"], "kind": "steer",
            "pivot_cm": st.get("centre_cm", pi_.get("steering_centre_cm")), "axis": st.get("axis", pi_.get("steering_axis_towards_driver")),
            "min_value": -1.0, "max_value": 1.0, "min_angle_deg": -st.get("lock_deg", 420.0), "max_angle_deg": st.get("lock_deg", 420.0)})

    # driven needles: each becomes its own mesh with its origin at the pivot (rotated live by the pawn)
    needle_out = []
    for ni, nd in enumerate(spec.get("needles", [])):
        nrx = rx(nd["node"])
        grp = [p for p in prims if p["wheel"] is None and path_match(p, nrx) and len(p["T"])]
        if not grp:
            raise SystemExit(f"{cid}: needle node pattern {nd['node']!r} matched nothing")
        P = np.vstack([p["V"][np.unique(p["T"])] for p in grp])
        pivot = np.array(nd["pivot_cm"], float) if "pivot_cm" in nd else 0.5 * (P.min(0) + P.max(0))
        for p in grp:
            p["needle"] = ni
            p["needle_pivot"] = pivot
        ax = np.array(nd.get("axis", [-1.0, 0.0, 0.0]), float)
        needle_out.append({"mesh_key": f"needle_{ni}", "kind": nd.get("kind", "rpm"), "pivot_cm": [round(float(v), 3) for v in pivot],
                           "axis": [round(float(v), 5) for v in ax / np.linalg.norm(ax)],
                           "min_value": nd.get("min_value", 0.0), "max_value": nd.get("max_value", 8000.0),
                           "min_angle_deg": nd.get("min_angle_deg", 0.0), "max_angle_deg": nd.get("max_angle_deg", 270.0)})
    # live mirrors: planar UV over the glass, U mirrored so a rear-facing capture reads as a reflection
    mirror_out = []
    for mi_, md_ in enumerate(spec.get("mirrors", [])):
        mrx2 = rx(md_["node"])
        grp = [p for p in prims if p["wheel"] is None and path_match(p, mrx2) and len(p["T"])]
        if not grp:
            raise SystemExit(f"{cid}: mirror node pattern {md_['node']!r} matched nothing")
        P = np.vstack([p["V"][p["T"]].reshape(-1, 3) for p in grp])
        F = np.vstack([tri_normals(p["V"], p["T"])[0] * tri_normals(p["V"], p["T"])[1][:, None] for p in grp]).sum(0)
        nrm = F / max(np.linalg.norm(F), 1e-9)
        if nrm[0] > 0:
            nrm = -nrm  # glass faces the driver (rearwards)
        c = 0.5 * (P.min(0) + P.max(0))
        for p in grp:
            p["role"] = "mirror_live"
            p["mirror_slot"] = f"mirror_live_{mi_}"
            p["keep_texture"] = False
            p["src_tex"] = None
        mirror_out.append({"slot": f"mirror_live_{mi_}", "kind": md_.get("kind", "interior"), "centre_cm": [round(float(v), 2) for v in c],
                           "normal": [round(float(v), 4) for v in nrm], "width_cm": round(float(P[:, 1].max() - P[:, 1].min()), 2),
                           "height_cm": round(float(P[:, 2].max() - P[:, 2].min()), 2),
                           "ymin": float(P[:, 1].min()), "zmax": float(P[:, 2].max())})

    readout_out = []
    for ro in spec.get("readout_nodes", []):
        rrx = rx(ro["node"])
        grp = [p for p in prims if p["wheel"] is None and path_match(p, rrx) and len(p["T"])]
        if not grp:
            raise SystemExit(f"{cid}: readout node pattern {ro['node']!r} matched nothing")
        P = np.vstack([p["V"][p["T"]].reshape(-1, 3) for p in grp])
        for p in grp:
            p["role"] = "readout"
            p["readout"] = {"slot": f"readout_{ro['kind']}", "ymin": float(P[:, 1].min()), "w": float(np.ptp(P[:, 1])),
                            "zmax": float(P[:, 2].max()), "h": float(np.ptp(P[:, 2]))}
            p["src_tex"] = None
        readout_out.append(ro["kind"])

    for p in prims:
        if len(p["T"]) == 0:
            continue
        if p.get("needle") is not None:
            mk = f"needle_{p['needle']}"
            off = p["needle_pivot"]
        elif p["wheel"]:
            mk = ("caliper_" if p["fixed"] else "wheel_") + p["wheel"]
            off = hub[p["wheel"]]
        else:
            mk = "body"
            off = np.zeros(3)
        V = p["V"] - off
        N, UV, T = p["N"], p["UV"], p["T"]
        role = p["role"]
        textures = {}
        if p["src_tex"] is not None and p.get("mirrored") and UV is not None:
            # mirrored geometry shows its texture mirrored: flip U within each connected UV island
            from scipy.sparse import coo_matrix
            from scipy.sparse.csgraph import connected_components
            nv = len(V)
            rows = np.concatenate([T[:, 0], T[:, 1]])
            cols = np.concatenate([T[:, 1], T[:, 2]])
            _, lab = connected_components(coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nv, nv)), directed=False)
            UV = UV.copy()
            for li in np.unique(lab):
                m = lab == li
                u0, u1 = UV[m, 0].min(), UV[m, 0].max()
                UV[m, 0] = u0 + u1 - UV[m, 0]
        if p["src_tex"] is not None:
            md = p["src_tex"]
            pbr = md.get("pbrMetallicRoughness", {})
            textures["base"] = save_tex(pbr.get("baseColorTexture"), "D", p["mat"])
            textures["normal"] = save_tex(md.get("normalTexture"), "N", p["mat"])
            textures["mr"] = save_tex(pbr.get("metallicRoughnessTexture"), "MR", p["mat"])
            textures["emissive"] = save_tex(md.get("emissiveTexture"), "E", p["mat"])
            textures = {k: v for k, v in textures.items() if v}
            slot = f"{role}__{re.sub('[^A-Za-z0-9]', '', p['mat'])}"
            add(mk, slot, V, N, UV, T)
        elif role == "readout" and p.get("readout"):
            ro = p["readout"]
            V2, N2, T2 = unweld_for_uv(V, N, T)
            UVr = np.stack([(V2[:, 1] - ro["ymin"]) / max(ro["w"], 1e-3), (ro["zmax"] - V2[:, 2]) / max(ro["h"], 1e-3)], axis=1)
            add(mk, ro["slot"], V2, N2, UVr, T2)
            slot_info[ro["slot"]] = {"role": "readout", "textures": {}, "params": {}}
            continue
        elif role == "mirror_live":
            mo = next(m for m in mirror_out if m["slot"] == p["mirror_slot"])
            V2, N2, T2 = unweld_for_uv(V, N, T)
            UVm = np.stack([1.0 - (V2[:, 1] - mo["ymin"]) / max(mo["width_cm"], 1e-3),
                            (mo["zmax"] - V2[:, 2]) / max(mo["height_cm"], 1e-3)], axis=1)
            add(mk, p["mirror_slot"], V2, N2, UVm, T2)
            slot_info[p["mirror_slot"]] = {"role": "mirror_live", "textures": {}, "params": {}}
            continue
        elif role == "tyre":
            # split tread (radial faces) / sidewall (axial faces); generated UVs for the shared tyre textures
            V2, N2, T2 = unweld_for_uv(V, N, T)
            fn, _ = tri_normals(V2, T2)
            side = np.abs(fn[:, 1]) > 0.55
            r = np.sqrt(V2[:, 0] ** 2 + V2[:, 2] ** 2)
            ang = np.arctan2(V2[:, 2], V2[:, 0])
            rmax = tyre_r[p["wheel"]]
            rmin = rim_r[p["wheel"]]
            ymin, ymax = float(V2[:, 1].min()), float(V2[:, 1].max())
            UVt = np.zeros((len(V2), 2))
            # tread: U around circumference (8 repeats of the 40-block texture), V across the width
            vt = T2[~side].reshape(-1)
            a_t = ang[vt]
            UVt[vt, 0] = (a_t / (2 * math.pi) + 0.5) * 8.0
            UVt[vt, 1] = (V2[vt, 1] - ymin) / max(ymax - ymin, 1e-3)
            # fix seam: per-triangle unwrap
            tt = T2[~side]
            uu = UVt[tt, 0]
            wrap = (uu.max(1) - uu.min(1)) > 4.0
            for c in range(3):
                vi = tt[wrap, c]
                UVt[vi, 0] = np.where(UVt[vi, 0] < 4.0, UVt[vi, 0] + 8.0, UVt[vi, 0])
            # sidewall: polar map, UV centre = axle, rim flange -> 0.62, outer edge -> 0.985 (matches texture)
            vs = T2[side].reshape(-1)
            rn = 0.62 + np.clip((r[vs] - rmin) / max(rmax - rmin, 1e-3), 0, 1) * (0.985 - 0.62)
            sgn = np.sign(V2[vs, 1]) if p["wheel"] in ("FR", "RR") else -np.sign(V2[vs, 1])  # mirror for inner face
            UVt[vs, 0] = 0.5 + 0.5 * rn * np.cos(ang[vs]) * np.where(sgn >= 0, 1.0, -1.0)
            UVt[vs, 1] = 0.5 - 0.5 * rn * np.sin(ang[vs])
            add(mk, "tyre_tread", V2, N2, UVt, T2[~side])
            add(mk, "tyre_sidewall", V2, N2, UVt, T2[side])
            slot_info["tyre_tread"] = {"role": "tyre_tread", "textures": {}, "params": p["params"]}
            slot_info["tyre_sidewall"] = {"role": "tyre_sidewall", "textures": {}, "params": p["params"]}
            continue
        elif role == "brake_disc":
            V2, N2, T2 = unweld_for_uv(V, N, T)
            r = np.sqrt(V2[:, 0] ** 2 + V2[:, 2] ** 2)
            rmx = max(float(r.max()), 1.0)
            UVd = np.stack([0.5 + 0.5 * V2[:, 0] / rmx, 0.5 - 0.5 * V2[:, 2] / rmx], axis=1)
            slot = "brake_disc"
            add(mk, slot, V2, N2, UVd, T2)
        elif role in box_tiles:
            V2, N2, UV2, T2 = box_uv(V, N, T, box_tiles[role])
            slot = role
            add(mk, slot, V2, N2, UV2, T2)
        else:
            slot = role
            add(mk, slot, V, N, UV, T)
        si = slot_info.setdefault(slot, {"role": role, "textures": textures, "params": dict(p["params"])})
        if p["src_tex"] is not None:
            md = p["src_tex"]
            pbr = md.get("pbrMetallicRoughness", {})
            si["source_factors"] = {"base_color": pbr.get("baseColorFactor", [1, 1, 1, 1]),
                                    "metallic": pbr.get("metallicFactor", 1.0), "roughness": pbr.get("roughnessFactor", 1.0),
                                    "alpha_mode": md.get("alphaMode", "OPAQUE")}

    # --- extra geometry: quads (plate, cluster), boxes, arch liners
    def quad(corners):
        Vq = np.array(corners, float)
        n = np.cross(Vq[1] - Vq[0], Vq[2] - Vq[0])
        n /= np.linalg.norm(n)
        return Vq, np.tile(n, (4, 1)), np.array([[0, 1], [0, 0], [1, 0], [1, 1]], float), np.array([[0, 1, 2], [0, 2, 3]])

    cluster_tex = None
    cluster_geo = None
    for rd in spec.get("digital_readouts", []):
        Vq = np.array(rd["corners"], float)
        n = np.cross(Vq[1] - Vq[0], Vq[2] - Vq[0])
        n /= np.linalg.norm(n)
        add("body", f"readout_{rd['kind']}", Vq, np.tile(n, (4, 1)), np.array([[0, 1], [0, 0], [1, 0], [1, 1]], float), np.array([[0, 1, 2], [0, 2, 3]]))
        slot_info[f"readout_{rd['kind']}"] = {"role": "readout", "textures": {}, "params": {}}
    for xq in spec.get("extra_quads", []):
        Vq, Nq, UVq, Tq = quad(xq["corners"])
        slot = xq.get("slot", xq["role"])
        add("body", slot, Vq, Nq, UVq, Tq)
        si = slot_info.setdefault(slot, {"role": xq["role"], "textures": {}, "params": xq.get("params", {})})
        if xq.get("texture") == "generated:cluster":
            cluster_tex = os.path.join(tex_dir, f"T_{Id}_Cluster_E.png")
            cluster_geo = nztex.draw_cluster(spec.get("cluster_style", {}), cluster_tex)
            si["textures"] = {"emissive": cluster_tex, "base": cluster_tex}
        elif str(xq.get("texture", "")).startswith("generated:plate:"):
            tp = os.path.join(tex_dir, f"T_{Id}_Plate_D.png")
            nztex.nz_plate(xq["texture"].split(":", 2)[2], tp)
            si["textures"] = {"base": tp}
        elif xq.get("texture"):
            tp = xq["texture"] if os.path.isabs(xq["texture"]) else os.path.join(ROOT, xq["texture"])
            si["textures"] = {"base": tp}

    for bx in spec.get("extra_boxes", []):
        x0, y0, z0 = bx["min"]
        x1, y1, z1 = bx["max"]
        P = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], float)
        F = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])
        Vb, Nb, Tb = unweld_for_uv(P, np.zeros_like(P), F)
        fn, _ = tri_normals(Vb, Tb)
        Nb = np.repeat(fn, 3, axis=0)
        V2, N2, UV2, T2 = box_uv(Vb, Nb, Tb, 14.0)
        add("body", bx["role"], V2, N2, UV2, T2)
        slot_info.setdefault(bx["role"], {"role": bx["role"], "textures": {}, "params": {}})

    if spec.get("arch_liners", True):
        segs = 28
        for k in WHEEL_KEYS:
            h = hub[k]
            R = tyre_r[k] + spec.get("arch_liner_gap_cm", 5.0)
            half = 0.5 * tyre_w[k] + 4.0
            inner = -1.0 if h[1] > 0 else 1.0  # towards car centre
            ys = (h[1] - inner * (half - 2.0), h[1] + inner * (half + 6.0))
            a0, a1 = math.radians(-15.0), math.radians(195.0)
            verts, tris = [], []
            for i in range(segs + 1):
                a = a0 + (a1 - a0) * i / segs
                for y in ys:
                    verts.append([h[0] + math.cos(a) * R, y, h[2] + math.sin(a) * R])
            for i in range(segs):
                b = i * 2
                tris += [[b, b + 1, b + 3], [b, b + 3, b + 2]]
            Vl = np.array(verts)
            Tl = np.array(tris)
            Nl = np.zeros_like(Vl)
            Nl[:, 0] = -(Vl[:, 0] - h[0])
            Nl[:, 2] = -(Vl[:, 2] - h[2])
            Nl /= np.maximum(np.linalg.norm(Nl, axis=1, keepdims=True), 1e-9)
            # inner closing wall (towards engine bay / cabin) so the arch reads as a lined tub
            wall_y = ys[1]
            base_i = len(Vl)
            wv = [[h[0], wall_y, h[2]]] + [[h[0] + math.cos(a0 + (a1 - a0) * i / segs) * R, wall_y, h[2] + math.sin(a0 + (a1 - a0) * i / segs) * R] for i in range(segs + 1)]
            Vl = np.vstack([Vl, wv])
            Nl = np.vstack([Nl, np.tile([0, -inner, 0], (segs + 2, 1))])
            Tl = np.vstack([Tl, [[base_i, base_i + i + 1, base_i + i + 2] for i in range(segs)]])
            V2, N2, UV2, T2 = box_uv(Vl, Nl, Tl, 14.0)
            add("body", "liner", V2, N2, UV2, T2)
        slot_info.setdefault("liner", {"role": "liner", "textures": {}, "params": {}})

    # --- every section must map to a known shared material role (no default/checker material can reach Unreal)
    bad = sorted({f"{s_}->{v['role']}" for s_, v in slot_info.items() if v["role"] not in KNOWN_ROLES}
                 | {s_ for slots_ in out_slots.values() for s_, *_ in slots_ if s_ not in slot_info})
    if bad:
        raise SystemExit(f"[import_vehicle:{cid}] FAIL: sections without a valid material role: {bad}")

    # --- write meshes
    meshes = {}
    tri_counts = {}
    for mk, slots in out_slots.items():
        name = {"body": f"SM_{Id}_Body"}.get(mk) or (f"SM_{Id}_Wheel_{mk[6:]}" if mk.startswith("wheel_") else
                                                 f"SM_{Id}_Needle_{mk[7:]}" if mk.startswith("needle_") else f"SM_{Id}_Caliper_{mk[8:]}")
        # merge slots with the same name
        merged = {}
        for s, V, N, UV, T in slots:
            m = merged.setdefault(s, [[], [], [], [], 0])
            m[0].append(V); m[1].append(N); m[2].append(UV if UV is not None else np.zeros((len(V), 2))); m[3].append(T + m[4]); m[4] += len(V)
        final = [(s, np.vstack(m[0]), np.vstack(m[1]), np.vstack(m[2]), np.vstack(m[3])) for s, m in merged.items()]
        tri_counts[name] = write_obj(os.path.join(out_dir, f"{name}.obj"), final)
        meshes[mk] = name
    log("meshes: " + ", ".join(f"{k}={v:,}" for k, v in tri_counts.items()))

    # --- lamps: auto-detect centroids per side if not given
    def lamp_centres(role, front):
        pts = []
        for p in prims:
            if p["role"] == role and p["wheel"] is None and len(p["T"]):
                pts.append(p["V"][p["T"]].mean(axis=1))
        if not pts:
            return None
        c = np.vstack(pts)
        c = c[(c[:, 0] > 0) if front else (c[:, 0] < 0)]
        if len(c) == 0:
            return None
        out = []
        for sgn in (-1, 1):
            s = c[np.sign(c[:, 1]) == sgn]
            if len(s):
                ext = s[:, 0].max() if front else s[:, 0].min()
                s = s[np.abs(s[:, 0] - ext) < 25.0]
                out.append([round(float(v), 1) for v in s.mean(0)])
        return out

    lamps = spec.get("lamps", {})
    head = lamps.get("head") or lamp_centres("lamp_head", True)
    tail = lamps.get("tail") or lamp_centres("lamp_tail", False)

    # --- manifest for the Unreal half
    manifest = {
        "id": cid, "Id": Id, "asset_dir": f"/Game/Vehicles/Cars/{Id}",
        "meshes": meshes,
        "slots": {s: {"role": v["role"], "params": v.get("params", {}),
                      "textures": {k: os.path.relpath(t, ROOT) for k, t in v.get("textures", {}).items()},
                      **({"source_factors": v["source_factors"]} if "source_factors" in v else {})}
                  for s, v in slot_info.items()},
        "role_params": spec.get("role_params", {}),
        "shared_textures": os.path.relpath(shared_dir, ROOT),
    }
    json.dump(manifest, open(os.path.join(out_dir, "manifest.json"), "w"), indent=1)

    # --- driver fitting geometry (consumed by scripts/build_driver.py --car)
    drv = spec.get("driver", {})
    hip = drv.get("hip_cm")
    if hip is None and steer:
        hip = [steer["centre_cm"][0] - drv.get("hip_to_wheel_cm", 62.0), steer["centre_cm"][1], drv.get("hip_z_cm", 26.0)]
    if hip is not None:
        pedal = drv.get("pedal_cm", [hip[0] + drv.get("hip_to_pedal_cm", 92.0), hip[1], hip[2] - drv.get("pedal_drop_cm", 10.0)])
        geom = {"car_id": cid, "hip_cm": hip, "pedal_cm": pedal, "steering": steer,
                "recline_deg": drv.get("recline_deg", 24.0), "rhd": bool(rhd.get("mirror_nodes") or rhd.get("premirrored_in_model"))}
        json.dump(geom, open(os.path.join(out_dir, "driver_fit.json"), "w"), indent=1)

    # --- garage entry (runtime data for C++)
    d = spec.get("display", {})
    ph = spec.get("physics", {})
    entry = {
        "id": cid, "year": d.get("year", 2020), "make": d.get("make", ""), "model": d.get("model", cid),
        "generation": d.get("generation", ""), "category": d.get("category", ""), "pi": d.get("pi", 800),
        "body_mesh": f"/Game/Vehicles/Cars/{Id}/{meshes['body']}.{meshes['body']}",
        "wheel_meshes": [f"/Game/Vehicles/Cars/{Id}/{meshes['wheel_' + k]}.{meshes['wheel_' + k]}" for k in WHEEL_KEYS],
        "caliper_meshes": [(f"/Game/Vehicles/Cars/{Id}/{meshes['caliper_' + k]}.{meshes['caliper_' + k]}" if ("caliper_" + k) in meshes else "") for k in WHEEL_KEYS],
        "hubs_cm": [[round(float(v), 2) for v in hub[k]] for k in WHEEL_KEYS],
        "tyre_radius_cm": [round(tyre_r[k], 2) for k in WHEEL_KEYS],
        "tyre_width_cm": [round(tyre_w[k], 2) for k in WHEEL_KEYS],
        "body_min_cm": [round(float(v), 1) for v in bmin], "body_max_cm": [round(float(v), 1) for v in bmax],
        "cockpit_eye_cm": spec.get("cockpit_eye_cm", [10.0, -36.0, 100.0]),  # replaced by the fitted driver's eyes below
        "driver": driver_entry(spec, cid),
        "steering": steer,
        "cluster": cluster_geo,
        "needles": [dict(n, mesh=f"/Game/Vehicles/Cars/{Id}/{meshes[n['mesh_key']]}.{meshes[n['mesh_key']]}") for n in needle_out if n["mesh_key"] in meshes],
        "mirrors": [{k: v for k, v in m.items() if k not in ("ymin", "zmax")} for m in mirror_out],
        "readouts": sorted(set([r["kind"] for r in spec.get("digital_readouts", [])] + readout_out)),
        "head_lamps_cm": head or [], "tail_lamps_cm": tail or [],
        "physics": ph, "audio": spec.get("audio", {}),
        "paints": spec.get("paints", []),
        "open_top": spec.get("open_top", False),
        "licence": spec.get("source", {}).get("licence", "unknown"),
    }
    if spec.get("camera_eye_cm"):
        entry["cockpit_eye_cm"] = spec["camera_eye_cm"]        # explicit real seated eye point wins
    elif entry["driver"].get("eye_cm"):
        entry["cockpit_eye_cm"] = entry["driver"]["eye_cm"]
    json.dump(entry, open(os.path.join(out_dir, "garage_entry.json"), "w"), indent=1)
    log(f"head lamps {head}  tail lamps {tail}")
    return entry


def driver_entry(spec, cid=None):
    """Per-car fitted driver (scripts/build_driver.py --car) if built: origin at the H-point, placed at hip_cm, and the
    cockpit camera goes to his eyes. Otherwise the shared driver seated so his eyes sit at cockpit_eye_cm."""
    d = dict(spec.get("driver", {}))
    fitted = os.path.join(BUILD_ROOT, f"driver_{cid}", "manifest.json") if cid else ""
    if fitted and os.path.exists(fitted):
        dm = json.load(open(fitted))
        d["mesh"] = dm["mesh_path"]
        d["fp_mesh"] = dm.get("fp_mesh_path", "")
        d["seat_cm"] = dm["hip_cm"]
        d["eye_cm"] = [round(float(a + b), 2) for a, b in zip(dm["hip_cm"], dm["eye_offset_cm"])]
        return d
    did = d.get("id", "driver_male_01")
    mp = os.path.join(BUILD_ROOT, did, "manifest.json")
    if os.path.exists(mp):
        dm = json.load(open(mp))
        eye = np.array(spec.get("cockpit_eye_cm", [10.0, -36.0, 100.0]), float)
        seat = eye - np.array(dm["eye_offset_cm"], float) + np.array(d.get("seat_adjust_cm", [0.0, 0.0, 0.0]), float)
        d["mesh"] = dm["mesh_path"]
        d["seat_cm"] = [round(float(v), 2) for v in seat]
    return d


def write_garage(entries_by_id):
    # merge with any previously built cars so building one car does not drop the others
    existing = {}
    for gp in glob.glob(os.path.join(BUILD_ROOT, "*", "garage_entry.json")):
        e = json.load(open(gp))
        existing[e["id"]] = e
    existing.update(entries_by_id)
    # garage index 0 is the default player / capture car (GOAL: Porsche 991.2 Carrera S)
    first = ["porsche_991_2_carrera_s", "porsche_992_turbo_s", "ferrari_458_spider", "lamborghini_aventador"]
    order = sorted(existing.values(), key=lambda e: (first.index(e["id"]) if e["id"] in first else len(first), e["make"], e["year"], e["model"]))
    os.makedirs(os.path.dirname(GARAGE_JSON), exist_ok=True)
    json.dump({"version": 1, "cars": order}, open(GARAGE_JSON, "w"), indent=1)
    print(f"[import_vehicle] garage: {len(order)} cars -> {os.path.relpath(GARAGE_JSON, ROOT)}")


def find_specs():
    out = sorted(glob.glob(os.path.join(ROOT, "data/assets/models/cars/*.json")))
    out += sorted(glob.glob(os.path.join(ROOT, "data/assets/models/porsche/*/car.json")))
    flt = os.environ.get("NZ_SPEC_FILTER")  # regex on the path, to stage new cars
    if flt:
        out = [p for p in out if re.search(flt, p)]
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("specs", nargs="*")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    specs = find_specs() if a.all else a.specs
    built = {}
    for sp in specs:
        e = build_car(sp)
        built[e["id"]] = e
    write_garage(built)
