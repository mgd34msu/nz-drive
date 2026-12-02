#!/usr/bin/env python3
"""
NZ-DRIVE 50-Prefab True 3D Nanite Southern New Zealand Architectural Library
Generates 50 genuinely distinct, high-detail Nanite-ready 3D Southern NZ buildings (.OBJ)
across 5 authentic Wakatipu Basin / Central Otago architectural families:
  1. 10 Queenstown Alpine Chalets & Ski Lodges       (SM_NZArch_Chalet_01 .. 10)
  2. 12 Modern Queenstown / Frankton / Remarkables   (SM_NZArch_Modern_01 .. 12)
  3.  8 Arrowtown & Central Otago Heritage Cottages  (SM_NZArch_Heritage_01 .. 08)
  4.  6 Queenstown Hill Townhouses & Duplexes        (SM_NZArch_Townhouse_01 .. 06)
  5. 14 CBD, Five Mile, Arrowtown Shops, Hotels & Airport Hangars (SM_NZArch_Comm_01 .. 14)

Every single one of the 50 prefabs features real Nanite 3D geometry:
  - Truly carved -24cm recessed window & door openings + extruded aluminum frames, mullions, sills & rain drip flashings
  - Reflective double-glazed glass + interior pelmet depth
  - Physical 3D standing-seam Colorsteel roof ribs, rain gutters, corner downpipes, warm timber soffits & fascia
  - Authentic 3D balconies, glass balustrades, cantilevered decks, heritage verandas, Otago schist stone chimneys,
    entry steps, exterior wall sconces, cantilevered NZ footpath canopies, timber louver fins & rooftop plant!
  - Uses ONLY real 1K CC0 Poly Haven photogrammetry PBR materials + UE5 PerInstanceRandom color palettes!
"""

import json
import math
import os

OUT_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/arch_prefabs"
CATALOG_JSON = "/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData/arch_prefabs_catalog.json"
os.makedirs(OUT_DIR, exist_ok=True)


