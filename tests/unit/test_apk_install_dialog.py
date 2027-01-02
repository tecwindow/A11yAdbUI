"""Unit tests for the accessible ApkInstallDialog."""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel

from a11yadbui.core.models.package_info import ApkInstallItemResult, BatchInstallResult
from a11yadbui.presentation.dialogs.apk_install_dialog import ApkInstallDialog
from a11yadbui.presentation.widgets import AccessibleTextEditReadOnly

_MNEMONIC = re.compile(r"&([^&\s])")


def _mnemonic(text: str) -> str | None:
    match = _MNEMONIC.search(text.replace("&&", ""))
    return match.group(1).lower() if match else None


def test_dialog_reuses_accessible_readonly_text_edit(qapp: QApplication) -> None:
    """Dialog must display installation details in AccessibleTextEditReadOnly."""
    dlg = ApkInstallDialog(total_count=2)
    assert isinstance(dlg.log_edit, AccessibleTextEditReadOnly)
    assert dlg.log_edit.isReadOnly() is True
    assert dlg.progress_bar.maximum() == 2
    assert dlg.close_button.isEnabled() is False
    dlg.mark_finished("Done")
    dlg.close()


def test_dialog_progress_summary_and_copy(qapp: QApplication) -> None:
    """Live progress updates append structured lines and copy report works."""
    dlg = ApkInstallDialog(total_count=2)
    dlg.handle_progress(1, 2, "Installing 1 of 2: first.apk...", None)
    ok_item = ApkInstallItemResult(
        apk_name="first.apk",
        apk_path="/tmp/first.apk",
        success=True,
        message="Application installed successfully.",
    )
    dlg.handle_progress(1, 2, ok_item.message, ok_item)
    assert dlg.progress_bar.value() == 1

    fail_item = ApkInstallItemResult(
        apk_name="second.apk",
        apk_path="/tmp/second.apk",
        success=False,
        message="Insufficient storage.",
        technical_details="INSTALL_FAILED_INSUFFICIENT_STORAGE",
    )
    dlg.handle_progress(2, 2, fail_item.message, fail_item)
    assert dlg.progress_bar.value() == 2

    batch = BatchInstallResult(items=(ok_item, fail_item), cancelled=False)
    dlg.mark_finished("Installed 1 of 2 applications (1 failed).", batch=batch, had_errors=True)

    text = dlg.log_edit.get_text()
    assert "[OK] first.apk" in text
    assert "[FAILED] second.apk" in text
    assert "INSTALL_FAILED_INSUFFICIENT_STORAGE" in text
    assert "Summary: 2 total, 1 succeeded, 1 failed, 0 skipped." in text
    assert dlg.close_button.isEnabled() is True
    assert dlg.cancel_button.isEnabled() is False

    dlg.copy_report()
    clipboard = QGuiApplication.clipboard()
    assert clipboard is not None
    assert "[OK] first.apk" in clipboard.text()
    assert dlg.status_label.text() == "Installation report copied to clipboard."
    dlg.close()


def test_dialog_escape_blocked_while_running_and_allowed_when_finished(
    qapp: QApplication,
) -> None:
    """Escape must not hide an active installation, and closes once finished."""
    cancelled_calls: list[bool] = []
    dlg = ApkInstallDialog(total_count=1, on_cancel=lambda: cancelled_calls.append(True))

    esc_running = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(esc_running)
    assert esc_running.isAccepted() is True
    assert dlg.is_finished is False

    dlg.cancel_button.click()
    assert cancelled_calls == [True]
    dlg.mark_cancelling()
    assert dlg.cancel_button.isEnabled() is False

    dlg.mark_finished("Cancelled", cancelled=True)
    accepted = False

    def _on_accepted() -> None:
        nonlocal accepted
        accepted = True

    dlg.accepted.connect(_on_accepted)
    esc_done = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(esc_done)
    assert accepted is True
    dlg.close()


def test_dialog_mnemonics_are_unique(qapp: QApplication) -> None:
    """All Alt+letter mnemonics inside ApkInstallDialog must be unique."""
    dlg = ApkInstallDialog(total_count=2)
    keys: list[str] = []
    for btn in dlg.findChildren(QAbstractButton):
        key = _mnemonic(btn.text())
        if key:
            keys.append(key)
    for lbl in dlg.findChildren(QLabel):
        key = _mnemonic(lbl.text())
        if key and lbl.buddy() is not None:
            keys.append(key)
    assert len(keys) == len(set(keys)), keys
    dlg.mark_finished("Done")
    dlg.close()
