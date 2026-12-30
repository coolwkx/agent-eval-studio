"""Export a 100% clean, ready-to-share Agent Eval Studio source package (.zip).

Strictly excludes ALL personal progress (`state.json`, `lab.db`, `workspaces/`),
uploaded files (`uploads/`), `daily_checkin.md`, `.env`, caches, and zip files so
anyone can unzip and double-click `启动学习系统.bat` to start fresh in 10 seconds.
"""

from __future__ import annotations

import argparse
import io
import zipfile
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

# Explicit allowlist of clean repository files & directories to include
INCLUDE_TOP_FILES = [
    "README.md",
    "LICENSE",
    ".gitignore",
    "启动学习系统.bat",
]

INCLUDE_DIRS = [
    "learning_system",
    "scripts",
    "tests",
]

EXCLUDED_DIR_NAMES = {
    "data",
    "uploads",
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".venv",
    "venv",
    "dist",
    "exports",
    "node_modules",
}

EXCLUDED_FILE_NAMES = {
    "state.json",
    "lab.db",
    "lab.db-shm",
    "lab.db-wal",
    "daily_checkin.md",
    ".env",
    ".env.local",
    "Thumbs.db",
    ".DS_Store",
}

EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".zip", ".db", ".db-wal", ".db-shm", ".corrupt"}


def collect_clean_files(root_dir: Path = ROOT_DIR) -> list[tuple[Path, str]]:
    """Return list of (absolute_path, archive_relative_posix_path) guaranteed free of personal data."""
    root = root_dir.resolve()
    files: list[tuple[Path, str]] = []

    for fname in INCLUDE_TOP_FILES:
        fpath = root / fname
        if fpath.is_file():
            files.append((fpath, fname))

    for dname in INCLUDE_DIRS:
        base = root / dname
        if not base.is_dir():
            continue
        for item in sorted(base.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(root)
            parts = set(rel.parts[:-1])
            if parts & EXCLUDED_DIR_NAMES:
                continue
            if item.name in EXCLUDED_FILE_NAMES:
                continue
            if item.suffix.lower() in EXCLUDED_SUFFIXES:
                continue
            files.append((item, rel.as_posix()))

    return files


def build_share_zip_bytes(root_dir: Path = ROOT_DIR) -> tuple[bytes, list[str]]:
    """Build clean zip bytes in memory and return (zip_bytes, manifest_paths)."""
    entries = collect_clean_files(root_dir)
    buf = io.BytesIO()
    manifest: list[str] = []
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for abs_path, arc_name in entries:
            zf.write(abs_path, arcname=arc_name)
            manifest.append(arc_name)
    return buf.getvalue(), manifest


def export_share_zip(output_path: Path | None = None, root_dir: Path = ROOT_DIR) -> tuple[Path, list[str]]:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = output_path or (root_dir / "exports" / f"AgentEvalStudio_v4_share_{ts}.zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    data, manifest = build_share_zip_bytes(root_dir)
    out.write_bytes(data)
    return out, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Export clean shareable Agent Eval Studio zip package.")
    parser.add_argument("--output", "-o", type=str, default="", help="Output zip path")
    args = parser.parse_args()
    out_path = Path(args.output) if args.output else None
    zip_file, manifest = export_share_zip(out_path)
    print(f"[OK] Exported clean share package: {zip_file}")
    print(f"[FILES] Total {len(manifest)} clean files (personal data/uploads/keys excluded)")


if __name__ == "__main__":
    main()
