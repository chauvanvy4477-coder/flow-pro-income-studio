#!/usr/bin/env python3
"""
Flow Pro Passive Income Studio
==============================
Automated production, QC, metadata CSV generation, seamless looping,
and Gumroad/Etsy digital pack builder for Google Flow (Google AI Pro).

Usage:
  python3 studio.py plan [--day N] [--track TRACK]
  python3 studio.py export-csv [--out output/stock]
  python3 studio.py inspect [--inbox inbox]
  python3 studio.py process [--inbox inbox] [--out output] [--keep-audio] [--loop-seconds 24]
  python3 studio.py youtube-loop <input.mp4> <output.mp4> [--minutes 60] [--audio track.mp3]
  python3 studio.py credit-log [--used-daily N] [--used-monthly M] [--reset-day]
  python3 studio.py drive-pull [--folder-name Flow-Pro-Inbox] [--inbox inbox]
  python3 studio.py drive-push [--folder-name Flow-Pro-Ready] [--source output]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = BASE_DIR / "catalog.json"
STATE_PATH = BASE_DIR / "credit_state.json"

ADOBE_CATEGORIES = {
    1: "Animals",
    2: "Buildings and Architecture",
    3: "Business",
    4: "Drinks",
    5: "The Environment",
    6: "States of Mind",
    7: "Food",
    8: "Graphic Resources",
    9: "Hobbies and Leisure",
    10: "Industry",
    11: "Landscapes",
    12: "Lifestyle",
    13: "People",
    14: "Plants and Flowers",
    15: "Culture and Religion",
    16: "Science",
    17: "Social Issues",
    18: "Sports",
    19: "Technology",
    20: "Transport",
    21: "Travel",
}


def load_catalog() -> dict[str, Any]:
    with CATALOG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def validate_catalog(catalog: dict[str, Any]) -> list[str]:
    """Strict validator matching Adobe Stock 2026 Contributor CSV rules."""
    errors: list[str] = []
    seen_filenames: set[str] = set()
    for item in catalog["items"]:
        fn = item["filename"]
        title = item["adobe_title"]
        kws = item["keywords"]
        cat = item["adobe_category"]

        if fn in seen_filenames:
            errors.append(f"[{item['id']}] Duplicate filename: {fn}")
        seen_filenames.add(fn)
        if len(fn) > 30:
            errors.append(f"[{item['id']}] Filename > 30 chars ({len(fn)}): {fn}")
        if len(title) > 70:
            errors.append(f"[{item['id']}] Title > 70 chars ({len(title)}): {title}")
        if "," in title:
            errors.append(f"[{item['id']}] Title contains comma (forbidden by Adobe Stock): {title}")
        if not (5 <= len(kws) <= 49):
            errors.append(f"[{item['id']}] Keywords count out of range (5..49): {len(kws)}")
        if len(set(k.lower().strip() for k in kws)) != len(kws):
            errors.append(f"[{item['id']}] Duplicate keywords detected")
        if cat not in ADOBE_CATEGORIES:
            errors.append(f"[{item['id']}] Invalid Adobe category: {cat}")
    return errors


def cmd_plan(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    cm = catalog["credit_model"]
    items = catalog["items"]

    if args.day is not None:
        items = [i for i in items if i["day"] == args.day]
    if args.track:
        items = [i for i in items if i["track"] == args.track]
    if args.next is not None:
        inbox = Path(args.inbox)
        existing: set[str] = set()
        if inbox.exists():
            for p in inbox.iterdir():
                if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".m4v"}:
                    existing.add(normalize_filename(p.name).lower())
        items = [i for i in items if i["filename"].lower() not in existing][: args.next]

    print("=" * 72)
    print(f"GOOGLE FLOW PRO — DAILY CREDIT MAXIMIZER ({cm['daily_credits']}/day + {cm['monthly_credits']}/month)")
    print("=" * 72)
    print("CRITICAL PRO SETTINGS BEFORE CLICKING GENERATE:")
    for note in cm["notes"]:
        print(f"  * {note}")
    print("-" * 72)

    if not items:
        print("No prompts match your filter.")
        return 0

    total_credits = sum(i["credits_cost"] for i in items)
    print(f"Showing {len(items)} clips | Estimated cost: {total_credits} credits\n")

    for item in items:
        cat_name = ADOBE_CATEGORIES.get(item["adobe_category"], "Unknown")
        print(f"[Day {item['day']:02d} | {item['id']}] Save as: {item['filename']}")
        print(f"  Track    : {item['track']} ({item['aspect_ratio']})")
        print(f"  Model    : {item['recommended_model']} (~{item['credits_cost']} credits)")
        print(f"  Stock Cat: {item['adobe_category']} - {cat_name}")
        if item.get("soundscape"):
            print(f"  Sound    : {item['soundscape']}")
        if item.get("youtube_theme"):
            print(f"  YouTube  : {item['youtube_theme']}")
        print(f"  Prompt   :\n    {item['flow_prompt']}\n")

    return 0


def write_adobe_csv(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(["Filename", "Title", "Keywords", "Category", "Releases"])
        for item in items:
            kw_str = ", ".join(item["keywords"][:49])
            writer.writerow([
                item["filename"],
                item["adobe_title"],
                kw_str,
                str(item["adobe_category"]),
                "",
            ])


def vecteezy_stem(filename: str) -> str:
    """Hyphenated stem without extension (matches reliably across Vecteezy Web & SFTP)."""
    return Path(filename).stem.replace("_", "-")


def motionelements_slug(title: str, fallback_filename: str) -> str:
    """Descriptive English hyphenated slug used as MotionElements ZIP & video title."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if len(slug) > 72:
        slug = slug[:72].rsplit("-", 1)[0]
    return slug or vecteezy_stem(fallback_filename)


