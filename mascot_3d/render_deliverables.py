"""
Render final deliverables from finmayak_mascot.blend:
1. High-resolution Cycles GPU beauty render matching concept art pose (1024x1024)
2. 4 full 60fps animation PNG sequences (800x800, EEVEE Next raytracing 16 samples):
   - 01_Talk_Explain
   - 02_Talk_Excited_Story
   - 03_Jump_360_Spin
   - 04_Joy_Celebration
3. 360-degree Model Turntable sequence (150 frames @ 60fps)
4. Export baked GLB (finmayak_mascot.glb) with all animations & shape keys
"""

import math
import os
import subprocess
import sys
import bpy
from mathutils import Vector

sys.path.insert(0, r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d")
from rig_utils import reset_pose, set_world_loc, set_world_rot, set_hand_pose

PROJECT_DIR = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d"
BLEND_FINAL_PATH = os.path.join(PROJECT_DIR, "finmayak_mascot.blend")
FRAMES_DIR = os.path.join(PROJECT_DIR, "renders", "frames")
RENDERS_DIR = os.path.join(PROJECT_DIR, "renders")
GLB_PATH = os.path.join(PROJECT_DIR, "finmayak_mascot.glb")


def render_cycles_hero():
    bpy.ops.wm.open_mainfile(filepath=BLEND_FINAL_PATH)
    scene = bpy.context.scene
    rig = bpy.data.objects["Mascot_Rig"]
    rig.animation_data.action = None

    # Pose in exact Concept Art hero pose
    reset_pose(rig)
    set_world_loc(rig, "IK_Hand_R", (0.14, -0.04, -0.26))
    set_world_rot(rig, "IK_Hand_R", rx_deg=22, ry_deg=-70, rz_deg=-15)
    set_world_loc(rig, "Pole_Elbow_R", (-0.12, -0.10, 0.35))
    set_hand_pose(rig, "R", "relaxed")
    set_world_loc(rig, "IK_Hand_L", (-0.06, -0.05, 0.14))
    set_world_rot(rig, "IK_Hand_L", rx_deg=-65, ry_deg=-22, rz_deg=-10)
    set_world_loc(rig, "Pole_Elbow_L", (0.0, 0.25, -0.50))
    set_hand_pose(rig, "L", "present")
    set_world_loc(rig, "IK_Foot_R", (-0.07, 0.0, 0.0))
    set_world_rot(rig, "IK_Foot_R", rz_deg=18)
    set_world_loc(rig, "IK_Foot_L", (0.03, 0.01, 0.0))
    set_world_rot(rig, "IK_Foot_L", rz_deg=-26)
    bpy.context.view_layer.update()

    cam = scene.camera
    cam.data.lens = 58.0
    cam_pos = Vector((-1.30, -4.35, 1.72))
    cam_tgt = Vector((0.04, 0.0, 1.05))
    cam.location = cam_pos
    cam.rotation_euler = (cam_tgt - cam_pos).to_track_quat("-Z", "Y").to_euler()

    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1024
    scene.render.resolution_y = 1024
    scene.render.filepath = os.path.join(RENDERS_DIR, "hero_concept_cycles.png")
    bpy.ops.render.render(write_still=True)


def render_animations_and_turntable():
    bpy.ops.wm.open_mainfile(filepath=BLEND_FINAL_PATH)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = 12
    scene.eevee.use_raytracing = True
    scene.render.resolution_x = 800
    scene.render.resolution_y = 800
    scene.render.fps = 60

    rig = bpy.data.objects["Mascot_Rig"]
    cam = scene.camera

    # Export clean GLB first (while scene has all actions & NLA strips!)
    try:
        bpy.ops.export_scene.gltf(
            filepath=GLB_PATH,
            export_format="GLB",
            export_animations=True,
            export_bake_animation=True,
            export_nla_strips=True,
            export_morph=True,
            export_apply=False,
        )
        print("Exported GLB to:", GLB_PATH)
    except Exception as exc:
        print("GLB export note:", exc)

    # Render all 4 60fps animation sequences (plus 360 turntable)
    clips = [
        ("01_Talk_Explain", 1, 216),
        ("02_Talk_Excited_Story", 1, 240),
        ("03_Jump_360_Spin", 1, 168),
        ("04_Joy_Celebration", 1, 216),
    ]

    for cname, f0, f1 in clips:
        out_sub = os.path.join(FRAMES_DIR, cname)
        os.makedirs(out_sub, exist_ok=True)
        rig.animation_data.action = bpy.data.actions[cname]
        for f in range(f0, f1 + 1):
            fp = os.path.join(out_sub, f"frame_{f:04d}.png")
            if os.path.exists(fp):
                continue
            scene.frame_set(f)
            bpy.context.view_layer.update()
            scene.render.filepath = fp
            bpy.ops.render.render(write_still=True)

        mp4_path = os.path.join(RENDERS_DIR, f"{cname}.mp4")
        subprocess.run([
            "ffmpeg", "-y", "-framerate", "60",
            "-i", os.path.join(out_sub, "frame_%04d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "15", "-preset", "slow",
            mp4_path
        ], check=True)
        print("Encoded MP4:", mp4_path)

    # Render 360-degree Turntable of the Concept Pose (150 frames @ 60fps = 2.5s)
    rig.animation_data.action = None
    reset_pose(rig)
    set_world_loc(rig, "IK_Hand_R", (0.14, -0.04, -0.26))
    set_world_rot(rig, "IK_Hand_R", rx_deg=22, ry_deg=-70, rz_deg=-15)
    set_world_loc(rig, "Pole_Elbow_R", (-0.12, -0.10, 0.35))
    set_hand_pose(rig, "R", "relaxed")
    set_world_loc(rig, "IK_Hand_L", (-0.06, -0.05, 0.14))
    set_world_rot(rig, "IK_Hand_L", rx_deg=-65, ry_deg=-22, rz_deg=-10)
    set_world_loc(rig, "Pole_Elbow_L", (0.0, 0.25, -0.50))
    set_hand_pose(rig, "L", "present")
    set_world_loc(rig, "IK_Foot_R", (-0.07, 0.0, 0.0))
    set_world_rot(rig, "IK_Foot_R", rz_deg=18)
    set_world_loc(rig, "IK_Foot_L", (0.03, 0.01, 0.0))
    set_world_rot(rig, "IK_Foot_L", rz_deg=-26)

    turn_sub = os.path.join(FRAMES_DIR, "05_Model_Turntable_360")
    os.makedirs(turn_sub, exist_ok=True)
    n_turn = 150
    for i in range(n_turn):
        fp = os.path.join(turn_sub, f"frame_{i+1:04d}.png")
        if os.path.exists(fp):
            continue
        ang = (i / n_turn) * 360.0
        rig.pose.bones["CTRL_Root"].rotation_euler[2] = math.radians(ang)
        bpy.context.view_layer.update()
        scene.render.filepath = fp
        bpy.ops.render.render(write_still=True)

    turn_mp4 = os.path.join(RENDERS_DIR, "05_Model_Turntable_360.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-framerate", "60",
        "-i", os.path.join(turn_sub, "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "15", "-preset", "slow",
        turn_mp4
    ], check=True)
    print("Encoded Turntable MP4:", turn_mp4)

    # Concatenate all 5 showcase clips into one master showcase video
    concat_txt = os.path.join(FRAMES_DIR, "concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as cf:
        for nm in ["05_Model_Turntable_360", "01_Talk_Explain", "02_Talk_Excited_Story", "03_Jump_360_Spin", "04_Joy_Celebration"]:
            p = os.path.join(RENDERS_DIR, f"{nm}.mp4").replace("\\", "/")
            cf.write(f"file '{p}'\n")
    showcase_mp4 = os.path.join(RENDERS_DIR, "00_Mascot_Full_Showcase.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "15",
        showcase_mp4
    ], check=True)
    print("Encoded Master Showcase MP4:", showcase_mp4)


if __name__ == "__main__":
    mode = sys.argv[-1] if len(sys.argv) > 1 else "all"
    if mode == "hero":
        render_cycles_hero()
    elif mode == "anims":
        render_animations_and_turntable()
    else:
        render_cycles_hero()
        render_animations_and_turntable()
