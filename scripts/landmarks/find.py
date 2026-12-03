"""Find building records (buildings agent's records.json) by text or by lat/lon.

  python3 scripts/landmarks/find.py text "BUCKINGHAM" [town]
  python3 scripts/landmarks/find.py near -44.9400 168.8323 [radius_m]
Prints id, area, height, eave, form, address, lot address, improvement, name, centre (lat, lon).
"""
import json
import math
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REC = os.path.join(REPO, "data", "work", "buildings", "records.json")
sys.path.insert(0, os.path.dirname(__file__))
import lmframe  # noqa: E402  (the one place coordinates are converted)


def ll_to_local(lat, lon):
    """lat/lon -> game metres (E = X/100, N = -Y/100) in the current game frame."""
    return lmframe.ll_to_game_m(lat, lon)


def local_to_ll(e, n):
    return lmframe.game_m_to_ll(e, n)


def load():
    with open(REC) as f:
        return json.load(f)["records"]


def describe(r):
    lot = r.get("lot") or {}
    a = r.get("addr") or {}
    lat, lon = local_to_ll(r["cx"], r["cy"])
    return (f"{r['id']:>10} A={r['area']:7.1f} H={r.get('H')} E={r.get('EAVE')} {r.get('FORM')} "
            f"type={r.get('type')} | {a.get('num')} {a.get('road')} | lot: {lot.get('addr')} / {lot.get('impr')} "
            f"| name={r.get('name')} osm={r.get('osm', {}).get('name') if isinstance(r.get('osm'), dict) else ''} "
            f"| {lat:.5f},{lon:.5f}")


def main():
    recs = load()
    if sys.argv[1] == "text":
        q = sys.argv[2].upper()
        town = sys.argv[3] if len(sys.argv) > 3 else None
        for r in recs:
            lot = r.get("lot") or {}
            a = r.get("addr") or {}
            hay = " ".join(str(x) for x in (lot.get("addr"), lot.get("impr"), lot.get("app"), a.get("road"), a.get("num"),
                                              r.get("name"), r.get("osm"))).upper()
            if q in hay and (town is None or r.get("town") == town):
                print(describe(r))
    else:
        lat, lon = float(sys.argv[2]), float(sys.argv[3])
        rad = float(sys.argv[4]) if len(sys.argv) > 4 else 60
        e, n = ll_to_local(lat, lon)
        hits = []
        for r in recs:
            d = math.hypot(r["cx"] - e, r["cy"] - n)
            if d < rad:
                hits.append((d, r))
        for d, r in sorted(hits, key=lambda t: t[0]):
            print(f"{d:6.1f}m ", describe(r))


if __name__ == "__main__":
    main()
