#!/usr/bin/env python3
"""Water bodies from real data: outlines, real levels, beds, flow, meshes and the vehicle water-surface raster.

Inputs (all on the 2 m landscape vertex grid of build_terrain.py, 9399 x 6097):
  data/real/terrain/terrain_surface_2m.npy   LiDAR terrain (hydro-flattened lakes / rivers), no bed lowering
  data/real/aerial/aerial_1m.tif              LINZ 0.1 m aerial resampled to 1 m (analysis only: detects wet channels)
  data/real/vegetation/chm_1m.tif             canopy height (excludes willows over channels)
  OSM water polygons + waterway lines, QLDC waterbody_features (Lake Hayes, Shotover, Kawarau, Lake Whakatipu)

Method
  Lakes / ponds: level = median LiDAR inside the polygon (hydro-flattened); outline = the flattened region
  (|z - level| < 0.15 m) connected to the polygon interior, which is the real shoreline on the survey date.
  Rivers: wet channels = aerial water colour & no canopy & low slope inside the river corridor (river polygons plus
  a buffer of the river centreline), plus hydro-flattened river polygons; level = LiDAR surface smoothed over the
  wet pixels. Streams: 2 m ribbons along OSM stream lines at the LiDAR channel level.
  Beds: lowered below the water surface by a depth that grows with distance from the shore (shallows -> deep);
  bathymetry is not public, the depth profile is a stated assumption (see DEPTH below).

Outputs
  data/real/terrain/water_bed_delta_2m.npy   metres to subtract from the terrain (read by build_terrain.py)
  data/real/terrain/water_level_2m.npy       water surface (m), NaN = dry
  data/real/terrain/water_class_2m.png       0 dry, 1 lake, 2 river, 3 stream, 4 pond/reservoir
  data/real/terrain/water_bodies.json        per body: name, kind, level, area, outline source
  ue5/NZDrive/Content/NZData/water_surface_4m.png + .json   16-bit water surface for the vehicle buoyancy query
  ue5/NZDrive/Content/NZData/water_flow_4m.png               RGBA8 flow (RG), white water (B), depth/16 m (A)
  data/work/geography/water_meshes/*.obj + water_meshes.json  per-cell water surface meshes (2042 m grid)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from geo_common import WORK, TER, REAL, NZDATA, HX, HY, water_polygons, waterway_lines, qldc, log, game_cm_to_latlon
import build_terrain as BT

W, H, SXN, SYN = BT.W, BT.H, BT.SXN, BT.SYN
CELL = SXN / 100.0  # ~2.01 m
MESH_DIR = WORK / "water_meshes"
_SG = json.loads((NZDATA / "map_manifest.json").read_text()).get("streaming", {}).get("grids", {}).get("Terrain", {})
TILE_CM = (float(_SG.get("cell_cm", 4 * 254 * SXN)),) * 2  # streaming 'Terrain' grid cell (origin = landscape corner)

RIVER_BUFFER_M = {"Shotover River": 170.0, "Kawarau River": 70.0, "Arrow River": 45.0, "Moonlight Creek": 20.0}
DEPTH = {  # kind: (shelf slope, shelf width m, outer slope, max depth m)
    "Lake Wakatipu": (0.10, 12.0, 0.35, 55.0),
    "Lake Hayes": (0.10, 10.0, 0.25, 30.0),
    "Lake Johnson": (0.10, 8.0, 0.20, 10.0),
    "lake": (0.12, 6.0, 0.20, 6.0),
    "pond": (0.15, 3.0, 0.15, 2.5),
    "Kawarau River": (0.25, 4.0, 0.25, 5.0),
    "Shotover River": (0.25, 2.0, 0.15, 1.2),
    "Arrow River": (0.20, 2.0, 0.10, 0.8),
    "river": (0.20, 2.0, 0.10, 0.8),
    "stream": (0.35, 0.0, 0.0, 0.35),
}


def depth_of(key, d):
    s1, w1, s2, dmax = DEPTH.get(key, DEPTH["lake"])
    return np.minimum(dmax, np.where(d <= w1, s1 * d, s1 * w1 + s2 * (d - w1)) + 0.05)


def vtx_transform():
    from affine import Affine
    return Affine(SXN, 0, -HX - SXN / 2, 0, SYN, -HY - SYN / 2)  # game cm, rows +Y, pixel centred on vertex


def rasterize(geoms, val=1, dtype="uint8", out=None):
    from rasterio.features import rasterize as rz
    shapes = [(g, val) for g in geoms if g is not None and not g.is_empty]
    if not shapes:
        return np.zeros((H, W), dtype) if out is None else out
    r = rz(shapes, out_shape=(H, W), transform=vtx_transform(), fill=0, dtype=dtype)
    if out is not None:
        np.maximum(out, r, out=out)
        return out
    return r


def sample_1m_raster(path, band_idx=(1,), strip=256):
    """Nearest sample of a 1 m game-grid raster (18894 x 12245, cell centres) at the vertices."""
    import rasterio
    vx, vy = BT.vx(), BT.vy()
    with rasterio.open(path) as s:
        W1, H1 = s.width, s.height
        ci = np.clip(((vx + HX) / (2 * HX / W1)).astype(int), 0, W1 - 1)
        out = np.zeros((len(band_idx), H, W), s.dtypes[0])
        for r0 in range(0, H, strip):
            r1 = min(H, r0 + strip)
            ri = np.clip(((vy[r0:r1] + HY) / (2 * HY / H1)).astype(int), 0, H1 - 1)
            a = s.read(list(band_idx), window=((int(ri.min()), int(ri.max()) + 1), (0, W1)))
            out[:, r0:r1] = a[:, ri - ri.min()][:, :, ci]
    return out


def aerial_water_mask(strip=256):
    """Aerial wet-water colour test AND no canopy, sampled at the vertices, strip-wise (low memory)."""
    import rasterio
    vx, vy = BT.vx(), BT.vy()
    out = np.zeros((H, W), bool)
    with rasterio.open(REAL / "aerial/aerial_1m.tif") as a, rasterio.open(REAL / "vegetation/chm_1m.tif") as c:
        W1, H1 = a.width, a.height
        ci = np.clip(((vx + HX) / (2 * HX / W1)).astype(int), 0, W1 - 1)
        for r0 in range(0, H, strip):
            r1 = min(H, r0 + strip)
            ri = np.clip(((vy[r0:r1] + HY) / (2 * HY / H1)).astype(int), 0, H1 - 1)
            win = ((int(ri.min()), int(ri.max()) + 1), (0, W1))
            rgb = a.read([1, 2, 3], window=win)[:, ri - ri.min()][:, :, ci].astype(np.int16)
            ch = c.read(1, window=win)[ri - ri.min()][:, ci]
            R, G, B = rgb
            lum = (R + G + B) // 3
            veg = (G - R > 18) & (B < G - 12)
            out[r0:r1] = (B >= R - 6) & (G >= R - 4) & (lum < 185) & (lum > 35) & ~veg & ((G - R) + (B - R) > 6) & (np.nan_to_num(ch) < 1.0)
    return out


def main():
    z = np.load(TER / "terrain_surface_2m.npy", mmap_mode="r")
    # keep z memory-mapped (file pages are reclaimable; saves 230 MB of anonymous memory)
    log("vectors")
    polys = water_polygons()
    from shapely.geometry import shape
    q = {f["properties"]["Name"]: shape(f["geometry"]) for f in qldc("waterbody_features")
         if f["properties"].get("Type") in ("Lake", "River")}
    lakes = [p for p in polys if p["kind"] not in ("river", "riverbank")]
    river_polys = [p["geom"] for p in polys if p["kind"] in ("river", "riverbank")] + \
                  [g for n, g in q.items() if "River" in n]
    lines = waterway_lines()

    cls = np.zeros((H, W), np.uint8)
    level = np.full((H, W), np.nan, np.float32)
    key = np.zeros((H, W), np.uint8)  # depth profile index
    keys = list(DEPTH.keys())
    bodies = []

    # ---------------------------------------------------------------- lakes and ponds
    log("lakes")
    for p in sorted(lakes, key=lambda p: -p["geom"].area):
        g = p["geom"]
        if g.area < 300e4:  # < 300 m2
            continue
        b = g.bounds
        c0 = max(0, int((b[0] + HX) / SXN) - 8); c1 = min(W, int((b[2] + HX) / SXN) + 9)
        r0 = max(0, int((b[1] + HY) / SYN) - 8); r1 = min(H, int((b[3] + HY) / SYN) + 9)
        if c1 <= c0 or r1 <= r0:
            continue
        from rasterio.features import rasterize as rz
        from affine import Affine
        tr = Affine(SXN, 0, -HX - SXN / 2 + c0 * SXN, 0, SYN, -HY - SYN / 2 + r0 * SYN)
        m = rz([(g, 1)], out_shape=(r1 - r0, c1 - c0), transform=tr, fill=0, dtype="uint8").astype(bool)
        if m.sum() < 4:
            continue
        zz = z[r0:r1, c0:c1]
        mi = ndi.binary_erosion(m, iterations=2) if m.sum() > 60 else m
        lv = float(np.median(zz[mi]))
        flat = (np.abs(zz - lv) < 0.15) & ndi.binary_dilation(m, iterations=3)
        lab, n = ndi.label(flat)
        keep = np.unique(lab[mi & flat]); keep = keep[keep > 0]
        reg = np.isin(lab, keep) | (m & (zz <= lv + 0.05))
        reg = ndi.binary_closing(reg, iterations=1) & (zz <= lv + 0.3)
        name = p["name"] or ""
        nm = "Lake Wakatipu" if "Wakatipu" in name else ("Lake Hayes" if "Hayes" in name else
                                                           ("Lake Johnson" if "Johnson" in name else ""))
        kind = "lake" if p["kind"] in ("lake",) or nm else "pond"
        dk = nm if nm in DEPTH else ("pond" if (kind == "pond" or g.area < 30000e4) else "lake")
        sl = (slice(r0, r1), slice(c0, c1))
        cls[sl][reg] = 1 if kind == "lake" else 4
        level[sl][reg] = lv
        key[sl][reg] = keys.index(dk)
        la, lo = game_cm_to_latlon(g.representative_point().x, g.representative_point().y)
        bodies.append({"name": p["name"] or f"unnamed {p['kind']}", "kind": kind, "level_m": round(lv, 2),
                       "level_source": "LiDAR DEM median inside polygon (hydro-flattened)",
                       "area_m2": round(float(reg.sum()) * CELL * CELL), "polygon_area_m2": round(g.area / 1e4),
                       "outline": "LiDAR flat-water region connected to the OSM polygon", "osm": p["source"],
                       "latlon": [round(float(la), 5), round(float(lo), 5)], "depth_profile": dk})
    # Lake Wakatipu partly lies in a LiDAR hole (far DEM fill): fill its polygon at the lake level
    for b in bodies:
        if b["name"] == "Lake Wakatipu":
            gw = next(p["geom"] for p in lakes if p["name"] == "Lake Wakatipu")
            m = rasterize([gw]).astype(bool) & (z <= b["level_m"] + 1.5) & (cls == 0)
            cls[m] = 1; level[m] = b["level_m"]; key[m] = keys.index("Lake Wakatipu")
    log(f"{len(bodies)} lakes/ponds")

    # ---------------------------------------------------------------- rivers
    log("rivers: aerial + canopy sampling")
    corr = np.zeros((H, W), np.uint8)
    rname = np.zeros((H, W), np.uint8)
    rnames = ["", "Kawarau River", "Shotover River", "Arrow River", "Moonlight Creek"]
    for l in lines:
        if l["name"] in RIVER_BUFFER_M:
            gb = l["geom"].buffer(RIVER_BUFFER_M[l["name"]] * 100)
            rasterize([gb], val=rnames.index(l["name"]), out=rname)
    rasterize(river_polys, val=1, out=corr)
    corr = (corr > 0) | (rname > 0)
    aerial_w = aerial_water_mask()
    gy, gx = np.gradient(z, CELL)
    slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)
    del gx, gy
    cand = corr & aerial_w & (slope < 12) & (cls == 0)
    del aerial_w
    # hydro-flattened river polygons: everything inside them that is low counts as water
    rp = rasterize(river_polys).astype(bool)
    cand |= rp & (slope < 6) & (cls == 0)
    # local river level: lower envelope of the corridor (z must be near the local channel minimum)
    big = 31
    zc = np.where(corr, z, 1e4).astype(np.float32)
    loc_min = ndi.minimum_filter(zc[::4, ::4], size=big // 4 * 2 + 1)
    loc_min = np.repeat(np.repeat(loc_min, 4, 0), 4, 1)[:H, :W]
    del zc
    cand &= z <= loc_min + 2.0
    del loc_min
    cand = ndi.binary_opening(cand, iterations=1)
    cand = ndi.binary_closing(cand, iterations=2) & corr & (cls == 0)
    lab, n = ndi.label(cand)
    sizes = ndi.sum(cand, lab, index=np.arange(1, n + 1))
    keep_ids = np.nonzero(sizes >= 40)[0] + 1
    river = np.isin(lab, keep_ids)
    del lab, cand
    # level: z smoothed over wet vertices (normalized convolution, sigma ~6 m)
    num = ndi.gaussian_filter(np.where(river, z, 0).astype(np.float32), 3)
    den = ndi.gaussian_filter(river.astype(np.float32), 3)
    rl = np.where(den > 0.05, num / np.maximum(den, 1e-3), np.nan)
    del num, den
    rl = np.minimum(rl, ndi.minimum_filter(np.where(river, z, 1e4), size=5) + 0.25)
    cls[river] = 2
    level[river] = rl[river]
    for i, nm in enumerate(rnames):
        if nm:
            key[river & (rname == i)] = keys.index(nm) if nm in DEPTH else keys.index("river")
    key[river & (rname == 0)] = keys.index("river")
    del rl, corr, rp
    for i, nm in enumerate(rnames[1:], 1):
        m = river & (rname == i)
        if m.any():
            bodies.append({"name": nm, "kind": "river", "area_m2": round(float(m.sum()) * CELL * CELL),
                           "level_range_m": [round(float(np.nanmin(level[m])), 2), round(float(np.nanmax(level[m])), 2)],
                           "level_source": "LiDAR surface smoothed over wet channels",
                           "outline": "aerial-detected wet channels inside river corridor + hydro-flattened river polygons",
                           "depth_profile": rnames[i] if rnames[i] in DEPTH else "river"})
    del rname, river

    # ---------------------------------------------------------------- small rivers under willows (aerial cannot see them)
    for nm_r, half_cm in (("Arrow River", 450), ("Moonlight Creek", 300)):
        g = [l["geom"].buffer(half_cm) for l in lines if l["name"] == nm_r]
        if not g:
            continue
        rm = rasterize(g).astype(bool) & (cls == 0)
        if not rm.any():
            continue
        zmin = ndi.minimum_filter(np.where(rm, z, 1e4), size=7)
        rm &= z <= zmin + 0.8
        cls[rm] = 2
        level[rm] = np.minimum(z[rm], zmin[rm] + 0.25)
        key[rm] = keys.index(nm_r) if nm_r in DEPTH else keys.index("river")
        bodies.append({"name": nm_r + " (channel ribbon)", "kind": "river", "area_m2": round(float(rm.sum()) * CELL * CELL),
                       "level_range_m": [round(float(level[rm].min()), 2), round(float(level[rm].max()), 2)],
                       "level_source": "LiDAR channel minimum along the OSM centreline",
                       "outline": f"OSM centreline +- {half_cm / 100:.1f} m, limited to the LiDAR channel bottom"})
        del zmin, rm

    # ---------------------------------------------------------------- streams
    log("streams")
    st = [l["geom"].buffer(110) for l in lines if l["kind"] in ("stream", "drain", "canal")]
    sm = rasterize(st).astype(bool) & (cls == 0)
    if sm.any():
        smin = ndi.minimum_filter(np.where(sm, z, 1e4), size=5)
        cls[sm] = 3
        level[sm] = smin[sm] + 0.0
        key[sm] = keys.index("stream")
        del smin
    # ---------------------------------------------------------------- channels under bridge decks kept in the LiDAR DEM
    # (bridge_check.py: a span whose DEM follows the DSM deck). The stream level across the span is set to the
    # level on both banks just outside the deck, so the bed carve below restores the channel under the bridge.
    try:
        from shapely.geometry import LineString
        br = json.loads((NZDATA / "road_edges.json").read_text()).get("bridges", [])
        for b in br:
            ln = LineString([(p[0], p[1]) for p in b["deck_alignment"]])
            foot = ln.buffer(b.get("carriageway_width_cm", 800) / 2 + 300, cap_style=2)
            ring = foot.buffer(1500).difference(foot)
            fm = rasterize([foot]).astype(bool)
            rm = rasterize([ring]).astype(bool)
            wet_in = fm & (cls > 0); wet_ring = rm & (cls > 0)
            if not wet_in.any() or not wet_ring.any():
                continue
            lv_ring = level[wet_ring]
            lv_in = float(np.nanmin(lv_ring) + 0.5 * (np.nanmax(lv_ring) - np.nanmin(lv_ring)))
            changed = wet_in & (level > lv_in + 0.3)
            level[changed] = lv_in
            if changed.any():
                log(f"bridge {b['name']}: water level under the deck set to {lv_in:.2f} m on {int(changed.sum())} vertices")
                bodies.append({"name": f"channel under {b['name']} bridge", "kind": "bridge_channel_fix", "level_m": round(lv_in, 2),
                               "vertices": int(changed.sum())})
    except Exception as ex:  # noqa
        log(f"bridge channel fix skipped: {ex}")
    bodies.append({"name": "streams and drains (OSM)", "kind": "stream", "area_m2": round(float(sm.sum()) * CELL * CELL),
                   "level_source": "LiDAR channel minimum", "count": len(st)})
    del sm, slope

    # ---------------------------------------------------------------- beds
    _big = sorted(((k, v.nbytes / 1e6) for k, v in locals().items() if isinstance(v, np.ndarray) and not isinstance(v, np.memmap) and v.nbytes > 2e7), key=lambda t: -t[1])
    log("beds; anon MB", [l for l in open("/proc/self/status") if l.startswith("RssAnon")][0].split()[1:2], _big)
    for _n in ("m", "rm", "fm", "wet_in", "wet_ring", "changed"):
        locals().pop(_n, None)
    m = rm = fm = wet_in = wet_ring = changed = None
    import gc
    gc.collect()
    wet = cls > 0
    dz = np.zeros((H, W), np.float32)
    try:
        lab = np.empty((H, W), np.uint16)
        n = ndi.label(wet, output=lab)
    except Exception:
        lab, n = ndi.label(wet)
    objs = ndi.find_objects(lab)
    for i, sl in enumerate(objs, 1):
        if sl is None:
            continue
        sl2 = (slice(max(0, sl[0].start - 2), min(H, sl[0].stop + 2)), slice(max(0, sl[1].start - 2), min(W, sl[1].stop + 2)))
        m = lab[sl2] == i
        d = ndi.distance_transform_edt(m).astype(np.float32)
        d *= CELL; d -= CELL * 0.5
        kk = key[sl2]
        for k in np.unique(kk[m]):
            mk = m & (kk == k)
            d[mk] = depth_of(keys[k], d[mk])          # d now holds the depth
            del mk
        d[~m] = 0
        np.subtract(level[sl2], d, out=d)             # bed level (NaN outside water)
        zz = np.asarray(z[sl2], np.float32)
        np.subtract(zz, np.fmin(zz, d), out=d)        # lowering >= 0
        d[~m] = 0
        np.maximum(dz[sl2], d, out=dz[sl2])
        del d, zz, m, kk
    del lab
    # never lower terrain inside a road formation (bridges excepted: water and bed stay under the decks)
    try:
        from geo_common import road_formation_mask
        rf = road_formation_mask((H, W), vtx_transform(), buffer_cm=200.0, exclude_bridges=True)
        log(f"road formations protect {int((rf & (dz > 0)).sum())} wet vertices")
        dz[rf] = 0.0
        del rf
    except Exception as ex:  # noqa
        log(f"road formation mask unavailable: {ex}")
    np.save(TER / "water_bed_delta_2m.npy", dz)
    np.save(TER / "water_level_2m.npy", level)
    Image.fromarray(cls).save(TER / "water_class_2m.png")
    log(f"wet vertices {wet.sum()}, max bed lowering {dz.max():.1f} m")
    dz_sub = np.ascontiguousarray(dz[::2, ::2])
    del dz, z, key, wet
    import gc
    gc.collect()

    # ---------------------------------------------------------------- rasters for the game
    log("game rasters")
    f = 2
    lv4 = level[::f, ::f]
    W4, H4 = lv4.shape[1], lv4.shape[0]
    u = np.where(np.isfinite(lv4), np.clip(np.round((lv4 - 250.0) * 100.0), 1, 65535), 0).astype(np.uint16)
    Image.fromarray(u).save(NZDATA / "water_surface_4m.png")
    hdr = {"width": W4, "height": H4, "x0_cm": -HX, "y0_cm": -HY, "dx_cm": SXN * f, "dy_cm": SYN * f,
           "encoding": "u16 0 = dry; Z_cm = 25000 + u16 (i.e. metres = 250 + u16/100); sample (i,j) at X = x0 + i*dx, Y = y0 + j*dy",
           "source": "scripts/geography/build_water.py"}
    (NZDATA / "water_surface_4m.json").write_text(json.dumps(hdr, indent=1))
    # flow + white water + depth
    lvs = np.where(np.isfinite(lv4), lv4, 0).astype(np.float32)
    wet4 = np.isfinite(lv4)
    num = ndi.gaussian_filter(lvs, 3); den = ndi.gaussian_filter(wet4.astype(np.float32), 3)
    sm4 = np.where(den > 0.05, num / np.maximum(den, 1e-3), 0)
    gy, gx = np.gradient(sm4, CELL * f)
    gmag = np.hypot(gx, gy)
    riv4 = (cls[::f, ::f] == 2) | (cls[::f, ::f] == 3)
    fx = np.where(riv4 & (gmag > 1e-5), -gx / np.maximum(gmag, 1e-9), 0)
    fy = np.where(riv4 & (gmag > 1e-5), -gy / np.maximum(gmag, 1e-9), 0)
    spd = np.where(riv4, np.clip(0.25 + gmag * 40.0, 0.25, 1.0), 0)
    white = np.where(riv4, np.clip((gmag - 0.006) / 0.02, 0, 1), 0)  # Kawarau gates drop ~1 m -> white; Shotover riffles light
    dep4 = np.clip(dz_sub / 16.0, 0, 1)
    rgba = np.stack([0.5 + 0.5 * fx * spd, 0.5 + 0.5 * fy * spd, white, dep4], -1)
    Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA").save(NZDATA / "water_flow_4m.png")
    (NZDATA / "water_flow_4m.json").write_text(json.dumps({**hdr, "encoding": "RGBA8: R,G = 0.5 + 0.5*flow (X east, Y south, |flow| <= 1 = speed), B = white water 0..1, A = depth / 16 m"}, indent=1))
    del lvs, num, den, sm4, gx, gy

    # ---------------------------------------------------------------- meshes
    log("meshes")
    meshes = build_meshes(cls, level)
    (TER / "water_bodies.json").write_text(json.dumps({"bodies": bodies, "meshes": meshes}, indent=1))
    log(f"{len(meshes)} meshes")


def write_obj(path, V, T, centre):
    """V: (n,3) world cm (UE frame); T: (m,3). Writes the repo's OBJ convention (v X -Y Z), up-facing triangles."""
    V = np.asarray(V, np.float64) - np.array([centre[0], centre[1], centre[2]])
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    # in OBJ coords (y flipped) triangles must be CCW seen from +Z
    cz = (b[:, 0] - a[:, 0]) * (-(c[:, 1]) + a[:, 1]) - (-(b[:, 1]) + a[:, 1]) * (c[:, 0] - a[:, 0])
    T = np.where((cz < 0)[:, None], T[:, [0, 2, 1]], T)
    txt = ("# NZ-Drive water surface (geography agent); vertices relative to actor origin, cm\n"
           + "".join(f"v {p[0]:.2f} {-p[1]:.2f} {p[2]:.2f}\n" for p in V)
           + "".join(f"vt {(p[0] + centre[0]) / 2000.0:.5f} {(p[1] + centre[1]) / 2000.0:.5f}\n" for p in V)
           + "vn 0 0 1\ns 1\n"
           + "".join(f"f {t[0] + 1}/{t[0] + 1}/1 {t[1] + 1}/{t[1] + 1}/1 {t[2] + 1}/{t[2] + 1}/1\n" for t in T))
    path = Path(path)
    if path.exists() and path.read_text() == txt:
        return  # unchanged: keep the mtime so the Unreal asset step does not re-import it
    path.write_text(txt)


