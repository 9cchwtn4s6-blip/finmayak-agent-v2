"""Build, smooth, and export unified 384x384@30fps alpha WebM & WebP mascot clips."""
from __future__ import annotations

import math
from pathlib import Path
import subprocess
import sys

import bpy

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from build_idle_animation import new_action, setup_render
from render_mascot_interactions import pose, render, smooth


OUT_WEB_DIR = PROJECT_ROOT / "static" / "mr-fund"


def build_clean_idle(rig) -> bpy.types.Action:
    """Seamless 193-frame (3.2s) lively breathing/groove idle matching canonical rest pose."""
    act = new_action(rig, "09_Web_Idle_Groove")
    # Frame 1 == Frame 193 exact rest pose so idle.webp loops smoothly and matches all gesture seams.
    keys = (
        (1, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62),
        (36, 0.020, 0.015, 0.7, 0, ((-0.105, -0.135, 0.098), (-42, -22, -16), "present"), None, 0.08, 0.03, 0.65),
        (72, 0.012, 0.008, 0.4, 0, ((-0.098, -0.125, 0.085), (-40, -23, -15), "present"), None, 0.04, 0.0, 0.63),
        (78, 0.010, 0.005, 0.3, 1, None, None, 0.0, 0.0, 0.62),
        (84, 0.006, 0.004, 0.1, 0, None, None, 0.0, 0.0, 0.62),
        (128, -0.019, 0.014, -0.6, 0, None, ((0.125, -0.155, -0.022), (22, -8, 16), "present"), -0.08, 0.03, 0.65),
        (164, -0.008, 0.006, -0.2, 0, None, None, -0.03, 0.0, 0.63),
        (193, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62),
    )
    for frame, sway, lift, lean, blink, hl, hr, look_x, glance, smile in keys:
        pose(rig, frame, l=hl, r=hr, lean=lean, sway=sway, lift=lift, blink=blink, look_x=look_x, glance=glance, smile=smile)
    smooth(act)
    return act


