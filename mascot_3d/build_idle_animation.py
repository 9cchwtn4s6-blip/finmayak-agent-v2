"""Build and render seamless looping idle dance + wave animation (05_Idle_Dance_Wave).

Designed for the FinMayak 3D mascot ("Мистер Фонд") on a transparent 240x240 stage.
Run headless with Blender 4.2+:
  blender -b mascot_3d/finmayak_mascot.blend -P mascot_3d/build_idle_animation.py -- scratch/frames/idle
"""

from __future__ import annotations

import math
import os
import sys

import bpy

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from rig_utils import (
    reset_pose,
    set_body_squash,
    set_face,
    set_hand_pose,
    set_world_loc,
    set_world_rot,
    keyframe_all,
)

ACTION_NAME = "05_Idle_Dance_Wave"
SCENE_FPS = 60
RENDER_FPS = 20
FRAME_STEP = SCENE_FPS // RENDER_FPS  # 3 -> 20 fps
LOOP_END_FRAME = 289  # 1..289 = 288 frames = 4.8s; render 1..286 (96 frames, no seam duplicate)


def new_action(rig: bpy.types.Object, name: str) -> bpy.types.Action:
    existing = bpy.data.actions.get(name)
    if existing:
        bpy.data.actions.remove(existing)
    act = bpy.data.actions.new(name=name)
    act.use_fake_user = True
    if not rig.animation_data:
        rig.animation_data_create()
    rig.animation_data.action = act
    return act


def set_linear_diamond_spin(act: bpy.types.Action) -> None:
    """Keep CTRL_Diamond Z-rotation spinning at constant angular velocity across the loop."""
    for fc in act.fcurves:
        if 'pose.bones["CTRL_Diamond"].rotation' in fc.data_path:
            # Determine spin axis from array_index (Euler XYZ Z -> index 2; Quaternion W/Z -> keep smooth)
            if fc.data_path.endswith(".rotation_euler") and fc.array_index == 2:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"


def smooth_loop_fcurves(act: bpy.types.Action) -> None:
    """Apply smooth Auto-Clamped tangents on interior keys and horizontal tangents on seam endpoints."""
    for fc in act.fcurves:
        if 'pose.bones["CTRL_Diamond"].rotation_euler' in fc.data_path and fc.array_index == 2:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            continue
        for kp in fc.keyframe_points:
            kp.interpolation = "BEZIER"
            kp.handle_left_type = "AUTO_CLAMPED"
            kp.handle_right_type = "AUTO_CLAMPED"