def flat_meshes(kind, mask, lvf, xs, ys, nx, ny, f):
    """Flat water bodies: polygonise the (skirted) mask per level and tile, constrained-Delaunay triangulate."""
    import shapely
    from rasterio.features import shapes
    from affine import Affine
    from shapely.geometry import shape as shp, box
    out = []
    lab = np.where(mask, np.round(lvf * 100).astype(np.int32), 0)
    tr = Affine(SXN * f, 0, -HX - SXN * f / 2, 0, SYN * f, -HY - SYN * f / 2)
    polys = {}
    for g, v in shapes(lab, mask=mask, transform=tr, connectivity=8):
        polys.setdefault(int(v), []).append(shp(g).simplify(60.0))
    for ty in range(ny):
        for tx in range(nx):
            cell = box(-HX + tx * TILE_CM[0], -HY + ty * TILE_CM[1], -HX + (tx + 1) * TILE_CM[0], -HY + (ty + 1) * TILE_CM[1])
            V, T = [], []
            for v, gl in polys.items():
                for g in gl:
                    if not g.intersects(cell):
                        continue
                    gi = g.intersection(cell)
                    if gi.is_empty or gi.area < 1e4:
                        continue
                    tris = shapely.constrained_delaunay_triangles(gi)
                    for t in getattr(tris, "geoms", []):
                        c = np.array(t.exterior.coords)[:3]
                        b = len(V)
                        V += [[p[0], p[1], v] for p in c]
                        T.append([b, b + 1, b + 2])
            if not T:
                continue
            V = np.array(V, float); T = np.array(T, int)
            # merge duplicate vertices
            key, inv = np.unique(np.round(V, 1), axis=0, return_inverse=True)
            V, T = key, inv.reshape(-1)[T]
            centre = (float(V[:, 0].mean()), float(V[:, 1].mean()), float(np.median(V[:, 2])))
            name = f"SM_NZWater_{kind}_{tx:02d}_{ty:02d}"
            write_obj(MESH_DIR / f"{name}.obj", V, T, centre)
            out.append({"name": name, "kind": kind, "cell": [tx, ty], "location_cm": [round(c, 1) for c in centre],
                        "verts": int(len(V)), "tris": int(len(T)),
                        "z_range_m": [round(float(V[:, 2].min() / 100), 2), round(float(V[:, 2].max() / 100), 2)]})
    return out


