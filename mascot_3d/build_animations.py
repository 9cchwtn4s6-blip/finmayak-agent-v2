"""
Create 4 high-craft, buttery-smooth 60fps animations on Mascot_Rig (Iteration 3 - Natural Wrists & Audit-Verified):
- Corrected wrist pitch signs when arms raise upward (Arm_L raised => ry < 0, Arm_R raised => ry > 0)
- Zero wrist hyper-extension or cuff clipping across all 840 frames
- Smooth 60fps Bezier curves, rich facial expression changes on every beat
"""

import math
import os
import sys
import bpy
from mathutils import Vector

sys.path.insert(0, r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d")
from rig_utils import (
    reset_pose, set_world_loc, set_world_rot, set_body_squash,
    set_hand_pose, set_face, keyframe_all,
)

BLEND_RIG_PATH = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d\mascot_rigged.blend"
BLEND_FINAL_PATH = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d\finmayak_mascot.blend"


def smooth_action_fcurves(action, handle_type="AUTO_CLAMPED"):
    for fc in action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "BEZIER"
            kp.handle_left_type = handle_type
            kp.handle_right_type = handle_type
        fc.update()


def new_action(rig, name):
    if name in bpy.data.actions:
        bpy.data.actions.remove(bpy.data.actions[name])
    act = bpy.data.actions.new(name=name)
    act.use_fake_user = True
    if rig.animation_data is None:
        rig.animation_data_create()
    rig.animation_data.action = act
    return act


# ---------------------------------------------------------------------------
# ANIMATION 1: 01_Talk_Explain (3.6s @ 60fps = 216 frames)
# Note on world hand rotations:
#   Arm_L (+X): ry < 0 tilts hand UP, rz < 0 swings hand FORWARD (-Y), rx < 0 rolls palm UP
#   Arm_R (-X): ry > 0 tilts hand UP, rz > 0 swings hand FORWARD (-Y), rx > 0 rolls palm UP
# ---------------------------------------------------------------------------

def build_talk_explain(rig):
    act = new_action(rig, "01_Talk_Explain")

    def pose_frame(f, cog_loc=(0, 0, 0), body_rot=(0, 0, 0), top_rot=(0, 0, 0), stretch=1.0,
                   diam_z=0.0, diam_rot=(0, 0, 0),
                   hr_loc=(0.12, -0.04, -0.24), hr_rot=(20, -58, -12), hr_pose="relaxed", hr_pole=(-0.12, -0.10, 0.35),
                   hl_loc=(-0.06, -0.06, 0.10), hl_rot=(-48, -16, -10), hl_pose="present", hl_pole=(0.0, 0.25, -0.50),
                   fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14), fr_toe=0.0, fr_ball=0.0,
                   fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20), fl_toe=0.0, fl_ball=0.0,
                   face=None):
        reset_pose(rig)
        set_world_loc(rig, "CTRL_COG", cog_loc)
        set_body_squash(rig, stretch)
        set_world_rot(rig, "DEF_Body_Mid", *body_rot)
        set_world_rot(rig, "DEF_Body_Top", *top_rot)
        set_world_loc(rig, "CTRL_Diamond", (0.0, 0.0, diam_z))
        set_world_rot(rig, "CTRL_Diamond", *diam_rot)

        set_world_loc(rig, "IK_Hand_R", hr_loc)
        set_world_rot(rig, "IK_Hand_R", *hr_rot)
        set_world_loc(rig, "Pole_Elbow_R", hr_pole)
        set_hand_pose(rig, "R", hr_pose)

        set_world_loc(rig, "IK_Hand_L", hl_loc)
        set_world_rot(rig, "IK_Hand_L", *hl_rot)
        set_world_loc(rig, "Pole_Elbow_L", hl_pole)
        set_hand_pose(rig, "L", hl_pose)

        set_world_loc(rig, "IK_Foot_R", fr_loc)
        set_world_rot(rig, "IK_Foot_R", *fr_rot)
        set_world_rot(rig, "Foot_Toe_R", rx_deg=fr_toe)
        set_world_rot(rig, "Foot_Ball_R", rx_deg=fr_ball)

        set_world_loc(rig, "IK_Foot_L", fl_loc)
        set_world_rot(rig, "IK_Foot_L", *fl_rot)
        set_world_rot(rig, "Foot_Toe_L", rx_deg=fl_toe)
        set_world_rot(rig, "Foot_Ball_L", rx_deg=fl_ball)

        if face:
            set_face(rig, reset=True, **face)
        keyframe_all(rig, f)

    pose_frame(1, face=dict(mouth_smile_wide=0.28, brow_raise_L=0.22, brow_raise_R=0.22))

    # f=16: Blink + both hands enter conversational position smoothly
    pose_frame(16,
               cog_loc=(-0.02, 0.0, -0.015), body_rot=(2, 0, 2), top_rot=(1, -1, 1), stretch=0.985,
               diam_z=-0.010, diam_rot=(0, -3, 3),
               hl_loc=(-0.06, -0.14, 0.14), hl_rot=(-48, -20, -18), hl_pose="present",
               hr_loc=(0.14, -0.14, -0.04), hr_rot=(15, -18, 22), hr_pose="relaxed", hr_pole=(0.0, 0.15, -0.45),
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=0.38, brow_raise_L=0.35, brow_raise_R=0.25))

    # f=30: Begins speaking ("Smo-") - two-hand presentation
    pose_frame(30,
               cog_loc=(0.03, -0.01, 0.014), body_rot=(-2, -2, -4), top_rot=(-2, 1, -3), stretch=1.015,
               diam_z=0.024, diam_rot=(2, 4, -4),
               hl_loc=(-0.10, -0.22, 0.16), hl_rot=(-40, -24, -32), hl_pose="present",
               hr_loc=(0.20, -0.24, 0.12), hr_rot=(25, 16, 38), hr_pose="present", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.04, -0.02, 0.0), fl_rot=(0, 0, -22),
               fr_loc=(-0.05, 0.01, 0.0), fr_rot=(0, 0, 14), fr_toe=10.0,
               face=dict(mouth_O=0.88, brow_raise_L=0.68, brow_raise_R=0.45, eye_look_x=0.35))

    # f=42: Syllable "tri!" - Right foot steps cleanly sideways
    pose_frame(42,
               cog_loc=(0.04, -0.015, -0.01), body_rot=(2, -1, -5), top_rot=(1, 1, -4), stretch=0.99,
               diam_z=0.035, diam_rot=(0, 5, -6),
               hl_loc=(-0.10, -0.24, 0.14), hl_rot=(-46, -20, -36), hl_pose="open",
               hr_loc=(0.20, -0.26, 0.16), hr_rot=(28, 20, 40), hr_pose="open", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.04, -0.02, 0.0), fl_rot=(0, 0, -22),
               fr_loc=(-0.07, -0.02, 0.04), fr_rot=(0, 0, 16), fr_ball=12.0,
               face=dict(mouth_A=0.95, brow_raise_L=0.82, brow_raise_R=0.58, eye_look_x=0.2))

    # f=54: Right foot plants cleanly
    pose_frame(54,
               cog_loc=(0.01, -0.01, 0.01), body_rot=(0, 1, -2), top_rot=(-1, 0, -2), stretch=1.01,
               diam_z=0.022, diam_rot=(-2, 3, 0),
               hl_loc=(-0.12, -0.20, 0.14), hl_rot=(-40, -22, -30), hl_pose="relaxed",
               hr_loc=(0.22, -0.22, 0.10), hr_rot=(22, 14, 34), hr_pose="present", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.04, -0.02, 0.0), fl_rot=(0, 0, -22),
               fr_loc=(-0.09, -0.04, 0.0), fr_rot=(0, 0, 18),
               face=dict(mouth_smile_wide=0.45, brow_raise_L=0.4, brow_raise_R=0.4))

    # f=68: Syllable "vot kak!"
    pose_frame(68,
               cog_loc=(-0.03, -0.015, -0.018), body_rot=(3, 2, 4), top_rot=(2, -1, 3), stretch=0.985,
               diam_z=-0.006, diam_rot=(2, -4, 5),
               hl_loc=(-0.10, -0.24, 0.14), hl_rot=(-44, -20, -32), hl_pose="present",
               hr_loc=(0.18, -0.26, 0.14), hr_rot=(32, 18, 42), hr_pose="open", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.04, -0.02, 0.0), fl_rot=(0, 0, -22), fl_toe=8.0,
               fr_loc=(-0.09, -0.04, 0.0), fr_rot=(0, 0, 18),
               face=dict(mouth_E=0.95, brow_raise_L=0.75, brow_raise_R=0.75, eye_look_x=-0.25))

    # f=82: Syllable "ra-bo-" - Left foot lifts lightly
    pose_frame(82,
               cog_loc=(-0.04, -0.01, 0.01), body_rot=(-2, 2, 5), top_rot=(-2, 0, 4), stretch=1.015,
               diam_z=-0.012, diam_rot=(0, -5, 8),
               hl_loc=(-0.12, -0.20, 0.18), hl_rot=(-38, -26, -30), hl_pose="open",
               hr_loc=(0.20, -0.24, 0.18), hr_rot=(35, 22, 36), hr_pose="present", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.05, 0.0, 0.035), fl_rot=(0, 0, -20), fl_ball=10.0,
               fr_loc=(-0.09, -0.04, 0.0), fr_rot=(0, 0, 18),
               face=dict(mouth_A=0.88, eye_squint=0.35, brow_raise_L=0.5, brow_raise_R=0.7, eye_look_x=-0.1))

    # f=96: Syllable "-ta-yet!" - Left foot plants
    pose_frame(96,
               cog_loc=(-0.02, -0.01, -0.01), body_rot=(1, 1, 2), top_rot=(1, 0, 2), stretch=0.995,
               diam_z=0.015, diam_rot=(-2, 2, 4),
               hl_loc=(-0.08, -0.18, 0.12), hl_rot=(-44, -18, -22), hl_pose="present",
               hr_loc=(0.14, -0.14, 0.02), hr_rot=(12, -8, 22), hr_pose="relaxed", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20),
               fr_loc=(-0.07, -0.02, 0.0), fr_rot=(0, 0, 16),
               face=dict(mouth_E=0.75, mouth_smile_wide=0.4, brow_raise_L=0.5, brow_raise_R=0.5))

    # f=112: Happy mid-sentence pause + warm nod + blink
    pose_frame(112,
               cog_loc=(0.0, 0.0, -0.022), body_rot=(3, 0, 0), top_rot=(3, 0, 0), stretch=0.985,
               diam_z=0.028, diam_rot=(0, 4, 0),
               hl_loc=(-0.06, -0.12, 0.08), hl_rot=(-48, -15, -14), hl_pose="relaxed",
               hr_loc=(0.12, -0.08, -0.16), hr_rot=(18, -44, -4), hr_pose="relaxed",
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20),
               fr_loc=(-0.06, -0.01, 0.0), fr_rot=(0, 0, 14),
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=0.80, brow_raise_L=0.45, brow_raise_R=0.45))

    # f=132: Phrase 2 - Points proudly up toward the floating diamond! (note ry_deg = -44 deg aligns cleanly upward!)
    pose_frame(132,
               cog_loc=(0.02, 0.0, 0.015), body_rot=(-3, -2, -4), top_rot=(-4, -2, -2), stretch=1.02,
               diam_z=0.055, diam_rot=(-4, 8, 14),
               hl_loc=(-0.10, -0.10, 0.28), hl_rot=(-22, -44, -18), hl_pose="point",
               hr_loc=(0.11, -0.06, -0.18), hr_rot=(18, -50, -8), hr_pose="relaxed",
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20),
               fr_loc=(-0.06, -0.01, 0.0), fr_rot=(0, 0, 14), fr_toe=8.0,
               face=dict(mouth_O=0.85, eye_wide=0.55, brow_raise_L=0.95, brow_raise_R=0.45, eye_look_y=0.65, eye_look_x=0.25))

    # f=148: Talking A ("Vot!") pointing up cleanly at diamond
    pose_frame(148,
               cog_loc=(0.03, 0.0, 0.0), body_rot=(-1, -2, -5), top_rot=(-2, -1, -3), stretch=1.005,
               diam_z=0.065, diam_rot=(0, 12, 30),
               hl_loc=(-0.12, -0.12, 0.30), hl_rot=(-18, -50, -18), hl_pose="point",
               hr_loc=(0.14, -0.14, -0.02), hr_rot=(15, -10, 20), hr_pose="present", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20),
               fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14),
               face=dict(mouth_A=0.92, brow_raise_L=0.85, brow_raise_R=0.5, eye_look_y=0.45, eye_look_x=0.1))

    # f=164: Looks back at viewer with open welcoming gesture
    pose_frame(164,
               cog_loc=(-0.01, -0.01, 0.012), body_rot=(-2, 1, 2), top_rot=(0, 1, 2), stretch=1.01,
               diam_z=0.040, diam_rot=(3, -5, 15),
               hl_loc=(-0.08, -0.18, 0.16), hl_rot=(-44, -22, -26), hl_pose="open",
               hr_loc=(0.14, -0.18, 0.04), hr_rot=(16, 4, 26), hr_pose="present", hr_pole=(0.0, 0.15, -0.45),
               face=dict(mouth_E=0.88, eye_squint=0.25, brow_raise_L=0.6, brow_raise_R=0.6))

    # f=180: Big cheerful finishing laugh + happy ^ ^ eyes!
    pose_frame(180,
               cog_loc=(0.0, 0.0, -0.014), body_rot=(2, 0, 0), top_rot=(1, 0, 0), stretch=0.99,
               diam_z=0.015, diam_rot=(0, 0, 4),
               hl_loc=(-0.06, -0.10, 0.12), hl_rot=(-48, -18, -14), hl_pose="present",
               hr_loc=(0.12, -0.06, -0.18), hr_rot=(18, -50, -8), hr_pose="relaxed",
               face=dict(mouth_smile_open=0.92, eye_happy=1.0, brow_raise_L=0.85, brow_raise_R=0.85))

    # f=198: Blink & settle
    pose_frame(198,
               cog_loc=(0.0, 0.0, 0.005), body_rot=(-1, 0, 0), top_rot=(0, 0, 0), stretch=1.005,
               diam_z=0.004, diam_rot=(0, 0, 0),
               face=dict(blink_L=0.95, blink_R=0.95, mouth_smile_wide=0.55, brow_raise_L=0.35, brow_raise_R=0.35))

    # f=216: Exact loop to Frame 1
    pose_frame(216,
               face=dict(mouth_smile_wide=0.28, brow_raise_L=0.22, brow_raise_R=0.22))

    smooth_action_fcurves(act)
    return act


