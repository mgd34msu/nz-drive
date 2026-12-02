#!/usr/bin/env python3
"""
Surgically clean & normalize our 4 visually vetted Southern New Zealand Fab .glb
architectural models into razor-clean, centered (cx=0, cz=0), grounded (y_min=0),
VRAM-safe (<=1024px JPEG/PNG textures) .glb assets in data/assets/fab_buildings_clean/
for UE5.9 native Interchange glTF import (-NullRHI, Nanite enabled, 100% real PBR!).

Buildings:
  1. SM_NZFab_MiniModern.glb     - Mono-pitch cedar & stone NZ pavilion (12.1m x 13.3m x 4.7m)
  2. SM_NZFab_WoodenCottage.glb  - Rustic timber gable chalet, outer fence stripped (8.7m x 9.3m x 6.4m)
  3. SM_NZFab_ModernHotel.glb    - 4-story glass & concrete CBD hotel, perimeter fence stripped (18.5m x 9.5m x 9.4m)
  4. SM_NZFab_AlpineVilla.glb    - Stone, timber & slate alpine villa, yard/trees/car stripped (15.5m x 12.8m x 8.8m)
"""
import io
import json
import os
import struct
import numpy as np
from PIL import Image

IN_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/fab_buildings"
OUT_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/fab_buildings_clean"
os.makedirs(OUT_DIR, exist_ok=True)


def quat_to_mat(q):
    x, y, z, w = q
    return np.array([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w),     2*(x*z + y*w),     0.0],
        [2*(x*y + z*w),     1 - 2*(x*x + z*z), 2*(y*z - x*w),     0.0],
        [2*(x*z - y*w),     2*(y*z + x*w),     1 - 2*(x*x + y*y), 0.0],
        [0.0,               0.0,               0.0,               1.0],
    ], dtype=np.float64)


def node_local(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4, dtype=np.float64)
    if "scale" in n:
        M = np.diag([*n["scale"], 1.0])
    if "rotation" in n:
        M = quat_to_mat(n["rotation"]) @ M
    if "translation" in n:
        M[:3, 3] = n["translation"]
    return M


