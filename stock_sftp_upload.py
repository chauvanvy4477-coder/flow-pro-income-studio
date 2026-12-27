#!/usr/bin/env python3
"""
Official Stock Agency Auto-Uploader (Adobe Stock SFTP & Pond5 FTP/FTPS)
=======================================================================
Automatically uploads processed 1080p H.264 stock clips from `output/stock_ready/`
to:
  - Adobe Stock Contributor SFTP (`sftp.contributor.adobestock.com`, port 22)
  - Pond5 Contributor FTP/FTPS (`ftp.pond5.com`, port 21)

Tracks uploaded filenames in `state/published_manifest.json` so daily GitHub
Actions runs never re-upload the same clip twice.

Required Environment Variables (stored as GitHub Secrets):
  Adobe Stock: ADOBE_SFTP_USER, ADOBE_SFTP_PASS (optional: ADOBE_SFTP_HOST)
  Pond5      : POND5_FTP_USER,  POND5_FTP_PASS  (optional: POND5_FTP_HOST)

Usage:
  python3 stock_sftp_upload.py --stock-dir output/stock_ready --agency all [--dry-run]
"""

from __future__ import annotations

import argparse
import datetime as dt
import ftplib
import json
import os
import sys
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MANIFEST = BASE_DIR / "state" / "published_manifest.json"


def load_manifest(path: Path) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"adobe_stock": {}, "pond5": {}, "youtube": {}}


