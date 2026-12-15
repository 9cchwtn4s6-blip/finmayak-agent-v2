"""Export alpha WebM clips and a Russian MP4 reel from the Blender master frames."""

import argparse
import math
import os
import subprocess
from pathlib import Path


FPS = 30
COUNTS = {"idle": 96, "tap": 68, "tablet-in": 34, "tablet": 92}
SCENES = (
    ("idle", "В ожидании", "Персонаж наблюдает и слегка", "переносит вес с ноги на ногу."),
    ("tap", "Тук-тук", "Два касания стекла", "со звуком карандаша."),
    ("tablet-in", "Планшет", "Мистер Фонд достаёт планшет", "и отмечает ответы в анкете."),
    ("tablet", "Планшет", "Мистер Фонд достаёт планшет", "и отмечает ответы в анкете."),
)


def ffmpeg(binary, *args):
    subprocess.run([binary, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def sequence(masters, clip):
    master = masters[clip]
    return ["-framerate", str(FPS), "-i", master / clip / "frame_%03d.png"]


def render_web_clip(binary, masters, output, clip):
    output.mkdir(parents=True, exist_ok=True)
    sound = ["-i", masters["tap"] / "glass.wav"] if clip == "tap" else []
    track = ["-map", "1:a", "-c:a", "libopus", "-b:a", "48k"] if sound else []
    ffmpeg(
        binary, *sequence(masters, clip), *sound, "-map", "0:v", *track,
        "-vf", "scale=384:384:flags=lanczos", "-pix_fmt", "yuva420p", "-c:v", "libvpx-vp9",
        "-deadline", "good", "-cpu-used", "4", "-b:v", "0", "-crf", "24",
        "-row-mt", "1", "-auto-alt-ref", "0", output / f"{clip}.webm",
    )


def render_web(binary, masters, output):
    for clip in COUNTS:
        render_web_clip(binary, masters, output, clip)
    canvas = "scale=384:384:flags=lanczos"
    ffmpeg(binary, *sequence(masters, "idle"), "-vf", f"fps=15,{canvas}", "-c:v", "libwebp_anim",
           "-quality", 84, "-loop", 0, output / "idle.webp")
    ffmpeg(binary, "-i", masters["idle"] / "idle" / "frame_000.png", "-vf", canvas, "-frames:v", 1,
           "-c:v", "libwebp", "-quality", 92, output / "standing.webp")


def text(label, x, y, *, size, color, bold=False):
    font = "arialbd" if bold else "arial"
    windows = os.environ.get("WINDIR", "C:/Windows").replace("\\", "/").replace(":", "\\:")
    return f"drawtext=fontfile='{windows}/Fonts/{font}.ttf':text='{label}':x={x}:y={y}:fontsize={size}:fontcolor={color}"


def contact_shadow(path):
    width, height = 330, 76
    data = bytearray()
    for y in range(height):
        for x in range(width):
            left = math.exp(-((x - 105) / 46) ** 2 - ((y - 35) / 12) ** 2)
            right = math.exp(-((x - 205) / 44) ** 2 - ((y - 31) / 11) ** 2)
            soft = math.exp(-((x - 157) / 110) ** 2 - ((y - 37) / 18) ** 2)
            data.extend((49, 39, 38, round(24 * left + 22 * right + 12 * soft)))
    header = f"P7\nWIDTH {width}\nHEIGHT {height}\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
    path.write_bytes(header.encode() + data)


def render_reel(binary, masters, output):
    output.mkdir(parents=True, exist_ok=True)
    inputs = []
    shadow = masters["tap"] / "contact-shadow.pam"
    contact_shadow(shadow)
    filters = ["[5:v]format=rgba,split=4[s0][s1][s2][s3]"]
    for i, (clip, title, first, second) in enumerate(SCENES):
        inputs.extend(sequence(masters, clip))
        sec = COUNTS[clip] / FPS
        layout = [
            "drawbox=x=84:y=97:w=650:h=616:c=0xf1edeb:t=fill",
            "drawbox=x=798:y=240:w=41:h=4:c=0xc62a21:t=fill",
            text("МИСТЕР ФОНД", 798, 194, size=20, color="0x716864", bold=True),
            text(title, 798, 293, size=66, color="0x211e1c", bold=True),
            text(first, 801, 400, size=31, color="0x524c48"),
            text(second, 801, 443, size=31, color="0x524c48"),
        ]
        for position in range(3):
            active = position == min(i, 2)
            shade = "0xc62a21" if active else "0xd6cfca"
            layout.append(f"drawbox=x={802 + position * 44}:y=603:w=32:h=3:c={shade}:t=fill")
        filters.extend([
            f"color=c=0xfaf8f6:s=1440x810:r={FPS}:d={sec:.8f},{','.join(layout)}[plate{i}]",
            f"[{i}:v]scale=1036:1036:flags=lanczos,format=rgba[char{i}]",
            f"[plate{i}][s{i}]overlay=x=255:y=636:format=rgb[floor{i}]",
            f"[floor{i}][char{i}]overlay=x=-106:y=-170:shortest=1:format=rgb,setsar=1,format=yuv420p[v{i}]",
        ])
    before = COUNTS["idle"] / FPS
    after = (COUNTS["tablet-in"] + COUNTS["tablet"]) / FPS
    filters.extend([
        "[v0][v1][v2][v3]concat=n=4:v=1:a=0[v]",
        f"anullsrc=r=48000:cl=mono:d={before:.8f}[before]",
        f"anullsrc=r=48000:cl=mono:d={after:.8f}[after]",
        "[4:a]aformat=channel_layouts=mono,volume=1.35[taps]",
        "[before][taps][after]concat=n=3:v=0:a=1[a]",
    ])
    movie = output / "mr-fund-animations.mp4"
    ffmpeg(binary, *inputs, "-i", masters["tap"] / "glass.wav", "-i", shadow, "-filter_complex", ";".join(filters),
           "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
           "-crf", 17, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", movie)
    ffmpeg(binary, "-ss", "7.0", "-i", movie, "-frames:v", 1, "-update", 1, output / "mr-fund-preview.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("master", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--tablet-master", type=Path, help="Override the source folder for the two tablet clips.")
    args = parser.parse_args()
    masters = {clip: args.master for clip in COUNTS}
    if args.tablet_master:
        masters.update({"tablet-in": args.tablet_master, "tablet": args.tablet_master})
    for clip, count in COUNTS.items():
        if not (masters[clip] / clip / f"frame_{count - 1:03d}.png").is_file():
            raise SystemExit(f"Render is incomplete: {clip}")
    render_web(args.ffmpeg, masters, args.output / "web")
    render_reel(args.ffmpeg, masters, args.output / "showcase")


if __name__ == "__main__":
    main()
