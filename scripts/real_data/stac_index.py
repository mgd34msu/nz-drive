#!/usr/bin/env python3
"""Index the LINZ STAC collections (imagery + elevation) that touch the game extent.

Writes data/real/cache/stac/index_<bucket>_<collection>.json with, per tile item:
id, asset href (https), bbox (lon/lat), geometry, start/end datetime.
Re-runnable; every JSON is cached under data/real/cache/stac/.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, IMG_BUCKET, ELEV_BUCKET, cached_get, cached_json, game_bounds_latlon  # noqa: E402

STAC = CACHE / "stac"
SHEETS = ("CB11", "CB12", "CC11", "CC12")  # Topo50 sheets intersecting the game extent

IMAGERY = [
    "otago/queenstown_2026_0.1m/rgb/2193",
    "otago/otago_2025-2026_0.15m/rgb/2193",
    "otago/otago_2025_0.2m/rgb/2193",
    "otago/queenstown_2021_0.1m/rgb/2193",
    "otago/otago_2019-2021_0.3m/rgb/2193",
    "otago/otago_2017-2019_0.3m/rgb/2193",
]
ELEVATION = [
    f"otago/{s}/{t}/2193"
    for s in ("queenstown_2021", "cardrona_2025", "central-otago_2022-2023", "queenstown_2016", "otago_2016")
    for t in ("dem_1m", "dsm_1m")
]


def intersects(b, g):
    return not (b[2] < g[0] or b[0] > g[2] or b[3] < g[1] or b[1] > g[3])


def index_collection(bucket: str, prefix: str):
    base = f"{bucket}/{prefix}"
    tag = prefix.replace("/", "__")
    coll = cached_json(f"{base}/collection.json", STAC / tag / "collection.json")
    try:
        cached_get(f"{base}/capture-area.geojson", STAC / tag / "capture-area.geojson")
    except Exception as e:  # noqa
        print("  no capture area", e)
    items = [l["href"] for l in coll["links"] if l["rel"] == "item"]
    items = [h for h in items if Path(h).name[:4] in SHEETS]
    gb = game_bounds_latlon(pad_m=100)

    def get(h):
        name = Path(h).name
        try:
            return cached_json(f"{base}/{name}", STAC / tag / name)
        except Exception as e:  # noqa
            print("  !", name, e)
            return None

    with ThreadPoolExecutor(16) as ex:
        docs = list(ex.map(get, items))
    out = []
    for d in docs:
        if not d:
            continue
        bbox = d.get("bbox")
        if not bbox:
            continue
        if not intersects(bbox, gb):
            continue
        p = d["properties"]
        asset = next(iter(d["assets"].values()))
        href = asset["href"]
        if href.startswith("./"):
            href = f"{base}/{href[2:]}"
        out.append({
            "id": d["id"], "href": href, "bbox": bbox, "geometry": d.get("geometry"),
            "start": p.get("start_datetime") or p.get("datetime"),
            "end": p.get("end_datetime") or p.get("datetime"),
        })
    res = {
        "collection": prefix, "title": coll.get("title"), "license": coll.get("license"),
        "providers": [{"name": pr.get("name"), "roles": pr.get("roles")} for pr in coll.get("providers", [])],
        "gsd": coll.get("gsd"), "extent": coll.get("extent"), "items": sorted(out, key=lambda r: r["id"]),
    }
    (STAC / f"index_{tag}.json").write_text(json.dumps(res, indent=1))
    dates = sorted({(i["start"] or "")[:10] for i in out} | {(i["end"] or "")[:10] for i in out})
    print(f"{prefix}: {len(out)} tiles in extent; dates {dates[:1]}..{dates[-1:]}")
    return res


def main():
    for p in IMAGERY:
        index_collection(IMG_BUCKET, p)
    for p in ELEVATION:
        index_collection(ELEV_BUCKET, p)


if __name__ == "__main__":
    main()