def build_clean_explain(rig) -> bpy.types.Action:
    """145 frames -> 72 frames @ 30fps (2.4s): confident open-palm explanation from/to rest pose."""
    act = new_action(rig, "10_Web_Explain")
    keys = (
        (1, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
        (22, 0.016, 0.014, 1.4, 0, ((-0.12, -0.21, 0.16), (-46, -16, -24), "present"), ((0.13, -0.15, -0.03), (20, -8, 14), "relaxed"), 0.10, 0.05, 0.68, -4.0),
        (46, 0.022, 0.022, 2.2, 0, ((-0.15, -0.27, 0.22), (-52, -14, -30), "present"), ((0.15, -0.18, 0.04), (24, -4, 18), "present"), 0.16, 0.08, 0.74, -8.0),
        (72, 0.008, 0.014, 1.2, 1, ((-0.11, -0.24, 0.18), (-44, -18, -22), "present"), ((0.12, -0.16, 0.00), (20, -9, 14), "present"), 0.05, 0.02, 0.70, -4.0),
        (78, 0.005, 0.012, 1.0, 0, ((-0.12, -0.25, 0.20), (-48, -16, -26), "present"), ((0.14, -0.17, 0.02), (22, -6, 16), "present"), 0.02, 0.02, 0.72, -2.0),
        (106, -0.012, 0.018, 1.6, 0, ((-0.14, -0.23, 0.15), (-45, -18, -20), "present"), ((0.15, -0.22, 0.09), (30, 8, 22), "present"), -0.10, 0.04, 0.70, 5.0),
        (126, -0.004, 0.006, 0.5, 0, ((-0.11, -0.15, 0.10), (-40, -22, -16), "present"), None, -0.03, 0.0, 0.65, 2.0),
        (145, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
    )
    for frame, sway, lift, lean, blink, hl, hr, look_x, glance, smile, tilt in keys:
        pose(rig, frame, l=hl, r=hr, lean=lean, sway=sway, lift=lift, blink=blink, look_x=look_x, glance=glance, smile=smile, tilt=tilt)
    smooth(act)
    return act


def build_clean_offer(rig) -> bpy.types.Action:
    """157 frames -> 78 frames @ 30fps (2.6s): warm inviting presentation with both hands."""
    act = new_action(rig, "11_Web_Offer")
    keys = (
        (1, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
        (24, 0.010, -0.012, 2.4, 0, ((-0.13, -0.18, 0.14), (-44, -18, -22), "present"), ((0.14, -0.18, 0.06), (26, 6, 18), "present"), 0.06, 0.04, 0.76, -6.0),
        (52, 0.000, 0.028, -1.2, 0, ((-0.16, -0.25, 0.27), (-62, -18, -32), "present"), ((0.18, -0.24, 0.19), (42, 16, 26), "present"), 0.0, 0.12, 0.88, 12.0),
        (82, -0.010, 0.018, 0.8, 1, ((-0.15, -0.26, 0.24), (-56, -16, -28), "present"), ((0.17, -0.25, 0.16), (38, 14, 22), "present"), 0.04, 0.08, 0.85, 6.0),
        (90, -0.008, 0.016, 0.9, 0, ((-0.15, -0.26, 0.23), (-55, -16, -27), "present"), ((0.17, -0.24, 0.15), (36, 12, 22), "present"), 0.04, 0.08, 0.84, 4.0),
        (124, 0.006, 0.008, 0.4, 0, ((-0.12, -0.18, 0.14), (-46, -20, -20), "present"), ((0.14, -0.18, 0.04), (24, -2, 18), "present"), 0.02, 0.02, 0.72, -2.0),
        (157, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
    )
    for frame, sway, lift, lean, blink, hl, hr, look_x, glance, smile, tilt in keys:
        pose(rig, frame, l=hl, r=hr, lean=lean, sway=sway, lift=lift, blink=blink, look_x=look_x, glance=glance, smile=smile, tilt=tilt)
    smooth(act)
    return act


def build_clean_question(rig) -> bpy.types.Action:
    """133 frames -> 66 frames @ 30fps (2.2s): inquisitive tilt + open questioning palm, seamless return."""
    act = new_action(rig, "12_Web_Question")
    keys = (
        (1, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
        (24, -0.018, 0.010, 1.5, 0, ((-0.11, -0.18, 0.15), (-48, -18, -24), "present"), ((0.12, -0.13, -0.05), (16, -12, 12), "relaxed"), -0.14, 0.12, 0.56, -8.0),
        (56, -0.024, 0.014, 2.2, 0, ((-0.15, -0.24, 0.23), (-62, -14, -34), "present"), ((0.11, -0.13, -0.06), (16, -14, 10), "relaxed"), -0.22, 0.18, 0.52, -12.0),
        (76, -0.022, 0.012, 2.0, 1, ((-0.15, -0.24, 0.23), (-62, -14, -34), "present"), ((0.11, -0.13, -0.06), (16, -14, 10), "relaxed"), -0.20, 0.16, 0.54, -10.0),
        (84, -0.020, 0.011, 1.8, 0, ((-0.14, -0.22, 0.21), (-58, -16, -30), "present"), None, -0.16, 0.14, 0.56, -9.0),
        (110, -0.008, 0.005, 0.7, 0, ((-0.11, -0.15, 0.12), (-44, -20, -18), "present"), None, -0.05, 0.04, 0.60, -3.0),
        (133, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
    )
    for frame, sway, lift, lean, blink, hl, hr, look_x, glance, smile, tilt in keys:
        pose(rig, frame, l=hl, r=hr, lean=lean, sway=sway, lift=lift, blink=blink, look_x=look_x, glance=glance, smile=smile, tilt=tilt)
    smooth(act)
    return act


def build_wave(rig) -> bpy.types.Action:
    """145 frames -> 72 frames @ 30fps (2.4s): friendly dance groove + warm left-hand wave."""
    act = new_action(rig, "13_Web_Wave")
    keys = (
        (1, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
        (22, 0.020, 0.012, 0.8, 0, ((-0.15, -0.14, 0.26), (-56, -26, -28), "present"), ((0.13, -0.14, -0.04), (18, -10, 14), "relaxed"), 0.06, 0.04, 0.76, -5.0),
        (42, 0.026, 0.022, -0.5, 0, ((-0.20, -0.15, 0.37), (-66, -30, -34), "present"), ((0.13, -0.14, -0.04), (18, -10, 14), "relaxed"), 0.10, 0.08, 0.86, 8.0),
        (60, 0.014, 0.016, 0.2, 0, ((-0.12, -0.16, 0.34), (-60, -20, -24), "present"), ((0.13, -0.14, -0.04), (18, -10, 14), "relaxed"), 0.02, 0.06, 0.84, -4.0),
        (78, 0.024, 0.022, -0.4, 1, ((-0.20, -0.15, 0.37), (-66, -30, -34), "present"), ((0.13, -0.14, -0.04), (18, -10, 14), "relaxed"), 0.10, 0.08, 0.86, 8.0),
        (96, 0.010, 0.014, 0.3, 0, ((-0.12, -0.16, 0.33), (-58, -20, -24), "present"), None, 0.04, 0.04, 0.80, -3.0),
        (120, -0.008, 0.008, 0.2, 0, ((-0.11, -0.14, 0.14), (-44, -22, -16), "present"), None, -0.02, 0.0, 0.68, 2.0),
        (145, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
    )
    for frame, sway, lift, lean, blink, hl, hr, look_x, glance, smile, tilt in keys:
        pose(rig, frame, l=hl, r=hr, lean=lean, sway=sway, lift=lift, blink=blink, look_x=look_x, glance=glance, smile=smile, tilt=tilt)
    smooth(act)
    return act


def build_think(rig) -> bpy.types.Action:
    """145 frames -> 72 frames @ 30fps (2.4s): calculating / thinking pose, safe to loop or play once."""
    act = new_action(rig, "14_Web_Think")
    keys = (
        (1, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
        (26, -0.015, 0.008, 1.8, 0, ((-0.09, -0.11, 0.04), (-32, -20, -10), "relaxed"), ((0.10, -0.22, 0.19), (58, 18, 22), "point"), -0.18, 0.22, 0.45, -8.0),
        (56, -0.020, 0.014, 2.5, 0, ((-0.09, -0.11, 0.03), (-30, -18, -8), "relaxed"), ((0.09, -0.23, 0.22), (62, 20, 26), "point"), -0.22, 0.28, 0.42, -12.0),
        (82, -0.016, 0.012, 2.2, 1, ((-0.09, -0.11, 0.04), (-32, -20, -10), "relaxed"), ((0.09, -0.23, 0.22), (62, 20, 26), "point"), -0.16, 0.25, 0.44, -6.0),
        (90, -0.015, 0.012, 2.2, 0, ((-0.09, -0.11, 0.04), (-32, -20, -10), "relaxed"), ((0.10, -0.22, 0.20), (60, 18, 24), "point"), -0.10, 0.20, 0.48, -2.0),
        (118, -0.008, 0.006, 1.0, 0, None, ((0.11, -0.18, 0.08), (38, 4, 18), "present"), -0.04, 0.08, 0.56, 2.0),
        (145, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
    )
    for frame, sway, lift, lean, blink, hl, hr, look_x, glance, smile, tilt in keys:
        pose(rig, frame, l=hl, r=hr, lean=lean, sway=sway, lift=lift, blink=blink, look_x=look_x, glance=glance, smile=smile, tilt=tilt)
    smooth(act)
    return act


def build_celebrate(rig) -> bpy.types.Action:
    """145 frames -> 72 frames @ 30fps (2.4s): cheerful mini-hop + double raise when options are ready."""
    act = new_action(rig, "15_Web_Celebrate")
    keys = (
        (1, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
        (18, 0.0, -0.022, 3.0, 0, ((-0.12, -0.12, 0.02), (-30, -24, -12), "present"), ((0.13, -0.12, -0.06), (14, -10, 12), "present"), 0.0, -0.04, 0.72, 0.0),
        (44, 0.008, 0.055, -2.5, 0, ((-0.19, -0.16, 0.34), (-68, -26, -32), "present"), ((0.20, -0.16, 0.28), (54, 24, 28), "present"), 0.05, 0.14, 0.94, 20.0),
        (68, -0.006, 0.028, 0.5, 0, ((-0.16, -0.18, 0.28), (-60, -22, -26), "present"), ((0.17, -0.18, 0.22), (44, 18, 24), "present"), -0.04, 0.08, 0.90, 12.0),
        (92, 0.004, 0.042, -1.5, 1, ((-0.18, -0.16, 0.32), (-65, -24, -30), "present"), ((0.19, -0.16, 0.26), (50, 22, 26), "present"), 0.0, 0.10, 0.92, -10.0),
        (100, 0.002, 0.032, -0.8, 0, ((-0.17, -0.16, 0.28), (-60, -22, -26), "present"), ((0.18, -0.16, 0.22), (44, 18, 22), "present"), 0.0, 0.06, 0.86, -6.0),
        (124, 0.0, -0.006, 1.0, 0, ((-0.11, -0.13, 0.10), (-42, -24, -16), "present"), ((0.13, -0.14, 0.00), (22, -6, 14), "present"), 0.0, 0.0, 0.72, 0.0),
        (145, 0.0, 0.0, 0.0, 0, None, None, 0.0, 0.0, 0.62, 0.0),
    )
    for frame, sway, lift, lean, blink, hl, hr, look_x, glance, smile, tilt in keys:
        pose(rig, frame, l=hl, r=hr, lean=lean, sway=sway, lift=lift, blink=blink, look_x=look_x, glance=glance, smile=smile, tilt=tilt)
    smooth(act)
    return act


def encode_clip(ffmpeg_bin: str, frames_dir: Path, out_webm: Path) -> None:
    subprocess.run(
        [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", "30", "-i", str(frames_dir / "frame_%03d.png"),
            "-vf", "scale=384:384:flags=lanczos",
            "-pix_fmt", "yuva420p", "-c:v", "libvpx-vp9",
            "-deadline", "good", "-cpu-used", "4", "-b:v", "0", "-crf", "24",
            "-row-mt", "1", "-auto-alt-ref", "0",
            str(out_webm),
        ],
        check=True,
    )


def main() -> None:
    frames_root = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    ffmpeg_bin = "C:/Users/user/tools/ffmpeg/bin/ffmpeg.exe"
    scene = bpy.context.scene
    rig = bpy.data.objects["Mascot_Rig"]
    setup_render(scene)
    scene.eevee.taa_render_samples = 8
    scene.render.resolution_x = scene.render.resolution_y = 384

    OUT_WEB_DIR.mkdir(parents=True, exist_ok=True)
    idle_dir = frames_root / "idle"
    if (idle_dir / "frame_095.png").is_file():
        encode_clip(ffmpeg_bin, idle_dir, OUT_WEB_DIR / "idle.webm")
    else:
        rig.animation_data.action = build_clean_idle(rig)
        render(scene, range(1, 193, 2), idle_dir)
        encode_clip(ffmpeg_bin, idle_dir, OUT_WEB_DIR / "idle.webm")

    subprocess.run(
        [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", "30", "-i", str(idle_dir / "frame_%03d.png"),
            "-vf", "fps=15,scale=384:384:flags=lanczos",
            "-c:v", "libwebp_anim", "-quality", "84", "-loop", "0",
            str(OUT_WEB_DIR / "idle.webp"),
        ],
        check=True,
    )
    subprocess.run(
        [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(idle_dir / "frame_000.png"),
            "-vf", "scale=384:384:flags=lanczos", "-frames:v", "1",
            "-c:v", "libwebp", "-quality", "92",
            str(OUT_WEB_DIR / "standing.webp"),
        ],
        check=True,
    )
    print("ENCODED idle.webm + idle.webp + standing.webp", flush=True)

    specs = (
        ("explain", build_clean_explain(rig), range(1, 145, 2)),
        ("offer", build_clean_offer(rig), range(1, 157, 2)),
        ("question", build_clean_question(rig), range(1, 133, 2)),
        ("wave", build_wave(rig), range(1, 145, 2)),
        ("think", build_think(rig), range(1, 145, 2)),
        ("celebrate", build_celebrate(rig), range(1, 145, 2)),
    )

    for name, action, frames in specs:
        rig.animation_data.action = action
        dest = frames_root / name
        if dest.exists():
            for old in dest.glob("*.png"):
                old.unlink()
        render(scene, frames, dest)
        encode_clip(ffmpeg_bin, dest, OUT_WEB_DIR / f"{name}.webm")
        print(f"ENCODED {name}.webm frames={len(list(frames))}", flush=True)

    print("ALL_WEB_CLIPS_DONE", flush=True)


if __name__ == "__main__":
    main()
