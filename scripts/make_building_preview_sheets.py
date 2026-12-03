#!/usr/bin/env python3
"""Side-by-side sheets: Blender previews (5 m, 20 m) of each sample building beside a real photograph of the same
kind of building (Wikimedia Commons, licences in data/work/buildings/refphotos/credits.json).
Writes data/work/buildings/preview/sheets/sheet_<type>_<id>.jpg."""
import json
import os

import cv2
import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PREV = os.path.join(REPO, "data", "work", "buildings", "preview")
REF = os.path.join(REPO, "data", "work", "buildings", "refphotos")
OUT = os.path.join(PREV, "sheets")

RP = os.path.join(REPO, "data", "reference")
A, Q, H, F, L, W = "arrowtown/arrowtown_", "queenstown_centre/queenstown_centre_", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_", "frankton/frankton_", "lake_hayes_ladies_mile/lake_hayes_ladies_mile_", "wakatipu_rural/wakatipu_rural_"
REF_FOR = {
    "shop_historic": [A + "09_buckingham_st_false_fronts_lamps.jpg", A + "10_buckingham_st_continuous_verandahs.jpg"],
    "cottage": [A + "04_cottages_weatherboard_stone_row.jpg", A + "16_ramshaw_lane_corner_cottages.jpg"],
    "commercial_cbd": [Q + "08_rees_st_shopfronts.jpg", Q + "03_shotover_st_streetscape.jpg"],
    "hotel": [Q + "21_camp_st_hotel_frontage.jpg", F + "12_kawarau_village_schist_cedar_hotel.jpg"],
    "apartment": [F + "12_kawarau_village_schist_cedar_hotel.jpg", H + "11_hillside_dark_roof_chalets.jpg"],
    "house_hillside": [H + "11_hillside_dark_roof_chalets.jpg", H + "09_queenstown_hill_houses_slope.jpg"],
    "townhouse": [Q + "13_henry_st_carpark_houses.jpg", H + "03_suburban_street_lines_kerb.jpg"],
    "house_classic": [H + "09_queenstown_hill_houses_slope.jpg", H + "02_park_st_pole_streetlight.jpg"],
    "house_modern": [L + "11_shotover_country_suburb.jpg", L + "10_lake_hayes_estate_dense_dark_roofs.jpg"],
    "industrial": [F + "01_remarkables_park_retail_carpark.jpg", F + "02_remarkables_park_hj_smith_frontage.jpg"],
    "bigbox": [F + "02_remarkables_park_hj_smith_frontage.jpg", F + "01_remarkables_park_retail_carpark.jpg"],
    "commercial_low": [F + "01_remarkables_park_retail_carpark.jpg", A + "11_stone_pharmacy_red_phone_box.jpg"],
    "civic": [Q + "11_rees_marine_parade_heritage_corner.jpg", F + "03_events_centre_tussock_planting.jpg"],
    "church": [A + "12_post_office_red_roof_picket.jpg", Q + "11_rees_marine_parade_heritage_corner.jpg"],
    "farm_house": [L + "06_lake_hayes_walkway_poplars_stone_house.jpg", W + "01_hunter_rd_paddock_fence_poplars.jpg"],
    "woolshed": [W + "01_hunter_rd_paddock_fence_poplars.jpg", W + "05_rural_gravel_side_road_fence.jpg"],
    "hay_barn": [W + "08_arrow_junction_autumn_patchwork.jpg", W + "05_rural_gravel_side_road_fence.jpg"],
    "implement_shed": [W + "05_rural_gravel_side_road_fence.jpg", W + "04_basin_paddock_gate_broom_hill.jpg"],
    "garage": [A + "17_picket_fence_garden_lot.jpg", H + "03_suburban_street_lines_kerb.jpg"],
    "shed": [A + "20_miners_stone_hut_iron_roof.jpg", A + "17_picket_fence_garden_lot.jpg"],
}


def fit(img, w, h):
    ih, iw = img.shape[:2]
    s = min(w / iw, h / ih)
    r = cv2.resize(img, (int(iw * s), int(ih * s)), interpolation=cv2.INTER_AREA)
    canvas = np.full((h, w, 3), 30, np.uint8)
    y0, x0 = (h - r.shape[0]) // 2, (w - r.shape[1]) // 2
    canvas[y0:y0 + r.shape[0], x0:x0 + r.shape[1]] = r
    return canvas


def main():
    os.makedirs(OUT, exist_ok=True)
    items = json.load(open(os.path.join(PREV, "preview_set.json")))
    W_, H_ = 768, 432
    bytype = {}
    for it in items:
        bytype.setdefault(it["type"], []).append(it)
    for t, its in bytype.items():
        rows = []
        for it in its[:2]:
            tiles = []
            for tag in ("5m", "20m"):
                im = cv2.imread(os.path.join(PREV, "render", f"bld_{it['id']}_{tag}.png"))
                tiles.append(fit(im, W_, H_) if im is not None else np.full((H_, W_, 3), 30, np.uint8))
            refs = REF_FOR.get(t, [])
            for k in range(2):
                ref = cv2.imread(os.path.join(RP, refs[k])) if k < len(refs) else None
                tiles.append(fit(ref, W_, H_) if ref is not None else np.full((H_, W_, 3), 30, np.uint8))
            row = np.concatenate(tiles, axis=1)
            cv2.putText(row, f"{t} {it['id']} {it.get('suburb')}: render 5 m | render 20 m | real | real", (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
            rows.append(row)
        sheet = np.concatenate(rows, axis=0)
        cv2.imwrite(os.path.join(REPO, "data", "work", "buildings", f"compare_{t}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
    print("compare sheets ->", os.path.join(REPO, "data", "work", "buildings"))


if __name__ == "__main__":
    main()