class ArchBuilder:
    """Clean 3D architectural geometry builder with world-scale triplanar UVs (240cm/tile)
    and exact UE5 OBJ coordinate export (negating Y & reversing winding so all normals face 100% outward!)."""

    def __init__(self, uv_scale_cm=240.0):
        self.uv_scale = uv_scale_cm
        self.verts = []
        self.uvs = []
        self.norms = []
        self.groups = {}

    def add_quad(self, p0, p1, p2, p3, mat, uv_scale=None):
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p3[0] - p0[0], p3[1] - p0[1], p3[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nl = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nl < 1e-4:
            return
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        sc = uv_scale if uv_scale else self.uv_scale
        pts = (p0, p1, p2, p3)
        anx, any_, anz = abs(nx), abs(ny), abs(nz)
        if anz >= anx and anz >= any_:
            q_uvs = [(p[0] / sc, p[1] / sc) for p in pts]
        elif anx >= any_:
            q_uvs = [(p[1] / sc, p[2] / sc) for p in pts]
        else:
            q_uvs = [(p[0] / sc, p[2] / sc) for p in pts]
        b = len(self.verts) + 1
        self.verts.extend(pts)
        self.uvs.extend(q_uvs)
        self.norms.extend([(nx, ny, nz)] * 4)
        fl = self.groups.setdefault(mat, [])
        fl.append((b, b + 1, b + 2))
        fl.append((b, b + 2, b + 3))

    def add_tri(self, p0, p1, p2, mat, uv_scale=None):
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nl = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nl < 1e-4:
            return
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        sc = uv_scale if uv_scale else self.uv_scale
        pts = (p0, p1, p2)
        anx, any_, anz = abs(nx), abs(ny), abs(nz)
        if anz >= anx and anz >= any_:
            t_uvs = [(p[0] / sc, p[1] / sc) for p in pts]
        elif anx >= any_:
            t_uvs = [(p[1] / sc, p[2] / sc) for p in pts]
        else:
            t_uvs = [(p[0] / sc, p[2] / sc) for p in pts]
        b = len(self.verts) + 1
        self.verts.extend(pts)
        self.uvs.extend(t_uvs)
        self.norms.extend([(nx, ny, nz)] * 3)
        self.groups.setdefault(mat, []).append((b, b + 1, b + 2))

    def add_box(self, x0, x1, y0, y1, z0, z1, mat, skip_bottom=False, uv_scale=None):
        if x1 <= x0 + 0.2 or y1 <= y0 + 0.2 or z1 <= z0 + 0.2:
            return
        self.add_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), mat, uv_scale=uv_scale)
        if not skip_bottom:
            self.add_quad((x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0), mat, uv_scale=uv_scale)
        self.add_quad((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), mat, uv_scale=uv_scale)
        self.add_quad((x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1), mat, uv_scale=uv_scale)
        self.add_quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), mat, uv_scale=uv_scale)
        self.add_quad((x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1), mat, uv_scale=uv_scale)

    def add_wall_facade(self, face, c_fixed, u0, u1, z0, z1, mat_wall, openings=None, recess=24.0, frame_mat="Mat_DarkMetal"):
        if not openings:
            openings = []
        ops = sorted(openings, key=lambda o: o["u0"])

        def pt(u, d_in, z):
            if face == "-y":
                return (u, c_fixed + d_in, z)
            elif face == "+y":
                return (u, c_fixed - d_in, z)
            elif face == "+x":
                return (c_fixed - d_in, u, z)
            else:
                return (c_fixed + d_in, u, z)

        def emit_outward(ua, ub, za, zb, d_in, mat):
            if ub <= ua + 0.5 or zb <= za + 0.5:
                return
            if face in ("-y", "+x"):
                self.add_quad(pt(ua, d_in, za), pt(ub, d_in, za), pt(ub, d_in, zb), pt(ua, d_in, zb), mat)
            else:
                self.add_quad(pt(ub, d_in, za), pt(ua, d_in, za), pt(ua, d_in, zb), pt(ub, d_in, zb), mat)

        def emit_box_local(ua, ub, d0, d1, za, zb, mat):
            p_a = pt(ua, d0, za)
            p_b = pt(ub, d1, zb)
            self.add_box(
                min(p_a[0], p_b[0]), max(p_a[0], p_b[0]),
                min(p_a[1], p_b[1]), max(p_a[1], p_b[1]),
                min(p_a[2], p_b[2]), max(p_a[2], p_b[2]),
                mat,
            )

        cur_u = u0
        for op in ops:
            ou0 = max(cur_u, op["u0"])
            ou1 = min(u1, op["u1"])
            oz0 = max(z0, op["z0"])
            oz1 = min(z1, op["z1"])
            if ou1 <= ou0 + 18.0 or oz1 <= oz0 + 18.0:
                continue
            emit_outward(cur_u, ou0, z0, z1, 0.0, mat_wall)
            emit_outward(ou0, ou1, z0, oz0, 0.0, mat_wall)
            emit_outward(ou0, ou1, oz1, z1, 0.0, mat_wall)

            # Deep 3D alcove reveals
            emit_box_local(ou0 - 2.0, ou0 + 3.0, 0.0, recess, oz0, oz1, mat_wall)
            emit_box_local(ou1 - 3.0, ou1 + 2.0, 0.0, recess, oz0, oz1, mat_wall)
            emit_box_local(ou0, ou1, 0.0, recess, oz1 - 3.0, oz1 + 2.0, mat_wall)
            emit_box_local(ou0, ou1, 0.0, recess, oz0 - 2.0, oz0 + 3.0, mat_wall)

            kind = op.get("kind", "window")
            if kind == "garage":
                emit_outward(ou0 + 4.0, ou1 - 4.0, oz0 + 2.0, oz1 - 4.0, recess - 4.0, "Mat_Timber")
                for gz in range(int(oz0 + 44), int(oz1 - 18), 48):
                    emit_box_local(ou0 + 4.0, ou1 - 4.0, recess - 7.0, recess - 3.0, gz, gz + 5.0, frame_mat)
                emit_box_local(ou0, ou0 + 8.0, 4.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou1 - 8.0, ou1, 4.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou0, ou1, 4.0, recess, oz1 - 8.0, oz1, frame_mat)
            elif kind == "door":
                fw = 7.0
                emit_box_local(ou0, ou0 + fw, 5.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou1 - fw, ou1, 5.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou0, ou1, 5.0, recess, oz1 - fw, oz1, frame_mat)
                emit_outward(ou0 + fw, ou1 - fw, oz0, oz1 - fw, recess - 5.0, "Mat_Timber")
                emit_box_local(ou1 - 24.0, ou1 - 20.0, recess - 12.0, recess - 4.0, oz0 + 90.0, oz0 + 165.0, frame_mat)
                # Sconce lights + stone entry doorstep
                if u1 - ou1 > 30.0:
                    emit_box_local(ou1 + 12.0, ou1 + 24.0, -13.0, 0.0, oz0 + 145.0, oz0 + 178.0, frame_mat)
                if ou0 - u0 > 30.0:
                    emit_box_local(ou0 - 24.0, ou0 - 12.0, -13.0, 0.0, oz0 + 145.0, oz0 + 178.0, frame_mat)
                emit_box_local(ou0 - 14.0, ou1 + 14.0, -48.0, 4.0, oz0 - 16.0, oz0 + 2.0, "Mat_Stone")
            else:
                fw = 7.5
                f_d0 = recess - 11.0
                f_d1 = recess + 2.0
                emit_box_local(ou0, ou0 + fw, f_d0, f_d1, oz0, oz1, frame_mat)
                emit_box_local(ou1 - fw, ou1, f_d0, f_d1, oz0, oz1, frame_mat)
                emit_box_local(ou0, ou1, f_d0, f_d1, oz0, oz0 + fw, frame_mat)
                emit_box_local(ou0, ou1, f_d0, f_d1, oz1 - fw, oz1, frame_mat)
                if kind == "window":
                    emit_box_local(ou0 - 5.0, ou1 + 5.0, -7.0, recess, oz0 - 4.0, oz0 + 4.0, frame_mat)
                    emit_box_local(ou0 - 4.0, ou1 + 4.0, -5.0, 2.0, oz1 - 2.0, oz1 + 5.5, frame_mat)
                mulls = op.get("mullions", max(1, int((ou1 - ou0) / 115.0) - 1))
                for mi in range(1, mulls + 1):
                    mu = ou0 + (ou1 - ou0) * (mi / float(mulls + 1))
                    emit_box_local(mu - 3.2, mu + 3.2, f_d0 + 0.5, f_d1, oz0 + fw, oz1 - fw, frame_mat)
                if (oz1 - oz0) > 180.0:
                    tz = oz1 - 56.0
                    emit_box_local(ou0 + fw, ou1 - fw, f_d0 + 0.5, f_d1, tz - 3.2, tz + 3.2, frame_mat)
                emit_box_local(ou0 + fw, ou1 - fw, recess + 2.0, recess + 12.0, oz1 - 26.0, oz1 - fw, "Mat_Interior")
                emit_outward(ou0 + fw - 1.0, ou1 - fw + 1.0, oz0 + fw - 1.0, oz1 - fw + 1.0, recess - 4.0, "Mat_ArchGlass")
                emit_outward(ou0 + 2.0, ou1 - 2.0, oz0 + 2.0, oz1 - 2.0, recess + 14.0, "Mat_Interior")
            cur_u = ou1
        emit_outward(cur_u, u1, z0, z1, 0.0, mat_wall)

    def add_story_box(self, x0, x1, y0, y1, z0, z1, mat_wall, front_ops=None, back_ops=None, right_ops=None, left_ops=None, recess=24.0):
        """Convenience: build all 4 exterior walls of a story with automatic clean windows if None passed."""
        w_x = x1 - x0
        w_y = y1 - y0
        h = z1 - z0
        def auto_win(a, b, bay=340.0):
            span = b - a
            if span < 260.0:
                return []
            cnt = max(1, int((span - 120.0) / bay))
            step = (span - 140.0) / cnt
            out = []
            for i in range(cnt):
                wa = a + 70.0 + i * step + 32.0
                wb = a + 70.0 + (i + 1) * step - 32.0
                if wb - wa > 90.0:
                    out.append({"u0": wa, "u1": wb, "z0": z0 + min(75.0, h * 0.24), "z1": z1 - min(55.0, h * 0.18), "kind": "window"})
            return out

        self.add_wall_facade("-y", y0, x0, x1, z0, z1, mat_wall, auto_win(x0, x1) if front_ops is None else front_ops, recess=recess)
        self.add_wall_facade("+y", y1, x0, x1, z0, z1, mat_wall, auto_win(x0, x1) if back_ops is None else back_ops, recess=recess)
        self.add_wall_facade("+x", x1, y0, y1, z0, z1, mat_wall, auto_win(y0, y1) if right_ops is None else right_ops, recess=recess)
        self.add_wall_facade("-x", x0, y0, y1, z0, z1, mat_wall, auto_win(y0, y1) if left_ops is None else left_ops, recess=recess)

    def add_gable_roof(self, x0, x1, y0, y1, z_eave, ridge_h, overhang=75.0, axis="x",
                       mat_roof="Mat_Roof", mat_soffit="Mat_Timber", mat_trim="Mat_DarkMetal", mat_gable="Mat_Cedar", ribs=True):
        thick = 18.0
        ox0, ox1 = x0 - overhang, x1 + overhang
        oy0, oy1 = y0 - overhang, y1 + overhang
        if axis == "x":
            ym = 0.5 * (y0 + y1)
            zr = z_eave + ridge_h
            slope = ridge_h / max(1.0, (y1 - y0) * 0.5)
            ze_out = z_eave - slope * overhang

            p00, p10 = (ox0, oy0, ze_out + thick), (ox1, oy0, ze_out + thick)
            p11, p01 = (ox1, ym, zr + thick), (ox0, ym, zr + thick)
            self.add_quad(p00, p10, p11, p01, mat_roof)
            u00, u10 = (ox0, oy0, ze_out), (ox1, oy0, ze_out)
            u11, u01 = (ox1, ym, zr), (ox0, ym, zr)
            self.add_quad(u01, u11, u10, u00, mat_soffit)
            self.add_quad(u00, u10, p10, p00, mat_trim)

            q00, q10 = (ox0, ym, zr + thick), (ox1, ym, zr + thick)
            q11, q01 = (ox1, oy1, ze_out + thick), (ox0, oy1, ze_out + thick)
            self.add_quad(q00, q10, q11, q01, mat_roof)
            v00, v10 = (ox0, ym, zr), (ox1, ym, zr)
            v11, v01 = (ox1, oy1, ze_out), (ox0, oy1, ze_out)
            self.add_quad(v01, v11, v10, v00, mat_soffit)
            self.add_quad(v11, v01, q01, q11, mat_trim)

            self.add_quad(u00, p00, p01, u01, mat_trim)
            self.add_quad(v00, q00, q01, v01, mat_trim)
            self.add_quad(u11, p11, p10, u10, mat_trim)
            self.add_quad(v11, q11, q10, v10, mat_trim)
            self.add_box(ox0 - 2.0, ox1 + 2.0, ym - 12.0, ym + 12.0, zr + thick - 2.0, zr + thick + 10.0, mat_trim)

            if ribs:
                rx = ox0 + 36.0
                while rx < ox1 - 30.0:
                    self.add_quad((rx - 2.0, oy0, ze_out + thick + 4.5), (rx + 2.0, oy0, ze_out + thick + 4.5), (rx + 2.0, ym, zr + thick + 4.5), (rx - 2.0, ym, zr + thick + 4.5), mat_trim)
                    self.add_quad((rx + 2.0, oy0, ze_out + thick), (rx + 2.0, ym, zr + thick), (rx + 2.0, ym, zr + thick + 4.5), (rx + 2.0, oy0, ze_out + thick + 4.5), mat_trim)
                    self.add_quad((rx - 2.0, ym, zr + thick + 4.5), (rx + 2.0, ym, zr + thick + 4.5), (rx + 2.0, oy1, ze_out + thick + 4.5), (rx - 2.0, oy1, ze_out + thick + 4.5), mat_trim)
                    self.add_quad((rx + 2.0, ym, zr + thick), (rx + 2.0, oy1, ze_out + thick), (rx + 2.0, oy1, ze_out + thick + 4.5), (rx + 2.0, ym, zr + thick + 4.5), mat_trim)
                    rx += 68.0
            # Rain gutters & corner downpipes
            self.add_box(ox0 - 3.0, ox1 + 3.0, oy0 - 13.0, oy0 + 1.0, ze_out - 2.0, ze_out + 12.0, mat_trim)
            self.add_box(ox0 - 3.0, ox1 + 3.0, oy1 - 1.0, oy1 + 13.0, ze_out - 2.0, ze_out + 12.0, mat_trim)
            for dpx in (x0 + 8.0, x1 - 8.0):
                self.add_box(dpx - 4.5, dpx + 4.5, y0 - 11.0, y0 - 1.0, 0.0, ze_out + 2.0, mat_trim)
                self.add_box(dpx - 4.5, dpx + 4.5, y1 + 1.0, y1 + 11.0, 0.0, ze_out + 2.0, mat_trim)

            self.add_tri((x0, y1, z_eave), (x0, y0, z_eave), (x0, ym, zr + 4.0), mat_gable)
            self.add_tri((x1, y0, z_eave), (x1, y1, z_eave), (x1, ym, zr + 4.0), mat_gable)
        else:
            xm = 0.5 * (x0 + x1)
            zr = z_eave + ridge_h
            slope = ridge_h / max(1.0, (x1 - x0) * 0.5)
            ze_out = z_eave - slope * overhang

            self.add_quad((ox0, oy1, ze_out + thick), (ox0, oy0, ze_out + thick), (xm, oy0, zr + thick), (xm, oy1, zr + thick), mat_roof)
            self.add_quad((xm, oy1, zr), (xm, oy0, zr), (ox0, oy0, ze_out), (ox0, oy1, ze_out), mat_soffit)
            self.add_quad((ox0, oy1, ze_out), (ox0, oy0, ze_out), (ox0, oy0, ze_out + thick), (ox0, oy1, ze_out + thick), mat_trim)
            self.add_quad((xm, oy1, zr + thick), (xm, oy0, zr + thick), (ox1, oy0, ze_out + thick), (ox1, oy1, ze_out + thick), mat_roof)
            self.add_quad((ox1, oy1, ze_out), (ox1, oy0, ze_out), (xm, oy0, zr), (xm, oy1, zr), mat_soffit)
            self.add_quad((ox1, oy0, ze_out), (ox1, oy1, ze_out), (ox1, oy1, ze_out + thick), (ox1, oy0, ze_out + thick), mat_trim)
            self.add_box(xm - 12.0, xm + 12.0, oy0 - 2.0, oy1 + 2.0, zr + thick - 2.0, zr + thick + 10.0, mat_trim)
            self.add_box(ox0 - 13.0, ox0 + 1.0, oy0 - 3.0, oy1 + 3.0, ze_out - 2.0, ze_out + 12.0, mat_trim)
            self.add_box(ox1 - 1.0, ox1 + 13.0, oy0 - 3.0, oy1 + 3.0, ze_out - 2.0, ze_out + 12.0, mat_trim)
            self.add_tri((x0, y0, z_eave), (x1, y0, z_eave), (xm, y0, zr + 4.0), mat_gable)
            self.add_tri((x1, y1, z_eave), (x0, y1, z_eave), (xm, y1, zr + 4.0), mat_gable)

    def add_hipped_roof(self, x0, x1, y0, y1, z_eave, ridge_h, overhang=70.0,
                        mat_roof="Mat_Roof", mat_soffit="Mat_Timber", mat_trim="Mat_DarkMetal"):
        """True 3D hipped Colorsteel roof with overhanging timber soffits, dark fascia & ridge cap!"""
        ox0, ox1 = x0 - overhang, x1 + overhang
        oy0, oy1 = y0 - overhang, y1 + overhang
        lx, ly = ox1 - ox0, oy1 - oy0
        ym = 0.5 * (oy0 + oy1)
        xm = 0.5 * (ox0 + ox1)
        inset = min(lx, ly) * 0.42
        zr = z_eave + ridge_h
        # Horizontal soffit & fascia ring
        self.add_box(ox0, ox1, oy0, oy1, z_eave - 14.0, z_eave + 4.0, mat_trim)
        self.add_quad((ox0, oy1, z_eave - 15.0), (ox1, oy1, z_eave - 15.0), (ox1, oy0, z_eave - 15.0), (ox0, oy0, z_eave - 15.0), mat_soffit)
        if lx >= ly:
            rx0, rx1 = ox0 + inset, ox1 - inset
            self.add_quad((ox0, oy0, z_eave + 4.0), (ox1, oy0, z_eave + 4.0), (rx1, ym, zr), (rx0, ym, zr), mat_roof)
            self.add_quad((ox1, oy1, z_eave + 4.0), (ox0, oy1, z_eave + 4.0), (rx0, ym, zr), (rx1, ym, zr), mat_roof)
            self.add_tri((ox0, oy1, z_eave + 4.0), (ox0, oy0, z_eave + 4.0), (rx0, ym, zr), mat_roof)
            self.add_tri((ox1, oy0, z_eave + 4.0), (ox1, oy1, z_eave + 4.0), (rx1, ym, zr), mat_roof)
            self.add_box(rx0 - 8.0, rx1 + 8.0, ym - 10.0, ym + 10.0, zr - 2.0, zr + 10.0, mat_trim)
        else:
            ry0, ry1 = oy0 + inset, oy1 - inset
            self.add_quad((ox0, oy1, z_eave + 4.0), (ox0, oy0, z_eave + 4.0), (xm, ry0, zr), (xm, ry1, zr), mat_roof)
            self.add_quad((ox1, oy0, z_eave + 4.0), (ox1, oy1, z_eave + 4.0), (xm, ry1, zr), (xm, ry0, zr), mat_roof)
            self.add_tri((ox0, oy0, z_eave + 4.0), (ox1, oy0, z_eave + 4.0), (xm, ry0, zr), mat_roof)
            self.add_tri((ox1, oy1, z_eave + 4.0), (ox0, oy1, z_eave + 4.0), (xm, ry1, zr), mat_roof)
            self.add_box(xm - 10.0, xm + 10.0, ry0 - 8.0, ry1 + 8.0, zr - 2.0, zr + 10.0, mat_trim)

    def add_monopitch_roof(self, x0, x1, y0, y1, z_front, z_back, overhang=80.0,
                           mat_roof="Mat_Roof", mat_soffit="Mat_Timber", mat_trim="Mat_DarkMetal", mat_wall="Mat_Plaster", ribs=True):
        thick = 20.0
        ox0, ox1 = x0 - overhang, x1 + overhang
        oy0, oy1 = y0 - overhang, y1 + overhang
        slope = (z_back - z_front) / max(1.0, (y1 - y0))
        zf_o = z_front - slope * overhang
        zb_o = z_back + slope * overhang

        self.add_quad((ox0, oy0, zf_o + thick), (ox1, oy0, zf_o + thick), (ox1, oy1, zb_o + thick), (ox0, oy1, zb_o + thick), mat_roof)
        self.add_quad((ox0, oy1, zb_o), (ox1, oy1, zb_o), (ox1, oy0, zf_o), (ox0, oy0, zf_o), mat_soffit)
        self.add_quad((ox0, oy0, zf_o), (ox1, oy0, zf_o), (ox1, oy0, zf_o + thick), (ox0, oy0, zf_o + thick), mat_trim)
        self.add_quad((ox1, oy1, zb_o), (ox0, oy1, zb_o), (ox0, oy1, zb_o + thick), (ox1, oy1, zb_o + thick), mat_trim)
        self.add_quad((ox0, oy1, zb_o), (ox0, oy0, zf_o), (ox0, oy0, zf_o + thick), (ox0, oy1, zb_o + thick), mat_trim)
        self.add_quad((ox1, oy0, zf_o), (ox1, oy1, zb_o), (ox1, oy1, zb_o + thick), (ox1, oy0, zf_o + thick), mat_trim)

        if ribs:
            rx = ox0 + 36.0
            while rx < ox1 - 30.0:
                self.add_quad((rx - 2.0, oy0, zf_o + thick + 4.5), (rx + 2.0, oy0, zf_o + thick + 4.5), (rx + 2.0, oy1, zb_o + thick + 4.5), (rx - 2.0, oy1, zb_o + thick + 4.5), mat_trim)
                self.add_quad((rx + 2.0, oy0, zf_o + thick), (rx + 2.0, oy1, zb_o + thick), (rx + 2.0, oy1, zb_o + thick + 4.5), (rx + 2.0, oy0, zf_o + thick + 4.5), mat_trim)
                rx += 68.0
        if zf_o <= zb_o:
            self.add_box(ox0 - 2.0, ox1 + 2.0, oy0 - 13.0, oy0 + 1.0, zf_o - 2.0, zf_o + 12.0, mat_trim)
            for dpx in (x0 + 8.0, x1 - 8.0):
                self.add_box(dpx - 4.5, dpx + 4.5, y0 - 11.0, y0 - 1.0, 0.0, zf_o + 2.0, mat_trim)
        else:
            self.add_box(ox0 - 2.0, ox1 + 2.0, oy1 - 1.0, oy1 + 13.0, zb_o - 2.0, zb_o + 12.0, mat_trim)
            for dpx in (x0 + 8.0, x1 - 8.0):
                self.add_box(dpx - 4.5, dpx + 4.5, y1 + 1.0, y1 + 11.0, 0.0, zb_o + 2.0, mat_trim)

        z_base = min(z_front, z_back)
        if z_back > z_front + 5.0:
            self.add_tri((x0, y1, z_base), (x0, y0, z_base), (x0, y1, z_back + 4.0), mat_wall)
            self.add_tri((x1, y0, z_base), (x1, y1, z_base), (x1, y1, z_back + 4.0), mat_wall)
            self.add_quad((x1, y1, z_base), (x0, y1, z_base), (x0, y1, z_back + 4.0), (x1, y1, z_back + 4.0), mat_wall)
        elif z_front > z_back + 5.0:
            self.add_tri((x0, y1, z_base), (x0, y0, z_base), (x0, y0, z_front + 4.0), mat_wall)
            self.add_tri((x1, y0, z_base), (x1, y1, z_base), (x1, y0, z_front + 4.0), mat_wall)
            self.add_quad((x0, y0, z_base), (x1, y0, z_base), (x1, y0, z_front + 4.0), (x0, y0, z_front + 4.0), mat_wall)

    def add_parapet_roof(self, x0, x1, y0, y1, z_top, par_h=75.0, mat_par="Mat_DarkMetal", hvac=True):
        self.add_box(x0, x1, y0, y1, z_top - 15.0, z_top + 10.0, "Mat_Roof")
        self.add_box(x0 - 10, x1 + 10, y0 - 10, y0 + 26, z_top, z_top + par_h, mat_par)
        self.add_box(x0 - 10, x1 + 10, y1 - 26, y1 + 10, z_top, z_top + par_h, mat_par)
        self.add_box(x0 - 10, x0 + 26, y0, y1, z_top, z_top + par_h, mat_par)
        self.add_box(x1 - 26, x1 + 10, y0, y1, z_top, z_top + par_h, mat_par)
        if hvac and (x1 - x0) > 900.0:
            xm, ym = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            self.add_box(xm - 260, xm - 60, ym - 80, ym + 110, z_top + 10, z_top + 125, "Mat_Concrete")
            self.add_box(xm + 80, xm + 240, ym - 60, ym + 90, z_top + 10, z_top + 110, "Mat_DarkMetal")

    def add_balcony(self, x0, x1, y0, y1, z_floor, post_z_bot=None):
        self.add_box(x0, x1, y0, y1, z_floor - 18.0, z_floor, "Mat_Timber")
        self.add_box(x0 - 2.0, x1 + 2.0, y0 - 2.0, y0 + 4.0, z_floor - 20.0, z_floor + 2.0, "Mat_DarkMetal")
        rh = 102.0
        self.add_box(x0 + 4.0, x1 - 4.0, y0 + 2.0, y0 + 5.0, z_floor + 4.0, z_floor + rh - 6.0, "Mat_ArchGlass")
        self.add_box(x0 + 2.0, x0 + 5.0, y0 + 4.0, y1 - 4.0, z_floor + 4.0, z_floor + rh - 6.0, "Mat_ArchGlass")
        self.add_box(x1 - 5.0, x1 - 2.0, y0 + 4.0, y1 - 4.0, z_floor + 4.0, z_floor + rh - 6.0, "Mat_ArchGlass")
        self.add_box(x0, x1, y0, y0 + 7.0, z_floor + rh - 6.0, z_floor + rh, "Mat_DarkMetal")
        self.add_box(x0, x0 + 7.0, y0, y1, z_floor + rh - 6.0, z_floor + rh, "Mat_DarkMetal")
        self.add_box(x1 - 7.0, x1, y0, y1, z_floor + rh - 6.0, z_floor + rh, "Mat_DarkMetal")
        for px in (x0 + 4.0, 0.5 * (x0 + x1), x1 - 4.0):
            self.add_box(px - 3.5, px + 3.5, y0 + 1.0, y0 + 8.0, z_floor, z_floor + rh, "Mat_DarkMetal")
        if post_z_bot is not None:
            for px in (x0 + 14.0, x1 - 14.0):
                self.add_box(px - 8.0, px + 8.0, y0 + 8.0, y0 + 24.0, post_z_bot, z_floor - 16.0, "Mat_DarkMetal")

    def add_veranda(self, x0, x1, y_wall, depth=195.0, z_eave=310.0, mat_post="Mat_Timber"):
        self.add_box(x0 - 5, x1 + 5, y_wall - depth, y_wall, -12.0, 14.0, "Mat_Timber")
        cnt = max(3, int((x1 - x0) / 260.0) + 1)
        for i in range(cnt):
            px = x0 + 18.0 + (x1 - x0 - 36.0) * (i / float(cnt - 1))
            self.add_box(px - 7.5, px + 7.5, y_wall - depth + 8.0, y_wall - depth + 23.0, 14.0, z_eave - 42.0, mat_post)
        self.add_monopitch_roof(x0, x1, y_wall - depth + 6.0, y_wall, z_eave - 46.0, z_eave, overhang=32.0, mat_wall="Mat_Plaster", ribs=False)

    def add_stone_chimney(self, cx, cy, z_bot, z_top, sx=135.0, sy=95.0):
        self.add_box(cx - sx * 0.5, cx + sx * 0.5, cy - sy * 0.5, cy + sy * 0.5, z_bot, z_top, "Mat_Stone", skip_bottom=True)
        self.add_box(cx - sx * 0.5 - 6.0, cx + sx * 0.5 + 6.0, cy - sy * 0.5 - 6.0, cy + sy * 0.5 + 6.0, z_top, z_top + 14.0, "Mat_DarkMetal")
        self.add_box(cx - 18.0, cx + 18.0, cy - 18.0, cy + 18.0, z_top + 14.0, z_top + 55.0, "Mat_DarkMetal")

    def export_obj(self, name):
        path = os.path.join(OUT_DIR, f"{name}.obj")
        total_tris = sum(len(fl) for fl in self.groups.values())
        with open(path, "w") as f:
            f.write(f"# NZ-DRIVE Nanite 3D Architectural Prefab: {name} ({total_tris} tris)\n")
            for x, y, z in self.verts:
                f.write(f"v {x:.2f} {-y:.2f} {z:.2f}\n")
            for u, v in self.uvs:
                f.write(f"vt {u:.4f} {v:.4f}\n")
            for nx, ny, nz in self.norms:
                f.write(f"vn {nx:.4f} {-ny:.4f} {nz:.4f}\n")
            for mat_name, flist in self.groups.items():
                if not flist:
                    continue
                f.write(f"usemtl {mat_name}\n")
                for a, b, c in flist:
                    f.write(f"f {a}/{a}/{a} {c}/{c}/{c} {b}/{b}/{b}\n")
        return total_tris