def write_vecteezy_csv(path: Path, items: list[dict[str, Any]], license_type: str = "free") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(["Filename", "Title", "Description", "Keywords", "License"])
        for item in items:
            orientation = "horizontal" if item.get("aspect_ratio") == "16:9" else "vertical"
            dedup_kws: list[str] = []
            seen: set[str] = set()
            for kw in [*item["keywords"], "no people", orientation]:
                clean = kw.strip()
                low = clean.lower()
                if clean and low not in seen:
                    seen.add(low)
                    dedup_kws.append(clean)
            kw_str = ", ".join(dedup_kws[:45])
            writer.writerow([
                vecteezy_stem(item["filename"]),
                item["adobe_title"][:120],
                f"{item['adobe_title']}. Smooth 1080p AI-generated commercial stock motion footage.",
                kw_str,
                license_type.lower(),
            ])


def write_motionelements_csv(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(["ZipFilename", "Title", "Description", "Keywords", "AspectRatio", "AI_Generated"])
        for item in items:
            slug = motionelements_slug(item["adobe_title"], item["filename"])
            writer.writerow([
                f"{slug}.zip",
                item["adobe_title"],
                f"{item['adobe_title']}. High-definition 1080p AI-generated commercial motion footage.",
                ", ".join(item["keywords"][:49]),
                item["aspect_ratio"],
                "Yes",
            ])


def cmd_export_csv(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    errors = validate_catalog(catalog)
    if errors:
        print("CATALOG VALIDATION FAILED:")
        for e in errors:
            print("  -", e)
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Clean up obsolete Pond5 export if still present
    (out_dir / "pond5_all.csv").unlink(missing_ok=True)

    all_items = catalog["items"]
    adobe_all = out_dir / "adobe_stock_all.csv"
    vecteezy_all = out_dir / "vecteezy_all.csv"
    me_all = out_dir / "motionelements_all.csv"
    write_adobe_csv(adobe_all, all_items)
    write_vecteezy_csv(vecteezy_all, all_items)
    write_motionelements_csv(me_all, all_items)

    print(f"[OK] Validated {len(all_items)} items (0 Adobe Stock CSV errors).")
    print(f"[OK] Exported {adobe_all}")
    print(f"[OK] Exported {vecteezy_all}")
    print(f"[OK] Exported {me_all}")

    for track_key in catalog["tracks"]:
        track_items = [i for i in all_items if i["track"] == track_key]
        track_csv = out_dir / f"adobe_stock_{track_key}.csv"
        write_adobe_csv(track_csv, track_items)
        print(f"[OK] Exported {track_csv} ({len(track_items)} rows)")

    return 0


def probe_video(video_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    vstream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    astream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not vstream:
        raise RuntimeError(f"No video stream found in {video_path}")

    width = int(vstream.get("width", 0))
    height = int(vstream.get("height", 0))
    duration = float(data.get("format", {}).get("duration") or vstream.get("duration") or 0.0)
    fps_parts = str(vstream.get("r_frame_rate", "0/1")).split("/")
    fps = float(fps_parts[0]) / float(fps_parts[1]) if len(fps_parts) == 2 and float(fps_parts[1]) else 0.0

    return {
        "filename": video_path.name,
        "width": width,
        "height": height,
        "duration": round(duration, 2),
        "fps": round(fps, 2),
        "codec": vstream.get("codec_name", "unknown"),
        "has_audio": astream is not None,
        "size_mb": round(video_path.stat().st_size / (1024 * 1024), 2),
    }


def evaluate_qc(info: dict[str, Any], catalog_item: dict[str, Any] | None) -> tuple[str, list[str]]:
    issues: list[str] = []
    short_side = min(info["width"], info["height"])
    long_side = max(info["width"], info["height"])

    if short_side < 1080 or long_side < 1920:
        issues.append(
            f"Resolution {info['width']}x{info['height']} < Full HD 1080p "
            "(Use Flow Pro's FREE 1080p Upscale before downloading!)"
        )
    if info["duration"] < 4.5:
        issues.append(f"Duration {info['duration']}s < 5s Adobe Stock minimum")
    if info["duration"] > 60.0:
        issues.append(f"Duration {info['duration']}s > 60s Adobe Stock maximum")

    if catalog_item:
        ar = catalog_item["aspect_ratio"]
        if ar == "16:9" and info["width"] < info["height"]:
            issues.append("Expected 16:9 horizontal, got vertical")
        elif ar == "9:16" and info["height"] < info["width"]:
            issues.append("Expected 9:16 vertical, got horizontal")
    else:
        issues.append("Filename not matched in catalog.json (rename to catalog filename for CSV auto-match)")

    if not issues:
        return "PASS", []
    severe = any("< Full HD" in x or "< 5s" in x or "> 60s" in x for x in issues)
    return ("FAIL" if severe else "WARN"), issues


def normalize_filename(name: str) -> str:
    """Normalize accidental Windows double extensions like foo.mp4.mp4 -> foo.mp4."""
    lower = name.lower()
    for ext in (".mp4.mp4", ".mov.mov", ".mov.mp4", ".mp4.mov"):
        if lower.endswith(ext):
            return name[: -len(ext)] + ".mp4"
    return name


def cmd_inspect(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    by_name = {i["filename"]: i for i in catalog["items"]}
    inbox = Path(args.inbox)
    if not inbox.exists():
        print(f"Inbox folder does not exist yet: {inbox}")
        return 0

    videos = sorted(
        p for p in inbox.iterdir() if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".m4v"}
    )
    if not videos:
        print(f"No video files found in {inbox}. Drop your Flow 1080p downloads there!")
        return 0

    print(f"QC Report for {len(videos)} clip(s) in {inbox}:")
    print("-" * 72)
    pass_count = 0
    for vp in videos:
        info = probe_video(vp)
        norm_name = normalize_filename(vp.name)
        status, issues = evaluate_qc(info, by_name.get(norm_name))
        if status == "PASS":
            pass_count += 1
        print(
            f"[{status:4s}] {norm_name:30s} | {info['width']}x{info['height']} "
            f"| {info['duration']:5.2f}s | {info['fps']:5.2f}fps | {info['codec']} | {info['size_mb']} MB"
        )
        for iss in issues:
            print(f"       -> {iss}")
    print("-" * 72)
    print(f"Summary: {pass_count}/{len(videos)} PASS")
    return 0


def run_ffmpeg(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{res.stderr[-1000:]}")


def build_seamless_loop(src: Path, dst: Path, target_seconds: int = 24, fade_sec: float = 1.0) -> None:
    """
    Create a smooth crossfaded looping clip from an ambient clip.
    Splits clip into tail+head crossfade so start and end blend seamlessly,
    then repeats cleanly to reach target_seconds.
    """
    info = probe_video(src)
    dur = info["duration"]
    fade = min(fade_sec, max(0.3, dur / 4.0))
    body_dur = max(1.0, dur - fade)

    tmp_unit = dst.with_suffix(".unit.mp4")
    # Make a single seamlessly loopable unit by crossfading the tail onto the head
    filter_complex = (
        f"[0:v]split=2[a][b];"
        f"[a]trim=start={fade:.3f},setpts=PTS-STARTPTS[main];"
        f"[b]trim=start=0:end={fade:.3f},setpts=PTS-STARTPTS[head];"
        f"[main][head]xfade=transition=fade:duration={fade:.3f}:offset={body_dur - fade:.3f},"
        f"format=yuv420p[v]"
    )
    if body_dur <= fade + 0.2:
        # Clip too short for split-xfade; just copy normalized unit
        shutil.copy2(src, tmp_unit)
    else:
        run_ffmpeg([
            "ffmpeg", "-y", "-i", str(src),
            "-filter_complex", filter_complex,
            "-map", "[v]",
            "-c:v", "libx264", "-crf", "18", "-preset", "fast",
            "-an", "-movflags", "+faststart",
            str(tmp_unit),
        ])

    unit_dur = probe_video(tmp_unit)["duration"]
    loops = max(1, math.ceil(target_seconds / max(unit_dur, 0.5))) - 1

    run_ffmpeg([
        "ffmpeg", "-y",
        "-stream_loop", str(loops),
        "-i", str(tmp_unit),
        "-t", str(target_seconds),
        "-c", "copy",
        "-movflags", "+faststart",
        str(dst),
    ])
    tmp_unit.unlink(missing_ok=True)


def build_preview_grid(video_paths: list[Path], out_jpg: Path) -> None:
    """Create a sleek preview contact sheet (1 frame per clip) for Gumroad/Etsy cover."""
    if not video_paths:
        return
    tmp_frames: list[Path] = []
    tmp_dir = out_jpg.parent / "_tmp_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        selected = video_paths[:9]
        for idx, vp in enumerate(selected):
            frame_path = tmp_dir / f"f_{idx:02d}.jpg"
            run_ffmpeg([
                "ffmpeg", "-y", "-ss", "1.0", "-i", str(vp),
                "-frames:v", "1", "-vf", "scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2:color=black",
                str(frame_path),
            ])
            tmp_frames.append(frame_path)

        cols = min(3, len(tmp_frames))
        rows = math.ceil(len(tmp_frames) / cols)
        run_ffmpeg([
            "ffmpeg", "-y",
            "-framerate", "1",
            "-i", str(tmp_dir / "f_%02d.jpg"),
            "-vf", f"tile={cols}x{rows}:padding=8:color=0x111827",
            "-frames:v", "1",
            str(out_jpg),
        ])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def write_pack_docs(pack_dir: Path, track_key: str, track_meta: dict[str, Any], included_items: list[dict[str, Any]]) -> tuple[Path, Path]:
    license_path = pack_dir / "LICENSE.txt"
    license_text = f"""STANDARD COMMERCIAL LICENSE — FLOW PRO STUDIO PACK
==================================================
Product: {track_meta['pack_title']}

YOU MAY:
- Use these video clips in unlimited commercial & personal projects (YouTube, TikTok, Instagram Reels, client ads, websites, presentations, streams).
- Edit, crop, color grade, loop, and add overlays/text/music.

YOU MAY NOT:
- Resell, redistribute, or repackage the raw video files as stock footage or competing digital clip packs.
- Claim exclusive copyright ownership over raw AI-generated footage or use it to train AI models.
"""
    license_path.write_text(license_text, encoding="utf-8")

    sales_path = pack_dir / "SALES_COPY.md"
    bullets = "\n".join(f"- **{i['filename']}** — {i['adobe_title']}" for i in included_items)
    sales_text = f"""# {track_meta['pack_title']}

**Suggested Gumroad / Etsy Price:** ${track_meta['pack_price_usd']}

## Headline
Elevate your videos instantly with {len(included_items)} crisp 1080p cinematic clips — ready to drop into CapCut, Premiere Pro, DaVinci Resolve, or Canva.

## What's Included
- **{len(included_items)} Full HD 1080p MP4 clips** ({track_meta['aspect_ratio']}, H.264)
- Clean, distraction-free framing with **zero logos, zero text, and zero awkward faces**
- **Standard Commercial License** for YouTube, Reels, TikTok, client ads & brand websites
- Instant digital download (ZIP)

## Clip List
{bullets}

## Suggested Gumroad / Etsy Tags
motion backgrounds, aesthetic broll, faceless reels pack, 1080p stock video, content creator bundle, video editing assets, youtube backgrounds, commercial broll
"""
    sales_path.write_text(sales_text, encoding="utf-8")
    return license_path, sales_path


def cmd_process(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    by_name = {i["filename"]: i for i in catalog["items"]}

    inbox = Path(args.inbox)
    out_root = Path(args.out)
    stock_dir = out_root / "stock_ready"
    vecteezy_dir = out_root / "vecteezy_ready"
    me_dir = out_root / "motionelements_ready"
    loops_dir = out_root / "seamless_loops"
    packs_dir = out_root / "gumroad_packs"

    if not inbox.exists():
        print(f"Inbox folder not found: {inbox}")
        return 1

    videos = sorted(
        p for p in inbox.iterdir() if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".m4v"}
    )
    if not videos:
        print(f"No clips found in {inbox}. Nothing to process.")
        return 0

    stock_dir.mkdir(parents=True, exist_ok=True)
    vecteezy_dir.mkdir(parents=True, exist_ok=True)
    me_dir.mkdir(parents=True, exist_ok=True)
    loops_dir.mkdir(parents=True, exist_ok=True)
    packs_dir.mkdir(parents=True, exist_ok=True)

    # Clean up obsolete Pond5 batch CSV if still present
    (stock_dir / "pond5_batch.csv").unlink(missing_ok=True)

    processed_by_track: dict[str, list[tuple[Path, dict[str, Any]]]] = {}
    matched_items: list[dict[str, Any]] = []

    for vp in videos:
        info = probe_video(vp)
        norm_name = normalize_filename(vp.name)
        item = by_name.get(norm_name)
        status, issues = evaluate_qc(info, item)
        print(f"Processing {norm_name} ({info['width']}x{info['height']}, {info['duration']}s) -> QC: {status}")
        for iss in issues:
            print(f"  [Note] {iss}")
        if status == "FAIL" and not args.include_failed:
            print("  [Skipped] Clip failed QC (pass --include-failed to force include).")
            continue

        norm_stem = Path(norm_name).stem
        out_mp4 = stock_dir / f"{norm_stem}.mp4"
        ff_cmd = [
            "ffmpeg", "-y", "-i", str(vp),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "fast",
            "-movflags", "+faststart",
        ]
        if args.keep_audio:
            ff_cmd += ["-c:a", "aac", "-b:a", "192k"]
        else:
            ff_cmd += ["-an"]
        ff_cmd.append(str(out_mp4))
        run_ffmpeg(ff_cmd)

        if item:
            matched_items.append(item)
            processed_by_track.setdefault(item["track"], []).append((out_mp4, item))
            agency_src = out_mp4
            if item["track"] == "ambient_loops" or args.all_loops:
                loop_out = loops_dir / f"{norm_stem}_loop{args.loop_seconds}s.mp4"
                build_seamless_loop(out_mp4, loop_out, target_seconds=args.loop_seconds)
                agency_src = loop_out
                print(f"  [OK] Built seamless loop: {loop_out.name}")

            # Vecteezy: hyphenated filename (matches both Web & SFTP) using 24s loop when available
            vec_mp4 = vecteezy_dir / f"{vecteezy_stem(item['filename'])}.mp4"
            shutil.copy2(agency_src, vec_mp4)
            print(f"  [OK] Vecteezy ready: {vec_mp4.name}")

            # MotionElements: per-clip descriptive English hyphenated ZIP archive
            me_slug = motionelements_slug(item["adobe_title"], item["filename"])
            me_zip = me_dir / f"{me_slug}.zip"
            with zipfile.ZipFile(me_zip, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.write(agency_src, arcname=f"{me_slug}.mp4")
            print(f"  [OK] MotionElements ready: {me_zip.name}")

    # Export matched Adobe Stock, Vecteezy & MotionElements CSVs for THIS exact batch
    if matched_items:
        write_adobe_csv(stock_dir / "adobe_stock_batch.csv", matched_items)
        write_vecteezy_csv(vecteezy_dir / "vecteezy_batch.csv", matched_items)
        write_motionelements_csv(me_dir / "motionelements_batch.csv", matched_items)
        print(
            f"[OK] Generated batch CSVs for {len(matched_items)} matched clips "
            f"in {stock_dir}, {vecteezy_dir}, and {me_dir}"
        )

    # Build Gumroad/Etsy digital packs per track
    for track_key, pairs in processed_by_track.items():
        track_meta = catalog["tracks"][track_key]
        tdir = packs_dir / track_key
        tdir.mkdir(parents=True, exist_ok=True)
        clip_paths = [p for p, _ in pairs]
        clip_items = [it for _, it in pairs]

        preview_jpg = tdir / f"{track_key}_preview_grid.jpg"
        build_preview_grid(clip_paths, preview_jpg)
        license_path, sales_path = write_pack_docs(tdir, track_key, track_meta, clip_items)

        zip_path = tdir / f"{track_key}_pack_1080p.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for cp in clip_paths:
                zf.write(cp, arcname=f"clips/{cp.name}")
            zf.write(license_path, arcname="LICENSE.txt")
        print(f"[OK] Built Gumroad/Etsy pack: {zip_path} + {preview_jpg.name} + {sales_path.name}")

    return 0


def cmd_youtube_loop(args: argparse.Namespace) -> int:
    src = Path(args.input)
    dst = Path(args.output)
    dst.parent.mkdir(parents=True, exist_ok=True)
    target_sec = int(args.minutes * 60)

    # First make a seamless 30s master unit
    master_unit = dst.with_suffix(".master.mp4")
    build_seamless_loop(src, master_unit, target_seconds=min(30, target_sec))
    unit_dur = probe_video(master_unit)["duration"]
    loops = max(1, math.ceil(target_sec / max(unit_dur, 0.5))) - 1

    cmd = ["ffmpeg", "-y", "-stream_loop", str(loops), "-i", str(master_unit)]
    if args.audio:
        cmd += ["-stream_loop", "-1", "-i", str(args.audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-c", "copy"]
    cmd += ["-t", str(target_sec), "-movflags", "+faststart", str(dst)]
    run_ffmpeg(cmd)
    master_unit.unlink(missing_ok=True)

    final_info = probe_video(dst)
    print(f"[OK] YouTube loop ready: {dst} ({final_info['duration']}s, {final_info['size_mb']} MB)")
    return 0


def cmd_credit_log(args: argparse.Namespace) -> int:
    today = dt.date.today().isoformat()
    month = today[:7]
    if STATE_PATH.exists():
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    else:
        state = {
            "month": month,
            "monthly_limit": 1000,
            "monthly_used": 0,
            "daily_limit": 50,
            "last_day": today,
            "daily_used": 0,
            "history": [],
        }

    if state["month"] != month:
        state["month"] = month
        state["monthly_used"] = 0
    if state["last_day"] != today or args.reset_day:
        state["last_day"] = today
        state["daily_used"] = 0

    if args.used_daily:
        state["daily_used"] += args.used_daily
    if args.used_monthly:
        state["monthly_used"] += args.used_monthly
    if args.used_daily or args.used_monthly:
        state["history"].append({
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "used_daily": args.used_daily,
            "used_monthly": args.used_monthly,
        })

    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")

    rem_daily = max(0, state["daily_limit"] - state["daily_used"])
    rem_monthly = max(0, state["monthly_limit"] - state["monthly_used"])
    print(f"Google Flow Pro Credit Tracker ({today}):")
    print(f"  Daily Credits  : {state['daily_used']:4d} / {state['daily_limit']} used  -> {rem_daily} remaining today (resets in 24h, use it!)")
    print(f"  Monthly Credits: {state['monthly_used']:4d} / {state['monthly_limit']} used  -> {rem_monthly} remaining this month")
    print(f"  Clips possible today with daily pool alone: ~{rem_daily // 24} Omni Flash 1080p clips OR ~{rem_daily // 10} Veo 3.1 Lite clips")
    return 0


def _find_drive_folder_id(folder_name: str) -> str | None:
    res = subprocess.run(
        ["gdrive", "readonly", "search", "--name-exact", folder_name, "--type", "folder", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout or "[]")
    items = data if isinstance(data, list) else data.get("files", [])
    if items:
        return items[0]["id"]
    return None


def cmd_drive_pull(args: argparse.Namespace) -> int:
    folder_id = _find_drive_folder_id(args.folder_name)
    if not folder_id:
        print(f"Google Drive folder '{args.folder_name}' not found. Create it in Drive or pass --folder-name.")
        return 1
    inbox = Path(args.inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["gdrive", "readonly", "ls", folder_id, "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout or "[]")
    files = data if isinstance(data, list) else data.get("files", [])
    downloaded = 0
    for f in files:
        name = f.get("name", "")
        if Path(name).suffix.lower() in {".mp4", ".mov", ".m4v"}:
            out_path = inbox / name
            if not out_path.exists():
                subprocess.run(["gdrive", "readonly", "download", f["id"], "--out", str(out_path)], check=True)
                print(f"[Downloaded] {name}")
                downloaded += 1
    print(f"[OK] Pulled {downloaded} new video(s) from Drive '{args.folder_name}' into {inbox}")
    return 0


def cmd_drive_push(args: argparse.Namespace) -> int:
    folder_id = _find_drive_folder_id(args.folder_name)
    if not folder_id:
        res = subprocess.run(["gdrive", "mutate", "mkdir", args.folder_name], capture_output=True, text=True, check=True)
        folder_id = _find_drive_folder_id(args.folder_name)
        print(f"[Created Drive folder] {args.folder_name} ({folder_id})")

    src = Path(args.source)
    uploaded = 0
    for p in sorted(src.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".csv", ".zip", ".jpg", ".md"}:
            subprocess.run(["gdrive", "mutate", "upload", str(p), "--parent", folder_id], check=True)
            print(f"[Uploaded] {p.name}")
            uploaded += 1
    print(f"[OK] Pushed {uploaded} deliverable file(s) to Drive folder '{args.folder_name}'")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Flow Pro Passive Income Studio")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("plan", help="Show daily Pro credit plan & copy-paste Flow prompts")
    sp.add_argument("--day", type=int, default=None, help="Filter by day number (1..20)")
    sp.add_argument("--track", choices=["graphic_3d", "aesthetic_broll", "ambient_loops"], default=None)
    sp.add_argument("--next", type=int, default=None, help="Show the next N prompts not yet in inbox/")
    sp.add_argument("--inbox", default=str(BASE_DIR / "inbox"), help="Inbox directory checked by --next")
    sp.set_defaults(func=cmd_plan)

    sc = sub.add_parser("export-csv", help="Validate catalog & export Adobe Stock + Vecteezy + MotionElements CSVs")
    sc.add_argument("--out", default=str(BASE_DIR / "output" / "stock_csv"))
    sc.set_defaults(func=cmd_export_csv)

    si = sub.add_parser("inspect", help="Run FFprobe quality control on downloaded Flow clips")
    si.add_argument("--inbox", default=str(BASE_DIR / "inbox"))
    si.set_defaults(func=cmd_inspect)

    spr = sub.add_parser("process", help="Normalize clips, create seamless loops, CSVs & Gumroad/Etsy packs")
    spr.add_argument("--inbox", default=str(BASE_DIR / "inbox"))
    spr.add_argument("--out", default=str(BASE_DIR / "output"))
    spr.add_argument("--keep-audio", action="store_true", help="Keep original audio track instead of stripping")
    spr.add_argument("--loop-seconds", type=int, default=24, help="Duration for seamless ambient loops")
    spr.add_argument("--all-loops", action="store_true", help="Build seamless loops for all tracks")
    spr.add_argument("--include-failed", action="store_true", help="Force process clips that failed 1080p/duration QC")
    spr.set_defaults(func=cmd_process)

    sy = sub.add_parser("youtube-loop", help="Render a long 1-hour ambient YouTube video from 1 Flow clip")
    sy.add_argument("input", help="Source Flow 1080p MP4 clip")
    sy.add_argument("output", help="Target YouTube MP4 file")
    sy.add_argument("--minutes", type=float, default=60.0, help="Target duration in minutes (default: 60)")
    sy.add_argument("--audio", default=None, help="Optional royalty-free MP3/WAV ambient audio to loop")
    sy.set_defaults(func=cmd_youtube_loop)

    sl = sub.add_parser("credit-log", help="Track daily (50) and monthly (1,000) Google Flow Pro credits")
    sl.add_argument("--used-daily", type=int, default=0)
    sl.add_argument("--used-monthly", type=int, default=0)
    sl.add_argument("--reset-day", action="store_true")
    sl.set_defaults(func=cmd_credit_log)

    sdp = sub.add_parser("drive-pull", help="Pull new Flow clips from a Google Drive folder into inbox/")
    sdp.add_argument("--folder-name", default="Flow-Pro-Inbox")
    sdp.add_argument("--inbox", default=str(BASE_DIR / "inbox"))
    sdp.set_defaults(func=cmd_drive_pull)

    sdpu = sub.add_parser("drive-push", help="Push finished CSVs, preview grids & Gumroad ZIP packs to Drive")
    sdpu.add_argument("--folder-name", default="Flow-Pro-Ready")
    sdpu.add_argument("--source", default=str(BASE_DIR / "output"))
    sdpu.set_defaults(func=cmd_drive_push)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
