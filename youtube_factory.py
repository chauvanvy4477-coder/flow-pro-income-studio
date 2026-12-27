#!/usr/bin/env python3
"""
YouTube Monetization-Safe Ambient & Pomodoro Video Factory
==========================================================
Transforms 1 or more Google Flow 1080p clips into high-retention,
YPP-safe YouTube videos with:
  - 100% copyright-free procedural ambient soundscapes (rain, fireplace, ocean, focus)
  - Optional Pomodoro Focus/Break timer overlay + gentle chime transitions
    (adds real viewer utility to avoid YouTube "repetitious content" demonetization)
  - Auto-generated 1280x720 high-CTR YouTube thumbnail
  - Auto-generated YouTube SEO metadata JSON with chapters & containsSyntheticMedia=true

Usage:
  python3 youtube_factory.py build \
    --inputs inbox/a01_cozy_cabin_fireplace.mp4 \
    --out-dir output/youtube/cabin_focus \
    --soundscape fireplace \
    --title "Cozy Winter Cabin Fireplace | 1 Hour Pomodoro Deep Focus" \
    --minutes 60 \
    --pomodoro
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def run_cmd(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed ({' '.join(cmd[:6])}...):\n{res.stderr[-1200:]}")


def find_font() -> str:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return ""


def probe_duration(path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout)
    return float(data.get("format", {}).get("duration", 0.0))


def generate_ambient_audio(out_m4a: Path, duration_sec: int, soundscape: str, pomodoro: bool) -> None:
    """
    Generate a 100% copyright-free procedural ambient soundscape using FFmpeg audio synthesis.
    Zero Content ID risk for YouTube Partner Program monetization.
    """
    # Synthesize a 30-second seamless stereo audio bed first, then loop cleanly to duration_sec
    bed_sec = min(30, max(10, duration_sec))
    bed_wav = out_m4a.with_suffix(".bed.wav")

    if soundscape == "rain":
        # Warm stereo rain: filtered pink + brown noise with subtle low ambient body
        filt = (
            f"anoisesrc=color=pink:duration={bed_sec}:sample_rate=44100:amplitude=0.14[p];"
            f"anoisesrc=color=brown:duration={bed_sec}:sample_rate=44100:amplitude=0.22[b];"
            f"[p]bandpass=f=1800:width_type=h:w=2200,lowpass=f=5200[r1];"
            f"[b]lowpass=f=380[r2];"
            f"[r1][r2]amix=inputs=2:duration=shortest,pan=stereo|c0=c0|c1=0.95*c0,"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={bed_sec-1.5:.2f}:d=1.5[out]"
        )
    elif soundscape == "fireplace":
        # Warm cozy hearth bed + gentle rhythmic crackle modulation
        filt = (
            f"anoisesrc=color=brown:duration={bed_sec}:sample_rate=44100:amplitude=0.28[b];"
            f"anoisesrc=color=pink:duration={bed_sec}:sample_rate=44100:amplitude=0.08[c];"
            f"[b]lowpass=f=240[warm];"
            f"[c]highpass=f=1600,lowpass=f=4800,tremolo=f=6.5:d=0.85[crackle];"
            f"[warm][crackle]amix=inputs=2:duration=shortest,pan=stereo|c0=c0|c1=0.96*c0,"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={bed_sec-1.5:.2f}:d=1.5[out]"
        )
    elif soundscape == "ocean":
        # Slow 8-second ocean wave swell (0.125 Hz tremolo on filtered brown+pink surf)
        filt = (
            f"anoisesrc=color=brown:duration={bed_sec}:sample_rate=44100:amplitude=0.26[b];"
            f"anoisesrc=color=pink:duration={bed_sec}:sample_rate=44100:amplitude=0.09[p];"
            f"[b]lowpass=f=450[deep];"
            f"[p]bandpass=f=900:width_type=h:w=1100[foam];"
            f"[deep][foam]amix=inputs=2:duration=shortest,tremolo=f=0.125:d=0.65,"
            f"pan=stereo|c0=c0|c1=0.94*c0,"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={bed_sec-1.5:.2f}:d=1.5[out]"
        )
    else:
        # "focus": Soft warm harmonic drone (174Hz + 261.6Hz) blended with soft pink air
        filt = (
            f"sine=frequency=174:sample_rate=44100:duration={bed_sec}[s1];"
            f"sine=frequency=261.63:sample_rate=44100:duration={bed_sec}[s2];"
            f"anoisesrc=color=pink:duration={bed_sec}:sample_rate=44100:amplitude=0.04[air];"
            f"[s1]volume=0.06,lowpass=f=400[v1];"
            f"[s2]volume=0.035,lowpass=f=500[v2];"
            f"[air]lowpass=f=1200[v3];"
            f"[v1][v2][v3]amix=inputs=3:duration=shortest,pan=stereo|c0=c0|c1=c0,"
            f"afade=t=in:st=0:d=2.0,afade=t=out:st={bed_sec-2.0:.2f}:d=2.0[out]"
        )

    # Encode 30-second stereo AAC bed once (~0.3s)
    bed_m4a = out_m4a.with_suffix(".bed.m4a")
    run_cmd([
        "ffmpeg", "-y", "-filter_complex", filt, "-map", "[out]",
        "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(bed_m4a),
    ])

    # Assemble target duration in ~1 second using FFmpeg concat demuxer (-c copy)
    concat_txt = out_m4a.with_suffix(".concat.txt")
    chime_seg_m4a = out_m4a.with_suffix(".chime_seg.m4a")
    seg_dur = bed_sec
    total_segs = max(1, math.ceil(duration_sec / seg_dur))

    if pomodoro and duration_sec >= 1800:
        # Build one 30s segment that mixes a gentle 528Hz bell chime at the start (t=0s)
        run_cmd([
            "ffmpeg", "-y", "-i", str(bed_m4a),
            "-filter_complex",
            "sine=f=528:d=2.2:sample_rate=44100,volume=0.22,afade=t=in:st=0:d=0.03,afade=t=out:st=0.2:d=2.0,pan=stereo|c0=c0|c1=c0[c];"
            "[0:a][c]amix=inputs=2:duration=first:normalize=0[out]",
            "-map", "[out]", "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "192k",
            str(chime_seg_m4a),
        ])
        # Mark segment indices where 25m focus ends (1500s) and 5m break ends (1800s)
        chime_indices = set()
        t = 1500
        while t < duration_sec:
            chime_indices.add(int(t // seg_dur))
            if t + 300 < duration_sec:
                chime_indices.add(int((t + 300) // seg_dur))
            t += 1800

        lines = []
        for idx in range(total_segs):
            seg_file = chime_seg_m4a if idx in chime_indices else bed_m4a
            lines.append(f"file '{seg_file.resolve()}'")
        concat_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        lines = [f"file '{bed_m4a.resolve()}'" for _ in range(total_segs)]
        concat_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")

    run_cmd([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-t", str(duration_sec), "-c", "copy", str(out_m4a),
    ])

    bed_m4a.unlink(missing_ok=True)
    chime_seg_m4a.unlink(missing_ok=True)
    concat_txt.unlink(missing_ok=True)
    bed_wav.unlink(missing_ok=True)


def build_seamless_video_master(inputs: list[Path], master_mp4: Path, fade_sec: float = 1.0) -> None:
    """
    Combine 1 or multiple 1080p Flow clips into a single seamless, loop-ready master unit.
    Multiple scenes crossfade smoothly into each other for higher viewer engagement.
    """
    if len(inputs) == 1:
        src = inputs[0]
        dur = probe_duration(src)
        fade = min(fade_sec, max(0.3, dur / 4.0))
        body = max(1.0, dur - fade)
        if body <= fade + 0.2:
            run_cmd([
                "ffmpeg", "-y", "-i", str(src),
                "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=24,format=yuv420p",
                "-c:v", "libx264", "-crf", "23", "-maxrate", "3500k", "-bufsize", "7000k", "-preset", "fast", "-an",
                str(master_mp4),
            ])
            return
        fc = (
            f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=24,split=2[a][b];"
            f"[a]trim=start={fade:.3f},setpts=PTS-STARTPTS[main];"
            f"[b]trim=start=0:end={fade:.3f},setpts=PTS-STARTPTS[head];"
            f"[main][head]xfade=transition=fade:duration={fade:.3f}:offset={body - fade:.3f},format=yuv420p[v]"
        )
        run_cmd([
            "ffmpeg", "-y", "-i", str(src),
            "-filter_complex", fc, "-map", "[v]",
            "-c:v", "libx264", "-crf", "23", "-maxrate", "3500k", "-bufsize", "7000k", "-preset", "fast", "-an",
            str(master_mp4),
        ])
        return

    # Multiple scenes: normalize each and chain xfade transitions + wrap last back to first
    norm_paths: list[Path] = []
    tmp_dir = master_mp4.parent / "_tmp_scenes"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        for idx, inp in enumerate(inputs):
            np = tmp_dir / f"s_{idx:02d}.mp4"
            run_cmd([
                "ffmpeg", "-y", "-i", str(inp),
                "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=24,format=yuv420p",
                "-c:v", "libx264", "-crf", "19", "-preset", "fast", "-an",
                str(np),
            ])
            norm_paths.append(np)

        ff_inputs = []
        durs = []
        for np in norm_paths:
            ff_inputs += ["-i", str(np)]
            durs.append(probe_duration(np))

        parts = []
        prev = "[0:v]"
        offset = durs[0] - fade_sec
        for idx in range(1, len(norm_paths)):
            nxt = f"[{idx}:v]"
            out_lbl = "[v]" if idx == len(norm_paths) - 1 else f"[x{idx}]"
            parts.append(f"{prev}{nxt}xfade=transition=fade:duration={fade_sec:.2f}:offset={max(0.5, offset):.2f}{out_lbl}")
            offset += durs[idx] - fade_sec
            prev = out_lbl

        run_cmd([
            "ffmpeg", "-y", *ff_inputs,
            "-filter_complex", ";".join(parts) + ";[v]format=yuv420p[vf]",
            "-map", "[vf]", "-c:v", "libx264", "-crf", "19", "-preset", "fast", "-an",
            str(master_mp4),
        ])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def generate_thumbnail(src_video: Path, out_jpg: Path, headline: str, subline: str) -> None:
    """Create a clean 1280x720 YouTube thumbnail from the video frame."""
    font = find_font()
    safe_head = headline.replace(":", " ").replace("'", "")[:42]
    safe_sub = subline.replace(":", " ").replace("'", "")[:48]

    vf = (
        "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,"
        "eq=contrast=1.08:saturation=1.15,"
        "drawbox=x=0:y=490:w=1280:h=230:color=black@0.58:t=fill"
    )
    if font:
        vf += (
            f",drawtext=fontfile='{font}':text='{safe_head}':fontcolor=white:fontsize=54:"
            f"x=(w-text_w)/2:y=535:shadowcolor=black@0.8:shadowx=2:shadowy=2"
            f",drawtext=fontfile='{font}':text='{safe_sub}':fontcolor=0xFCD34D:fontsize=30:"
            f"x=(w-text_w)/2:y=620:shadowcolor=black@0.8:shadowx=1:shadowy=1"
        )

    run_cmd([
        "ffmpeg", "-y", "-ss", "1.5", "-i", str(src_video),
        "-frames:v", "1", "-vf", vf, "-q:v", "2",
        str(out_jpg),
    ])


def build_chapters(duration_sec: int, pomodoro: bool) -> str:
    if not pomodoro or duration_sec < 1800:
        return "00:00 Ambience Start"
    lines = []
    t = 0
    session = 1
    while t < duration_sec:
        mm, ss = divmod(t, 60)
        hh, mm = divmod(mm, 60)
        ts = f"{hh:02d}:{mm:02d}:{ss:02d}" if duration_sec >= 3600 else f"{mm:02d}:{ss:02d}"
        lines.append(f"{ts} Focus Session {session} (25 min)")
        t += 1500
        if t < duration_sec:
            mm, ss = divmod(t, 60)
            hh, mm = divmod(mm, 60)
            ts = f"{hh:02d}:{mm:02d}:{ss:02d}" if duration_sec >= 3600 else f"{mm:02d}:{ss:02d}"
            lines.append(f"{ts} Short Break {session} (5 min)")
            t += 300
        session += 1
    return "\n".join(lines)


def cmd_build(args: argparse.Namespace) -> int:
    inputs = [Path(p) for p in args.inputs]
    for p in inputs:
        if not p.exists():
            print(f"Input file not found: {p}", file=sys.stderr)
            return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    duration_sec = int(args.minutes * 60)

    master_mp4 = out_dir / "_master_unit.mp4"
    audio_m4a = out_dir / "_soundscape.m4a"
    final_mp4 = out_dir / "youtube_video.mp4"
    thumb_jpg = out_dir / "thumbnail.jpg"
    meta_json = out_dir / "metadata.json"

    print(f"[1/4] Building seamless 1080p master from {len(inputs)} scene(s)...")
    build_seamless_video_master(inputs, master_mp4)
    master_dur = probe_duration(master_mp4)
    loops = max(1, math.ceil(duration_sec / max(master_dur, 0.5))) - 1

    print(f"[2/4] Synthesizing copyright-free '{args.soundscape}' audio ({duration_sec}s, pomodoro={args.pomodoro})...")
    generate_ambient_audio(audio_m4a, duration_sec, args.soundscape, args.pomodoro)

    print(f"[3/4] Assembling final YouTube video ({args.minutes} min)...")
    if args.pomodoro and args.burn_timer:
        # Optional visual session badge burned in (re-encodes video; slower for 60m, fast for tests)
        font = find_font()
        badge = "POMODORO 25/5 • DEEP FOCUS"
        vf = (
            "drawbox=x=1450:y=36:w=430:h=58:color=black@0.48:t=fill"
            + (f",drawtext=fontfile='{font}':text='{badge}':fontcolor=white@0.92:fontsize=24:x=1476:y=53" if font else "")
        )
        run_cmd([
            "ffmpeg", "-y",
            "-stream_loop", str(loops), "-i", str(master_mp4),
            "-i", str(audio_m4a),
            "-vf", vf,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-t", str(duration_sec), "-movflags", "+faststart",
            str(final_mp4),
        ])
    else:
        # Zero-reencode fast assembly (~2-4 seconds for a full 1-hour 1080p video!)
        run_cmd([
            "ffmpeg", "-y",
            "-stream_loop", str(loops), "-i", str(master_mp4),
            "-i", str(audio_m4a),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "copy",
            "-t", str(duration_sec), "-movflags", "+faststart",
            str(final_mp4),
        ])

    print("[4/4] Generating 1280x720 thumbnail & YouTube SEO metadata...")
    sub_label = f"{int(args.minutes)} MIN • POMODORO 25/5 • {args.soundscape.upper()}" if args.pomodoro else f"{int(args.minutes)} MIN • DEEP FOCUS & CALM"
    generate_thumbnail(master_mp4, thumb_jpg, args.thumb_title or args.title, sub_label)

    chapters = build_chapters(duration_sec, args.pomodoro)
    description = (
        f"{args.title}\n\n"
        f"Designed for deep work, studying, coding, reading, and restful focus.\n"
        f"Custom layered {args.soundscape} ambient soundscape paired with serene AI-crafted visuals.\n\n"
        f"Chapters:\n{chapters}\n\n"
        f"Disclosure: Visual scenes were created with generative AI tools and edited with custom audio production.\n"
        f"#pomodoro #deepfocus #studywithme #ambient #relaxing"
    )
    metadata: dict[str, Any] = {
        "title": args.title[:100],
        "description": description,
        "tags": [
            "pomodoro timer",
            "study with me",
            "deep focus",
            "ambient soundscape",
            f"{args.soundscape} ambience",
            "focus music",
            "coding ambience",
            "relaxing visuals",
            "work from home ambience",
            "sleep ambience",
            "1 hour ambience",
            "calming background",
        ],
        "categoryId": "27",  # Education (or 22 People & Blogs / 10 Music)
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
        "videoFile": str(final_mp4),
        "thumbnailFile": str(thumb_jpg),
    }
    meta_json.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")

    master_mp4.unlink(missing_ok=True)
    audio_m4a.unlink(missing_ok=True)

    size_mb = round(final_mp4.stat().st_size / (1024 * 1024), 2)
    print(f"[DONE] Video: {final_mp4} ({size_mb} MB)")
    print(f"[DONE] Thumb: {thumb_jpg}")
    print(f"[DONE] Meta : {meta_json}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="YouTube Monetization-Safe Ambient & Pomodoro Factory")
    sub = p.add_subparsers(dest="cmd", required=True)

    sb = sub.add_parser("build", help="Build a YouTube-ready ambient/Pomodoro video + thumbnail + metadata")
    sb.add_argument("--inputs", nargs="+", required=True, help="1 or more 1080p Flow MP4 clips")
    sb.add_argument("--out-dir", required=True, help="Output directory")
    sb.add_argument("--soundscape", choices=["rain", "fireplace", "ocean", "focus"], default="rain")
    sb.add_argument("--title", required=True, help="YouTube video title (<= 100 chars)")
    sb.add_argument("--thumb-title", default=None, help="Short thumbnail headline (<= 42 chars)")
    sb.add_argument("--minutes", type=float, default=60.0, help="Video duration in minutes (default: 60)")
    sb.add_argument("--pomodoro", action="store_true", help="Include 25/5 Pomodoro chimes & chapter timestamps")
    sb.add_argument("--burn-timer", action="store_true", help="Burn subtle Pomodoro badge onto video frames")
    sb.set_defaults(func=cmd_build)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