CATALOG = []


def register(name, cat, lx, ly, builder):
    tris = builder.export_obj(name)
    rad = math.hypot(lx * 0.5, ly * 0.5)
    CATALOG.append({
        "name": name,
        "category": cat,
        "length_cm": round(lx, 1),
        "width_cm": round(ly, 1),
        "radius_cm": round(rad, 1),
        "tris": tris,
    })


# ==============================================================================
# FAMILY 1: 10 QUEENSTOWN ALPINE CHALETS & SKI LODGES (SM_NZArch_Chalet_01..10)
# ==============================================================================
def build_chalets():
    specs = [
        # (idx, lx, ly, stories, m_low, m_up, roof, ridge_h, balcony, chimney_side, wing_mode)
        (1,  1320, 960, 2, "Mat_Stone",   "Mat_Cedar",   "gable_x",   250, "right", "+x", "none"),
        (2,  1480, 980, 2, "Mat_Stone",   "Mat_Plaster", "gable_x",   290, "full",  "-x", "cross_gable"),
        (3,  1220, 920, 2, "Mat_Cedar",   "Mat_Cedar",   "aframe",    420, "full",  "+x", "none"),
        (4,  1560, 1020,2, "Mat_Stone",   "Mat_Charred", "gable_x",   265, "left",  "+x", "side_wing"),
        (5,  1380, 900, 2, "Mat_Plaster", "Mat_Cedar",   "gable_y",   260, "right", "-x", "none"),
        (6,  1440, 1040,2, "Mat_Stone",   "Mat_Cedar",   "hipped",    240, "full",  "+x", "side_wing"),
        (7,  1260, 880, 2, "Mat_Charred", "Mat_Cedar",   "gable_x",   295, "left",  "-x", "none"),
        (8,  1620, 1060,2, "Mat_Stone",   "Mat_Plaster", "gable_x",   275, "full",  "+x", "cross_gable"),
        (9,  1180, 940, 2, "Mat_Cedar",   "Mat_Charred", "aframe",    395, "right", "-x", "none"),
        (10, 1520, 960, 2, "Mat_Stone",   "Mat_Cedar",   "gable_x",   255, "left",  "+x", "split_level"),
    ]
    for idx, lx, ly, st, m_low, m_up, rtype, rh, bal, ch_s, wmode in specs:
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        b.add_box(-hx - 12, hx + 12, -hy - 12, hy + 12, -320.0, 0.0, "Mat_Stone", skip_bottom=True)
        # Ground floor with garage + entry door + panoramic glass
        f_ops = [
            {"u0": -hx + 80, "u1": -hx + 490, "z0": 0, "z1": 235, "kind": "garage"},
            {"u0": -hx + 560, "u1": -hx + 700, "z0": 0, "z1": 235, "kind": "door"},
            {"u0": -hx + 770, "u1": hx - 85, "z0": 25, "z1": 255, "kind": "window"},
        ]
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 310.0, m_low, front_ops=f_ops)
        b.add_box(-hx - 8, hx + 8, -hy - 8, hy + 8, 305.0, 322.0, "Mat_DarkMetal")

        z_u1 = 615.0 if rtype != "aframe" else 520.0
        # Split-level or cantilevered upper box
        ux0 = -hx if wmode != "split_level" else -hx - 85.0
        b.add_story_box(ux0, hx, -hy, hy, 322.0, z_u1, m_up)
        if wmode == "split_level":
            b.add_box(ux0, -hx, -hy, hy, 304.0, 324.0, "Mat_Timber")

        # Cross-gable projecting front alpine wing!
        if wmode == "cross_gable":
            gx0, gx1 = 60.0, hx - 40.0
            b.add_box(gx0 - 10, gx1 + 10, -hy - 220, -hy, -320.0, 0.0, "Mat_Stone", skip_bottom=True)
            b.add_story_box(gx0, gx1, -hy - 210, -hy, 0.0, 615.0, m_up)
            b.add_gable_roof(gx0, gx1, -hy - 210, -hy + 80, 615.0, rh - 25.0, overhang=65.0, axis="y", mat_gable=m_up)
        elif wmode == "side_wing":
            wx0, wx1 = hx, hx + 340.0
            b.add_box(wx0, wx1 + 10, -hy + 60, hy - 40, -320.0, 0.0, "Mat_Stone", skip_bottom=True)
            b.add_story_box(wx0, wx1, -hy + 60, hy - 40, 0.0, 340.0, "Mat_Stone")
            b.add_monopitch_roof(wx0, wx1, -hy + 60, hy - 40, 405.0, 340.0, overhang=60.0, mat_wall="Mat_Stone")

        # Main roof
        if rtype == "gable_x":
            b.add_gable_roof(ux0, hx, -hy, hy, z_u1, rh, overhang=82.0, axis="x", mat_gable=m_up)
        elif rtype == "gable_y":
            b.add_gable_roof(ux0, hx, -hy, hy, z_u1, rh, overhang=75.0, axis="y", mat_gable=m_up)
        elif rtype == "aframe":
            b.add_gable_roof(ux0, hx, -hy, hy, z_u1 - 80.0, rh, overhang=95.0, axis="y", mat_gable=m_up)
        else:
            b.add_hipped_roof(ux0, hx, -hy, hy, z_u1, rh, overhang=82.0)

        # Balcony
        if bal == "right" and wmode != "cross_gable":
            b.add_balcony(-20.0, hx - 40.0, -hy - 195.0, -hy, 326.0, post_z_bot=0.0)
        elif bal == "left":
            b.add_balcony(-hx + 40.0, 40.0, -hy - 195.0, -hy, 326.0, post_z_bot=0.0)
        elif bal == "full" and wmode != "cross_gable":
            b.add_balcony(-hx + 60.0, hx - 60.0, -hy - 180.0, -hy, 326.0, post_z_bot=0.0)

        cx_ch = (hx - 15.0) if ch_s == "+x" else (-hx + 15.0)
        b.add_stone_chimney(cx_ch, 100.0, 0.0, z_u1 + rh + 75.0)
        register(f"SM_NZArch_Chalet_{idx:02d}", "chalet", lx + (340 if wmode == "side_wing" else 0), ly + 200, b)


