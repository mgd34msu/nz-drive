"""Roof shapes for an arbitrary footprint polygon.

* hip   : straight skeleton (vendored bpypolyskel) of the footprint offset by the eave overhang
* gable : the hip skeleton with every wing-end hip triangle turned into a gable (apex slid along its
          ridge onto the end edge), so L/T/U plans get a ridge per wing and a gable per wing end;
          falls back to a planar dual-pitch roof (ridge along the measured bearing) when the skeleton
          has no clean ends (square plans).
* mono  : single plane (skillion) rising toward a chosen direction
* flat  : membrane deck, optionally inside a parapet

A Roof provides top faces (3D, CCW from above), z_top(x, y), perimeter edges classified eave / rake,
and convex interior edges (ridges, hips) for capping.
"""
import math
import os
import sys

_V = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
if _V not in sys.path:
    sys.path.insert(0, _V)
from bpypolyskel import bpypolyskel, mathutils  # noqa: E402


def offset_polygon(poly, d, miter_limit=3.0):
    """Mitred offset of a CCW polygon; d > 0 grows it."""
    n = len(poly)
    out = []
    for i in range(n):
        p0, p1, p2 = poly[i - 1], poly[i], poly[(i + 1) % n]
        e0 = (p1[0] - p0[0], p1[1] - p0[1])
        e1 = (p2[0] - p1[0], p2[1] - p1[1])
        l0 = math.hypot(*e0) or 1e-9
        l1 = math.hypot(*e1) or 1e-9
        n0 = (e0[1] / l0, -e0[0] / l0)
        n1 = (e1[1] / l1, -e1[0] / l1)
        bx, by = n0[0] + n1[0], n0[1] + n1[1]
        bl = math.hypot(bx, by)
        if bl < 1e-6:
            out.append((p1[0] + n0[0] * d, p1[1] + n0[1] * d))
            continue
        bx, by = bx / bl, by / bl
        cosh = bx * n0[0] + by * n0[1]
        s = d / max(cosh, 1.0 / miter_limit)
        out.append((p1[0] + bx * s, p1[1] + by * s))
    return out


def _plane_from_pts(pts):
    """z = a*x + b*y + c from a 3D polygon (least squares over its vertices)."""
    n = len(pts)
    sx = sum(p[0] for p in pts) / n
    sy = sum(p[1] for p in pts) / n
    sz = sum(p[2] for p in pts) / n
    sxx = sum((p[0] - sx) ** 2 for p in pts)
    syy = sum((p[1] - sy) ** 2 for p in pts)
    sxy = sum((p[0] - sx) * (p[1] - sy) for p in pts)
    sxz = sum((p[0] - sx) * (p[2] - sz) for p in pts)
    syz = sum((p[1] - sy) * (p[2] - sz) for p in pts)
    det = sxx * syy - sxy * sxy
    if abs(det) < 1e-12:
        return (0.0, 0.0, sz)
    a = (sxz * syy - syz * sxy) / det
    b = (syz * sxx - sxz * sxy) / det
    return (a, b, sz - a * sx - b * sy)


def _pip(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i][0], poly[i][1]
        xj, yj = poly[j][0], poly[j][1]
        if (yi > y) != (yj > y):
            xc = xi + (y - yi) * (xj - xi) / (yj - yi)
            if x < xc:
                inside = not inside
        j = i
    return inside


