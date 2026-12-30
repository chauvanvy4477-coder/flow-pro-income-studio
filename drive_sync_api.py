#!/usr/bin/env python3
"""
Google Drive API v3 Sync Helper for GitHub Actions
==================================================
Pulls clips uploaded to `Flow-Pro-Studio/01-Inbox-Clips` on Google Drive
and pushes finished CSVs, Gumroad ZIP packs, and YouTube packages back to
`02-Ready-Stock-And-Packs` and `03-Ready-YouTube`.

Uses `GDRIVE_TOKEN_JSON` environment variable (OAuth2 token JSON) in CI/CD.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/drive.file", "https://www.googleapis.com/auth/drive.readonly"]
BASE_DIR = Path(__file__).resolve().parent
DRIVE_CONFIG_PATH = BASE_DIR / "drive_config.json"


def _get_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    raw = os.environ.get("GDRIVE_TOKEN_JSON")
    if not raw:
        raise RuntimeError("GDRIVE_TOKEN_JSON not configured.")
    creds = Credentials.from_authorized_user_info(json.loads(raw), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("drive", "v3", credentials=creds)


def cmd_pull(args: argparse.Namespace) -> int:
    if not os.environ.get("GDRIVE_TOKEN_JSON"):
        print("[Skip] GDRIVE_TOKEN_JSON not set — skipping Drive pull.")
        return 0
    from googleapiclient.http import MediaIoBaseDownload

    cfg = json.loads(DRIVE_CONFIG_PATH.read_text(encoding="utf-8"))
    inbox_id = cfg["inbox_id"]
    out_dir = Path(args.inbox)
    out_dir.mkdir(parents=True, exist_ok=True)

    svc = _get_service()
    res = svc.files().list(
        q=f"'{inbox_id}' in parents and trashed = false",
        fields="files(id, name, mimeType)",
        pageSize=100,
    ).execute()

    count = 0
    for f in res.get("files", []):
        name = f["name"]
        if Path(name).suffix.lower() not in {".mp4", ".mov", ".m4v"}:
            continue
        dest = out_dir / name
        if dest.exists():
            continue
        req = svc.files().get_media(fileId=f["id"])
        with dest.open("wb") as fh:
            downloader = MediaIoBaseDownload(fh, req)
            done = False
            while not done:
                _, done = downloader.next_chunk()
        print(f"[Pulled] {name}")
        count += 1
    print(f"[OK] Pulled {count} new video(s) from Google Drive.")
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    if not os.environ.get("GDRIVE_TOKEN_JSON"):
        print("[Skip] GDRIVE_TOKEN_JSON not set — skipping Drive push.")
        return 0
    from googleapiclient.http import MediaFileUpload

    cfg = json.loads(DRIVE_CONFIG_PATH.read_text(encoding="utf-8"))
    svc = _get_service()

    def upload_dir(local_dir: Path, parent_id: str, exts: set[str]) -> int:
        if not local_dir.exists():
            return 0
        existing = svc.files().list(
            q=f"'{parent_id}' in parents and trashed = false",
            fields="files(id, name)",
            pageSize=200,
        ).execute()
        existing_names = {x["name"] for x in existing.get("files", [])}
        uploaded = 0
        for p in sorted(local_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts and p.name not in existing_names:
                media = MediaFileUpload(str(p), resumable=True)
                svc.files().create(
                    body={"name": p.name, "parents": [parent_id]},
                    media_body=media,
                    fields="id",
                ).execute()
                print(f"[Pushed] {p.name}")
                uploaded += 1
        return uploaded

    out_root = Path(args.output)
    n1 = upload_dir(out_root / "stock_ready", cfg["stock_ready_id"], {".csv", ".mp4"})
    n1b = upload_dir(out_root / "vecteezy_ready", cfg["stock_ready_id"], {".csv", ".mp4"})
    n1c = upload_dir(out_root / "motionelements_ready", cfg["stock_ready_id"], {".csv", ".zip"})
    n2 = upload_dir(out_root / "gumroad_packs", cfg["stock_ready_id"], {".zip", ".jpg", ".md"})
    n3 = upload_dir(out_root / "youtube", cfg["youtube_ready_id"], {".mp4", ".jpg", ".json"})
    print(f"[OK] Pushed {n1 + n1b + n1c + n2 + n3} new file(s) to Google Drive.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Google Drive API v3 sync for GitHub Actions")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("pull")
    sp.add_argument("--inbox", default=str(BASE_DIR / "inbox"))
    sp.set_defaults(func=cmd_pull)
    spu = sub.add_parser("push")
    spu.add_argument("--output", default=str(BASE_DIR / "output"))
    spu.set_defaults(func=cmd_push)
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
