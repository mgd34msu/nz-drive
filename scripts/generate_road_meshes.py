#!/usr/bin/env python3
"""Road-surface meshes owned by the roads agent (moved out of generate_nz_civil_assets.py when structures were
handed to the civil-structures agent):
  SM_NZRoad55_S<seal half cm>   carriageway deck variants (3% crown, edge lip, shoulder, buried skirt; V = lateral)
  SM_NZKerb55_<L|R>_B<berm>_F<path>  kerb and channel + berm + footpath strips (V = outward metres / 10)
  SM_NZApron55                   junction apron disc
Writes OBJ files to data/assets/aaa_generated/meshes.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from generate_nz_civil_assets import OUT_MESH, write_obj  # read-only use of the shared OBJ writer

ROAD55_SEAL_HALF_CM = (260, 300, 340, 380, 420, 460, 500, 560)
ROAD55_SHOULDER_CM = 180.0    # max unsealed shoulder modelled beyond the seal edge
ROAD55_SKIRT_CM = 80.0        # buried skirt beyond the shoulder
KERB55_BERMS_CM = (0, 90, 180)
KERB55_PATHS_CM = (0, 150, 180, 240)


def _profile_normals(prof):
    """prof = [(y, z), ...] ordered by y. Returns smooth (ny, nz) per point from neighbour slopes."""
    out = []
    n = len(prof)
    for i in range(n):
        a = prof[max(0, i - 1)]
        b = prof[min(n - 1, i + 1)]
        dy, dz = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dy, dz) or 1.0
        # normal of the (y, z) tangent rotated +90 deg -> (-dz, dy); matches the face winding used in _extrude
        out.append((-dz / l, dy / l))
    return out



def _extrude(verts, uvs, norms, faces, prof, vfun, x_steps=4, hard=False):
    """Extrude a lateral (y, z) profile along X (-50..50 cm, U 0..1).
    vfun(y) -> V coordinate (UE V after import; OBJ stores 1-V). hard=True splits every edge."""
    segs = [prof] if not hard else [[prof[i], prof[i + 1]] for i in range(len(prof) - 1)]
    for sp in segs:
        nrm = _profile_normals(sp)
        base = len(verts) + 1
        n_p = len(sp)
        for ix in range(x_steps + 1):
            u = ix / float(x_steps)
            x = -50.0 + 100.0 * u
            for (y, z), (ny, nz) in zip(sp, nrm):
                verts.append((x, y, z))
                uvs.append((u, 1.0 - vfun(y)))
                norms.append((0.0, ny, nz))
        for ix in range(x_steps):
            for ip in range(n_p - 1):
                i00 = base + ix * n_p + ip
                i10 = base + (ix + 1) * n_p + ip
                i01 = base + ix * n_p + (ip + 1)
                i11 = base + (ix + 1) * n_p + (ip + 1)
                # winding: profile ordered by increasing OBJ y; keep the same convention as the v54 decks
                faces.append((i00, i10, i11))
                faces.append((i00, i11, i01))



def generate_road55_decks():
    """Rural/urban carriageway deck: 3% crowned seal, 3 cm edge lip, 10% gravel shoulder falling to terrain level,
    buried skirt. Seal edge, shoulder width, grass encroachment and the irregular outer boundary are all drawn and
    masked by M_NZ_RoadSurface from V, so the geometric shoulder is a support surface only."""
    for h in ROAD55_SEAL_HALF_CM:
        H = float(h)
        ymax = H + ROAD55_SHOULDER_CM + ROAD55_SKIRT_CM
        z_edge = 2.0 - 0.03 * H
        half = []
        ys = sorted(set([0.0] + [float(v) for v in range(40, int(H), 40)] + [H]))
        for y in ys:
            half.append((y, 2.0 - 0.03 * y))
        half.append((H + 3.0, z_edge - 3.0))
        for k in range(1, 7):
            yy = H + 3.0 + (ROAD55_SHOULDER_CM - 3.0) * k / 6.0
            half.append((yy, z_edge - 3.0 - 0.10 * (yy - H - 3.0)))
        half.append((ymax, half[-1][1] - 60.0))
        prof = [(-y, z) for (y, z) in reversed(half[1:])] + half
        verts, uvs, norms, faces = [], [], [], []
        _extrude(verts, uvs, norms, faces, prof, lambda y: 0.5 + y / (2.0 * ymax), x_steps=4)
        write_obj(os.path.join(OUT_MESH, f"SM_NZRoad55_S{h}.obj"), verts, uvs, norms, [("Mat_RoadSurface", faces)])



def generate_kerb55_strips():
    """NZ kerb and channel + optional grass berm + concrete footpath + grassed back batter, one mesh per side.
    Origin = seal edge at road surface level; +y_obj = outward for the 'L' variant, -y_obj outward for 'R'.
    V (after import) = outward distance in metres / 10, so the shader knows where joints and edges fall.
    Slots: Mat_Kerb (cast kerb + channel), Mat_Footpath (broom-finished concrete), Mat_Berm (mown grass)."""
    for side in ("L", "R"):
        sgn = 1.0 if side == "L" else -1.0
        for b in KERB55_BERMS_CM:
            for f in KERB55_PATHS_CM:
                verts, uvs, norms = [], [], []
                kerb, path, berm = [], [], []
                # outward coordinate w (cm) -> y_obj = sgn*w. UE mirrors Y on import so 'L' ends up on +Y_obj side;
                # the road actor picks L/R by testing which side faces away from the road.
                vf = (lambda y, s=sgn: max(0.0, min(1.0, (s * y) / 1000.0)))
                def P(points):
                    pts = [(sgn * w, z) for (w, z) in points]
                    if sgn < 0:
                        pts = list(reversed(pts))
                    return pts
                _extrude(verts, uvs, norms, kerb, P([(0.0, 0.0), (14.0, -2.6), (28.0, -0.5)]), vf, x_steps=4)
                _extrude(verts, uvs, norms, kerb, P([(28.0, -0.5), (31.0, 13.5), (33.0, 15.0), (45.0, 15.5)]), vf, x_steps=4, hard=True)
                w = 45.0
                if b > 0:
                    _extrude(verts, uvs, norms, berm, P([(w, 15.5), (w + 4.0, 12.0), (w + b - 4.0, 12.5), (w + b, 14.5)]), vf, x_steps=4)
                    w += b
                if f > 0:
                    zf = 15.5 if b == 0 else 14.5
                    _extrude(verts, uvs, norms, path, P([(w, zf), (w + f, zf + 0.02 * f)]), vf, x_steps=4)
                    w += f
                    ztop = zf + 0.02 * f
                else:
                    ztop = 15.5 if b == 0 else 14.5
                _extrude(verts, uvs, norms, berm, P([(w, ztop), (w + 25.0, ztop - 8.0), (w + 90.0, ztop - 55.0)]), vf, x_steps=4)
                write_obj(os.path.join(OUT_MESH, f"SM_NZKerb55_{side}_B{b}_F{f}.obj"), verts, uvs, norms,
                          [("Mat_Kerb", kerb), ("Mat_Footpath", path), ("Mat_Berm", berm)])



def generate_apron55():
    """Junction apron disc (radius 100 units, scaled to the junction radius) whose cone matches the 3% crossfall
    of the v55 decks at a typical 3.6 m apron radius, so it sits flush with every approach. UV = radial (0.5 centre)."""
    verts, uvs, norms, faces = [], [], [], []
    rings = [(45.0, -3.4), (82.0, -7.4), (100.0, -9.3), (114.0, -60.0)]
    n_seg = 40
    verts.append((0.0, 0.0, 1.5))
    uvs.append((0.5, 0.5))
    norms.append((0.0, 0.0, 1.0))
    for rad, z in rings:
        for s in range(n_seg):
            a = (s / float(n_seg)) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            verts.append((ca * rad, sa * rad, z))
            uvs.append((0.5 + ca * rad / 200.0, 0.5 + sa * rad / 200.0))
            nr = 0.03 if rad <= 100.0 else 0.7
            l = math.hypot(nr, 1.0)
            norms.append((ca * nr / l, sa * nr / l, 1.0 / l))
    for s in range(n_seg):
        faces.append((1, 2 + s, 2 + (s + 1) % n_seg))
    for ri in range(len(rings) - 1):
        b0 = 2 + ri * n_seg
        b1 = 2 + (ri + 1) * n_seg
        for s in range(n_seg):
            sn = (s + 1) % n_seg
            faces.append((b0 + s, b1 + s, b1 + sn))
            faces.append((b0 + s, b1 + sn, b0 + sn))
    write_obj(os.path.join(OUT_MESH, "SM_NZApron55.obj"), verts, uvs, norms, [("Mat_RoadSurface", faces)])




if __name__ == "__main__":
    generate_apron55()
    generate_road55_decks()
    generate_kerb55_strips()
    print("[NZRoadMeshes] road decks, kerb/footpath strips and apron written.")
