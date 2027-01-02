"""Unit tests for AppsTab status/source/launchable filters and sorting."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from a11yadbui.core.models.package_info import PackageInfo
from a11yadbui.presentation.tabs.apps_tab import AppsTab


def _sample_packages() -> list[PackageInfo]:
    return [
        PackageInfo(
            package_name="com.whatsapp",
            label="WhatsApp",
            version_name="2.10.1",
            version_code=2101,
            is_system_app=False,
            is_enabled=True,
            installer="com.android.vending",
            is_launchable=True,
        ),
        PackageInfo(
            package_name="com.example.sideload",
            label="Alpha Tool",
            version_name="2.2.0",
            version_code=220,
            is_system_app=False,
            is_enabled=False,
            installer="com.google.android.packageinstaller",
            is_launchable=True,
        ),
        PackageInfo(
            package_name="com.sec.android.app.store",
            label="OEM Store",
            version_name="1.5.0",
            version_code=150,
            is_system_app=False,
            is_enabled=True,
            installer="com.sec.android.app.samsungapps",
            is_launchable=True,
        ),
        PackageInfo(
            package_name="com.android.systemui",
            label="System UI",
            version_name=None,
            version_code=None,
            is_system_app=True,
            is_enabled=True,
            installer=None,
            is_launchable=False,
        ),
        PackageInfo(
            package_name="com.google.android.gms",
            label="Play Services",
            version_name="10.0.0",
            version_code=1000,
            is_system_app=True,
            is_enabled=False,
            installer=None,
            is_launchable=False,
        ),
    ]


def _displayed_ids(tab: AppsTab) -> list[str]:
    return [pkg.package_name for pkg in tab._displayed_packages]


def _select_data(combo, value: str) -> None:  # type: ignore[no-untyped-def]
    idx = combo.findData(value)
    assert idx >= 0, f"Value {value!r} not found in combo"
    combo.setCurrentIndex(idx)


def test_installer_category_classification() -> None:
    pkgs = {p.package_name: p for p in _sample_packages()}
    assert pkgs["com.whatsapp"].installer_category == "play_store"
    assert pkgs["com.example.sideload"].installer_category == "sideloaded"
    assert pkgs["com.sec.android.app.store"].installer_category == "other_store"
    assert pkgs["com.android.systemui"].installer_category == "preinstalled"

    unknown_user = PackageInfo(package_name="com.local.app", is_system_app=False, installer=None)
    assert unknown_user.installer_category == "sideloaded"


def test_status_source_and_launchable_filters(qapp: QApplication) -> None:
    tab = AppsTab()
    tab._all_packages = _sample_packages()
    tab._apply_filter()
    assert len(tab._displayed_packages) == 5

    # Status filter
    _select_data(tab.status_combo, "enabled")
    assert set(_displayed_ids(tab)) == {
        "com.whatsapp",
        "com.sec.android.app.store",
        "com.android.systemui",
    }
    _select_data(tab.status_combo, "disabled")
    assert set(_displayed_ids(tab)) == {"com.example.sideload", "com.google.android.gms"}
    _select_data(tab.status_combo, "all")

    # Source filter
    _select_data(tab.source_combo, "play_store")
    assert _displayed_ids(tab) == ["com.whatsapp"]
    _select_data(tab.source_combo, "sideloaded")
    assert _displayed_ids(tab) == ["com.example.sideload"]
    _select_data(tab.source_combo, "other_store")
    assert _displayed_ids(tab) == ["com.sec.android.app.store"]
    _select_data(tab.source_combo, "preinstalled")
    assert set(_displayed_ids(tab)) == {"com.android.systemui", "com.google.android.gms"}
    _select_data(tab.source_combo, "all")

    # Launchable filter
    _select_data(tab.launchable_combo, "launchable")
    assert set(_displayed_ids(tab)) == {
        "com.whatsapp",
        "com.example.sideload",
        "com.sec.android.app.store",
    }
    _select_data(tab.launchable_combo, "background")
    assert set(_displayed_ids(tab)) == {"com.android.systemui", "com.google.android.gms"}
    _select_data(tab.launchable_combo, "all")

    # Unknown launchable state is excluded only when explicitly filtered
    tab._all_packages = [
        PackageInfo(package_name="com.unknown.state", is_launchable=None),
        PackageInfo(package_name="com.has.icon", is_launchable=True),
    ]
    _select_data(tab.launchable_combo, "launchable")
    assert _displayed_ids(tab) == ["com.has.icon"]
    _select_data(tab.launchable_combo, "background")
    assert _displayed_ids(tab) == []


def test_sort_by_all_fields_ascending_and_descending(qapp: QApplication) -> None:
    tab = AppsTab()
    tab._all_packages = _sample_packages()
    tab._apply_filter()

    # Name asc / desc
    _select_data(tab.sort_combo, "name")
    _select_data(tab.sort_order_combo, "asc")
    assert _displayed_ids(tab)[0] == "com.example.sideload"  # Alpha Tool
    assert _displayed_ids(tab)[-1] == "com.whatsapp"  # WhatsApp
    _select_data(tab.sort_order_combo, "desc")
    assert _displayed_ids(tab)[0] == "com.whatsapp"
    assert _displayed_ids(tab)[-1] == "com.example.sideload"

    # Package ID asc / desc
    _select_data(tab.sort_combo, "package_id")
    _select_data(tab.sort_order_combo, "asc")
    assert _displayed_ids(tab)[0] == "com.android.systemui"
    assert _displayed_ids(tab)[-1] == "com.whatsapp"
    _select_data(tab.sort_order_combo, "desc")
    assert _displayed_ids(tab)[0] == "com.whatsapp"

    # Type asc (user first) / desc (system first)
    _select_data(tab.sort_combo, "type")
    _select_data(tab.sort_order_combo, "asc")
    assert tab._displayed_packages[0].is_system_app is False
    assert tab._displayed_packages[-1].is_system_app is True
    _select_data(tab.sort_order_combo, "desc")
    assert tab._displayed_packages[0].is_system_app is True
    assert tab._displayed_packages[-1].is_system_app is False

    # Status asc (enabled first) / desc (disabled first)
    _select_data(tab.sort_combo, "status")
    _select_data(tab.sort_order_combo, "asc")
    assert tab._displayed_packages[0].is_enabled is True
    assert tab._displayed_packages[-1].is_enabled is False
    _select_data(tab.sort_order_combo, "desc")
    assert tab._displayed_packages[0].is_enabled is False
    assert tab._displayed_packages[-1].is_enabled is True

    # Version numeric asc/desc, keeping missing version at bottom in both modes
    _select_data(tab.sort_combo, "version")
    _select_data(tab.sort_order_combo, "asc")
    assert _displayed_ids(tab) == [
        "com.sec.android.app.store",  # 1.5.0
        "com.example.sideload",  # 2.2.0
        "com.whatsapp",  # 2.10.1
        "com.google.android.gms",  # 10.0.0
        "com.android.systemui",  # None -> bottom
    ]
    _select_data(tab.sort_order_combo, "desc")
    assert _displayed_ids(tab) == [
        "com.google.android.gms",  # 10.0.0
        "com.whatsapp",  # 2.10.1
        "com.example.sideload",  # 2.2.0
        "com.sec.android.app.store",  # 1.5.0
        "com.android.systemui",  # None -> bottom
    ]
