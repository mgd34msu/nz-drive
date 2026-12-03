"""Blender entry: build one house archetype from a spec module, add a simple lot and street, render matched views.

  NZ_LOCK_CLASS=light scripts/ue_lock.sh data/tools/blender-4.5.9-linux-x64/blender -b --factory-startup -noaudio \
      -P scripts/nzarch/run_arch.py -- <spec_name> [view ...]

Spec module: scripts/nzarch/specs/<spec_name>.py with SPEC (house spec, see house.py), LOT (context: lawn, drive,
path, street) and VIEWS [dict(name, cam={R, C, f, w, h, cx, cy} | pos/look/lens, sun=[elev, azim], width, samples)].
Outputs: data/work/buildings/arch/<spec_name>/<view>.png, <spec_name>.blend
"""
import importlib
import json
import math
import os
import sys
import time

HERE = "/home/buzzkill/Projects/nz-drive/scripts/nzarch"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "specs"))
import bpy  # noqa: E402
import bk  # noqa: E402
import house  # noqa: E402

OUT = "/home/buzzkill/Projects/nz-drive/data/work/buildings/arch"


def lot(L):
    mb = bk.MB()
    bk.material("kerb", base=bk.srgb((168, 166, 160)), rough=0.8, vary=0.1, vary_scale=0.5, ao_grime=0.3)
    _MAT_LAWN = bk._MATS.pop("lawn", None)
    bk.material("lawn", tex="grass", tint=tuple(L.get("lawn_tint", (0.62, 0.95, 0.42))), rough=0.95)
    bk.material("footpath", base=bk.srgb((150, 148, 142)), rough=0.85, vary=0.12, vary_scale=0.4, ao_grime=0.2)
    bk.material("road", tex="asphalt", rough=0.85, tint=(0.95, 0.95, 0.95))
    bk.material("hedge", base=bk.srgb((44, 62, 30)), rough=0.9, vary=0.25, vary_scale=3.0, ao_grime=0.4)
    bk.material("fence", base=bk.srgb(L.get("fence_rgb", (226, 224, 216))), rough=0.6)
    gx0, gy0, gx1, gy1 = L.get("ground", (-60, -40, 60, 60))
    s = L.get("street")
    yb = s["y"] if s else gy0
    mb.poly([(gx0, yb, 0), (gx1, yb, 0), (gx1, gy1, 0), (gx0, gy1, 0)], "lawn")
    if L.get("beds"):
        bk.material("bark", base=bk.srgb((62, 48, 38)), rough=0.95, vary=0.3, vary_scale=6.0, ao_grime=0.3)
    for poly in L.get("beds", []):
        mb.prism(poly, -0.1, 0.04, "bark")
    for poly, z in L.get("concrete", []):
        mb.prism(poly, -0.1, z, "concrete")
    if s:
        # street runs along x: boundary yb, footpath, grass berm, kerb and channel, road, far side
        yf = yb - s.get("footpath", 1.5)
        yk = yf - s.get("berm", 1.5)
        yr = yk - s.get("road", 9.0)
        mb.prism([(gx0, yf), (gx1, yf), (gx1, yb), (gx0, yb)], -0.1, 0.03, "footpath")
        mb.poly([(gx0, yk, 0), (gx1, yk, 0), (gx1, yf, 0), (gx0, yf, 0)], "lawn")
        mb.prism([(gx0, yk - 0.15), (gx1, yk - 0.15), (gx1, yk), (gx0, yk)], -0.2, 0.0, "kerb")
        mb.prism([(gx0, yk - 0.45), (gx1, yk - 0.45), (gx1, yk - 0.15), (gx0, yk - 0.15)], -0.3, -0.13, "kerb")
        mb.prism([(gx0, yr), (gx1, yr), (gx1, yk - 0.45), (gx0, yk - 0.45)], -0.3, -0.13, "road")
        mb.prism([(gx0, yr - 0.6), (gx1, yr - 0.6), (gx1, yr), (gx0, yr)], -0.3, 0.0, "kerb")
        mb.poly([(gx0, gy0, 0), (gx1, gy0, 0), (gx1, yr - 0.6, 0), (gx0, yr - 0.6, 0)], "lawn")
    if L.get("opposite"):
        # the far side of the street, so glass and paint have something to reflect: house blocks and tree masses
        import random
        rnd = random.Random(3)
        bk.material("opp_wall", base=bk.srgb((180, 172, 160)), rough=0.8)
        bk.material("opp_roof", base=bk.srgb((70, 60, 58)), rough=0.6)
        bk.material("opp_tree", base=bk.srgb((50, 66, 34)), rough=0.95, vary=0.3, vary_scale=2.0)
        yo = (s["y"] - s.get("footpath", 1.5) - s.get("berm", 1.5) - s.get("road", 9.0) - 8.0) if s else -20
        x = gx0
        while x < gx1:
            w = rnd.uniform(9, 15)
            d = rnd.uniform(7, 10)
            h = rnd.uniform(2.6, 3.2)
            mb.prism([(x, yo - d), (x + w, yo - d), (x + w, yo), (x, yo)], 0.0, h, "opp_wall")
            mb.poly([(x - 0.5, yo + 0.5, h), (x + w + 0.5, yo + 0.5, h), (x + w / 2, yo - d / 2, h + 1.6)], "opp_roof")
            mb.poly([(x + w + 0.5, yo + 0.5, h), (x + w + 0.5, yo - d - 0.5, h), (x + w / 2, yo - d / 2, h + 1.6)], "opp_roof")
            mb.poly([(x - 0.5, yo - d - 0.5, h), (x - 0.5, yo + 0.5, h), (x + w / 2, yo - d / 2, h + 1.6)], "opp_roof")
            tx = x + w + rnd.uniform(1, 4)
            r = rnd.uniform(2, 4)
            mb.box((tx, yo - 2, r + 0.5), (r * 1.6, r * 1.6, 2 * r), "opp_tree", rnd.uniform(0, 1.5))
            x += w + rnd.uniform(5, 9)
    for (tx, ty, r, h) in L.get("trees", []):
        # garden trees / hedges as lumpy masses (context only, not part of the archetype)
        bk.material("tree", base=bk.srgb((46, 64, 32)), rough=0.95, vary=0.35, vary_scale=4.0, ao_grime=0.5)
        import bmesh
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1.0)
        import random as _r
        rr = _r.Random(int(tx * 7 + ty * 13))
        V = [(tx + v.co.x * r * rr.uniform(0.85, 1.15), ty + v.co.y * r * rr.uniform(0.85, 1.15),
              h / 2 + v.co.z * h / 2 * rr.uniform(0.9, 1.1)) for v in bm.verts]
        F = [[v.index for v in f.verts] for f in bm.faces]
        bm.free()
        mb.mesh(V, F, "tree")
    if L.get("fences"):
        bk.material("paling", base=bk.srgb(L.get("fence_rgb", (150, 128, 104))), tex="planks", tile=2.0,
                    tint=(0.95, 0.9, 0.85), rough=0.85, ao_grime=0.3, base_grime=0.3, grime_h=0.4)
    for f in L.get("fences", []):
        _paling_fence(mb, f["pts"], f.get("h", 1.8))
    if L.get("hedges"):
        bk.material("hedge", base=bk.srgb(L.get("hedge_rgb", (72, 94, 46))), rough=0.9, vary=0.35, vary_scale=9.0,
                    ao_grime=0.6, tex="grass", tile=0.8, tint=(0.95, 1.15, 0.7), nstr=3.0)
    for hd in L.get("hedges", []):
        _hedge(mb, hd["pts"], hd.get("h", 2.0), hd.get("d", 1.0))
    for b in L.get("boxes", []):
        mb.box(b["c"], b["s"], b["mat"], math.radians(b.get("rot", 0.0)))
    return mb