# ==============================================================================
# FAMILY 2: 12 MODERN QUEENSTOWN / FRANKTON / REMARKABLES VILLAS (Modern_01..12)
# ==============================================================================
def build_moderns():
    specs = [
        # (idx, lx, ly, layout, m1, m2, roof_mode, stories)
        (1,  1500, 1040, "l_shape",    "Mat_Plaster", "Mat_Stone",   "mono_front", 2),
        (2,  1420,  920, "loggia",     "Mat_Charred", "Mat_Cedar",   "mono_front", 1),
        (3,  1560, 1000, "butterfly",  "Mat_Plaster", "Mat_Charred", "butterfly",  2),
        (4,  1480,  960, "cantilever", "Mat_Concrete","Mat_Cedar",   "parapet",    2),
        (5,  1620, 1080, "u_court",    "Mat_Charred", "Mat_Stone",   "mono_back",  1),
        (6,  1360,  940, "l_shape",    "Mat_Cedar",   "Mat_Plaster", "mono_back",  2),
        (7,  1440,  900, "loggia",     "Mat_Plaster", "Mat_Timber",  "mono_front", 2),
        (8,  1520,  980, "cantilever", "Mat_Stone",   "Mat_Charred", "parapet",    2),
        (9,  1380,  920, "breezeway",  "Mat_Charred", "Mat_Cedar",   "mono_front", 1),
        (10, 1580, 1020, "l_shape",    "Mat_Concrete","Mat_Cedar",   "mono_front", 2),
        (11, 1400,  960, "butterfly",  "Mat_Cedar",   "Mat_Stone",   "butterfly",  2),
        (12, 1660, 1060, "u_court",    "Mat_Plaster", "Mat_Cedar",   "parapet",    2),
    ]
    for idx, lx, ly, lay, m1, m2, rmode, st in specs:
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        h_top = 620.0 if st == 2 else 390.0
        b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -320.0, 0.0, "Mat_Concrete", skip_bottom=True)

        if lay == "l_shape":
            # Main 2-story wing (-hx..160) + projecting 1-story living pavilion (160..hx)
            b.add_story_box(-hx, 160, -hy + 70, hy, 0.0, 310.0, m1, front_ops=[
                {"u0": -hx + 80, "u1": -hx + 490, "z0": 0, "z1": 235, "kind": "garage"},
                {"u0": -hx + 560, "u1": 80, "z0": 0, "z1": 240, "kind": "door"},
            ])
            b.add_story_box(-hx, 160, -hy + 70, hy, 310.0, h_top, m1)
            b.add_story_box(160, hx, -hy - 70, hy - 140, 0.0, 365.0, m2, front_ops=[
                {"u0": 230, "u1": hx - 70, "z0": 25, "z1": 300, "kind": "window", "mullions": 3},
            ])
            zf, zb = (h_top + 80.0, h_top) if rmode == "mono_front" else (h_top, h_top + 80.0)
            b.add_monopitch_roof(-hx, 160, -hy + 70, hy, zf, zb, overhang=82.0, mat_wall=m1)
            b.add_monopitch_roof(160, hx, -hy - 70, hy - 140, 425.0, 360.0, overhang=72.0, mat_wall=m2)
            b.add_balcony(-hx + 80, -140, -hy - 110, -hy + 70, 316.0)
            b.add_stone_chimney(hx - 10, -60, 0.0, 560.0)
        elif lay == "loggia":
            # Bold recessed warm cedar loggia on right half
            b.add_wall_facade("-y", -hy, -hx, 220, 0.0, h_top, m1, openings=[
                {"u0": -hx + 80, "u1": -hx + 490, "z0": 0, "z1": 235, "kind": "garage"},
                {"u0": -hx + 560, "u1": 150, "z0": 35, "z1": min(h_top - 60, 325), "kind": "window", "mullions": 2},
            ])
            b.add_wall_facade("-y", -hy + 150, 220, hx, 0.0, h_top, m2, openings=[
                {"u0": 280, "u1": 410, "z0": 0, "z1": 245, "kind": "door"},
                {"u0": 455, "u1": hx - 55, "z0": 25, "z1": min(h_top - 60, 330), "kind": "window", "mullions": 2},
            ])
            b.add_box(215, hx, -hy - 25, -hy + 155, -18.0, 6.0, "Mat_Timber")
            b.add_box(hx - 24, hx - 4, -hy + 4, -hy + 24, 0.0, h_top + 15, "Mat_DarkMetal")
            b.add_box(218, 238, -hy, -hy + 155, 0.0, h_top, m2)
            b.add_wall_facade("+y", hy, -hx, hx, 0.0, h_top, m1, openings=[
                {"u0": -hx + 120, "u1": -60, "z0": 50, "z1": 300, "kind": "window", "mullions": 3},
                {"u0": 80, "u1": hx - 120, "z0": 50, "z1": 300, "kind": "window", "mullions": 3},
            ])
            b.add_wall_facade("+x", hx, -hy + 150, hy, 0.0, h_top, m1)
            b.add_wall_facade("-x", -hx, -hy, hy, 0.0, h_top, m1)
            b.add_monopitch_roof(-hx, hx, -hy, hy, h_top + 105.0, h_top, overhang=92.0, mat_wall=m1)
            b.add_stone_chimney(-200, hy - 10, 0.0, h_top + 160.0)
        elif lay == "butterfly":
            # Iconic Queenstown V-butterfly twin opposing mono-pitch roofs!
            b.add_story_box(-hx, hx, -hy, hy, 0.0, 310.0, m2, front_ops=[
                {"u0": -hx + 90, "u1": -hx + 480, "z0": 0, "z1": 235, "kind": "garage"},
                {"u0": -80, "u1": 80, "z0": 0, "z1": 240, "kind": "door"},
                {"u0": 180, "u1": hx - 90, "z0": 30, "z1": 265, "kind": "window", "mullions": 3},
            ])
            b.add_story_box(-hx, hx, -hy, hy, 310.0, 610.0, m1)
            # Left slope rises outward to -hx, right slope rises outward to +hx (classic V-butterfly!)
            b.add_monopitch_roof(-hx, 0.0, -hy, hy, 695.0, 610.0, overhang=75.0, mat_wall=m1)
            b.add_monopitch_roof(0.0, hx, -hy, hy, 610.0, 695.0, overhang=75.0, mat_wall=m1)
            b.add_balcony(140, hx - 60, -hy - 180, -hy, 314.0)
        elif lay == "cantilever":
            # Dramatic cantilevered 2nd floor overhanging ground floor by 2.2m!
            b.add_story_box(-hx + 80, hx - 140, -hy + 140, hy, 0.0, 315.0, m1, front_ops=[
                {"u0": -hx + 160, "u1": -120, "z0": 0, "z1": 235, "kind": "garage"},
                {"u0": 20, "u1": 160, "z0": 0, "z1": 240, "kind": "door"},
            ])
            b.add_box(-hx, hx, -hy - 90, hy + 40, 305.0, 330.0, "Mat_DarkMetal")
            b.add_quad((-hx, hy + 40, 303.0), (hx, hy + 40, 303.0), (hx, -hy - 90, 303.0), (-hx, -hy - 90, 303.0), "Mat_Timber")
            b.add_story_box(-hx, hx, -hy - 90, hy + 40, 330.0, 640.0, m2)
            b.add_parapet_roof(-hx, hx, -hy - 90, hy + 40, 640.0, par_h=55.0, hvac=False)
            # Vertical timber privacy fins on side of cantilever
            for fx in range(int(-hx + 40), int(-hx + 280), 46):
                b.add_box(fx - 5, fx + 5, -hy - 95, -hy - 75, 330.0, 640.0, "Mat_Timber")
        elif lay == "u_court":
            # U-shaped courtyard residence framing an alpine terrace
            b.add_story_box(-hx, hx, 0.0, hy, 0.0, h_top, m1)
            b.add_story_box(-hx, -hx + 420, -hy, 0.0, 0.0, 340.0, m2)
            b.add_story_box(hx - 420, hx, -hy, 0.0, 0.0, 340.0, m2)
            b.add_box(-hx + 420, hx - 420, -hy + 40, 0.0, -14.0, 8.0, "Mat_Timber")
            if rmode == "parapet":
                b.add_parapet_roof(-hx, hx, 0.0, hy, h_top, par_h=55.0, hvac=False)
                b.add_parapet_roof(-hx, -hx + 420, -hy, 0.0, 340.0, par_h=45.0, hvac=False)
                b.add_parapet_roof(hx - 420, hx, -hy, 0.0, 340.0, par_h=45.0, hvac=False)
            else:
                b.add_monopitch_roof(-hx, hx, 0.0, hy, h_top, h_top + 75.0, overhang=75.0, mat_wall=m1)
                b.add_monopitch_roof(-hx, -hx + 420, -hy, 0.0, 340.0, 395.0, overhang=55.0, mat_wall=m2)
                b.add_monopitch_roof(hx - 420, hx, -hy, 0.0, 340.0, 395.0, overhang=55.0, mat_wall=m2)
            b.add_stone_chimney(0.0, hy - 10.0, 0.0, h_top + 150.0)
        else:  # breezeway twin-pavilion
            b.add_story_box(-hx, -110, -hy, hy, 0.0, 370.0, m1)
            b.add_story_box(110, hx, -hy + 60, hy - 60, 0.0, 370.0, m2)
            # Glazed link breezeway connecting the two pavilions!
            b.add_story_box(-110, 110, -180, 180, 0.0, 310.0, "Mat_DarkMetal", front_ops=[
                {"u0": -90, "u1": 90, "z0": 0, "z1": 280, "kind": "shopfront", "mullions": 2},
            ], back_ops=[
                {"u0": -90, "u1": 90, "z0": 0, "z1": 280, "kind": "shopfront", "mullions": 2},
            ], left_ops=[], right_ops=[])
            b.add_box(-120, 120, -210, 210, 305.0, 332.0, "Mat_DarkMetal")
            b.add_monopitch_roof(-hx, -110, -hy, hy, 455.0, 370.0, overhang=75.0, mat_wall=m1)
            b.add_monopitch_roof(110, hx, -hy + 60, hy - 60, 445.0, 370.0, overhang=75.0, mat_wall=m2)
            b.add_stone_chimney(-hx + 15, 0.0, 0.0, 560.0)

        register(f"SM_NZArch_Modern_{idx:02d}", "modern", lx, ly + 150, b)


