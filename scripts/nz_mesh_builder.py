"""Tiny OBJ mesh builder for NZ-Drive civil assets.

Geometry is authored in Unreal coordinates (cm, X forward, Y right, Z up). The writer converts to the OBJ convention
that the project's import path expects (UE Y = -OBJ Y, OBJ v = 1 - UE V) and orients every triangle from the
outward normal given when it was added, so winding can never come out inside-out.
"""
import math
import os


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    l = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / l, a[1] / l, a[2] / l)


class Mesh:
    def __init__(self):
        self.v, self.vt, self.vn = [], [], []
        self.groups = {}
        self.order = []

    def _vert(self, p, uv, n):
        # UE -> OBJ
        self.v.append((p[0], -p[1], p[2]))
        self.vt.append((uv[0], 1.0 - uv[1]))
        self.vn.append((n[0], -n[1], n[2]))
        return len(self.v)

    def tri(self, mat, p, uvs, ns, outward=None):
        """p: 3 UE points; ns: 3 normals (UE); outward: face normal used to fix winding (defaults to mean of ns)."""
        if outward is None:
            outward = _norm((ns[0][0] + ns[1][0] + ns[2][0], ns[0][1] + ns[1][1] + ns[2][1], ns[0][2] + ns[1][2] + ns[2][2]))
        ids = [self._vert(p[i], uvs[i], ns[i]) for i in range(3)]
        po = [self.v[i - 1] for i in ids]
        fn = _cross(_sub(po[1], po[0]), _sub(po[2], po[0]))
        ow = (outward[0], -outward[1], outward[2])
        if _dot(fn, ow) < 0:
            ids = [ids[0], ids[2], ids[1]]
        if mat not in self.groups:
            self.groups[mat] = []
            self.order.append(mat)
        self.groups[mat].append(tuple(ids))

    def quad(self, mat, p0, p1, p2, p3, n=None, uv=((0, 1), (1, 1), (1, 0), (0, 0)), ns=None):
        if n is None:
            n = _norm(_cross(_sub(p1, p0), _sub(p3, p0)))
        nn = ns or (n, n, n, n)
        self.tri(mat, (p0, p1, p2), (uv[0], uv[1], uv[2]), (nn[0], nn[1], nn[2]), n)
        self.tri(mat, (p0, p2, p3), (uv[0], uv[2], uv[3]), (nn[0], nn[2], nn[3]), n)

    def box(self, mat, c, s, uv_scale=100.0):
        """Axis-aligned box centred c, size s (cm). UVs in world-ish metres."""
        hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
        cx, cy, cz = c
        P = lambda x, y, z: (cx + x, cy + y, cz + z)
        k = 1.0 / uv_scale
        faces = [
            ((1, 0, 0), [P(hx, -hy, -hz), P(hx, hy, -hz), P(hx, hy, hz), P(hx, -hy, hz)], (s[1], s[2])),
            ((-1, 0, 0), [P(-hx, hy, -hz), P(-hx, -hy, -hz), P(-hx, -hy, hz), P(-hx, hy, hz)], (s[1], s[2])),
            ((0, 1, 0), [P(hx, hy, -hz), P(-hx, hy, -hz), P(-hx, hy, hz), P(hx, hy, hz)], (s[0], s[2])),
            ((0, -1, 0), [P(-hx, -hy, -hz), P(hx, -hy, -hz), P(hx, -hy, hz), P(-hx, -hy, hz)], (s[0], s[2])),
            ((0, 0, 1), [P(-hx, -hy, hz), P(hx, -hy, hz), P(hx, hy, hz), P(-hx, hy, hz)], (s[0], s[1])),
            ((0, 0, -1), [P(-hx, hy, -hz), P(hx, hy, -hz), P(hx, -hy, -hz), P(-hx, -hy, -hz)], (s[0], s[1])),
        ]
        for n, pts, (a, b) in faces:
            self.quad(mat, *pts, n=n, uv=((0, b * k), (a * k, b * k), (a * k, 0), (0, 0)))

    def oriented_box(self, mat, origin, ax, ay, az, sx, sy, sz):
        """Box with corner frame: centre origin, unit axes ax/ay/az, full sizes."""
        def P(i, j, k):
            return tuple(origin[t] + ax[t] * i * sx / 2 + ay[t] * j * sy / 2 + az[t] * k * sz / 2 for t in range(3))
        for (n, pts, (a, b)) in (
            (ax, [P(1, -1, -1), P(1, 1, -1), P(1, 1, 1), P(1, -1, 1)], (sy, sz)),
            (tuple(-x for x in ax), [P(-1, 1, -1), P(-1, -1, -1), P(-1, -1, 1), P(-1, 1, 1)], (sy, sz)),
            (ay, [P(1, 1, -1), P(-1, 1, -1), P(-1, 1, 1), P(1, 1, 1)], (sx, sz)),
            (tuple(-x for x in ay), [P(-1, -1, -1), P(1, -1, -1), P(1, -1, 1), P(-1, -1, 1)], (sx, sz)),
            (az, [P(-1, -1, 1), P(1, -1, 1), P(1, 1, 1), P(-1, 1, 1)], (sx, sy)),
            (tuple(-x for x in az), [P(-1, 1, -1), P(1, 1, -1), P(1, -1, -1), P(-1, -1, -1)], (sx, sy))):
            self.quad(mat, *pts, n=n, uv=((0, b / 100), (a / 100, b / 100), (a / 100, 0), (0, 0)))

    def tube(self, mat, a, b, r0, r1=None, sides=10, caps=True, flat=False, phase=0.0):
        """Prism/cylinder from a to b. flat=True gives faceted (octagonal pole) normals."""
        r1 = r0 if r1 is None else r1
        d = _sub(b, a)
        L = math.sqrt(_dot(d, d)) or 1.0
        ax = (d[0] / L, d[1] / L, d[2] / L)
        up = (0, 0, 1) if abs(ax[2]) < 0.9 else (1, 0, 0)
        u = _norm(_cross(ax, up))
        v = _cross(u, ax)
        ring = []
        for i in range(sides + 1):
            t = 2 * math.pi * i / sides + phase
            ring.append((math.cos(t), math.sin(t)))
        slope = (r0 - r1) / L
        for i in range(sides):
            c0, s0 = ring[i]
            c1, s1 = ring[i + 1]
            n0 = _norm(tuple(u[k] * c0 + v[k] * s0 + ax[k] * slope for k in range(3)))
            n1 = _norm(tuple(u[k] * c1 + v[k] * s1 + ax[k] * slope for k in range(3)))
            if flat:
                cm, sm = math.cos(2 * math.pi * (i + 0.5) / sides + phase), math.sin(2 * math.pi * (i + 0.5) / sides + phase)
                n0 = n1 = _norm(tuple(u[k] * cm + v[k] * sm for k in range(3)))
            p00 = tuple(a[k] + (u[k] * c0 + v[k] * s0) * r0 for k in range(3))
            p01 = tuple(a[k] + (u[k] * c1 + v[k] * s1) * r0 for k in range(3))
            p10 = tuple(b[k] + (u[k] * c0 + v[k] * s0) * r1 for k in range(3))
            p11 = tuple(b[k] + (u[k] * c1 + v[k] * s1) * r1 for k in range(3))
            U0, U1 = i / sides, (i + 1) / sides
            self.quad(mat, p00, p01, p11, p10, n=_norm(tuple(n0[k] + n1[k] for k in range(3))),
                      uv=((U0, L / 100), (U1, L / 100), (U1, 0), (U0, 0)), ns=(n0, n1, n1, n0))
        if caps:
            for (p, r, sgn) in ((a, r0, -1), (b, r1, 1)):
                n = tuple(ax[k] * sgn for k in range(3))
                for i in range(sides):
                    c0, s0 = ring[i]
                    c1, s1 = ring[i + 1]
                    q0 = tuple(p[k] + (u[k] * c0 + v[k] * s0) * r for k in range(3))
                    q1 = tuple(p[k] + (u[k] * c1 + v[k] * s1) * r for k in range(3))
                    self.tri(mat, (p, q0, q1), ((0.5, 0.5), (0.5 + c0 / 2, 0.5 + s0 / 2), (0.5 + c1 / 2, 0.5 + s1 / 2)), (n, n, n), n)

    def polyline_tube(self, mat, pts, r, sides=6):
        for i in range(len(pts) - 1):
            self.tube(mat, pts[i], pts[i + 1], r, r, sides, caps=False)

    def extrude_x(self, mat, prof, x0, x1, closed=False, uv_k=0.01):
        """Extrude a (y, z) profile along X from x0 to x1; outward normals computed from the profile winding
        (profile listed so that the outside is on the left when walking the profile in +y/+z order... we derive
        normals per edge as the edge's perpendicular pointing away from the profile centroid)."""
        cy = sum(p[0] for p in prof) / len(prof)
        cz = sum(p[1] for p in prof) / len(prof)
        n = len(prof)
        segs = n if closed else n - 1
        acc = 0.0
        for i in range(segs):
            a, b = prof[i], prof[(i + 1) % n]
            dy, dz = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dy, dz) or 1.0
            nrm = (0.0, -dz / L, dy / L)
            mid = ((a[0] + b[0]) / 2 - cy, (a[1] + b[1]) / 2 - cz)
            if nrm[1] * mid[0] + nrm[2] * mid[1] < 0:
                nrm = (0.0, -nrm[1], -nrm[2])
            p00, p01 = (x0, a[0], a[1]), (x0, b[0], b[1])
            p10, p11 = (x1, a[0], a[1]), (x1, b[0], b[1])
            self.quad(mat, p00, p10, p11, p01, n=nrm, uv=((0, acc * uv_k), ((x1 - x0) * uv_k, acc * uv_k), ((x1 - x0) * uv_k, (acc + L) * uv_k), (0, (acc + L) * uv_k)))
            acc += L

    def write(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("# NZ-Drive civil asset (generated)\n")
            for p in self.v:
                f.write(f"v {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}\n")
            for t in self.vt:
                f.write(f"vt {t[0]:.5f} {t[1]:.5f}\n")
            for n in self.vn:
                f.write(f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}\n")
            for m in self.order:
                f.write(f"usemtl {m}\n")
                for a, b, c in self.groups[m]:
                    f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")
        return sum(len(g) for g in self.groups.values())