DTYPE_MAP = {
    5120: np.int8, 5121: np.uint8, 5122: np.int16,
    5123: np.uint16, 5125: np.uint32, 5126: np.float32,
}
CNT_MAP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def read_acc(j, bin_data, idx):
    acc = j["accessors"][idx]
    bv = j["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    dt = np.dtype(DTYPE_MAP[acc["componentType"]])
    nc = CNT_MAP[acc["type"]]
    cnt = acc["count"]
    stride = bv.get("byteStride", dt.itemsize * nc)
    if stride == dt.itemsize * nc:
        arr = np.frombuffer(bin_data, dtype=dt, count=cnt * nc, offset=off)
    else:
        raw = np.frombuffer(bin_data, dtype=np.uint8, count=cnt * stride, offset=off).reshape(cnt, stride)
        arr = np.frombuffer(raw[:, :dt.itemsize * nc].tobytes(), dtype=dt)
    if nc > 1:
        return arr.reshape(cnt, nc).copy()
    return arr.reshape(-1).copy()


def clean_glb(in_path, out_path, keep_prim_fn, target_scale=1.0, max_tex_px=1024):
    with open(in_path, "rb") as f:
        magic, ver, length = struct.unpack("<4sII", f.read(12))
        clen, ctype = struct.unpack("<I4s", f.read(8))
        j = json.loads(f.read(clen))
        blen, btype = struct.unpack("<I4s", f.read(8))
        bin_data = f.read(blen)

    nodes = j.get("nodes", [])
    mats = j.get("materials", [])
    world = [None] * len(nodes)

    def dfs(ni, pM):
        M = pM @ node_local(nodes[ni])
        world[ni] = M
        for c in nodes[ni].get("children", []):
            dfs(c, M)

    for r in j["scenes"][j.get("scene", 0)]["nodes"]:
        dfs(r, np.eye(4))

    # Pass 1: filter & bake world positions/normals/UVs/indices grouped by material index
    by_mat = {}  # old_mat_idx -> list of (pos_f32, norm_f32, uv_f32, idx_u32)
    used_mats = set()
    kept_tris = 0
    dropped_tris = 0

    for ni, n in enumerate(nodes):
        if "mesh" not in n or world[ni] is None:
            continue
        M = world[ni]
        R = M[:3, :3]
        det = float(np.linalg.det(R))
        nrm_M = np.linalg.inv(R).T if abs(det) > 1e-12 else R
        mesh = j["meshes"][n["mesh"]]
        nname = n.get("name", "")
        for prim in mesh["primitives"]:
            if prim.get("mode", 4) != 4:
                continue
            attrs = prim["attributes"]
            if "POSITION" not in attrs:
                continue
            pos = read_acc(j, bin_data, attrs["POSITION"]).astype(np.float64)
            pw = (pos @ R.T) + M[:3, 3]
            mn, mx = pw.min(axis=0), pw.max(axis=0)
            mi = prim.get("material", -1)
            mname = mats[mi].get("name", f"mat_{mi}") if 0 <= mi < len(mats) else "NO_MAT"

            if "indices" in prim:
                idxs = read_acc(j, bin_data, prim["indices"]).astype(np.uint32)
            else:
                idxs = np.arange(len(pos), dtype=np.uint32)
            ntris = len(idxs) // 3

            if not keep_prim_fn(nname, mname, mi, mn, mx, ntris):
                dropped_tris += ntris
                continue

            if "NORMAL" in attrs:
                nrm = read_acc(j, bin_data, attrs["NORMAL"]).astype(np.float64)
                nw = nrm @ nrm_M.T
                nl = np.linalg.norm(nw, axis=1, keepdims=True)
                nw = np.divide(nw, np.where(nl > 1e-8, nl, 1.0))
            else:
                nw = np.tile(np.array([0.0, 1.0, 0.0]), (len(pos), 1))

            if "TEXCOORD_0" in attrs:
                uv = read_acc(j, bin_data, attrs["TEXCOORD_0"]).astype(np.float32)
            else:
                uv = np.zeros((len(pos), 2), dtype=np.float32)

            if det < 0:
                idxs = idxs.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1)

            by_mat.setdefault(mi, []).append((pw, nw.astype(np.float32), uv, idxs))
            if mi >= 0:
                used_mats.add(mi)
            kept_tris += ntris

    if not by_mat:
        raise RuntimeError(f"All geometry filtered out for {in_path}!")

    # Compute exact combined bounds -> center X/Z, ground Y_min=0, apply target_scale
    all_mn = np.array([1e18, 1e18, 1e18])
    all_mx = np.array([-1e18, -1e18, -1e18])
    for parts in by_mat.values():
        for pw, _, _, _ in parts:
            all_mn = np.minimum(all_mn, pw.min(axis=0))
            all_mx = np.maximum(all_mx, pw.max(axis=0))

    cx = 0.5 * (all_mn[0] + all_mx[0])
    y0 = all_mn[1]
    cz = 0.5 * (all_mn[2] + all_mx[2])
    shift = np.array([cx, y0, cz], dtype=np.float64)
    final_sz = (all_mx - all_mn) * target_scale

    # Remap used materials, textures, samplers, and downscale used images <= max_tex_px
    old_textures = j.get("textures", [])
    old_images = j.get("images", [])
    old_samplers = j.get("samplers", [])

    mat_remap = {}
    new_mats = []
    tex_remap = {}
    new_textures = []
    img_remap = {}
    new_images = []
    new_bvs = []
    bin_chunks = bytearray()

    def pad4():
        rem = len(bin_chunks) % 4
        if rem:
            bin_chunks.extend(b"\x00" * (4 - rem))

    def append_bv(data_bytes, target=None):
        pad4()
        off = len(bin_chunks)
        bin_chunks.extend(data_bytes)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data_bytes)}
        if target is not None:
            bv["target"] = target
        idx = len(new_bvs)
        new_bvs.append(bv)
        return idx

    def remap_image(old_img_idx):
        if old_img_idx in img_remap:
            return img_remap[old_img_idx]
        im_def = old_images[old_img_idx]
        raw_bytes = None
        mime = im_def.get("mimeType", "image/png")
        if "bufferView" in im_def:
            bv = j["bufferViews"][im_def["bufferView"]]
            off = bv.get("byteOffset", 0)
            raw_bytes = bin_data[off:off + bv["byteLength"]]
        if raw_bytes is None:
            return None
        try:
            pil = Image.open(io.BytesIO(raw_bytes))
            w, h = pil.size
            if max(w, h) > max_tex_px:
                s = max_tex_px / float(max(w, h))
                pil = pil.resize((max(4, int(round(w * s))), max(4, int(round(h * s)))), Image.LANCZOS)
            buf = io.BytesIO()
            if pil.mode in ("RGBA", "LA") or "transparency" in pil.info:
                pil.convert("RGBA").save(buf, format="PNG", optimize=True)
                mime = "image/png"
            else:
                pil.convert("RGB").save(buf, format="JPEG", quality=88)
                mime = "image/jpeg"
            out_bytes = buf.getvalue()
        except Exception:
            out_bytes = raw_bytes
        bv_idx = append_bv(out_bytes)
        new_idx = len(new_images)
        new_images.append({"bufferView": bv_idx, "mimeType": mime})
        img_remap[old_img_idx] = new_idx
        return new_idx

    def remap_tex(old_tex_idx):
        if old_tex_idx in tex_remap:
            return tex_remap[old_tex_idx]
        td = dict(old_textures[old_tex_idx])
        if "source" in td:
            ns = remap_image(td["source"])
            if ns is None:
                return None
            td["source"] = ns
        new_idx = len(new_textures)
        new_textures.append(td)
        tex_remap[old_tex_idx] = new_idx
        return new_idx

    def patch_tex_refs(obj):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k == "index" and isinstance(v, int) and ("texCoord" in obj or "scale" in obj or "strength" in obj or len(obj) <= 3):
                    nt = remap_tex(v)
                    if nt is not None:
                        out[k] = nt
                else:
                    out[k] = patch_tex_refs(v)
            return out
        elif isinstance(obj, list):
            return [patch_tex_refs(x) for x in obj]
        return obj

    for old_mi in sorted(used_mats):
        mcopy = json.loads(json.dumps(mats[old_mi]))
        # Strip unsupported extensions cleanly
        mcopy.pop("extensions", None)
        for tex_key in ("normalTexture", "occlusionTexture", "emissiveTexture"):
            if tex_key in mcopy and isinstance(mcopy[tex_key], dict) and "index" in mcopy[tex_key]:
                nt = remap_tex(mcopy[tex_key]["index"])
                if nt is not None:
                    mcopy[tex_key]["index"] = nt
                else:
                    del mcopy[tex_key]
        pbr = mcopy.get("pbrMetallicRoughness", {})
        for tex_key in ("baseColorTexture", "metallicRoughnessTexture"):
            if tex_key in pbr and isinstance(pbr[tex_key], dict) and "index" in pbr[tex_key]:
                nt = remap_tex(pbr[tex_key]["index"])
                if nt is not None:
                    pbr[tex_key]["index"] = nt
                else:
                    del pbr[tex_key]
        mat_remap[old_mi] = len(new_mats)
        new_mats.append(mcopy)

    # Build combined single mesh with 1 primitive per kept material
    new_accessors = []
    new_prims = []

    for old_mi, parts in sorted(by_mat.items(), key=lambda kv: kv[0]):
        pos_list, nrm_list, uv_list, idx_list = [], [], [], []
        v_off = 0
        for pw, nw, uv, idxs in parts:
            p_adj = ((pw - shift) * target_scale).astype(np.float32)
            pos_list.append(p_adj)
            nrm_list.append(nw)
            uv_list.append(uv)
            idx_list.append(idxs + v_off)
            v_off += len(p_adj)
        P = np.concatenate(pos_list, axis=0)
        N = np.concatenate(nrm_list, axis=0)
        U = np.concatenate(uv_list, axis=0)
        I = np.concatenate(idx_list, axis=0).astype(np.uint32)

        bv_p = append_bv(P.tobytes(), target=34962)
        acc_p = len(new_accessors)
        new_accessors.append({
            "bufferView": bv_p, "componentType": 5126, "count": len(P), "type": "VEC3",
            "min": P.min(axis=0).tolist(), "max": P.max(axis=0).tolist(),
        })
        bv_n = append_bv(N.tobytes(), target=34962)
        acc_n = len(new_accessors)
        new_accessors.append({
            "bufferView": bv_n, "componentType": 5126, "count": len(N), "type": "VEC3",
        })
        bv_u = append_bv(U.tobytes(), target=34962)
        acc_u = len(new_accessors)
        new_accessors.append({
            "bufferView": bv_u, "componentType": 5126, "count": len(U), "type": "VEC2",
        })
        bv_i = append_bv(I.tobytes(), target=34963)
        acc_i = len(new_accessors)
        new_accessors.append({
            "bufferView": bv_i, "componentType": 5125, "count": len(I), "type": "SCALAR",
        })

        prim_def = {
            "attributes": {"POSITION": acc_p, "NORMAL": acc_n, "TEXCOORD_0": acc_u},
            "indices": acc_i,
            "mode": 4,
        }
        if old_mi in mat_remap:
            prim_def["material"] = mat_remap[old_mi]
        new_prims.append(prim_def)

    pad4()
    out_json = {
        "asset": {"version": "2.0", "generator": "NZ-DRIVE Fab Cleaner"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": os.path.splitext(os.path.basename(out_path))[0], "mesh": 0}],
        "meshes": [{"name": os.path.splitext(os.path.basename(out_path))[0], "primitives": new_prims}],
        "accessors": new_accessors,
        "bufferViews": new_bvs,
        "buffers": [{"byteLength": len(bin_chunks)}],
    }
    if new_mats:
        out_json["materials"] = new_mats
    if new_textures:
        out_json["textures"] = new_textures
    if new_images:
        out_json["images"] = new_images
    if old_samplers:
        out_json["samplers"] = old_samplers

    j_bytes = json.dumps(out_json, separators=(",", ":")).encode("utf-8")
    while len(j_bytes) % 4 != 0:
        j_bytes += b" "

    total_len = 12 + 8 + len(j_bytes) + 8 + len(bin_chunks)
    with open(out_path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total_len))
        f.write(struct.pack("<I4s", len(j_bytes), b"JSON"))
        f.write(j_bytes)
        f.write(struct.pack("<I4s", len(bin_chunks), b"BIN\x00"))
        f.write(bin_chunks)

    mb = os.path.getsize(out_path) / (1024 * 1024)
    print(
        f"[OK] {os.path.basename(out_path):28s} | {mb:5.1f} MB | tris={kept_tris:7,d} (dropped {dropped_tris:7,d}) "
        f"| mats={len(new_mats):2d} imgs={len(new_images):2d} | size(X,H,Z)=({final_sz[0]:.2f}m, {final_sz[1]:.2f}m, {final_sz[2]:.2f}m)"
    )


