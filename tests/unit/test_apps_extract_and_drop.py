"""Unit tests for APK extraction and drag-and-drop installation in AppsTab."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from a11yadbui.application.managers.device_manager import DeviceManager
from a11yadbui.application.managers.operation_manager import OperationManager
from a11yadbui.application.managers.package_manager import PackageManager
from a11yadbui.core.enums.device_state import DeviceState
from a11yadbui.core.events.event_bus import EventBus
from a11yadbui.core.models.device import Device
from a11yadbui.core.models.package_info import PackageInfo
from a11yadbui.core.operations.operation_result import OperationResult
from a11yadbui.core.state.application_state import ApplicationState
from a11yadbui.presentation.tabs.apps_tab import AppsTab
from tests.mocks.fake_adb import FakeAdbClient


def _make_apps_tab(
    packages: list[PackageInfo] | None = None,
) -> tuple[AppsTab, PackageManager, OperationManager]:
    dev = Device(serial="S1", state=DeviceState.CONNECTED)
    client = FakeAdbClient(devices=[dev])
    bus = EventBus()
    state = ApplicationState(devices=[dev], current_device=dev)
    dev_mgr = DeviceManager(adb_client=client, event_bus=bus, state=state)
    op_mgr = OperationManager(event_bus=bus, state=state)
    pkg_mgr = PackageManager(
        adb_client=client, operation_manager=op_mgr, event_bus=bus, state=state
    )
    pkg_mgr.list_packages = MagicMock(return_value=packages or [])  # type: ignore[method-assign]
    tab = AppsTab(
        package_manager=pkg_mgr,
        device_manager=dev_mgr,
        operation_manager=op_mgr,
        event_bus=bus,
    )
    if tab._current_worker is not None:
        tab._current_worker.join(timeout=2.0)
    return tab, pkg_mgr, op_mgr


def test_extract_apk_paths_from_urls_filters_and_deduplicates(tmp_path: Path) -> None:
    apk1 = tmp_path / "one.apk"
    apk2 = tmp_path / "two.APK"
    txt = tmp_path / "notes.txt"
    apk1.write_bytes(b"1")
    apk2.write_bytes(b"2")
    txt.write_text("hi", encoding="utf-8")

    urls = [
        QUrl.fromLocalFile(str(apk1)),
        QUrl.fromLocalFile(str(apk1)),
        QUrl.fromLocalFile(str(txt)),
        QUrl.fromLocalFile(str(tmp_path / "missing.apk")),
        QUrl("https://example.com/remote.apk"),
        QUrl.fromLocalFile(str(apk2)),
    ]

    result = AppsTab.extract_apk_paths_from_urls(urls)
    assert result == [apk1, apk2]


def test_drag_and_drop_accepts_apk_and_starts_batch_install(
    qapp: QApplication, tmp_path: Path
) -> None:
    tab, _, _ = _make_apps_tab()
    assert tab.acceptDrops() is True

    apk1 = tmp_path / "alpha.apk"
    apk2 = tmp_path / "beta.apk"
    apk1.write_bytes(b"a")
    apk2.write_bytes(b"b")

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(apk1)), QUrl.fromLocalFile(str(apk2))])

    drag_ev = QDragEnterEvent(
        QPointF(10, 10).toPoint(),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tab.dragEnterEvent(drag_ev)
    assert drag_ev.isAccepted() is True

    started_paths: list[Path] = []

    def _capture_install(paths: list[Path]) -> None:
        started_paths.extend(paths)

    tab._start_apk_install = _capture_install  # type: ignore[method-assign]

    drop_ev = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tab.dropEvent(drop_ev)
    assert drop_ev.isAccepted() is True
    assert started_paths == [apk1, apk2]


def test_drag_and_drop_rejects_non_apk_files(qapp: QApplication, tmp_path: Path) -> None:
    tab, _, _ = _make_apps_tab()
    note = tmp_path / "readme.txt"
    note.write_text("not an apk", encoding="utf-8")

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(note))])

    drag_ev = QDragEnterEvent(
        QPointF(10, 10).toPoint(),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tab.dragEnterEvent(drag_ev)
    assert drag_ev.isAccepted() is False

    drop_ev = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tab.dropEvent(drop_ev)
    assert drop_ev.isAccepted() is False
    assert ".apk" in tab.status_label.text().lower()


def test_extract_apk_button_and_context_menu_trigger_extraction(
    qapp: QApplication, tmp_path: Path
) -> None:
    pkg = PackageInfo(package_name="com.example.demo", label="Demo App", is_system_app=False)
    tab, pkg_mgr, _ = _make_apps_tab(packages=[pkg])
    qapp.processEvents()

    assert tab.extract_btn.isEnabled() is False
    tab.table.selectRow(0)
    qapp.processEvents()
    assert tab.extract_btn.isEnabled() is True

    menu = tab.create_context_menu()
    assert menu is not None
    action_texts = [a.text() for a in menu.actions()]
    assert any("xtract" in t.lower() for t in action_texts)

    dest = tmp_path / "demo.apk"
    pkg_mgr.extract_apk = MagicMock(  # type: ignore[method-assign]
        return_value=OperationResult(success=True, data=f"APK extracted successfully to:\n{dest}")
    )

    with (
        patch(
            "a11yadbui.presentation.tabs.apps_tab.QFileDialog.getSaveFileName",
            return_value=(str(dest), ""),
        ),
        patch("a11yadbui.presentation.tabs.apps_tab.QMessageBox.exec", return_value=0),
    ):
        tab.on_extract_apk_clicked()
        if tab._current_worker is not None:
            tab._current_worker.join(timeout=2.0)
        qapp.processEvents()

    pkg_mgr.extract_apk.assert_called_once()
    call_kwargs = pkg_mgr.extract_apk.call_args.kwargs
    assert call_kwargs["serial"] == "S1"
    assert call_kwargs["package_name"] == "com.example.demo"
    assert call_kwargs["destination"] == dest
