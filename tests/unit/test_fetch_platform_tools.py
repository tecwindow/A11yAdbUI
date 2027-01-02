"""Unit tests for scripts/fetch_platform_tools.py."""

from __future__ import annotations

import importlib.util
import stat
import sys
import zipfile
from pathlib import Path

import pytest


def _load_fetch_module():  # type: ignore[no-untyped-def]
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "fetch_platform_tools.py"
    spec = importlib.util.spec_from_file_location("fetch_platform_tools", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["fetch_platform_tools"] = module
    spec.loader.exec_module(module)
    return module


def test_platform_key_mapping() -> None:
    mod = _load_fetch_module()
    assert mod.platform_key_for_sys_platform("win32") == "windows"
    assert mod.platform_key_for_sys_platform("darwin") == "darwin"
    assert mod.platform_key_for_sys_platform("linux") == "linux"
    assert mod.platform_key_for_sys_platform("linux2") == "linux"
    with pytest.raises(ValueError):
        mod.platform_key_for_sys_platform("freebsd13")


def test_validate_download_url_rejects_untrusted_sources() -> None:
    mod = _load_fetch_module()
    mod.validate_download_url(mod.PLATFORM_TOOLS_URLS["windows"])
    mod.validate_download_url(mod.PLATFORM_TOOLS_URLS["linux"])
    mod.validate_download_url(mod.PLATFORM_TOOLS_URLS["darwin"])

    with pytest.raises(ValueError):
        mod.validate_download_url("http://dl.google.com/android/repository/platform-tools.zip")
    with pytest.raises(ValueError):
        mod.validate_download_url("https://evil.example.com/platform-tools.zip")
    with pytest.raises(ValueError):
        mod.validate_download_url("https://user:pass@dl.google.com/platform-tools.zip")
    with pytest.raises(ValueError):
        mod.validate_download_url("https://dl.google.com:8443/platform-tools.zip")


def test_safe_extract_preserves_repo_files_and_reads_revision(tmp_path: Path) -> None:
    mod = _load_fetch_module()
    dest = tmp_path / "platform-tools"
    dest.mkdir()
    (dest / ".gitkeep").write_text("", encoding="utf-8")
    (dest / "README.txt").write_text("keep me", encoding="utf-8")
    (dest / "old_binary").write_text("stale", encoding="utf-8")

    archive = tmp_path / "pt.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("platform-tools/adb.exe", b"fake-adb")
        zf.writestr("platform-tools/source.properties", "Pkg.Revision=35.0.2\n")

    adb_path = mod.safe_extract_platform_tools_zip(archive, dest, platform_key="windows")
    assert adb_path == dest / "adb.exe"
    assert adb_path.read_bytes() == b"fake-adb"
    assert (dest / ".gitkeep").is_file()
    assert (dest / "README.txt").read_text(encoding="utf-8") == "keep me"
    assert not (dest / "old_binary").exists()
    assert mod.read_platform_tools_revision(dest) == "35.0.2"


def test_safe_extract_blocks_path_traversal(tmp_path: Path) -> None:
    mod = _load_fetch_module()
    dest = tmp_path / "platform-tools"
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("platform-tools/../escaped.txt", b"boom")

    with pytest.raises(ValueError):
        mod.safe_extract_platform_tools_zip(archive, dest, platform_key="windows")
    assert not (tmp_path / "escaped.txt").exists()


def test_safe_extract_blocks_symlinks(tmp_path: Path) -> None:
    mod = _load_fetch_module()
    dest = tmp_path / "platform-tools"
    archive = tmp_path / "symlink.zip"
    info = zipfile.ZipInfo("platform-tools/adb")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(info, "/etc/passwd")

    with pytest.raises(ValueError):
        mod.safe_extract_platform_tools_zip(archive, dest, platform_key="linux")


def test_safe_extract_linux_requires_adb_binary(tmp_path: Path) -> None:
    mod = _load_fetch_module()
    dest = tmp_path / "platform-tools"
    archive = tmp_path / "empty.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("platform-tools/NOTICE.txt", "notice")

    with pytest.raises(FileNotFoundError):
        mod.safe_extract_platform_tools_zip(archive, dest, platform_key="linux")