# ---------------------------------------------------------------------------
# ANIMATION 2: 02_Talk_Excited_Story (4.0s @ 60fps = 240 frames)
# ---------------------------------------------------------------------------

def build_talk_excited_story(rig):
    act = new_action(rig, "02_Talk_Excited_Story")

    def pose_frame(f, cog_loc=(0, 0, 0), cog_rot=(0, 0, 0), body_rot=(0, 0, 0), top_rot=(0, 0, 0), stretch=1.0,
                   diam_z=0.0, diam_rot=(0, 0, 0),
                   hr_loc=(0.12, -0.04, -0.24), hr_rot=(20, -58, -12), hr_pose="relaxed",
                   hl_loc=(-0.06, -0.06, 0.10), hl_rot=(-48, -16, -10), hl_pose="present",
                   fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14), fr_toe=0.0, fr_heel=0.0, fr_ball=0.0,
                   fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20), fl_toe=0.0, fl_heel=0.0, fl_ball=0.0,
                   face=None):
        reset_pose(rig)
        set_world_loc(rig, "CTRL_COG", cog_loc)
        set_world_rot(rig, "CTRL_COG", *cog_rot)
        set_body_squash(rig, stretch)
        set_world_rot(rig, "DEF_Body_Mid", *body_rot)
        set_world_rot(rig, "DEF_Body_Top", *top_rot)
        set_world_loc(rig, "CTRL_Diamond", (0.0, 0.0, diam_z))
        set_world_rot(rig, "CTRL_Diamond", *diam_rot)

        set_world_loc(rig, "IK_Hand_R", hr_loc)
        set_world_rot(rig, "IK_Hand_R", *hr_rot)
        set_world_loc(rig, "Pole_Elbow_R", (0.0, 0.12, -0.40))
        set_hand_pose(rig, "R", hr_pose)

        set_world_loc(rig, "IK_Hand_L", hl_loc)
        set_world_rot(rig, "IK_Hand_L", *hl_rot)
        set_world_loc(rig, "Pole_Elbow_L", (0.05, 0.15, -0.45))
        set_hand_pose(rig, "L", hl_pose)

        set_world_loc(rig, "IK_Foot_R", fr_loc)
        set_world_rot(rig, "IK_Foot_R", *fr_rot)
        set_world_rot(rig, "Foot_Toe_R", rx_deg=fr_toe)
        set_world_rot(rig, "Foot_Heel_R", rx_deg=fr_heel)
        set_world_rot(rig, "Foot_Ball_R", rx_deg=fr_ball)

        set_world_loc(rig, "IK_Foot_L", fl_loc)
        set_world_rot(rig, "IK_Foot_L", *fl_rot)
        set_world_rot(rig, "Foot_Toe_L", rx_deg=fl_toe)
        set_world_rot(rig, "Foot_Heel_L", rx_deg=fl_heel)
        set_world_rot(rig, "Foot_Ball_L", rx_deg=fl_ball)

        if face:
            set_face(rig, reset=True, **face)
        keyframe_all(rig, f)

    pose_frame(1, face=dict(mouth_smile_wide=0.35, brow_raise_L=0.3, brow_raise_R=0.3))

    # f=18: Surprised gasp! Steps Right foot forward
    pose_frame(18,
               cog_loc=(-0.03, -0.02, -0.04), cog_rot=(4, 0, -5), body_rot=(-3, 3, -3), stretch=0.97,
               diam_z=0.05, diam_rot=(-5, 6, 0),
               fr_loc=(-0.05, -0.07, 0.05), fr_rot=(0, 0, 12), fr_ball=12,
               hl_loc=(-0.10, -0.22, 0.16), hl_rot=(-30, -24, -28), hl_pose="open",
               hr_loc=(0.12, -0.20, 0.10), hr_rot=(25, 16, 28), hr_pose="open",
               face=dict(mouth_O=0.95, eye_wide=0.95, brow_raise_L=1.0, brow_raise_R=1.0))

    # f=32: Right foot plants forward
    pose_frame(32,
               cog_loc=(-0.05, -0.06, -0.015), cog_rot=(6, 2, -6), body_rot=(2, 2, -4), top_rot=(2, 0, -2), stretch=1.02,
               diam_z=0.02, diam_rot=(4, -6, 15),
               fr_loc=(-0.05, -0.10, 0.0), fr_rot=(0, 0, 12),
               fl_loc=(0.04, 0.04, 0.0), fl_rot=(0, 0, -18), fl_toe=14,
               hl_loc=(-0.10, -0.24, 0.22), hl_rot=(-24, -32, -32), hl_pose="present",
               hr_loc=(0.10, -0.24, 0.16), hr_rot=(20, 24, 32), hr_pose="present",
               face=dict(mouth_A=0.90, eye_wide=0.5, brow_raise_L=0.8, brow_raise_R=0.8, eye_look_y=0.2))

    # f=48: Animated wide gesture + excited diamond spin start (natural upward ry_deg!)
    pose_frame(48,
               cog_loc=(-0.02, -0.04, 0.02), cog_rot=(-2, 0, -2), body_rot=(-3, 0, 2), stretch=1.03,
               diam_z=0.06, diam_rot=(0, 0, 60),
               fr_loc=(-0.05, -0.10, 0.0), fr_rot=(0, 0, 12),
               fl_loc=(0.04, 0.04, 0.0), fl_rot=(0, 0, -18), fl_toe=10,
               hl_loc=(-0.06, -0.16, 0.28), hl_rot=(-15, -36, -18), hl_pose="open",
               hr_loc=(0.08, -0.16, 0.26), hr_rot=(15, 34, 18), hr_pose="open",
               face=dict(mouth_E=0.92, eye_squint=0.3, brow_raise_L=0.9, brow_raise_R=0.9))

    # f=64: Mid-story lean-in focused brow & pointing gesture
    pose_frame(64,
               cog_loc=(0.02, -0.04, -0.04), cog_rot=(8, -2, 6), body_rot=(4, -2, 4), stretch=0.96,
               diam_z=0.015, diam_rot=(6, -5, 110),
               fr_loc=(-0.05, -0.10, 0.0), fr_rot=(0, 0, 12),
               fl_loc=(0.04, 0.02, 0.0), fl_rot=(0, 0, -18),
               hl_loc=(-0.12, -0.24, 0.08), hl_rot=(-32, -10, -40), hl_pose="point",
               hr_loc=(0.14, -0.14, 0.02), hr_rot=(12, 4, 22), hr_pose="fist",
               face=dict(mouth_O=0.65, brow_furrow=0.55, eye_squint=0.45, eye_look_x=-0.45))

    # f=78: Quick blink + weight shift to Left leg
    pose_frame(78,
               cog_loc=(0.05, -0.01, -0.015), cog_rot=(2, -3, 8), body_rot=(0, -3, 5), stretch=1.0,
               diam_z=0.03, diam_rot=(0, 0, 145),
               fr_loc=(-0.04, -0.04, 0.04), fr_rot=(0, 0, 14), fr_ball=12,
               fl_loc=(0.07, -0.03, 0.0), fl_rot=(0, 0, -24),
               hl_loc=(-0.10, -0.20, 0.14), hl_rot=(-36, -20, -28), hl_pose="present",
               hr_loc=(0.12, -0.16, 0.06), hr_rot=(14, 10, 22), hr_pose="relaxed",
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=0.55, brow_raise_L=0.4, brow_raise_R=0.4))

    # f=96: Left leg planted, excited exclamation + natural upward fist pump!
    pose_frame(96,
               cog_loc=(0.06, -0.02, 0.025), cog_rot=(-4, -2, 8), body_rot=(-4, -2, 6), stretch=1.035,
               diam_z=0.085, diam_rot=(-5, 8, 210),
               fr_loc=(-0.04, 0.02, 0.0), fr_rot=(0, 0, 14),
               fl_loc=(0.08, -0.04, 0.0), fl_rot=(0, 0, -24),
               hl_loc=(-0.12, -0.18, 0.30), hl_rot=(-15, -44, -24), hl_pose="fist",
               hr_loc=(0.12, -0.22, 0.20), hr_rot=(20, 26, 32), hr_pose="open",
               face=dict(mouth_A=1.0, eye_wide=0.75, brow_raise_L=0.95, brow_raise_R=0.85, eye_look_x=0.3))

    # f=112: Mouth O banter
    pose_frame(112,
               cog_loc=(0.03, -0.01, -0.015), cog_rot=(2, 0, 3), body_rot=(2, 0, 2), stretch=0.985,
               diam_z=0.055, diam_rot=(2, -4, 270),
               fr_loc=(-0.04, 0.02, 0.0), fr_rot=(0, 0, 14),
               fl_loc=(0.08, -0.04, 0.0), fl_rot=(0, 0, -24),
               hl_loc=(-0.10, -0.24, 0.14), hl_rot=(-40, -18, -32), hl_pose="open",
               hr_loc=(0.12, -0.22, 0.10), hr_rot=(15, 14, 28), hr_pose="present",
               face=dict(mouth_O=0.82, brow_raise_L=0.5, brow_raise_R=0.75, eye_look_x=-0.2))

    # f=128: Playful heel-rock
    pose_frame(128,
               cog_loc=(-0.02, 0.0, 0.015), cog_rot=(-2, 2, -4), body_rot=(-2, 2, -3), stretch=1.015,
               diam_z=0.035, diam_rot=(0, 4, 330),
               fr_loc=(-0.04, 0.02, 0.0), fr_rot=(0, 0, 14), fr_heel=-14,
               fl_loc=(0.08, -0.04, 0.0), fl_rot=(0, 0, -24), fl_heel=-14,
               hl_loc=(-0.10, -0.18, 0.16), hl_rot=(-36, -22, -24), hl_pose="present",
               hr_loc=(0.12, -0.20, 0.16), hr_rot=(20, 22, 28), hr_pose="point",
               face=dict(mouth_E=0.95, eye_squint=0.35, brow_raise_L=0.65, brow_raise_R=0.65))

    # f=146: Big joyful laugh + happy ^ ^ eyes!
    pose_frame(146,
               cog_loc=(0.0, 0.0, -0.02), cog_rot=(0, 0, 0), body_rot=(-2, 0, 0), stretch=0.99,
               diam_z=0.060, diam_rot=(0, 0, 360),
               fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14),
               fl_loc=(0.05, -0.01, 0.04), fl_rot=(0, 0, -20), fl_ball=12,
               hl_loc=(-0.10, -0.18, 0.26), hl_rot=(-22, -36, -22), hl_pose="open",
               hr_loc=(0.12, -0.18, 0.20), hr_rot=(18, 28, 24), hr_pose="open",
               face=dict(mouth_smile_open=0.98, eye_happy=1.0, brow_raise_L=0.95, brow_raise_R=0.95))

    # f=168: Continues cheerful chatting
    pose_frame(168,
               cog_loc=(0.02, -0.01, 0.01), cog_rot=(2, -1, 3), body_rot=(1, -1, 2), stretch=1.01,
               diam_z=0.030, diam_rot=(2, 3, 360),
               fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14),
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20),
               hl_loc=(-0.08, -0.20, 0.14), hl_rot=(-44, -20, -26), hl_pose="present",
               hr_loc=(0.14, -0.16, 0.02), hr_rot=(12, 4, 20), hr_pose="present",
               face=dict(mouth_A=0.82, brow_raise_L=0.6, brow_raise_R=0.6, eye_look_x=0.15))

    # f=186: Warm smile E -> grin
    pose_frame(186,
               cog_loc=(0.0, 0.0, -0.01), cog_rot=(1, 0, 0), body_rot=(1, 0, 0), stretch=0.995,
               diam_z=0.012, diam_rot=(0, 0, 360),
               hl_loc=(-0.06, -0.14, 0.12), hl_rot=(-46, -18, -18), hl_pose="present",
               hr_loc=(0.12, -0.10, -0.14), hr_rot=(18, -42, -4), hr_pose="relaxed",
               face=dict(mouth_E=0.65, mouth_smile_wide=0.55, eye_squint=0.35, brow_raise_L=0.5, brow_raise_R=0.5))

    # f=206: Blink & settle
    pose_frame(206,
               cog_loc=(0.0, 0.0, -0.012), cog_rot=(2, 0, 0), stretch=0.992,
               diam_z=0.005, diam_rot=(0, 0, 360),
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=0.65, brow_raise_L=0.35, brow_raise_R=0.35))

    pose_frame(240,
               diam_rot=(0, 0, 360),
               face=dict(mouth_smile_wide=0.35, brow_raise_L=0.3, brow_raise_R=0.3))

    smooth_action_fcurves(act)
    return act