# ==============================================================================
# FAMILY 3: 8 ARROWTOWN & CENTRAL OTAGO HERITAGE COTTAGES (Heritage_01..08)
# ==============================================================================
def build_heritages():
    specs = [
        (1, 1120, 840, "Mat_Plaster", "gable_x",  245, True,  "single"),
        (2, 1180, 880, "Mat_Stone",   "gable_x",  260, True,  "twin_chimney"),
        (3, 1040, 820, "Mat_Cedar",   "gable_x",  235, True,  "single"),
        (4, 1260, 920, "Mat_Plaster", "hipped",   230, True,  "bay_window"),
        (5, 1100, 860, "Mat_Cedar",   "gable_y",  255, True,  "twin_gable"),
        (6,  980, 760, "Mat_Stone",   "gable_x",  225, False, "miner"),
        (7, 1320, 940, "Mat_Plaster", "gable_x",  265, True,  "twin_chimney"),
        (8, 1160, 860, "Mat_Cedar",   "hipped",   220, True,  "bay_window"),
    ]
    for idx, lx, ly, wmat, rtype, rh, has_ver, feat in specs:
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        ver_d = 190.0 if has_ver else 0.0
        b.add_box(-hx - 10, hx + 10, -hy - ver_d - 10, hy + 10, -280.0, 0.0, "Mat_Stone", skip_bottom=True)

        f_ops = [
            {"u0": -hx + 95, "u1": -130, "z0": 65, "z1": 240, "kind": "window", "mullions": 1},
            {"u0": -65, "u1": 65, "z0": 0, "z1": 230, "kind": "door"},
            {"u0": 130, "u1": hx - 95, "z0": 65, "z1": 240, "kind": "window", "mullions": 1},
        ]
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 315.0, wmat, front_ops=f_ops)

        if feat == "bay_window":
            # Projecting heritage bay window box on right front
            b.add_box(130, hx - 80, -hy - 85, -hy, 0.0, 315.0, wmat)
            b.add_wall_facade("-y", -hy - 85, 130, hx - 80, 0.0, 315.0, wmat, openings=[
                {"u0": 170, "u1": hx - 120, "z0": 60, "z1": 245, "kind": "window", "mullions": 2},
            ])
        elif feat == "twin_gable":
            b.add_box(-hx + 20, -40, -hy - 160, -hy, 0.0, 315.0, wmat)
            b.add_gable_roof(-hx + 20, -40, -hy - 160, -hy + 80, 315.0, rh - 20.0, overhang=50.0, axis="y", mat_gable=wmat)

        if has_ver and feat != "twin_gable":
            b.add_veranda(-hx, hx, -hy, depth=185.0, z_eave=315.0)

        if rtype == "gable_x":
            b.add_gable_roof(-hx, hx, -hy, hy, 315.0, rh, overhang=60.0, axis="x", mat_gable=wmat)
        elif rtype == "gable_y":
            b.add_gable_roof(-hx, hx, -hy, hy, 315.0, rh, overhang=60.0, axis="y", mat_gable=wmat)
        else:
            b.add_hipped_roof(-hx, hx, -hy, hy, 315.0, rh, overhang=65.0)

        b.add_stone_chimney(-hx + 10.0, 40.0, 0.0, 315.0 + rh + 75.0, sx=120.0, sy=95.0)
        if feat == "twin_chimney":
            b.add_stone_chimney(hx - 10.0, 40.0, 0.0, 315.0 + rh + 75.0, sx=120.0, sy=95.0)

        register(f"SM_NZArch_Heritage_{idx:02d}", "heritage", lx, ly + ver_d, b)


