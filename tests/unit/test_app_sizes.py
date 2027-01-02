"""Unit tests for real application sizes via Android Bridge and AppsTab."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication

from a11yadbui.application.managers.bridge_manager import BridgeManager
from a11yadbui.application.managers.device_manager import DeviceManager
from a11yadbui.application.managers.operation_manager import OperationManager
from a11yadbui.application.managers.package_manager import PackageManager
from a11yadbui.core.enums.device_state import DeviceState
from a11yadbui.core.events.event_bus import EventBus
from a11yadbui.core.models.bridge import BridgeApp, BridgeSizeStatus
from a11yadbui.core.models.device import Device
from a11yadbui.core.models.package_info import PackageInfo, format_byte_size
from a11yadbui.core.state.application_state import ApplicationState
from a11yadbui.infrastructure.bridge.socket_connection import _parse_app
from a11yadbui.presentation.dialogs.app_details_dialog import AppDetailsDialog
from a11yadbui.presentation.tabs.apps_tab import AppsTab
from tests.mocks.fake_adb import FakeAdbClient


def test_format_byte_size_and_breakdown() -> None:
    assert format_byte_size(None) == "—"
    assert format_byte_size(-5) == "—"
    assert format_byte_size(512) == "512 B"
    assert format_byte_size(12_400) == "12.4 KB"
    assert format_byte_size(245_300_000) == "245.3 MB"
    assert format_byte_size(1_500_000_000) == "1.50 GB"

    pkg = PackageInfo(
        package_name="com.example.big",
        app_bytes=100_000_000,
        data_bytes=150_000_000,
        cache_bytes=20_000_000,
        total_bytes=250_000_000,
    )
    assert pkg.size_label == "250.0 MB"
    assert "Total: 250.0 MB" in pkg.size_breakdown_label
    assert "App: 100.0 MB" in pkg.size_breakdown_label
    assert "Data: 150.0 MB" in pkg.size_breakdown_label
    assert "Cache: 20.0 MB" in pkg.size_breakdown_label


def test_parse_app_parses_size_fields_safely() -> None:
    parsed = _parse_app(
        {
            "package_name": "com.example.app",
            "label": "Example",
            "app_bytes": 40_000_000,
            "data_bytes": 10_000_000,
            "cache_bytes": 2_000_000,
        }
    )
    assert parsed is not None
    assert parsed.app_bytes == 40_000_000
    assert parsed.data_bytes == 10_000_000
    assert parsed.cache_bytes == 2_000_000
    assert parsed.total_bytes == 50_000_000

    # Booleans and negative integers must be rejected safely
    bad = _parse_app(
        {
            "package_name": "com.example.bad",
            "label": "Bad",
            "app_bytes": True,
            "data_bytes": -10,
            "cache_bytes": "500",
            "total_bytes": False,
        }
    )
    assert bad is not None
    assert bad.app_bytes is None
    assert bad.data_bytes is None
    assert bad.cache_bytes is None
    assert bad.total_bytes is None


def test_bridge_manager_tracks_size_status_without_granting_via_adb() -> None:
    class RecordingAdb(FakeAdbClient):
        def __init__(self) -> None:
            super().__init__()
            self.commands: list[str] = []

        def execute_command(
            self,
            command: Any,
            target_device: Any = None,
            timeout: Any = None,
            cancellation_token: Any = None,
            binary: bool = False,
            max_output_bytes: Any = None,
        ) -> Any:
            cmd_str = f"{command.command} {' '.join(command.arguments)}"
            self.commands.append(cmd_str)
            if command.command == "forward" and "tcp:0" in command.arguments:
                from a11yadbui.core.interfaces.adb import AdbResult

                return AdbResult(exit_code=0, stdout="12345\n", stderr="")
            return super().execute_command(command, target_device=target_device)

    def _make_manager(usage_granted: bool | None) -> tuple[BridgeManager, RecordingAdb]:
        adb = RecordingAdb()
        conn = MagicMock()
        conn.get_apps.return_value = [BridgeApp("com.example.a", "A", total_bytes=1000)]
        conn.last_usage_stats_granted = usage_granted
        connector = MagicMock()
        connector.connect.return_value = conn
        cache = MagicMock()
        return BridgeManager(adb_client=adb, connector=connector, icon_cache=cache), adb

    mgr_ok, _ = _make_manager(True)
    mgr_ok.get_apps("S1")
    assert mgr_ok.size_status == BridgeSizeStatus.AVAILABLE
    assert mgr_ok.size_message is None

    mgr_perm, adb_perm = _make_manager(False)
    mgr_perm.get_apps("S1")
    assert mgr_perm.size_status == BridgeSizeStatus.PERMISSION_REQUIRED
    assert "Usage Access" in (mgr_perm.size_message or "")
    # Never grant Usage Access via ADB!
    assert not any("appops" in cmd.lower() for cmd in adb_perm.commands)
    assert not any("GET_USAGE_STATS" in cmd for cmd in adb_perm.commands)

    mgr_old, _ = _make_manager(None)
    mgr_old.get_apps("S1")
    assert mgr_old.size_status == BridgeSizeStatus.BRIDGE_OUTDATED
    assert "Update" in (mgr_old.size_message or "")

    mgr_missing, _ = _make_manager(None)
    mgr_missing.mark_bridge_unavailable()
    assert mgr_missing.size_status == BridgeSizeStatus.BRIDGE_NOT_INSTALLED
    assert "Android Bridge" in (mgr_missing.size_message or "")


def test_apps_tab_size_column_filter_sort_and_notices(qapp: QApplication) -> None:
    dev = Device(serial="S1", state=DeviceState.CONNECTED)
    client = FakeAdbClient(devices=[dev])
    bus = EventBus()
    state = ApplicationState(devices=[dev], current_device=dev)
    dev_mgr = DeviceManager(adb_client=client, event_bus=bus, state=state)
    op_mgr = OperationManager(event_bus=bus, state=state)
    bridge = BridgeManager(adb_client=client, connector=MagicMock(), icon_cache=MagicMock())
    bridge._size_status = BridgeSizeStatus.AVAILABLE
    bridge._size_message = None

    pkg_mgr = PackageManager(
        adb_client=client,
        operation_manager=op_mgr,
        event_bus=bus,
        state=state,
        bridge_manager=bridge,
    )
    pkg_mgr.list_packages = MagicMock(return_value=[])  # type: ignore[method-assign]
    tab = AppsTab(
        package_manager=pkg_mgr,
        device_manager=dev_mgr,
        operation_manager=op_mgr,
        event_bus=bus,
    )
    if tab._current_worker is not None:
        tab._current_worker.join(timeout=2.0)
    qapp.processEvents()

    tab._all_packages = [
        PackageInfo(
            package_name="com.small",
            label="Small",
            app_bytes=10_000_000,
            data_bytes=5_000_000,
            cache_bytes=1_000_000,
            total_bytes=15_000_000,
        ),
        PackageInfo(
            package_name="com.medium",
            label="Medium",
            app_bytes=50_000_000,
            data_bytes=80_000_000,
            cache_bytes=30_000_000,
            total_bytes=130_000_000,
        ),
        PackageInfo(
            package_name="com.huge",
            label="Huge",
            app_bytes=300_000_000,
            data_bytes=900_000_000,
            cache_bytes=50_000_000,
            total_bytes=1_200_000_000,
        ),
        PackageInfo(package_name="com.unknown", label="Unknown"),
    ]
    tab._apply_filter()

    assert tab.table.columnCount() == 5
    assert tab.size_notice_label.isHidden() is True
    assert tab.open_bridge_btn.isHidden() is True

    # Sort by total_size descending (unknown stays at bottom)
    tab.sort_combo.setCurrentIndex(tab.sort_combo.findData("total_size"))
    tab.sort_order_combo.setCurrentIndex(tab.sort_order_combo.findData("desc"))
    assert [p.package_name for p in tab._displayed_packages] == [
        "com.huge",
        "com.medium",
        "com.small",
        "com.unknown",
    ]
    size_item = tab.table.item(0, 4)
    assert size_item is not None
    assert size_item.text() == "1.20 GB"
    assert "Data: 900.0 MB" in size_item.toolTip()

    # Sort by cache_size descending
    tab.sort_combo.setCurrentIndex(tab.sort_combo.findData("cache_size"))
    assert [p.package_name for p in tab._displayed_packages][:3] == [
        "com.huge",
        "com.medium",
        "com.small",
    ]

    # Filter by size bucket
    tab.size_combo.setCurrentIndex(tab.size_combo.findData("under_50mb"))
    assert [p.package_name for p in tab._displayed_packages] == ["com.small"]
    tab.size_combo.setCurrentIndex(tab.size_combo.findData("50_to_200mb"))
    assert [p.package_name for p in tab._displayed_packages] == ["com.medium"]
    tab.size_combo.setCurrentIndex(tab.size_combo.findData("over_1gb"))
    assert [p.package_name for p in tab._displayed_packages] == ["com.huge"]

    # Non-blocking notice when permission is missing
    bridge._size_status = BridgeSizeStatus.PERMISSION_REQUIRED
    bridge._size_message = "Usage Access permission is not granted."
    tab._update_size_notice()
    assert tab.size_notice_label.isHidden() is False
    assert tab.open_bridge_btn.isHidden() is False
    assert tab.install_btn.isEnabled() is True
    assert tab.refresh_btn.isEnabled() is True

    # Notice when bridge is missing hides Open Bridge button
    bridge.mark_bridge_unavailable()
    tab._update_size_notice()
    assert tab.size_notice_label.isHidden() is False
    assert tab.open_bridge_btn.isHidden() is True
    assert tab.install_btn.isEnabled() is True


def test_app_details_dialog_shows_sizes_only_when_available(qapp: QApplication) -> None:
    with_size = AppDetailsDialog(
        PackageInfo(
            package_name="com.sized",
            label="Sized",
            app_bytes=20_000_000,
            data_bytes=10_000_000,
            cache_bytes=2_000_000,
            total_bytes=30_000_000,
        )
    )
    txt = with_size.details_edit.toPlainText()
    assert "Total Size: 30.0 MB" in txt
    assert "App Size: 20.0 MB" in txt
    assert "Data Size: 10.0 MB" in txt
    assert "Cache Size: 2.0 MB" in txt

    without_size = AppDetailsDialog(PackageInfo(package_name="com.plain", label="Plain"))
    assert "Total Size:" not in without_size.details_edit.toPlainText()
