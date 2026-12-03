"""Assemble one real building (footprint + evidence + style) into geometry.

Everything follows the footprint polygon exactly: walls stand on its edges, the roof is generated for
it (skeleton / planar), openings are planned per edge and storey from the building type, and the
foundation runs down past the game terrain on the low side so nothing floats or is buried.

Returned metadata (entrance, garage doors, frontage edge) feeds the lots step.
"""
import math

from .common import Rng
from . import roof as R
from .mesh import MAT_INDEX  # noqa: F401  (documentation of slot names)

WALL_MAT = {
    "weatherboard": "wall_weatherboard", "brick": "wall_brick", "plaster": "wall_plaster", "schist": "wall_schist",
    "cedar": "wall_cedar", "board_batten": "wall_board_batten", "metal": "wall_metal", "concrete": "wall_concrete",
}
ROOF_MAT = {"corrugate": "roof_corrugate", "trimdek": "roof_trimdek", "tile": "roof_tile", "membrane": "roof_membrane"}
DEEP_REVEAL = {"brick": 0.20, "schist": 0.28, "plaster": 0.16, "concrete": 0.18}

SIGN_COLOURS = [(0.06, 0.06, 0.07), (0.10, 0.20, 0.14), (0.08, 0.12, 0.25), (0.50, 0.08, 0.07), (0.86, 0.84, 0.78),
                (0.93, 0.93, 0.92), (0.25, 0.25, 0.27), (0.55, 0.40, 0.18), (0.12, 0.30, 0.34)]
import os as _os
KIT = _os.environ.get("NZB_KIT", "1") == "1"
_KIT_JSON = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "data", "assets", "buildings_kit", "kit.json")
try:
    import json as _json
    KIT_PARTS = set(_json.load(open(_KIT_JSON))["parts"]) if KIT else set()
except Exception:
    KIT_PARTS = set()
KIT = KIT and bool(KIT_PARTS)
KIT_W = [0.6, 0.9, 1.2, 1.5, 1.8, 2.4, 3.0, 3.6]
KIT_H = [0.6, 0.9, 1.2, 1.5, 1.8, 2.1, 2.4]
KIT_SLIDER_W = [1.8, 2.4, 3.0, 3.6, 4.8]
KIT_SASH_W = [0.6, 0.75, 0.85, 0.9]
KIT_SASH_H = [1.2, 1.35, 1.45, 1.5, 1.6]


def _snap(v, opts):
    return min(opts, key=lambda o: abs(o - v))


RESIDENTIAL = ("house_classic", "house_modern", "house_hillside", "cottage", "townhouse", "farm_house")
COMMERCIAL = ("commercial_cbd", "commercial_low", "shop_historic", "hotel", "apartment", "civic", "church", "bigbox", "airport_terminal")
FARM = ("woolshed", "hay_barn", "implement_shed")


def _rgba(rgb, a):
    return (rgb[0], rgb[1], rgb[2], a)


class Edge:
    __slots__ = ("i", "p0", "p1", "L", "d", "n", "u_off", "role", "openings", "mat", "rgb", "facing", "g0", "g1", "front_score")

    def __init__(self, i, p0, p1, u_off):
        self.i = i
        self.p0, self.p1 = p0, p1
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        self.L = math.hypot(dx, dy)
        self.d = (dx / self.L, dy / self.L) if self.L > 1e-9 else (1.0, 0.0)
        self.n = (self.d[1], -self.d[0])
        self.u_off = u_off
        self.role = "side"
        self.openings = []
        self.mat = None
        self.rgb = None
        self.facing = 0.0
        self.front_score = 0.0

    def at(self, u):
        return (self.p0[0] + self.d[0] * u, self.p0[1] + self.d[1] * u)


def _clip_poly_z(poly, zl, zh):
    """Clip a polygon in (u, z) to zl <= z <= zh."""
    def clip(pts, k, sign):
        out = []
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            da = sign * (a[1] - k)
            db = sign * (b[1] - k)
            if da >= 0:
                out.append(a)
            if (da >= 0) != (db >= 0):
                t = da / (da - db)
                out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        return out
    p = clip(poly, zl, 1.0)
    if len(p) < 3:
        return []
    p = clip(p, zh, -1.0)
    return p if len(p) >= 3 else []


def _interp(prof, u):
    """prof: sorted [(u, z)]"""
    if u <= prof[0][0]:
        return prof[0][1]
    for k in range(1, len(prof)):
        if u <= prof[k][0]:
            u0, z0 = prof[k - 1]
            u1, z1 = prof[k]
            if u1 - u0 < 1e-9:
                return z1
            return z0 + (z1 - z0) * (u - u0) / (u1 - u0)
    return prof[-1][1]


