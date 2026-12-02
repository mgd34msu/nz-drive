#!/usr/bin/env python3
"""
NZ-DRIVE True 3D Southern New Zealand Architectural Prefab Generator (AAA Poly Haven PBR Edition)
Generates 8 hero 3D-modeled Southern NZ residential & commercial StaticMesh prefabs (.OBJ) with REAL 3D geometry:
  - REAL carved 3D recessed window & door openings (-24cm wall reveals with top soffit, sill & jambs!)
  - REAL 3D extruded dark-anodized aluminum frames, mullions, transoms & projecting window sills
  - REAL reflective dark double-glazed glass panes + subtle shaded interior room depth
  - REAL 3D pitched gable & modern Queenstown mono-pitch roofs (+75cm overhanging eaves, timber soffits, dark fascia & ridge caps)
  - REAL 3D cantilevered timber decks, balconies, glass balustrades, heritage verandas, Otago schist chimneys & NZ footpath canopies!
  - Deep -320cm Otago stacked-schist stone foundation skirts for steep Queenstown Hill & Kelvin Heights slopes!
  - Uses ONLY real 1K CC0 Poly Haven photogrammetry PBR materials (ZERO procedural MS-Paint flat window textures!)

Material Slots (consistent across all 8 prefabs -> clean GPU instancing via 8 HISM components!):
  Mat_Cedar      -> Poly Haven weathered_plank_siding (warm Queenstown stained cedar weatherboard)
  Mat_Stone      -> Poly Haven stacked_stone_wall (Central Otago schist masonry)
  Mat_Plaster    -> Poly Haven painted_plaster_wall (Queenstown modern alpine plaster)
  Mat_Charred    -> Poly Haven black_painted_planks (modern Remarkables Park charred larch cladding)
  Mat_Concrete   -> Poly Haven precast_concrete_wall (Queenstown CBD / Five Mile architectural concrete)
  Mat_Roof       -> Poly Haven grey_roof_01 (dark Colorsteel / standing-seam alpine roof)
  Mat_Timber     -> Poly Haven oak_wood_planks (warm NZ timber decks, soffits, doors & louver fins)
  Mat_DarkMetal  -> Dark anodized charcoal aluminum (window frames, mullions, fascia, structural steel)
  Mat_ArchGlass  -> Low-roughness reflective alpine double-glazed architectural glass
  Mat_Interior   -> Subtle dark warm interior backing behind recessed glass panes
"""

import math
import os

OUT_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/arch_prefabs"
os.makedirs(OUT_DIR, exist_ok=True)


