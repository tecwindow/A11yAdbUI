"""PackageInfo domain model representing an installed Android application."""

from dataclasses import dataclass

from a11yadbui.localization import _

PLAY_STORE_INSTALLERS = frozenset({"com.android.vending"})
SIDELOAD_INSTALLERS = frozenset(
    {
        "com.google.android.packageinstaller",
        "com.android.packageinstaller",
        "com.miui.packageinstaller",
        "com.samsung.android.packageinstaller",
        "com.android.shell",
        "adb",
    }
)


@dataclass(frozen=True)
class PackageInfo:
    """Domain model representing an installed Android package."""

    package_name: str
    label: str | None = None
    version_name: str | None = None
    version_code: int | None = None
    is_system_app: bool = False
    is_enabled: bool = True
    installer: str | None = None
    code_path: str | None = None
    icon_id: str | None = None
    is_launchable: bool | None = None

    @property
    def display_name(self) -> str:
        """User-friendly display name, falling back to package name."""
        return self.label.strip() if self.label and self.label.strip() else self.package_name

    @property
    def app_type_label(self) -> str:
        """Readable label for application type."""
        return _("System") if self.is_system_app else _("User")

    @property
    def state_label(self) -> str:
        """Readable label for application enabled state."""
        return _("Enabled") if self.is_enabled else _("Disabled")

    @property
    def installer_category(self) -> str:
        """Language-independent installer source category.

        Returns one of: ``"play_store"``, ``"sideloaded"``, ``"preinstalled"``,
        or ``"other_store"``.
        """
        raw = (self.installer or "").strip().lower()
        if raw in PLAY_STORE_INSTALLERS:
            return "play_store"
        if raw in SIDELOAD_INSTALLERS:
            return "sideloaded"
        if not raw or raw == "null":
            return "preinstalled" if self.is_system_app else "sideloaded"
        return "other_store"


@dataclass(frozen=True)
class ApkInstallItemResult:
    """Outcome of installing a single APK file in a batch operation."""

    apk_name: str
    apk_path: str
    success: bool
    message: str
    technical_details: str = ""
    cancelled: bool = False


@dataclass(frozen=True)
class BatchInstallResult:
    """Aggregated outcome of installing one or more APK files."""

    items: tuple[ApkInstallItemResult, ...]
    cancelled: bool = False

    @property
    def total(self) -> int:
        """Total number of APK files in the batch."""
        return len(self.items)

    @property
    def succeeded(self) -> int:
        """Number of APK files installed successfully."""
        return sum(1 for item in self.items if item.success)

    @property
    def failed(self) -> int:
        """Number of APK files that failed to install."""
        return sum(1 for item in self.items if not item.success and not item.cancelled)

    @property
    def skipped(self) -> int:
        """Number of APK files skipped because installation was cancelled."""
        return sum(1 for item in self.items if item.cancelled)
