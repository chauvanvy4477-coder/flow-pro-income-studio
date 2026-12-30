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


def _build_chord_pad_expr(soundscape: str, detune_hz: float = 0.0) -> str:
    """
    Build an FFmpeg aevalsrc expression for a smooth 30-second looping 4-chord ambient pad.
    100% procedural and copyright-free (zero Content ID risk).
    """
    progressions: dict[str, tuple[float, list[tuple[float, ...]]]] = {
        # Warm cozy cafe lo-fi: Fmaj7 -> Em7 -> Dm9 -> Cmaj7
        "rain": (
            130.81,
            [
                (174.61, 220.00, 261.63, 329.63),
                (164.81, 196.00, 246.94, 293.66),
                (146.83, 174.61, 261.63, 329.63),
                (130.81, 164.81, 196.00, 246.94),
            ],
        ),
        # Deep space cosmic ambient: Dadd9 -> Bm7 -> Gmaj7 -> Asus4
        "focus": (
            73.42,
            [
                (146.83, 220.00, 329.63, 369.99),
                (123.47, 185.00, 220.00, 293.66),
                (98.00, 146.83, 185.00, 246.94),
                (110.00, 164.81, 220.00, 293.66),
            ],
        ),
        # Cozy cabin hearth: Gmaj7 -> Em7 -> Cmaj7 -> D6
        "fireplace": (
            98.00,
            [
                (98.00, 123.47, 146.83, 185.00),
                (82.41, 98.00, 123.47, 146.83),
                (130.81, 164.81, 196.00, 246.94),
                (146.83, 185.00, 220.00, 246.94),
            ],
        ),
        # Calm coastal dusk: Am9 -> Fmaj7 -> Cmaj7 -> G6
        "ocean": (
            110.00,
            [
                (110.00, 130.81, 164.81, 246.94),
                (87.31, 130.81, 164.81, 220.00),
                (130.81, 196.00, 246.94, 329.63),
                (98.00, 146.83, 164.81, 246.94),
            ],
        ),
    }
    drone_hz, chords = progressions.get(soundscape, progressions["focus"])
    # Continuous soft root drone prevents silence dips between chord swells
    d_hz = drone_hz + (detune_hz * 0.4)
    drone = f"0.11*sin(2*PI*{d_hz:.2f}*t)+0.045*sin(2*PI*{d_hz * 2.0:.2f}*t)"

    # Smooth 7.5s chord cycle -> exact 30s harmonic period
    env = "sin(PI*mod(t,7.5)/7.5)*sin(PI*mod(t,7.5)/7.5)"
    chord_terms: list[str] = []
    for idx, freqs in enumerate(chords):
        start = idx * 7.5
        end = (idx + 1) * 7.5
        tones = "+".join(
            f"{w:.3f}*sin(2*PI*{f + detune_hz * (0.5 + 0.15 * n):.2f}*t)"
            for n, (f, w) in enumerate(zip(freqs, (0.28, 0.24, 0.22, 0.18)))
        )
        # Add subtle shimmer overtone for cosmic focus track
        if soundscape == "focus":
            shimmer_f = freqs[-1] * 2.0 + detune_hz
            tones += f"+0.05*sin(2*PI*{shimmer_f:.2f}*t)*(0.5+0.5*sin(2*PI*0.2*t))"
        chord_terms.append(f"between(mod(t,30),{start:.1f},{end:.1f})*({tones})")

    raw_expr = f"({drone})+({env})*0.52*({'+'.join(chord_terms)})"
    # Escape commas inside FFmpeg filtergraph expressions
    return raw_expr.replace(",", r"\,")