def _paling_fence(mb, pts, h):
    """Timber paling boundary fence: 100 mm posts every 2.4 m, two rails, 150 mm palings with 10 mm gaps."""
    import math as m
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        e = bk.Edge((x0, y0), (x1, y1))
        k = max(1, int(e.L / 2.4))
        for i in range(k + 1):
            e.box(mb, i * e.L / k - 0.05, i * e.L / k + 0.05, -0.1, h + 0.05, -0.05, 0.05, "paling")
        for zr in (0.35, h - 0.3):
            e.box(mb, 0.0, e.L, zr - 0.05, zr + 0.05, 0.05, 0.1, "paling")
        n = int(e.L / 0.16)
        for i in range(n):
            u = i * e.L / n
            e.box(mb, u, u + 0.15, 0.05, h - 0.02 * (i % 3), 0.1, 0.12, "paling")


def _hedge(mb, pts, h, d):
    """Clipped hedge: a closed slab whose faces are sampled every 0.12 m and pushed in and out by 3D noise
    (clipped but irregular surface), on a dark leafy material with fine colour and bump variation."""
    from mathutils import Vector, noise
    st = 0.12
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        e = bk.Edge((x0, y0), (x1, y1))
        nu = max(2, int(e.L / st))
        nz = max(2, int(h / st))
        nd = max(2, int(d / st))

        def P(u, z, o):
            base = Vector(e.P(u, z, o))
            q = base * 1.7
            amp = 0.10 * noise.noise(q) + 0.05 * noise.noise(q * 3.1)
            # bulge outward from the slab's centre line, less at the base
            c = Vector(e.P(min(max(u, 0.0), e.L), min(z, h * 0.6), 0.0))
            dirv = (base - c)
            if dirv.length > 1e-6:
                dirv.normalize()
            return tuple(base + dirv * amp * min(1.0, z / 0.4 + 0.2))
        faces = []
        # sides (o = -d/2 and +d/2), top, ends
        for side in (-1, 1):
            o = side * d / 2
            G = [[P(e.L * i / nu, h * j / nz, o) for j in range(nz + 1)] for i in range(nu + 1)]
            for i in range(nu):
                for j in range(nz):
                    q = [G[i][j], G[i + 1][j], G[i + 1][j + 1], G[i][j + 1]]
                    faces.append(q if side > 0 else q[::-1])
        T = [[P(e.L * i / nu, h, -d / 2 + d * k / nd) for k in range(nd + 1)] for i in range(nu + 1)]
        for i in range(nu):
            for k in range(nd):
                faces.append([T[i][k], T[i + 1][k], T[i + 1][k + 1], T[i][k + 1]])
        for u in (0.0, e.L):
            E = [[P(u, h * j / nz, -d / 2 + d * k / nd) for k in range(nd + 1)] for j in range(nz + 1)]
            for j in range(nz):
                for k in range(nd):
                    faces.append([E[j][k], E[j + 1][k], E[j + 1][k + 1], E[j][k + 1]])
        for f in faces:
            mb.poly(f, "hedge")


