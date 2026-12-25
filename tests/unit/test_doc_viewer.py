"""Unit tests for documentation viewer helper."""

import importlib.util
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from a11yadbui.presentation.helpers import doc_viewer
from a11yadbui.presentation.helpers.doc_viewer import get_docs_directory, open_documentation


def test_get_docs_directory() -> None:
    docs_dir = get_docs_directory()
    assert isinstance(docs_dir, Path)
    # The docs directory must exist and contain the Markdown documentation sources
    assert docs_dir.is_dir()
    assert (docs_dir / "user_guide_en.md").exists()
    assert (docs_dir / "user_guide_ar.md").exists()
    assert (docs_dir / "whats_new_en.md").exists()
    assert (docs_dir / "whats_new_ar.md").exists()


def test_open_documentation_opens_built_html(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    html_file = tmp_path / "user_guide_ar.html"
    html_file.write_text("<html><body>Guide</body></html>", encoding="utf-8")

    opened_urls: list[str] = []

    def _fake_open(url: QUrl) -> bool:
        opened_urls.append(url.toLocalFile())
        return True

    monkeypatch.setattr(doc_viewer, "get_docs_directory", lambda: tmp_path)
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(_fake_open))

    assert open_documentation("user_guide", language="ar", parent=None) is True
    assert len(opened_urls) == 1
    assert Path(opened_urls[0]).resolve() == html_file.resolve()


def test_build_docs_converts_markdown_to_html(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    src_docs = repo_root / "docs"
    for md_file in src_docs.glob("*.md"):
        shutil.copy2(md_file, tmp_path / md_file.name)

    script_path = repo_root / "scripts" / "build_docs.py"
    spec = importlib.util.spec_from_file_location("build_docs", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    monkeypatch.setattr(module, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(module, "REPO_ROOT", tmp_path.parent)
    generated = module.build_docs()

    expected = {
        "user_guide_ar.html",
        "user_guide_en.html",
        "whats_new_ar.html",
        "whats_new_en.html",
    }
    assert {path.name for path in generated} == expected
    for name in expected:
        assert (tmp_path / name).is_file()


def test_open_documentation_missing() -> None:
    # Non-existent doc type should return False without raising an error
    result = open_documentation("non_existent_doc_type", language="en", parent=None)
    assert result is False


def test_open_documentation_falls_back_to_markdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    md_file = tmp_path / "user_guide_en.md"
    md_file.write_text("# Guide\n", encoding="utf-8")

    opened_urls: list[str] = []

    def _fake_open(url: QUrl) -> bool:
        opened_urls.append(url.toLocalFile())
        return True

    monkeypatch.setattr(doc_viewer, "get_docs_directory", lambda: tmp_path)
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(_fake_open))

    assert open_documentation("user_guide", language="en", parent=None) is True
    assert len(opened_urls) == 1
    assert Path(opened_urls[0]).resolve() == md_file.resolve()


def test_build_docs_table_closing_tag_and_underscores() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "build_docs.py"
    spec = importlib.util.spec_from_file_location("build_docs", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    md = (
        "| Col A | Col B |\n"
        "| :--- | :--- |\n"
        "| one | two |\n\n"
        "See [user_guide_en.md](docs/user_guide_en.md) and "
        "![shot](docs/screenshots/01_devices_tab.png) and `a_b_c` and _italic_.\n"
    )
    rendered = module.markdown_to_html(md)

    assert "</tbody>" in rendered
    assert "\ntbody>" not in rendered
    assert 'href="docs/user_guide_en.md"' in rendered
    assert 'src="docs/screenshots/01_devices_tab.png"' in rendered
    assert "<code>a_b_c</code>" in rendered
    assert "<em>italic</em>" in rendered
    assert "<em>guide</em>" not in rendered
    assert "<em>devices</em>" not in rendered
