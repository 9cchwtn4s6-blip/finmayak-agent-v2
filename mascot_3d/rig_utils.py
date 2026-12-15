"""
Clean world-space & local-space helper utilities for posing and keyframing Mascot_Rig.
"""

import math
from mathutils import Vector, Euler, Matrix


def reset_pose(rig):
    """Reset all pose bones and CTRL_Face properties to neutral rest state."""
    for pb in rig.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
    cf = rig.pose.bones["CTRL_Face"]
    for k in list(cf.keys()):
        if k != "_RNA_UI":
            cf[k] = 0.0


def set_world_loc(rig, bone_name, world_delta):
    """Set pose bone location so its head translates by `world_delta` in armature/world space."""
    pb = rig.pose.bones[bone_name]
    m_local = rig.data.bones[bone_name].matrix_local.to_3x3()
    pb.location = m_local.inverted() @ Vector(world_delta)


def set_world_rot(rig, bone_name, rx_deg=0.0, ry_deg=0.0, rz_deg=0.0):
    """Set pose bone rotation corresponding to world-space XYZ Euler rotation (degrees)."""
    pb = rig.pose.bones[bone_name]
    m_local = rig.data.bones[bone_name].matrix_local.to_3x3()
    r_world = Euler((math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)), "XYZ").to_matrix()
    r_bone = m_local.inverted() @ r_world @ m_local
    pb.rotation_euler = r_bone.to_euler("XYZ")


def set_world_scale(rig, bone_name, sx=1.0, sy=1.0, sz=1.0):
    """Set pose bone scale corresponding to world-space XYZ scale (supports clean volume squash & stretch!)."""
    pb = rig.pose.bones[bone_name]
    m_local = rig.data.bones[bone_name].matrix_local.to_3x3()
    s_vec = Vector((abs(m_local.col[0].x) * sx + abs(m_local.col[0].y) * sy + abs(m_local.col[0].z) * sz,
                    abs(m_local.col[1].x) * sx + abs(m_local.col[1].y) * sy + abs(m_local.col[1].z) * sz,
                    abs(m_local.col[2].x) * sx + abs(m_local.col[2].y) * sy + abs(m_local.col[2].z) * sz))
    pb.scale = s_vec


def set_squash(rig, bone_name, stretch_z=1.0):
    """Volume-preserving vertical squash/stretch on a spine/root bone."""
    lat = 1.0 / math.sqrt(max(0.45, stretch_z))
    set_world_scale(rig, bone_name, lat, lat, stretch_z)


def set_body_squash(rig, stretch_z=1.0):
    """Uniform shear-free volume-preserving squash/stretch across all 3 spine segments."""
    lat = 1.0 / math.sqrt(max(0.45, stretch_z))
    for bname in ("DEF_Body_Bot", "DEF_Body_Mid", "DEF_Body_Top"):
        set_world_scale(rig, bname, lat, lat, stretch_z)


def set_finger_curl(rig, side, finger, curls):
    """
    Curl a finger or thumb cleanly inward toward the palm (-Y front / palm-inward).
    `side`: 'L' or 'R'
    `finger`: 'Index', 'Middle', 'Pinky', or 'Thumb'
    `curls`: tuple of curl angles in degrees (positive = curl into palm!)
    """
    s_sign = 1.0 if side == "L" else -1.0
    if finger == "Thumb":
        # Thumb curls forward (-Y) & slightly inward (-X*s_sign) & down (-Z)
        for i, ang in enumerate(curls[:2]):
            pb = rig.pose.bones[f"DEF_Thumb_{side}_{i+1}"]
            # Local Z points roughly toward (-0.56*s, -0.81, +0.17); rotating around local X curls tip toward -Y/+Z?
            # Use explicit world rotation axis perpendicular to thumb axis & palm normal!
            m_l = rig.data.bones[f"DEF_Thumb_{side}_{i+1}"].matrix_local.to_3x3()
            axis_w = Vector((-0.65 * s_sign, -0.50, 0.55)).normalized()
            r_w = Matrix.Rotation(math.radians(ang), 3, axis_w)
            pb.rotation_euler = (m_l.inverted() @ r_w @ m_l).to_euler("XYZ")
    else:
        for i, ang in enumerate(curls[:3]):
            pb = rig.pose.bones[f"DEF_{finger}_{side}_{i+1}"]
            # Positive curl bends finger toward -Y (palm front!) -> around world Z by -ang*s_sign
            m_l = rig.data.bones[f"DEF_{finger}_{side}_{i+1}"].matrix_local.to_3x3()
            r_w = Matrix.Rotation(math.radians(-ang * s_sign), 3, Vector((0, 0, 1)))
            pb.rotation_euler = (m_l.inverted() @ r_w @ m_l).to_euler("XYZ")