def import_plants(L):
    """Poly Haven plant models (CC0) for review context: [(name, x, y, scale, rot_deg)]."""
    import math as m
    for (name, x, y, sc, rot) in L.get("plants", []):
        path = f"/home/buzzkill/Projects/nz-drive/data/assets/foliage/{name}/{name}_1k.gltf"
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=path)
        new = [o for o in bpy.data.objects if o not in before]
        for o in new:
            if o.parent is None:
                o.location = (x, y, 0.0)
                o.scale = (sc, sc, sc)
                o.rotation_euler = (o.rotation_euler[0], o.rotation_euler[1], m.radians(rot))


def view_camera(v):
    if "cam" in v:
        c = v["cam"]
        return bk.camera_matrix(c["R"], c["C"], c["f"], c["w"], c["h"], cx=c.get("cx"), cy=c.get("cy"))
    return bk.camera(v["pos"], v["look"], v.get("lens", 28.0), shift=tuple(v.get("shift", (0.0, 0.0))))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    name = argv[0]
    want = set(argv[1:])
    mod = importlib.import_module(name)
    t0 = time.time()
    bk.reset()
    mb, roof, meta = house.build(mod.SPEC)
    col = bpy.data.collections.new("house")
    bpy.context.scene.collection.children.link(col)
    objs = mb.to_objects(name, col)
    nf = sum(len(o.data.polygons) for o in objs)
    ctx = lot(getattr(mod, "LOT", {}))
    cc = bpy.data.collections.new("lot")
    bpy.context.scene.collection.children.link(cc)
    ctx.to_objects("lot", cc)
    import_plants(getattr(mod, "LOT", {}))
    od = os.path.join(OUT, name)
    os.makedirs(od, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(od, f"{name}.blend"))
    stats = dict(name=name, faces=nf, build_s=round(time.time() - t0, 1), renders={})
    for v in mod.VIEWS:
        if want and v["name"] not in want:
            continue
        for ob in list(bpy.data.objects):
            if ob.type in ("CAMERA", "LIGHT"):
                bpy.data.objects.remove(ob)
        w = v.get("width", 1280)
        aspect = v.get("aspect", v["cam"]["w"] / v["cam"]["h"] if "cam" in v else 1.5)
        bk.setup_render(w, int(round(w / aspect)), v.get("samples", 64), exposure=v.get("exposure", -0.2))
        sun = v.get("sun", [40.0, 330.0])
        if v.get("hdri"):
            hd = v["hdri"]
            bk.sky_hdri(hd["name"], hd.get("rot", 0.0), hd.get("strength", 1.0), sun=hd.get("sun"),
                        sun_strength=hd.get("sun_strength", 4.5), sun_lamp=hd.get("sun_lamp", False),
                        overcast_bg=hd.get("overcast_bg", False), cam_strength=hd.get("cam_strength", 0.3))
        else:
            bk.sky(sun[0], sun[1], strength=v.get("sky_strength", 1.0), sun_strength=v.get("sun_strength", 4.5),
                   overcast=v.get("overcast", False))
        view_camera(v)
        t1 = time.time()
        bk.render(os.path.join(od, f"{v['name']}.png"))
        stats["renders"][v["name"]] = round(time.time() - t1, 1)
    with open(os.path.join(od, "stats.json"), "w") as f:
        json.dump(stats, f, indent=1)
    print("[nzarch]", json.dumps(stats), flush=True)


main()