def _seg_dist(px, py, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    l2 = vx * vx + vy * vy
    if l2 < 1e-12:
        return math.hypot(px - a[0], py - a[1])
    t = max(0.0, min(1.0, ((px - a[0]) * vx + (py - a[1]) * vy) / l2))
    return math.hypot(px - a[0] - vx * t, py - a[1] - vy * t)


class Roof:
    def __init__(self):
        self.faces = []        # list of dict(pts=[(x,y,z)], plane=(a,b,c), base=(dx,dy) unit eave direction)
        self.kind = "flat"
        self.thick = 0.2
        self.eaves = []        # perimeter edges ((x,y,z),(x,y,z)) horizontal -> gutters
        self.rakes = []        # sloped perimeter edges -> barge boards
        self.ridges = []       # convex interior edges -> capping
        self.valleys = []
        self.parapet = 0.0
        self.outline = []
        self.z_e = 0.0
        self.pitch = 0.0

    def z_top(self, x, y):
        best = None
        for f in self.faces:
            if _pip(x, y, f["pts"]):
                a, b, c = f["plane"]
                z = a * x + b * y + c
                if best is None or z > best:
                    best = z
        if best is None:
            # on/near a boundary: nearest face by edge distance
            bd = 1e9
            for f in self.faces:
                pts = f["pts"]
                for i in range(len(pts)):
                    d = _seg_dist(x, y, pts[i], pts[(i + 1) % len(pts)])
                    if d < bd:
                        a, b, c = f["plane"]
                        bd, best = d, a * x + b * y + c
        return best

    def profile_along(self, p0, p1):
        """Piecewise-linear roof-top profile over the segment p0->p1: list of (t in [0,1], z)."""
        ts = {0.0, 1.0}
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        for f in self.faces:
            pts = f["pts"]
            m = len(pts)
            for i in range(m):
                a, b = pts[i], pts[(i + 1) % m]
                ex, ey = b[0] - a[0], b[1] - a[1]
                den = dx * ey - dy * ex
                if abs(den) < 1e-12:
                    continue
                t = ((a[0] - p0[0]) * ey - (a[1] - p0[1]) * ex) / den
                s = ((a[0] - p0[0]) * dy - (a[1] - p0[1]) * dx) / den
                if 1e-6 < t < 1 - 1e-6 and -1e-6 <= s <= 1 + 1e-6:
                    ts.add(round(t, 6))
        ts = sorted(ts)
        out = []
        for i, t in enumerate(ts):
            # evaluate using the interval interior to avoid boundary ambiguity
            if i < len(ts) - 1:
                tm = (t + ts[i + 1]) * 0.5
            else:
                tm = (t + ts[i - 1]) * 0.5
            xm, ym = p0[0] + dx * tm, p0[1] + dy * tm
            f = self._face_at(xm, ym)
            x, y = p0[0] + dx * t, p0[1] + dy * t
            if f is None:
                z = self.z_top(x, y)
            else:
                a, b, c = f["plane"]
                z = a * x + b * y + c
            out.append((t, z))
        # merge to keep the top continuous: at interior breakpoints take max of both sides
        res = []
        for i, (t, z) in enumerate(out):
            if 0 < i < len(out) - 1:
                xm, ym = p0[0] + dx * (t + out[i - 1][0]) * 0.5, p0[1] + dy * (t + out[i - 1][0]) * 0.5
                f = self._face_at(xm, ym)
                if f is not None:
                    a, b, c = f["plane"]
                    z = max(z, a * (p0[0] + dx * t) + b * (p0[1] + dy * t) + c)
            res.append((t, z))
        return res

    def _face_at(self, x, y):
        best, bz = None, None
        for f in self.faces:
            if _pip(x, y, f["pts"]):
                a, b, c = f["plane"]
                z = a * x + b * y + c
                if bz is None or z > bz:
                    best, bz = f, z
        return best


def _finish(roof):
    """Classify edges of the face set (perimeter vs interior; eave vs rake; ridge/hip vs valley)."""
    edges = {}

    def key(p):
        return (round(p[0], 3), round(p[1], 3))
    for fi, f in enumerate(roof.faces):
        pts = f["pts"]
        m = len(pts)
        for i in range(m):
            a, b = pts[i], pts[(i + 1) % m]
            if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-3:
                continue
            k = tuple(sorted([key(a), key(b)]))
            edges.setdefault(k, []).append((fi, a, b))
    for k, lst in edges.items():
        if len(lst) == 1:
            fi, a, b = lst[0]
            if abs(a[2] - b[2]) < 0.06:
                roof.eaves.append((a, b))
            else:
                roof.rakes.append((a, b))
        else:
            fi, a, b = lst[0]
            mx, my, mz = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy) or 1e-9
            nx, ny = -dy / L, dx / L
            z1 = roof.z_top(mx + nx * 0.25, my + ny * 0.25)
            z2 = roof.z_top(mx - nx * 0.25, my - ny * 0.25)
            if z1 is not None and z2 is not None and z1 < mz - 0.005 and z2 < mz - 0.005:
                roof.ridges.append((a, b))
            else:
                roof.valleys.append((a, b))
    return roof