def build_idle_dance_wave(rig: bpy.types.Object) -> bpy.types.Action:
    """4.8s seamless loop: cheerful side-to-side dance groove -> bright left-hand wave -> groove return."""
    act = new_action(rig, ACTION_NAME)

    def pose_frame(
        f: int,
        cog_loc=(0.0, 0.0, 0.0),
        cog_rot=(0.0, 0.0, 0.0),
        body_rot=(0.0, 0.0, 0.0),
        top_rot=(0.0, 0.0, 0.0),
        stretch: float = 1.0,
        diam_z: float = 0.0,
        diam_rot=(0.0, 0.0, 0.0),
        hr_loc=(0.12, -0.05, -0.20),
        hr_rot=(20.0, -52.0, -10.0),
        hr_pose: str = "relaxed",
        hr_pole=(0.0, 0.14, -0.42),
        hl_loc=(-0.08, -0.08, 0.02),
        hl_rot=(-44.0, -22.0, -12.0),
        hl_pose: str = "present",
        hl_pole=(0.02, 0.18, -0.48),
        fr_loc=(-0.05, 0.0, 0.0),
        fr_rot=(0.0, 0.0, 14.0),
        fr_toe: float = 0.0,
        fr_heel: float = 0.0,
        fr_ball: float = 0.0,
        fl_loc=(0.03, 0.01, 0.0),
        fl_rot=(0.0, 0.0, -20.0),
        fl_toe: float = 0.0,
        fl_heel: float = 0.0,
        fl_ball: float = 0.0,
        face: dict | None = None,
    ) -> None:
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

    # Rest/center groove seam pose (exact turnaround at f=1 and f=LOOP_END_FRAME)
    seam_kwargs = dict(
        cog_loc=(0.0, 0.0, -0.024),
        cog_rot=(1.0, 0.0, 0.0),
        body_rot=(2.0, 0.0, 0.0),
        top_rot=(1.0, 0.0, 0.0),
        stretch=0.976,
        diam_z=0.012,
        hr_loc=(0.12, -0.14, -0.04),
        hr_rot=(18.0, -10.0, 14.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.10, -0.12, 0.08),
        hl_rot=(-38.0, -24.0, -14.0),
        hl_pose="present",
        hl_pole=(0.02, 0.18, -0.48),
        fr_loc=(-0.05, 0.0, 0.0),
        fr_rot=(0.0, 0.0, 14.0),
        fl_loc=(0.03, 0.01, 0.0),
        fl_rot=(0.0, 0.0, -20.0),
        face=dict(mouth_smile_wide=0.62, brow_raise_L=0.40, brow_raise_R=0.40),
    )

    # f=1: Seam spring dip center
    pose_frame(1, diam_rot=(0.0, 0.0, 0.0), **seam_kwargs)

    # f=28: Playful Dance Step LEFT (sways wide + lifts right foot + swings arms into groove!)
    pose_frame(
        28,
        cog_loc=(-0.064, -0.016, 0.046),
        cog_rot=(-3.0, 4.0, 9.0),
        body_rot=(-3.0, 6.0, 5.5),
        top_rot=(-3.0, 5.0, 4.0),
        stretch=1.044,
        diam_z=0.058,
        diam_rot=(4.0, -6.0, 35.0),
        hr_loc=(0.09, -0.16, 0.15),
        hr_rot=(18.0, 20.0, 22.0),
        hr_pose="open",
        hr_pole=(0.0, 0.22, -0.45),
        hl_loc=(-0.16, -0.14, 0.22),
        hl_rot=(-22.0, -36.0, -16.0),
        hl_pose="open",
        hl_pole=(0.02, 0.18, -0.50),
        fr_loc=(-0.06, -0.03, 0.065),
        fr_rot=(0.0, 0.0, 16.0),
        fr_toe=18.0,
        fl_loc=(0.03, 0.01, 0.0),
        fl_rot=(0.0, 0.0, -18.0),
        face=dict(mouth_smile_open=0.52, brow_raise_L=0.62, brow_raise_R=0.52, eye_look_x=-0.16),
    )

    # f=56: Cushioned center bounce dip + crisp blink
    pose_frame(
        56,
        cog_loc=(0.0, 0.0, -0.032),
        cog_rot=(2.0, 0.0, 0.0),
        body_rot=(2.5, 0.0, 0.0),
        top_rot=(1.5, 0.0, 0.0),
        stretch=0.962,
        diam_z=0.008,
        diam_rot=(0.0, 0.0, 70.0),
        hr_loc=(0.13, -0.14, -0.02),
        hr_rot=(18.0, -6.0, 16.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.10, -0.12, 0.08),
        hl_rot=(-38.0, -24.0, -14.0),
        hl_pose="present",
        fr_loc=(-0.05, 0.0, 0.0),
        fl_loc=(0.03, 0.01, 0.0),
        face=dict(blink_L=0.95, blink_R=0.95, mouth_smile_wide=0.68, brow_raise_L=0.32, brow_raise_R=0.32),
    )

    # f=84: Playful Dance Step RIGHT (sways wide opposite + lifts left foot + happy arms UP!)
    pose_frame(
        84,
        cog_loc=(0.064, -0.016, 0.048),
        cog_rot=(-3.0, -4.0, -9.0),
        body_rot=(-3.0, -6.0, -5.5),
        top_rot=(-3.0, -5.0, -4.0),
        stretch=1.046,
        diam_z=0.062,
        diam_rot=(-4.0, 6.0, 105.0),
        hr_loc=(0.08, -0.18, 0.22),
        hr_rot=(16.0, 28.0, 26.0),
        hr_pose="open",
        hr_pole=(0.0, 0.22, -0.45),
        hl_loc=(-0.14, -0.14, 0.24),
        hl_rot=(-18.0, -38.0, -16.0),
        hl_pose="open",
        hl_pole=(0.02, 0.16, -0.52),
        fr_loc=(-0.05, 0.0, 0.0),
        fr_rot=(0.0, 0.0, 14.0),
        fl_loc=(0.05, -0.03, 0.070),
        fl_rot=(0.0, 0.0, -22.0),
        fl_toe=18.0,
        face=dict(mouth_smile_open=0.72, eye_happy=0.55, brow_raise_L=0.72, brow_raise_R=0.72, eye_look_x=0.16),
    )

    # f=110: Anticipation dip while raising waving hand upward
    pose_frame(
        110,
        cog_loc=(-0.008, -0.004, -0.022),
        cog_rot=(1.0, 1.0, 1.0),
        body_rot=(2.0, 0.0, 0.0),
        top_rot=(1.0, 0.0, 0.0),
        stretch=0.976,
        diam_z=0.014,
        diam_rot=(0.0, 0.0, 136.0),
        hr_loc=(0.12, -0.16, 0.04),
        hr_rot=(18.0, 6.0, 18.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.15, -0.12, 0.28),
        hl_rot=(-22.0, -40.0, -14.0),
        hl_pose="open",
        hl_pole=(0.02, 0.14, -0.58),
        fr_loc=(-0.05, 0.0, 0.0),
        fl_loc=(0.03, 0.01, 0.0),
        face=dict(mouth_smile_wide=0.82, brow_raise_L=0.68, brow_raise_R=0.68),
    )

    # f=134: WAVE OUT 1 (high wide open hand clearly separated from body!)
    pose_frame(
        134,
        cog_loc=(0.042, -0.014, 0.036),
        cog_rot=(-2.5, -3.0, -6.5),
        body_rot=(-3.0, -4.5, -4.5),
        top_rot=(-3.0, -5.0, -3.0),
        stretch=1.032,
        diam_z=0.055,
        diam_rot=(3.0, 5.0, 168.0),
        hr_loc=(0.12, -0.16, 0.08),
        hr_rot=(18.0, 10.0, 20.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.28, -0.12, 0.42),
        hl_rot=(-12.0, -72.0, -10.0),
        hl_pose="open",
        hl_pole=(0.02, 0.14, -0.58),
        fr_loc=(-0.05, 0.0, 0.0),
        fl_loc=(0.04, -0.01, 0.02),
        fl_toe=12.0,
        face=dict(mouth_smile_open=0.80, eye_happy=0.72, brow_raise_L=0.80, brow_raise_R=0.80),
    )

    # f=156: WAVE IN 1 (wide 48-deg inward wrist/arm sweep + groove dip)
    pose_frame(
        156,
        cog_loc=(-0.012, -0.006, -0.014),
        cog_rot=(1.0, 1.5, 2.0),
        body_rot=(1.0, 2.0, 1.5),
        top_rot=(0.5, 2.0, 1.0),
        stretch=0.986,
        diam_z=0.022,
        diam_rot=(0.0, -3.0, 195.0),
        hr_loc=(0.13, -0.15, 0.03),
        hr_rot=(18.0, 4.0, 18.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.11, -0.14, 0.36),
        hl_rot=(-20.0, -24.0, -14.0),
        hl_pose="open",
        hl_pole=(0.02, 0.14, -0.58),
        face=dict(mouth_smile_open=0.75, eye_happy=0.80, brow_raise_L=0.72, brow_raise_R=0.72),
    )

    # f=178: WAVE OUT 2 (big cheerful peak wave!)
    pose_frame(
        178,
        cog_loc=(0.048, -0.014, 0.038),
        cog_rot=(-3.0, -3.5, -7.0),
        body_rot=(-3.0, -5.0, -4.5),
        top_rot=(-3.5, -5.5, -3.5),
        stretch=1.036,
        diam_z=0.058,
        diam_rot=(-3.0, 5.0, 222.0),
        hr_loc=(0.11, -0.16, 0.11),
        hr_rot=(18.0, 14.0, 22.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.29, -0.12, 0.43),
        hl_rot=(-10.0, -74.0, -8.0),
        hl_pose="open",
        hl_pole=(0.02, 0.14, -0.58),
        fr_loc=(-0.05, 0.0, 0.0),
        fl_loc=(0.04, -0.01, 0.03),
        fl_toe=14.0,
        face=dict(mouth_smile_open=0.88, eye_happy=0.92, brow_raise_L=0.85, brow_raise_R=0.85),
    )

    # f=200: WAVE IN 2 (sweeps back toward head with upbeat hip counter-sway)
    pose_frame(
        200,
        cog_loc=(-0.018, -0.006, -0.012),
        cog_rot=(1.0, 2.0, 3.0),
        body_rot=(1.0, 2.5, 2.0),
        top_rot=(0.5, 2.5, 1.5),
        stretch=0.986,
        diam_z=0.022,
        diam_rot=(0.0, -3.0, 249.0),
        hr_loc=(0.13, -0.15, 0.04),
        hr_rot=(18.0, 6.0, 18.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.12, -0.14, 0.36),
        hl_rot=(-20.0, -26.0, -14.0),
        hl_pose="open",
        hl_pole=(0.02, 0.14, -0.58),
        face=dict(mouth_smile_wide=0.88, eye_happy=0.50, brow_raise_L=0.68, brow_raise_R=0.68),
    )

    # f=220: WAVE OUT 3 (warm parting wave accent)
    pose_frame(
        220,
        cog_loc=(0.034, -0.012, 0.028),
        cog_rot=(-2.0, -2.5, -5.0),
        body_rot=(-2.5, -3.5, -3.5),
        top_rot=(-2.5, -4.0, -2.5),
        stretch=1.024,
        diam_z=0.046,
        diam_rot=(2.0, 4.0, 274.0),
        hr_loc=(0.12, -0.16, 0.07),
        hr_rot=(18.0, 8.0, 18.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.26, -0.12, 0.39),
        hl_rot=(-12.0, -64.0, -10.0),
        hl_pose="open",
        hl_pole=(0.02, 0.14, -0.58),
        face=dict(mouth_smile_wide=0.84, brow_raise_L=0.62, brow_raise_R=0.62),
    )

    # f=244: Groove dip + natural blink lowering waving hand smoothly
    pose_frame(
        244,
        cog_loc=(0.0, 0.0, -0.028),
        cog_rot=(2.0, 0.0, 0.0),
        body_rot=(2.0, 0.0, 0.0),
        top_rot=(1.0, 0.0, 0.0),
        stretch=0.968,
        diam_z=0.008,
        diam_rot=(0.0, 0.0, 304.0),
        hr_loc=(0.12, -0.14, -0.02),
        hr_rot=(18.0, -6.0, 14.0),
        hr_pose="present",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.13, -0.12, 0.16),
        hl_rot=(-32.0, -28.0, -14.0),
        hl_pose="present",
        face=dict(blink_L=0.95, blink_R=0.95, mouth_smile_wide=0.72, brow_raise_L=0.45, brow_raise_R=0.45),
    )

    # f=266: Final playful step-bounce LEFT before seamless loop seam
    pose_frame(
        266,
        cog_loc=(-0.048, -0.012, 0.034),
        cog_rot=(-2.5, 3.0, 7.0),
        body_rot=(-2.5, 4.5, 4.0),
        top_rot=(-2.0, 4.0, 3.0),
        stretch=1.030,
        diam_z=0.042,
        diam_rot=(3.0, -4.0, 332.0),
        hr_loc=(0.10, -0.16, 0.10),
        hr_rot=(18.0, 12.0, 20.0),
        hr_pose="open",
        hr_pole=(0.0, 0.20, -0.45),
        hl_loc=(-0.12, -0.12, 0.14),
        hl_rot=(-34.0, -28.0, -14.0),
        hl_pose="present",
        fr_loc=(-0.06, -0.02, 0.045),
        fr_rot=(0.0, 0.0, 15.0),
        fr_toe=14.0,
        fl_loc=(0.03, 0.01, 0.0),
        face=dict(mouth_smile_wide=0.70, brow_raise_L=0.52, brow_raise_R=0.52),
    )

    # f=289: Exact seamless loop return to f=1 (diamond completes clean 360° turn)
    pose_frame(LOOP_END_FRAME, diam_rot=(0.0, 0.0, 360.0), **seam_kwargs)

    smooth_loop_fcurves(act)
    set_linear_diamond_spin(act)
    return act


