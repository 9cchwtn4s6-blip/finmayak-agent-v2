"""
Render 12 key frames for each of the 4 animations into tmp_sheets/,
then stitch contact sheets via PIL in .venv Python.
"""

import os
import bpy
from mathutils import Vector

BLEND_FINAL_PATH = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d\finmayak_mascot.blend"
OUT_DIR = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d\renders\inspect"


def render_key_frames():
    bpy.ops.wm.open_mainfile(filepath=BLEND_FINAL_PATH)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = 12
    scene.eevee.use_raytracing = True
    scene.render.resolution_x = 480
    scene.render.resolution_y = 480

    rig = bpy.data.objects["Mascot_Rig"]
    cam = scene.camera

    cam.data.lens = 46.0
    cam_pos = Vector((-1.45, -5.35, 1.92))
    cam_target = Vector((0.04, 0.0, 1.32))
    cam.location = cam_pos
    cam.rotation_euler = (cam_target - cam_pos).to_track_quat("-Z", "Y").to_euler()

    clips = [
        ("01_Talk_Explain", [1, 16, 30, 42, 54, 68, 82, 112, 132, 148, 180, 216]),
        ("02_Talk_Excited_Story", [1, 18, 32, 48, 64, 78, 96, 112, 128, 146, 186, 206]),
        ("03_Jump_360_Spin", [1, 12, 38, 48, 58, 72, 84, 98, 112, 118, 128, 144]),
        ("04_Joy_Celebration", [1, 16, 40, 62, 78, 106, 120, 132, 152, 168, 184, 216]),
    ]

    tmp_dir = os.path.join(OUT_DIR, "tmp_sheets")
    os.makedirs(tmp_dir, exist_ok=True)

    for cname, frames in clips:
        rig.animation_data.action = bpy.data.actions[cname]
        for f in frames:
            scene.frame_set(f)
            bpy.context.view_layer.update()
            fp = os.path.join(tmp_dir, f"{cname}_{f:03d}.png")
            scene.render.filepath = fp
            bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    render_key_frames()