class Building:
    def __init__(self, rec, ter, mb, road_hit=None, mbc=None, mbp=None, area_free=None):
        self.area_free = area_free or (lambda pts, own: True)
        self.mbc = mbc
        self.mbp = mbp
        self.r = rec
        self.ter = ter
        self.mb = mb
        self.road_hit = road_hit or (lambda x, y: False)
        self.st = rec["style"]
        self.t = rec["type"]
        self.rng = Rng(rec["id"], "geom")
        self.var = self.rng.random()
        self.meta = {"id": rec["id"], "type": self.t}
        self.kit = []

    # ------------------------------------------------------------------ helpers
    def gz(self, e, n):
        return float(self.ter.z(e, n))

    def col(self, rgb, a=None):
        return _rgba(rgb, self.var if a is None else a)

    # ------------------------------------------------------------------ main
    def build(self):
        r = self.r
        poly = [tuple(p) for p in r["poly"]]
        self.poly = poly
        n = len(poly)
        # ---- terrain under the footprint (current game landscape) ----
        zs = [self.gz(*p) for p in poly]
        gmin = min(zs + [r["gz"]["min"]]) if "gz" in r else min(zs)
        gmax = max(zs + [r["gz"]["max"]]) if "gz" in r else max(zs)
        self.gmin, self.gmax = gmin, gmax
        self.zref = math.floor(gmin)  # UV origin: keeps surface UVs small (precision) while patterns stay continuous
        t = self.t
        st = self.st
        # ---- floor level ----
        plinth = {"house_classic": 0.45, "farm_house": 0.5, "cottage": 0.55, "house_modern": 0.18, "house_hillside": 0.15,
                  "townhouse": 0.18, "shop_historic": 0.12, "commercial_cbd": 0.08, "commercial_low": 0.12, "hotel": 0.12,
                  "apartment": 0.15, "civic": 0.25, "church": 0.35, "bigbox": 0.08, "industrial": 0.08, "airport_terminal": 0.08,
                  "hangar": 0.05, "woolshed": 0.9, "hay_barn": 0.0, "implement_shed": 0.0, "shed": 0.12, "garage": 0.08}.get(t, 0.2)
        # Slab-on-grade types sit on a graded pad: let the uphill edge take up to 0.35 m of fill against the
        # wall (as a graded section does) instead of lifting the whole house on a tall plinth.
        slab = t in ("house_modern", "townhouse", "commercial_cbd", "commercial_low", "bigbox", "industrial", "garage", "shed",
                     "hotel", "apartment", "airport_terminal", "hangar", "civic")
        sink = min(0.35, 0.3 * (gmax - gmin)) if slab else 0.0
        self.z_floor = gmax + plinth - sink
        # Steep sites: the building steps down the slope.  Its lowest storey sits on the low side and the upper
        # storeys come out of the ground on the uphill side (Queenstown Hill, Fernhill, Frankton Road).
        self.stepped = (gmax - gmin) > 1.8 and t in ("apartment", "hotel", "townhouse", "house_hillside", "house_modern",
                                                       "house_classic", "commercial_cbd", "commercial_low", "civic")
        if self.stepped:
            # never bury the uphill wall by more than ~0.9 m (the landscape cannot be cut; deeper would read as sunk)
            self.z_floor = max(gmin + 0.15, gmax - 0.9)
        H, EAVE = float(r["H"]), float(r["EAVE"])
        form = r["FORM"]
        drop = gmax - gmin
        # absolute eave/ridge from the measured heights above the lowest ground
        z_e = gmin + EAVE
        z_r = gmin + H
        storey_h = 3.4 if t in ("commercial_cbd", "commercial_low", "bigbox", "industrial", "hotel", "civic", "airport_terminal", "hangar") else 2.75
        min_wall = {"shed": 2.0, "garage": 2.3, "hay_barn": 4.0, "implement_shed": 3.0, "woolshed": 2.6}.get(t, 2.45)
        if z_e < self.z_floor + min_wall:
            lift = self.z_floor + min_wall - z_e
            z_e += lift
            z_r += lift
        self.storeys = max(1, int(round((z_e - self.z_floor) / storey_h)))
        if self.storeys * storey_h > (z_e - self.z_floor) + 0.9:
            self.storeys = max(1, self.storeys - 1)
        self.storey_h = max(2.4, min(storey_h * 1.25, (z_e - self.z_floor) / self.storeys)) if self.storeys else storey_h
        self.z_e = z_e
        self.meta.update({"floor_z": round(self.z_floor, 3), "eave_z": round(z_e, 3), "ridge_z": round(z_r, 3), "storeys": self.storeys})
        # ---- edges ----
        u = 0.0
        self.edges = []
        for i in range(n):
            e = Edge(i, poly[i], poly[(i + 1) % n], u)
            u += e.L
            self.edges.append(e)
        self.perim = u
        self._assign_roles()
        # ---- roof ----
        self.roof = self._make_roof(form, z_e, z_r)
        # ---- cladding per edge ----
        self._assign_cladding()
        # ---- openings ----
        self._plan_openings()
        # ---- walls ----
        self._plan_open_sides()
        for e in self.edges:
            if e.i in self.open_edges:
                self._open_side(e)
            else:
                self._wall(e)
                if self.open_edges:
                    self._wall_inner(e)
        if self.open_edges:
            self._shed_floor()
        self._roof_geometry()
        self._details()
        self.meta["kit"] = self.kit
        if self.mbc is not None:
            self._collision()
        if self.mbp is not None:
            self._proxy()
        return self.meta

    def _proxy(self):
        """HLOD stand-in: single material, vertex-coloured massing (walls to the eave, the real roof faces)."""
        mb = self.mbp
        zb = self.gmin - 0.4
        wc = self.st["wall_rgb"]
        if self.st["wall"] in ("brick",):
            wc = (0.36 * wc[0], 0.19 * wc[1], 0.13 * wc[2])
        elif self.st["wall"] in ("schist",):
            wc = (0.48, 0.45, 0.40)
        elif self.st["wall"] == "cedar":
            wc = (0.42 * wc[0], 0.28 * wc[1], 0.18 * wc[2])
        # windows darken a facade on average
        glazed = {"house_hillside": 0.7, "commercial_cbd": 0.65, "hotel": 0.7, "apartment": 0.7}.get(self.t, 0.85)
        wcol = (wc[0] * glazed, wc[1] * glazed, wc[2] * glazed, 1.0)
        for e in self.edges:
            top = self._top_profile(e)
            zt0, zt1 = top[0][1], top[-1][1]
            if len(top) > 2:
                # gable ends: keep the peak
                for (u0, z0), (u1, z1) in zip(top[:-1], top[1:]):
                    a, b = e.at(u0), e.at(u1)
                    mb.poly("proxy", [(a[0], a[1], zb), (b[0], b[1], zb), (b[0], b[1], z1), (a[0], a[1], z0)], color=wcol, normal=(e.n[0], e.n[1], 0))
            else:
                mb.poly("proxy", [(e.p0[0], e.p0[1], zb), (e.p1[0], e.p1[1], zb), (e.p1[0], e.p1[1], zt1), (e.p0[0], e.p0[1], zt0)], color=wcol, normal=(e.n[0], e.n[1], 0))
        rc = self.st["roof_rgb"]
        rcol = (rc[0], rc[1], rc[2], 1.0)
        for f in self.roof.faces:
            mb.poly("proxy", f["pts"], color=rcol)
        if self.roof.kind == "flat" and self.roof.parapet > 0:
            pass
    def _collision(self):
        """Low-poly collision proxy: footprint prism from below ground to the eave, flat cap."""
        zb = self.gmin - 0.6
        zt = self.z_e
        n = len(self.poly)
        for i in range(n):
            a, b = self.poly[i], self.poly[(i + 1) % n]
            self.mbc.poly("foundation", [(a[0], a[1], zb), (b[0], b[1], zb), (b[0], b[1], zt), (a[0], a[1], zt)])
        self.mbc.poly("foundation", [(p[0], p[1], zt) for p in self.poly], normal=(0, 0, 1))

    # ------------------------------------------------------------------ roles
    def _assign_roles(self):
        r = self.r
        fp = r.get("front_pt")
        cx = sum(p[0] for p in self.poly) / len(self.poly)
        cy = sum(p[1] for p in self.poly) / len(self.poly)
        self.cx, self.cy = cx, cy
        # downhill (view) direction from the real/game terrain gradient
        g = 6.0
        dzdx = (self.gz(cx + g, cy) - self.gz(cx - g, cy)) / (2 * g)
        dzdy = (self.gz(cx, cy + g) - self.gz(cx, cy - g)) / (2 * g)
        sl = math.hypot(dzdx, dzdy)
        self.slope = sl
        self.down = (-dzdx / sl, -dzdy / sl) if sl > 1e-4 else (0.0, 1.0)
        best = None
        for e in self.edges:
            if e.L < 0.5:
                continue
            mx, my = e.at(e.L * 0.5)
            if fp:
                vx, vy = fp[0] - mx, fp[1] - my
                vl = math.hypot(vx, vy) or 1.0
                dot = (vx * e.n[0] + vy * e.n[1]) / vl
                sc = dot * min(1.0, e.L / 4.0)
            else:
                sc = e.n[1] * min(1.0, e.L / 4.0)
            e.front_score = sc
            if best is None or sc > best.front_score:
                best = e
        self.front = best
        if best is not None:
            best.role = "front"
        for e in self.edges:
            if e is self.front:
                continue
            dv = e.n[0] * self.down[0] + e.n[1] * self.down[1]
            sun = e.n[1]  # north-facing = sunny side in NZ
            e.facing = dv
            if e.front_score < -0.6:
                e.role = "rear"
            if self.slope > 0.08 and dv > 0.6:
                e.role = "view"
            elif self.slope <= 0.08 and sun > 0.7 and e.role != "front":
                e.role = "view" if e.L > 4 else e.role
        self.meta["frontage_edge"] = self.front.i if self.front else None
        if self.front:
            self.meta["frontage_normal"] = [round(self.front.n[0], 3), round(self.front.n[1], 3)]

    # ------------------------------------------------------------------ roof
    def _make_roof(self, form, z_e, z_r):
        t = self.t
        st = self.st
        rng = Rng(self.r["id"], "roof")
        poly = self.poly
        bearing = None
        li = self.r.get("lidar") or {}
        facts = self.r.get("facts") or {}
        if facts.get("ridge_bearing_deg") is not None:
            bearing = float(facts["ridge_bearing_deg"])
        elif li.get("ridge_bearing") is not None and li.get("ridge_coh", 0) > 0.25:
            bearing = float(li["ridge_bearing"])
        else:
            # along the longest edge
            e = max(self.edges, key=lambda q: q.L)
            bearing = math.degrees(math.atan2(e.d[0], e.d[1])) % 180.0
        self.bearing = bearing
        # overhangs by type
        if t in ("commercial_cbd", "bigbox", "industrial", "hangar", "airport_terminal", "apartment", "hotel"):
            over = 0.15 if form != "Flat" else 0.0
        elif t in ("shed",):
            over = 0.12
        elif t in ("cottage", "shop_historic"):
            over = 0.30
        elif t in FARM:
            over = 0.25
        elif t == "house_hillside":
            over = rng.uniform(0.3, 0.9)
        else:
            over = rng.uniform(0.45, 0.65)
        self.overhang = over
        thick = 0.22 if t not in ("shed", "garage") else 0.14
        if form == "Mono":
            # measured mono-pitch (skillion): high side toward the view / downhill, else toward the frontage
            d = self.down if self.slope > 0.05 else (self.front.n if self.front else (0.0, 1.0))
            b = math.degrees(math.atan2(d[1], -d[0])) % 360.0
            proj = [p[0] * d[0] + p[1] * d[1] for p in poly]
            span = max(proj) - min(proj)
            pitch = max(4.0, min(20.0, math.degrees(math.atan2(max(0.2, z_r - z_e), max(span, 2.0)))))
            self.pitch = pitch
            rf = R.planar_roof(poly, z_e, pitch, over, "mono", b)
            rf.thick = 0.3
            return rf
        if form == "Flat":
            parapet = 0.0
            if t in ("commercial_cbd", "commercial_low", "bigbox", "civic", "apartment", "hotel", "airport_terminal", "shop_historic") or (t == "industrial" and rng.chance(0.5)):
                parapet = rng.uniform(0.6, 1.2) if t != "shop_historic" else rng.uniform(1.0, 1.8)
                rf = R.flat_roof(poly, z_e - 0.05, 0.0, parapet)
            elif t in ("house_hillside", "house_modern", "townhouse", "garage", "shed", "implement_shed", "industrial", "farm_house", "house_classic"):
                # skillion: low mono-pitch, high side toward the view / front
                pitch = rng.uniform(3.0, 8.0) if t not in ("shed", "implement_shed") else rng.uniform(3.0, 6.0)
                d = self.down if self.slope > 0.05 else (self.front.n if self.front else (0.0, 1.0))
                # planar 'mono' rises along (-cos b, sin b): choose b so the high side faces d
                b = math.degrees(math.atan2(d[1], -d[0])) % 360.0
                rf = R.planar_roof(poly, z_e - 0.1, pitch, over * 0.8 + 0.2, "mono", b)
            else:
                rf = R.flat_roof(poly, z_e, 0.15, 0.0)
            rf.thick = 0.3 if rf.kind == "mono" else thick
            return rf
        # pitched
        hs = R.skeleton_halfspan(poly) or 4.0
        rise = max(0.3, z_r - z_e)
        pitch = math.degrees(math.atan2(rise, hs))
        lo, hi = {"cottage": (28, 42), "shop_historic": (25, 40), "church": (30, 50), "woolshed": (14, 26), "hay_barn": (10, 20),
                  "implement_shed": (8, 16), "house_classic": (12, 30), "farm_house": (18, 32), "house_modern": (18, 32),
                  "house_hillside": (8, 25), "bigbox": (3, 10), "industrial": (5, 15), "hangar": (5, 12)}.get(t, (12, 35))
        pitch = max(lo, min(hi, pitch))
        self.pitch = pitch
        rf = None
        if form == "Gable":
            rf = R.skeleton_roof(poly, z_e, pitch, over, gable=True, prefer_bearing=bearing)
            if rf is None or not rf.rakes:
                rf = R.planar_roof(poly, z_e, pitch, over, "gable", bearing)
        else:
            rf = R.skeleton_roof(poly, z_e, pitch, over, gable=False)
            if rf is None:
                rf = R.planar_roof(poly, z_e, pitch, over, "gable", bearing)
        rf.thick = thick
        # z_e is the top of the fascia at the overhang edge; lower it so the measured eave matches the wall plate
        return rf

    # ------------------------------------------------------------------ cladding
    def _assign_cladding(self):
        st = self.st
        rng = Rng(self.r["id"], "clad")
        w1, w2 = st["wall"], st.get("wall2")
        for e in self.edges:
            e.mat, e.rgb = w1, st["wall_rgb"]
        if w2:
            # feature cladding: front edge or the longest view edge, or alternate wings
            cands = sorted([e for e in self.edges if e.L > 2.5], key=lambda q: -q.L)
            pick = []
            if self.front and self.front.L > 2.5 and rng.chance(0.5):
                pick.append(self.front)
            elif cands:
                pick.append(cands[min(len(cands) - 1, int(rng.random() * min(3, len(cands))))])
            for e in pick:
                e.mat, e.rgb = w2, st["wall2_rgb"]

    # ------------------------------------------------------------------ openings
    def _plan_openings(self):
        t = self.t
        st = self.st
        rng = Rng(self.r["id"], "open")
        self.garage_doors = []
        self.balcony_rows = []
        self.entrance = None
        # --- garage door(s) ---
        want_garage = (t == "garage") or st.get("garage_attached")
        if t in ("industrial", "hangar"):
            want_garage = True
        if want_garage and self.front is not None:
            cand = sorted([e for e in self.edges if e.L >= 3.2], key=lambda q: -(q.front_score * 3 + min(q.L, 8) * 0.1))
            if cand:
                e = cand[0]
                if t in ("industrial",):
                    w = min(e.L - 1.0, rng.choice([3.6, 4.0, 4.5, 5.0]))
                    h = min(rng.choice([3.6, 4.0, 4.5]), self.z_e - self.z_floor - 0.4)
                    nd = 1 if e.L < 12 else 2
                elif t == "hangar":
                    w = min(e.L - 2.0, max(8.0, e.L * 0.7))
                    h = min(self.z_e - self.z_floor - 0.6, 6.5)
                    nd = 1
                else:
                    w = 4.8 if e.L >= 6.4 and (t != "garage" or self.r["area"] > 34) else (2.6 if e.L >= 3.4 else e.L - 0.6)
                    if t == "garage" and e.L >= 6.0 and self.r["area"] > 40:
                        w = 4.8 if rng.chance(0.6) else 2.6
                    h = 2.15 if t != "house_hillside" else 2.4
                    nd = 1
                    if w < 2.2:
                        nd = 0
                if nd:
                    span = nd * w + (nd - 1) * 0.8
                    margin = 0.45
                    if span <= e.L - 2 * margin:
                        # put the garage toward the end of the edge nearer the lot's side, by id
                        end = rng.chance(0.5)
                        u0 = margin if end else e.L - margin - span
                        for k in range(nd):
                            a = u0 + k * (w + 0.8)
                            mx, my = e.at(a + w * 0.5)
                            zb = min(self.z_floor, self.gz(mx, my) + 0.06)
                            zb = max(zb, self.z_floor - 3.0)
                            if getattr(self, "stepped", False):
                                zb = self.gz(mx + e.n[0] * 0.5, my + e.n[1] * 0.5) + 0.06  # garage at street level
                                if zb + h > self.z_e - 0.3:
                                    continue
                            e.openings.append({"u0": a, "u1": a + w, "z0": zb, "z1": zb + h, "kind": "garage"})
                            ga = e.at(a + w * 0.5)
                            self.garage_doors.append({"edge": e.i, "u": round(a + w * 0.5, 2), "width": round(w, 2),
                                                      "pos": [round(ga[0], 2), round(ga[1], 2), round(zb, 2)],
                                                      "normal": [round(e.n[0], 3), round(e.n[1], 3)]})
        # --- entrance door ---
        if t not in ("hay_barn",):
            door_w = 0.92 if t in RESIDENTIAL else (1.8 if t in ("bigbox", "airport_terminal", "civic", "hotel") else 1.0)
            if t in ("shed",):
                door_w = 0.8
            # prefer road-facing edges, but avoid a door that needs a tall flight of steps (the high side of the site)
            options = []
            for e in [q for q in self.edges if q.L >= door_w + 1.0]:
                slot = self._free_slot(e, door_w, prefer=("mid" if t in ("cottage", "church", "shop_historic") else "any"), rng=rng, zlo=self.z_floor, zhi=self.z_floor + 2.2)
                if slot is None:
                    continue
                mx, my = e.at(slot + door_w * 0.5)
                g = self.gz(mx + e.n[0] * 0.8, my + e.n[1] * 0.8)
                zd = self.z_floor
                if getattr(self, "stepped", False):
                    sh_ = self.storey_h if hasattr(self, "storey_h") else 2.75
                    k = max(0, int(math.ceil((g + 0.05 - self.z_floor) / sh_)))
                    zd = self.z_floor + k * sh_
                    if zd + 2.2 > self.z_e:
                        continue
                drop = zd - g
                options.append((-e.front_score + 1.2 * max(0.0, drop - 0.45) + 3.0 * max(0.0, -drop), e, slot, zd))
            options.sort(key=lambda o: o[0])
            for _, e, slot, zd in options[:1]:
                if slot is not None:
                    hh = 2.1 if t in RESIDENTIAL or t in ("shed", "garage", "woolshed") else 2.4
                    e.openings.append({"u0": slot, "u1": slot + door_w, "z0": zd, "z1": zd + hh, "kind": "door",
                                       "glazed": t in COMMERCIAL})
                    ea = e.at(slot + door_w * 0.5)
                    self.entrance = {"edge": e.i, "u": round(slot + door_w * 0.5, 2), "pos": [round(ea[0], 2), round(ea[1], 2), round(zd, 2)],
                                     "normal": [round(e.n[0], 3), round(e.n[1], 3)]}
                    break
        # --- windows ---
        for e in self.edges:
            if e.L < 1.3:
                continue
            self._windows_for_edge(e, rng)
        self.meta["garage_doors"] = self.garage_doors
        self.meta["entrance"] = self.entrance

    def _free_slot(self, e, w, prefer="any", rng=None, zlo=None, zhi=None, margin=0.45):
        occ = sorted((o["u0"] - 0.35, o["u1"] + 0.35) for o in e.openings if zlo is None or (o["z1"] > zlo and o["z0"] < zhi))
        gaps = []
        a = margin
        for o0, o1 in occ:
            if o0 - a >= w:
                gaps.append((a, o0))
            a = max(a, o1)
        if e.L - margin - a >= w:
            gaps.append((a, e.L - margin))
        if not gaps:
            return None
        if prefer == "mid":
            mid = e.L * 0.5
            best = None
            for g0, g1 in gaps:
                c = min(max(mid - w * 0.5, g0), g1 - w)
                d = abs(c + w * 0.5 - mid)
                if best is None or d < best[0]:
                    best = (d, c)
            return best[1]
        g0, g1 = max(gaps, key=lambda g: g[1] - g[0])
        if rng is not None:
            return g0 + (g1 - g0 - w) * rng.uniform(0.2, 0.8)
        return g0 + (g1 - g0 - w) * 0.5

    # ------------------------------------------------------------------ window families
    def _family(self, rng):
        """Pick one facade family per building (window proportions, head height, rhythm) so neighbours differ."""
        t, era = self.t, self.r.get("era")
        fams = {
            "house_classic": [("picture", 0.45), ("ranch", 0.30), ("timber_casement", 0.25)],
            "farm_house": [("timber_casement", 0.6), ("picture", 0.4)],
            "house_modern": [("vertical_slots", 0.35), ("big_slider", 0.40), ("corner_glass", 0.25)],
            "townhouse": [("vertical_slots", 0.5), ("big_slider", 0.5)],
            "house_hillside": [("glass_wall", 0.55), ("corner_glass", 0.45)],
            "cottage": [("sash", 1.0)],
            "apartment": [("grid_balcony", 0.6), ("glass_wall", 0.4)],
            "hotel": [("grid_balcony", 0.7), ("grid", 0.3)],
            "commercial_cbd": [("grid", 0.6), ("grid_balcony", 0.4)],
            "commercial_low": [("ribbon", 0.5), ("grid", 0.5)],
            "civic": [("ribbon", 0.7), ("grid", 0.3)],
            "airport_terminal": [("curtain", 1.0)],
        }.get(t, [("picture", 1.0)])
        return rng.weighted(fams)

    def _windows_for_edge(self, e, rng):
        t = self.t
        role = e.role
        zf = self.z_floor
        sh = self.storey_h
        if not hasattr(self, "fam"):
            self.fam = self._family(Rng(self.r["id"], "family"))
        fam = self.fam
        sunny = e.n[1] > 0.45  # north-facing in NZ
        street = (self.r.get("front_dist") is not None and e is self.front) or e.front_score > 0.6
        if t in ("shed",):
            if rng.chance(0.35) and role != "front":
                self._place_row(e, zf, [(0.6, 0.6)], 1.55, 0.25, rng, "win")
            return
        if t in ("garage",):
            if role != "front" and rng.chance(0.4):
                self._place_row(e, zf, [(0.9, 0.9)], 1.9, 0.2, rng, "win")
            return
        if t in ("woolshed", "implement_shed", "hay_barn"):
            if t == "woolshed" and role in ("side", "view") and e.L > 6:
                self._place_row(e, zf, [(0.9, 0.6)], 1.9, 0.12, rng, "win")
            return
        if t in ("industrial", "hangar", "bigbox"):
            if role == "front" or (t == "bigbox" and e.front_score > 0.3):
                if t == "bigbox":
                    self._place_row(e, zf, [(6.0, 3.2), (4.0, 3.2)], 3.4, 0.35, rng, "shopfront")
                else:
                    self._place_row(e, zf, [(1.8, 1.2), (2.4, 1.2)], 2.1, 0.25, rng, "win")
                    if self.z_e - zf > 5.5:
                        self._place_row(e, zf + 3.0, [(2.4, 1.2), (1.8, 1.2)], 4.3, 0.3, rng, "win")
            return
        commercial_street = t in ("commercial_cbd", "shop_historic", "commercial_low") and (street or (self.r.get("front_dist") or 99) < 6 and e.front_score > 0.2)
        # plan one storey of window bays, then repeat the same bays on every storey (facades read as designed)
        bays = None
        for s in range(self.storeys):
            zs = zf + s * sh
            if s == 0 and commercial_street:
                self._shopfront(e, zs, sh, rng)
                continue
            spec = self._row_spec(t, fam, role, sunny, s, e, rng)
            if spec is None:
                continue
            sizes, head, frac, kind = spec
            n0 = len(e.openings)
            if bays is None or s == 0 or (s == 1 and commercial_street):
                self._place_row(e, zs, sizes, head, frac, rng, kind, symmetric=(t == "cottage" and role == "front"))
                bays = [(o["u0"], o["u1"], o["z1"] - o["z0"]) for o in e.openings[n0:]] if len(e.openings) > n0 else bays
            else:
                for (u0, u1, hh) in bays:
                    z1 = zs + head
                    if z1 > self._wall_top_min(e) - 0.15:
                        continue
                    hh2 = min(hh, head - 0.1) if kind != "door_slider" else hh
                    if self._fits(e, u0, u1, z1 - hh2, z1):
                        e.openings.append({"u0": u0, "u1": u1, "z0": z1 - hh2, "z1": z1, "kind": kind})
            if fam in ("grid_balcony", "glass_wall") and s >= 1 and role in ("view", "front") and e.L > 4.0 and t in ("apartment", "hotel", "commercial_cbd", "house_hillside", "townhouse"):
                new = e.openings[n0:]
                if new:
                    self.balcony_rows.append((e, zs, new))
        # exposed basement storey on the downhill side (stepped hillside houses)
        if t in ("house_hillside", "house_modern", "house_classic", "townhouse", "apartment", "hotel") and e.L > 3.0:
            g0 = self.gz(*e.at(0.3))
            g1 = self.gz(*e.at(e.L - 0.3))
            exposed = zf - max(g0, g1)
            if exposed > 2.5:
                zb = zf - 2.75
                if t == "house_classic":
                    self._place_row(e, zb, [(1.2, 1.0), (0.9, 1.0)], 2.0, 0.15, rng, "win")
                else:
                    self._place_row(e, zb, [(2.4, 2.1), (1.8, 2.1), (1.2, 1.2)], 2.3, 0.45 if e.role == "view" else 0.2, rng, "win")

    def _row_spec(self, t, fam, role, sunny, s, e, rng):
        """(sizes [(w, h)], head height, glazed fraction of the wall, opening kind) for one storey of one edge."""
        sideish = role in ("side", "rear")
        if t == "church":
            return ([(0.8, 2.6), (0.9, 2.8)], 3.1, 0.3, "tall")
        if t == "cottage":
            return ([(0.75, 1.45), (0.85, 1.5)], 2.05, 0.30 if role == "front" else 0.16, "sash")
        if fam == "sash":
            return ([(0.8, 1.45)], 2.05, 0.25, "sash")
        if fam == "picture":  # 1960s-90s: wide picture windows, ranch sliders on the sunny side
            if role == "front":
                return ([(2.4, 1.5), (3.0, 1.5), (1.8, 1.2)], 2.1, 0.45, "win")
            if sunny or role == "view":
                return ([(2.4, 2.05), (3.0, 1.5), (1.8, 2.05)], 2.1, 0.55, "win")
            return ([(1.2, 1.2), (0.6, 0.9), (1.5, 1.2)], 2.1, 0.22 if sideish else 0.3, "win")
        if fam == "ranch":
            if role == "front":
                return ([(1.8, 1.4), (2.4, 1.4)], 2.1, 0.4, "win")
            if sunny or role == "view":
                return ([(2.4, 2.05), (3.6, 2.05)], 2.1, 0.6, "win")
            return ([(1.2, 1.0), (0.9, 1.0)], 2.1, 0.22, "win")
        if fam == "timber_casement":
            if role in ("front", "view") or sunny:
                return ([(1.8, 1.35), (1.2, 1.35), (2.4, 1.35)], 2.05, 0.42, "win")
            return ([(0.9, 1.1), (1.2, 1.1)], 2.05, 0.2, "win")
        if fam == "vertical_slots":
            if role == "front":
                return ([(0.5, 2.0), (0.9, 2.1), (1.8, 1.0)], 2.3, 0.28, "win")
            if sunny or role == "view":
                return ([(2.4, 2.2), (3.6, 2.2), (4.8, 2.2)], 2.3, 0.6, "win")
            return ([(0.6, 1.0), (0.9, 2.0), (1.2, 1.2)], 2.2, 0.22, "win")
        if fam == "big_slider":
            if role == "front":
                return ([(1.2, 1.4), (1.8, 1.5), (0.6, 2.0)], 2.3, 0.3, "win")
            if sunny or role in ("view", "rear"):
                return ([(3.6, 2.2), (4.8, 2.2), (2.4, 2.2)], 2.3, 0.62, "win")
            return ([(1.2, 1.2), (0.9, 1.0)], 2.2, 0.2, "win")
        if fam == "corner_glass":
            if role == "view" or sunny:
                return ([(3.0, 2.4), (4.0, 2.4)], 2.5, 0.7, "win")
            if role == "front":
                return ([(0.4, 2.2), (2.4, 0.6), (1.2, 1.2)], 2.4, 0.22, "win")
            return ([(1.8, 0.8), (0.5, 2.0)], 2.4, 0.2, "win")
        if fam == "glass_wall":
            if role in ("view", "front") or sunny:
                return ([(3.0, 2.5), (4.0, 2.5), (2.4, 2.5)], 2.6, 0.78, "win")
            return ([(0.5, 2.1), (1.8, 0.8), (1.2, 1.2)], 2.5, 0.22, "win")
        if fam in ("grid", "grid_balcony"):
            if role in ("view", "front") or sunny:
                if fam == "grid_balcony" and s >= 1:
                    return ([(2.4, 2.25), (3.0, 2.25)], 2.35, 0.62, "win")
                return ([(1.5, 1.8), (1.8, 1.8), (2.4, 2.0)], 2.4, 0.5, "win")
            return ([(1.2, 1.5), (1.5, 1.6)], 2.35, 0.3, "win")
        if fam == "ribbon":
            return ([(3.6, 1.4), (4.8, 1.4), (2.4, 1.4)], 2.3, 0.55 if role != "rear" else 0.3, "win")
        if fam == "curtain":
            return ([(6.0, 3.0), (4.0, 3.0)], 3.2, 0.7 if role in ("front", "view") else 0.3, "shopfront")
        return ([(1.2, 1.2), (1.5, 1.2)], 2.1, 0.25, "win")

    def _place_row(self, e, zs, sizes, head, frac, rng, kind, symmetric=False):
        """Place windows of the given (w, h) choices along an edge at one storey (zs = floor level)."""
        L = e.L
        margin = 0.55 if L > 3.0 else 0.35
        usable = L - 2 * margin
        if usable < 0.5:
            return
        target = usable * frac
        z1 = zs + head
        if z1 > self._wall_top_min(e) - 0.15:
            z1 = self._wall_top_min(e) - 0.15
        if symmetric:
            w, h = sizes[0]
            cands = [margin + usable * 0.2 - w / 2, margin + usable * 0.8 - w / 2] if usable > 3 * w else [margin + usable * 0.5 - w / 2]
            for c in cands:
                if self._fits(e, c, c + w, z1 - h, z1):
                    e.openings.append({"u0": c, "u1": c + w, "z0": z1 - h, "z1": z1, "kind": kind})
            return
        total = 0.0
        tries = 0
        while total < target and tries < 40:
            tries += 1
            w, h = rng.choice(sizes)
            if KIT and kind in ("win", "sash"):
                if kind == "sash":
                    w, h = _snap(w, KIT_SASH_W), _snap(h, KIT_SASH_H)
                elif h >= 1.95 and w >= 1.7:
                    w, h = _snap(w, KIT_SLIDER_W), 2.05
                else:
                    w, h = _snap(w, KIT_W), _snap(h, KIT_H)
                while w > usable and w > 0.6:
                    w = max(x for x in (KIT_SLIDER_W if h == 2.05 else KIT_W) if x < w) if any(x < w for x in (KIT_SLIDER_W if h == 2.05 else KIT_W)) else 0.6
            if w > usable:
                w = max(0.5, usable)
            if z1 - h < zs + 0.05:
                h = z1 - zs - 0.05
            if h < 0.4:
                return
            slot = self._free_slot(e, w, rng=rng, zlo=z1 - h, zhi=z1, margin=margin)
            if slot is None:
                break
            if not self._fits(e, slot, slot + w, z1 - h, z1):
                continue
            e.openings.append({"u0": slot, "u1": slot + w, "z0": z1 - h, "z1": z1, "kind": kind})
            total += w

    def _wall_top_min(self, e):
        if not hasattr(e, "_topmin"):
            pass
        prof = self._top_profile(e)
        return min(z for _, z in prof)

    def _fits(self, e, u0, u1, z0, z1):
        for o in e.openings:
            if u0 < o["u1"] + 0.3 and u1 > o["u0"] - 0.3 and z0 < o["z1"] + 0.3 and z1 > o["z0"] - 0.3:
                return False
        # keep above ground along the opening
        g = max(self.gz(*e.at(u0)), self.gz(*e.at(u1)))
        if z0 < g + 0.25 and not False:
            return False
        return True

    def _shopfront(self, e, zs, sh, rng):
        L = e.L
        if L < 2.5:
            return
        margin = 0.3
        # recessed entry door and a few large panes with a stall riser
        z0 = zs + 0.45
        z1 = zs + min(3.0, sh - 0.35)
        door_w = 1.0
        dpos = margin + (L - 2 * margin - door_w) * rng.uniform(0.15, 0.85)
        if not any(o["kind"] == "door" for o in e.openings):
            e.openings.append({"u0": dpos, "u1": dpos + door_w, "z0": zs, "z1": zs + 2.4, "kind": "door", "glazed": True})
        for a, b in ((margin, dpos - 0.25), (dpos + door_w + 0.25, L - margin)):
            if b - a > 0.8:
                # split long runs at ~3 m pilasters
                nseg = max(1, int(round((b - a) / 3.2)))
                w = (b - a - (nseg - 1) * 0.35) / nseg
                for k in range(nseg):
                    u0 = a + k * (w + 0.35)
                    if self._fits(e, u0, u0 + w, z0, z1):
                        e.openings.append({"u0": u0, "u1": u0 + w, "z0": z0, "z1": z1, "kind": "shopfront"})
        self.has_shopfront = True

    # ------------------------------------------------------------------ walls
    def _top_profile(self, e):
        cache = getattr(self, "_topcache", None)
        if cache is None:
            cache = self._topcache = {}
        if e.i in cache:
            return cache[e.i]
        rf = self.roof
        if self.t == "shop_historic" and e is self.front and rf.kind != "flat" and e.L > 3.0:
            # Buckingham St false front: a square parapet front standing above the gable behind it
            zmax = max(max(p[2] for p in f["pts"]) for f in rf.faces)
            prof = [(0.0, zmax + 0.45), (e.L, zmax + 0.45)]
            self.false_front = e.i
            cache[e.i] = prof
            return prof
        if rf.kind == "flat":
            top = rf.z_e + (rf.parapet if rf.parapet > 0 else -0.0)
            prof = [(0.0, top), (e.L, top)]
        else:
            pr = rf.profile_along(e.p0, e.p1)
            tv = rf.thick / max(math.cos(math.radians(rf.pitch)), 0.3)
            prof = [(t * e.L, z - tv) for t, z in pr]
        cache[e.i] = prof
        return prof

    def _bottom_profile(self, e):
        k = max(1, int(math.ceil(e.L / 2.5)))
        prof = []
        for j in range(k + 1):
            u = e.L * j / k
            x, y = e.at(u)
            prof.append((u, self.gz(x, y) - 0.4))
        return prof

    def _plan_open_sides(self):
        """Pole barns and implement sheds stand open: hay barns on every side but the windward one, implement sheds
        along their long road-facing side."""
        self.open_edges = set()
        rng = Rng(self.r["id"], "open_sides")
        if self.t == "hay_barn":
            longest = max(self.edges, key=lambda q: q.L)
            keep = longest.i if rng.chance(0.5) else None
            self.open_edges = {e.i for e in self.edges if e.i != keep and e.L > 1.0}
        elif self.t == "implement_shed":
            cands = sorted([e for e in self.edges if e.L > 4.0], key=lambda q: -(q.L + 4 * q.front_score))
            if cands:
                self.open_edges = {cands[0].i}
        for e in self.edges:
            if e.i in self.open_edges:
                e.openings = []

    def _open_side(self, e):
        """Posts along an open side, a timber/steel eave beam under the roof edge."""
        top = self._top_profile(e)
        k = max(1, int(math.ceil(e.L / 4.6)))
        pc = self.col((0.42, 0.36, 0.28) if self.t == "hay_barn" else (0.35, 0.36, 0.37))
        pm = "deck_timber" if self.t == "hay_barn" else "metal_trim"
        for j in range(k + 1):
            u = min(max(e.L * j / k, 0.12), e.L - 0.12)
            x, y = e.at(u)
            x -= e.n[0] * 0.12
            y -= e.n[1] * 0.12
            g = self.gz(x, y)
            zt = _interp(top, u)
            self.mb.box(pm, (x, y, (g - 0.3 + zt) * 0.5), (e.d[0], e.d[1], 0), (e.n[0], e.n[1], 0), (0, 0, 1), 0.1, 0.1, (zt - g + 0.3) * 0.5, color=pc, skip_bottom=True)
        # beam along the top
        pts = [(u, z) for u, z in top]
        for (u0, z0), (u1, z1) in zip(pts[:-1], pts[1:]):
            a, b = e.at(u0), e.at(u1)
            self.mb.prism(pm, [(a[0] - e.n[0] * 0.12, a[1] - e.n[1] * 0.12, z0 - 0.15), (b[0] - e.n[0] * 0.12, b[1] - e.n[1] * 0.12, z1 - 0.15)],
                          [(-0.08, -0.15), (0.08, -0.15), (0.08, 0.15), (-0.08, 0.15)], color=pc)

    def _wall_inner(self, e):
        """Inside face of a wall of an open structure (visible through the open sides)."""
        top = self._top_profile(e)
        bot = self._bottom_profile(e)
        us = sorted(set([u for u, _ in top] + [u for u, _ in bot]))
        col = self.col(tuple(c * 0.8 for c in e.rgb))
        for a, b in zip(us[:-1], us[1:]):
            if b - a < 1e-4:
                continue
            pa, pb = e.at(a), e.at(b)
            ix, iy = -e.n[0] * 0.02, -e.n[1] * 0.02
            self.mb.poly(WALL_MAT[e.mat], [(pb[0] + ix, pb[1] + iy, _interp(bot, b)), (pa[0] + ix, pa[1] + iy, _interp(bot, a)),
                                           (pa[0] + ix, pa[1] + iy, _interp(top, a)), (pb[0] + ix, pb[1] + iy, _interp(top, b))],
                         [(e.u_off + b, _interp(bot, b)), (e.u_off + a, _interp(bot, a)), (e.u_off + a, _interp(top, a)), (e.u_off + b, _interp(top, b))],
                         color=col, normal=(-e.n[0], -e.n[1], 0.0))

    def _shed_floor(self):
        """Compacted gravel / earth floor slightly above the game ground inside an open structure."""
        zf = max(self.gz(*p) for p in self.poly) + 0.03
        self.mb.poly("foundation", [(p[0], p[1], zf) for p in self.poly], color=self.col((0.42, 0.39, 0.34)), normal=(0, 0, 1))

    def _wall(self, e):
        if e.L < 0.05:
            return
        mb = self.mb
        top = self._top_profile(e)
        bot = self._bottom_profile(e)
        zf = self.z_floor
        clad_mat = WALL_MAT[e.mat]
        clad_col = self.col(e.rgb)
        found_mat = "foundation"
        found_col = self.col((0.62, 0.61, 0.58))
        if e.mat in ("schist", "brick", "concrete"):
            found_mat, found_col = clad_mat, clad_col
        elif e.mat in ("weatherboard", "board_batten") and self.t in ("house_classic", "cottage", "farm_house", "woolshed"):
            # timber floor on piles: vertical baseboards painted a shade darker than the cladding
            found_mat, found_col = "wall_board_batten", self.col(tuple(c * 0.72 for c in e.rgb))
        basement_clad = self.t in ("house_hillside", "house_modern", "townhouse", "apartment", "hotel")
        us = {0.0, e.L}
        for u, _ in top:
            us.add(min(max(u, 0.0), e.L))
        for u, _ in bot:
            us.add(u)
        ops = e.openings
        for o in ops:
            us.add(max(0.0, min(e.L, o["u0"])))
            us.add(max(0.0, min(e.L, o["u1"])))
        us = sorted(us)
        for a, b in zip(us[:-1], us[1:]):
            if b - a < 1e-4:
                continue
            zt0, zt1 = _interp(top, a), _interp(top, b)
            zb0, zb1 = _interp(bot, a), _interp(bot, b)
            if zt0 <= zb0 + 0.01 and zt1 <= zb1 + 0.01:
                continue
            trap = [(a, zb0), (b, zb1), (b, max(zt1, zb1)), (a, max(zt0, zb0))]
            cut = []
            covering = []
            for o in ops:
                if o["u0"] <= a + 1e-6 and o["u1"] >= b - 1e-6:
                    covering.append(o)
                    cut += [o["z0"], o["z1"]]
            gtop = max(zb0, zb1) + 0.4 + 0.25  # just above the game ground in this column
            bclad = basement_clad and (zf - gtop) > 0.9
            levels = sorted(set([min(zb0, zb1) - 1.0, zf, max(zt0, zt1) + 1.0] + cut + ([gtop] if bclad else [])))
            for lo, hi in zip(levels[:-1], levels[1:]):
                if hi - lo < 1e-4:
                    continue
                if any(o["z0"] <= lo + 1e-6 and o["z1"] >= hi - 1e-6 for o in covering):
                    continue
                cell = _clip_poly_z(trap, lo, hi)
                if not cell:
                    continue
                below = hi <= zf + 1e-6
                if below and not (bclad and lo >= gtop - 1e-6):
                    mat, colr = found_mat, found_col
                else:
                    mat, colr = clad_mat, clad_col
                pts = []
                uvs = []
                for (u, z) in cell:
                    x, y = e.at(u)
                    pts.append((x, y, z))
                    uvs.append((e.u_off + u, z - self.zref))
                mb.poly(mat, pts, uvs, color=colr, normal=(e.n[0], e.n[1], 0.0))
        # subfloor vents in the base of houses on piles / perimeter foundations
        if self.t in ("house_classic", "cottage", "farm_house") and e.L > 2.5:
            k = int(e.L / 1.8)
            for j in range(1, k + 1):
                uu = e.L * j / (k + 1)
                if any(o["u0"] - 0.2 < uu < o["u1"] + 0.2 and o["z0"] < zf for o in ops):
                    continue
                x, y = e.at(uu)
                gz = self.gz(x, y)
                if zf - gz > 0.35:
                    zc = zf - 0.17
                    self.mb.box("metal_trim", (x + e.n[0] * 0.006, y + e.n[1] * 0.006, zc), (e.d[0], e.d[1], 0), (e.n[0], e.n[1], 0), (0, 0, 1),
                                0.11, 0.008, 0.055, color=self.col((0.12, 0.12, 0.12)))
        # flashing / base line at the floor (a thin board between foundation and cladding)
        if e.mat in ("weatherboard", "board_batten", "cedar", "metal", "plaster") and e.L > 0.3:
            self._ledge(e, 0.0, e.L, zf - 0.02, 0.05, 0.035, "trim_paint" if e.mat != "metal" else "metal_trim", self.col(self.st["trim_rgb"]))
        # corner boards for timber claddings
        if e.mat in ("weatherboard", "board_batten") and e.L > 0.6:
            prev = self.edges[e.i - 1]
            cross = prev.d[0] * e.d[1] - prev.d[1] * e.d[0]
            if cross > 0.2:  # convex corner at p0
                ztop = _interp(top, 0.0)
                self._corner_board(e, prev, zf - 0.02, ztop)
        for o in ops:
            self._opening(e, o)
        if getattr(self, "false_front", None) == e.i:
            # back face and capping of the false front
            ztop = top[0][1]
            zlow = self.roof.z_e - 0.3
            a, b = e.p0, e.p1
            ix, iy = -e.n[0] * 0.15, -e.n[1] * 0.15
            mb.poly(clad_mat, [(b[0] + ix, b[1] + iy, zlow), (a[0] + ix, a[1] + iy, zlow), (a[0] + ix, a[1] + iy, ztop), (b[0] + ix, b[1] + iy, ztop)],
                    [(e.L, zlow - self.zref), (0, zlow - self.zref), (0, ztop - self.zref), (e.L, ztop - self.zref)], color=clad_col, normal=(-e.n[0], -e.n[1], 0))
            for (p, q) in ((a, (a[0] + ix, a[1] + iy)), ((b[0] + ix, b[1] + iy), b)):
                mb.poly(clad_mat, [(p[0], p[1], zlow), (q[0], q[1], zlow), (q[0], q[1], ztop), (p[0], p[1], ztop)], color=clad_col)
            mx, my = e.at(e.L * 0.5)
            self.mb.box("trim_paint", (mx - e.n[0] * 0.06, my - e.n[1] * 0.06, ztop + 0.05), (e.d[0], e.d[1], 0), (e.n[0], e.n[1], 0), (0, 0, 1),
                        e.L * 0.5 + 0.04, 0.12, 0.05, color=self.col(self.st["trim_rgb"]))

    def _ledge(self, e, u0, u1, z, out, h, mat, colr):
        x0, y0 = e.at(u0)
        x1, y1 = e.at(u1)
        nx, ny = e.n
        o = out
        pts_front = [(x0 + nx * o, y0 + ny * o, z - h), (x1 + nx * o, y1 + ny * o, z - h), (x1 + nx * o, y1 + ny * o, z), (x0 + nx * o, y0 + ny * o, z)]
        self.mb.poly(mat, pts_front, [(0, 0), (u1 - u0, 0), (u1 - u0, h), (0, h)], color=colr, normal=(nx, ny, 0.0))
        pts_top = [(x0, y0, z), (x0 + nx * o, y0 + ny * o, z), (x1 + nx * o, y1 + ny * o, z), (x1, y1, z)]
        self.mb.poly(mat, list(reversed(pts_top)), color=colr, normal=(0.0, 0.0, 1.0))
        pts_bot = [(x0, y0, z - h), (x1, y1, z - h), (x1 + nx * o, y1 + ny * o, z - h), (x0 + nx * o, y0 + ny * o, z - h)]
        self.mb.poly(mat, list(reversed(pts_bot)), color=colr, normal=(0.0, 0.0, -1.0))

    def _corner_board(self, e, prev, z0, z1):
        if z1 - z0 < 0.3:
            return
        x, y = e.p0
        w = 0.09
        t = 0.03
        colr = self.col(self.st["trim_rgb"])
        # two boards: one on each face
        for ed, sign in ((e, 1.0), (prev, -1.0)):
            nx, ny = ed.n
            dx, dy = ed.d
            if sign > 0:
                a = (x, y)
                b = (x + dx * w, y + dy * w)
            else:
                a = (x - dx * w, y - dy * w)
                b = (x, y)
            self.mb.poly("trim_paint", [(a[0] + nx * t, a[1] + ny * t, z0), (b[0] + nx * t, b[1] + ny * t, z0),
                                        (b[0] + nx * t, b[1] + ny * t, z1), (a[0] + nx * t, a[1] + ny * t, z1)],
                         [(0, z0), (w, z0), (w, z1), (0, z1)], color=colr, normal=(nx, ny, 0.0))
            # board edge
            if sign > 0:
                self.mb.poly("trim_paint", [(b[0], b[1], z0), (b[0] + nx * t, b[1] + ny * t, z0), (b[0] + nx * t, b[1] + ny * t, z1), (b[0], b[1], z1)],
                             color=colr, normal=(dx, dy, 0.0))
            else:
                self.mb.poly("trim_paint", [(a[0] + nx * t, a[1] + ny * t, z0), (a[0], a[1], z0), (a[0], a[1], z1), (a[0] + nx * t, a[1] + ny * t, z1)],
                             color=colr, normal=(-dx, -dy, 0.0))

    # ------------------------------------------------------------------ openings geometry
    def _opening(self, e, o):
        mb = self.mb
        st = self.st
        kind = o["kind"]
        u0, u1, z0, z1 = o["u0"], o["u1"], o["z0"], o["z1"]
        w, h = u1 - u0, z1 - z0
        nx, ny = e.n
        dx, dy = e.d
        reveal = DEEP_REVEAL.get(e.mat, 0.11)
        if kind in ("garage",):
            reveal = min(reveal, 0.15)
        a = e.at(u0)
        b = e.at(u1)
        rv_mat = WALL_MAT[e.mat] if e.mat in DEEP_REVEAL else "trim_paint"
        rv_col = self.col(e.rgb) if e.mat in DEEP_REVEAL else self.col(st["trim_rgb"])

        def P(pt, depth, z):
            return (pt[0] - nx * depth, pt[1] - ny * depth, z)
        # reveal: jambs, head, sill (inward faces)
        mb.poly(rv_mat, [P(a, 0, z0), P(a, reveal, z0), P(a, reveal, z1), P(a, 0, z1)], [(0, z0), (reveal, z0), (reveal, z1), (0, z1)], color=rv_col, normal=(dx, dy, 0.0))
        mb.poly(rv_mat, [P(b, reveal, z0), P(b, 0, z0), P(b, 0, z1), P(b, reveal, z1)], [(0, z0), (reveal, z0), (reveal, z1), (0, z1)], color=rv_col, normal=(-dx, -dy, 0.0))
        mb.poly(rv_mat, [P(a, 0, z1), P(a, reveal, z1), P(b, reveal, z1), P(b, 0, z1)], [(0, 0), (reveal, 0), (reveal, w), (0, w)], color=rv_col, normal=(0.0, 0.0, -1.0))
        if kind not in ("door", "garage"):
            mb.poly(rv_mat, [P(a, reveal, z0), P(a, 0, z0), P(b, 0, z0), P(b, reveal, z0)], [(0, 0), (reveal, 0), (reveal, w), (0, w)], color=rv_col, normal=(0.0, 0.0, 1.0))
        jcol = self.col(st["joinery_rgb"])
        jmat = "frame_timber" if st["joinery"] == "timber_white" else "metal_trim"
        trim = self.col(st["trim_rgb"])
        # facings (architraves) for timber-clad and older houses
        if e.mat in ("weatherboard", "board_batten") and kind in ("win", "sash", "door", "tall"):
            fw = 0.1 if self.r.get("era") != "new" else 0.06
            self._frame_ring(e, u0 - fw, u1 + fw, z0 - (0.0 if kind == "door" else fw), z1 + fw, fw, 0.025, 0.0, "trim_paint", trim, open_bottom=(kind == "door"))
        # sill
        if kind in ("win", "sash", "tall", "shopfront"):
            sill_out = 0.05 if e.mat not in DEEP_REVEAL else 0.06
            smat = "trim_paint" if e.mat not in ("brick", "schist", "concrete") else WALL_MAT[e.mat]
            scol = trim if smat == "trim_paint" else self.col(e.rgb)
            self._sill(e, u0 - 0.04, u1 + 0.04, z0, sill_out, 0.045, smat, scol)
        fd = reveal * 0.35 if kind != "garage" else reveal * 0.6  # frame set back
        part = self._kit_part(kind, w, h, o) if KIT else None
        if part:
            cx, cy = e.at((u0 + u1) * 0.5)
            yaw = math.degrees(math.atan2(-e.d[1], -e.d[0]))  # part +X = -d so that part +Y = outward normal
            self.kit.append({"part": part, "pos": [round(cx, 3), round(cy, 3), round(z0, 3)], "yaw_en": round(yaw, 2),
                             "colour": st["joinery"] if part.startswith(("alu", "door_modern")) else ("white" if part.startswith("timber") else "door"),
                             "rgb": list(st["joinery_rgb"]) if not part.startswith("garage") else list(st["trim_rgb"])})
            if kind == "door":
                self._steps(e, u0, u1, z0)
            if kind in ("garage", "door") or part.startswith(("alu", "timber")):
                return
        if kind == "garage":
            gcol = self.col(st["trim_rgb"] if self.rng.chance(0.5) else st["roof_rgb"])
            pts = [P(a, reveal, z0), P(b, reveal, z0), P(b, reveal, z1), P(a, reveal, z1)]
            mb.poly("door_garage", pts, [(0, z0), (w, z0), (w, z1), (0, z1)], [(0, 0), (1, 0), (1, 1), (0, 1)], [(w, h)] * 4, color=gcol, normal=(nx, ny, 0.0))
            self._frame_ring(e, u0, u1, z0, z1, 0.05, 0.02, reveal - 0.02, "trim_paint", trim, open_bottom=True)
            return
        if kind == "door":
            self._steps(e, u0, u1, z0)
            dcol = self.col(self.rng.choice([(0.12, 0.12, 0.13), (0.55, 0.12, 0.10), (0.20, 0.25, 0.30), (0.35, 0.24, 0.16), st["joinery_rgb"], (0.84, 0.83, 0.80)]))
            fw = 0.06
            self._frame_ring(e, u0, u1, z0, z1, fw, 0.07, fd, jmat, jcol, open_bottom=True)
            if o.get("glazed"):
                self._glass(e, u0 + fw, u1 - fw, z0 + fw, z1 - fw, fd + 0.04)
                self._frame_ring(e, u0 + fw, u1 - fw, z0 + 0.0, z1 - fw, 0.05, 0.05, fd + 0.01, jmat, jcol, open_bottom=False)
            else:
                ld = fd + 0.05
                pa, pb = e.at(u0 + fw), e.at(u1 - fw)
                mb.poly("door_entry", [P(pa, ld, z0), P(pb, ld, z0), P(pb, ld, z1 - fw), P(pa, ld, z1 - fw)],
                        [(0, z0), (w, z0), (w, z1), (0, z1)], [(0, 0), (1, 0), (1, 1), (0, 1)], [(w - 2 * fw, h - fw)] * 4, color=dcol, normal=(nx, ny, 0.0))
                # handle
                hx, hy = e.at(u1 - fw - 0.1)
                self.mb.box("metal_trim", (hx + nx * (0.03 - ld), hy + ny * (0.03 - ld), z0 + 1.0), (dx, dy, 0.0), (nx, ny, 0.0), (0.0, 0.0, 1.0), 0.012, 0.03, 0.15, color=self.col((0.6, 0.6, 0.6)))
            return
        # windows: outer frame + mullions/transoms + glass
        fw = 0.055 if kind != "shopfront" else 0.07
        self._frame_ring(e, u0, u1, z0, z1, fw, 0.07, fd, jmat, jcol)
        gd = fd + 0.035
        self._glass(e, u0 + fw * 0.5, u1 - fw * 0.5, z0 + fw * 0.5, z1 - fw * 0.5, gd)
        bars = []
        if kind == "sash":
            bars.append(("h", z0 + h * 0.5))
            if w > 0.6:
                bars.append(("v", u0 + w * 0.5))
        elif kind == "shopfront":
            if h > 2.4:
                bars.append(("h", z1 - 0.55))
            n = max(1, int(round(w / 1.6)))
            for k in range(1, n):
                bars.append(("v", u0 + w * k / n))
        else:
            # NZ aluminium joinery: fixed panes with awning top lights
            if h > 1.3 and self.rng.chance(0.7):
                bars.append(("h", z1 - min(0.55, h * 0.33)))
            n = max(1, int(round(w / (1.2 if kind != "tall" else 0.6))))
            for k in range(1, n):
                bars.append(("v", u0 + w * k / n))
        for ori, val in bars:
            if ori == "h":
                self._bar_h(e, u0 + fw, u1 - fw, val, 0.045, 0.06, fd + 0.005, jmat, jcol)
            else:
                self._bar_v(e, val, z0 + fw, z1 - fw, 0.045, 0.06, fd + 0.005, jmat, jcol)

    def _kit_part(self, kind, w, h, o):
        """Kit part name for an opening, or None to fall back on primitive joinery."""
        name = self._kit_name(kind, w, h, o)
        return name if name in KIT_PARTS else None

    def _kit_name(self, kind, w, h, o):
        def mm(v):
            return int(round(v * 1000))
        if kind == "sash" and round(w, 2) in KIT_SASH_W and round(h, 2) in KIT_SASH_H:
            return f"timber_sash_{mm(w)}x{mm(h)}"
        if kind == "win":
            if abs(h - 2.05) < 0.01 and round(w, 2) in KIT_SLIDER_W:
                return f"alu_slider_{mm(w)}x2050"
            if round(w, 2) in KIT_W and round(h, 2) in KIT_H:
                style = "awning" if (self.r.get("era") != "new" or Rng(self.r["id"], "winstyle").chance(0.5)) and h >= 0.9 else "fixed"
                return f"alu_{style}_{mm(w)}x{mm(h)}"
        if kind == "door" and not o.get("glazed") and abs(w - 0.92) < 0.06:
            return "door_panel" if self.r.get("era") == "old" or self.t in ("cottage", "farm_house") else "door_modern"
        if kind == "garage" and (abs(w - 4.8) < 0.05 or abs(w - 2.6) < 0.15):
            return "garage_sectional_4800" if w > 3 else "garage_sectional_2500"
        return None

    def _steps(self, e, u0, u1, zdoor):
        """Entry: a step or two of concrete for small drops; otherwise a timber landing on posts with open timber
        stairs down to the game ground.  Houses get a small porch canopy over the door."""
        mx, my = e.at((u0 + u1) * 0.5)
        nx, ny = e.n
        dx, dy = e.d
        rng = Rng(self.r["id"], "entry")
        g = self.gz(mx + nx * 0.6, my + ny * 0.6)
        drop = zdoor - g
        w = (u1 - u0) * 0.5 + 0.25
        if self.t in RESIDENTIAL:
            self._canopy(e, u0, u1, zdoor, rng)
        if drop < 0.12:
            return
        if drop <= 0.55:
            n = max(1, int(math.ceil(drop / 0.17)))
            rise = drop / n
            col = self.col((0.68, 0.67, 0.64))
            for k in range(n):
                ztop = zdoor - k * rise
                out = 0.32 * (k + 1)
                self.mb.box("foundation", (mx + nx * out * 0.5, my + ny * out * 0.5, ztop - rise * 0.5 - 0.1), (dx, dy, 0), (nx, ny, 0), (0, 0, 1),
                            w + 0.05 * k, out * 0.5, rise * 0.5 + 0.1, color=col, skip_bottom=True)
            return
        # timber landing + stair
        tcol = self.col(rng.choice([(0.50, 0.40, 0.30), (0.42, 0.36, 0.30), (0.58, 0.52, 0.45)]))
        lw, ld = w + 0.35, 1.4
        lc = (mx + nx * ld * 0.5, my + ny * ld * 0.5)
        self.mb.box("deck_timber", (lc[0], lc[1], zdoor - 0.08), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), lw, ld * 0.5, 0.08, color=tcol)
        for sx in (-1, 1):
            px, py = lc[0] + dx * sx * (lw - 0.08) + nx * (ld * 0.5 - 0.08), lc[1] + dy * sx * (lw - 0.08) + ny * (ld * 0.5 - 0.08)
            gp = self.gz(px, py)
            self.mb.box("deck_timber", (px, py, (gp + zdoor) * 0.5 - 0.1), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), 0.05, 0.05, (zdoor - gp) * 0.5 + 0.1, color=tcol, skip_bottom=True)
        # stair runs along the wall (to the side with lower ground)
        side = 1 if self.gz(mx + dx * 2 + nx * 1.4, my + dy * 2 + ny * 1.4) < self.gz(mx - dx * 2 + nx * 1.4, my - dy * 2 + ny * 1.4) else -1
        n = min(14, int(math.ceil(drop / 0.18)))
        rise = drop / n
        sw = 0.5
        for k in range(1, n + 1):
            along = lw + 0.14 + (k - 0.5) * 0.26
            cx_ = lc[0] + dx * side * along + nx * (ld * 0.5 - sw)
            cy_ = lc[1] + dy * side * along + ny * (ld * 0.5 - sw)
            self.mb.box("deck_timber", (cx_, cy_, zdoor - k * rise + 0.02), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), 0.15, sw, 0.02, color=tcol)
        # stringers
        for off in (ld * 0.5 - 2 * sw + 0.03, ld * 0.5 - 0.03):
            p0 = (lc[0] + dx * side * lw + nx * off, lc[1] + dy * side * lw + ny * off, zdoor - 0.05)
            run = lw + 0.14 + n * 0.26
            p1 = (lc[0] + dx * side * run + nx * off, lc[1] + dy * side * run + ny * off, zdoor - drop - 0.05)
            self.mb.prism("deck_timber", [p0, p1], [(-0.02, -0.12), (0.02, -0.12), (0.02, 0.05), (-0.02, 0.05)], color=tcol)
        if drop > 0.9:
            rc = self.col(self.st["joinery_rgb"])
            p0 = (lc[0] - dx * side * lw + nx * ld * 0.5, lc[1] - dy * side * lw + ny * ld * 0.5, zdoor + 0.95)
            p1 = (lc[0] + dx * side * lw + nx * ld * 0.5, lc[1] + dy * side * lw + ny * ld * 0.5, zdoor + 0.95)
            self.mb.prism("metal_trim", [p0, p1], [(-0.025, -0.02), (0.025, -0.02), (0.025, 0.02), (-0.025, 0.02)], color=rc)

    def _canopy(self, e, u0, u1, zdoor, rng):
        """Small porch roof over the front door (flat steel canopy, or a lean-to on posts for older houses)."""
        nx, ny = e.n
        dx, dy = e.d
        z = zdoor + 2.45
        if z > self._wall_top_min(e) - 0.05:
            return
        w = (u1 - u0) * 0.5 + 0.6
        dep = 1.2 if self.r.get("era") != "old" else 1.6
        mx, my = e.at((u0 + u1) * 0.5)
        cx, cy = mx + nx * dep * 0.5, my + ny * dep * 0.5
        if not self.area_free([(mx - dx * w + nx * 0.05, my - dy * w + ny * 0.05), (mx + dx * w + nx * 0.05, my + dy * w + ny * 0.05),
                               (mx + dx * w + nx * dep, my + dy * w + ny * dep), (mx - dx * w + nx * dep, my - dy * w + ny * dep)], self.r["id"]):
            return
        rcol = self.col(self.st["roof_rgb"])
        self.mb.box("metal_trim", (cx, cy, z), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), w, dep * 0.5, 0.07, color=rcol)
        self.mb.poly("roof_underside", [(mx - dx * w + nx * 0.02, my - dy * w + ny * 0.02, z - 0.071), (mx + dx * w + nx * 0.02, my + dy * w + ny * 0.02, z - 0.071),
                                        (mx + dx * w + nx * dep, my + dy * w + ny * dep, z - 0.071), (mx - dx * w + nx * dep, my - dy * w + ny * dep, z - 0.071)],
                     color=self.col((0.88, 0.87, 0.84)), normal=(0, 0, -1))
        if self.r.get("era") == "old" or self.t in ("cottage", "farm_house"):
            pc = self.col(self.st["trim_rgb"])
            for sx in (-1, 1):
                px, py = mx + dx * sx * (w - 0.08) + nx * (dep - 0.08), my + dy * sx * (w - 0.08) + ny * (dep - 0.08)
                gp = min(self.gz(px, py), zdoor)
                self.mb.box("trim_paint", (px, py, (gp + z) * 0.5), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), 0.05, 0.05, (z - gp) * 0.5, color=pc, skip_bottom=True)

    def _glass(self, e, u0, u1, z0, z1, depth):
        nx, ny = e.n
        a = e.at(u0)
        b = e.at(u1)
        w, h = u1 - u0, z1 - z0
        rng = self.rng
        # vertex colour drives the interior: R room seed, G blinds/curtains, B lights
        colr = (rng.random(), rng.choice([0.0, 0.0, 0.15, 0.35, 0.6, 0.85]) if self.t not in ("bigbox", "commercial_cbd", "shop_historic") else rng.choice([0.0, 0.0, 0.2]),
                rng.uniform(0.2, 1.0), self.var)
        pts = [(a[0] - nx * depth, a[1] - ny * depth, z0), (b[0] - nx * depth, b[1] - ny * depth, z0),
               (b[0] - nx * depth, b[1] - ny * depth, z1), (a[0] - nx * depth, a[1] - ny * depth, z1)]
        # room behind the pane: floor of the storey this pane belongs to, depth by building type
        k = math.floor((z0 + 0.3 - self.z_floor) / self.storey_h)
        room_floor = self.z_floor + k * self.storey_h
        sill = max(0.0, z0 - room_floor)
        deep = rng.uniform(5.0, 9.0) if self.t in COMMERCIAL else rng.uniform(3.0, 4.6)
        self.mb.poly("glass", pts, [(e.u_off + u0, z0 - self.zref), (e.u_off + u1, z0 - self.zref), (e.u_off + u1, z1 - self.zref), (e.u_off + u0, z1 - self.zref)],
                     [(0, 0), (1, 0), (1, 1), (0, 1)], [(w, h)] * 4, color=colr, normal=(nx, ny, 0.0), uv3=[(sill, deep)] * 4)

    def _frame_ring(self, e, u0, u1, z0, z1, fw, fdepth, setback, mat, colr, open_bottom=False):
        """Four boxes forming a frame around [u0,u1]x[z0,z1]; front face at -setback from the wall plane."""
        nx, ny = e.n
        dx, dy = e.d
        def box(uc, zc, hu, hz):
            x, y = e.at(uc)
            c = (x - nx * setback, y - ny * setback, zc)
            self.mb.box(mat, c, (dx, dy, 0.0), (nx, ny, 0.0), (0.0, 0.0, 1.0), hu, fdepth * 0.5, hz, color=colr, skip=("-v",))
        h = z1 - z0
        box(u0 + fw * 0.5, z0 + h * 0.5, fw * 0.5, h * 0.5)
        box(u1 - fw * 0.5, z0 + h * 0.5, fw * 0.5, h * 0.5)
        box((u0 + u1) * 0.5, z1 - fw * 0.5, (u1 - u0) * 0.5 - fw, fw * 0.5)
        if not open_bottom:
            box((u0 + u1) * 0.5, z0 + fw * 0.5, (u1 - u0) * 0.5 - fw, fw * 0.5)

    def _bar_h(self, e, u0, u1, z, bw, bd, setback, mat, colr):
        nx, ny = e.n
        dx, dy = e.d
        x, y = e.at((u0 + u1) * 0.5)
        self.mb.box(mat, (x - nx * setback, y - ny * setback, z), (dx, dy, 0.0), (nx, ny, 0.0), (0.0, 0.0, 1.0), (u1 - u0) * 0.5, bd * 0.5, bw * 0.5, color=colr, skip=("-v",))

    def _bar_v(self, e, u, z0, z1, bw, bd, setback, mat, colr):
        nx, ny = e.n
        dx, dy = e.d
        x, y = e.at(u)
        self.mb.box(mat, (x - nx * setback, y - ny * setback, (z0 + z1) * 0.5), (dx, dy, 0.0), (nx, ny, 0.0), (0.0, 0.0, 1.0), bw * 0.5, bd * 0.5, (z1 - z0) * 0.5, color=colr, skip=("-v",))

    def _sill(self, e, u0, u1, z, out, th, mat, colr):
        nx, ny = e.n
        dx, dy = e.d
        x, y = e.at((u0 + u1) * 0.5)
        self.mb.box(mat, (x + nx * (out * 0.5 - 0.02), y + ny * (out * 0.5 - 0.02), z - th * 0.5), (dx, dy, 0.0), (nx, ny, 0.0), (0.0, 0.0, 1.0),
                    (u1 - u0) * 0.5, out * 0.5 + 0.02, th * 0.5, color=colr)

    # ------------------------------------------------------------------ roof geometry
    def _roof_geometry(self):
        rf = self.roof
        mb = self.mb
        st = self.st
        rmat = ROOF_MAT.get(st["roof_mat"], "roof_trimdek")
        if rf.kind == "flat" and st["roof_mat"] != "membrane" and rf.parapet > 0:
            rmat = "roof_membrane"
        rcol = self.col(st["roof_rgb"])
        tv = rf.thick
        trim_col = self.col(st["trim_rgb"] if self.t not in FARM else st["roof_rgb"])
        for f in rf.faces:
            pts = f["pts"]
            bx, by = f["base"]
            # UV0: u along the eave (horizontal), v down the slope (surface metres)
            a, b, c = f["plane"]
            sl = math.hypot(a, b)
            cosp = 1.0 / math.sqrt(1.0 + sl * sl)
            uvs = []
            for p in pts:
                u = (p[0] - self.cx) * bx + (p[1] - self.cy) * by
                # slope coordinate: along the gradient, scaled to surface length
                gdir = ((a / sl, b / sl) if sl > 1e-6 else (-by, bx))
                v = ((p[0] - self.cx) * gdir[0] + (p[1] - self.cy) * gdir[1]) / cosp  # upslope distance (walls: v = height)
                uvs.append((u, v))
            mb.poly(rmat, pts, uvs, color=rcol)
            # underside (visible under the eaves)
            under = [(p[0], p[1], p[2] - tv) for p in reversed(pts)]
            mb.poly("roof_underside", under, color=self.col(st["trim_rgb"] if self.r.get("era") != "new" else (0.85, 0.84, 0.80)))
        # perimeter fascia / barge
        for (p0, p1) in rf.eaves + rf.rakes:
            self._fascia(p0, p1, tv, trim_col)
        # gutters on eaves
        if rf.kind != "flat" or rf.parapet <= 0:
            gcol = self.col(st.get("spout_rgb", st["roof_rgb"]))
            for (p0, p1) in rf.eaves:
                if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 0.8:
                    continue
                self._gutter(p0, p1, gcol)
            self._downpipes(gcol)
        # ridge capping
        if rf.kind != "flat":
            for (p0, p1) in rf.ridges:
                self.mb.prism("metal_trim" if st["roof_mat"] != "tile" else "roof_tile", [p0, p1], [(-0.17, -0.01), (0.17, -0.01), (0.0, 0.05)], color=rcol, caps=True)
        # parapet cap + membrane inner walls
        if rf.kind == "flat" and rf.parapet > 0:
            self._parapet()

    def _fascia(self, p0, p1, tv, colr):
        # vertical board from the roof edge down by the slab thickness, facing outward (right side of CCW outline)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy)
        if L < 1e-4:
            return
        nx, ny = dy / L, -dx / L
        # determine outward: outline is CCW so the right side is outside
        pts = [(p0[0], p0[1], p0[2] - tv), (p1[0], p1[1], p1[2] - tv), (p1[0], p1[1], p1[2] + 0.02), (p0[0], p0[1], p0[2] + 0.02)]
        self.mb.poly("trim_paint", pts, [(0, p0[2]), (L, p1[2]), (L, p1[2] + tv), (0, p0[2] + tv)], color=colr, normal=(nx, ny, 0.0))

    def _gutter(self, p0, p1, colr):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy)
        z = p0[2]
        # quarter-round spouting profile (s outward, t up), relative to the fascia top
        prof = [(0.0, -0.03), (0.0, -0.15), (0.05, -0.17), (0.10, -0.15), (0.125, -0.10), (0.13, -0.02), (0.11, -0.02), (0.11, -0.03)]
        self.mb.prism("metal_trim", [(p0[0], p0[1], z), (p1[0], p1[1], z)], prof, color=colr, caps=True)

    def _downpipes(self, colr):
        rf = self.roof
        made = 0
        over = getattr(self, "overhang", 0.4)
        for (p0, p1) in rf.eaves:
            L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if L < 2.5:
                continue
            ends = [0.12] if L < 12 else [0.12, 0.88]
            for tt in ends:
                x = p0[0] + (p1[0] - p0[0]) * tt
                y = p0[1] + (p1[1] - p0[1]) * tt
                # nearest wall point
                best = None
                for e in self.edges:
                    vx, vy = x - e.p0[0], y - e.p0[1]
                    uu = max(0.2, min(e.L - 0.2, vx * e.d[0] + vy * e.d[1]))
                    wx, wy = e.at(uu)
                    d = math.hypot(x - wx, y - wy)
                    if best is None or d < best[0]:
                        best = (d, e, uu, wx, wy)
                if best is None or best[0] > over + 0.6:
                    continue
                _, e, uu, wx, wy = best
                if any(o["u0"] - 0.15 < uu < o["u1"] + 0.15 for o in e.openings):
                    continue
                gz = self.gz(wx, wy)
                rpx, rpy = wx + e.n[0] * 0.07, wy + e.n[1] * 0.07
                gx, gy = wx + e.n[0] * (best[0] + 0.06), wy + e.n[1] * (best[0] + 0.06)
                ztop = p0[2] - 0.16
                zb = ztop - 0.35
                # swan neck
                self.mb.prism("metal_trim", [(gx, gy, ztop), (rpx, rpy, zb)], [(-0.04, -0.04), (0.04, -0.04), (0.04, 0.04), (-0.04, 0.04)], color=colr)
                self.mb.cylinder("metal_trim", (rpx, rpy, gz - 0.2), zb - gz + 0.2, 0.04, sides=8, color=colr, cap_top=False)
                made += 1
        return made

    def _parapet(self):
        rf = self.roof
        top = rf.z_e + rf.parapet
        colr = self.col(self.st["trim_rgb"])
        inner = R.offset_polygon(self.poly, -0.18)
        n = len(self.poly)
        for i in range(n):
            a, b = self.poly[i], self.poly[(i + 1) % n]
            ia, ib = inner[i], inner[(i + 1) % n]
            # cap flashing (top)
            self.mb.poly("metal_trim", [(a[0], a[1], top), (b[0], b[1], top), (ib[0], ib[1], top), (ia[0], ia[1], top)], color=colr, normal=(0, 0, 1))
            # inner face of the parapet down to the membrane
            self.mb.poly(WALL_MAT[self.st["wall"]], [(ib[0], ib[1], rf.z_e - 0.05), (ia[0], ia[1], rf.z_e - 0.05), (ia[0], ia[1], top), (ib[0], ib[1], top)], color=self.col(self.st["wall_rgb"]))
            # cap lip
            self._lip(a, b, top, colr)

    def _lip(self, a, b, z, colr):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 1e-3:
            return
        nx, ny = dy / L, -dx / L
        o = 0.03
        self.mb.poly("metal_trim", [(a[0] + nx * o, a[1] + ny * o, z - 0.08), (b[0] + nx * o, b[1] + ny * o, z - 0.08), (b[0] + nx * o, b[1] + ny * o, z + 0.01), (a[0] + nx * o, a[1] + ny * o, z + 0.01)], color=colr, normal=(nx, ny, 0))

    # ------------------------------------------------------------------ details
    def _details(self):
        st = self.st
        t = self.t
        rng = Rng(self.r["id"], "detail")
        rf = self.roof
        # flue or chimney
        if rf.faces and rf.kind != "flat" and (st.get("flue") or st.get("chimney")):
            f = max(rf.faces, key=lambda q: len(q["pts"]))
            xs = [p[0] for p in f["pts"]]
            ys = [p[1] for p in f["pts"]]
            # a point on the face, inside the footprint, toward the ridge
            for _ in range(12):
                x = rng.uniform(min(xs), max(xs))
                y = rng.uniform(min(ys), max(ys))
                if R._pip(x, y, f["pts"]) and R._pip(x, y, self.poly):
                    zr = rf.z_top(x, y)
                    zmax = max(p[2] for p in f["pts"])
                    if zr is not None and zr > rf.z_e + (zmax - rf.z_e) * 0.45:
                        if st.get("chimney"):
                            self._chimney(x, y, rng)
                        else:
                            zt = zmax + 0.7
                            self.mb.cylinder("metal_trim", (x, y, zr - 0.3), zt - zr + 0.3, 0.09, sides=10, color=self.col((0.72, 0.72, 0.72)))
                            self.mb.cylinder("metal_trim", (x, y, zt), 0.22, 0.16, sides=10, color=self.col((0.62, 0.62, 0.62)))
                            self.mb.cylinder("metal_trim", (x, y, zr - 0.02), 0.05, 0.2, sides=10, color=self.col(st["roof_rgb"]))
                        break
        elif rf.kind == "flat" and t in ("commercial_cbd", "commercial_low", "bigbox", "apartment", "hotel", "industrial"):
            # rooftop plant
            for k in range(1 + int(self.r["area"] / 400)):
                if k > 3:
                    break
                x = self.cx + rng.uniform(-2, 2)
                y = self.cy + rng.uniform(-2, 2)
                if R._pip(x, y, self.poly):
                    self.mb.box("appliance", (x, y, rf.z_e + 0.55), (1, 0, 0), (0, 1, 0), (0, 0, 1), rng.uniform(0.6, 1.4), rng.uniform(0.5, 1.0), 0.5, color=self.col((0.75, 0.75, 0.72)))
        # heat pump, meter box
        if st.get("heatpump"):
            cands = [e for e in self.edges if e.role in ("side", "rear", "view") and e.L > 2.5]
            if cands:
                e = cands[int(rng.random() * len(cands)) % len(cands)]
                for _ in range(6):
                    uu = rng.uniform(0.6, e.L - 0.6)
                    if not any(o["u0"] - 0.5 < uu < o["u1"] + 0.5 and o["z0"] < self.z_floor + 1.0 for o in e.openings):
                        x, y = e.at(uu)
                        gz = self.gz(x + e.n[0] * 0.3, y + e.n[1] * 0.3)
                        if self.z_floor - gz < 1.6:
                            self._heatpump(e, uu, gz)
                        break
        if t in RESIDENTIAL and self.front is not None and self.front.L > 2:
            e = self.front
            for _ in range(6):
                uu = rng.uniform(0.3, e.L - 0.3)
                if not any(o["u0"] - 0.3 < uu < o["u1"] + 0.3 for o in e.openings):
                    x, y = e.at(uu)
                    self.mb.box("appliance", (x + e.n[0] * 0.08, y + e.n[1] * 0.08, self.z_floor + 1.35), (e.d[0], e.d[1], 0), (e.n[0], e.n[1], 0), (0, 0, 1), 0.22, 0.08, 0.28, color=self.col((0.85, 0.85, 0.82)))
                    break
        # carport beside older houses without an internal garage
        if t in ("house_classic", "farm_house") and not self.garage_doors and self.front is not None and rng.chance(0.45):
            self._carport(rng)
        # balconies on upper storeys (apartments, hotels, town centre, townhouses)
        for (e, zs, ops) in self.balcony_rows:
            self._balcony(e, zs, ops, rng)
        # deck
        if st.get("deck"):
            self._deck(rng)
        # verandah
        if st.get("verandah") and self.front is not None:
            self._verandah(self.front, rng)
        if getattr(self, "has_shopfront", False) and self.front is not None and t in ("commercial_cbd", "commercial_low", "shop_historic"):
            self._shop_verandah(self.front, rng)
        if t == "hay_barn":
            pass

    def _chimney(self, x, y, rng):
        rf = self.roof
        w, d = 0.55, 0.85
        bx, by = self.bearing, 0
        zr = rf.z_top(x, y)
        zmax = max(max(p[2] for p in f["pts"]) for f in rf.faces)
        top = max(zr + 1.0, zmax + 0.5)
        mat = "wall_schist" if self.st["wall"] == "schist" or self.t == "cottage" and rng.chance(0.6) else "wall_brick"
        colr = self.col((1.0, 1.0, 1.0))
        base = zr - 0.8
        self.mb.box(mat, (x, y, (base + top) * 0.5), (1, 0, 0), (0, 1, 0), (0, 0, 1), w * 0.5, d * 0.5, (top - base) * 0.5, color=colr, skip_bottom=True)
        self.mb.box("foundation", (x, y, top + 0.04), (1, 0, 0), (0, 1, 0), (0, 0, 1), w * 0.5 + 0.05, d * 0.5 + 0.05, 0.05, color=self.col((0.5, 0.5, 0.48)))
        self.mb.cylinder("foundation", (x, y - d * 0.2, top + 0.09), 0.25, 0.1, sides=8, color=self.col((0.55, 0.42, 0.35)))

    def _heatpump(self, e, uu, gz):
        x, y = e.at(uu)
        nx, ny = e.n
        dx, dy = e.d
        c = (x + nx * 0.2, y + ny * 0.2, gz + 0.36)
        col = self.col((0.90, 0.90, 0.88))
        self.mb.box("appliance", (c[0], c[1], c[2]), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), 0.42, 0.15, 0.3, color=col, skip_bottom=True)
        # fan grille as a slightly proud disc (appliance material uses UV1 for the grille)
        gx, gy = x + nx * 0.356 + dx * -0.1, y + ny * 0.356 + dy * -0.1
        self.mb.cylinder("metal_trim", (gx - nx * 0.01, gy - ny * 0.01, gz + 0.36), 0.012, 0.22, sides=12, color=self.col((0.2, 0.2, 0.2)), axis=(nx, ny, 0.0))
        # feet / pad
        self.mb.box("foundation", (c[0], c[1], gz + 0.03), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), 0.5, 0.25, 0.06, color=self.col((0.6, 0.6, 0.58)))

    def _deck(self, rng):
        # choose a view/rear edge, long enough, not the frontage, clear of roads
        cands = [e for e in self.edges if e.L >= 4.0 and e is not self.front]
        if not cands:
            return
        cands.sort(key=lambda q: -(q.facing * 2 + (1 if q.role == "view" else 0) + q.n[1] + min(q.L, 10) * 0.1))
        e = cands[0]
        depth = rng.uniform(2.2, 3.4)
        ln = min(e.L - 0.6, rng.uniform(4.0, 9.0))
        u0 = rng.uniform(0.3, e.L - 0.3 - ln)
        u1 = u0 + ln
        nx, ny = e.n
        a, b = e.at(u0), e.at(u1)
        corners = [a, b, (b[0] + nx * depth, b[1] + ny * depth), (a[0] + nx * depth, a[1] + ny * depth)]
        if not self.area_free([(p[0] + nx * 0.05, p[1] + ny * 0.05) for p in corners], self.r["id"]):
            return
        z = self.z_floor - 0.03
        gmin = min(self.gz(x, y) for x, y in corners)
        if z - gmin > 4.5:
            return
        dcol = self.col(rng.choice([(0.55, 0.42, 0.30), (0.45, 0.36, 0.28), (0.62, 0.56, 0.48), (0.36, 0.33, 0.30)]))
        top = [(p[0], p[1], z) for p in corners]
        self.mb.poly("deck_timber", top, [(p[0] * e.d[0] + p[1] * e.d[1], p[0] * nx + p[1] * ny) for p in corners], color=dcol, normal=(0, 0, 1))
        # edge boards (bearer)
        for i in range(1, 4):
            p, q = corners[i], corners[(i + 1) % 4]
            self.mb.poly("deck_timber", [(q[0], q[1], z - 0.2), (p[0], p[1], z - 0.2), (p[0], p[1], z), (q[0], q[1], z)], color=dcol)
        self.mb.poly("deck_timber", [(p[0], p[1], z - 0.2) for p in corners], color=dcol, normal=(0, 0, -1))
        # posts to ground
        k = max(2, int(math.ceil(ln / 2.4)) + 1)
        pc = self.col((0.45, 0.38, 0.30))
        for j in range(k):
            t = j / (k - 1)
            px = corners[3][0] + (corners[2][0] - corners[3][0]) * t - nx * 0.15
            py = corners[3][1] + (corners[2][1] - corners[3][1]) * t - ny * 0.15
            gz = self.gz(px, py)
            if z - 0.2 - gz > 0.05:
                self.mb.box("deck_timber", (px, py, (gz - 0.2 + z - 0.2) * 0.5), (e.d[0], e.d[1], 0), (nx, ny, 0), (0, 0, 1), 0.06, 0.06, (z - gz) * 0.5, color=pc, skip_bottom=True)
        # balustrade where the drop is real
        if z - gmin > 0.6:
            glass = False
            metal = rng.chance(0.6) and self.r.get("era") == "new"
            rail_col = self.col(self.st["joinery_rgb"] if metal else (0.5, 0.42, 0.33))
            bmat = "metal_trim" if metal else "deck_timber"
            path = [corners[1], corners[2], corners[3], corners[0]]
            for i in range(3):
                p, q = path[i], path[i + 1]
                self.mb.prism(bmat, [(p[0], p[1], z + 1.0), (q[0], q[1], z + 1.0)], [(-0.03, -0.04), (0.03, -0.04), (0.03, 0.02), (-0.03, 0.02)], color=rail_col)
                L = math.hypot(q[0] - p[0], q[1] - p[1])
                if glass:
                    # glazed panels (glass material, no interior: B channel 0 -> plain)
                    m = max(1, int(round(L / 1.2)))
                    for s in range(m):
                        t0, t1 = (s + 0.04) / m, (s + 0.96) / m
                        a2 = (p[0] + (q[0] - p[0]) * t0, p[1] + (q[1] - p[1]) * t0)
                        b2 = (p[0] + (q[0] - p[0]) * t1, p[1] + (q[1] - p[1]) * t1)
                        pts = [(a2[0], a2[1], z + 0.08), (b2[0], b2[1], z + 0.08), (b2[0], b2[1], z + 0.95), (a2[0], a2[1], z + 0.95)]
                        self.mb.poly("glass", pts, uv1=[(0, 0), (1, 0), (1, 1), (0, 1)], uv2=[(L / m, 0.87)] * 4, color=(0.0, 0.0, 0.0, 0.0))
                        self.mb.poly("glass", list(reversed(pts)), uv1=[(0, 1), (1, 1), (1, 0), (0, 0)], uv2=[(L / m, 0.87)] * 4, color=(0.0, 0.0, 0.0, 0.0))
                else:
                    self.mb.prism(bmat, [(p[0], p[1], z + 0.12), (q[0], q[1], z + 0.12)], [(-0.03, -0.03), (0.03, -0.03), (0.03, 0.03), (-0.03, 0.03)], color=rail_col)
                    m = max(2, int(L / (0.13 if not metal else 0.11)))
                    dxp, dyp = (q[0] - p[0]) / L, (q[1] - p[1]) / L
                    for s in range(m + 1):
                        t = s / m
                        bxp, byp = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
                        self.mb.box(bmat, (bxp, byp, z + 0.56), (dxp, dyp, 0), (-dyp, dxp, 0), (0, 0, 1), 0.02 if not metal else 0.009, 0.02 if not metal else 0.009, 0.44, color=rail_col, skip_bottom=True)
        self.meta["deck_edge"] = e.i

    def _carport(self, rng):
        f = self.front
        n = len(self.edges)
        for side_e in (self.edges[(f.i + 1) % n], self.edges[f.i - 1]):
            if side_e.L < 5.0:
                continue
            # start at the corner shared with the frontage
            at_start = side_e.i == (f.i + 1) % n
            u0, u1 = (0.0, 5.6) if at_start else (side_e.L - 5.6, side_e.L)
            nx, ny = side_e.n
            dx, dy = side_e.d
            a, b = side_e.at(u0), side_e.at(u1)
            wd = 3.1
            a2, b2 = (a[0] + nx * wd, a[1] + ny * wd), (b[0] + nx * wd, b[1] + ny * wd)
            if not self.area_free([(a[0] + nx * 0.05, a[1] + ny * 0.05), (b[0] + nx * 0.05, b[1] + ny * 0.05), b2, a2], self.r["id"]):
                continue
            g = min(self.gz(*a2), self.gz(*b2), self.gz(*a), self.gz(*b))
            zt = max(self.gz(*a2), self.gz(*b2)) + 2.45
            zw = min(zt + 0.15, self._wall_top_min(side_e) - 0.05)
            rcol = self.col(self.st["roof_rgb"])
            top = [(a[0], a[1], zw), (b[0], b[1], zw), (b2[0], b2[1], zt), (a2[0], a2[1], zt)]
            self.mb.poly("roof_trimdek", list(reversed(top)) if False else top, [(0, 0), (5.6, 0), (5.6, wd), (0, wd)], color=rcol)
            self.mb.poly("roof_underside", [(p[0], p[1], p[2] - 0.1) for p in reversed(top)], color=self.col((0.86, 0.85, 0.82)))
            pc = self.col(self.st["trim_rgb"])
            self.mb.prism("trim_paint", [(a2[0], a2[1], zt - 0.12), (b2[0], b2[1], zt - 0.12)], [(-0.05, -0.1), (0.05, -0.1), (0.05, 0.05), (-0.05, 0.05)], color=pc)
            for p in (a2, b2, ((a2[0] + b2[0]) / 2, (a2[1] + b2[1]) / 2)):
                gp = self.gz(*p)
                self.mb.box("trim_paint", (p[0], p[1], (gp + zt) * 0.5), (dx, dy, 0), (nx, ny, 0), (0, 0, 1), 0.05, 0.05, (zt - gp) * 0.5, color=pc, skip_bottom=True)
            slab = [(a[0], a[1], self.gz(*a) + 0.04), (b[0], b[1], self.gz(*b) + 0.04), (b2[0], b2[1], self.gz(*b2) + 0.04), (a2[0], a2[1], self.gz(*a2) + 0.04)]
            self.mb.poly("foundation", slab, color=self.col((0.66, 0.65, 0.62)), normal=(0, 0, 1))
            self.meta["carport"] = {"edge": side_e.i, "u0": round(u0, 2), "u1": round(u1, 2)}
            return

    def _balcony(self, e, zs, ops, rng):
        u0 = max(0.15, min(o["u0"] for o in ops) - 0.35)
        u1 = min(e.L - 0.15, max(o["u1"] for o in ops) + 0.35)
        if u1 - u0 < 1.5:
            return
        depth = rng.uniform(1.4, 2.0)
        nx, ny = e.n
        a, b = e.at(u0), e.at(u1)
        a2, b2 = (a[0] + nx * depth, a[1] + ny * depth), (b[0] + nx * depth, b[1] + ny * depth)
        if not self.area_free([(a[0] + nx * 0.05, a[1] + ny * 0.05), (b[0] + nx * 0.05, b[1] + ny * 0.05), b2, a2], self.r["id"]):
            return
        z = zs - 0.02
        th = 0.22
        scol = self.col((0.82, 0.81, 0.78))
        top = [(a[0], a[1], z), (b[0], b[1], z), (b2[0], b2[1], z), (a2[0], a2[1], z)]
        self.mb.poly("deck_timber" if rng.chance(0.5) else "foundation", top, [(p[0] * e.d[0] + p[1] * e.d[1], p[0] * nx + p[1] * ny) for p in top],
                     color=self.col((0.45, 0.38, 0.30)) if True else scol, normal=(0, 0, 1))
        self.mb.poly("foundation", [(p[0], p[1], z - th) for p in reversed(top)], color=scol, normal=(0, 0, -1))
        for p, q in ((a, a2), (a2, b2), (b2, b)):
            self.mb.poly("foundation", [(q[0], q[1], z - th), (p[0], p[1], z - th), (p[0], p[1], z), (q[0], q[1], z)], color=scol)
        # balustrade: dark steel posts + top rail + vertical bars, or a solid plastered upstand
        metal = rng.chance(0.65)
        rcol = self.col(self.st["joinery_rgb"] if metal else self.st["wall_rgb"])
        path = [a, a2, b2, b]
        for i in range(3):
            p, q = path[i], path[i + 1]
            L = math.hypot(q[0] - p[0], q[1] - p[1])
            if L < 0.05:
                continue
            if metal:
                self.mb.prism("metal_trim", [(p[0], p[1], z + 1.0), (q[0], q[1], z + 1.0)], [(-0.025, -0.02), (0.025, -0.02), (0.025, 0.02), (-0.025, 0.02)], color=rcol)
                self.mb.prism("metal_trim", [(p[0], p[1], z + 0.1), (q[0], q[1], z + 0.1)], [(-0.015, -0.015), (0.015, -0.015), (0.015, 0.015), (-0.015, 0.015)], color=rcol)
                m = max(2, int(L / 0.11))
                dxp, dyp = (q[0] - p[0]) / L, (q[1] - p[1]) / L
                for k in range(1, m):
                    t = k / m
                    bx_, by_ = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
                    self.mb.box("metal_trim", (bx_, by_, z + 0.55), (dxp, dyp, 0), (-dyp, dxp, 0), (0, 0, 1), 0.008, 0.008, 0.45, color=rcol, skip_bottom=True)
            else:
                dxp, dyp = (q[0] - p[0]) / L, (q[1] - p[1]) / L
                mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
                self.mb.box(WALL_MAT.get(self.st["wall"], "wall_plaster") if self.st["wall"] in ("plaster", "concrete") else "wall_plaster",
                            (mx, my, z + 0.5), (dxp, dyp, 0), (-dyp, dxp, 0), (0, 0, 1), L * 0.5, 0.06, 0.5, color=rcol, skip_bottom=True)

    def _verandah(self, e, rng):
        if e.L < 3.0:
            return
        depth = rng.uniform(1.6, 2.2)
        z_floor = self.z_floor
        z_hi = min(self._wall_top_min(e) - 0.05, z_floor + 2.75)
        z_lo = z_hi - depth * math.tan(math.radians(rng.uniform(8, 14)))
        nx, ny = e.n
        u0, u1 = 0.0, e.L
        a, b = e.at(u0), e.at(u1)
        a2, b2 = (a[0] + nx * depth, a[1] + ny * depth), (b[0] + nx * depth, b[1] + ny * depth)
        if not self.area_free([(a[0] + nx * 0.05, a[1] + ny * 0.05), (b[0] + nx * 0.05, b[1] + ny * 0.05), b2, a2], self.r["id"]):
            return
        rcol = self.col(self.st["roof_rgb"])
        bull = self.t == "cottage" and rng.chance(0.6)
        # roof: straight lean-to or bullnose (curved) corrugated iron
        segs = 4 if bull else 1
        prev = None
        for s in range(segs + 1):
            tt = s / segs
            if bull:
                ang = tt * math.pi / 2
                off = depth * math.sin(ang)
                zz = z_lo + (z_hi - z_lo) * math.cos(ang) if s < segs else z_lo
                off = depth * (1 - math.cos(ang)) if False else depth * math.sin(ang)
                zz = z_hi - (z_hi - z_lo) * (1 - math.cos(ang))
            else:
                off = depth * tt
                zz = z_hi + (z_lo - z_hi) * tt
            cur = ((a[0] + nx * off, a[1] + ny * off, zz), (b[0] + nx * off, b[1] + ny * off, zz))
            if prev is not None:
                pts = [prev[1], prev[0], cur[0], cur[1]]
                self.mb.poly("roof_corrugate", pts, [(e.L, 0), (0, 0), (0, depth / segs), (e.L, depth / segs)], color=rcol)
                self.mb.poly("roof_underside", list(reversed([(p[0], p[1], p[2] - 0.03) for p in pts])), color=self.col(self.st["trim_rgb"]))
            prev = cur
        # beam + posts
        trim = self.col(self.st["trim_rgb"])
        bz = z_lo - 0.18
        self.mb.prism("trim_paint", [(a2[0] - nx * 0.1, a2[1] - ny * 0.1, bz), (b2[0] - nx * 0.1, b2[1] - ny * 0.1, bz)], [(-0.05, -0.1), (0.05, -0.1), (0.05, 0.1), (-0.05, 0.1)], color=trim)
        k = max(2, int(round(e.L / 2.6)) + 1)
        for j in range(k):
            t = j / (k - 1)
            px = a2[0] + (b2[0] - a2[0]) * t - nx * 0.1
            py = a2[1] + (b2[1] - a2[1]) * t - ny * 0.1
            g = self.gz(px, py)
            self.mb.box("trim_paint", (px, py, (g + bz) * 0.5), (e.d[0], e.d[1], 0), (nx, ny, 0), (0, 0, 1), 0.05, 0.05, (bz - g) * 0.5, color=trim, skip_bottom=True)
        # floor
        dcol = self.col((0.5, 0.42, 0.33))
        fz = z_floor - 0.03
        pts = [(a[0], a[1], fz), (b[0], b[1], fz), (b2[0], b2[1], fz), (a2[0], a2[1], fz)]
        self.mb.poly("deck_timber", pts, [(p[0] * e.d[0] + p[1] * e.d[1], p[0] * nx + p[1] * ny) for p in pts], color=dcol, normal=(0, 0, 1))
        gmin = min(self.gz(*a2), self.gz(*b2))
        self.mb.poly("deck_timber", [(a2[0], a2[1], gmin - 0.2), (b2[0], b2[1], gmin - 0.2), (b2[0], b2[1], fz), (a2[0], a2[1], fz)], color=dcol, normal=(nx, ny, 0))

    def _shop_verandah(self, e, rng):
        """Verandah over the footpath with a signage fascia (Queenstown / Arrowtown main streets)."""
        if e.L < 3.0:
            return
        fd = self.r.get("front_dist", 3.0) or 3.0
        depth = max(1.2, min(3.0, fd - 0.6))
        z0 = self.z_floor + 3.05
        nx, ny = e.n
        a, b = e.at(0.0), e.at(e.L)
        a2, b2 = (a[0] + nx * depth, a[1] + ny * depth), (b[0] + nx * depth, b[1] + ny * depth)
        if self.road_hit(*a2) or self.road_hit(*b2):
            depth = max(1.0, depth - 1.2)
            a2, b2 = (a[0] + nx * depth, a[1] + ny * depth), (b[0] + nx * depth, b[1] + ny * depth)
            if self.road_hit(*a2) or self.road_hit(*b2):
                return
        trim = self.col(self.st["trim_rgb"])
        top_z = z0 + 0.35
        if self.t == "shop_historic":
            # painted name board on the facade above the verandah
            sz0, sz1 = z0 + 0.85, z0 + 1.45
            if self._wall_top_min(e) > sz1 + 0.1 and e.L > 3.0:
                ua, ub = 0.4, e.L - 0.4
                pa, pb = e.at(ua), e.at(ub)
                o = 0.03
                Ls = ub - ua
                self.mb.poly("sign", [(pa[0] + nx * o, pa[1] + ny * o, sz0), (pb[0] + nx * o, pb[1] + ny * o, sz0), (pb[0] + nx * o, pb[1] + ny * o, sz1), (pa[0] + nx * o, pa[1] + ny * o, sz1)],
                             [(0, sz0), (Ls, sz0), (Ls, sz1), (0, sz1)], [(0, 0), (1, 0), (1, 1), (0, 1)], [(Ls, sz1 - sz0)] * 4,
                             color=self.col(rng.choice(SIGN_COLOURS)), normal=(nx, ny, 0), uv3=[(int(rng.random() * 32) % 32, 0.0)] * 4)
            # lean-to corrugated verandah on posts at the kerb
            rcol = self.col(self.st["roof_rgb"])
            zh = z0 + 0.6
            zl = z0 + 0.15
            pts = [(b[0], b[1], zh), (a[0], a[1], zh), (a2[0], a2[1], zl), (b2[0], b2[1], zl)]
            self.mb.poly("roof_corrugate", pts, [(e.L, 0), (0, 0), (0, depth), (e.L, depth)], color=rcol)
            self.mb.poly("roof_underside", list(reversed([(p[0], p[1], p[2] - 0.03) for p in pts])), color=trim)
            self.mb.prism("trim_paint", [(a2[0], a2[1], zl - 0.1), (b2[0], b2[1], zl - 0.1)], [(-0.06, -0.12), (0.06, -0.12), (0.06, 0.08), (-0.06, 0.08)], color=trim)
            k = max(2, int(round(e.L / 3.0)) + 1)
            for j in range(k):
                t = j / (k - 1)
                px = a2[0] + (b2[0] - a2[0]) * t
                py = a2[1] + (b2[1] - a2[1]) * t
                g = self.gz(px, py)
                self.mb.box("trim_paint", (px, py, (g + zl) * 0.5), (e.d[0], e.d[1], 0), (nx, ny, 0), (0, 0, 1), 0.06, 0.06, (zl - g) * 0.5, color=trim, skip_bottom=True)
        else:
            # cantilevered canopy: slab, soffit, deep fascia carrying the sign
            pts = [(a[0], a[1], top_z), (b[0], b[1], top_z), (b2[0], b2[1], top_z), (a2[0], a2[1], top_z)]
            self.mb.poly("roof_membrane", pts, color=self.col((0.3, 0.3, 0.3)), normal=(0, 0, 1))
            self.mb.poly("roof_underside", [(p[0], p[1], z0) for p in reversed(pts)], color=self.col((0.88, 0.87, 0.84)), normal=(0, 0, -1))
            for (p, q) in ((a2, b2),):
                L = e.L
                self.mb.poly("sign", [(p[0], p[1], z0), (q[0], q[1], z0), (q[0], q[1], top_z), (p[0], p[1], top_z)],
                             [(0, z0), (L, z0), (L, top_z), (0, top_z)], [(0, 0), (1, 0), (1, 1), (0, 1)], [(L, top_z - z0)] * 4,
                             color=self.col(rng.choice(SIGN_COLOURS)), normal=(nx, ny, 0), uv3=[(int(rng.random() * 32) % 32, 0.0)] * 4)
            for (p, q) in ((a, a2), (b2, b)):
                self.mb.poly("trim_paint", [(p[0], p[1], z0), (q[0], q[1], z0), (q[0], q[1], top_z), (p[0], p[1], top_z)], color=trim)
            # tie rods back to the wall
            for tt in (0.15, 0.85):
                p = (a2[0] + (b2[0] - a2[0]) * tt, a2[1] + (b2[1] - a2[1]) * tt, top_z)
                w = (a[0] + (b[0] - a[0]) * tt, a[1] + (b[1] - a[1]) * tt, top_z + 1.3)
                self.mb.prism("metal_trim", [w, p], [(-0.015, -0.015), (0.015, -0.015), (0.015, 0.015), (-0.015, 0.015)], color=self.col((0.2, 0.2, 0.2)))
        self.meta["shop_verandah_depth"] = round(depth, 2)
