"""Mesh accumulation (per material) and a minimal binary glTF (.glb) writer.

Geometry is built in the local metric frame (E, N, U) relative to a tile origin, flat-shaded.
Per vertex: position, normal, UV0 (surface metres), UV1 (element-local 0..1, e.g. a window opening),
UV2 (element size in metres), COLOR_0 (RGBA: linear tint + per-building variation in A).
"""
import json
import math
import struct

import numpy as np

# Material slots (names become UE material slot names; nz_buildings.py binds them).
MATERIALS = [
    "wall_weatherboard", "wall_brick", "wall_plaster", "wall_schist", "wall_cedar", "wall_board_batten",
    "wall_metal", "wall_concrete", "roof_corrugate", "roof_trimdek", "roof_tile", "roof_membrane",
    "trim_paint", "metal_trim", "glass", "door_garage", "door_entry", "foundation", "deck_timber",
    "sign", "appliance", "roof_underside", "frame_timber", "proxy",
]
MAT_INDEX = {m: i for i, m in enumerate(MATERIALS)}


def _norm(v):
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if l < 1e-12:
        return (0.0, 0.0, 1.0)
    return (v[0] / l, v[1] / l, v[2] / l)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def newell_normal(pts):
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0, z0 = pts[i]
        x1, y1, z1 = pts[(i + 1) % n]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return _norm((nx, ny, nz))


def triangulate_2d(pts):
    """Ear clipping for a simple polygon (list of (x, y)); returns index triples (CCW)."""
    n = len(pts)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    area = 0.0
    for i in range(n):
        area += pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1]
    idx = list(range(n)) if area > 0 else list(range(n))[::-1]

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= -1e-12 and cross(b, c, p) >= -1e-12 and cross(c, a, p) >= -1e-12

    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        m = len(idx)
        found = False
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if cross(a, b, c) <= 1e-12:
                continue
            ok = True
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if inside(pts[j], a, b, c):
                    ok = False
                    break
            if ok:
                tris.append((i0, i1, i2))
                idx.pop(k)
                found = True
                break
        if not found:
            # degenerate: fan the rest
            for k in range(1, len(idx) - 1):
                tris.append((idx[0], idx[k], idx[k + 1]))
            return tris
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


