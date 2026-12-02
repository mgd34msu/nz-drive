#!/usr/bin/env python3
"""
Carve the real-world Kawarau River outlet channel underneath Kawarau Falls Bridge (SH6)
where the SRTM/LINZ DEM had a flattened 320m plateau over the bridge/river surface!
- Saves a one-time backup of the original heightmap if not already backed up.
- Smoothly lowers the Kawarau River bed to Z = 304.0m (6.5m below Lake Wakatipu's 310.5m water surface)
  across the real river channel (Y = 391200..409600 cm under the bridge span, flowing from
  Lake Wakatipu Frankton Arm in the west into Kawarau Gorge in the east), while preserving
  the exact 320.5m rocky bridge abutments at Y <= 390200 and Y >= 410600!
"""
import json
import os
import shutil
import numpy as np
from PIL import Image

NZDATA = "/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData"
MANIFEST = os.path.join(NZDATA, "map_manifest.json")

with open(MANIFEST, "r") as f:
    m = json.load(f)

hm_path = os.path.join(NZDATA, m["heightmap_file"])
bak_path = hm_path + ".pre_kawarau_bak"
if not os.path.exists(bak_path):
    shutil.copy2(hm_path, bak_path)
    print(f"[Kawarau] Backed up original heightmap -> {bak_path}")

hm = np.asarray(Image.open(bak_path), dtype=np.float64)
H, W = hm.shape
sx, sy, sz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"]
ox, oy, oz = -(W - 1) * sx * 0.5, -(H - 1) * sy * 0.5, m["landscape_origin_z_cm"]

# World X, Y grids (cm) for every heightmap pixel
xs = ox + np.arange(W, dtype=np.float64)[None, :] * sx
ys = oy + np.arange(H, dtype=np.float64)[:, None] * sy
z_cm = oz + (hm - 32768.0) / 128.0 * sz

# Real-world Kawarau River outlet centerline flowing West (Frankton Arm Lake Wakatipu, Y ~ 396k) -> East under Kawarau Falls Bridge (Y=400.8k) -> Kawarau Gorge
# Keep west channel strictly NORTH of Peninsula Road (Y >= 408k) so Peninsula Road NEVER plunges down the carved bank!
t_x = np.clip((xs - (-395000.0)) / 215000.0, 0.0, 1.0)
river_cy = np.where(
    xs < -304000.0,
    400500.0 - (-304000.0 - xs) * 0.14,   # Curves northwest cleanly into Frankton Arm, well north of Peninsula Rd!
    400500.0 - (xs - (-304000.0)) * 0.02 + 1200.0 * np.sin((xs + 304000.0) / 36000.0),
)
# Tight natural rocky river gorge channel (74m half-width under bridge, staying completely clear of Peninsula Rd & BOTH abutments!)
river_hw = np.where(xs < -304000.0, 7400.0 + (-304000.0 - xs) * 0.04, 7400.0 - (xs - (-304000.0)) * 0.025)
river_hw = np.clip(river_hw, 4200.0, 12000.0)

# Distance from river centerline normalized by half-width + organic rocky bank crag undulation (eliminates rectangular heightmap grid!)
rng = np.random.default_rng(202089)
bank_jitter = (
    0.09 * np.sin(xs / 2600.0 + ys / 3900.0)
    + 0.06 * np.cos(xs / 1450.0 - ys / 2100.0)
    + rng.normal(0.0, 0.035, size=hm.shape)
)
dy_norm = np.abs(ys - river_cy) / river_hw + bank_jitter
# Smooth steep rocky bank profile: 1.0 in channel (dy_norm < 0.70), smooth steep bank to 0.0 at dy_norm = 1.22
bank_t = np.clip((1.22 - dy_norm) / (1.22 - 0.70), 0.0, 1.0)
bank_mask = bank_t * bank_t * (3.0 - 2.0 * bank_t)

# Longitudinal extent: blend seamlessly into Lake Wakatipu at X = -395k and fade cleanly east at X = -195k
x_west = np.clip((xs - (-405000.0)) / 22000.0, 0.0, 1.0)
x_east = np.clip(((-185000.0) - xs) / 28000.0, 0.0, 1.0)
lon_mask = (x_west * x_west * (3.0 - 2.0 * x_west)) * (x_east * x_east * (3.0 - 2.0 * x_east))

# Protect Peninsula Road corridor (Y >= 407200 and X <= -307000) 100% untouched!
peninsula_protect = np.clip((407400.0 - ys) / 2200.0, 0.0, 1.0)
peninsula_mask = np.where(xs < -306500.0, peninsula_protect, 1.0)
carve_mask = bank_mask * lon_mask * peninsula_mask

# Target riverbed elevation: 30400 cm + subtle rocky slope irregularity along carved banks (ZERO smooth flat quad grid!)
target_z = 30400.0
slope_crag = (bank_mask * (1.0 - bank_mask) * 4.0) * (160.0 * np.sin(xs / 1800.0) * np.cos(ys / 1600.0) + rng.normal(0.0, 75.0, size=hm.shape))
carved_z = z_cm * (1.0 - carve_mask) + np.minimum(z_cm, target_z) * carve_mask + slope_crag * lon_mask * peninsula_mask

# Convert back to 16-bit UE5 heightmap
hm_new = np.clip(np.round(32768.0 + (carved_z - oz) / sz * 128.0), 0, 65535).astype(np.uint16)
Image.fromarray(hm_new).save(hm_path)

# Verify elevation right under Kawarau Falls Bridge
def sample_z_new(x, y):
    u = int(round((x - ox) / sx))
    v = int(round((y - oy) / sy))
    return (oz + (float(hm_new[v, u]) - 32768.0) / 128.0 * sz) / 100.0

print("[Kawarau] Carved Kawarau River gorge channel! Lake/River water = 310.5m, Bridge deck = 320.7m:")
for y in range(388000, 414000, 2000):
    print(f"  y={y}: z(m) @ x=-310k, -304k, -298k = {[round(sample_z_new(x, y), 1) for x in (-310000, -304000, -298000)]}")
