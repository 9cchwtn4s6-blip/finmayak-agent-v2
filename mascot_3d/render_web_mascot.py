"""Render transparent web clips from finmayak_mascot.blend in Blender."""

import sys
from pathlib import Path

import bpy


FPS = 20
CLIPS = (
    ("explain", "01_Talk_Explain", 1, 72),
    ("offer", "02_Talk_Excited_Story", 1, 80),
    ("question", "01_Talk_Explain", 109, 28),
)


def main(output, only):
    scene = bpy.context.scene
    rig = bpy.data.objects["Mascot_Rig"]
    bpy.data.objects["Studio_Cyclorama"].hide_render = True
    scene.render.film_transparent = True
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.use_raytracing = False
    scene.eevee.taa_render_samples = 12
    scene.render.resolution_x = 240
    scene.render.resolution_y = 240
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    for name, action, first_frame, frames in CLIPS:
        if only and name != only[0]:
            continue
        destination = output / name
        destination.mkdir(parents=True, exist_ok=True)
        rig.animation_data.action = bpy.data.actions[action]
        for index in range(frames):
            scene.frame_set(first_frame + index * (60 // FPS))
            bpy.context.view_layer.update()
            scene.render.filepath = str(destination / f"frame_{index:03d}.png")
            bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    directory, *clips = sys.argv[sys.argv.index("--") + 1:]
    main(Path(directory), clips)