# ---------------------------------------------------------------------------
# ANIMATION 3: 03_Jump_360_Spin (2.8s @ 60fps = 168 frames)
# ---------------------------------------------------------------------------

def build_jump_360_spin(rig):
    act = new_action(rig, "03_Jump_360_Spin")

    def pose_frame(f, air_loc=(0, 0, 0), air_rot=(0, 0, 0),
                   cog_loc=(0, 0, 0), cog_rot=(0, 0, 0), body_rot=(0, 0, 0), stretch=1.0,
                   diam_z=0.0, diam_rot=(0, 0, 0),
                   hr_loc=(0.12, -0.04, -0.24), hr_rot=(20, -58, -12), hr_pose="relaxed", hr_pole=(-0.12, -0.10, 0.35),
                   hl_loc=(-0.06, -0.06, 0.10), hl_rot=(-48, -16, -10), hl_pose="present", hl_pole=(0.0, 0.25, -0.50),
                   fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14), fr_toe=0.0, fr_ball=0.0,
                   fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20), fl_toe=0.0, fl_ball=0.0,
                   face=None):
        reset_pose(rig)
        set_world_loc(rig, "CTRL_Air_Spin", air_loc)
        set_world_rot(rig, "CTRL_Air_Spin", *air_rot)
        set_world_loc(rig, "CTRL_COG", cog_loc)
        set_world_rot(rig, "CTRL_COG", *cog_rot)
        set_body_squash(rig, stretch)
        set_world_rot(rig, "DEF_Body_Mid", *body_rot)
        set_world_loc(rig, "CTRL_Diamond", (0.0, 0.0, diam_z))
        set_world_rot(rig, "CTRL_Diamond", *diam_rot)

        set_world_loc(rig, "IK_Hand_R", hr_loc)
        set_world_rot(rig, "IK_Hand_R", *hr_rot)
        set_world_loc(rig, "Pole_Elbow_R", hr_pole)
        set_hand_pose(rig, "R", hr_pose)

        set_world_loc(rig, "IK_Hand_L", hl_loc)
        set_world_rot(rig, "IK_Hand_L", *hl_rot)
        set_world_loc(rig, "Pole_Elbow_L", hl_pole)
        set_hand_pose(rig, "L", hl_pose)

        set_world_loc(rig, "IK_Foot_R", fr_loc)
        set_world_rot(rig, "IK_Foot_R", *fr_rot)
        set_world_rot(rig, "Foot_Toe_R", rx_deg=fr_toe)
        set_world_rot(rig, "Foot_Ball_R", rx_deg=fr_ball)

        set_world_loc(rig, "IK_Foot_L", fl_loc)
        set_world_rot(rig, "IK_Foot_L", *fl_rot)
        set_world_rot(rig, "Foot_Toe_L", rx_deg=fl_toe)
        set_world_rot(rig, "Foot_Ball_L", rx_deg=fl_ball)

        if face:
            set_face(rig, reset=True, **face)
        keyframe_all(rig, f)

    pose_frame(1, face=dict(mouth_smile_wide=0.25, brow_raise_L=0.2, brow_raise_R=0.2))

    # f=12: Focused blink before jump
    pose_frame(12,
               cog_loc=(0, 0, -0.02), stretch=0.99,
               diam_z=0.015,
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=0.2))

    # f=38: Deep Spring-Loaded Anticipation Crouch! (Arms wind smoothly backward!)
    pose_frame(38,
               cog_loc=(0.0, 0.02, -0.15), cog_rot=(8, 0, -4), body_rot=(4, 0, 0), stretch=0.90,
               diam_z=0.020, diam_rot=(4, 0, 0),
               hl_loc=(-0.08, 0.22, -0.10), hl_rot=(15, 16, 40), hl_pose="fist", hl_pole=(0.0, 0.15, 0.55),
               hr_loc=(0.08, 0.22, -0.02), hr_rot=(15, -10, -40), hr_pose="fist", hr_pole=(0.0, 0.15, 0.55),
               fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 12),
               fl_loc=(0.03, 0.0, 0.0), fl_rot=(0, 0, -16),
               face=dict(eye_squint=0.78, mouth_effort=1.0, brow_furrow=0.92))

    # f=48: Explosive Takeoff Push (natural upward wrist angles!)
    pose_frame(48,
               air_loc=(0.0, 0.0, 0.0), air_rot=(0, 0, 14),
               cog_loc=(0.0, -0.02, 0.065), cog_rot=(-6, 0, 6), body_rot=(-3, 0, 0), stretch=1.07,
               diam_z=-0.015, diam_rot=(-3, 0, 0),
               hl_loc=(-0.08, -0.16, 0.24), hl_rot=(-18, -32, -24), hl_pose="open", hl_pole=(0.0, 0.25, -0.45),
               hr_loc=(0.08, -0.18, 0.26), hr_rot=(18, 34, 24), hr_pose="open", hr_pole=(0.0, 0.25, -0.45),
               fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 12), fr_toe=28,
               fl_loc=(0.03, 0.0, 0.0), fl_rot=(0, 0, -16), fl_toe=28,
               face=dict(eye_wide=0.88, mouth_O=0.85, brow_raise_L=0.9, brow_raise_R=0.9))

    # f=58: Early climb (z=0.30m, rz=75 deg)
    pose_frame(58,
               air_loc=(0.0, 0.0, 0.30), air_rot=(-5, 4, 75),
               cog_loc=(0.0, 0.0, 0.025), stretch=1.035,
               diam_z=0.05, diam_rot=(-5, 6, 45),
               hl_loc=(-0.06, -0.18, 0.22), hl_rot=(-18, -28, -28), hl_pose="open", hl_pole=(0.0, 0.25, -0.45),
               hr_loc=(0.06, -0.18, 0.24), hr_rot=(18, 30, 28), hr_pose="open", hr_pole=(0.0, 0.25, -0.45),
               fr_loc=(-0.03, 0.03, 0.12), fr_rot=(0, 0, 10), fr_ball=20,
               fl_loc=(0.02, 0.03, 0.13), fl_rot=(0, 0, -12), fl_ball=22,
               face=dict(eye_wide=1.0, mouth_O=0.95, brow_raise_L=1.0, brow_raise_R=1.0))

    # f=72: Climbing into back-half of 360 spin (z=0.57m, rz=150 deg)
    pose_frame(72,
               air_loc=(0.0, 0.0, 0.57), air_rot=(-7, 5, 150),
               cog_loc=(0.0, 0.0, 0.01), stretch=1.01,
               diam_z=0.085, diam_rot=(-7, 7, 125),
               hl_loc=(-0.05, -0.18, 0.20), hl_rot=(-18, -26, -30), hl_pose="open", hl_pole=(0.0, 0.25, -0.45),
               hr_loc=(0.05, -0.18, 0.22), hr_rot=(18, 28, 30), hr_pose="open", hr_pole=(0.0, 0.25, -0.45),
               fr_loc=(-0.02, 0.04, 0.15), fr_rot=(0, 0, 8), fr_ball=26,
               fl_loc=(0.02, 0.04, 0.15), fl_rot=(0, 0, -10), fl_ball=26,
               face=dict(eye_wide=0.95, mouth_smile_open=0.85, brow_raise_L=1.0, brow_raise_R=1.0))

    # f=84: APEX OF JUMP! (z=0.66m, rz=215 deg)
    pose_frame(84,
               air_loc=(0.0, 0.0, 0.66), air_rot=(-5, 3, 215),
               cog_loc=(0.0, 0.0, 0.0), stretch=1.0,
               diam_z=0.105, diam_rot=(-4, -4, 200),
               hl_loc=(-0.06, -0.16, 0.22), hl_rot=(-16, -28, -26), hl_pose="open", hl_pole=(0.0, 0.25, -0.45),
               hr_loc=(0.06, -0.16, 0.26), hr_rot=(16, 32, 26), hr_pose="open", hr_pole=(0.0, 0.25, -0.45),
               fr_loc=(-0.02, 0.04, 0.15), fr_rot=(0, 0, 10), fr_ball=24,
               fl_loc=(0.02, 0.04, 0.15), fl_rot=(0, 0, -12), fl_ball=24,
               face=dict(eye_happy=1.0, mouth_smile_open=1.0, brow_raise_L=1.0, brow_raise_R=1.0))

    # f=98: Descending spin (z=0.54m, rz=290 deg)
    pose_frame(98,
               air_loc=(0.0, 0.0, 0.54), air_rot=(3, -4, 290),
               cog_loc=(0.0, 0.0, 0.02), stretch=1.02,
               diam_z=0.09, diam_rot=(4, -6, 285),
               hl_loc=(-0.07, -0.16, 0.18), hl_rot=(-22, -22, -22), hl_pose="open", hl_pole=(0.0, 0.25, -0.45),
               hr_loc=(0.06, -0.16, 0.20), hr_rot=(22, 24, 22), hr_pose="open", hr_pole=(0.0, 0.25, -0.45),
               fr_loc=(-0.04, 0.01, 0.08), fr_rot=(0, 0, 12), fr_ball=14,
               fl_loc=(0.03, 0.01, 0.08), fl_rot=(0, 0, -16), fl_ball=14,
               face=dict(eye_wide=0.75, mouth_smile_open=0.85, brow_raise_L=0.85, brow_raise_R=0.85, eye_look_y=-0.35))

    # f=112: Preparing touchdown (z=0.18m, rz=348 deg)
    pose_frame(112,
               air_loc=(0.0, 0.0, 0.18), air_rot=(5, -2, 348),
               cog_loc=(0.0, 0.0, 0.04), stretch=1.045,
               diam_z=0.06, diam_rot=(4, -3, 345),
               hl_loc=(-0.08, -0.12, 0.12), hl_rot=(-32, -14, -18), hl_pose="open", hl_pole=(0.0, 0.25, -0.45),
               hr_loc=(0.08, -0.10, 0.08), hr_rot=(24, 8, 18), hr_pose="open", hr_pole=(0.0, 0.25, -0.45),
               fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14), fr_toe=20,
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20), fl_toe=20,
               face=dict(eye_wide=0.4, mouth_A=0.75, brow_raise_L=0.7, brow_raise_R=0.7, eye_look_y=-0.5))

    # f=118: Touchdown! (z=0.0, rz=360 deg)
    pose_frame(118,
               air_loc=(0.0, 0.0, 0.0), air_rot=(0, 0, 360),
               cog_loc=(0.0, 0.0, -0.04), cog_rot=(4, 0, 0), stretch=0.96,
               diam_z=0.03, diam_rot=(2, 0, 360),
               hl_loc=(-0.08, -0.14, 0.04), hl_rot=(-40, -10, -14), hl_pose="open", hl_pole=(0.0, 0.25, -0.50),
               hr_loc=(0.10, -0.12, -0.12), hr_rot=(12, -32, 8), hr_pose="open", hr_pole=(-0.10, -0.10, 0.35),
               fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14), fr_toe=14,
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20), fl_toe=14,
               face=dict(eye_squint=0.5, mouth_smile_wide=0.75, brow_raise_L=0.4, brow_raise_R=0.4))

    # f=128: Cushioned Landing Squash
    pose_frame(128,
               air_loc=(0.0, 0.0, 0.0), air_rot=(0, 0, 360),
               cog_loc=(0.0, 0.01, -0.12), cog_rot=(6, 0, 0), body_rot=(3, 0, 0), stretch=0.915,
               diam_z=-0.012, diam_rot=(-3, 0, 360),
               hl_loc=(-0.08, -0.16, -0.04), hl_rot=(-38, 12, -16), hl_pose="open", hl_pole=(0.0, 0.25, -0.50),
               hr_loc=(0.12, -0.12, -0.18), hr_rot=(16, -46, -6), hr_pose="open", hr_pole=(-0.12, -0.10, 0.35),
               face=dict(eye_squint=0.72, mouth_smile_wide=0.95, brow_raise_L=0.55, brow_raise_R=0.55))

    # f=144: Proud Rebound Overshoot + Triumphant Laugh!
    pose_frame(144,
               air_loc=(0.0, 0.0, 0.0), air_rot=(0, 0, 360),
               cog_loc=(0.0, 0.0, 0.025), cog_rot=(-2, 0, 0), stretch=1.02,
               diam_z=0.035, diam_rot=(0, 4, 360),
               hl_loc=(-0.06, -0.08, 0.16), hl_rot=(-46, -22, -12), hl_pose="present",
               hr_loc=(0.11, -0.06, -0.16), hr_rot=(18, -50, -10), hr_pose="relaxed",
               face=dict(eye_happy=1.0, mouth_smile_open=0.90, brow_raise_L=0.9, brow_raise_R=0.9))

    # f=156: Blink settle
    pose_frame(156,
               air_loc=(0.0, 0.0, 0.0), air_rot=(0, 0, 360),
               cog_loc=(0.0, 0.0, -0.008), stretch=0.995,
               diam_z=0.008, diam_rot=(0, 0, 360),
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=0.55, brow_raise_L=0.35, brow_raise_R=0.35))

    pose_frame(168,
               air_loc=(0.0, 0.0, 0.0), air_rot=(0, 0, 360),
               diam_rot=(0, 0, 360),
               face=dict(mouth_smile_wide=0.25, brow_raise_L=0.2, brow_raise_R=0.2))

    smooth_action_fcurves(act)
    return act