def _face_dict(pts):
    plane = _plane_from_pts(pts)
    a, b, _ = plane
    sl = math.hypot(a, b)
    if sl > 1e-6:
        # base (eave) direction is horizontal and perpendicular to the gradient
        base = (-b / sl, a / sl)
    else:
        # flat: along the longest edge
        best = None
        for i in range(len(pts)):
            p, q = pts[i], pts[(i + 1) % len(pts)]
            L = math.hypot(q[0] - p[0], q[1] - p[1])
            if best is None or L > best[0]:
                best = (L, ((q[0] - p[0]) / max(L, 1e-9), (q[1] - p[1]) / max(L, 1e-9)))
        base = best[1]
    return {"pts": pts, "plane": plane, "base": base}


def skeleton_roof(poly, z_e, pitch_deg, overhang, gable=False, prefer_bearing=None):
    """Returns a Roof or None (skeleton failure)."""
    outline = offset_polygon(poly, overhang) if overhang > 0 else list(poly)
    tan = math.tan(math.radians(pitch_deg))
    V = mathutils.Vector
    verts = [V((p[0], p[1], 0.0)) for p in outline]
    n = len(verts)
    try:
        faces = bpypolyskel.polygonize(verts, 0, n, None, 0.0, tan)
    except Exception:
        return None
    if not faces:
        return None
    P = [[v.x, v.y, v.z] for v in verts]
    # sanity: every polygon edge must be the base of exactly one face
    if len(faces) < n * 0.8:
        return None
    if gable:
        _gableize(P, faces, n, prefer_bearing)
    roof = Roof()
    roof.kind = "gable" if gable else "hip"
    roof.outline = outline
    roof.z_e = z_e
    roof.pitch = pitch_deg
    for f in faces:
        pts = []
        for i in f:
            q = (P[i][0], P[i][1], z_e + P[i][2])
            if pts and math.hypot(q[0] - pts[-1][0], q[1] - pts[-1][1]) < 1e-4 and abs(q[2] - pts[-1][2]) < 1e-4:
                continue
            pts.append(q)
        while len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4:
            pts.pop()
        if len(pts) < 3:
            continue
        # drop collapsed faces (gable ends become zero-area)
        a2 = 0.0
        for i in range(len(pts)):
            a2 += pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
        if abs(a2) < 1e-3:
            continue
        if a2 < 0:
            pts.reverse()
        roof.faces.append(_face_dict(pts))
    if not roof.faces:
        return None
    return _finish(roof)


def _gableize(P, faces, n, prefer_bearing=None):
    """Slide the apex of wing-end hip triangles onto their base edge (in place)."""
    node_faces = {}
    for fi, f in enumerate(faces):
        for i in f:
            node_faces.setdefault(i, []).append(fi)
    moved = set()
    converted = 0
    for fi, f in enumerate(faces):
        if len(f) != 3:
            continue
        a, b = f[0], f[1]
        s = f[2]
        if a >= n or b >= n or s < n or s in moved:
            continue
        adj = node_faces.get(s, [])
        if len(adj) != 3:
            continue
        # ridge neighbour of s: a skeleton node sharing a face edge with s at (almost) the same height
        nb = None
        for fj in adj:
            if fj == fi:
                continue
            g = faces[fj]
            m = len(g)
            for k in range(m):
                if g[k] == s:
                    for q in (g[k - 1], g[(k + 1) % m]):
                        if q >= n and q != s and abs(P[q][2] - P[s][2]) < 0.02:
                            nb = q
        if nb is None:
            continue
        dx, dy = P[s][0] - P[nb][0], P[s][1] - P[nb][1]
        L = math.hypot(dx, dy)
        if L < 1e-6:
            continue
        dx, dy = dx / L, dy / L
        ax, ay = P[a][0], P[a][1]
        bx, by = P[b][0], P[b][1]
        ex, ey = bx - ax, by - ay
        den = dx * ey - dy * ex
        if abs(den) < 1e-9:
            continue
        # s + t*d = a + u*e
        t = ((ax - P[s][0]) * ey - (ay - P[s][1]) * ex) / den
        u = ((ax - P[s][0]) * dy - (ay - P[s][1]) * dx) / den
        if t < 0 or not (0.02 <= u <= 0.98):
            continue
        P[s][0] += dx * t
        P[s][1] += dy * t
        moved.add(s)
        converted += 1
    return converted