class ArchBuilder:
    """Clean 3D architectural geometry builder with world-scale box-projected UVs (240cm/tile)
    and exact UE5 OBJ coordinate export (negating Y & reversing winding so all normals face 100% outward!)."""

    def __init__(self, uv_scale_cm=240.0):
        self.uv_scale = uv_scale_cm
        self.verts = []
        self.uvs = []
        self.norms = []
        self.groups = {}

    def add_quad(self, p0, p1, p2, p3, mat, uv_mode="auto", uv_scale=None):
        """Add a 3D quad (CCW in right-handed/UE5-input space before Y-flip export) with automatic world-scale UVs."""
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
        if uv_mode == "unit":
            q_uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        else:
            # Clean triplanar box projection based on dominant normal axis -> ZERO texture stretching!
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
        """Solid 3D architectural prism from (x0,y0,z0) to (x1,y1,z1) with outward-facing normals."""
        if x1 <= x0 + 0.1 or y1 <= y0 + 0.1 or z1 <= z0 + 0.1:
            return
        # Top (+Z)
        self.add_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), mat, uv_scale=uv_scale)
        # Bottom (-Z)
        if not skip_bottom:
            self.add_quad((x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0), mat, uv_scale=uv_scale)
        # Front (-Y)
        self.add_quad((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), mat, uv_scale=uv_scale)
        # Back (+Y)
        self.add_quad((x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1), mat, uv_scale=uv_scale)
        # Right (+X)
        self.add_quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), mat, uv_scale=uv_scale)
        # Left (-X)
        self.add_quad((x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1), mat, uv_scale=uv_scale)

    def add_wall_facade(self, face, c_fixed, u0, u1, z0, z1, mat_wall, openings=None, recess=24.0, frame_mat="Mat_DarkMetal"):
        """Build a REAL 3D wall facade with truly carved recessed 3D window/door alcoves, extruded frames,
        mullions, projecting sills, reflective glass panes, and warm shaded interior backing!
          face: '-y', '+y', '+x', '-x' (outward direction of facade)
          c_fixed: coordinate along the outward axis (e.g. y0 for '-y')
          u0..u1: span along the wall horizontally (in ascending order)
          openings: list of dicts {u0, u1, z0, z1, kind: 'window'|'door'|'garage'|'shopfront', mullions: int}
        """
        if not openings:
            openings = []
        # Sort openings left-to-right along u
        ops = sorted(openings, key=lambda o: o["u0"])

        def pt(u, d_in, z):
            """Map wall-local (u along wall, d_in inward depth, z up) to world (x, y, z)."""
            if face == "-y":
                return (u, c_fixed + d_in, z)
            elif face == "+y":
                return (u, c_fixed - d_in, z)
            elif face == "+x":
                return (c_fixed - d_in, u, z)
            else:  # "-x"
                return (c_fixed + d_in, u, z)

        def emit_outward(ua, ub, za, zb, d_in, mat):
            if ub <= ua + 0.5 or zb <= za + 0.5:
                return
            if face in ("-y", "+x"):
                self.add_quad(pt(ua, d_in, za), pt(ub, d_in, za), pt(ub, d_in, zb), pt(ua, d_in, zb), mat)
            else:
                self.add_quad(pt(ub, d_in, za), pt(ua, d_in, za), pt(ua, d_in, zb), pt(ub, d_in, zb), mat)

        def emit_box_local(ua, ub, d0, d1, za, zb, mat):
            """Emit a solid 3D box in wall-local coordinates (for extruded frames, mullions, sills & reveal walls!)."""
            p_a = pt(ua, d0, za)
            p_b = pt(ub, d1, zb)
            self.add_box(
                min(p_a[0], p_b[0]), max(p_a[0], p_b[0]),
                min(p_a[1], p_b[1]), max(p_a[1], p_b[1]),
                min(p_a[2], p_b[2]), max(p_a[2], p_b[2]),
                mat,
            )

        # Build solid exterior wall piers between openings + spandrels above/below each opening
        cur_u = u0
        for op in ops:
            ou0 = max(cur_u, op["u0"])
            ou1 = min(u1, op["u1"])
            oz0 = max(z0, op["z0"])
            oz1 = min(z1, op["z1"])
            if ou1 <= ou0 + 10.0 or oz1 <= oz0 + 10.0:
                continue
            # Solid wall pier to the left of this opening
            emit_outward(cur_u, ou0, z0, z1, 0.0, mat_wall)
            # Solid wall below opening (apron / sill wall)
            emit_outward(ou0, ou1, z0, oz0, 0.0, mat_wall)
            # Solid wall above opening (lintel / header wall)
            emit_outward(ou0, ou1, oz1, z1, 0.0, mat_wall)

            # REAL 3D RECESSED ALCOVE REVEAL WALLS (top, bottom, left jamb, right jamb going -recess cm deep!)
            # Left jamb reveal
            emit_box_local(ou0 - 2.0, ou0 + 3.0, 0.0, recess, oz0, oz1, mat_wall)
            # Right jamb reveal
            emit_box_local(ou1 - 3.0, ou1 + 2.0, 0.0, recess, oz0, oz1, mat_wall)
            # Top soffit lintel reveal
            emit_box_local(ou0, ou1, 0.0, recess, oz1 - 3.0, oz1 + 2.0, mat_wall)
            # Bottom sill reveal
            emit_box_local(ou0, ou1, 0.0, recess, oz0 - 2.0, oz0 + 3.0, mat_wall)

            kind = op.get("kind", "window")
            if kind == "garage":
                # Recessed horizontal-slatted NZ timber/colorsteel garage door
                emit_outward(ou0 + 4.0, ou1 - 4.0, oz0 + 2.0, oz1 - 4.0, recess - 4.0, "Mat_Timber")
                # Horizontal shadow-line battens across garage door
                for gz in range(int(oz0 + 42), int(oz1 - 20), 48):
                    emit_box_local(ou0 + 4.0, ou1 - 4.0, recess - 7.0, recess - 3.0, gz, gz + 5.0, frame_mat)
                # Outer perimeter frame
                emit_box_local(ou0, ou0 + 8.0, 4.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou1 - 8.0, ou1, 4.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou0, ou1, 4.0, recess, oz1 - 8.0, oz1, frame_mat)
            elif kind == "door":
                # Solid warm NZ timber entry door + dark frame + vertical sidelight glass
                fw = 7.0
                emit_box_local(ou0, ou0 + fw, 5.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou1 - fw, ou1, 5.0, recess, oz0, oz1, frame_mat)
                emit_box_local(ou0, ou1, 5.0, recess, oz1 - fw, oz1, frame_mat)
                emit_outward(ou0 + fw, ou1 - fw, oz0, oz1 - fw, recess - 5.0, "Mat_Timber")
                # Stainless vertical pull handle
                emit_box_local(ou1 - 24.0, ou1 - 20.0, recess - 12.0, recess - 4.0, oz0 + 90.0, oz0 + 165.0, frame_mat)
            else:
                # REAL 3D EXTRUDED ALUMINUM WINDOW / SHOPFRONT FRAME + MULLIONS + PROJECTING SILL + REFLECTIVE GLASS!
                fw = 7.5
                f_d0 = recess - 11.0
                f_d1 = recess + 2.0
                # Outer perimeter 3D aluminum frame
                emit_box_local(ou0, ou0 + fw, f_d0, f_d1, oz0, oz1, frame_mat)
                emit_box_local(ou1 - fw, ou1, f_d0, f_d1, oz0, oz1, frame_mat)
                emit_box_local(ou0, ou1, f_d0, f_d1, oz0, oz0 + fw, frame_mat)
                emit_box_local(ou0, ou1, f_d0, f_d1, oz1 - fw, oz1, frame_mat)
                # Projecting 3D bottom sill lip (catches crisp sunlight & casts shadow!)
                if kind == "window":
                    emit_box_local(ou0 - 4.0, ou1 + 4.0, -5.0, recess, oz0 - 3.0, oz0 + 4.0, frame_mat)
                # 3D vertical mullions
                mulls = op.get("mullions", max(1, int((ou1 - ou0) / 115.0) - 1))
                for mi in range(1, mulls + 1):
                    mu = ou0 + (ou1 - ou0) * (mi / float(mulls + 1))
                    emit_box_local(mu - 3.0, mu + 3.0, f_d0 + 1.0, f_d1, oz0 + fw, oz1 - fw, frame_mat)
                # Optional horizontal transom bar on tall windows / shopfronts
                if (oz1 - oz0) > 190.0:
                    tz = oz1 - 58.0
                    emit_box_local(ou0 + fw, ou1 - fw, f_d0 + 1.0, f_d1, tz - 3.0, tz + 3.0, frame_mat)
                # Reflective double-glazed glass pane recessed behind mullions
                emit_outward(ou0 + fw - 1.0, ou1 - fw + 1.0, oz0 + fw - 1.0, oz1 - fw + 1.0, recess - 4.0, "Mat_ArchGlass")
                # Shaded interior backing behind glass (prevents see-through void!)
                emit_outward(ou0 + 2.0, ou1 - 2.0, oz0 + 2.0, oz1 - 2.0, recess + 8.0, "Mat_Interior")

            cur_u = ou1

        # Remaining solid wall right of last opening
        emit_outward(cur_u, u1, z0, z1, 0.0, mat_wall)

    def add_gable_roof(self, x0, x1, y0, y1, z_eave, ridge_h, overhang=75.0, axis="x",
                       mat_roof="Mat_Roof", mat_soffit="Mat_Timber", mat_trim="Mat_DarkMetal", mat_gable="Mat_Cedar"):
        """Real 3D pitched gable roof with thick roof slab, warm timber under-eave soffits, dark fascia & ridge cap!"""
        thick = 18.0
        ox0, ox1 = x0 - overhang, x1 + overhang
        oy0, oy1 = y0 - overhang, y1 + overhang
        if axis == "x":
            ym = 0.5 * (y0 + y1)
            zr = z_eave + ridge_h
            # Slope drop at overhang edge
            slope = ridge_h / max(1.0, (y1 - y0) * 0.5)
            ze_out = z_eave - slope * overhang

            # Left/Front roof plane (-Y side: oy0 -> ym)
            p00, p10 = (ox0, oy0, ze_out + thick), (ox1, oy0, ze_out + thick)
            p11, p01 = (ox1, ym, zr + thick), (ox0, ym, zr + thick)
            self.add_quad(p00, p10, p11, p01, mat_roof)
            # Underside warm cedar soffit (-Y side)
            u00, u10 = (ox0, oy0, ze_out), (ox1, oy0, ze_out)
            u11, u01 = (ox1, ym, zr), (ox0, ym, zr)
            self.add_quad(u01, u11, u10, u00, mat_soffit)
            # Front dark fascia board
            self.add_quad(u00, u10, p10, p00, mat_trim)

            # Right/Back roof plane (+Y side: ym -> oy1)
            q00, q10 = (ox0, ym, zr + thick), (ox1, ym, zr + thick)
            q11, q01 = (ox1, oy1, ze_out + thick), (ox0, oy1, ze_out + thick)
            self.add_quad(q00, q10, q11, q01, mat_roof)
            # Underside warm cedar soffit (+Y side)
            v00, v10 = (ox0, ym, zr), (ox1, ym, zr)
            v11, v01 = (ox1, oy1, ze_out), (ox0, oy1, ze_out)
            self.add_quad(v01, v11, v10, v00, mat_soffit)
            # Back dark fascia board
            self.add_quad(v11, v01, q01, q11, mat_trim)

            # End bargeboards (dark trim along gable edges at ox0 and ox1)
            self.add_quad(u00, p00, p01, u01, mat_trim)
            self.add_quad(v00, q00, q01, v01, mat_trim)
            self.add_quad(u11, p11, p10, u10, mat_trim)
            self.add_quad(v11, q11, q10, v10, mat_trim)

            # 3D ridge cap flashing beam
            self.add_box(ox0 - 2.0, ox1 + 2.0, ym - 12.0, ym + 12.0, zr + thick - 2.0, zr + thick + 10.0, mat_trim)

            # Solid triangular gable-end infill walls at x0 (-X) and x1 (+X)
            self.add_tri((x0, y1, z_eave), (x0, y0, z_eave), (x0, ym, zr + 4.0), mat_gable)
            self.add_tri((x1, y0, z_eave), (x1, y1, z_eave), (x1, ym, zr + 4.0), mat_gable)
        else:
            xm = 0.5 * (x0 + x1)
            zr = z_eave + ridge_h
            slope = ridge_h / max(1.0, (x1 - x0) * 0.5)
            ze_out = z_eave - slope * overhang

            # -X plane
            self.add_quad((ox0, oy1, ze_out + thick), (ox0, oy0, ze_out + thick), (xm, oy0, zr + thick), (xm, oy1, zr + thick), mat_roof)
            self.add_quad((xm, oy1, zr), (xm, oy0, zr), (ox0, oy0, ze_out), (ox0, oy1, ze_out), mat_soffit)
            self.add_quad((ox0, oy1, ze_out), (ox0, oy0, ze_out), (ox0, oy0, ze_out + thick), (ox0, oy1, ze_out + thick), mat_trim)
            # +X plane
            self.add_quad((xm, oy1, zr + thick), (xm, oy0, zr + thick), (ox1, oy0, ze_out + thick), (ox1, oy1, ze_out + thick), mat_roof)
            self.add_quad((ox1, oy1, ze_out), (ox1, oy0, ze_out), (xm, oy0, zr), (xm, oy1, zr), mat_soffit)
            self.add_quad((ox1, oy0, ze_out), (ox1, oy1, ze_out), (ox1, oy1, ze_out + thick), (ox1, oy0, ze_out + thick), mat_trim)
            # Ridge cap
            self.add_box(xm - 12.0, xm + 12.0, oy0 - 2.0, oy1 + 2.0, zr + thick - 2.0, zr + thick + 10.0, mat_trim)
            # Gable end triangles at y0 (-Y) and y1 (+Y)
            self.add_tri((x0, y0, z_eave), (x1, y0, z_eave), (xm, y0, zr + 4.0), mat_gable)
            self.add_tri((x1, y1, z_eave), (x0, y1, z_eave), (xm, y1, zr + 4.0), mat_gable)

    def add_monopitch_roof(self, x0, x1, y0, y1, z_front, z_back, overhang=80.0,
                           mat_roof="Mat_Roof", mat_soffit="Mat_Timber", mat_trim="Mat_DarkMetal", mat_wall="Mat_Plaster"):
        """Iconic modern Queenstown mono-pitch roof sloping from z_front (at y0) to z_back (at y1) with deep timber soffits!"""
        thick = 20.0
        ox0, ox1 = x0 - overhang, x1 + overhang
        oy0, oy1 = y0 - overhang, y1 + overhang
        slope = (z_back - z_front) / max(1.0, (y1 - y0))
        zf_o = z_front - slope * overhang
        zb_o = z_back + slope * overhang

        # Top roof plane
        self.add_quad((ox0, oy0, zf_o + thick), (ox1, oy0, zf_o + thick), (ox1, oy1, zb_o + thick), (ox0, oy1, zb_o + thick), mat_roof)
        # Underside warm cedar soffit
        self.add_quad((ox0, oy1, zb_o), (ox1, oy1, zb_o), (ox1, oy0, zf_o), (ox0, oy0, zf_o), mat_soffit)
        # 4 dark fascia perimeter edges
        self.add_quad((ox0, oy0, zf_o), (ox1, oy0, zf_o), (ox1, oy0, zf_o + thick), (ox0, oy0, zf_o + thick), mat_trim)
        self.add_quad((ox1, oy1, zb_o), (ox0, oy1, zb_o), (ox0, oy1, zb_o + thick), (ox1, oy1, zb_o + thick), mat_trim)
        self.add_quad((ox0, oy1, zb_o), (ox0, oy0, zf_o), (ox0, oy0, zf_o + thick), (ox0, oy1, zb_o + thick), mat_trim)
        self.add_quad((ox1, oy0, zf_o), (ox1, oy1, zb_o), (ox1, oy1, zb_o + thick), (ox1, oy0, zf_o + thick), mat_trim)

        # Clerestory side wall wedges between min(z_front, z_back) and sloped underside
        z_base = min(z_front, z_back)
        if z_back > z_front + 5.0:
            self.add_tri((x0, y1, z_base), (x0, y0, z_base), (x0, y1, z_back + 4.0), mat_wall)
            self.add_tri((x1, y0, z_base), (x1, y1, z_base), (x1, y1, z_back + 4.0), mat_wall)
            self.add_quad((x1, y1, z_base), (x0, y1, z_base), (x0, y1, z_back + 4.0), (x1, y1, z_back + 4.0), mat_wall)
        elif z_front > z_back + 5.0:
            self.add_tri((x0, y1, z_base), (x0, y0, z_base), (x0, y0, z_front + 4.0), mat_wall)
            self.add_tri((x1, y0, z_base), (x1, y1, z_base), (x1, y0, z_front + 4.0), mat_wall)
            self.add_quad((x0, y0, z_base), (x1, y0, z_base), (x1, y0, z_front + 4.0), (x0, y0, z_front + 4.0), mat_wall)

    def add_balcony(self, x0, x1, y0, y1, z_floor, post_z_bot=None):
        """3D cantilevered timber balcony/deck with dark steel fascia, handrail & architectural glass balustrade!"""
        self.add_box(x0, x1, y0, y1, z_floor - 18.0, z_floor, "Mat_Timber")
        self.add_box(x0 - 2.0, x1 + 2.0, y0 - 2.0, y0 + 4.0, z_floor - 20.0, z_floor + 2.0, "Mat_DarkMetal")
        # Glass balustrade panels along front (-Y) and both sides
        rh = 102.0
        self.add_box(x0 + 4.0, x1 - 4.0, y0 + 2.0, y0 + 5.0, z_floor + 4.0, z_floor + rh - 6.0, "Mat_ArchGlass")
        self.add_box(x0 + 2.0, x0 + 5.0, y0 + 4.0, y1 - 4.0, z_floor + 4.0, z_floor + rh - 6.0, "Mat_ArchGlass")
        self.add_box(x1 - 5.0, x1 - 2.0, y0 + 4.0, y1 - 4.0, z_floor + 4.0, z_floor + rh - 6.0, "Mat_ArchGlass")
        # Crisp dark aluminum top handrail & corner posts
        self.add_box(x0, x1, y0, y0 + 7.0, z_floor + rh - 6.0, z_floor + rh, "Mat_DarkMetal")
        self.add_box(x0, x0 + 7.0, y0, y1, z_floor + rh - 6.0, z_floor + rh, "Mat_DarkMetal")
        self.add_box(x1 - 7.0, x1, y0, y1, z_floor + rh - 6.0, z_floor + rh, "Mat_DarkMetal")
        for px in (x0 + 4.0, 0.5 * (x0 + x1), x1 - 4.0):
            self.add_box(px - 3.5, px + 3.5, y0 + 1.0, y0 + 8.0, z_floor, z_floor + rh, "Mat_DarkMetal")
        if post_z_bot is not None:
            for px in (x0 + 14.0, x1 - 14.0):
                self.add_box(px - 8.0, px + 8.0, y0 + 8.0, y0 + 24.0, post_z_bot, z_floor - 16.0, "Mat_DarkMetal")

    def add_stone_chimney(self, cx, cy, z_bot, z_top, sx=135.0, sy=95.0):
        """Iconic Central Otago stacked-schist stone chimney stack + dark metal flue cowl!"""
        self.add_box(cx - sx * 0.5, cx + sx * 0.5, cy - sy * 0.5, cy + sy * 0.5, z_bot, z_top, "Mat_Stone", skip_bottom=True)
        self.add_box(cx - sx * 0.5 - 6.0, cx + sx * 0.5 + 6.0, cy - sy * 0.5 - 6.0, cy + sy * 0.5 + 6.0, z_top, z_top + 14.0, "Mat_DarkMetal")
        self.add_box(cx - 18.0, cx + 18.0, cy - 18.0, cy + 18.0, z_top + 14.0, z_top + 55.0, "Mat_DarkMetal")

    def export_obj(self, filename):
        """Write OBJ with UE5 Y-negation & reversed winding so every single surface imports 100% outward-facing!"""
        path = os.path.join(OUT_DIR, filename)
        total_tris = sum(len(fl) for fl in self.groups.values())
        with open(path, "w") as f:
            f.write(f"# NZ-DRIVE True 3D Architectural Prefab: {filename} ({total_tris} tris)\n")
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
        print(f"[NZArch] Wrote {filename}: {len(self.verts):,} verts, {total_tris:,} tris, {len(self.groups)} mats")


