#!/usr/bin/env python3
"""Enumerate every layer QLDC publishes on ArcGIS Online and count features inside the game extent.

Writes data/real/vectors/qldc_catalogue.json (service, layer id, name, geometry type, count in extent,
fields, licence text if present). All responses are cached under data/real/cache/qldc/.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, REAL, cached_json, game_bounds_latlon, url_key  # noqa: E402

ROOT = "https://services1.arcgis.com/9YyqaQtDdDR8tupG/arcgis/rest/services"
QC = CACHE / "qldc"
OUT = REAL / "vectors"
OUT.mkdir(parents=True, exist_ok=True)


def get(url, params=None):
    p = {"f": "json"}
    if params:
        p.update(params)
    return cached_json(url, QC / "meta" / f"{url_key(url, p)}.json", params=p)


def main():
    svcs = get(ROOT)["services"]
    svcs = [s for s in svcs if s["type"] == "FeatureServer"]
    lon0, lat0, lon1, lat1 = game_bounds_latlon(pad_m=0)
    env = f"{lon0},{lat0},{lon1},{lat1}"

    def layers_of(s):
        url = f"{ROOT}/{s['name']}/FeatureServer"
        try:
            d = get(url)
        except Exception as e:  # noqa
            return [{"service": s["name"], "error": str(e)}]
        res = []
        for L in d.get("layers", []) + d.get("tables", []):
            lu = f"{url}/{L['id']}"
            rec = {"service": s["name"], "layer_id": L["id"], "name": L.get("name"),
                   "geometry": L.get("geometryType"), "url": lu,
                   "copyright": d.get("copyrightText", ""), "description": (d.get("serviceDescription") or "")[:300]}
            try:
                meta = get(lu)
                rec["fields"] = [f["name"] for f in meta.get("fields", [])]
                rec["max_record_count"] = meta.get("maxRecordCount")
                rec["layer_copyright"] = meta.get("copyrightText", "")
                if L.get("geometryType"):
                    c = get(f"{lu}/query", {"where": "1=1", "geometry": env, "geometryType": "esriGeometryEnvelope",
                                            "inSR": "4326", "spatialRel": "esriSpatialRelIntersects",
                                            "returnCountOnly": "true"})
                else:
                    c = get(f"{lu}/query", {"where": "1=1", "returnCountOnly": "true"})
                rec["count_in_extent"] = c.get("count")
                if "error" in c:
                    rec["error"] = c["error"]
            except Exception as e:  # noqa
                rec["error"] = str(e)
            res.append(rec)
        return res

    with ThreadPoolExecutor(8) as ex:
        allr = [r for rs in ex.map(layers_of, svcs) for r in rs]
    (OUT / "qldc_catalogue.json").write_text(json.dumps(allr, indent=1))
    for r in sorted(allr, key=lambda r: (r.get("service"), r.get("layer_id", 0))):
        print(f"{r.get('service','')[:45]:45s} {str(r.get('layer_id','')):>3} {str(r.get('name',''))[:40]:40s} "
              f"{str(r.get('geometry',''))[12:22]:10s} {r.get('count_in_extent', r.get('error',''))}")


if __name__ == "__main__":
    main()