def save_manifest(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def list_ready_clips(stock_dir: Path) -> list[Path]:
    if not stock_dir.exists():
        return []
    return sorted(p for p in stock_dir.iterdir() if p.is_file() and p.suffix.lower() in {".mp4", ".mov"})


def upload_adobe_sftp(clips: list[Path], manifest: dict[str, Any], dry_run: bool) -> int:
    user = os.environ.get("ADOBE_SFTP_USER", "").strip()
    password = os.environ.get("ADOBE_SFTP_PASS", "").strip()
    host = os.environ.get("ADOBE_SFTP_HOST", "sftp.contributor.adobestock.com").strip()
    port = int(os.environ.get("ADOBE_SFTP_PORT", "22"))

    pending = [c for c in clips if c.name not in manifest.setdefault("adobe_stock", {})]
    if not pending:
        print("[Adobe Stock SFTP] All ready clips have already been uploaded.")
        return 0
    if not user or not password:
        print(f"[Adobe Stock SFTP] Skipped ({len(pending)} clip(s) waiting — set ADOBE_SFTP_USER & ADOBE_SFTP_PASS secrets).")
        return 0

    if dry_run:
        for c in pending:
            print(f"[DRY-RUN][Adobe Stock SFTP] Would upload {c.name} -> {host}:{port}")
        return len(pending)

    try:
        import paramiko
    except ImportError:
        print("Missing paramiko. Install with: pip install paramiko", file=sys.stderr)
        sys.exit(1)

    print(f"[Adobe Stock SFTP] Connecting to {host}:{port} ...")
    transport = paramiko.Transport((host, port))
    uploaded = 0
    try:
        transport.start_client()
        try:
            transport.auth_password(username=user, password=password)
        except paramiko.AuthenticationException:
            # Fallback: some SFTP gateways require keyboard-interactive auth
            def _kb_handler(title, instructions, prompt_list):
                return [password for _ in prompt_list]
            transport.auth_interactive(user, _kb_handler)

        sftp = paramiko.SFTPClient.from_transport(transport)
        try:
            remote_existing = set(sftp.listdir("."))
        except Exception:
            remote_existing = set()

        for clip in pending:
            if clip.name in remote_existing:
                print(f"[Adobe Stock SFTP] Already present remotely, recording: {clip.name}")
            else:
                print(f"[Adobe Stock SFTP] Uploading {clip.name} ({clip.stat().st_size / (1024*1024):.2f} MB)...")
                sftp.put(str(clip), clip.name)
                print(f"[Adobe Stock SFTP] Uploaded OK: {clip.name}")
            manifest["adobe_stock"][clip.name] = {
                "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "host": host,
            }
            uploaded += 1
        sftp.close()
    finally:
        transport.close()
    return uploaded


def upload_pond5_ftp(clips: list[Path], manifest: dict[str, Any], dry_run: bool) -> int:
    user = os.environ.get("POND5_FTP_USER", "").strip()
    password = os.environ.get("POND5_FTP_PASS", "").strip()
    host = os.environ.get("POND5_FTP_HOST", "ftp.pond5.com").strip()
    port = int(os.environ.get("POND5_FTP_PORT", "21"))

    pending = [c for c in clips if c.name not in manifest.setdefault("pond5", {})]
    if not pending:
        print("[Pond5 FTP] All ready clips have already been uploaded.")
        return 0
    if not user or not password:
        print(f"[Pond5 FTP] Skipped ({len(pending)} clip(s) waiting — set POND5_FTP_USER & POND5_FTP_PASS secrets).")
        return 0

    if dry_run:
        for c in pending:
            print(f"[DRY-RUN][Pond5 FTP] Would upload {c.name} -> {host}:{port}")
        return len(pending)

    print(f"[Pond5 FTP] Connecting to {host}:{port} ...")
    ftp: ftplib.FTP | None = None
    uploaded = 0
    try:
        try:
            ftps = ftplib.FTP_TLS()
            ftps.connect(host, port, timeout=60)
            ftps.login(user, password)
            ftps.prot_p()
            ftps.set_pasv(True)
            ftp = ftps
            print("[Pond5 FTP] Connected using FTPS (TLS).")
        except Exception as tls_exc:
            print(f"[Pond5 FTP] FTPS unavailable ({tls_exc}), trying passive FTP...")
            plain = ftplib.FTP()
            plain.connect(host, port, timeout=60)
            plain.login(user, password)
            plain.set_pasv(True)
            ftp = plain
            print("[Pond5 FTP] Connected using passive FTP.")

        try:
            remote_existing = set(ftp.nlst())
        except Exception:
            remote_existing = set()

        for clip in pending:
            if clip.name in remote_existing:
                print(f"[Pond5 FTP] Already present remotely, recording: {clip.name}")
            else:
                print(f"[Pond5 FTP] Uploading {clip.name} ({clip.stat().st_size / (1024*1024):.2f} MB)...")
                with clip.open("rb") as fh:
                    ftp.storbinary(f"STOR {clip.name}", fh, blocksize=262144)
                print(f"[Pond5 FTP] Uploaded OK: {clip.name}")
            manifest["pond5"][clip.name] = {
                "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "host": host,
            }
            uploaded += 1
    finally:
        if ftp is not None:
            try:
                ftp.quit()
            except Exception:
                ftp.close()
    return uploaded


def main() -> int:
    p = argparse.ArgumentParser(description="Upload stock clips via official Adobe Stock SFTP and Pond5 FTP")
    p.add_argument("--stock-dir", default=str(BASE_DIR / "output" / "stock_ready"))
    p.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    p.add_argument("--agency", choices=["all", "adobe", "pond5"], default="all")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--strict", action="store_true", help="Exit non-zero if any agency fails")
    args = p.parse_args()

    clips = list_ready_clips(Path(args.stock_dir))
    if not clips:
        print(f"No ready clips found in {args.stock_dir}.")
        return 0

    manifest_path = Path(args.manifest)
    manifest = load_manifest(manifest_path)

    total = 0
    errors: list[str] = []

    if args.agency in ("all", "adobe"):
        try:
            total += upload_adobe_sftp(clips, manifest, args.dry_run)
        except Exception as exc:
            msg = f"Adobe Stock SFTP failed: {exc}"
            print(f"[ERROR] {msg}", file=sys.stderr)
            errors.append(msg)

    if args.agency in ("all", "pond5"):
        try:
            total += upload_pond5_ftp(clips, manifest, args.dry_run)
        except Exception as exc:
            msg = f"Pond5 FTP failed: {exc}"
            print(f"[ERROR] {msg}", file=sys.stderr)
            errors.append(msg)

    if total > 0 and not args.dry_run:
        save_manifest(manifest_path, manifest)
        print(f"[OK] Updated manifest {manifest_path} ({total} new upload(s) recorded).")

    if errors and args.strict:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