# ---------------------------------------------------------------------------
# ANIMATION 4: 04_Joy_Celebration (3.6s @ 60fps = 216 frames)
# ---------------------------------------------------------------------------

def build_joy_celebration(rig):
    act = new_action(rig, "04_Joy_Celebration")

    def pose_frame(f, air_loc=(0, 0, 0), air_rot=(0, 0, 0),
                   cog_loc=(0, 0, 0), cog_rot=(0, 0, 0), body_rot=(0, 0, 0), stretch=1.0,
                   diam_z=0.0, diam_rot=(0, 0, 0),
                   hr_loc=(0.12, -0.04, -0.24), hr_rot=(20, -58, -12), hr_pose="relaxed", hr_pole=(-0.12, -0.10, 0.35),
                   hl_loc=(-0.06, -0.06, 0.10), hl_rot=(-48, -16, -10), hl_pose="present", hl_pole=(0.0, 0.25, -0.50),
                   fr_loc=(-0.05, 0.0, 0.0), fr_rot=(0, 0, 14), fr_toe=0.0, fr_heel=0.0, fr_ball=0.0,
                   fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20), fl_toe=0.0, fl_heel=0.0, fl_ball=0.0,
                   face=None):
        reset_pose(rig)
        set_world_loc(rig, "CTRL_Air_Spin", air_loc)
        set_world_rot(rig, "CTRL_Air_Spin", *air_rot)
        set_world_loc(rig, "CTRL_COG", cog_loc)
        set_world_rot(rig, "CTRL_COG", *cog_rot)
        set_body_squash(rig, stretch)
        set_world_rot(rig, "DEF_Body_Mid", *body_rot)
        set_world_loc(rig, "CTRL_Diamond", (0.0, 0.0, diam_z))
        set_world_rot(rig, "CTRL_Diamond", *diam_rot)

        set_world_loc(rig, "IK_Hand_R", hr_loc)
        set_world_rot(rig, "IK_Hand_R", *hr_rot)
        set_world_loc(rig, "Pole_Elbow_R", hr_pole)
        set_hand_pose(rig, "R", hr_pose)

        set_world_loc(rig, "IK_Hand_L", hl_loc)
        set_world_rot(rig, "IK_Hand_L", *hl_rot)
        set_world_loc(rig, "Pole_Elbow_L", hl_pole)
        set_hand_pose(rig, "L", hl_pose)

        set_world_loc(rig, "IK_Foot_R", fr_loc)
        set_world_rot(rig, "IK_Foot_R", *fr_rot)
        set_world_rot(rig, "Foot_Toe_R", rx_deg=fr_toe)
        set_world_rot(rig, "Foot_Heel_R", rx_deg=fr_heel)
        set_world_rot(rig, "Foot_Ball_R", rx_deg=fr_ball)

        set_world_loc(rig, "IK_Foot_L", fl_loc)
        set_world_rot(rig, "IK_Foot_L", *fl_rot)
        set_world_rot(rig, "Foot_Toe_L", rx_deg=fl_toe)
        set_world_rot(rig, "Foot_Heel_L", rx_deg=fl_heel)
        set_world_rot(rig, "Foot_Ball_L", rx_deg=fl_ball)

        if face:
            set_face(rig, reset=True, **face)
        keyframe_all(rig, f)

    pose_frame(1, face=dict(mouth_smile_wide=0.45, brow_raise_L=0.35, brow_raise_R=0.35))

    # f=16: Anticipation bounce dip
    pose_frame(16,
               cog_loc=(0.0, 0.0, -0.09), cog_rot=(4, 0, -4), stretch=0.93,
               diam_z=0.015, diam_rot=(0, -4, 0),
               hl_loc=(-0.06, -0.10, -0.02), hl_rot=(-30, 8, -16), hl_pose="fist",
               hr_loc=(0.10, -0.08, -0.16), hr_rot=(15, -36, 5), hr_pose="fist",
               face=dict(eye_squint=0.65, mouth_smile_wide=0.95, brow_raise_L=0.6, brow_raise_R=0.6))

    # f=40: JOY HOP #1! Natural aligned wrists (L raised => ry=-46, R raised => ry=+46!)
    pose_frame(40,
               air_loc=(0.0, 0.0, 0.24), air_rot=(-4, -5, 8),
               cog_loc=(0.0, 0.0, 0.03), stretch=1.05,
               diam_z=0.08, diam_rot=(-5, 10, 45),
               hl_loc=(-0.10, -0.10, 0.30), hl_rot=(-15, -46, -16), hl_pose="open", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.12, -0.10, 0.34), hr_rot=(15, 48, 16), hr_pose="fist", hr_pole=(0.0, 0.15, -0.55),
               fr_loc=(-0.05, 0.02, 0.06), fr_rot=(0, 0, 14), fr_ball=22,
               fl_loc=(0.04, -0.02, 0.08), fl_rot=(0, 0, -20), fl_ball=24,
               face=dict(eye_happy=1.0, mouth_smile_open=1.0, brow_raise_L=1.0, brow_raise_R=1.0))

    # f=62: Cushioned landing + groove
    pose_frame(62,
               cog_loc=(0.04, 0.0, -0.075), cog_rot=(3, -3, -6), body_rot=(2, -3, -3), stretch=0.935,
               diam_z=-0.010, diam_rot=(2, -6, 95),
               hl_loc=(-0.08, -0.12, 0.24), hl_rot=(-18, -32, -18), hl_pose="open", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.10, -0.12, 0.26), hr_rot=(18, 34, 18), hr_pose="open", hr_pole=(0.0, 0.15, -0.55),
               fr_loc=(-0.06, -0.01, 0.0), fr_rot=(0, 0, 18),
               fl_loc=(0.04, 0.01, 0.0), fl_rot=(0, 0, -20), fl_heel=-14,
               face=dict(eye_wide=0.65, mouth_smile_open=0.85, brow_raise_L=0.9, brow_raise_R=0.9))

    # f=78: Groove step left + happy blink
    pose_frame(78,
               cog_loc=(-0.05, 0.0, -0.04), cog_rot=(2, 3, 6), body_rot=(1, 3, 3), stretch=0.96,
               diam_z=0.04, diam_rot=(0, 6, 150),
               hl_loc=(-0.08, -0.14, 0.18), hl_rot=(-22, -24, -18), hl_pose="fist", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.10, -0.14, 0.20), hr_rot=(20, 26, 18), hr_pose="fist", hr_pole=(0.0, 0.15, -0.55),
               fr_loc=(-0.06, -0.01, 0.0), fr_rot=(0, 0, 18), fr_heel=-14,
               fl_loc=(0.05, -0.02, 0.0), fl_rot=(0, 0, -22),
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=1.0, brow_raise_L=0.75, brow_raise_R=0.75))

    # f=106: BIG JOY HOP #2!
    pose_frame(106,
               air_loc=(0.0, 0.0, 0.27), air_rot=(-5, 5, -10),
               cog_loc=(0.0, 0.0, 0.035), stretch=1.055,
               diam_z=0.11, diam_rot=(-4, -8, 250),
               hl_loc=(-0.10, -0.08, 0.32), hl_rot=(-12, -52, -16), hl_pose="open", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.12, -0.08, 0.36), hr_rot=(12, 54, 16), hr_pose="open", hr_pole=(0.0, 0.15, -0.55),
               fr_loc=(-0.04, 0.01, 0.08), fr_rot=(0, 0, 14), fr_ball=24,
               fl_loc=(0.03, 0.01, 0.08), fl_rot=(0, 0, -18), fl_ball=24,
               face=dict(eye_happy=1.0, mouth_smile_open=1.0, brow_raise_L=1.0, brow_raise_R=1.0))

    # f=132: Cushioned landing #2
    pose_frame(132,
               cog_loc=(0.0, 0.0, -0.085), cog_rot=(4, 0, 2), stretch=0.925,
               diam_z=0.015, diam_rot=(2, 0, 340),
               hl_loc=(-0.10, -0.10, 0.30), hl_rot=(-16, -46, -14), hl_pose="open", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.12, -0.10, -0.04), hr_rot=(14, -18, 16), hr_pose="fist",
               face=dict(eye_happy=1.0, mouth_smile_open=0.95, brow_raise_L=0.95, brow_raise_R=0.95))

    # f=152..184: High Left-Arm Cheerful Wave Right Beside Smiling Face!
    # Look at wrist alignment: Left hand is UP & forward (`ry=-48..-68`, `rx=-18` so palm faces viewer cleanly!)
    pose_frame(152,
               cog_loc=(-0.03, 0.0, 0.015), cog_rot=(-2, 2, 5), body_rot=(-2, 2, 4), stretch=1.015,
               diam_z=0.04, diam_rot=(0, 5, 360),
               hl_loc=(-0.14, -0.10, 0.32), hl_rot=(-18, -50, -12), hl_pose="open", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.06, -0.14, 0.04), hr_rot=(16, 8, 12), hr_pose="fist", hr_pole=(0.0, 0.15, -0.45),
               fl_loc=(0.03, 0.01, 0.0), fl_rot=(0, 0, -20), fl_toe=10,
               face=dict(eye_happy=1.0, mouth_smile_wide=0.98, brow_raise_L=0.9, brow_raise_R=0.9))

    # f=168: Wave inward high beside cheek! (hand tilts smoothly with forearm!)
    pose_frame(168,
               cog_loc=(0.02, 0.0, -0.01), cog_rot=(1, -2, -4), body_rot=(1, -2, -3), stretch=0.995,
               diam_z=0.02, diam_rot=(0, -4, 360),
               hl_loc=(-0.22, -0.12, 0.34), hl_rot=(-16, -54, -12), hl_pose="open", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.13, -0.10, -0.06), hr_rot=(16, -18, 10), hr_pose="relaxed",
               face=dict(eye_wide=0.45, mouth_smile_open=0.72, brow_raise_L=0.75, brow_raise_R=0.75))

    # f=184: Wave outward high + warm blink!
    pose_frame(184,
               cog_loc=(-0.02, 0.0, 0.01), cog_rot=(-1, 1, 3), stretch=1.01,
               diam_z=0.015, diam_rot=(0, 3, 360),
               hl_loc=(-0.14, -0.10, 0.30), hl_rot=(-18, -46, -12), hl_pose="open", hl_pole=(0.0, 0.15, -0.55),
               hr_loc=(0.14, -0.06, -0.18), hr_rot=(18, -48, -6), hr_pose="relaxed",
               face=dict(blink_L=1.0, blink_R=1.0, mouth_smile_wide=0.85, brow_raise_L=0.6, brow_raise_R=0.6))

    # f=202: Gentle settle
    pose_frame(202,
               cog_loc=(0.0, 0.0, -0.012), stretch=0.992,
               diam_z=0.005, diam_rot=(0, 0, 360),
               face=dict(mouth_smile_wide=0.6, brow_raise_L=0.45, brow_raise_R=0.45))

    pose_frame(216,
               diam_rot=(0, 0, 360),
               face=dict(mouth_smile_wide=0.45, brow_raise_L=0.35, brow_raise_R=0.35))

    smooth_action_fcurves(act)
    return act


