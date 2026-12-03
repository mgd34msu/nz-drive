"""Write the landmark hand-off files from data/work/landmarks/site/<key>/site.json.

  .venv/bin/python -I scripts/landmarks/publish.py <key> [<key> ...]      (keys that are taken over)
  .venv/bin/python -I scripts/landmarks/publish.py --approve <key> ...     (also mark them approved for the game)

ue5/NZDrive/Content/NZData/landmark_buildings.json   building ids the procedural generator must skip
ue5/NZDrive/Content/NZData/landmarks_place.json      placement per landmark (origin, yaw, z0, frame, glb path)
Both are merged with what is already there, so keys can be published one at a time.
"""
import json
import os
import sys

REPO = "/home/buzzkill/Projects/nz-drive"
NZ = os.path.join(REPO, "ue5", "NZDrive", "Content", "NZData")
W = os.path.join(REPO, "data", "work", "landmarks")


def load(p, default):
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return default


def main(keys, approve):
    lb_p = os.path.join(NZ, "landmark_buildings.json")
    pl_p = os.path.join(NZ, "landmarks_place.json")
    lb = load(lb_p, {"doc": "Building ids (LINZ/QLDC outline ids, as in the buildings agent's records) replaced by individually "
                            "modelled landmarks (scripts/landmarks/). scripts/generate_nz_buildings.py skips them.",
                     "buildings": []})
    pl = load(pl_p, {"doc": "Placement of approved landmark models (nz_landmarks.py). Models are true-scale in their own frame; "
                            "origin/yaw/z0 are in the game frame named in 'frame'.", "landmarks": []})
    have = {b["id"]: b for b in lb["buildings"]}
    places = {x["key"]: x for x in pl["landmarks"]}
    for key in keys:
        S = json.load(open(os.path.join(W, "site", key, "site.json")))
        ids = [fp["id"] for fp in S["footprints"]]
        model_ids = ids
        mp = os.path.join(REPO, "scripts", "landmarks", "models", f"{key}.py")
        src = open(mp).read() if os.path.exists(mp) else ""
        if "SPECS" in src:   # block faces: only the buildings that have a photo spec are taken over
            model_ids = [i for i in ids if f'id="{i}"' in src]
        for i in model_ids:
            have[i] = {"id": i, "landmark": key, "name": S["name"]}
        P = S["placement"]
        prev = places.get(key, {})
        places[key] = {"key": key, "name": S["name"], "glb": f"data/work/landmarks/export/{key}.glb",
                       "origin_ue_cm": P["origin_ue_cm"], "z0_cm": P["z0_cm"], "yaw_deg": P["yaw_deg"],
                       "frame": P["frame"], "replaces": model_ids, "approved": bool(approve or prev.get("approved"))}
    lb["buildings"] = sorted(have.values(), key=lambda b: (b["landmark"], b["id"]))
    pl["landmarks"] = sorted(places.values(), key=lambda b: b["key"])
    with open(lb_p, "w") as f:
        json.dump(lb, f, indent=1)
    with open(pl_p, "w") as f:
        json.dump(pl, f, indent=1)
    print(f"{len(lb['buildings'])} building ids skipped by the generator; {len(pl['landmarks'])} landmark placements "
          f"({sum(1 for x in pl['landmarks'] if x['approved'])} approved)")


if __name__ == "__main__":
    a = sys.argv[1:]
    approve = "--approve" in a
    main([k for k in a if not k.startswith("--")], approve)