class MeshBuilder:
    def __init__(self, origin_e=0.0, origin_n=0.0):
        self.oe = origin_e
        self.on = origin_n
        self.groups = {}
        self.color = (1.0, 1.0, 1.0, 0.5)
        self.tris = 0

    def _g(self, mat):
        g = self.groups.get(mat)
        if g is None:
            g = {"p": [], "n": [], "uv0": [], "uv1": [], "uv2": [], "uv3": [], "c": []}
            self.groups[mat] = g
        return g

    # ------------------------------------------------------------------ primitives
    def poly(self, mat, pts, uv0=None, uv1=None, uv2=None, color=None, normal=None, uv3=None):
        """Planar convex/concave polygon given CCW as seen from its front side (3D points)."""
        n = len(pts)
        if n < 3:
            return
        nrm = normal or newell_normal(pts)
        if abs(nrm[0]) + abs(nrm[1]) + abs(nrm[2]) < 1e-9:
            return
        # 2D projection on the polygon plane for triangulation
        ax = (1.0, 0.0, 0.0) if abs(nrm[0]) < 0.9 else (0.0, 1.0, 0.0)
        t = _norm(_cross(ax, nrm))
        b = _cross(nrm, t)
        p2 = [(p[0] * t[0] + p[1] * t[1] + p[2] * t[2], p[0] * b[0] + p[1] * b[1] + p[2] * b[2]) for p in pts]
        tris = [(0, 1, 2)] if n == 3 else triangulate_2d(p2)
        if not tris:
            return
        g = self._g(mat)
        col = color or self.color
        for tri in tris:
            # keep the winding consistent with the normal
            a, bb, c = pts[tri[0]], pts[tri[1]], pts[tri[2]]
            fn = _cross(_sub(bb, a), _sub(c, a))
            order = tri if (fn[0] * nrm[0] + fn[1] * nrm[1] + fn[2] * nrm[2]) >= 0 else (tri[0], tri[2], tri[1])
            for k in order:
                p = pts[k]
                g["p"].append((p[0] - self.oe, p[1] - self.on, p[2]))
                g["n"].append(nrm)
                g["uv0"].append(uv0[k] if uv0 else (0.0, 0.0))
                g["uv1"].append(uv1[k] if uv1 else (0.0, 0.0))
                g["uv2"].append(uv2[k] if uv2 else (0.0, 0.0))
                g["uv3"].append(uv3[k] if uv3 else (0.0, 0.0))
                g["c"].append(col)
            self.tris += 1

    def quad(self, mat, a, b, c, d, uv0=None, uv1=None, uv2=None, color=None):
        self.poly(mat, [a, b, c, d], uv0, uv1, uv2, color)

    def wall_quad(self, mat, e0, n0, e1, n1, z0b, z1b, z0t, z1t, u0, u1, color=None, uv1=None, uv2=None, nrm=None):
        """Vertical quad over a segment (e0,n0)->(e1,n1), bottom/top heights per end; UV0 = (u metres, z)."""
        if (z0t - z0b) < 1e-4 and (z1t - z1b) < 1e-4:
            return
        pts = [(e0, n0, z0b), (e1, n1, z1b), (e1, n1, z1t), (e0, n0, z0t)]
        uv = [(u0, z0b), (u1, z1b), (u1, z1t), (u0, z0t)]
        if (z0t - z0b) < 1e-4:
            pts.pop(3)
            uv.pop(3)
        elif (z1t - z1b) < 1e-4:
            pts.pop(2)
            uv.pop(2)
        self.poly(mat, pts, uv, uv1, uv2, color, normal=nrm)

    def box(self, mat, center, ax_u, ax_v, ax_w, hu, hv, hw, color=None, uv_scale=1.0, skip_bottom=False, skip=()):
        """Oriented box; ax_* orthonormal (w = up-ish), h* half extents (m)."""
        cx, cy, cz = center

        def P(su, sv, sw):
            return (cx + ax_u[0] * su * hu + ax_v[0] * sv * hv + ax_w[0] * sw * hw,
                    cy + ax_u[1] * su * hu + ax_v[1] * sv * hv + ax_w[1] * sw * hw,
                    cz + ax_u[2] * su * hu + ax_v[2] * sv * hv + ax_w[2] * sw * hw)
        faces = {
            "+u": [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)],
            "-u": [(-1, 1, -1), (-1, -1, -1), (-1, -1, 1), (-1, 1, 1)],
            "+v": [(1, 1, -1), (-1, 1, -1), (-1, 1, 1), (1, 1, 1)],
            "-v": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)],
            "+w": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)],
            "-w": [(-1, 1, -1), (1, 1, -1), (1, -1, -1), (-1, -1, -1)],
        }
        dims = {"u": hu, "v": hv, "w": hw}
        for key, corners in faces.items():
            if key in skip or (skip_bottom and key == "-w"):
                continue
            pts = [P(*c) for c in corners]
            fc = (sum(q[0] for q in pts) / 4 - cx, sum(q[1] for q in pts) / 4 - cy, sum(q[2] for q in pts) / 4 - cz)
            fnrm = _norm(fc)
            # uv: the two in-plane axes
            axes = [a for a in "uvw" if a != key[1]]
            uv = []
            for c in corners:
                cd = dict(zip("uvw", c))
                uv.append((cd[axes[0]] * dims[axes[0]] * uv_scale, cd[axes[1]] * dims[axes[1]] * uv_scale))
            self.poly(mat, pts, uv, color=color, normal=fnrm)

    def prism(self, mat, path, profile, color=None, closed_path=False, caps=True, uv_scale=1.0):
        """Sweep a 2D profile [(s, t)] along a 3D polyline.  s = horizontal offset to the right of the path
        direction (in the horizontal plane), t = vertical offset.  Mitred joints."""
        m = len(path)
        if m < 2:
            return
        rings = []
        for i in range(m):
            if closed_path:
                pa, pb = path[i - 1], path[(i + 1) % m]
            else:
                pa = path[i - 1] if i > 0 else path[i]
                pb = path[i + 1] if i < m - 1 else path[i]
            p = path[i]
            if closed_path or (0 < i < m - 1):
                d0 = _norm((p[0] - pa[0], p[1] - pa[1], 0.0))
                d1 = _norm((pb[0] - p[0], pb[1] - p[1], 0.0))
                r0 = (d0[1], -d0[0])
                r1 = (d1[1], -d1[0])
                mr = _norm((r0[0] + r1[0], r0[1] + r1[1], 0.0))
                cosh = mr[0] * r0[0] + mr[1] * r0[1]
                sc = 1.0 / max(cosh, 0.3)
                right = (mr[0] * sc, mr[1] * sc)
            else:
                d = _norm((pb[0] - pa[0], pb[1] - pa[1], 0.0))
                right = (d[1], -d[0])
            ring = [(p[0] + right[0] * s, p[1] + right[1] * s, p[2] + t) for s, t in profile]
            rings.append(ring)
        k = len(profile)
        dist = [0.0]
        for i in range(1, m):
            dist.append(dist[-1] + math.dist(path[i][:2], path[i - 1][:2]))
        nseg = m if closed_path else m - 1
        cents = [(sum(q[0] for q in rg) / k, sum(q[1] for q in rg) / k, sum(q[2] for q in rg) / k) for rg in rings]
        for i in range(nseg):
            ra, rb = rings[i], rings[(i + 1) % m]
            ca, cb = cents[i], cents[(i + 1) % m]
            pd = _norm(_sub(cb, ca))
            cm = ((ca[0] + cb[0]) * 0.5, (ca[1] + cb[1]) * 0.5, (ca[2] + cb[2]) * 0.5)
            ua, ub = dist[i] * uv_scale, (dist[i] + math.dist(path[(i + 1) % m][:2], path[i][:2])) * uv_scale
            for j in range(k):
                j1 = (j + 1) % k
                quad = [ra[j], rb[j], rb[j1], ra[j1]]
                nrm = newell_normal(quad)
                qc = (sum(q[0] for q in quad) / 4 - cm[0], sum(q[1] for q in quad) / 4 - cm[1], sum(q[2] for q in quad) / 4 - cm[2])
                along = qc[0] * pd[0] + qc[1] * pd[1] + qc[2] * pd[2]
                out = (qc[0] - pd[0] * along, qc[1] - pd[1] * along, qc[2] - pd[2] * along)
                if nrm[0] * out[0] + nrm[1] * out[1] + nrm[2] * out[2] < 0:
                    nrm = (-nrm[0], -nrm[1], -nrm[2])
                self.poly(mat, quad, [(ua, j), (ub, j), (ub, j + 1), (ua, j + 1)], color=color, normal=nrm)
        if caps and not closed_path:
            d0 = _norm(_sub(cents[1], cents[0]))
            d1 = _norm(_sub(cents[-1], cents[-2]))
            self.poly(mat, list(rings[0]), color=color, normal=(-d0[0], -d0[1], -d0[2]))
            self.poly(mat, list(rings[-1]), color=color, normal=d1)

    def cylinder(self, mat, base, height, radius, sides=8, color=None, cap_top=True, axis=(0.0, 0.0, 1.0)):
        ax = _norm(axis)
        ref = (1.0, 0.0, 0.0) if abs(ax[0]) < 0.9 else (0.0, 1.0, 0.0)
        u = _norm(_cross(ax, ref))
        v = _cross(ax, u)
        ring0, ring1 = [], []
        for i in range(sides):
            a = 2 * math.pi * i / sides
            ca, sa = math.cos(a) * radius, math.sin(a) * radius
            off = (u[0] * ca + v[0] * sa, u[1] * ca + v[1] * sa, u[2] * ca + v[2] * sa)
            ring0.append((base[0] + off[0], base[1] + off[1], base[2] + off[2]))
            ring1.append((base[0] + off[0] + ax[0] * height, base[1] + off[1] + ax[1] * height, base[2] + off[2] + ax[2] * height))
        circ = 2 * math.pi * radius
        for i in range(sides):
            j = (i + 1) % sides
            am = 2 * math.pi * (i + 0.5) / sides
            out = (u[0] * math.cos(am) + v[0] * math.sin(am), u[1] * math.cos(am) + v[1] * math.sin(am), u[2] * math.cos(am) + v[2] * math.sin(am))
            self.poly(mat, [ring0[i], ring0[j], ring1[j], ring1[i]],
                      [(circ * i / sides, 0), (circ * (i + 1) / sides, 0), (circ * (i + 1) / sides, height), (circ * i / sides, height)], color=color, normal=out)
        if cap_top:
            self.poly(mat, ring1, color=color, normal=ax)

    # ------------------------------------------------------------------ output
    def flush(self):
        """Move the python lists into numpy chunks (keeps memory low on big tiles)."""
        if not hasattr(self, "chunks"):
            self.chunks = {}
        for mat, g in self.groups.items():
            if not g["p"]:
                continue
            ch = self.chunks.setdefault(mat, {k: [] for k in g})
            for k, v in g.items():
                ch[k].append(np.asarray(v, dtype=np.float32))
                g[k] = []

    def merge(self, other):
        for mat, g in other.groups.items():
            dst = self._g(mat)
            for k in dst:
                dst[k].extend(g[k])
        self.tris += other.tris

    def write_glb(self, path, name="tile"):
        return write_glb_multi(path, [(name, self)])

    def _primitives(self, add_view, accessors, mats, mat_index):
        """Append this builder's per-material primitives; returns the primitive list."""
        prims = []
        self.flush()
        for mat in MATERIALS:
            ch = getattr(self, "chunks", {}).get(mat)
            if not ch or not ch["p"]:
                continue
            g = {k: np.concatenate(v, axis=0) for k, v in ch.items()}
            P = np.array(g["p"], dtype=np.float32)
            P = np.column_stack([P[:, 0], P[:, 2], -P[:, 1]]).astype(np.float32)
            Nn = np.array(g["n"], dtype=np.float32)
            Nn = np.column_stack([Nn[:, 0], Nn[:, 2], -Nn[:, 1]]).astype(np.float32)
            U0 = np.array(g["uv0"], dtype=np.float32)
            U1 = np.array(g["uv1"], dtype=np.float32)
            U2 = np.array(g["uv2"], dtype=np.float32)
            U3 = np.array(g["uv3"], dtype=np.float32)
            Cc = np.clip(np.array(g["c"], dtype=np.float32), 0.0, 1.0)
            # glTF and UE both put the texture origin top-left (no flip on import): v = -z keeps images upright;
            # UV1 (0..1, 1 = top) -> 1 - v.  UV2 (sizes) and UV3 (parameters) untouched.
            U0[:, 1] *= -1.0
            U1[:, 1] = 1.0 - U1[:, 1]
            # weld identical vertices (flat shading still shares them within each face): ~40% smaller files
            allv = np.ascontiguousarray(np.column_stack([P, Nn, U0, U1, U2, U3, Cc]).astype(np.float32))
            _, first, inverse = np.unique(allv.view(np.dtype((np.void, allv.dtype.itemsize * allv.shape[1]))).ravel(),
                                          return_index=True, return_inverse=True)
            P, Nn, U0, U1, U2, U3, Cc = P[first], Nn[first], U0[first], U1[first], U2[first], U3[first], Cc[first]
            tri_idx = inverse.astype(np.uint32).ravel()
            nv = len(P)
            attrs = {}
            for key, arr, typ in (("POSITION", P, "VEC3"), ("NORMAL", Nn, "VEC3"), ("TEXCOORD_0", U0, "VEC2"),
                                  ("TEXCOORD_1", U1, "VEC2"), ("TEXCOORD_2", U2, "VEC2"), ("TEXCOORD_3", U3, "VEC2"), ("COLOR_0", Cc, "VEC4")):
                vi = add_view(np.ascontiguousarray(arr), 34962)
                acc = {"bufferView": vi, "componentType": 5126, "count": nv, "type": typ}
                if key == "POSITION":
                    acc["min"] = P.min(axis=0).tolist()
                    acc["max"] = P.max(axis=0).tolist()
                accessors.append(acc)
                attrs[key] = len(accessors) - 1
            vi = add_view(tri_idx, 34963)
            accessors.append({"bufferView": vi, "componentType": 5125, "count": int(len(tri_idx)), "type": "SCALAR"})
            if mat not in mat_index:
                mats.append({"name": mat, "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.7}})
                mat_index[mat] = len(mats) - 1
            prims.append({"attributes": attrs, "indices": len(accessors) - 1, "material": mat_index[mat]})
        return prims


def write_glb_multi(path, named_builders):
    """One .glb holding several meshes (one node each, identity transforms; each builder already holds positions
    relative to its own origin).  Unreal's Interchange import makes one StaticMesh per glTF mesh."""
    bufs = []
    accessors = []
    views = []
    mats = []
    mat_index = {}
    meshes = []
    nodes = []
    state = {"offset": 0}

    def add_view(arr, target=None):
        data = arr.tobytes()
        pad = (-len(data)) % 4
        bufs.append(data + b"\x00" * pad)
        v = {"buffer": 0, "byteOffset": state["offset"], "byteLength": len(data)}
        if target:
            v["target"] = target
        views.append(v)
        state["offset"] += len(data) + pad
        return len(views) - 1

    for name, mb in named_builders:
        prims = mb._primitives(add_view, accessors, mats, mat_index)
        if not prims:
            continue
        meshes.append({"name": name, "primitives": prims})
        nodes.append({"name": name, "mesh": len(meshes) - 1})
    if not meshes:
        return False
    gltf = {
        "asset": {"version": "2.0", "generator": "nz-drive nzbld"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": mats,
        "buffers": [{"byteLength": state["offset"]}],
        "bufferViews": views,
        "accessors": accessors,
    }
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binb = b"".join(bufs)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(binb)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack("<II", len(binb), 0x004E4942))
        f.write(binb)
    return True