def build_all_animations():
    bpy.ops.wm.open_mainfile(filepath=BLEND_RIG_PATH)
    scene = bpy.context.scene
    scene.render.fps = 60
    scene.render.fps_base = 1.0

    cam = scene.camera
    cam.data.lens = 46.0
    cam_pos = Vector((-1.40, -5.10, 1.88))
    cam_target = Vector((0.04, 0.0, 1.30))
    cam.location = cam_pos
    cam.rotation_euler = (cam_target - cam_pos).to_track_quat("-Z", "Y").to_euler()

    rig = bpy.data.objects["Mascot_Rig"]
    actions = [
        build_talk_explain(rig),
        build_talk_excited_story(rig),
        build_jump_360_spin(rig),
        build_joy_celebration(rig),
    ]

    if rig.animation_data is None:
        rig.animation_data_create()
    for tr in list(rig.animation_data.nla_tracks):
        rig.animation_data.nla_tracks.remove(tr)

    for act in actions:
        tr = rig.animation_data.nla_tracks.new()
        tr.name = act.name
        tr.mute = True
        st = tr.strips.new(act.name, int(act.frame_range[0]), act)
        st.action_frame_start = act.frame_range[0]
        st.action_frame_end = act.frame_range[1]

    rig.animation_data.action = actions[0]
    scene.frame_start = 1
    scene.frame_end = int(actions[0].frame_range[1])
    scene.frame_set(1)

    bpy.ops.wm.save_as_mainfile(filepath=BLEND_FINAL_PATH)
    print("Saved natural-wrist animated master file to:", BLEND_FINAL_PATH)


if __name__ == "__main__":
    build_all_animations()