# ==============================================================================
# FAMILY 4: 6 QUEENSTOWN HILL TOWNHOUSES & DUPLEXES (Townhouse_01..06)
# ==============================================================================
def build_townhouses():
    specs = [
        (1,  940, 800, 2, "Mat_Plaster", "Mat_Cedar",   "mono_front"),
        (2,  920, 820, 3, "Mat_Stone",   "Mat_Charred", "parapet"),
        (3, 1080, 840, 2, "Mat_Cedar",   "Mat_Plaster", "gable_y"),
        (4,  960, 780, 2, "Mat_Concrete","Mat_Charred", "mono_back"),
        (5, 1140, 860, 3, "Mat_Stone",   "Mat_Plaster", "mono_front"),
        (6,  900, 800, 2, "Mat_Charred", "Mat_Cedar",   "gable_x"),
    ]
    for idx, lx, ly, st, m_low, m_up, rtype in specs:
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -320.0, 0.0, "Mat_Stone", skip_bottom=True)
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 300.0, m_low, front_ops=[
            {"u0": -hx + 65, "u1": -65, "z0": 0, "z1": 230, "kind": "garage"},
            {"u0": 30, "u1": 165, "z0": 0, "z1": 230, "kind": "door"},
            {"u0": 215, "u1": hx - 55, "z0": 60, "z1": 230, "kind": "window", "mullions": 1},
        ])
        z_top = 300.0
        for fl in range(1, st):
            z0, z1 = z_top, z_top + 295.0
            mat_f = m_up if fl == 1 else m_low
            b.add_story_box(-hx, hx, -hy, hy, z0, z1, mat_f)
            b.add_balcony(-hx + 65, hx - 65, -hy - 155, -hy, z0 + 4.0)
            z_top = z1

        if rtype == "mono_front":
            b.add_monopitch_roof(-hx, hx, -hy, hy, z_top + 70.0, z_top, overhang=68.0, mat_wall=m_up)
        elif rtype == "mono_back":
            b.add_monopitch_roof(-hx, hx, -hy, hy, z_top, z_top + 70.0, overhang=68.0, mat_wall=m_up)
        elif rtype == "gable_x":
            b.add_gable_roof(-hx, hx, -hy, hy, z_top, 210.0, overhang=65.0, axis="x", mat_gable=m_up)
        elif rtype == "gable_y":
            b.add_gable_roof(-hx, hx, -hy, hy, z_top, 210.0, overhang=65.0, axis="y", mat_gable=m_up)
        else:
            b.add_parapet_roof(-hx, hx, -hy, hy, z_top, par_h=55.0, hvac=False)

        register(f"SM_NZArch_Townhouse_{idx:02d}", "townhouse", lx, ly + 155, b)


