#!/usr/bin/env python3
"""Product 5: fetch Queenstown Lakes District Council GIS layers inside the game extent.

For every layer in LAYERS writes
  data/real/vectors/qldc/<name>_4326.geojson   (lon/lat, EPSG:4326)
  data/real/vectors/qldc/<name>_game.geojson   (Unreal world cm: X east, Y south; Z untouched)
and data/real/vectors/qldc/layers.json (source URL, count, fields, licence text from the ArcGIS item).
Raw pages are cached under data/real/cache/qldc/pages/.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, REAL, cached_json, game_bounds_latlon, latlon_to_game_cm, url_key  # noqa: E402

ROOT = "https://services1.arcgis.com/9YyqaQtDdDR8tupG/arcgis/rest/services"
QC = CACHE / "qldc"
OUT = REAL / "vectors" / "qldc"
OUT.mkdir(parents=True, exist_ok=True)

# name: (service, layer id, fields to keep or None for all, returnGeometry)
LAYERS = {
    "parcels_all": ("All_Parcels_All_Properties_view", 0,
                    ["OBJECTID", "id", "appellation", "parcel_intent", "topology_type", "calc_area", "PROPERTY_NO",
                     "PHYSADDRESS", "STREET", "LOCALITY", "PROPERTY_TYPE_DESC", "IMPROVEMENTDESCRIPTION",
                     "LANDUSE", "LANDUSEDESCRIPTION"], True),
    "property_geometry": ("Property_Geometry", 0, None, True),
    "footpaths": ("Footpaths", 3, None, True),
    "footpaths_lines": ("Footpaths", 2, None, True),
    "kerb_channel": ("Channel_(Ext)", 2, None, True),
    "carriageways": ("RAMM_Carriageways_Basic", 2, None, True),
    "road_centrelines_addressing": ("Addressing_Roads", 0, None, True),
    "bus_stops": ("Bus_Stops", 0, None, True),
    "parking_points": ("Traffic_and_Parking", 0, None, True),
    "parking_lines": ("Traffic_and_Parking", 2, None, True),
    "parking_polygons": ("Traffic_and_Parking", 3, None, True),
    "parking_meters": ("AWM_Parking_Meters", 0, None, True),
    "signs": ("Signs", 0, None, True),
    "bridges_3d": ("Bridges_3D_Updated", 0, None, True),
    "jetties_3d": ("Jetties_3D", 0, None, True),
    "building_outlines": ("Current_Building_Outlines", 0, None, True),
    "buildings_3d_attributes": ("Buildings_3D", 0, None, False),
    "trees_3d": ("Trees_3D", 0, None, True),
    "park_trees": ("QLDC_Parks_Assets", 25, None, True),
    "tree_program": ("Tree_Program", 0, None, True),
    "protected_trees": ("Operative_District_Plan", 2, None, True),
    "tree_avenues": ("Operative_District_Plan", 3, None, True),
    "park_furniture": ("QLDC_Parks_Assets", 3, None, True),
    "park_structures_pt": ("QLDC_Parks_Assets", 4, None, True),
    "park_structures_ln": ("QLDC_Parks_Assets", 5, None, True),
    "playground_areas": ("QLDC_Parks_Assets", 8, None, True),
    "sports_areas": ("QLDC_Parks_Assets", 10, None, True),
    "toilets": ("QLDC_Parks_Assets", 15, None, True),
    "hedges": ("QLDC_Parks_Assets", 16, None, True),
    "community_planting": ("QLDC_Parks_Assets", 17, None, True),
    "park_grass": ("QLDC_Parks_Assets", 18, None, True),
    "park_gardens": ("QLDC_Parks_Assets", 19, None, True),
    "natural_bush_areas": ("QLDC_Parks_Assets", 20, None, True),
    "reserve_carparks_accessways": ("QLDC_Parks_Assets", 21, None, True),
    "park_water_bodies": ("QLDC_Parks_Assets", 22, None, True),
    "open_spaces": ("QLDC_Parks_Assets", 24, None, True),
    "tracks_trails": ("QLDC_Parks_Assets", 26, None, True),
    "reserves_protected": ("QLDC_Reserves_Protected", 0, None, True),
    "reserves_act_land": ("Reserves_Act_Protected_Land", 0, None, True),
    "streetlights": ("Streetlights", 0, None, True),
    "power_lines": ("ENV_2018_CHC_093_Electricity_Distribution_Infrastructure__2023__NZEnC_69", 3, None, True),
    "zone_substations": ("ENV_2018_CHC_093_Electricity_Distribution_Infrastructure__2023__NZEnC_69", 2, None, True),
    "zones_pdp": ("Proposed_District_Plan_2015", 11, None, True),
    "zones_operative": ("Operative_District_Plan", 37, None, True),
    "addresses": ("Addresses", 0, None, True),
    "cycleways_lines": ("Cycleways_(RAMM)", 2, None, True),
    "cycleways_polygons": ("Cycleways_(RAMM)", 3, None, True),
    "waterbody_features": ("Waterbody_Related_Features_Polygons", 2, None, True),
    "speed_management": ("Speed_Management_Plan_25", 0, None, True),
    "cycle_amenities": ("Cycle_Amenity", 0, None, True),
    # street-level drainage
    "stormwater_inlets_sumps": ("Three_Waters_Assets", 4, None, True),
    "stormwater_manholes": ("Three_Waters_Assets", 1, None, True),
    "stormwater_structures": ("Three_Waters_Assets", 3, None, True),
    "stormwater_channels": ("Three_Waters_Assets", 11, None, True),
    "stormwater_control_structures": ("QLDC_Three_Waters_Assets", 7, None, True),
    "waterways": ("QLDC_Three_Waters_Assets", 37, None, True),
    "hydrants": ("Three_Waters_Assets", 29, None, True),
}


def page_query(url, params):
    key = url_key(url, params)
    return cached_json(url, QC / "pages" / f"{key}.json", params=params)


def fetch_layer(name, spec):
    svc, lid, keep, geom = spec
    url = f"{ROOT}/{svc}/FeatureServer/{lid}"
    meta = cached_json(url, QC / "meta" / f"{url_key(url, {'f': 'json'})}.json", params={"f": "json"})
    svc_meta = cached_json(f"{ROOT}/{svc}/FeatureServer", QC / "meta" / f"{url_key(f'{ROOT}/{svc}/FeatureServer', {'f': 'json'})}.json",
                           params={"f": "json"})
    lic = ""
    item_id = svc_meta.get("serviceItemId")
    if item_id:
        try:
            it = cached_json(f"https://www.arcgis.com/sharing/rest/content/items/{item_id}",
                             QC / "items" / f"{item_id}.json", params={"f": "json"})
            lic = (it.get("licenseInfo") or "").strip()
            access = it.get("access")
        except Exception as e:  # noqa
            lic, access = f"(item lookup failed: {e})", None
    else:
        access = None
    page = min(int(meta.get("maxRecordCount") or 1000), 2000)
    lon0, lat0, lon1, lat1 = game_bounds_latlon(pad_m=0)
    base = {"where": "1=1", "geometry": f"{lon0},{lat0},{lon1},{lat1}", "geometryType": "esriGeometryEnvelope",
            "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outSR": "4326",
            "outFields": ",".join(keep) if keep else "*", "returnGeometry": "true" if geom else "false",
            "f": "geojson" if geom else "json"}
    oid = meta.get("objectIdField") or "OBJECTID"
    base["orderByFields"] = oid
    feats, off = [], 0
    while True:
        p = dict(base, resultOffset=str(off), resultRecordCount=str(page))
        d = page_query(f"{url}/query", p)
        if "error" in d:
            raise RuntimeError(f"{name}: {d['error']}")
        fs = d.get("features", [])
        if not geom:
            fs = [{"type": "Feature", "properties": f.get("attributes", {}), "geometry": None} for f in fs]
        feats += fs
        more = d.get("exceededTransferLimit") or (d.get("properties", {}) or {}).get("exceededTransferLimit")
        if not fs or (not more and len(fs) < page):
            break
        off += len(fs)
    # multipatch layers return no geojson geometry; fall back to esri json rings
    if geom and feats and all(f.get("geometry") is None for f in feats):
        feats = []
        off = 0
        while True:
            p = dict(base, f="json", resultOffset=str(off), resultRecordCount=str(page))
            d = page_query(f"{url}/query", p)
            fs = d.get("features", [])
            for f in fs:
                g = f.get("geometry") or {}
                rings = g.get("rings")
                if rings is None and g.get("curveRings"):
                    rings = g["curveRings"]
                gj = {"type": "Polygon", "coordinates": [[c[:3] for c in r] for r in rings]} if rings else None
                feats.append({"type": "Feature", "properties": f.get("attributes", {}), "geometry": gj})
            if not fs or not d.get("exceededTransferLimit"):
                break
            off += len(fs)
    fc = {"type": "FeatureCollection", "name": name, "source": url, "crs_note": "EPSG:4326 lon/lat",
          "licence": lic or "see layers.json", "features": feats}
    (OUT / f"{name}_4326.geojson").write_text(json.dumps(fc))

    def conv(c):
        if c and isinstance(c[0], (int, float)):
            x, y = latlon_to_game_cm(c[1], c[0])
            return [round(float(x), 1), round(float(y), 1)] + ([c[2]] if len(c) > 2 else [])
        return [conv(cc) for cc in c]
    gfeats = []
    for f in feats:
        g = f.get("geometry")
        if g and g.get("coordinates") is not None:
            g = {"type": g["type"], "coordinates": conv(g["coordinates"])}
        gfeats.append({"type": "Feature", "properties": f.get("properties", {}), "geometry": g})
    (OUT / f"{name}_game.geojson").write_text(json.dumps({**fc, "crs_note": "Unreal world cm, X east, Y south (see MANIFEST.md)",
                                                          "features": gfeats}))
    gtypes = sorted({(f.get("geometry") or {}).get("type", "None") for f in feats})
    print(f"{name:30s} {len(feats):6d} {gtypes}  licence: {(lic or '-')[:60]!r}")
    return {"name": name, "service": svc, "layer_id": lid, "layer_name": meta.get("name"), "url": url,
            "count": len(feats), "geometry_types": gtypes, "fields": [f["name"] for f in meta.get("fields", [])],
            "item_id": item_id, "item_access": access, "licence_info": lic}


def main():
    names = sys.argv[1:] or list(LAYERS)
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda n: _safe(n), names))
    prev = {}
    lp = OUT / "layers.json"
    if lp.exists():
        prev = {r["name"]: r for r in json.loads(lp.read_text())}
    for r in res:
        prev[r["name"]] = r
    lp.write_text(json.dumps(list(prev.values()), indent=1))


def _safe(n):
    try:
        return fetch_layer(n, LAYERS[n])
    except Exception as e:  # noqa
        print("FAILED", n, e)
        return {"name": n, "error": str(e)}


if __name__ == "__main__":
    main()
