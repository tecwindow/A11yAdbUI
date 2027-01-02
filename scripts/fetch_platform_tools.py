"""Download and extract the latest official Android SDK platform-tools (ADB)."""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

PLATFORM_TOOLS_URLS: dict[str, str] = {
    "windows": "https://dl.google.com/android/repository/platform-tools-latest-windows.zip",
    "linux": "https://dl.google.com/android/repository/platform-tools-latest-linux.zip",
    "darwin": "https://dl.google.com/android/repository/platform-tools-latest-darwin.zip",
}

ALLOWED_DOWNLOAD_HOST = "dl.google.com"

# Preserved repository files inside platform-tools/ that must not be deleted on refresh.
PRESERVED_ENTRIES = frozenset({".gitkeep", "README.txt"})

# Executables that should always have POSIX +x bits when present on Linux/macOS.
POSIX_EXECUTABLES = frozenset(
    {
        "adb",
        "etc1tool",
        "fastboot",
        "hprof-conv",
        "make_f2fs",
        "make_f2fs_casefold",
        "mke2fs",
        "sqlite3",
    }
)


def platform_key_for_sys_platform(sys_platform: str | None = None) -> str:
    """Map sys.platform to a Google platform-tools archive key."""
    current = (sys_platform if sys_platform is not None else sys.platform).lower()
    if current == "win32":
        return "windows"
    if current == "darwin":
        return "darwin"
    if current.startswith("linux"):
        return "linux"
    raise ValueError(f"Unsupported platform for Android platform-tools: {current}")


def adb_binary_name(platform_key: str) -> str:
    """Return the ADB executable file name for the given platform key."""
    return "adb.exe" if platform_key == "windows" else "adb"


def validate_download_url(url: str) -> None:
    """Ensure the download URL uses HTTPS and points to Google's official host."""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme != "https":
        raise ValueError(f"Refusing non-HTTPS platform-tools URL: {url}")
    if (parsed.hostname or "").lower() != ALLOWED_DOWNLOAD_HOST:
        raise ValueError(f"Refusing untrusted platform-tools host: {parsed.hostname}")
    if parsed.username or parsed.password:
        raise ValueError("Refusing platform-tools URL containing embedded credentials")
    if parsed.port not in (None, 443):
        raise ValueError(f"Refusing non-default port in platform-tools URL: {parsed.port}")


def _strip_top_level_prefix(member_name: str) -> str | None:
    """Strip the leading 'platform-tools/' segment from a zip entry name."""
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or "\x00" in normalized:
        raise ValueError(f"Unsafe archive entry path: {member_name}")
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError(f"Path traversal detected in archive entry: {member_name}")
    if not parts:
        return None
    if parts[0] == "platform-tools":
        parts = parts[1:]
    if not parts:
        return None
    return "/".join(parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def safe_extract_platform_tools_zip(
    zip_path: Path,
    dest_dir: Path,
    *,
    platform_key: str,
) -> Path:
    """Safely extract platform-tools archive into dest_dir and return the ADB binary path."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()

    # Clear previously extracted binaries while preserving tracked repo files.
    for existing in list(dest_dir.iterdir()):
        if existing.name in PRESERVED_ENTRIES:
            continue
        if existing.is_dir() and not existing.is_symlink():
            shutil.rmtree(existing)
        else:
            existing.unlink()

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            rel = _strip_top_level_prefix(info.filename)
            if rel is None:
                continue

            if _is_symlink(info):
                raise ValueError(f"Refusing symlink entry in archive: {info.filename}")

            target = (dest_dir / rel).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"Archive entry escapes target directory: {info.filename}")

            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)

            if platform_key != "windows":
                unix_mode = (info.external_attr >> 16) & 0o777
                if unix_mode:
                    os.chmod(target, unix_mode)
                elif target.name in POSIX_EXECUTABLES:
                    current_mode = target.stat().st_mode
                    os.chmod(target, current_mode | 0o755)

                if target.name in POSIX_EXECUTABLES:
                    current_mode = target.stat().st_mode
                    os.chmod(
                        target,
                        current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
                    )

    adb_path = dest_dir / adb_binary_name(platform_key)
    if not adb_path.is_file():
        raise FileNotFoundError(f"Extracted archive did not contain {adb_path.name} in {dest_dir}")
    return adb_path


def read_platform_tools_revision(platform_tools_dir: Path) -> str | None:
    """Read Pkg.Revision from source.properties if present."""
    props = platform_tools_dir / "source.properties"
    if not props.is_file():
        return None
    for line in props.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("Pkg.Revision="):
            return line.split("=", 1)[1].strip() or None
    return None


def download_file(url: str, destination: Path, timeout: float = 120.0) -> None:
    """Download an HTTPS URL to destination."""
    validate_download_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "A11yAdbUI-Build/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response:  # noqa: S310
        final_url = response.geturl()
        validate_download_url(final_url)
        with destination.open("wb") as dst:
            shutil.copyfileobj(response, dst)


def fetch_platform_tools(
    target_platform: str | None = None,
    output_dir: Path | None = None,
) -> Path:
    """Download and extract the latest Google platform-tools for the target platform."""
    platform_key = target_platform or platform_key_for_sys_platform()
    if platform_key not in PLATFORM_TOOLS_URLS:
        raise ValueError(
            f"Unknown platform '{platform_key}'. Expected one of: {', '.join(PLATFORM_TOOLS_URLS)}"
        )

    repo_root = Path(__file__).resolve().parent.parent
    dest_dir = output_dir if output_dir is not None else repo_root / "platform-tools"
    url = PLATFORM_TOOLS_URLS[platform_key]
    validate_download_url(url)

    with tempfile.TemporaryDirectory(prefix="a11yadbui_pt_") as tmp_dir:
        archive_path = Path(tmp_dir) / f"platform-tools-latest-{platform_key}.zip"
        print(f"Downloading Android platform-tools ({platform_key}) from {url} ...")
        download_file(url, archive_path)
        adb_path = safe_extract_platform_tools_zip(
            archive_path, dest_dir, platform_key=platform_key
        )

    revision = read_platform_tools_revision(dest_dir)
    if revision:
        print(f"Bundled platform-tools revision {revision} -> {adb_path}")
    else:
        print(f"Bundled platform-tools -> {adb_path}")
    return adb_path


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(
        description="Download and extract the latest Android SDK platform-tools (ADB)."
    )
    parser.add_argument(
        "--platform",
        choices=sorted(PLATFORM_TOOLS_URLS),
        default=None,
        help="Target OS archive (defaults to current host OS).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output directory (defaults to <repo>/platform-tools).",
    )
    args = parser.parse_args(argv)
    try:
        fetch_platform_tools(target_platform=args.platform, output_dir=args.output)
    except Exception as exc:
        print(f"[ERROR] Failed to fetch Android platform-tools: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