def set_hand_pose(rig, side, preset="relaxed", open_spread=0.0):
    """Apply clean expressive finger presets ('relaxed', 'open', 'fist', 'point', 'present', 'peace')."""
    if preset == "relaxed":
        set_finger_curl(rig, side, "Thumb", (16, 14))
        set_finger_curl(rig, side, "Index", (22, 26, 18))
        set_finger_curl(rig, side, "Middle", (26, 30, 22))
        set_finger_curl(rig, side, "Pinky", (30, 34, 24))
    elif preset == "present":
        # Open welcoming concept-art palm!
        set_finger_curl(rig, side, "Thumb", (4, 6))
        set_finger_curl(rig, side, "Index", (10, 14, 10))
        set_finger_curl(rig, side, "Middle", (14, 18, 12))
        set_finger_curl(rig, side, "Pinky", (18, 22, 14))
    elif preset == "open":
        set_finger_curl(rig, side, "Thumb", (-5, 0))
        set_finger_curl(rig, side, "Index", (-4, 4, 2))
        set_finger_curl(rig, side, "Middle", (-2, 5, 3))
        set_finger_curl(rig, side, "Pinky", (0, 6, 4))
    elif preset == "fist":
        set_finger_curl(rig, side, "Thumb", (42, 46))
        set_finger_curl(rig, side, "Index", (78, 86, 68))
        set_finger_curl(rig, side, "Middle", (82, 88, 70))
        set_finger_curl(rig, side, "Pinky", (84, 88, 72))
    elif preset == "point":
        set_finger_curl(rig, side, "Thumb", (34, 32))
        set_finger_curl(rig, side, "Index", (-4, 4, 2))
        set_finger_curl(rig, side, "Middle", (76, 82, 65))
        set_finger_curl(rig, side, "Pinky", (82, 86, 68))


def set_face(rig, **kwargs):
    """Set CTRL_Face custom properties cleanly (resets unspecified face props only if reset=True)."""
    cf = rig.pose.bones["CTRL_Face"]
    if kwargs.pop("reset", False):
        for k in list(cf.keys()):
            if k != "_RNA_UI":
                cf[k] = 0.0
    for k, v in kwargs.items():
        if k in cf:
            cf[k] = float(v)


def keyframe_all(rig, frame):
    """Insert keyframes on all control & deform bones + CTRL_Face properties cleanly."""
    cf = rig.pose.bones["CTRL_Face"]
    for k in list(cf.keys()):
        if k != "_RNA_UI":
            cf.keyframe_insert(data_path=f'["{k}"]', frame=frame)

    key_bones = [
        "CTRL_Root", "CTRL_Air_Spin", "CTRL_COG",
        "DEF_Body_Bot", "DEF_Body_Mid", "DEF_Body_Top",
        "CTRL_Diamond",
        "IK_Hand_L", "IK_Hand_R", "Pole_Elbow_L", "Pole_Elbow_R",
        "IK_Foot_L", "IK_Foot_R", "Foot_Heel_L", "Foot_Heel_R",
        "Foot_Toe_L", "Foot_Toe_R", "Foot_Ball_L", "Foot_Ball_R",
        "Pole_Knee_L", "Pole_Knee_R",
    ]
    for side in ("L", "R"):
        for d in ("Thumb", "Index", "Middle", "Pinky"):
            n_j = 2 if d == "Thumb" else 3
            for j in range(1, n_j + 1):
                key_bones.append(f"DEF_{d}_{side}_{j}")

    for bname in key_bones:
        pb = rig.pose.bones[bname]
        pb.keyframe_insert(data_path="location", frame=frame)
        pb.keyframe_insert(data_path="rotation_euler", frame=frame)
        pb.keyframe_insert(data_path="scale", frame=frame)