def generate_ambient_audio(out_m4a: Path, duration_sec: int, soundscape: str, pomodoro: bool) -> None:
    """
    Generate a 100% copyright-free stereo ambient music + natural soundscape bed
    using FFmpeg audio synthesis, loudness-normalized to comfortable listening level
    (-18 LUFS / ~-18 dB mean, <= -2 dB true peak). Zero Content ID risk for YPP.
    """
    bed_sec = min(30, max(10, duration_sec))
    pad_dur = bed_sec + 6 if bed_sec == 30 else bed_sec
    trim_clause = (
        f"atrim=start=3:end={3 + bed_sec},asetpts=PTS-STARTPTS,"
        if pad_dur > bed_sec
        else ""
    )

    expr_l = _build_chord_pad_expr(soundscape, detune_hz=0.0)
    expr_r = _build_chord_pad_expr(soundscape, detune_hz=0.35)

    if soundscape == "rain":
        tex_filt = (
            f"anoisesrc=color=pink:duration={pad_dur}:sample_rate=44100:amplitude=0.16[p];"
            f"anoisesrc=color=brown:duration={pad_dur}:sample_rate=44100:amplitude=0.22[b];"
            f"[p]bandpass=f=1800:width_type=h:w=2200,lowpass=f=5000[r1];"
            f"[b]lowpass=f=380[r2];"
            f"[r1][r2]amix=inputs=2:duration=shortest:normalize=0,"
            f"pan=stereo|c0=0.85*c0|c1=0.80*c0,volume=0.85[tex];"
        )
        pad_gain = "0.78"
    elif soundscape == "fireplace":
        tex_filt = (
            f"anoisesrc=color=brown:duration={pad_dur}:sample_rate=44100:amplitude=0.24[b];"
            f"anoisesrc=color=pink:duration={pad_dur}:sample_rate=44100:amplitude=0.09[c];"
            f"[b]lowpass=f=240[warm];"
            f"[c]highpass=f=1600,lowpass=f=4600,tremolo=f=6.5:d=0.85[crackle];"
            f"[warm][crackle]amix=inputs=2:duration=shortest:normalize=0,"
            f"pan=stereo|c0=0.85*c0|c1=0.82*c0,volume=0.80[tex];"
        )
        pad_gain = "0.78"
    elif soundscape == "ocean":
        tex_filt = (
            f"anoisesrc=color=brown:duration={pad_dur}:sample_rate=44100:amplitude=0.22[b];"
            f"anoisesrc=color=pink:duration={pad_dur}:sample_rate=44100:amplitude=0.10[p];"
            f"[b]lowpass=f=450[deep];"
            f"[p]bandpass=f=900:width_type=h:w=1100[foam];"
            f"[deep][foam]amix=inputs=2:duration=shortest:normalize=0,tremolo=f=0.125:d=0.65,"
            f"pan=stereo|c0=0.85*c0|c1=0.80*c0,volume=0.80[tex];"
        )
        pad_gain = "0.78"
    else:
        # "focus": Cosmic velvety air softly supporting the harmonic stardust pad
        tex_filt = (
            f"anoisesrc=color=brown:duration={pad_dur}:sample_rate=44100:amplitude=0.12[b];"
            f"anoisesrc=color=pink:duration={pad_dur}:sample_rate=44100:amplitude=0.05[p];"
            f"[b]lowpass=f=280[deep];"
            f"[p]lowpass=f=1100[air];"
            f"[deep][air]amix=inputs=2:duration=shortest:normalize=0,"
            f"pan=stereo|c0=0.75*c0|c1=0.72*c0,volume=0.55[tex];"
        )
        pad_gain = "0.95"

    filt = (
        f"aevalsrc='{expr_l}|{expr_r}':s=44100:d={pad_dur},"
        f"lowpass=f=2400,volume={pad_gain},"
        f"aecho=0.8:0.85:280|460:0.30|0.20[pad];"
        f"{tex_filt}"
        f"[pad][tex]amix=inputs=2:duration=shortest:normalize=0,"
        f"{trim_clause}"
        f"afade=t=in:st=0:d=0.06,afade=t=out:st={bed_sec - 0.06:.2f}:d=0.06,"
        f"loudnorm=I=-18:TP=-2.0:LRA=7,alimiter=limit=0.90[out]"
    )

    # Encode 30-second stereo AAC music+soundscape bed once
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
        # Build one 30s segment mixing a warm harmonic 528Hz+1056Hz bell chime at t=0s
        run_cmd([
            "ffmpeg", "-y", "-i", str(bed_m4a),
            "-filter_complex",
            "sine=f=528:d=2.6:sample_rate=44100,volume=0.30[b1];"
            "sine=f=1056:d=2.0:sample_rate=44100,volume=0.09[b2];"
            "[b1][b2]amix=inputs=2:duration=first:normalize=0,"
            "afade=t=in:st=0:d=0.02,afade=t=out:st=0.25:d=2.35,"
            "pan=stereo|c0=c0|c1=c0[c];"
            "[0:a][c]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.92[out]",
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
        f"Custom copyright-free ambient music and {args.soundscape} soundscape paired with serene AI-crafted visuals.\n\n"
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
