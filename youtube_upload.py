#!/usr/bin/env python3
"""
Official YouTube Data API v3 Uploader (OAuth2)
==============================================
Uploads videos created by youtube_factory.py using Google's official
YouTube Data API v3, including custom thumbnail and mandatory 2026
synthetic media disclosure (`containsSyntheticMedia: True`).

One-time setup (on your computer):
  1. In Google Cloud Console, enable "YouTube Data API v3".
  2. Create an OAuth 2.0 Desktop App credential and download `client_secrets.json`.
  3. Install dependencies:
       pip install google-api-python-client google-auth-oauthlib google-auth-httplib2
  4. Run once interactively to authorize your YouTube channel and save `youtube_token.json`:
       python3 youtube_upload.py auth --secrets client_secrets.json --token youtube_token.json
  5. Upload any video package built by youtube_factory.py:
       python3 youtube_upload.py upload \
         --meta output/youtube/cabin_focus/metadata.json \
         --token youtube_token.json \
         --privacy private \
         --publish-at 2026-12-28T14:00:00Z

For GitHub Actions unattended daily runs:
  Save the contents of `youtube_token.json` into GitHub Secret `YOUTUBE_TOKEN_JSON`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _require_google_libs():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        return Request, Credentials, InstalledAppFlow, build, MediaFileUpload
    except ImportError:
        print(
            "Missing YouTube API libraries. Install them with:\n"
            "  pip install google-api-python-client google-auth-oauthlib google-auth-httplib2",
            file=sys.stderr,
        )
        sys.exit(1)


def cmd_auth(args: argparse.Namespace) -> int:
    _, _, InstalledAppFlow, _, _ = _require_google_libs()
    secrets = Path(args.secrets)
    if not secrets.exists():
        print(f"OAuth client_secrets.json not found at: {secrets}", file=sys.stderr)
        return 1

    flow = InstalledAppFlow.from_client_secrets_file(str(secrets), SCOPES)
    creds = flow.run_local_server(port=0)
    token_path = Path(args.token)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    print(f"[OK] Authorized YouTube channel! Token saved to {token_path}")
    print("Keep this token file private — never commit it to git.")
    return 0


def load_credentials(token_path: Path):
    Request, Credentials, _, _, _ = _require_google_libs()
    raw_env = os.environ.get("YOUTUBE_TOKEN_JSON", "").strip()
    if raw_env:
        try:
            info = json.loads(raw_env)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"YOUTUBE_TOKEN_JSON is not valid JSON ({exc}). "
                "Paste the complete JSON object with client_id, client_secret, and refresh_token."
            ) from exc
        if not isinstance(info, dict):
            raise ValueError("YOUTUBE_TOKEN_JSON must be a JSON object.")
        missing = [k for k in ("client_id", "client_secret", "refresh_token") if not info.get(k)]
        if missing:
            raise ValueError(
                f"YOUTUBE_TOKEN_JSON is missing required field(s): {', '.join(missing)}"
            )
        for k in ("client_id", "client_secret", "refresh_token"):
            info[k] = "".join(str(info[k]).split())
        info["token_uri"] = str(info.get("token_uri") or "https://oauth2.googleapis.com/token").strip()

        cid = info["client_id"]
        csec = info["client_secret"]
        rt = info["refresh_token"]
        has_ph = any(("DAN_" in v or "VAO_DAY" in v) for v in (cid, csec, rt))
        print(
            f"[Auth Check] client_id_ok={cid.endswith('.apps.googleusercontent.com')} (len={len(cid)}), "
            f"secret_len={len(csec)}, refresh_starts_1slash={rt.startswith('1//')} (len={len(rt)}), "
            f"has_placeholder={has_ph}"
        )
        if has_ph:
            raise ValueError(
                "YOUTUBE_TOKEN_JSON still contains placeholder text (DAN_..._VAO_DAY). "
                "Replace with real Google Cloud Client ID, Client Secret, and Refresh Token."
            )
        creds = Credentials.from_authorized_user_info(info, SCOPES)
    elif token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    else:
        raise FileNotFoundError(
            f"No YouTube OAuth token found at {token_path} or env YOUTUBE_TOKEN_JSON. "
            "Run `python3 youtube_upload.py auth` first."
        )

    if (not creds.valid) and creds.refresh_token:
        creds.refresh(Request())
        if token_path.exists():
            token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


import datetime as dt


def cmd_upload(args: argparse.Namespace) -> int:
    _, _, _, build, MediaFileUpload = _require_google_libs()
    meta_path = Path(args.meta)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    manifest_path = Path(args.manifest) if args.manifest else None
    manifest = {"adobe_stock": {}, "vecteezy": {}, "motionelements": {}, "youtube": {}}
    clip_key = meta_path.parent.name
    if manifest_path and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if clip_key in manifest.get("youtube", {}):
            existing_id = manifest["youtube"][clip_key].get("video_id", "")
            print(f"[Skip] YouTube video already uploaded for '{clip_key}' (https://www.youtube.com/watch?v={existing_id})")
            return 0

    video_file = Path(meta["videoFile"])
    if not video_file.exists():
        video_file = meta_path.parent / video_file.name
    if not video_file.exists():
        print(f"Video file not found: {video_file}", file=sys.stderr)
        return 1

    creds = load_credentials(Path(args.token))
    youtube = build("youtube", "v3", credentials=creds)

    status_body = {
        "privacyStatus": "private" if args.publish_at else args.privacy,
        "selfDeclaredMadeForKids": bool(meta.get("selfDeclaredMadeForKids", False)),
        "containsSyntheticMedia": bool(meta.get("containsSyntheticMedia", True)),
    }
    if args.publish_at:
        status_body["publishAt"] = args.publish_at

    body = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"][:5000],
            "tags": meta.get("tags", [])[:30],
            "categoryId": str(meta.get("categoryId", "27")),
            "defaultLanguage": "en",
        },
        "status": status_body,
    }

    print(f"Uploading '{meta['title']}' ({video_file.name}) to YouTube...")
    media = MediaFileUpload(str(video_file), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"  Progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    print(f"[OK] Uploaded! URL: https://www.youtube.com/watch?v={video_id}")

    thumb_path = Path(meta.get("thumbnailFile", ""))
    if not thumb_path.exists():
        thumb_path = meta_path.parent / "thumbnail.jpg"
    if thumb_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/jpeg"),
            ).execute()
            print(f"[OK] Custom thumbnail attached: {thumb_path.name}")
        except Exception as exc:
            print(f"[Warn] Thumbnail upload skipped (channel may need phone verification): {exc}")

    if manifest_path:
        manifest.setdefault("youtube", {})[clip_key] = {
            "video_id": video_id,
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Official YouTube Data API v3 Uploader")
    sub = p.add_subparsers(dest="cmd", required=True)

    sa = sub.add_parser("auth", help="One-time OAuth2 authorization for your YouTube channel")
    sa.add_argument("--secrets", default="client_secrets.json")
    sa.add_argument("--token", default="youtube_token.json")
    sa.set_defaults(func=cmd_auth)

    su = sub.add_parser("upload", help="Upload video & thumbnail using official YouTube Data API v3")
    su.add_argument("--meta", required=True, help="Path to metadata.json from youtube_factory.py")
    su.add_argument("--token", default="youtube_token.json")
    su.add_argument("--manifest", default="state/published_manifest.json", help="Deduplication manifest JSON")
    su.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    su.add_argument("--publish-at", default=None, help="ISO-8601 UTC scheduled publish time, e.g. 2026-12-28T14:00:00Z")
    su.set_defaults(func=cmd_upload)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
