#!/usr/bin/env python3
"""Altitude audit: game heights against official heights, geodetic marks and independent DEMs.

Game surface = what is rendered:
  inside the playable extent: the carved 2 m landscape (Queenstown_Height_2m.png + map_manifest_terrain2m_carved.json),
  outside it: the far-proxy OBJ meshes themselves (data/work/geography/far_meshes), interpolated on their own lattice.
Official heights: OpenStreetMap natural=peak/saddle 'ele' (imported from the LINZ NZ Gazetteer / Topo50 spot heights;
LINZ place id where present), cached in data/cache/osm/geography/peaks_trig.json.
Independent sources: LINZ/Geographx contour-interpolated 8 m DEM (Topo50 20 m contours) and the LINZ national
LiDAR 1 m DEM, both read straight from the public nz-elevation COGs (NZTM) around each landform.
Outputs: data/work/geography/altitude_check.json, altitude_profiles/*.png
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image, ImageDraw

from geo_common import WORK, NZDATA, HX, HY, REPO, latlon_to_game_cm, log
import common as CM

FARM = WORK / "far_meshes"
OSM = REPO / "data/cache/osm/geography/peaks_trig.json"
OUTP = WORK / "altitude_profiles"
OUTP.mkdir(exist_ok=True)
EB = CM.ELEV_BUCKET
SHEETS = [f"C{r}{c:02d}" for r in "ABCD" for c in range(9, 15)]


# ---------------------------------------------------------------- game surfaces
class Landscape:
    def __init__(self):
        m = json.loads((NZDATA / "map_manifest_terrain2m.json").read_text())  # base terrain (the road carve does not touch summits, saddles or marks)
        self.sx, self.sy, self.sz, self.oz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"], m["landscape_origin_z_cm"]
        self.u = np.array(Image.open(NZDATA / m["heightmap_file"]))
        self.file = m["heightmap_file"]

    def z(self, x, y):
        fi = (np.asarray(x) + HX) / self.sx; fj = (np.asarray(y) + HY) / self.sy
        i0 = np.clip(fi.astype(int), 0, self.u.shape[1] - 2); j0 = np.clip(fj.astype(int), 0, self.u.shape[0] - 2)
        tx, ty = fi - i0, fj - j0
        u = self.u
        g = lambda a, b: u[a, b].astype(np.float64)
        v = g(j0, i0) * (1 - tx) * (1 - ty) + g(j0, i0 + 1) * tx * (1 - ty) + g(j0 + 1, i0) * (1 - tx) * ty + g(j0 + 1, i0 + 1) * tx * ty
        return (self.oz + (v - 32768.0) * self.sz / 128.0) / 100.0

    def inside(self, x, y):
        return abs(x) < HX - 300 and abs(y) < HY - 300


class FarMesh:
    """Far-proxy surface as rendered: the lattice vertices of each OBJ tile, bilinear inside each tile."""
    def __init__(self):
        rec = json.loads((FARM / "far_terrain.json").read_text())
        self.tiles = rec["tiles"]
        self.cache = {}

    def _tile(self, t):
        if t["name"] in self.cache:
            return self.cache[t["name"]]
        V = []
        with open(FARM / f"{t['name']}.obj") as f:
            for line in f:
                if line.startswith("v "):
                    V.append([float(a) for a in line.split()[1:4]])
        V = np.array(V)
        c = t["location_cm"]
        X = V[:, 0] + c[0]; Y = -V[:, 1] + c[1]; Z = V[:, 2] + c[2]
        sp = t["spacing_m"] * 100.0
        keep = np.ones(len(X), bool)
        # drop skirt vertices (40 m below a lattice twin)
        key = {}
        for k in np.argsort(-Z):
            kk = (round(X[k]), round(Y[k]))
            if kk in key:
                keep[k] = False
            else:
                key[kk] = Z[k]
        xs = np.unique(np.round(X[keep])); ys = np.unique(np.round(Y[keep]))
        G = np.full((len(ys), len(xs)), np.nan)
        xi = {v: i for i, v in enumerate(xs)}; yi = {v: i for i, v in enumerate(ys)}
        for (a, b), zz in key.items():
            if a in xi and b in yi:
                G[yi[b], xi[a]] = zz
        self.cache[t["name"]] = (xs, ys, G)
        return self.cache[t["name"]]

    def z(self, x, y):
        best = None
        for t in self.tiles:
            xs, ys, G = None, None, None
            lc = t["location_cm"]
            if abs(lc[0] - x) > 600000 or abs(lc[1] - y) > 600000:
                continue
            xs, ys, G = self._tile(t)
            if not (xs[0] <= x <= xs[-1] and ys[0] <= y <= ys[-1]):
                continue
            i = np.searchsorted(xs, x) - 1; j = np.searchsorted(ys, y) - 1
            i = int(np.clip(i, 0, len(xs) - 2)); j = int(np.clip(j, 0, len(ys) - 2))
            tx = (x - xs[i]) / (xs[i + 1] - xs[i]); ty = (y - ys[j]) / (ys[j + 1] - ys[j])
            q = G[j:j + 2, i:i + 2]
            if np.isnan(q).any():
                continue
            v = q[0, 0] * (1 - tx) * (1 - ty) + q[0, 1] * tx * (1 - ty) + q[1, 0] * (1 - tx) * ty + q[1, 1] * tx * ty
            if best is None or t["spacing_m"] < best[1]:
                best = (v / 100.0, t["spacing_m"])
        return best if best else (np.nan, None)


# ---------------------------------------------------------------- independent rasters (NZTM COGs, windowed)
_ds = {}


def cog_sample(coll, x_cm, y_cm, overview=None):
    import rasterio
    from rasterio.windows import Window
    CM.setup_gdal_env()
    e, n = CM.game_cm_to_nztm(np.atleast_1d(x_cm), np.atleast_1d(y_cm))
    out = np.full(len(e), np.nan)
    for sh in SHEETS:
        key = (coll, sh)
        if key not in _ds:
            try:
                _ds[key] = rasterio.open(f"/vsicurl/{EB}/{coll}/{sh}.tiff")
            except Exception:
                _ds[key] = None
        s = _ds[key]
        if s is None:
            continue
        b = s.bounds
        m = (e >= b.left) & (e < b.right) & (n > b.bottom) & (n <= b.top) & np.isnan(out)
        if not m.any():
            continue
        T = s.transform
        r = np.floor((n[m] - T.f) / T.e).astype(int); c = np.floor((e[m] - T.c) / T.a).astype(int)
        r0, r1, c0, c1 = max(0, r.min() - 1), r.max() + 2, max(0, c.min() - 1), c.max() + 2
        a = s.read(1, window=Window(c0, r0, c1 - c0, r1 - r0)).astype(np.float64)
        # bilinear in pixel space
        fr, fc = [], []
        for ee, nn in zip(e[m], n[m]):
            col_f = (ee - s.transform.c) / s.transform.a - 0.5
            row_f = (nn - s.transform.f) / s.transform.e - 0.5
            fr.append(row_f - r0); fc.append(col_f - c0)
        fr = np.clip(np.array(fr), 0, a.shape[0] - 1.001); fc = np.clip(np.array(fc), 0, a.shape[1] - 1.001)
        i0, j0 = fc.astype(int), fr.astype(int); tx, ty = fc - i0, fr - j0
        i1 = np.minimum(i0 + 1, a.shape[1] - 1); j1 = np.minimum(j0 + 1, a.shape[0] - 1)
        v = a[j0, i0] * (1 - tx) * (1 - ty) + a[j0, i1] * tx * (1 - ty) + a[j1, i0] * (1 - tx) * ty + a[j1, i1] * tx * ty
        bad = (a[j0, i0] < -100) | (a[j0, i1] < -100) | (a[j1, i0] < -100) | (a[j1, i1] < -100)
        v[bad] = np.nan
        out[np.nonzero(m)[0]] = v
    return out


C8 = "new-zealand/new-zealand-contour/dem_8m/2193"
L1 = "new-zealand/new-zealand/dem_1m/2193"


def disc_max(fn, x, y, r_cm, step_cm):
    g = np.arange(-r_cm, r_cm + 1, step_cm)
    XX, YY = np.meshgrid(x + g, y + g)
    mm = np.hypot(XX - x, YY - y) <= r_cm
    v = fn(XX[mm], YY[mm])
    v = np.asarray(v, float)
    if not np.isfinite(v).any():
        return np.nan, x, y
    k = np.nanargmax(v)
    return float(v[k]), float(XX[mm][k]), float(YY[mm][k])


def main():
    land = Landscape()
    far = FarMesh()
    osm = json.loads(OSM.read_text())["elements"]
    feats = []
    for e in osm:
        t = e["tags"]
        lat = e.get("lat") or (e.get("center") or {}).get("lat"); lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if lat is None or not t.get("name"):
            continue
        kind = t.get("natural") if t.get("natural") in ("peak", "saddle") else ("mark" if t.get("man_made") == "survey_point" else None)
        if kind is None:
            continue
        x, y = (float(v) for v in latlon_to_game_cm(lat, lon))
        if abs(x) > 4_400_000 or abs(y) > 3_900_000:
            continue
        feats.append({"name": t["name"], "kind": kind, "lat": lat, "lon": lon, "x": x, "y": y,
                      "official_m": float(t["ele"]) if t.get("ele") not in (None, "") else None,
                      "linz_place_id": t.get("ref:linz:place_id"), "mark_code": t.get("ref"), "mark_type": t.get("survey_point:structure")})
    log(f"{len(feats)} named peaks/saddles/marks")
    farinfo = json.loads((FARM / "far_terrain.json").read_text())
    raised = {s["name"]: s for s in farinfo["summits"]}
    rows = []

    def game_fn(xx, yy):
        xx = np.atleast_1d(xx); yy = np.atleast_1d(yy)
        out = np.empty(len(xx))
        for k, (a, b) in enumerate(zip(xx, yy)):
            out[k] = land.z(a, b) if land.inside(a, b) else far.z(a, b)[0]
        return out
    for f in feats:
        x, y = f["x"], f["y"]
        ins = land.inside(x, y)
        if f["kind"] == "peak":
            gz, gx, gy = disc_max(game_fn, x, y, 12000, 200 if ins else 400)
            lz = disc_max(lambda a, b: cog_sample(L1, a, b), x, y, 12000, 200)[0]
            cz = disc_max(lambda a, b: cog_sample(C8, a, b), x, y, 12000, 400)[0]
        else:  # saddle or mark: value at the point
            gz = float(game_fn(x, y)[0]); gx, gy = x, y
            lz = float(cog_sample(L1, x, y)[0]); cz = float(cog_sample(C8, x, y)[0])
        r = {**f, "inside_playable_extent": bool(ins), "game_surface": land.file if ins else "far proxy mesh",
             "game_m": round(gz, 2) if np.isfinite(gz) else None,
             "game_minus_official_m": round(gz - f["official_m"], 2) if (f["official_m"] and np.isfinite(gz)) else None,
             "lidar_1m_m": round(lz, 2) if np.isfinite(lz) else None,
             "contour8m_m": round(cz, 2) if np.isfinite(cz) else None,
             "game_peak_offset_m": round(math.hypot(gx - x, gy - y) / 100, 1)}
        if f["kind"] == "peak" and not ins:
            for nm, s in raised.items():
                if nm.split(",")[0] in f["name"] or f["name"] in nm:
                    r["far_raise_m"] = s["raised_m"]; r["far_source_dem_summit_m"] = s["dem_summit_m"]
        rows.append(r)
        log(f"{f['kind']:6s} {f['name'][:28]:28s} off={f['official_m']} game={r['game_m']} lidar={r['lidar_1m_m']} c8={r['contour8m_m']} {'IN' if ins else 'far'}")
    (WORK / "altitude_check.json").write_text(json.dumps({"rows": rows}, indent=1))

    # ---- ridge profiles through major landforms
    majors = ["Single Cone", "Double Cone", "Ben Lomond", "Bowen Peak", "Queenstown Hill", "Coronet Peak", "Cecil Peak", "Walter Peak",
              "Mount Dewar", "Peninsula Hill", "Ferry Hill", "Slope Hill", "Morven Hill", "Crown Peak", "Ben Cruachan", "Bobs Peak"]
    prof = {}
    for nm in majors:
        f = next((r for r in rows if r["name"] == nm and r["kind"] == "peak"), None)
        if not f:
            continue
        stats = {}
        img = Image.new("RGB", (1200, 420), "white"); d = ImageDraw.Draw(img)
        for k, ang in enumerate((0.0, 90.0)):
            s = np.arange(-150000, 150001, 1000.0)
            a = math.radians(ang)
            xx = f["x"] + np.sin(a) * s; yy = f["y"] - np.cos(a) * s
            g = game_fn(xx, yy); c8 = cog_sample(C8, xx, yy); l1 = cog_sample(L1, xx, yy)
            for lab, ref in (("contour8m", c8), ("lidar1m", l1)):
                m = np.isfinite(g) & np.isfinite(ref)
                if m.sum() > 20:
                    dd = g[m] - ref[m]
                    stats[f"{'NS' if ang == 0 else 'EW'}_game_minus_{lab}"] = {"n": int(m.sum()), "mean_m": round(float(dd.mean()), 2),
                                                                             "rms_m": round(float(np.sqrt((dd ** 2).mean())), 2),
                                                                             "max_abs_m": round(float(np.abs(dd).max()), 2)}
            allv = np.concatenate([v[np.isfinite(v)] for v in (g, c8, l1) if np.isfinite(v).any()])
            lo, hi = allv.min(), allv.max()
            X0 = k * 600
            for v, col in ((c8, (0, 120, 255)), (l1, (0, 170, 0)), (g, (220, 0, 0))):
                pts = [(X0 + 10 + i * 580 / len(s), 400 - (vv - lo) / (hi - lo + 1e-6) * 360) for i, vv in enumerate(v) if np.isfinite(vv)]
                if len(pts) > 1:
                    d.line(pts, fill=col, width=2)
            d.text((X0 + 12, 6), f"{nm} {'N-S' if ang == 0 else 'W-E'} 3 km  red=game  blue=Topo50 contour 8 m  green=LiDAR 1 m  {lo:.0f}-{hi:.0f} m", fill=0)
        img.save(OUTP / f"{nm.replace(' ', '_')}.png")
        prof[nm] = stats
        log(nm, stats)
    (WORK / "altitude_profiles.json").write_text(json.dumps(prof, indent=1))


if __name__ == "__main__":
    main()