def build_alpine_chalet_a():
    """1. Queenstown 2-story cedar + Otago schist alpine chalet (13.2m x 9.6m)."""
    b = ArchBuilder()
    hx, hy = 660.0, 480.0
    # Deep Otago schist hillside foundation plinth (-320cm .. 0cm)
    b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -320.0, 0.0, "Mat_Stone", skip_bottom=True)

    # Ground floor (0..310cm): Otago stacked schist stone + double garage + timber entry + living sliders
    b.add_wall_facade("-y", -hy, -hx, hx, 0.0, 310.0, "Mat_Stone", openings=[
        {"u0": -570, "u1": -110, "z0": 0, "z1": 235, "kind": "garage"},
        {"u0": -30,  "u1": 115,  "z0": 0, "z1": 235, "kind": "door"},
        {"u0": 210,  "u1": 570,  "z0": 20, "z1": 255, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+y", hy, -hx, hx, 0.0, 310.0, "Mat_Stone", openings=[
        {"u0": -520, "u1": -120, "z0": 55, "z1": 245, "kind": "window", "mullions": 2},
        {"u0": 120,  "u1": 520,  "z0": 55, "z1": 245, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 0.0, 310.0, "Mat_Stone", openings=[
        {"u0": -240, "u1": 240, "z0": 55, "z1": 245, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("-x", -hx, -hy, hy, 0.0, 310.0, "Mat_Stone", openings=[
        {"u0": -180, "u1": 180, "z0": 95, "z1": 235, "kind": "window", "mullions": 1},
    ])

    # Crisp dark metal mid-floor flashing band
    b.add_box(-hx - 6, hx + 6, -hy - 6, hy + 6, 306.0, 322.0, "Mat_DarkMetal")

    # Upper floor (322..615cm): Warm Queenstown stained cedar weatherboard + panoramic alpine windows!
    b.add_wall_facade("-y", -hy, -hx, hx, 322.0, 615.0, "Mat_Cedar", openings=[
        {"u0": -560, "u1": -140, "z0": 375, "z1": 565, "kind": "window", "mullions": 2},
        {"u0": -20,  "u1": 560,  "z0": 340, "z1": 575, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("+y", hy, -hx, hx, 322.0, 615.0, "Mat_Cedar", openings=[
        {"u0": -520, "u1": -160, "z0": 385, "z1": 560, "kind": "window", "mullions": 2},
        {"u0": 140,  "u1": 520,  "z0": 385, "z1": 560, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 322.0, 615.0, "Mat_Cedar", openings=[
        {"u0": -260, "u1": 260, "z0": 380, "z1": 560, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("-x", -hx, -hy, hy, 322.0, 615.0, "Mat_Cedar", openings=[
        {"u0": -200, "u1": 200, "z0": 390, "z1": 555, "kind": "window", "mullions": 1},
    ])

    # 3D cantilevered upper timber balcony with glass balustrade overlooking front view!
    b.add_balcony(-45.0, 595.0, -hy - 210.0, -hy, 326.0, post_z_bot=0.0)
    # 3D pitched alpine gable roof + warm cedar soffits + Otago schist stone chimney!
    b.add_gable_roof(-hx, hx, -hy, hy, 615.0, 245.0, overhang=82.0, axis="x", mat_gable="Mat_Cedar")
    b.add_stone_chimney(hx - 15.0, 120.0, 0.0, 920.0, sx=130.0, sy=105.0)
    b.export_obj("SM_NZArch_AlpineChalet_A.obj")


def build_alpine_villa_b():
    """2. Queenstown L-shaped modern plaster + schist hillside luxury villa (15.0m x 10.6m)."""
    b = ArchBuilder()
    # Main 2-story crisp alpine plaster wing (x: -750..180, y: -460..520)
    b.add_box(-760, 190, -470, 530, -320.0, 0.0, "Mat_Stone", skip_bottom=True)
    # Secondary 1-story Otago schist living pavilion wing (x: 180..750, y: -530..360)
    b.add_box(170, 760, -540, 370, -320.0, 0.0, "Mat_Stone", skip_bottom=True)

    # Main 2-story plaster wing facades (0..620cm)
    b.add_wall_facade("-y", -460, -750, 180, 0.0, 310.0, "Mat_Plaster", openings=[
        {"u0": -660, "u1": -220, "z0": 0, "z1": 235, "kind": "garage"},
        {"u0": -120, "u1": 85,   "z0": 0, "z1": 240, "kind": "door"},
    ])
    b.add_wall_facade("-y", -460, -750, 180, 310.0, 620.0, "Mat_Plaster", openings=[
        {"u0": -640, "u1": -260, "z0": 370, "z1": 560, "kind": "window", "mullions": 2},
        {"u0": -140, "u1": 110,  "z0": 370, "z1": 560, "kind": "window", "mullions": 1},
    ])
    b.add_wall_facade("+y", 520, -750, 180, 0.0, 620.0, "Mat_Plaster", openings=[
        {"u0": -620, "u1": -240, "z0": 60, "z1": 250, "kind": "window", "mullions": 2},
        {"u0": -120, "u1": 110,  "z0": 60, "z1": 250, "kind": "window", "mullions": 1},
    ])
    b.add_wall_facade("-x", -750, -460, 520, 0.0, 620.0, "Mat_Plaster", openings=[
        {"u0": -280, "u1": 280, "z0": 375, "z1": 555, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", 180, -460, 520, 310.0, 620.0, "Mat_Plaster", openings=[
        {"u0": -260, "u1": 260, "z0": 370, "z1": 555, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", 180, 360, 520, 0.0, 310.0, "Mat_Plaster")

    # Right 1-story Otago schist living wing (0..360cm) with huge recessed alpine view windows!
    b.add_wall_facade("-y", -530, 180, 750, 0.0, 360.0, "Mat_Stone", openings=[
        {"u0": 260, "u1": 670, "z0": 25, "z1": 295, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("+y", 360, 180, 750, 0.0, 360.0, "Mat_Stone", openings=[
        {"u0": 280, "u1": 650, "z0": 65, "z1": 275, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", 750, -530, 360, 0.0, 360.0, "Mat_Stone", openings=[
        {"u0": -340, "u1": 180, "z0": 45, "z1": 285, "kind": "window", "mullions": 2},
    ])

    # Contrasting Queenstown modern mono-pitch roofs with generous cedar soffits!
    b.add_monopitch_roof(-750, 180, -460, 520, 695.0, 615.0, overhang=85.0, mat_wall="Mat_Plaster")
    b.add_monopitch_roof(180, 750, -530, 360, 425.0, 355.0, overhang=75.0, mat_wall="Mat_Stone")
    b.add_balcony(-660, -210, -640, -460, 316.0)
    b.add_stone_chimney(745.0, -90.0, 0.0, 590.0, sx=125.0, sy=110.0)
    b.export_obj("SM_NZArch_AlpineVilla_B.obj")


def build_charred_modern_c():
    """3. Contemporary Frankton / Remarkables Park matte black charred-larch & warm cedar home (14.0m x 9.0m)."""
    b = ArchBuilder()
    hx, hy = 700.0, 450.0
    b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -320.0, 0.0, "Mat_Concrete", skip_bottom=True)

    # Tall 1.5-story / 2-story dramatic black charred larch pavilion with deeply recessed warm cedar entry loggia!
    # Left charred-larch block (-700..260)
    b.add_wall_facade("-y", -hy, -hx, 260, 0.0, 430.0, "Mat_Charred", openings=[
        {"u0": -610, "u1": -170, "z0": 0,  "z1": 235, "kind": "garage"},
        {"u0": -70,  "u1": 190,  "z0": 30, "z1": 335, "kind": "window", "mullions": 2},
    ])
    # Right recessed warm cedar entry/living loggia (260..700, recessed 140cm inward for dramatic architectural shadow!)
    b.add_wall_facade("-y", -hy + 140.0, 260, hx, 0.0, 430.0, "Mat_Cedar", openings=[
        {"u0": 310, "u1": 440, "z0": 0,  "z1": 245, "kind": "door"},
        {"u0": 480, "u1": 655, "z0": 25, "z1": 325, "kind": "window", "mullions": 1},
    ])
    # Timber loggia deck & dark steel corner support post
    b.add_box(255, hx, -hy - 30, -hy + 145, -18.0, 6.0, "Mat_Timber")
    b.add_box(hx - 24, hx - 4, -hy + 4, -hy + 24, 0.0, 450.0, "Mat_DarkMetal")
    b.add_box(260, 280, -hy, -hy + 145, 0.0, 430.0, "Mat_Cedar")

    # Back & Side facades
    b.add_wall_facade("+y", hy, -hx, hx, 0.0, 430.0, "Mat_Charred", openings=[
        {"u0": -560, "u1": -120, "z0": 40, "z1": 310, "kind": "window", "mullions": 3},
        {"u0": 80,   "u1": 580,  "z0": 40, "z1": 310, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("+x", hx, -hy + 140, hy, 0.0, 430.0, "Mat_Charred", openings=[
        {"u0": -180, "u1": 280, "z0": 60, "z1": 300, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("-x", -hx, -hy, hy, 0.0, 430.0, "Mat_Charred", openings=[
        {"u0": -220, "u1": 220, "z0": 80, "z1": 295, "kind": "window", "mullions": 2},
    ])

    # Sweeping modern mono-pitch roof (higher at front for clerestory drama!) + stone chimney
    b.add_monopitch_roof(-hx, hx, -hy, hy, 540.0, 425.0, overhang=95.0, mat_wall="Mat_Charred")
    b.add_stone_chimney(-260.0, hy - 10.0, 0.0, 650.0, sx=140.0, sy=95.0)
    b.export_obj("SM_NZArch_CharredModern_C.obj")


def build_otago_cottage_d():
    """4. Classic Arrowtown / Frankton heritage single-story NZ timber cottage with full front veranda (11.2m x 8.4m)."""
    b = ArchBuilder()
    hx, hy = 560.0, 420.0
    b.add_box(-hx - 10, hx + 10, -hy - 190, hy + 10, -280.0, 0.0, "Mat_Stone", skip_bottom=True)

    # Classic NZ single-story weatherboard cottage (0..315cm)
    b.add_wall_facade("-y", -hy, -hx, hx, 0.0, 315.0, "Mat_Plaster", openings=[
        {"u0": -450, "u1": -170, "z0": 65, "z1": 240, "kind": "window", "mullions": 1},
        {"u0": -65,  "u1": 65,   "z0": 0,  "z1": 230, "kind": "door"},
        {"u0": 170,  "u1": 450,  "z0": 65, "z1": 240, "kind": "window", "mullions": 1},
    ])
    b.add_wall_facade("+y", hy, -hx, hx, 0.0, 315.0, "Mat_Plaster", openings=[
        {"u0": -420, "u1": -120, "z0": 75, "z1": 235, "kind": "window", "mullions": 1},
        {"u0": 120,  "u1": 420,  "z0": 75, "z1": 235, "kind": "window", "mullions": 1},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 0.0, 315.0, "Mat_Plaster", openings=[
        {"u0": -160, "u1": 160, "z0": 75, "z1": 235, "kind": "window", "mullions": 1},
    ])
    b.add_wall_facade("-x", -hx, -hy, hy, 0.0, 315.0, "Mat_Plaster", openings=[
        {"u0": -160, "u1": 160, "z0": 75, "z1": 235, "kind": "window", "mullions": 1},
    ])

    # Authentic full-width NZ timber front veranda (y = -hy-190 .. -hy) with timber deck, 5 posts & lean-to corrugated roof!
    b.add_box(-hx - 5, hx + 5, -hy - 190, -hy, -12.0, 14.0, "Mat_Timber")
    for px in (-540, -270, 0, 270, 540):
        b.add_box(px - 7.5, px + 7.5, -hy - 182, -hy - 167, 14.0, 272.0, "Mat_Timber")
    # Lean-to veranda roof sloping down from main eave
    b.add_monopitch_roof(-hx, hx, -hy - 185, -hy, 268.0, 315.0, overhang=35.0, mat_wall="Mat_Plaster")
    # Steep heritage alpine gable roof + iconic Arrowtown stone chimney
    b.add_gable_roof(-hx, hx, -hy, hy, 315.0, 245.0, overhang=60.0, axis="x", mat_gable="Mat_Plaster")
    b.add_stone_chimney(-hx + 10.0, 60.0, 0.0, 630.0, sx=120.0, sy=95.0)
    b.export_obj("SM_NZArch_OtagoCottage_D.obj")


def build_townhouse_e():
    """5. Compact Queenstown hillside 2-story alpine townhouse (9.4m x 8.0m) for tight urban lots."""
    b = ArchBuilder()
    hx, hy = 470.0, 400.0
    b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -320.0, 0.0, "Mat_Stone", skip_bottom=True)

    # Ground floor (0..300cm): Plaster + single garage + entry door
    b.add_wall_facade("-y", -hy, -hx, hx, 0.0, 300.0, "Mat_Plaster", openings=[
        {"u0": -390, "u1": -90, "z0": 0, "z1": 230, "kind": "garage"},
        {"u0": 30,   "u1": 165, "z0": 0, "z1": 230, "kind": "door"},
        {"u0": 230,  "u1": 405, "z0": 60, "z1": 230, "kind": "window", "mullions": 1},
    ])
    b.add_wall_facade("+y", hy, -hx, hx, 0.0, 300.0, "Mat_Plaster", openings=[
        {"u0": -340, "u1": 340, "z0": 45, "z1": 240, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 0.0, 300.0, "Mat_Plaster")
    b.add_wall_facade("-x", -hx, -hy, hy, 0.0, 300.0, "Mat_Plaster")

    # Upper floor (300..590cm): Warm stained cedar + cantilevered balcony
    b.add_wall_facade("-y", -hy, -hx, hx, 300.0, 590.0, "Mat_Cedar", openings=[
        {"u0": -380, "u1": 380, "z0": 340, "z1": 545, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("+y", hy, -hx, hx, 300.0, 590.0, "Mat_Cedar", openings=[
        {"u0": -340, "u1": 340, "z0": 355, "z1": 540, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 300.0, 590.0, "Mat_Charred", openings=[
        {"u0": -160, "u1": 160, "z0": 365, "z1": 530, "kind": "window", "mullions": 1},
    ])
    b.add_wall_facade("-x", -hx, -hy, hy, 300.0, 590.0, "Mat_Charred", openings=[
        {"u0": -160, "u1": 160, "z0": 365, "z1": 530, "kind": "window", "mullions": 1},
    ])
    b.add_balcony(-390, 390, -hy - 165, -hy, 304.0)
    b.add_monopitch_roof(-hx, hx, -hy, hy, 650.0, 585.0, overhang=70.0, mat_wall="Mat_Cedar")
    b.export_obj("SM_NZArch_Townhouse_E.obj")


def build_commercial_plaza_a():
    """6. Queenstown CBD / Frankton 2-story modern commercial block with iconic NZ cantilevered footpath verandah (22m x 13m)."""
    b = ArchBuilder()
    hx, hy = 1100.0, 650.0
    b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -280.0, 0.0, "Mat_Concrete", skip_bottom=True)

    # Ground floor (0..380cm): Architectural concrete piers + deep recessed glazed shopfronts!
    b.add_wall_facade("-y", -hy, -hx, hx, 0.0, 380.0, "Mat_Concrete", openings=[
        {"u0": -1000, "u1": -420, "z0": 0, "z1": 315, "kind": "shopfront", "mullions": 3},
        {"u0": -280,  "u1": 280,  "z0": 0, "z1": 315, "kind": "shopfront", "mullions": 3},
        {"u0": 420,   "u1": 1000, "z0": 0, "z1": 315, "kind": "shopfront", "mullions": 3},
    ], recess=38.0)
    b.add_wall_facade("+y", hy, -hx, hx, 0.0, 380.0, "Mat_Concrete", openings=[
        {"u0": -900, "u1": -360, "z0": 80, "z1": 295, "kind": "window", "mullions": 2},
        {"u0": 360,  "u1": 900,  "z0": 80, "z1": 295, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 0.0, 380.0, "Mat_Concrete", openings=[
        {"u0": -480, "u1": 480, "z0": 0, "z1": 310, "kind": "shopfront", "mullions": 4},
    ], recess=32.0)
    b.add_wall_facade("-x", -hx, -hy, hy, 0.0, 380.0, "Mat_Concrete", openings=[
        {"u0": -480, "u1": 480, "z0": 0, "z1": 310, "kind": "shopfront", "mullions": 4},
    ], recess=32.0)

    # Iconic NZ 2.6m cantilevered footpath verandah canopy (dark steel rim + warm cedar timber underside soffit!)
    b.add_box(-hx - 20, hx + 20, -hy - 260, -hy, 338.0, 368.0, "Mat_DarkMetal")
    b.add_quad((-hx - 10, -hy, 336.0), (hx + 10, -hy, 336.0), (hx + 10, -hy - 250, 336.0), (-hx - 10, -hy - 250, 336.0), "Mat_Timber")
    # Steel footpath verandah columns
    for cx in (-1040, -350, 350, 1040):
        b.add_box(cx - 10, cx + 10, -hy - 245, -hy - 225, 0.0, 340.0, "Mat_DarkMetal")

    # Upper floor (380..720cm): Crisp alpine plaster + warm cedar accent spandrel + recessed office windows!
    b.add_wall_facade("-y", -hy, -hx, hx, 380.0, 720.0, "Mat_Plaster", openings=[
        {"u0": -980, "u1": -440, "z0": 445, "z1": 655, "kind": "window", "mullions": 3},
        {"u0": -280, "u1": 280,  "z0": 445, "z1": 655, "kind": "window", "mullions": 3},
        {"u0": 440,  "u1": 980,  "z0": 445, "z1": 655, "kind": "window", "mullions": 3},
    ], recess=28.0)
    b.add_wall_facade("+y", hy, -hx, hx, 380.0, 720.0, "Mat_Plaster", openings=[
        {"u0": -940, "u1": -340, "z0": 455, "z1": 645, "kind": "window", "mullions": 3},
        {"u0": 340,  "u1": 940,  "z0": 455, "z1": 645, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 380.0, 720.0, "Mat_Cedar", openings=[
        {"u0": -440, "u1": 440, "z0": 450, "z1": 650, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("-x", -hx, -hy, hy, 380.0, 720.0, "Mat_Cedar", openings=[
        {"u0": -440, "u1": 440, "z0": 450, "z1": 650, "kind": "window", "mullions": 3},
    ])

    # Architectural stepped parapet & roof deck
    b.add_box(-hx, hx, -hy, hy, 705.0, 730.0, "Mat_Roof")
    b.add_box(-hx - 12, hx + 12, -hy - 12, -hy + 28, 720.0, 795.0, "Mat_DarkMetal")
    b.add_box(-hx - 12, hx + 12, hy - 28, hy + 12, 720.0, 795.0, "Mat_DarkMetal")
    b.add_box(-hx - 12, -hx + 28, -hy, hy, 720.0, 795.0, "Mat_DarkMetal")
    b.add_box(hx - 28, hx + 12, -hy, hy, 720.0, 795.0, "Mat_DarkMetal")
    b.export_obj("SM_NZArch_CommercialPlaza_A.obj")


def build_retail_pavilion_b():
    """7. Five Mile / Remarkables Park modern NZ retail pavilion (28m x 15m) with schist piers, cedar timber fins & canopy."""
    b = ArchBuilder()
    hx, hy = 1400.0, 750.0
    b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -280.0, 0.0, "Mat_Concrete", skip_bottom=True)

    # Tall single-story commercial retail hall (0..560cm) with deep glazed entrances & concrete/stone walls
    b.add_wall_facade("-y", -hy, -hx, hx, 0.0, 560.0, "Mat_Concrete", openings=[
        {"u0": -1220, "u1": -540, "z0": 0, "z1": 360, "kind": "shopfront", "mullions": 4},
        {"u0": -340,  "u1": 340,  "z0": 0, "z1": 360, "kind": "shopfront", "mullions": 4},
        {"u0": 540,   "u1": 1220, "z0": 0, "z1": 360, "kind": "shopfront", "mullions": 4},
    ], recess=42.0)
    b.add_wall_facade("+y", hy, -hx, hx, 0.0, 560.0, "Mat_Concrete", openings=[
        {"u0": -1000, "u1": -400, "z0": 260, "z1": 440, "kind": "window", "mullions": 3},
        {"u0": 400,   "u1": 1000, "z0": 260, "z1": 440, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 0.0, 560.0, "Mat_Charred", openings=[
        {"u0": -480, "u1": 480, "z0": 0, "z1": 350, "kind": "shopfront", "mullions": 4},
    ], recess=35.0)
    b.add_wall_facade("-x", -hx, -hy, hy, 0.0, 560.0, "Mat_Charred", openings=[
        {"u0": -480, "u1": 480, "z0": 0, "z1": 350, "kind": "shopfront", "mullions": 4},
    ], recess=35.0)

    # Iconic Five Mile Central Otago schist structural corner piers + rhythmic upper warm cedar timber fins!
    for px in (-1380, -440, 440, 1380):
        b.add_box(px - 42, px + 42, -hy - 28, -hy + 12, 0.0, 585.0, "Mat_Stone")
    # Vertical architectural timber louver fins across upper fascia
    for fx in range(-1240, 1260, 75):
        b.add_box(fx - 7, fx + 7, -hy - 26, -hy + 2, 405.0, 555.0, "Mat_Timber")

    # Cantilevered steel retail walkway canopy
    b.add_box(-hx - 15, hx + 15, -hy - 290, -hy, 370.0, 402.0, "Mat_DarkMetal")
    b.add_quad((-hx, -hy, 368.0), (hx, -hy, 368.0), (hx, -hy - 280, 368.0), (-hx, -hy - 280, 368.0), "Mat_Timber")
    # Clean sloped Colorsteel commercial roof behind dark parapet
    b.add_monopitch_roof(-hx, hx, -hy, hy, 610.0, 550.0, overhang=45.0, mat_wall="Mat_Charred")
    b.export_obj("SM_NZArch_RetailPavilion_B.obj")


def build_alpine_hotel_c():
    """8. Queenstown 3-story alpine lodge/hotel (24m x 12.4m) with schist base, stacked 3D balconies & pitched alpine roof."""
    b = ArchBuilder()
    hx, hy = 1200.0, 620.0
    b.add_box(-hx - 10, hx + 10, -hy - 10, hy + 10, -340.0, 0.0, "Mat_Stone", skip_bottom=True)

    # Ground floor (0..350cm): Central Otago schist lobby & reception glazing
    b.add_wall_facade("-y", -hy, -hx, hx, 0.0, 350.0, "Mat_Stone", openings=[
        {"u0": -1050, "u1": -420, "z0": 35, "z1": 285, "kind": "window", "mullions": 3},
        {"u0": -260,  "u1": 260,  "z0": 0,  "z1": 300, "kind": "shopfront", "mullions": 3},
        {"u0": 420,   "u1": 1050, "z0": 35, "z1": 285, "kind": "window", "mullions": 3},
    ], recess=32.0)
    b.add_wall_facade("+y", hy, -hx, hx, 0.0, 350.0, "Mat_Stone", openings=[
        {"u0": -980, "u1": -360, "z0": 60, "z1": 270, "kind": "window", "mullions": 3},
        {"u0": 360,  "u1": 980,  "z0": 60, "z1": 270, "kind": "window", "mullions": 3},
    ])
    b.add_wall_facade("+x", hx, -hy, hy, 0.0, 350.0, "Mat_Stone", openings=[
        {"u0": -360, "u1": 360, "z0": 60, "z1": 270, "kind": "window", "mullions": 2},
    ])
    b.add_wall_facade("-x", -hx, -hy, hy, 0.0, 350.0, "Mat_Stone", openings=[
        {"u0": -360, "u1": 360, "z0": 60, "z1": 270, "kind": "window", "mullions": 2},
    ])

    # Timber hotel porte-cochere / entrance canopy
    b.add_box(-330, 330, -hy - 280, -hy, 315.0, 348.0, "Mat_DarkMetal")
    b.add_box(-315, -295, -hy - 260, -hy - 240, 0.0, 318.0, "Mat_Stone")
    b.add_box(295, 315, -hy - 260, -hy - 240, 0.0, 318.0, "Mat_Stone")

    # 2nd & 3rd guest floors (350..660cm plaster, 660..970cm warm stained cedar!) with stacked 3D glass balconies!
    for f_idx, (z0, z1, wmat) in enumerate(((350.0, 660.0, "Mat_Plaster"), (660.0, 970.0, "Mat_Cedar"))):
        b.add_wall_facade("-y", -hy, -hx, hx, z0, z1, wmat, openings=[
            {"u0": -1080, "u1": -620, "z0": z0 + 25, "z1": z1 - 45, "kind": "window", "mullions": 2},
            {"u0": -480,  "u1": -60,  "z0": z0 + 25, "z1": z1 - 45, "kind": "window", "mullions": 2},
            {"u0": 60,    "u1": 480,  "z0": z0 + 25, "z1": z1 - 45, "kind": "window", "mullions": 2},
            {"u0": 620,   "u1": 1080, "z0": z0 + 25, "z1": z1 - 45, "kind": "window", "mullions": 2},
        ], recess=26.0)
        b.add_wall_facade("+y", hy, -hx, hx, z0, z1, wmat, openings=[
            {"u0": -1020, "u1": -420, "z0": z0 + 55, "z1": z1 - 55, "kind": "window", "mullions": 3},
            {"u0": 420,   "u1": 1020, "z0": z0 + 55, "z1": z1 - 55, "kind": "window", "mullions": 3},
        ])
        b.add_wall_facade("+x", hx, -hy, hy, z0, z1, wmat, openings=[
            {"u0": -380, "u1": 380, "z0": z0 + 55, "z1": z1 - 55, "kind": "window", "mullions": 2},
        ])
        b.add_wall_facade("-x", -hx, -hy, hy, z0, z1, wmat, openings=[
            {"u0": -380, "u1": 380, "z0": z0 + 55, "z1": z1 - 55, "kind": "window", "mullions": 2},
        ])
        # Stacked guest balconies on left & right wings
        b.add_balcony(-1110, -590, -hy - 175, -hy, z0 + 4.0)
        b.add_balcony(590, 1110, -hy - 175, -hy, z0 + 4.0)

    # Grand alpine pitched gable roof + twin stone chimneys!
    b.add_gable_roof(-hx, hx, -hy, hy, 970.0, 290.0, overhang=95.0, axis="x", mat_gable="Mat_Cedar")
    b.add_stone_chimney(-hx + 15.0, 0.0, 0.0, 1330.0, sx=150.0, sy=120.0)
    b.add_stone_chimney(hx - 15.0, 0.0, 0.0, 1330.0, sx=150.0, sy=120.0)
    b.export_obj("SM_NZArch_AlpineHotel_C.obj")


if __name__ == "__main__":
    build_alpine_chalet_a()
    build_alpine_villa_b()
    build_charred_modern_c()
    build_otago_cottage_d()
    build_townhouse_e()
    build_commercial_plaza_a()
    build_retail_pavilion_b()
    build_alpine_hotel_c()
    print("[NZArch] ALL 8 TRUE 3D Southern NZ Architectural Prefabs generated cleanly!")
