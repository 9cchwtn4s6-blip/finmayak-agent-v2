"""
Test key rig poses & facial expressions and render inspection sheet:
1. Concept Art Match Pose (exact side-by-side validation!)
2. Talking 'A' + expressive hand gesture + weight shift
3. Talking 'O' + wide eyes + brow raise + point gesture
4. Joyful Celebration (happy ^ ^ eyes + wide open laugh + arms raised + tiptoe hop)
5. Jump Crouch & 360 Mid-Air Spin pose (furrowed brows + effort + 45 deg spin tilt)
"""

import os
import sys
import bpy
from mathutils import Vector

sys.path.insert(0, r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d")
from rig_utils import (
    reset_pose, set_world_loc, set_world_rot, set_squash, set_body_squash,
    set_hand_pose, set_face,
)

BLEND_RIG_PATH = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d\mascot_rigged.blend"
OUT_DIR = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d\renders\inspect"


def render_pose(scene, cam, name, pos, target, lens=58.0):
    cam.data.lens = lens
    cam.location = Vector(pos)
    cam.rotation_euler = (Vector(target) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = os.path.join(OUT_DIR, f"rig_test_{name}.png")
    bpy.ops.render.render(write_still=True)


def run_tests():
    bpy.ops.wm.open_mainfile(filepath=BLEND_RIG_PATH)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = 24
    scene.eevee.use_raytracing = True
    scene.render.resolution_x = 768
    scene.render.resolution_y = 768

    rig = bpy.data.objects["Mascot_Rig"]
    cam = scene.camera

    # --- POSE 1: Concept Art Exact Match ---
    reset_pose(rig)
    # Right arm (viewer left) drapes down in a clean smooth C-arc; Left arm (viewer right) curves out & up palm-up!
    set_world_loc(rig, "IK_Hand_R", (0.14, -0.04, -0.26))
    set_world_rot(rig, "IK_Hand_R", rx_deg=22, ry_deg=-70, rz_deg=-15)
    set_world_loc(rig, "Pole_Elbow_R", (-0.12, -0.10, 0.35))
    set_hand_pose(rig, "R", "relaxed")

    set_world_loc(rig, "IK_Hand_L", (-0.06, -0.05, 0.14))
    set_world_rot(rig, "IK_Hand_L", rx_deg=-65, ry_deg=-22, rz_deg=-10)
    set_world_loc(rig, "Pole_Elbow_L", (0.0, 0.25, -0.50))
    set_hand_pose(rig, "L", "present")

    # Legs slight outward stance matching concept art
    set_world_loc(rig, "IK_Foot_R", (-0.07, 0.0, 0.0))
    set_world_rot(rig, "IK_Foot_R", rz_deg=18)
    set_world_loc(rig, "IK_Foot_L", (0.03, 0.01, 0.0))
    set_world_rot(rig, "IK_Foot_L", rz_deg=-26)

    bpy.context.view_layer.update()
    render_pose(scene, cam, "01_concept_match", (-1.30, -4.35, 1.72), (0.04, 0.0, 1.05), 58)

    # --- POSE 2: Talking 'A' + Gesturing ---
    reset_pose(rig)
    set_world_loc(rig, "CTRL_COG", (-0.04, 0.0, -0.03))
    set_world_rot(rig, "DEF_Body_Mid", rx_deg=5, ry_deg=4, rz_deg=-6)
    set_world_rot(rig, "DEF_Body_Top", rx_deg=-3, ry_deg=3, rz_deg=-4)
    set_world_loc(rig, "IK_Hand_L", (-0.08, -0.22, 0.18))
    set_world_rot(rig, "IK_Hand_L", rx_deg=-45, ry_deg=-20, rz_deg=-35)
    set_hand_pose(rig, "L", "present")
    set_world_loc(rig, "IK_Hand_R", (0.14, -0.14, -0.10))
    set_world_rot(rig, "IK_Hand_R", rx_deg=20, ry_deg=-45, rz_deg=25)
    set_hand_pose(rig, "R", "relaxed")
    set_face(rig, reset=True, mouth_A=1.0, brow_raise_L=0.7, brow_raise_R=0.4, eye_look_x=-0.3)
    bpy.context.view_layer.update()
    render_pose(scene, cam, "02_talk_A_face", (0.22, -1.25, 1.44), (0.44, -0.18, 1.36), 65)

    # --- POSE 3: Joy Celebration (^ ^ Eyes + Big Laugh + Arms Up + Tiptoe Hop) ---
    reset_pose(rig)
    set_world_loc(rig, "CTRL_Air_Spin", (0.0, 0.0, 0.10))
    set_body_squash(rig, stretch_z=1.06)
    set_world_rot(rig, "DEF_Body_Mid", rx_deg=-5, ry_deg=-3, rz_deg=5)
    set_world_loc(rig, "CTRL_Diamond", (0.0, 0.0, 0.12))
    set_world_rot(rig, "CTRL_Diamond", ry_deg=-12, rz_deg=10)
    set_world_loc(rig, "IK_Hand_L", (-0.08, -0.10, 0.36))
    set_world_rot(rig, "IK_Hand_L", rx_deg=-15, ry_deg=40, rz_deg=-20)
    set_world_loc(rig, "Pole_Elbow_L", (0.0, 0.15, -0.55))
    set_hand_pose(rig, "L", "open")
    set_world_loc(rig, "IK_Hand_R", (0.09, -0.10, 0.44))
    set_world_rot(rig, "IK_Hand_R", rx_deg=-15, ry_deg=-42, rz_deg=20)
    set_world_loc(rig, "Pole_Elbow_R", (0.0, 0.15, -0.55))
    set_hand_pose(rig, "R", "fist")
    set_world_rot(rig, "Foot_Toe_L", rx_deg=26)
    set_world_rot(rig, "Foot_Toe_R", rx_deg=26)
    set_face(rig, reset=True, eye_happy=1.0, mouth_smile_open=1.0, brow_raise_L=1.0, brow_raise_R=1.0)
    bpy.context.view_layer.update()
    render_pose(scene, cam, "03_joy", (-1.20, -4.35, 1.75), (0.04, 0.0, 1.15), 58)

    # --- POSE 4: Jump Anticipation Crouch + Effort Expression ---
    reset_pose(rig)
    set_world_loc(rig, "CTRL_COG", (0.0, 0.02, -0.14))
    set_world_rot(rig, "CTRL_COG", rx_deg=8, ry_deg=0, rz_deg=0)
    set_body_squash(rig, stretch_z=0.90)
    set_world_rot(rig, "DEF_Body_Mid", rx_deg=4, ry_deg=0, rz_deg=0)
    set_world_loc(rig, "IK_Hand_L", (-0.06, 0.24, -0.10))
    set_world_rot(rig, "IK_Hand_L", rx_deg=15, ry_deg=-25, rz_deg=45)
    set_world_loc(rig, "Pole_Elbow_L", (0.0, 0.10, 0.55))
    set_hand_pose(rig, "L", "fist")
    set_world_loc(rig, "IK_Hand_R", (0.06, 0.24, -0.02))
    set_world_rot(rig, "IK_Hand_R", rx_deg=15, ry_deg=25, rz_deg=-45)
    set_world_loc(rig, "Pole_Elbow_R", (0.0, 0.10, 0.55))
    set_hand_pose(rig, "R", "fist")
    set_face(rig, reset=True, eye_squint=0.75, mouth_effort=1.0, brow_furrow=0.9)
    bpy.context.view_layer.update()
    render_pose(scene, cam, "04_crouch", (-1.35, -4.20, 1.65), (0.04, 0.0, 0.95), 58)

    # --- POSE 5: Mid-Air 360 Spin (135 deg rotated + tucked legs + O-face!) ---
    reset_pose(rig)
    set_world_loc(rig, "CTRL_Air_Spin", (0.0, 0.0, 0.72))
    set_world_rot(rig, "CTRL_Air_Spin", rx_deg=-8, ry_deg=6, rz_deg=135)
    set_world_loc(rig, "IK_Foot_L", (0.02, 0.04, 0.14))
    set_world_rot(rig, "Foot_Ball_L", rx_deg=-35)
    set_world_loc(rig, "IK_Foot_R", (-0.02, 0.04, 0.14))
    set_world_rot(rig, "Foot_Ball_R", rx_deg=-35)
    set_world_loc(rig, "IK_Hand_L", (-0.06, -0.22, 0.18))
    set_world_rot(rig, "IK_Hand_L", rx_deg=-25, ry_deg=20, rz_deg=-35)
    set_world_loc(rig, "Pole_Elbow_L", (0.0, 0.25, -0.45))
    set_hand_pose(rig, "L", "open")
    set_world_loc(rig, "IK_Hand_R", (0.06, -0.22, 0.24))
    set_world_rot(rig, "IK_Hand_R", rx_deg=-25, ry_deg=-20, rz_deg=35)
    set_world_loc(rig, "Pole_Elbow_R", (0.0, 0.25, -0.45))
    set_hand_pose(rig, "R", "open")
    set_face(rig, reset=True, eye_wide=1.0, mouth_O=0.95, brow_raise_L=1.0, brow_raise_R=1.0)
    bpy.context.view_layer.update()
    render_pose(scene, cam, "05_air_spin", (-1.30, -4.55, 2.05), (0.04, 0.0, 1.45), 55)


if __name__ == "__main__":
    run_tests()
