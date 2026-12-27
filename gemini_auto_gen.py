#!/usr/bin/env python3
"""
Official Gemini / Veo API Video Auto-Generator (Google GenAI SDK)
=================================================================
Uses the monthly Gemini API credits included with Google AI Pro
(claimed at https://aistudio.google.com) via the official `google-genai` SDK.

Unlike the Google Flow consumer web UI (which has no API), Gemini API credits
can be called 100% automatically on a daily GitHub Actions schedule!

Usage:
  export GEMINI_API_KEY="your-key-from-ai-studio"
  python3 gemini_auto_gen.py --day 1 --out-dir inbox --max-clips 1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = BASE_DIR / "catalog.json"


def generate_via_genai(prompt: str, aspect_ratio: str, out_path: Path, model: str) -> None:
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        print("Install google-genai first: pip install google-genai", file=sys.stderr)
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    client = genai.Client(api_key=api_key)
    print(f"[API] Requesting video generation ({model}, {aspect_ratio})...")
    operation = client.models.generate_videos(
        model=model,
        prompt=prompt,
        config=types.GenerateVideosConfig(
            aspect_ratio=aspect_ratio,
            number_of_videos=1,
            duration_seconds=8,
        ),
    )

    deadline = time.time() + 600
    while not operation.done:
        if time.time() > deadline:
            raise TimeoutError("Video generation timed out after 10 minutes.")
        print("  Waiting for Google GenAI video render (15s)...")
        time.sleep(15)
        operation = client.operations.get(operation)

    if not operation.response or not operation.response.generated_videos:
        raise RuntimeError(f"API returned no generated video: {operation}")

    video = operation.response.generated_videos[0]
    client.files.download(file=video.video)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    video.video.save(str(out_path))
    print(f"[OK] Saved API-generated video to {out_path}")


def main() -> int:
    p = argparse.ArgumentParser(description="Auto-generate Flow catalog clips via official Google GenAI API")
    p.add_argument("--day", type=int, default=None, help="Specific catalog day (1..15); defaults to day-of-month mod 15")
    p.add_argument("--out-dir", default=str(BASE_DIR / "inbox"))
    p.add_argument("--max-clips", type=int, default=1, help="Max clips to generate per run to protect API budget")
    p.add_argument("--model", default=os.environ.get("GEMINI_VIDEO_MODEL", "veo-3.1-generate-preview"))
    args = p.parse_args()

    if not os.environ.get("GEMINI_API_KEY"):
        print("[Skip] GEMINI_API_KEY not set — skipping API auto-generation.")
        return 0

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    day = args.day
    if day is None:
        import datetime as dt
        day = ((dt.date.today().day - 1) % 15) + 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    candidates = [i for i in catalog["items"] if i["day"] == day]
    generated = 0
    for item in candidates:
        if generated >= args.max_clips:
            break
        target = out_dir / item["filename"]
        if target.exists():
            print(f"[Skip] Already exists: {target.name}")
            continue
        try:
            generate_via_genai(item["flow_prompt"], item["aspect_ratio"], target, args.model)
            generated += 1
        except Exception as exc:
            print(f"[Warn] Generation failed for {item['id']}: {exc}", file=sys.stderr)
            return 1

    print(f"[Done] Generated {generated} clip(s) for Day {day:02d}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
