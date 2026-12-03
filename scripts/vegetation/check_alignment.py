"""Self-check: tree ground_z (LiDAR) against the terrain base heightmap, north vs south; trees on seal."""
import numpy as np, vegdata as V
T = V.load_trees()
tb = V.Terrain("base")
x, y, gz = T["x"], T["y"], T["gz"]
ok = np.isfinite(gz)
z = tb.z_cm(x, y)
d = 2.0
gx = (tb.z_cm(x + 200, y) - tb.z_cm(x - 200, y)) / 400
gy = (tb.z_cm(x, y + 200) - tb.z_cm(x, y - 200)) / 400
for name, sel in (("north y<-300000", y < -300000), ("middle", (y >= -300000) & (y <= 300000)), ("south y>300000", y > 300000)):
    s = ok & sel & (np.hypot(gx, gy) > 0.2) & (np.hypot(gx, gy) < 1.0)
    r = gz[s] - z[s]
    A = np.c_[gx[s], gy[s], np.ones(s.sum())]
    coef, *_ = np.linalg.lstsq(A, r, rcond=None)
    # r ~ gx*dx + gy*dy + c : a positional offset (dx,dy) of the trees relative to the terrain
    print(f"{name}: n={s.sum()} median dz={np.median(r):.1f} cm  fitted shift dx={coef[0]:.0f} cm dy={coef[1]:.0f} cm c={coef[2]:.0f}")
lc = V.sample_nearest(V.landcover(), x, y)
gm = V.sample_nearest(V.growth_mask(), x, y)
wc = V.sample_nearest(V.water_class(), x, y)
print("on sealed lc:", (lc == 12).sum(), "on building lc:", (lc == 13).sum(), "growth mask 0:", (gm == 0).sum(), "in water:", (wc > 0).sum())
