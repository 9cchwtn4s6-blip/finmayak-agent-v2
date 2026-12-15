"""
Build the complete Pixar-style Rig (Armature + B-Bone IK Limbs + Foot Roll + Articulated 4-Finger Hands
+ Floating Diamond + Facial Shape-Key Drivers) for the Mascot in Blender 4.2.
Input:  mascot_model.blend
Output: mascot_rigged.blend
"""

import math
import os
import bpy
from mathutils import Vector, Matrix


PROJECT_DIR = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d"
BLEND_MODEL_PATH = os.path.join(PROJECT_DIR, "mascot_model.blend")
BLEND_RIG_PATH = os.path.join(PROJECT_DIR, "mascot_rigged.blend")


def smoothstep(edge0, edge1, x):
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def ensure_vgroup(obj, name):
    vg = obj.vertex_groups.get(name)
    if vg is None:
        vg = obj.vertex_groups.new(name=name)
    return vg


def bind_object_to_armature(obj, rig_obj):
    mod = obj.modifiers.get("Armature")
    if mod is None:
        mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        # Move Armature BEFORE Subsurf in modifier stack for ultra-smooth deformation!
        bpy.context.view_layer.objects.active = obj
        while obj.modifiers[0] != mod:
            bpy.ops.object.modifier_move_up(modifier=mod.name)
    mod.object = rig_obj
    mod.use_vertex_groups = True


def add_single_bone_weights(obj, bone_name):
    vg = ensure_vgroup(obj, bone_name)
    all_idx = [v.index for v in obj.data.vertices]
    vg.add(all_idx, 1.0, "REPLACE")


def add_body_weights(body_obj):
    """Smooth Z-gradient weights across DEF_Body_Bot, DEF_Body_Mid, DEF_Body_Top (face region Z>=1.26 locked 100% to Top)."""
    vg_bot = ensure_vgroup(body_obj, "DEF_Body_Bot")
    vg_mid = ensure_vgroup(body_obj, "DEF_Body_Mid")
    vg_top = ensure_vgroup(body_obj, "DEF_Body_Top")

    for v in body_obj.data.vertices:
        z = v.co.z
        w_bot = 1.0 - smoothstep(0.80, 0.94, z)
        w_top = smoothstep(1.13, 1.25, z)
        w_mid = max(0.0, 1.0 - w_bot - w_top)
        tot = w_bot + w_mid + w_top
        if tot < 1e-6:
            w_mid = 1.0
            tot = 1.0
        if w_bot > 1e-4:
            vg_bot.add([v.index], w_bot / tot, "REPLACE")
        if w_mid > 1e-4:
            vg_mid.add([v.index], w_mid / tot, "REPLACE")
        if w_top > 1e-4:
            vg_top.add([v.index], w_top / tot, "REPLACE")


def add_limb_tube_weights(obj, bone_upper, bone_lower, bone_tip, p_start, p_end):
    """Smooth analytical weights along a cylindrical limb tube, locking the terminal wrist/ankle tip into the hand/shoe bone so it never clips the cuff!"""
    vg_u = ensure_vgroup(obj, bone_upper)
    vg_l = ensure_vgroup(obj, bone_lower)
    vg_t = ensure_vgroup(obj, bone_tip)
    s = Vector(p_start)
    e = Vector(p_end)
    axis = e - s
    len_sq = axis.length_squared

    for v in obj.data.vertices:
        t = (v.co - s).dot(axis) / len_sq
        t = max(0.0, min(1.0, t))
        wl_raw = smoothstep(0.36, 0.64, t)
        wt = smoothstep(0.86, 0.97, t)
        wu = (1.0 - wl_raw) * (1.0 - wt)
        wl = wl_raw * (1.0 - wt)
        if wu > 1e-4:
            vg_u.add([v.index], wu, "REPLACE")
        if wl > 1e-4:
            vg_l.add([v.index], wl, "REPLACE")
        if wt > 1e-4:
            vg_t.add([v.index], wt, "REPLACE")


