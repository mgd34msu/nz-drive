"""Neighbouring frames of a KartaView photo (same sequence, +-k): download large thumbs and montage.
  .venv/bin/python -I scripts/nzarch/kv_neigh.py <photo_id> [k] [out.jpg]"""
import json, os, subprocess, sys
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts/nzarch")
import kartaview as KV
pid = sys.argv[1]; k = int(sys.argv[2]) if len(sys.argv) > 2 else 6
out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(KV.W, f"neigh_{pid}.jpg")
P = json.load(open(os.path.join(KV.W, "photos.json")))
me = next(p for p in P if str(p["id"]) == pid)
seq = [p for p in P if p["sequenceId"] == me["sequenceId"]]
si = int(me["sequenceIndex"])
sel = sorted([p for p in seq if abs(int(p["sequenceIndex"]) - si) <= k], key=lambda p: int(p["sequenceIndex"]))
args = []
for p in sel:
    f = os.path.join(KV.W, "lth", f"{p['id']}.jpg")
    if KV.fetch(p.get("imageLthUrl") or p.get("fileurlLTh"), f):
        args += ["-label", f"{p['id']} i{p['sequenceIndex']} h{p['heading']}", f]
subprocess.run(["magick", "montage", *args, "-resize", "640x360", "-tile", "3x", "-geometry", "+2+2", "-pointsize", "16",
                "-background", "#111", "-fill", "yellow", out])
print(out)
