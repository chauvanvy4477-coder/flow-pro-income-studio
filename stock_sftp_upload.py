#!/usr/bin/env python3
"""
Official Stock Agency Auto-Uploader (Adobe Stock SFTP, Vecteezy SFTP & MotionElements FTPS)
==========================================================================================
Automatically uploads AI-friendly processed 1080p H.264 stock assets to:
  - Adobe Stock Contributor SFTP (`sftp.contributor.adobestock.com`, port 22)
  - Vecteezy Contributor SFTP (host via `VECTEEZY_SFTP_HOST`, port 22, MP4 + CSV)
  - MotionElements Contributor Explicit FTPS (`ftp.motionelements.com`, port 21, per-clip ZIP)

Tracks uploaded filenames in `state/published_manifest.json` so daily GitHub
Actions runs never re-upload the same asset twice.

Required Environment Variables (stored as GitHub Secrets):
  Adobe Stock   : ADOBE_SFTP_USER, ADOBE_SFTP_PASS (optional: ADOBE_SFTP_HOST)
  Vecteezy      : VECTEEZY_SFTP_HOST, VECTEEZY_SFTP_USER, VECTEEZY_SFTP_PASS (optional: VECTEEZY_SFTP_PORT)
  MotionElements: MOTIONELEMENTS_FTP_USER, MOTIONELEMENTS_FTP_PASS (optional: MOTIONELEMENTS_FTP_HOST, MOTIONELEMENTS_FTP_PORT)

Usage:
  python3 stock_sftp_upload.py \
    --stock-dir output/stock_ready \
    --vecteezy-dir output/vecteezy_ready \
    --motionelements-dir output/motionelements_ready \
    --agency all [--dry-run]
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
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in ("adobe_stock", "vecteezy", "motionelements", "youtube"):
            data.setdefault(key, {})
        return data
    return {"adobe_stock": {}, "vecteezy": {}, "motionelements": {}, "youtube": {}}


def save_manifest(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def list_ready_clips(stock_dir: Path, exts: set[str] | None = None) -> list[Path]:
    if not stock_dir.exists():
        return []
    allowed = exts or {".mp4", ".mov"}
    return sorted(p for p in stock_dir.iterdir() if p.is_file() and p.suffix.lower() in allowed)


def _sftp_connect(host: str, port: int, user: str, password: str):
    try:
        import paramiko
    except ImportError:
        print("Missing paramiko. Install with: pip install paramiko", file=sys.stderr)
        sys.exit(1)

    transport = paramiko.Transport((host, port))
    transport.start_client()
    try:
        transport.auth_password(username=user, password=password)
    except paramiko.AuthenticationException:
        # Fallback: some SFTP gateways require keyboard-interactive auth
        def _kb_handler(title, instructions, prompt_list):
            return [password for _ in prompt_list]

        transport.auth_interactive(user, _kb_handler)

    sftp = paramiko.SFTPClient.from_transport(transport)
    return transport, sftp


def upload_adobe_sftp(stock_dir: Path, manifest: dict[str, Any], dry_run: bool) -> int:
    clips = list_ready_clips(stock_dir, {".mp4", ".mov"})
    if not clips:
        print(f"[Adobe Stock SFTP] No ready clips found in {stock_dir}.")
        return 0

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

    print(f"[Adobe Stock SFTP] Connecting to {host}:{port} ...")
    transport, sftp = _sftp_connect(host, port, user, password)
    uploaded = 0
    try:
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
    finally:
        sftp.close()
        transport.close()
    return uploaded


def upload_vecteezy_sftp(vecteezy_dir: Path, manifest: dict[str, Any], dry_run: bool) -> int:
    clips = list_ready_clips(vecteezy_dir, {".mp4", ".mov"})
    if not clips:
        print(f"[Vecteezy SFTP] No ready clips found in {vecteezy_dir}.")
        return 0

    host = os.environ.get("VECTEEZY_SFTP_HOST", "").strip()
    user = os.environ.get("VECTEEZY_SFTP_USER", "").strip()
    password = os.environ.get("VECTEEZY_SFTP_PASS", "").strip()
    port = int(os.environ.get("VECTEEZY_SFTP_PORT", "22"))
    csv_path = vecteezy_dir / "vecteezy_batch.csv"

    pending = [c for c in clips if c.name not in manifest.setdefault("vecteezy", {})]
    if not pending:
        print("[Vecteezy SFTP] All ready clips have already been uploaded.")
        return 0
    if not host or not user or not password:
        print(
            f"[Vecteezy SFTP] Skipped ({len(pending)} clip(s) waiting — "
            "set VECTEEZY_SFTP_HOST, VECTEEZY_SFTP_USER & VECTEEZY_SFTP_PASS secrets)."
        )
        return 0

    if dry_run:
        for c in pending:
            print(f"[DRY-RUN][Vecteezy SFTP] Would upload {c.name} -> {host}:{port}")
        if csv_path.exists():
            print(f"[DRY-RUN][Vecteezy SFTP] Would upload {csv_path.name} -> {host}:{port}")
        return len(pending)

    print(f"[Vecteezy SFTP] Connecting to {host}:{port} ...")
    transport, sftp = _sftp_connect(host, port, user, password)
    uploaded = 0
    try:
        try:
            remote_existing = set(sftp.listdir("."))
        except Exception:
            remote_existing = set()

        for clip in pending:
            if clip.name in remote_existing:
                print(f"[Vecteezy SFTP] Already present remotely, recording: {clip.name}")
            else:
                print(f"[Vecteezy SFTP] Uploading {clip.name} ({clip.stat().st_size / (1024*1024):.2f} MB)...")
                sftp.put(str(clip), clip.name)
                print(f"[Vecteezy SFTP] Uploaded OK: {clip.name}")
            manifest["vecteezy"][clip.name] = {
                "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "host": host,
            }
            uploaded += 1

        if uploaded > 0 and csv_path.exists():
            print(f"[Vecteezy SFTP] Uploading metadata CSV {csv_path.name}...")
            sftp.put(str(csv_path), csv_path.name)
            print(f"[Vecteezy SFTP] Uploaded OK: {csv_path.name}")
    finally:
        sftp.close()
        transport.close()
    return uploaded


def upload_motionelements_ftps(me_dir: Path, manifest: dict[str, Any], dry_run: bool) -> int:
    zips = list_ready_clips(me_dir, {".zip"})
    if not zips:
        print(f"[MotionElements FTPS] No ready ZIP packages found in {me_dir}.")
        return 0

    user = os.environ.get("MOTIONELEMENTS_FTP_USER", "").strip()
    password = os.environ.get("MOTIONELEMENTS_FTP_PASS", "").strip()
    host = os.environ.get("MOTIONELEMENTS_FTP_HOST", "ftp.motionelements.com").strip()
    port = int(os.environ.get("MOTIONELEMENTS_FTP_PORT", "21"))

    pending = [z for z in zips if z.name not in manifest.setdefault("motionelements", {})]
    if not pending:
        print("[MotionElements FTPS] All ready ZIP packages have already been uploaded.")
        return 0
    if not user or not password:
        print(
            f"[MotionElements FTPS] Skipped ({len(pending)} package(s) waiting — "
            "set MOTIONELEMENTS_FTP_USER & MOTIONELEMENTS_FTP_PASS secrets)."
        )
        return 0

    if dry_run:
        for z in pending:
            print(f"[DRY-RUN][MotionElements FTPS] Would upload {z.name} -> {host}:{port}")
        return len(pending)

    print(f"[MotionElements FTPS] Connecting to {host}:{port} (Explicit TLS)...")
    ftp = ftplib.FTP_TLS()
    uploaded = 0
    try:
        ftp.connect(host, port, timeout=60)
        ftp.login(user, password)
        ftp.prot_p()
        ftp.set_pasv(True)
        print("[MotionElements FTPS] Connected using Explicit FTPS (TLS).")

        try:
            remote_existing = set(ftp.nlst())
        except Exception:
            remote_existing = set()

        for pkg in pending:
            if pkg.name in remote_existing:
                print(f"[MotionElements FTPS] Already present remotely, recording: {pkg.name}")
            else:
                print(f"[MotionElements FTPS] Uploading {pkg.name} ({pkg.stat().st_size / (1024*1024):.2f} MB)...")
                with pkg.open("rb") as fh:
                    ftp.storbinary(f"STOR {pkg.name}", fh, blocksize=262144)
                print(f"[MotionElements FTPS] Uploaded OK: {pkg.name}")
            manifest["motionelements"][pkg.name] = {
                "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "host": host,
            }
            uploaded += 1
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()
    return uploaded


def main() -> int:
    p = argparse.ArgumentParser(
        description="Upload AI-friendly stock assets via official Adobe Stock SFTP, Vecteezy SFTP & MotionElements FTPS"
    )
    p.add_argument("--stock-dir", default=str(BASE_DIR / "output" / "stock_ready"))
    p.add_argument("--vecteezy-dir", default=str(BASE_DIR / "output" / "vecteezy_ready"))
    p.add_argument("--motionelements-dir", default=str(BASE_DIR / "output" / "motionelements_ready"))
    p.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    p.add_argument("--agency", choices=["all", "adobe", "vecteezy", "motionelements"], default="all")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--strict", action="store_true", help="Exit non-zero if any agency fails")
    args = p.parse_args()

    manifest_path = Path(args.manifest)
    manifest = load_manifest(manifest_path)

    total = 0
    errors: list[str] = []

    if args.agency in ("all", "adobe"):
        try:
            total += upload_adobe_sftp(Path(args.stock_dir), manifest, args.dry_run)
        except Exception as exc:
            msg = f"Adobe Stock SFTP failed: {exc}"
            print(f"[ERROR] {msg}", file=sys.stderr)
            errors.append(msg)

    if args.agency in ("all", "vecteezy"):
        try:
            total += upload_vecteezy_sftp(Path(args.vecteezy_dir), manifest, args.dry_run)
        except Exception as exc:
            msg = f"Vecteezy SFTP failed: {exc}"
            print(f"[ERROR] {msg}", file=sys.stderr)
            errors.append(msg)

    if args.agency in ("all", "motionelements"):
        try:
            total += upload_motionelements_ftps(Path(args.motionelements_dir), manifest, args.dry_run)
        except Exception as exc:
            msg = f"MotionElements FTPS failed: {exc}"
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