def dist_point_to_segment(pt, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return (pt - a).length, 0.0
    t = max(0.0, min(1.0, (pt - a).dot(ab) / l2))
    proj = a + ab * t
    return (pt - proj).length, t


def add_glove_weights(glove_obj, rig_obj, side_tag, side_sign):
    """
    Assign clean region-aware soft weights for palm + 4 multi-joint digits so fingers never pull neighboring fingers!
    Coordinates are in glove_obj local space (wrist at 0,0,0; palm extends along +X*side_sign).
    """
    palm_name = f"DEF_Hand_{side_tag}"
    vg_palm = ensure_vgroup(glove_obj, palm_name)

    # Digit definitions in glove local space: (prefix, [(p0, p1), ...])
    def sc(pt):
        return Vector((pt[0] * side_sign, pt[1], pt[2]))

    digits = {
        f"DEF_Thumb_{side_tag}": [
            (sc((0.068, -0.008, 0.048)), sc((0.095, -0.018, 0.088))),
            (sc((0.095, -0.018, 0.088)), sc((0.120, -0.028, 0.125))),
        ],
        f"DEF_Index_{side_tag}": [
            (sc((0.114, -0.002, 0.038)), sc((0.142, -0.004, 0.042))),
            (sc((0.142, -0.004, 0.042)), sc((0.172, -0.006, 0.046))),
            (sc((0.172, -0.006, 0.046)), sc((0.200, -0.009, 0.050))),
        ],
        f"DEF_Middle_{side_tag}": [
            (sc((0.118, -0.002, 0.000)), sc((0.148, -0.004, 0.000))),
            (sc((0.148, -0.004, 0.000)), sc((0.180, -0.006, 0.000))),
            (sc((0.180, -0.006, 0.000)), sc((0.212, -0.009, 0.000))),
        ],
        f"DEF_Pinky_{side_tag}": [
            (sc((0.112, -0.002, -0.038)), sc((0.138, -0.004, -0.042))),
            (sc((0.138, -0.004, -0.042)), sc((0.164, -0.006, -0.046))),
            (sc((0.164, -0.006, -0.046)), sc((0.190, -0.009, -0.050))),
        ],
    }

    # Pre-create vertex groups
    digit_vgs = {}
    for dname, segs in digits.items():
        digit_vgs[dname] = [ensure_vgroup(glove_obj, f"{dname}_{i+1}") for i in range(len(segs))]

    for v in glove_obj.data.vertices:
        p = v.co
        ax = p.x * side_sign  # forward along hand

        # Cuff & palm heel (ax < 0.072 and not in thumb region) -> 100% palm
        # Check nearest digit by capsule distance
        best_digit = None
        best_dist = 999.0
        for dname, segs in digits.items():
            # Whole-digit line approximation
            d0 = segs[0][0]
            d1 = segs[-1][1]
            dist, _ = dist_point_to_segment(p, d0, d1)
            if dist < best_dist:
                best_dist = dist
                best_digit = dname

        # Is vertex inside a digit zone?
        # Thumb zone: z > 0.054 or (ax > 0.055 and z > 0.044 and best_digit.startswith("DEF_Thumb"))
        is_thumb = (best_digit == f"DEF_Thumb_{side_tag}") and (p.z > 0.045)
        is_finger = (best_digit != f"DEF_Thumb_{side_tag}") and (ax > 0.106)

        if not (is_thumb or is_finger):
            vg_palm.add([v.index], 1.0, "REPLACE")
        else:
            segs = digits[best_digit]
            # Distance from root of digit determines palm blend + phalanx weights!
            root_pt = segs[0][0]
            tip_pt = segs[-1][1]
            d_axis = (tip_pt - root_pt).normalized()
            prog = (p - root_pt).dot(d_axis)
            total_len = (tip_pt - root_pt).length
            u = prog / total_len

            w_palm = 1.0 - smoothstep(-0.08, 0.14, u)
            w_dig = 1.0 - w_palm
            if w_palm > 1e-4:
                vg_palm.add([v.index], w_palm, "REPLACE")

            if w_dig > 1e-4:
                # Distribute w_dig across phalanx 1..N cleanly
                n_s = len(segs)
                ph_w = [0.0] * n_s
                if n_s == 2:
                    w2 = smoothstep(0.35, 0.62, u)
                    ph_w[0] = 1.0 - w2
                    ph_w[1] = w2
                else:
                    w2 = smoothstep(0.22, 0.44, u)
                    w3 = smoothstep(0.56, 0.78, u)
                    ph_w[0] = 1.0 - w2
                    ph_w[1] = max(0.0, w2 - w3)
                    ph_w[2] = w3
                for idx_s, w_s in enumerate(ph_w):
                    val = w_dig * w_s
                    if val > 1e-4:
                        digit_vgs[best_digit][idx_s].add([v.index], val, "REPLACE")


def create_driver_prop(target_id, data_path, prop_owner_bone_name, rig_obj, prop_name, expr_str=None, index=-1):
    """Add a driver to `target_id.data_path` driven by `rig_obj.pose.bones[prop_owner_bone_name][prop_name]`."""
    fcurve = target_id.driver_add(data_path) if index < 0 else target_id.driver_add(data_path, index)
    drv = fcurve.driver
    drv.type = "SCRIPTED"
    var = drv.variables.new()
    var.name = "v"
    var.type = "SINGLE_PROP"
    tgt = var.targets[0]
    tgt.id_type = "OBJECT"
    tgt.id = rig_obj
    tgt.data_path = f'pose.bones["{prop_owner_bone_name}"]["{prop_name}"]'
    drv.expression = expr_str if expr_str else "v"
    return drv


def build_rig():
    bpy.ops.wm.open_mainfile(filepath=BLEND_MODEL_PATH)
    scene = bpy.context.scene

    # Remove old rig if re-running
    if "Mascot_Rig" in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects["Mascot_Rig"], do_unlink=True)

    col_char = bpy.data.collections.get("Mascot_Character") or scene.collection

    arm_data = bpy.data.armatures.new("Armature_Mascot")
    arm_data.display_type = "BBONE"
    arm_data.show_names = False
    rig = bpy.data.objects.new("Mascot_Rig", arm_data)
    col_char.objects.link(rig)
    rig.show_in_front = True

    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent=None, deform=True, connected=False, roll=0.0):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        b.use_deform = deform
        b.use_connect = connected
        b.roll = roll
        if parent:
            b.parent = parent
        return b

    # 1. Master Hierarchy
    ctrl_root = add_bone("CTRL_Root", (0.0, 0.0, 0.0), (0.0, -0.35, 0.0), deform=False)
    ctrl_air_spin = add_bone("CTRL_Air_Spin", (0.02, 0.0, 0.95), (0.02, 0.0, 1.32), parent=ctrl_root, deform=False)
    ctrl_cog = add_bone("CTRL_COG", (0.02, 0.0, 0.54), (0.02, 0.0, 0.74), parent=ctrl_air_spin, deform=False)

    # 2. Spine (3 segments with clean upper face block)
    def_bot = add_bone("DEF_Body_Bot", (0.02, 0.0, 0.54), (0.02, 0.0, 0.88), parent=ctrl_cog, deform=True)
    def_mid = add_bone("DEF_Body_Mid", (0.02, 0.0, 0.88), (0.02, 0.0, 1.20), parent=def_bot, deform=True, connected=True)
    def_top = add_bone("DEF_Body_Top", (0.02, 0.0, 1.20), (0.02, 0.0, 1.54), parent=def_mid, deform=True, connected=True)

    # 3. Floating Diamond & Facial Rig Bones
    ctrl_diamond = add_bone("CTRL_Diamond", (0.42, 0.0, 1.875), (0.42, 0.0, 2.18), parent=def_top, deform=True)
    ctrl_face = add_bone("CTRL_Face", (0.442, -0.32, 1.38), (0.442, -0.32, 1.48), parent=def_top, deform=False)

    def_eye_r = add_bone("DEF_Eye_R", (0.358, -0.197, 1.376), (0.358, -0.25, 1.376), parent=def_top, deform=True)
    def_eye_l = add_bone("DEF_Eye_L", (0.526, -0.197, 1.376), (0.526, -0.25, 1.376), parent=def_top, deform=True)
    def_brow_r = add_bone("DEF_Brow_R", (0.346, -0.198, 1.442), (0.346, -0.24, 1.442), parent=def_top, deform=True)
    def_brow_l = add_bone("DEF_Brow_L", (0.536, -0.198, 1.444), (0.536, -0.24, 1.444), parent=def_top, deform=True)
    def_mouth = add_bone("DEF_Mouth", (0.442, -0.198, 1.334), (0.442, -0.25, 1.334), parent=def_top, deform=True)

    # 4. Rubber-Hose Arms (2-bone B-Bone IK + Pole + Articulated 4-Finger Gloves)
    arm_configs = [
        ("L", +1.0, (0.60, 0.0, 1.06), (1.03, 0.0, 1.06), def_mid, (0.626, 0.0, 1.06)),
        ("R", -1.0, (-0.60, 0.0, 0.77), (-1.03, 0.0, 0.77), def_bot, (-0.626, 0.0, 0.77)),
    ]
    for tag, s, p_sh, p_wr, body_parent, p_sock in arm_configs:
        sock = add_bone(f"DEF_Socket_Arm_{tag}", p_sock, (p_sock[0] + 0.05 * s, p_sock[1], p_sock[2]), parent=body_parent, deform=True)
        # Tiny 4mm +Y pre-bend at elbow so IK always bends smoothly backward/downward!
        p_el = ((p_sh[0] + p_wr[0]) * 0.5, 0.005, p_sh[2] - 0.003)
        b_up = add_bone(f"DEF_Arm_Upper_{tag}", p_sh, p_el, parent=body_parent, deform=True)
        b_lo = add_bone(f"DEF_Arm_Lower_{tag}", p_el, p_wr, parent=b_up, deform=True, connected=True)
        b_up.bbone_segments = 10
        b_lo.bbone_segments = 10
        b_up.bbone_x = 0.025
        b_up.bbone_z = 0.025
        b_lo.bbone_x = 0.025
        b_lo.bbone_z = 0.025

        # IK targets
        ik_hand = add_bone(f"IK_Hand_{tag}", p_wr, (p_wr[0] + 0.14 * s, p_wr[1], p_wr[2]), parent=ctrl_air_spin, deform=False)
        pole_el = add_bone(f"Pole_Elbow_{tag}", (p_el[0], 0.65, p_el[2] - 0.15), (p_el[0], 0.75, p_el[2] - 0.15), parent=ctrl_air_spin, deform=False)

        # Wrist/Palm + 4 Articulated Digits
        wr_loc = Vector((1.02 * s, 0.0, p_wr[2]))
        def gpt(lx, ly, lz):
            return (wr_loc.x + lx * s, wr_loc.y + ly, wr_loc.z + lz)

        b_hand = add_bone(f"DEF_Hand_{tag}", wr_loc, gpt(0.11, 0.0, 0.0), parent=b_lo, deform=True, connected=False)

        # Thumb (2 joints)
        t1 = add_bone(f"DEF_Thumb_{tag}_1", gpt(0.068, -0.008, 0.048), gpt(0.095, -0.018, 0.088), parent=b_hand, deform=True)
        t2 = add_bone(f"DEF_Thumb_{tag}_2", gpt(0.095, -0.018, 0.088), gpt(0.120, -0.028, 0.125), parent=t1, deform=True, connected=True)

        # Index (3 joints)
        i1 = add_bone(f"DEF_Index_{tag}_1", gpt(0.114, -0.002, 0.038), gpt(0.142, -0.004, 0.042), parent=b_hand, deform=True)
        i2 = add_bone(f"DEF_Index_{tag}_2", gpt(0.142, -0.004, 0.042), gpt(0.172, -0.006, 0.046), parent=i1, deform=True, connected=True)
        i3 = add_bone(f"DEF_Index_{tag}_3", gpt(0.172, -0.006, 0.046), gpt(0.200, -0.009, 0.050), parent=i2, deform=True, connected=True)

        # Middle (3 joints)
        m1 = add_bone(f"DEF_Middle_{tag}_1", gpt(0.118, -0.002, 0.000), gpt(0.148, -0.004, 0.000), parent=b_hand, deform=True)
        m2 = add_bone(f"DEF_Middle_{tag}_2", gpt(0.148, -0.004, 0.000), gpt(0.180, -0.006, 0.000), parent=m1, deform=True, connected=True)
        m3 = add_bone(f"DEF_Middle_{tag}_3", gpt(0.180, -0.006, 0.000), gpt(0.212, -0.009, 0.000), parent=m2, deform=True, connected=True)

        # Pinky (3 joints)
        p1 = add_bone(f"DEF_Pinky_{tag}_1", gpt(0.112, -0.002, -0.038), gpt(0.138, -0.004, -0.042), parent=b_hand, deform=True)
        p2 = add_bone(f"DEF_Pinky_{tag}_2", gpt(0.138, -0.004, -0.042), gpt(0.164, -0.006, -0.046), parent=p1, deform=True, connected=True)
        p3 = add_bone(f"DEF_Pinky_{tag}_3", gpt(0.164, -0.006, -0.046), gpt(0.190, -0.009, -0.050), parent=p2, deform=True, connected=True)

    # 5. Rubber-Hose Legs & Foot-Roll Shoes
    leg_configs = [
        ("L", 0.23),
        ("R", -0.17),
    ]
    for tag, lx in leg_configs:
        add_bone(f"DEF_Socket_Leg_{tag}", (lx, 0.0, 0.546), (lx, 0.0, 0.58), parent=def_bot, deform=True)
        p_hip = (lx, 0.0, 0.58)
        p_knee = (lx, -0.005, 0.37)  # 5mm forward pre-bend for clean knee IK!
        p_ank = (lx, 0.0, 0.16)

        l_up = add_bone(f"DEF_Leg_Upper_{tag}", p_hip, p_knee, parent=def_bot, deform=True)
        l_lo = add_bone(f"DEF_Leg_Lower_{tag}", p_knee, p_ank, parent=l_up, deform=True, connected=True)
        l_up.bbone_segments = 10
        l_lo.bbone_segments = 10
        l_up.bbone_x = 0.025
        l_up.bbone_z = 0.025
        l_lo.bbone_x = 0.025
        l_lo.bbone_z = 0.025

        # Foot Roll Rig (IK_Foot -> Heel -> Toe -> Shoe & IK_Ankle)
        ik_foot = add_bone(f"IK_Foot_{tag}", (lx, 0.0, 0.0), (lx, -0.24, 0.0), parent=ctrl_air_spin, deform=False)
        heel_p = add_bone(f"Foot_Heel_{tag}", (lx, 0.095, 0.0), (lx, 0.04, 0.0), parent=ik_foot, deform=False)
        toe_p = add_bone(f"Foot_Toe_{tag}", (lx, -0.235, 0.0), (lx, -0.14, 0.0), parent=heel_p, deform=False)
        ball_p = add_bone(f"Foot_Ball_{tag}", (lx, -0.09, 0.05), (lx, 0.0, 0.05), parent=toe_p, deform=False)
        def_shoe = add_bone(f"DEF_Shoe_{tag}", (lx, -0.025, 0.0), (lx, -0.025, 0.16), parent=ball_p, deform=True)
        ik_ank = add_bone(f"IK_Ankle_{tag}", p_ank, (lx, 0.0, 0.08), parent=ball_p, deform=False)
        add_bone(f"Pole_Knee_{tag}", (lx, -0.75, 0.37), (lx, -0.85, 0.37), parent=ctrl_air_spin, deform=False)

    # -----------------------------------------------------------------------
    # POSE MODE: CONSTRAINTS, B-BONE HANDLES, ROTATION MODES, CUSTOM PROPS
    # -----------------------------------------------------------------------
    bpy.ops.object.mode_set(mode="POSE")
    pb = rig.pose.bones

    # Inherit scale tuning (must happen after exiting EDIT mode so arm_data.bones is synced!)
    for bname in ("DEF_Body_Mid", "DEF_Body_Top", "DEF_Arm_Upper_L", "DEF_Arm_Upper_R",
                  "DEF_Leg_Upper_L", "DEF_Leg_Upper_R", "DEF_Socket_Arm_L", "DEF_Socket_Arm_R",
                  "DEF_Socket_Leg_L", "DEF_Socket_Leg_R"):
        arm_data.bones[bname].inherit_scale = "NONE"
    for bname in ("CTRL_Diamond", "DEF_Eye_L", "DEF_Eye_R", "DEF_Brow_L", "DEF_Brow_R", "DEF_Mouth"):
        arm_data.bones[bname].inherit_scale = "FIX_SHEAR"

    # Use clean Euler XYZ on control bones so curves & 360 spin are completely predictable
    for pbone in pb:
        pbone.rotation_mode = "XYZ"

    # B-Bone handle tuning for silky-smooth rubber hose C-arcs + natural cuff/collar entry alignment!
    for tag in ("L", "R"):
        b_up = rig.data.bones[f"DEF_Arm_Upper_{tag}"]
        b_lo = rig.data.bones[f"DEF_Arm_Lower_{tag}"]
        b_up.bbone_handle_type_start = "AUTO"
        b_up.bbone_handle_type_end = "AUTO"
        b_up.bbone_easein = 0.15
        b_up.bbone_easeout = 1.0
        b_lo.bbone_handle_type_start = "AUTO"
        b_lo.bbone_handle_type_end = "ABSOLUTE"
        b_lo.bbone_custom_handle_end = rig.data.bones[f"DEF_Hand_{tag}"]
        b_lo.bbone_easein = 1.0
        b_lo.bbone_easeout = 0.30

        l_up = rig.data.bones[f"DEF_Leg_Upper_{tag}"]
        l_lo = rig.data.bones[f"DEF_Leg_Lower_{tag}"]
        l_up.bbone_handle_type_start = "AUTO"
        l_up.bbone_handle_type_end = "AUTO"
        l_up.bbone_easein = 0.15
        l_up.bbone_easeout = 1.0
        l_lo.bbone_handle_type_start = "AUTO"
        l_lo.bbone_handle_type_end = "ABSOLUTE"
        l_lo.bbone_custom_handle_end = rig.data.bones[f"DEF_Shoe_{tag}"]
        l_lo.bbone_easein = 1.0
        l_lo.bbone_easeout = 0.30

    # Arm IK & Hand Orientation
    for tag in ("L", "R"):
        c_ik = pb[f"DEF_Arm_Lower_{tag}"].constraints.new("IK")
        c_ik.target = rig
        c_ik.subtarget = f"IK_Hand_{tag}"
        c_ik.pole_target = rig
        c_ik.pole_subtarget = f"Pole_Elbow_{tag}"
        c_ik.chain_count = 2
        c_ik.pole_angle = math.radians(-90.0)

        c_rot = pb[f"DEF_Hand_{tag}"].constraints.new("COPY_ROTATION")
        c_rot.target = rig
        c_rot.subtarget = f"IK_Hand_{tag}"

    # Leg IK
    for tag in ("L", "R"):
        c_ik = pb[f"DEF_Leg_Lower_{tag}"].constraints.new("IK")
        c_ik.target = rig
        c_ik.subtarget = f"IK_Ankle_{tag}"
        c_ik.pole_target = rig
        c_ik.pole_subtarget = f"Pole_Knee_{tag}"
        c_ik.chain_count = 2
        c_ik.pole_angle = math.radians(-90.0)

    # Custom Properties on CTRL_Face for unified Armature Action animation!
    cf = pb["CTRL_Face"]
    face_props = [
        "mouth_A", "mouth_O", "mouth_E", "mouth_smile_open", "mouth_smile_wide", "mouth_effort",
        "blink_L", "blink_R", "eye_happy", "eye_wide", "eye_squint",
        "brow_raise_L", "brow_raise_R", "brow_furrow", "brow_sad",
        "eye_look_x", "eye_look_y",
    ]
    for pname in face_props:
        cf[pname] = 0.0
        ui = cf.id_properties_ui(pname)
        if pname.startswith("eye_look"):
            ui.update(min=-1.0, max=1.0, soft_min=-1.0, soft_max=1.0)
        else:
            ui.update(min=0.0, max=1.0, soft_min=0.0, soft_max=1.0)

    bpy.ops.object.mode_set(mode="OBJECT")

    # -----------------------------------------------------------------------
    # BIND ALL MESHES & WIRE DRIVERS
    # -----------------------------------------------------------------------
    body = bpy.data.objects["Mascot_Body"]
    add_body_weights(body)
    bind_object_to_armature(body, rig)

    diamond = bpy.data.objects["Mascot_Diamond"]
    add_single_bone_weights(diamond, "CTRL_Diamond")
    bind_object_to_armature(diamond, rig)

    # Sockets
    for sname, bname in [
        ("Socket_Arm_R", "DEF_Socket_Arm_R"),
        ("Socket_Arm_L", "DEF_Socket_Arm_L"),
        ("Socket_Leg_R", "DEF_Socket_Leg_R"),
        ("Socket_Leg_L", "DEF_Socket_Leg_L"),
    ]:
        sobj = bpy.data.objects[sname]
        add_single_bone_weights(sobj, bname)
        bind_object_to_armature(sobj, rig)

    # Arms
    arm_l = bpy.data.objects["Mascot_Arm_L"]
    add_limb_tube_weights(arm_l, "DEF_Arm_Upper_L", "DEF_Arm_Lower_L", "DEF_Hand_L", (0.60, 0.0, 1.06), (1.032, 0.0, 1.06))
    bind_object_to_armature(arm_l, rig)

    arm_r = bpy.data.objects["Mascot_Arm_R"]
    add_limb_tube_weights(arm_r, "DEF_Arm_Upper_R", "DEF_Arm_Lower_R", "DEF_Hand_R", (-0.60, 0.0, 0.77), (-1.032, 0.0, 0.77))
    bind_object_to_armature(arm_r, rig)

    # Gloves
    glove_l = bpy.data.objects["Mascot_Glove_L"]
    add_glove_weights(glove_l, rig, "L", +1.0)
    bind_object_to_armature(glove_l, rig)

    glove_r = bpy.data.objects["Mascot_Glove_R"]
    add_glove_weights(glove_r, rig, "R", -1.0)
    bind_object_to_armature(glove_r, rig)

    # Legs
    leg_l = bpy.data.objects["Mascot_Leg_L"]
    add_limb_tube_weights(leg_l, "DEF_Leg_Upper_L", "DEF_Leg_Lower_L", "DEF_Shoe_L", (0.23, 0.0, 0.58), (0.23, 0.0, 0.16))
    bind_object_to_armature(leg_l, rig)

    leg_r = bpy.data.objects["Mascot_Leg_R"]
    add_limb_tube_weights(leg_r, "DEF_Leg_Upper_R", "DEF_Leg_Lower_R", "DEF_Shoe_R", (-0.17, 0.0, 0.58), (-0.17, 0.0, 0.16))
    bind_object_to_armature(leg_r, rig)

    # Shoes
    shoe_l = bpy.data.objects["Mascot_Shoe_L"]
    add_single_bone_weights(shoe_l, "DEF_Shoe_L")
    bind_object_to_armature(shoe_l, rig)

    shoe_r = bpy.data.objects["Mascot_Shoe_R"]
    add_single_bone_weights(shoe_r, "DEF_Shoe_R")
    bind_object_to_armature(shoe_r, rig)

    # Face objects bound to DEF_Eye_* / DEF_Brow_* / DEF_Mouth
    for ename, bname, blink_prop in [
        ("Mascot_Eye_L", "DEF_Eye_L", "blink_L"),
        ("Mascot_Eye_R", "DEF_Eye_R", "blink_R"),
    ]:
        eobj = bpy.data.objects[ename]
        add_single_bone_weights(eobj, bname)
        bind_object_to_armature(eobj, rig)
        sk = eobj.data.shape_keys
        create_driver_prop(sk.key_blocks["Blink"], "value", "CTRL_Face", rig, blink_prop)
        create_driver_prop(sk.key_blocks["Happy"], "value", "CTRL_Face", rig, "eye_happy")
        create_driver_prop(sk.key_blocks["Wide"], "value", "CTRL_Face", rig, "eye_wide")
        create_driver_prop(sk.key_blocks["Squint"], "value", "CTRL_Face", rig, "eye_squint")

        # Parent catchlight directly to DEF_Eye_* bone so it tracks body bend, squash & eye_look 100%!
        catch = bpy.data.objects[ename + "_Catchlight"]
        w_mat = catch.matrix_world.copy()
        catch.parent = rig
        catch.parent_type = "BONE"
        catch.parent_bone = bname
        bpy.context.view_layer.update()
        catch.matrix_world = w_mat
        for ax_idx in range(3):
            drv = catch.driver_add("scale", ax_idx).driver
            drv.type = "SCRIPTED"
            for vn, pn in [("b", blink_prop), ("h", "eye_happy"), ("w", "eye_wide")]:
                var = drv.variables.new()
                var.name = vn
                var.type = "SINGLE_PROP"
                var.targets[0].id_type = "OBJECT"
                var.targets[0].id = rig
                var.targets[0].data_path = f'pose.bones["CTRL_Face"]["{pn}"]'
            drv.expression = "max(0.0, 1.0 - 2.2 * min(1.0, b + h)) * (1.0 + 0.15 * w)"

    # Eye-look subtle offset drivers on DEF_Eye_L/R
    for bname in ("DEF_Eye_L", "DEF_Eye_R"):
        pb_e = rig.pose.bones[bname]
        # Note: in bone local space for Eye bone (head=(x, -0.197, z), tail=(x, -0.25, z)):
        # Bone Y is world +Z (up), Bone X is world -X or +X? Let's test/check or use world offset!
        # Even safer: create driver directly on Eye bone's local X/Y/Z? Let's compute exact bone matrix axes!
        # Wait: Head -> Tail is (0, -0.053, 0), roll=0 -> local +Y is (0, -1, 0), local +X is (+1, 0, 0), local +Z is (0, 0, +1)!
        # Let's check: when head=(x, -0.197, z) and tail=(x, -0.25, z), bone Y points along -Y (toward camera),
        # and roll=0 makes bone X point along -X or +X; let's inspect bone.matrix_local!
        b_mat = rig.data.bones[bname].matrix_local.to_3x3()
        x_dir = b_mat.col[0]  # bone local X in armature space
        z_dir = b_mat.col[2]  # bone local Z in armature space
        # Map armature X -> eye_look_x * 0.008, armature Z -> eye_look_y * 0.008
        for axis_i in (0, 2):
            col_v = b_mat.col[axis_i]
            if abs(col_v.x) > 0.5:
                sign = 1.0 if col_v.x > 0 else -1.0
                create_driver_prop(pb_e, "location", "CTRL_Face", rig, "eye_look_x", f"{sign * 0.009} * v", index=axis_i)
            elif abs(col_v.z) > 0.5:
                sign = 1.0 if col_v.z > 0 else -1.0
                create_driver_prop(pb_e, "location", "CTRL_Face", rig, "eye_look_y", f"{sign * 0.009} * v", index=axis_i)

    # Brows
    for bname, bbone, rprop in [
        ("Mascot_Brow_L", "DEF_Brow_L", "brow_raise_L"),
        ("Mascot_Brow_R", "DEF_Brow_R", "brow_raise_R"),
    ]:
        bobj = bpy.data.objects[bname]
        add_single_bone_weights(bobj, bbone)
        bind_object_to_armature(bobj, rig)
        sk = bobj.data.shape_keys
        create_driver_prop(sk.key_blocks["Raise"], "value", "CTRL_Face", rig, rprop)
        create_driver_prop(sk.key_blocks["Furrow"], "value", "CTRL_Face", rig, "brow_furrow")
        create_driver_prop(sk.key_blocks["Sad"], "value", "CTRL_Face", rig, "brow_sad")

    # Mouth Assembly (Lip, Cavity, Tongue, Teeth)
    mouth_map = [
        ("Talk_A", "mouth_A"),
        ("Talk_O", "mouth_O"),
        ("Talk_E", "mouth_E"),
        ("Smile_Open", "mouth_smile_open"),
        ("Smile_Wide", "mouth_smile_wide"),
        ("Effort", "mouth_effort"),
    ]
    for mname in ("Mascot_Mouth_Lip", "Mascot_Mouth_Cavity", "Mascot_Mouth_Tongue", "Mascot_Mouth_Teeth"):
        mobj = bpy.data.objects[mname]
        add_single_bone_weights(mobj, "DEF_Mouth")
        bind_object_to_armature(mobj, rig)
        sk = mobj.data.shape_keys
        for sk_name, prop_name in mouth_map:
            create_driver_prop(sk.key_blocks[sk_name], "value", "CTRL_Face", rig, prop_name)

    bpy.ops.wm.save_as_mainfile(filepath=BLEND_RIG_PATH)
    print("Saved rigged model to:", BLEND_RIG_PATH)


if __name__ == "__main__":
    build_rig()
