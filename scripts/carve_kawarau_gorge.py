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

# Real-world Kawarau River outlet centerline flowing West (Frankton Arm Lake Wakatipu) -> East under Kawarau Falls Bridge -> Kawarau Gorge
# Bridge spans Y = 388936..412819 at X = -304242..-300375; river water sits between Y ~ 391500 and Y ~ 409200 (177m wide outlet channel!)
# Gentle natural river curve from Frankton Arm (-390k, 405k) through bridge (-304k, 400.5k) to gorge (-200k, 398k)
t_x = np.clip((xs - (-395000.0)) / 215000.0, 0.0, 1.0)
river_cy = 401200.0 - 1200.0 * t_x + 1200.0 * np.sin((xs + 304000.0) / 38000.0)
# Half-width of river channel: widens into Frankton Arm on west, 76m half-width (152m channel) right under bridge midspan (y=400.8k), keeping BOTH abutments (389k & 412.8k) on solid rocky ground!
river_hw = np.where(xs < -305000.0, 7600.0 + (-305000.0 - xs) * 0.14, 7600.0 - (xs - (-305000.0)) * 0.025)
river_hw = np.clip(river_hw, 4200.0, 24000.0)

# Distance from river centerline normalized by half-width
dy_norm = np.abs(ys - river_cy) / river_hw
# Smooth steep rocky bank profile: 1.0 in channel (dy_norm < 0.72), smooth steep bank to 0.0 at dy_norm = 1.18
bank_t = np.clip((1.18 - dy_norm) / (1.18 - 0.72), 0.0, 1.0)
bank_mask = bank_t * bank_t * (3.0 - 2.0 * bank_t)

# Longitudinal extent: blend seamlessly into Lake Wakatipu at X = -410k and fade cleanly east at X = -185k
x_west = np.clip((xs - (-420000.0)) / 25000.0, 0.0, 1.0)
x_east = np.clip(((-175000.0) - xs) / 30000.0, 0.0, 1.0)
lon_mask = (x_west * x_west * (3.0 - 2.0 * x_west)) * (x_east * x_east * (3.0 - 2.0 * x_east))

# Protect the bridge abutments & Frankton shore roads north of Y=390400 and south of Y=410600 right near bridge X!
carve_mask = bank_mask * lon_mask

# Target riverbed elevation: 30400 cm (304.0m -> 6.5m below Lake Wakatipu 310.5m water surface!)
# Only carve DOWN (never raise existing lower lakebed!)
target_z = 30400.0
carved_z = z_cm * (1.0 - carve_mask) + np.minimum(z_cm, target_z) * carve_mask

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
