"""Accessible dialog displaying live progress and results for APK installations."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from a11yadbui.core.models.package_info import ApkInstallItemResult, BatchInstallResult
from a11yadbui.localization import _
from a11yadbui.presentation.accessibility import announce, apply_accessible_descriptions
from a11yadbui.presentation.widgets import AccessibleTextEditReadOnly


class ApkInstallDialog(QDialog):
    """Accessible dialog displaying progress and detailed results when installing APKs.

    Reuses AccessibleTextEditReadOnly so keyboard and screen-reader users can read,
    navigate, and copy installation details at any point.
    """

    def __init__(
        self,
        total_count: int,
        parent: QWidget | None = None,
        *,
        on_cancel: Callable[[], None] | None = None,
        enable_detailed_descriptions: bool | None = None,
    ) -> None:
        super().__init__(parent)
        self._total_count = max(1, total_count)
        self._on_cancel = on_cancel
        self._finished = False

        if enable_detailed_descriptions is not None:
            self._enable_detailed_descriptions = enable_detailed_descriptions
        elif parent is not None and hasattr(parent, "_enable_detailed_descriptions"):
            self._enable_detailed_descriptions = bool(parent._enable_detailed_descriptions)
        else:
            self._enable_detailed_descriptions = False

        self.setWindowTitle(_("Installing Applications"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAccessibleName(_("APK Installation Report"))
        self.resize(620, 420)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)

        self.status_label = QLabel(
            _("Preparing to install {count} application(s)...").format(count=self._total_count),
            self,
        )
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setAccessibleName(_("Installation status"))
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, self._total_count)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%v / %m")
        self.progress_bar.setAccessibleName(_("Installation progress"))
        main_layout.addWidget(self.progress_bar)

        self.log_label = QLabel(_("Installation &Details:"), self)
        main_layout.addWidget(self.log_label)

        self.log_edit = AccessibleTextEditReadOnly(self)
        self.log_edit.set_accessible_name(_("Installation details log"))
        self.log_label.setBuddy(self.log_edit)
        main_layout.addWidget(self.log_edit)

        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)

        self.copy_button = QPushButton(_("&Copy Report"), self)
        self.copy_button.setAccessibleName(_("Copy installation report"))
        self.copy_button.clicked.connect(self.copy_report)
        button_layout.addWidget(self.copy_button)

        button_layout.addStretch()

        self.cancel_button = QPushButton(_("Cancel Installati&on"), self)
        self.cancel_button.setAccessibleName(_("Cancel APK installation"))
        self.cancel_button.setEnabled(self._on_cancel is not None)
        self.cancel_button.clicked.connect(self._handle_cancel_clicked)
        button_layout.addWidget(self.cancel_button)

        self.close_button = QPushButton(_("C&lose"), self)
        self.close_button.setAccessibleName(_("Close installation report dialog"))
        self.close_button.setEnabled(False)
        self.close_button.clicked.connect(self.accept)
        button_layout.addWidget(self.close_button)

        main_layout.addLayout(button_layout)

        self.apply_detailed_descriptions(self._enable_detailed_descriptions)
        self.log_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def apply_detailed_descriptions(self, enabled: bool) -> None:
        """Apply or clear detailed accessible descriptions for dialog controls."""
        self._enable_detailed_descriptions = enabled
        descriptions = {
            self: _("Shows live progress and per-application results while installing APK files."),
            self.progress_bar: _("Number of processed APK files out of the total selected."),
            self.log_edit: _(
                "Read-only installation log. Use arrow keys to read details, "
                "Tab to move to action buttons."
            ),
            self.copy_button: _("Copy the full installation report to the clipboard."),
            self.cancel_button: _("Request cancellation of the current APK installation."),
            self.close_button: _("Close this installation report dialog."),
        }
        apply_accessible_descriptions(descriptions, enabled=enabled)

    def append_log(self, line: str) -> None:
        """Append a line of installation information to the read-only edit widget."""
        self.log_edit.append_text(line)

    def handle_progress(
        self,
        index: int,
        total: int,
        message: str,
        item: ApkInstallItemResult | None,
    ) -> None:
        """Update status, progress bar, and log text from a background progress update."""
        safe_total = max(1, total)
        if self.progress_bar.maximum() != safe_total:
            self.progress_bar.setRange(0, safe_total)

        if item is None:
            announce(self.status_label, message, alert=False)
            self.append_log(f"[{index}/{safe_total}] {message}")
            return

        self.progress_bar.setValue(min(index, safe_total))
        if item.success:
            self.append_log(f"  [OK] {item.apk_name}: {item.message}")
        elif item.cancelled:
            self.append_log(f"  [CANCELLED] {item.apk_name}: {item.message}")
        else:
            self.append_log(f"  [FAILED] {item.apk_name}: {item.message}")
            if item.technical_details:
                self.append_log(f"    {_('Technical details:')} {item.technical_details}")

    def mark_cancelling(self) -> None:
        """Reflect that cancellation has been requested."""
        self.cancel_button.setEnabled(False)
        msg = _("Cancelling installation...")
        announce(self.status_label, msg, alert=True)
        self.append_log(msg)

    def mark_finished(
        self,
        summary_message: str,
        *,
        batch: BatchInstallResult | None = None,
        had_errors: bool = False,
        cancelled: bool = False,
    ) -> None:
        """Finalize dialog state, append summary, and enable closing."""
        if self._finished:
            return
        self._finished = True

        if cancelled:
            self.setWindowTitle(_("Installation Cancelled"))
        elif had_errors:
            self.setWindowTitle(_("Installation Finished with Errors"))
        else:
            self.setWindowTitle(_("Installation Complete"))
            self.progress_bar.setValue(self.progress_bar.maximum())

        if batch is not None:
            self.append_log("")
            self.append_log(
                _(
                    "Summary: {total} total, {succeeded} succeeded, "
                    "{failed} failed, {skipped} skipped."
                ).format(
                    total=batch.total,
                    succeeded=batch.succeeded,
                    failed=batch.failed,
                    skipped=batch.skipped,
                )
            )
        elif summary_message:
            self.append_log("")
            self.append_log(summary_message)

        announce(self.status_label, summary_message, alert=True)
        self.cancel_button.setEnabled(False)
        self.close_button.setEnabled(True)
        self.close_button.setDefault(True)
        self.close_button.setFocus(Qt.FocusReason.OtherFocusReason)

    @property
    def is_finished(self) -> bool:
        """Return True once the installation operation has completed."""
        return self._finished

    def copy_report(self) -> None:
        """Copy the current installation report text to the clipboard."""
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.log_edit.get_text())
        announce(self.status_label, _("Installation report copied to clipboard."))

    def _handle_cancel_clicked(self) -> None:
        if self._on_cancel is not None and not self._finished:
            self._on_cancel()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Allow Escape to close the dialog only after installation has finished."""
        if event.key() == Qt.Key.Key_Escape:
            if self._finished:
                self.accept()
            else:
                announce(
                    self.status_label,
                    _("Installation is in progress. Use Cancel Installation to stop."),
                    alert=True,
                )
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Prevent dismissing the live dialog accidentally while installation is running."""
        if not self._finished:
            announce(
                self.status_label,
                _("Installation is in progress. Use Cancel Installation to stop."),
                alert=True,
            )
            event.ignore()
            return
        super().closeEvent(event)