# ==============================================================================
# FAMILY 5: 14 COMMERCIAL, RETAIL, ARROWTOWN SHOPS, HOTELS & AIRPORT (Comm_01..14)
# ==============================================================================
def build_commercials():
    # 1-3: Queenstown CBD 2-story & 3-story commercial plazas with NZ cantilevered footpath canopies!
    for idx, lx, ly, st, m_g, m_u, canopy in (
        (1, 2200, 1300, 2, "Mat_Concrete", "Mat_Plaster", True),
        (2, 1850, 1200, 3, "Mat_Stone",    "Mat_Cedar",   True),
        (3, 2400, 1350, 2, "Mat_Stone",    "Mat_Plaster", True),
    ):
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -280.0, 0.0, "Mat_Concrete", skip_bottom=True)
        bays = 3 if lx > 2000 else 2
        bw = (lx - 240.0) / bays
        sf_ops = [{"u0": -hx + 120 + i * bw + 30, "u1": -hx + 120 + (i + 1) * bw - 30, "z0": 0, "z1": 315, "kind": "shopfront", "mullions": 3} for i in range(bays)]
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 380.0, m_g, front_ops=sf_ops, recess=38.0)
        if canopy:
            b.add_box(-hx - 20, hx + 20, -hy - 260, -hy, 338.0, 368.0, "Mat_DarkMetal")
            b.add_quad((-hx - 10, -hy, 336.0), (hx + 10, -hy, 336.0), (hx + 10, -hy - 250, 336.0), (-hx - 10, -hy - 250, 336.0), "Mat_Timber")
            for i in range(bays + 1):
                cx = -hx + 60.0 + (lx - 120.0) * (i / float(bays))
                b.add_box(cx - 10, cx + 10, -hy - 245, -hy - 225, 0.0, 340.0, "Mat_DarkMetal")
                b.add_box(cx - 5, cx + 5, -hy - 220, -hy, 368.0, 376.0, "Mat_DarkMetal")
        z_top = 380.0
        for fl in range(1, st):
            z0, z1 = z_top, z_top + 335.0
            b.add_story_box(-hx, hx, -hy, hy, z0, z1, m_u if fl == 1 else m_g, recess=28.0)
            z_top = z1
        b.add_parapet_roof(-hx, hx, -hy, hy, z_top, par_h=78.0, hvac=True)
        register(f"SM_NZArch_Comm_{idx:02d}", "cbd", lx, ly + 260, b)

    # 4-5: Arrowtown Buckingham Street historic gold-rush timber false-front shops!
    for idx, lx, ly, wmat in (
        (4, 1450, 1050, "Mat_Cedar"),
        (5, 1650, 1100, "Mat_Plaster"),
    ):
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        b.add_box(-hx - 10, hx + 10, -hy - 230, hy + 10, -280.0, 0.0, "Mat_Stone", skip_bottom=True)
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 365.0, wmat, front_ops=[
            {"u0": -hx + 90, "u1": -110, "z0": 35, "z1": 285, "kind": "shopfront", "mullions": 2},
            {"u0": -75, "u1": 75, "z0": 0, "z1": 265, "kind": "door"},
            {"u0": 110, "u1": hx - 90, "z0": 35, "z1": 285, "kind": "shopfront", "mullions": 2},
        ], recess=28.0)
        # Iconic Arrowtown tall heritage timber false-front parapet facade hiding the gable roof!
        b.add_box(-hx - 8, hx + 8, -hy - 14, -hy + 22, 365.0, 560.0, wmat)
        b.add_box(-hx - 16, hx + 16, -hy - 28, -hy + 24, 545.0, 585.0, "Mat_Timber")
        # Heritage timber verandah over footpath
        b.add_veranda(-hx, hx, -hy, depth=225.0, z_eave=345.0, mat_post="Mat_Timber")
        b.add_gable_roof(-hx, hx, -hy + 22, hy, 365.0, 235.0, overhang=45.0, axis="x", mat_gable=wmat)
        register(f"SM_NZArch_Comm_{idx:02d}", "arrowtown_shop", lx, ly + 230, b)

    # 6-9: Five Mile / Remarkables Park modern NZ retail pavilions (4 distinct styles!)
    for idx, lx, ly, m_body, m_pier, fins, rmode in (
        (6, 2800, 1500, "Mat_Concrete", "Mat_Stone",   True,  "mono"),
        (7, 2400, 1400, "Mat_Charred",  "Mat_Cedar",   True,  "parapet"),
        (8, 3000, 1550, "Mat_Plaster",  "Mat_Stone",   False, "mono"),
        (9, 2100, 1300, "Mat_Concrete", "Mat_Charred", True,  "parapet"),
    ):
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -280.0, 0.0, "Mat_Concrete", skip_bottom=True)
        bays = 3 if lx >= 2400 else 2
        bw = (lx - 260.0) / bays
        sf_ops = [{"u0": -hx + 130 + i * bw + 40, "u1": -hx + 130 + (i + 1) * bw - 40, "z0": 0, "z1": 360, "kind": "shopfront", "mullions": 4} for i in range(bays)]
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 560.0, m_body, front_ops=sf_ops, recess=42.0)
        # Structural piers
        for i in range(bays + 1):
            px = -hx + 30.0 + (lx - 60.0) * (i / float(bays))
            b.add_box(px - 42, px + 42, -hy - 28, -hy + 12, 0.0, 585.0, m_pier)
        if fins:
            for fx in range(int(-hx + 140), int(hx - 120), 78):
                b.add_box(fx - 7, fx + 7, -hy - 26, -hy + 2, 405.0, 555.0, "Mat_Timber")
        b.add_box(-hx - 15, hx + 15, -hy - 285, -hy, 370.0, 402.0, "Mat_DarkMetal")
        b.add_quad((-hx, -hy, 368.0), (hx, -hy, 368.0), (hx, -hy - 275, 368.0), (-hx, -hy - 275, 368.0), "Mat_Timber")
        if rmode == "mono":
            b.add_monopitch_roof(-hx, hx, -hy, hy, 610.0, 550.0, overhang=48.0, mat_wall=m_body)
        else:
            b.add_parapet_roof(-hx, hx, -hy, hy, 560.0, par_h=85.0, hvac=True)
        register(f"SM_NZArch_Comm_{idx:02d}", "retail", lx, ly + 285, b)

    # 10-12: Queenstown lakeside 3-story & 4-story Alpine Hotels & Boutique Apartments!
    for idx, lx, ly, st, m_base, m_mid, m_top, rtype in (
        (10, 2400, 1240, 3, "Mat_Stone",    "Mat_Plaster", "Mat_Cedar",   "gable"),
        (11, 2100, 1200, 4, "Mat_Stone",    "Mat_Cedar",   "Mat_Charred", "parapet"),
        (12, 2600, 1300, 3, "Mat_Concrete", "Mat_Plaster", "Mat_Plaster", "hipped"),
    ):
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -340.0, 0.0, "Mat_Stone", skip_bottom=True)
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 350.0, m_base, front_ops=[
            {"u0": -hx + 140, "u1": -360, "z0": 35, "z1": 285, "kind": "window", "mullions": 3},
            {"u0": -240, "u1": 240, "z0": 0, "z1": 300, "kind": "shopfront", "mullions": 3},
            {"u0": 360, "u1": hx - 140, "z0": 35, "z1": 285, "kind": "window", "mullions": 3},
        ], recess=32.0)
        # Porte-cochere lobby canopy
        b.add_box(-320, 320, -hy - 270, -hy, 315.0, 348.0, "Mat_DarkMetal")
        b.add_box(-305, -285, -hy - 250, -hy - 230, 0.0, 318.0, m_base)
        b.add_box(285, 305, -hy - 250, -hy - 230, 0.0, 318.0, m_base)

        z_top = 350.0
        for fl in range(1, st):
            z0, z1 = z_top, z_top + 310.0
            wm = m_mid if fl < st - 1 else m_top
            b.add_story_box(-hx, hx, -hy, hy, z0, z1, wm, recess=26.0)
            b.add_balcony(-hx + 90, -hx + 620, -hy - 170, -hy, z0 + 4.0)
            b.add_balcony(hx - 620, hx - 90, -hy - 170, -hy, z0 + 4.0)
            z_top = z1
        if rtype == "gable":
            b.add_gable_roof(-hx, hx, -hy, hy, z_top, 285.0, overhang=92.0, axis="x", mat_gable=m_top)
            b.add_stone_chimney(-hx + 15, 0.0, 0.0, z_top + 350.0, sx=150.0, sy=120.0)
            b.add_stone_chimney(hx - 15, 0.0, 0.0, z_top + 350.0, sx=150.0, sy=120.0)
        elif rtype == "hipped":
            b.add_hipped_roof(-hx, hx, -hy, hy, z_top, 265.0, overhang=90.0)
        else:
            b.add_parapet_roof(-hx, hx, -hy, hy, z_top, par_h=75.0, hvac=True)
        register(f"SM_NZArch_Comm_{idx:02d}", "hotel", lx, ly + 220, b)

    # 13-14: Queenstown Airport / Frankton Light-Industrial Hangar & Modern Steel Warehouse!
    for idx, lx, ly, m_body, rh in (
        (13, 2800, 1800, "Mat_Concrete", 290.0),
        (14, 2400, 1500, "Mat_Charred",  240.0),
    ):
        b = ArchBuilder()
        hx, hy = lx * 0.5, ly * 0.5
        b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -240.0, 0.0, "Mat_Concrete", skip_bottom=True)
        b.add_story_box(-hx, hx, -hy, hy, 0.0, 580.0, m_body, front_ops=[
            {"u0": -hx + 240, "u1": hx - 240, "z0": 0, "z1": 450, "kind": "garage"},
        ], back_ops=[], left_ops=[
            {"u0": -hy + 220, "u1": hy - 220, "z0": 380, "z1": 510, "kind": "window", "mullions": 4},
        ], right_ops=[
            {"u0": -hy + 220, "u1": hy - 220, "z0": 380, "z1": 510, "kind": "window", "mullions": 4},
        ])
        b.add_gable_roof(-hx, hx, -hy, hy, 580.0, rh, overhang=55.0, axis="y", mat_gable=m_body)
        register(f"SM_NZArch_Comm_{idx:02d}", "industrial", lx, ly, b)


if __name__ == "__main__":
    # Clean old prefabs first
    for fn in os.listdir(OUT_DIR):
        if fn.endswith(".obj"):
            os.remove(os.path.join(OUT_DIR, fn))

    build_chalets()      # 10
    build_moderns()      # 12
    build_heritages()    #  8
    build_townhouses()   #  6
    build_commercials()  # 14 -> 50 TOTAL!

    with open(CATALOG_JSON, "w") as f:
        json.dump(CATALOG, f, indent=2)

    tot_tris = sum(c["tris"] for c in CATALOG)
    print(f"[NZArch50] Generated ALL {len(CATALOG)} DISTINCT NANITE 3D Southern NZ Architectural Prefabs ({tot_tris:,} total unique library tris)!")
    by_cat = {}
    for c in CATALOG:
        by_cat[c["category"]] = by_cat.get(c["category"], 0) + 1
    print(f"[NZArch50] Breakdown: {by_cat}")