def main():
    # 1. Mini modern house -> sleek cedar & stone NZ mono-pitch pavilion (scale 3.2x -> 12.1m x 4.7m x 13.3m)
    clean_glb(
        os.path.join(IN_DIR, "mini_modern_house.glb"),
        os.path.join(OUT_DIR, "SM_NZFab_MiniModern.glb"),
        keep_prim_fn=lambda n, m, mi, mn, mx, nt: True,
        target_scale=3.20,
        max_tex_px=1024,
    )

    # 2. Wooden cottage -> strip outer picket fence & detached rock path (8.7m x 6.4m x 9.3m)
    clean_glb(
        os.path.join(IN_DIR, "wooden_cottage.glb"),
        os.path.join(OUT_DIR, "SM_NZFab_WoodenCottage.glb"),
        keep_prim_fn=lambda n, m, mi, mn, mx, nt: m not in ("Wooden_CottageFench", "Wooden_CottageFloor_Rock"),
        target_scale=1.15,
        max_tex_px=512,
    )

    # 3. Modern building -> strip outer perimeter wall (Line069) & front gate bars (Material_9 / z > 6.0)
    def keep_hotel(n, m, mi, mn, mx, nt):
        if m == "Material_9":
            return False
        if "Line069" in n:
            return False
        if mn[0] < -12.5 or mx[0] > 11.5 or mn[2] < -6.5 or mx[2] > 6.2:
            return False
        return True

    clean_glb(
        os.path.join(IN_DIR, "modern_building.glb"),
        os.path.join(OUT_DIR, "SM_NZFab_ModernHotel.glb"),
        keep_prim_fn=keep_hotel,
        target_scale=0.88,
        max_tex_px=1024,
    )

    # 4. Contemporary villa -> strip ALL trees/plants/car/bike/lawn/driveway/perimeter walls!
    DROP_VILLA_MATS = {
        "Grass_3", "Bricks_cobblestone", "Earth_-_Brown", "Poured_concrete_01",
        "Paint_-_Golden_Beige", "WorldGridMaterial", "VehicleMaterial",
    }

    def keep_villa(n, m, mi, mn, mx, nt):
        if mi < 66:
            return False
        if m in DROP_VILLA_MATS:
            return False
        if n.startswith("TR_") or n.startswith("SLA_-_020_3") or n.startswith("SW_-_222") or n.startswith("SW_-_224") or n.startswith("SW_-_225") or n.startswith("SW_-_216"):
            return False
        # Strictly inside the main house architectural footprint!
        if mn[0] < -10.5 or mx[0] > 8.5 or mn[2] < -9.5 or mx[2] > 5.8:
            return False
        return True

    clean_glb(
        os.path.join(IN_DIR, "contemporary_villa.glb"),
        os.path.join(OUT_DIR, "SM_NZFab_AlpineVilla.glb"),
        keep_prim_fn=keep_villa,
        target_scale=0.95,
        max_tex_px=512,
    )


if __name__ == "__main__":
    main()