def setup_render(scene: bpy.types.Scene) -> None:
    cyclo = bpy.data.objects.get("Studio_Cyclorama")
    if cyclo:
        cyclo.hide_render = True

    scene.render.film_transparent = True
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.use_raytracing = False
    scene.eevee.taa_render_samples = 12
    scene.render.resolution_x = 240
    scene.render.resolution_y = 240
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.fps = SCENE_FPS

    cam = scene.camera
    if cam:
        print(
            f"CAMERA_INFO name={cam.name} loc={tuple(round(v, 3) for v in cam.location)} "
            f"rot_deg={tuple(round(math.degrees(v), 2) for v in cam.rotation_euler)} "
            f"lens={round(cam.data.lens, 2)}"
        )


def render_frames(out_dir: str) -> int:
    os.makedirs(out_dir, exist_ok=True)
    # Remove stale frames from previous attempts
    for name in os.listdir(out_dir):
        if name.endswith(".png"):
            os.remove(os.path.join(out_dir, name))

    scene = bpy.context.scene
    rig = bpy.data.objects["Mascot_Rig"]
    build_idle_dance_wave(rig)
    setup_render(scene)

    frames = list(range(1, LOOP_END_FRAME, FRAME_STEP))  # 1, 4, ..., 286 -> 96 frames = 4.8s @ 20fps
    print(f"RENDER_PLAN action={ACTION_NAME} frames={len(frames)} step={FRAME_STEP} fps={RENDER_FPS}")
    for idx, frame_no in enumerate(frames):
        scene.frame_set(frame_no)
        bpy.context.view_layer.update()
        scene.render.filepath = os.path.join(out_dir, f"frame_{idx:04d}.png")
        bpy.ops.render.render(write_still=True)

    print(f"RENDER_DONE count={len(frames)} dir={out_dir}")
    return len(frames)


def main() -> None:
    argv = sys.argv
    out_dir = "scratch/frames/idle"
    if "--" in argv:
        extra = argv[argv.index("--") + 1 :]
        if extra:
            out_dir = extra[0]
    render_frames(os.path.abspath(out_dir))


if __name__ == "__main__":
    main()
