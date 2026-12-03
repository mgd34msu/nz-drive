"""Print the CREDITS.md section for the landmarks (reference photographs used for each model, and data).

  python3 scripts/landmarks/credits.py > data/work/landmarks/credits_section.md
"""
import csv
import glob
import os

REPO = "/home/buzzkill/Projects/nz-drive"
USED_LOCAL = {   # reference photos from the shared pack used for matched cameras
    "eichardts": ["queenstown_centre/queenstown_centre_11_rees_marine_parade_heritage_corner.jpg",
                  "queenstown_centre/queenstown_centre_05_beach_rees_st_eichardts_corner.jpg"],
    "qt_shotover_camp": ["queenstown_centre/queenstown_centre_02_shotover_camp_st_corner_zebra.jpg",
                         "queenstown_centre/queenstown_centre_01_shotover_st_road_level_giveway.jpg"],
}


def rows(path):
    if not os.path.exists(path):
        return []
    return list(csv.DictReader(open(path)))


def main():
    print("## Landmarks (landmarks agent, `scripts/landmarks/`, `ue5/NZDrive/Content/Python/nz_landmarks.py`)\n")
    print("- **Models:** modelled procedurally in Blender by `scripts/landmarks/` (project-made) from the real footprints "
          "(LINZ NZ Building Outlines via QLDC, CC BY 4.0), LiDAR heights and roof shape (LINZ Queenstown LiDAR 2021/2016, "
          "CC BY 4.0; nDSM from `data/real/cache/lidar/`), the game terrain, and the photographs below (used as references "
          "only; no photograph is used as a texture). Ashlar, ribbed long-run steel and cast-iron lace textures are "
          "procedural (`scripts/landmarks/gen_tex.py`). Other surface textures are the Poly Haven CC0 sets already credited.")
    print("- **Car parks and entrances:** OpenStreetMap (ODbL 1.0, \"© OpenStreetMap contributors\").")
    print("- **Reference photographs** (Wikimedia Commons, under the licences shown; files and source notes in "
          "`data/reference/landmarks/<name>/sources.csv`):")
    for key, files in USED_LOCAL.items():
        for f in files:
            d = os.path.dirname(os.path.join(REPO, "data", "reference", f))
            for r in rows(os.path.join(d, "sources.csv")):
                if r["file"] == os.path.basename(f):
                    print(f"  - {key}: *{r.get('title', r['file'])}* by {r.get('author', '?')}, {r.get('licence', '?')} "
                          f"({r.get('source_page', '')})")
    for src in sorted(glob.glob(os.path.join(REPO, "data", "reference", "landmarks", "*", "sources.csv"))):
        key = os.path.basename(os.path.dirname(src))
        for r in rows(src):
            print(f"  - {key}: *{r['title'].replace('File:', '')}* by {r['author'] or 'unknown'}, {r['licence']} "
                  f"({r['source_page']})")


if __name__ == "__main__":
    main()