def planar_roof(poly, z_e, pitch_deg, overhang, mode, bearing_deg):
    """mode 'mono': one plane rising toward the bearing direction; 'gable': two planes with the ridge
    along the bearing through the centre of the footprint's extent."""
    outline = offset_polygon(poly, overhang) if overhang > 0 else list(poly)
    tan = math.tan(math.radians(pitch_deg))
    br = math.radians(bearing_deg)
    rx, ry = math.sin(br), math.cos(br)  # ridge / rise direction (E, N)
    px, py = -ry, rx                      # across
    roof = Roof()
    roof.outline = outline
    roof.z_e = z_e
    roof.pitch = pitch_deg
    if mode == "mono":
        roof.kind = "mono"
        # rise along (px,py)
        proj = [p[0] * px + p[1] * py for p in outline]
        pmin = min(proj)
        pts = [(p[0], p[1], z_e + (pr - pmin) * tan) for p, pr in zip(outline, proj)]
        roof.faces.append(_face_dict(pts))
        return _finish(roof)
    roof.kind = "gable"
    proj = [p[0] * px + p[1] * py for p in outline]
    mid = 0.5 * (min(proj) + max(proj))
    half = 0.5 * (max(proj) - min(proj))
    z_r = z_e + half * tan
    for side in (1, -1):
        # clip outline to the half-plane side*(proj - mid) >= 0
        clipped = _clip_halfplane(outline, px * side, py * side, mid * side)
        if len(clipped) < 3:
            continue
        pts = [(p[0], p[1], z_r - abs(p[0] * px + p[1] * py - mid) * tan) for p in clipped]
        roof.faces.append(_face_dict(pts))
    return _finish(roof)


def _clip_halfplane(poly, nx, ny, c):
    """Keep the part of poly with nx*x + ny*y >= c (Sutherland-Hodgman)."""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        da = a[0] * nx + a[1] * ny - c
        db = b[0] * nx + b[1] * ny - c
        if da >= 0:
            out.append(a)
        if (da >= 0) != (db >= 0):
            t = da / (da - db)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def flat_roof(poly, z_e, overhang, parapet):
    outline = offset_polygon(poly, overhang) if overhang > 0 else list(poly)
    roof = Roof()
    roof.kind = "flat"
    roof.outline = outline
    roof.z_e = z_e
    roof.parapet = parapet
    roof.faces.append(_face_dict([(p[0], p[1], z_e) for p in outline]))
    return _finish(roof)


def ridge_span(poly, bearing_deg):
    """Half width of the footprint measured across a ridge with the given bearing."""
    br = math.radians(bearing_deg)
    px, py = -math.cos(br), math.sin(br)
    proj = [p[0] * px + p[1] * py for p in poly]
    return 0.5 * (max(proj) - min(proj))


def skeleton_halfspan(poly):
    """Max inset distance of the straight skeleton (= half the narrowest wing width), for pitch from heights."""
    V = mathutils.Vector
    verts = [V((p[0], p[1], 0.0)) for p in poly]
    try:
        bpypolyskel.polygonize(verts, 0, len(poly), None, 0.0, 1.0)
    except Exception:
        return None
    zs = [v.z for v in verts[len(poly):]]
    return max(zs) if zs else None
