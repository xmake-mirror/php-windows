#!/usr/bin/env python3
"""
Download PHP Windows binaries, debug symbols and development pack,
then aggregate them into a single zip archive.

Typical usage:
    python download_php_windows.py --version 8.4.22 --nts --x64
    python download_php_windows.py --version 8.4.22 --ts --x86 --output ./dist

Result:
    ./dist/php-8.4.22-nts-Win32-vs17-x64-all.zip
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import urllib.error
import zipfile
from pathlib import Path
from typing import List, Tuple


# Base URL for archived Windows releases.
ARCHIVES_BASE = "https://downloads.php.net/~windows/releases/archives"


def get_vs_version(php_version: str) -> str:
    """Map PHP major.minor to the Visual Studio toolchain version."""
    match = re.match(r"^(\d+)\.(\d+)", php_version)
    if not match:
        raise ValueError(f"Cannot parse PHP version: {php_version}")
    major, minor = int(match.group(1)), int(match.group(2))

    if major == 8 and minor >= 4:
        return "vs17"
    if major == 8 or (major == 7 and minor >= 4):
        return "vs16"
    if major == 7 and minor >= 2:
        return "vs15"
    if major == 7 and minor >= 0:
        return "vs14"
    raise ValueError(f"Unsupported PHP version for Windows toolchain: {php_version}")


def build_urls(version: str, ts: bool, arch: str, with_debug: bool) -> List[Tuple[str, str]]:
    """
    Return a list of (filename, url) for the requested PHP packages.

    PHP Windows packages use a different filename pattern for TS and NTS:
      - TS:  php-{version}-Win32-{vs}-{arch}.zip
      - NTS: php-{version}-nts-Win32-{vs}-{arch}.zip

    Args:
        version: Full PHP version, e.g. "8.4.22".
        ts: True for Thread Safe (ts), False for Non Thread Safe (nts).
        arch: "x64" or "x86".
        with_debug: Whether to include the debug symbol pack.
    """
    vs = get_vs_version(version)
    # TS builds do not contain a variant marker in the filename.
    middle = f"{version}-Win32-{vs}-{arch}" if ts else f"{version}-nts-Win32-{vs}-{arch}"
    base_name = f"php-{middle}"

    files: List[Tuple[str, str]] = [
        (f"{base_name}.zip", f"{ARCHIVES_BASE}/{base_name}.zip"),
    ]
    if with_debug:
        files.append(
            (f"php-debug-pack-{middle}.zip", f"{ARCHIVES_BASE}/php-debug-pack-{middle}.zip")
        )
    files.append(
        (f"php-devel-pack-{middle}.zip", f"{ARCHIVES_BASE}/php-devel-pack-{middle}.zip")
    )
    return files


def download_file(url: str, dest: Path, timeout: int = 120) -> None:
    """Download url to dest, raising a clear error on failure."""
    print(f"  -> {url}")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"HTTP {response.status} for {url}")
            dest.write_bytes(response.read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Failed to download {url}: HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to download {url}: {exc.reason}") from exc


def _flatten_devel_root(extract_dir: Path) -> None:
    """
    The PHP devel pack extracts to a single directory like
    ``php-8.4.22-devel-vs17-x64/``. Move its contents to the extract root
    so include/, lib/ and build/ end up next to php.exe.
    """
    devel_dirs = [
        d for d in extract_dir.iterdir()
        if d.is_dir() and re.match(r"php-\d+\.\d+\.\d+-devel-", d.name)
    ]
    for devel_dir in devel_dirs:
        for child in list(devel_dir.iterdir()):
            target = extract_dir / child.name
            if target.exists():
                if target.is_dir() and child.is_dir():
                    # Merge directories (e.g. lib/ from both binary and devel).
                    _merge_directories(child, target)
                    if not any(child.iterdir()):
                        child.rmdir()
                    continue
                raise RuntimeError(
                    f"Cannot flatten {devel_dir.name}: {child.name} already exists"
                )
            shutil.move(str(child), str(target))
        devel_dir.rmdir()


def _merge_directories(src: Path, dst: Path) -> None:
    """Recursively move contents of src into dst, raising on file collisions."""
    for item in list(src.iterdir()):
        target = dst / item.name
        if target.exists():
            if target.is_dir() and item.is_dir():
                _merge_directories(item, target)
                if not any(item.iterdir()):
                    item.rmdir()
                continue
            raise RuntimeError(f"File collision while merging: {target}")
        shutil.move(str(item), str(target))


def merge_zips(source_zips: List[Path], output_zip: Path) -> None:
    """
    Extract all source zip files into a temporary directory and repackage
    them into a single output zip file.
    """
    with tempfile.TemporaryDirectory(prefix="php_win_merge_") as tmp_str:
        tmp = Path(tmp_str)
        extract_dir = tmp / "php"
        extract_dir.mkdir()

        for zf in source_zips:
            print(f"  Extracting {zf.name} ...")
            with zipfile.ZipFile(zf, "r") as z:
                z.extractall(extract_dir)

        _flatten_devel_root(extract_dir)

        print(f"  Repackaging into {output_zip.name} ...")
        output_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED) as zout:
            for path in extract_dir.rglob("*"):
                if path.is_file():
                    arcname = path.relative_to(extract_dir).as_posix()
                    zout.write(path, arcname)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download PHP Windows binary, debug pack and dev pack, then aggregate them into one zip."
    )
    parser.add_argument("--version", required=True, help="PHP version, e.g. 8.4.22")

    arch_group = parser.add_mutually_exclusive_group(required=True)
    arch_group.add_argument("--x64", action="store_true", help="Download x64 build")
    arch_group.add_argument("--x86", action="store_true", help="Download x86 build")

    ts_group = parser.add_mutually_exclusive_group(required=True)
    ts_group.add_argument("--ts", action="store_true", help="Thread Safe build")
    ts_group.add_argument("--nts", action="store_true", help="Non Thread Safe build")

    parser.add_argument(
        "--output",
        default=".",
        help="Output directory for the aggregated zip (default: current directory)",
    )
    parser.add_argument(
        "--keep-parts",
        action="store_true",
        help="Keep the individual downloaded zip files after aggregation",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Also download the debug symbol pack (.pdb files)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="HTTP request timeout in seconds (default: 120)",
    )

    args = parser.parse_args(argv)

    arch = "x64" if args.x64 else "x86"
    ts = args.ts
    version: str = args.version

    if not re.match(r"^\d+\.\d+\.\d+(-\S+)?$", version):
        parser.error(f"Expected a full PHP version like 8.4.22, got: {version}")

    vs = get_vs_version(version)
    # TS packages omit the variant marker in the filename; NTS keeps it.
    variant_label = "ts" if ts else "nts"
    suffix = f"{version}-Win32-{vs}-{arch}" if ts else f"{version}-nts-Win32-{vs}-{arch}"
    base_name = f"php-{suffix}"
    debug_label = "-debug" if args.debug else ""
    output_name = f"{base_name}{debug_label}-all.zip"
    output_path = Path(args.output).resolve() / output_name

    print(f"Downloading PHP {version} ({variant_label}, {arch}, {vs}{', debug' if args.debug else ''}) ...")

    with tempfile.TemporaryDirectory(prefix="php_win_dl_") as tmp_str:
        tmp = Path(tmp_str)
        downloaded: List[Path] = []

        for filename, url in build_urls(version, ts, arch, args.debug):
            dest = tmp / filename
            download_file(url, dest, timeout=args.timeout)
            downloaded.append(dest)
            # Basic sanity check.
            if not zipfile.is_zipfile(dest):
                raise RuntimeError(f"Downloaded file is not a valid zip: {filename}")

        merge_zips(downloaded, output_path)

        if args.keep_parts:
            parts_dir = Path(args.output).resolve() / "parts"
            parts_dir.mkdir(parents=True, exist_ok=True)
            for part in downloaded:
                shutil.copy2(part, parts_dir / part.name)
            print(f"Individual zip files kept in: {parts_dir}")

    print(f"Aggregated package written to: {output_path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