def build_meshes(cls, level):
    """Grid meshes (4 m) over every wet area + 2 cells of skirt, per streaming cell and water class."""
    MESH_DIR.mkdir(parents=True, exist_ok=True)
    f = 2
    wet = cls[::f, ::f] > 0
    lv = level[::f, ::f]
    # fill level outward by nearest (skirt under the banks)
    dil = ndi.binary_dilation(wet, iterations=2)
    dil1 = ndi.binary_dilation(wet, iterations=1)
    idx = ndi.distance_transform_edt(~wet, return_distances=False, return_indices=True)
    lvf = lv[idx[0], idx[1]]
    clsf = cls[::f, ::f][idx[0], idx[1]]
    del idx
    H4, W4 = wet.shape
    xs = -HX + np.arange(W4) * SXN * f
    ys = -HY + np.arange(H4) * SYN * f
    nx = int(np.ceil(2 * HX / TILE_CM[0])); ny = int(np.ceil(2 * HY / TILE_CM[1]))
    out = []
    for kind_id, kind in ((1, "lake"), (2, "river"), (4, "pond")):
        if kind_id in (1, 4):
            out += flat_meshes(kind, (dil if kind_id == 1 else dil1) & (clsf == kind_id), lvf, xs, ys, nx, ny, f)
            continue
        quad = (dil if kind_id in (1, 2) else dil1) & (clsf == kind_id)
        # a quad (j,i)-(j+1,i+1) is emitted when any corner is in the mask
        q = quad[:-1, :-1] | quad[1:, :-1] | quad[:-1, 1:] | quad[1:, 1:]
        for ty in range(ny):
            for tx in range(nx):
                i0 = int(tx * TILE_CM[0] / (SXN * f)); i1 = min(W4 - 1, int((tx + 1) * TILE_CM[0] / (SXN * f)))
                j0 = int(ty * TILE_CM[1] / (SYN * f)); j1 = min(H4 - 1, int((ty + 1) * TILE_CM[1] / (SYN * f)))
                qq = q[j0:j1, i0:i1]
                if not qq.any():
                    continue
                jj, ii = np.nonzero(qq)
                jj += j0; ii += i0
                corners = np.unique(np.concatenate([(jj + a) * W4 + (ii + b) for a in (0, 1) for b in (0, 1)]))
                remap = {int(v): k for k, v in enumerate(corners)}
                cj, ci = corners // W4, corners % W4
                V = np.stack([xs[ci], ys[cj], lvf[cj, ci] * 100.0], 1)
                if kind in ("lake", "pond"):  # lakes are flat per body; keep exact level
                    pass
                ids = lambda a, b: np.array([remap[int(v)] for v in (jj + a) * W4 + (ii + b)])
                v00, v10, v01, v11 = ids(0, 0), ids(0, 1), ids(1, 0), ids(1, 1)
                T = np.concatenate([np.stack([v00, v10, v11], 1), np.stack([v00, v11, v01], 1)])
                centre = (float(V[:, 0].mean()), float(V[:, 1].mean()), float(np.median(V[:, 2])))
                name = f"SM_NZWater_{kind}_{tx:02d}_{ty:02d}"
                write_obj(MESH_DIR / f"{name}.obj", V, T, centre)
                out.append({"name": name, "kind": kind, "cell": [tx, ty], "location_cm": [round(c, 1) for c in centre],
                            "verts": int(len(V)), "tris": int(len(T)),
                            "z_range_m": [round(float(V[:, 2].min() / 100), 2), round(float(V[:, 2].max() / 100), 2)]})
    (MESH_DIR / "water_meshes.json").write_text(json.dumps({"tile_cm": TILE_CM, "meshes": out}, indent=1))
    return out


if __name__ == "__main__":
    main()
