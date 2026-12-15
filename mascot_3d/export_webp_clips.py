"""Export transparent 384x384 animated WebP mirrors of every mascot WebM clip for mobile & Safari."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
ASSETS_DIR = PROJECT_ROOT / "static" / "mr-fund"
FFMPEG = "C:/Users/user/tools/ffmpeg/bin/ffmpeg.exe"
FFPROBE = "C:/Users/user/tools/ffmpeg/bin/ffprobe.exe"
LOOPING_CLIPS = {"idle", "tablet"}


def probe_duration_ms(path: Path) -> int:
    out = subprocess.check_output(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        text=True,
    ).strip()
    return max(600, int(round(float(out) * 1000)))


def main() -> None:
    frames_root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    durations: dict[str, int] = {}
    webms = sorted(p for p in ASSETS_DIR.glob("*.webm") if p.stem != "idle")
    for webm in webms:
        name = webm.stem
        out_webp = ASSETS_DIR / f"{name}.webp"
        loop_flag = "0" if name in LOOPING_CLIPS else "1"
        png_dir = (frames_root / name) if frames_root else None
        if png_dir and (png_dir / "frame_000.png").is_file():
            cmd = [
                FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                "-framerate", "30", "-i", str(png_dir / "frame_%03d.png"),
                "-vf", "fps=16,scale=384:384:flags=lanczos,format=rgba,lut=a='if(lt(val,8),0,val)'",
                "-c:v", "libwebp_anim", "-quality", "84", "-loop", loop_flag,
                str(out_webp),
            ]
        else:
            cmd = [
                FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                "-c:v", "libvpx-vp9", "-i", str(webm),
                "-vf", "fps=16,scale=384:384:flags=lanczos,format=rgba,lut=a='if(lt(val,8),0,val)'",
                "-c:v", "libwebp_anim", "-quality", "84", "-loop", loop_flag,
                str(out_webp),
            ]
        subprocess.run(cmd, check=True)
        durations[name] = probe_duration_ms(webm)
        print(f"EXPORTED {out_webp.name:<16} {out_webp.stat().st_size:7d} B  dur={durations[name]}ms  loop={loop_flag}")

    print("CLIP_DURATIONS_JSON=" + json.dumps(durations, ensure_ascii=False))


if __name__ == "__main__":
    main()
