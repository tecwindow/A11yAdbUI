"""PackageManager application manager coordinating package operations."""

import dataclasses
import logging
import re
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

from a11yadbui.application.managers.bridge_manager import BridgeManager
from a11yadbui.application.managers.operation_manager import OperationManager
from a11yadbui.core.commands.adb_command import AdbCommand
from a11yadbui.core.errors.adb_error import explain_adb_install_error
from a11yadbui.core.events.event_bus import EventBus
from a11yadbui.core.interfaces.adb import AdbClient
from a11yadbui.core.models.bridge import BRIDGE_PACKAGE
from a11yadbui.core.models.package_info import (
    ApkInstallItemResult,
    BatchInstallResult,
    PackageInfo,
)
from a11yadbui.core.operations.cancellation import CancellationToken
from a11yadbui.core.operations.operation_result import OperationError, OperationResult
from a11yadbui.core.state.application_state import ApplicationState
from a11yadbui.localization import _

logger = logging.getLogger(__name__)

SYSTEM_PATH_PREFIXES = (
    "/system",
    "/vendor",
    "/product",
    "/apex",
    "/system_ext",
    "/odm",
    "/oem",
)

BRIDGE_FIRST_START_TIMEOUT = 30.0


class PackageManager:
    """Coordinates Android package querying, installation, and lifecycle management."""

    def __init__(
        self,
        adb_client: AdbClient,
        operation_manager: OperationManager,
        event_bus: EventBus,
        state: ApplicationState,
        bridge_manager: BridgeManager | None = None,
    ) -> None:
        self.adb_client = adb_client
        self.bridge_manager = bridge_manager
        self.operation_manager = operation_manager
        self.event_bus = event_bus
        self.state = state

    def list_packages(self, serial: str, filter_type: str = "all") -> list[PackageInfo]:
        """Fetch installed packages efficiently using structured ADB queries.

        Args:
            serial: Serial of target Android device.
            filter_type: "all", "user", or "system".

        Returns:
            List of PackageInfo domain objects.
        """
        logger.debug("Listing packages for device %s (filter: %s)", serial, filter_type)
        # 1. Query full package list with APK paths: "pm list packages -f -u"
        cmd_f = AdbCommand(
            command="shell",
            arguments=["pm", "list", "packages", "-f", "-u"],
            target_device=serial,
        )
        res_f = self.adb_client.execute_command(cmd_f, target_device=serial)
        if not res_f.success and not res_f.stdout:
            logger.warning(
                "Failed to query package list for device %s (exit: %d)", serial, res_f.exit_code
            )
            return []

        # 2. Query disabled packages: "pm list packages -d"
        cmd_d = AdbCommand(
            command="shell",
            arguments=["pm", "list", "packages", "-d"],
            target_device=serial,
        )
        res_d = self.adb_client.execute_command(cmd_d, target_device=serial)
        disabled_packages: set[str] = set()
        if res_d.success and res_d.stdout:
            for line in res_d.stdout.splitlines():
                line = line.strip()
                if line.startswith("package:"):
                    disabled_packages.add(line[len("package:") :].strip())

        # 3. Query installer sources: "pm list packages -i -u"
        installers = self._query_package_installers(serial)

        # 4. Query packages that provide a launcher activity
        launchable_packages = self._query_launchable_packages(serial)

        packages: list[PackageInfo] = []
        bridge_enabled = False
        for line in res_f.stdout.splitlines():
            line = line.strip()
            if not line.startswith("package:"):
                continue

            entry = line[len("package:") :].strip()
            # Format is "/path/to/apk=com.example.package"
            if "=" in entry:
                code_path, package_name = entry.rsplit("=", 1)
                code_path = code_path.strip()
                package_name = package_name.strip()
            else:
                code_path = None
                package_name = entry

            if not package_name:
                continue

            is_system = False
            if code_path:
                is_system = any(code_path.startswith(prefix) for prefix in SYSTEM_PATH_PREFIXES)

            is_enabled = package_name not in disabled_packages
            if package_name == BRIDGE_PACKAGE and is_enabled:
                bridge_enabled = True

            # Apply filter
            if filter_type == "user" and is_system:
                continue
            if filter_type == "system" and not is_system:
                continue

            is_launchable: bool | None = (
                package_name in launchable_packages if launchable_packages is not None else None
            )
            packages.append(
                PackageInfo(
                    package_name=package_name,
                    code_path=code_path,
                    is_system_app=is_system,
                    is_enabled=is_enabled,
                    installer=installers.get(package_name),
                    is_launchable=is_launchable,
                )
            )

        packages = self._add_bridge_metadata(serial, packages, bridge_enabled=bridge_enabled)
        packages.sort(key=lambda p: (p.display_name.casefold(), p.package_name))
        logger.info(
            "Found %d packages on device %s (filter: %s)", len(packages), serial, filter_type
        )
        return packages

    def _query_package_installers(self, serial: str) -> dict[str, str | None]:
        """Query installer package names for all packages via 'pm list packages -i -u'."""
        cmd = AdbCommand(
            command="shell",
            arguments=["pm", "list", "packages", "-i", "-u"],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)
        installers: dict[str, str | None] = {}
        if not res.success or not res.stdout:
            return installers

        for raw_line in res.stdout.splitlines():
            line = raw_line.strip()
            if not line.startswith("package:") or "installer=" not in line:
                continue
            pkg_part, installer_raw = line.split("installer=", 1)
            pkg_name = pkg_part[len("package:") :].strip()
            inst = installer_raw.strip()
            if pkg_name:
                installers[pkg_name] = None if not inst or inst.lower() == "null" else inst
        return installers

    def _query_launchable_packages(self, serial: str) -> set[str] | None:
        """Return package IDs exposing a MAIN/LAUNCHER activity, or None if unavailable."""
        cmd = AdbCommand(
            command="shell",
            arguments=[
                "cmd",
                "package",
                "query-activities",
                "--brief",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
            ],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)
        if not res.success or not res.stdout:
            return None

        launchable: set[str] = set()
        for raw_line in res.stdout.splitlines():
            line = raw_line.strip()
            if not line or "/" not in line or " " in line:
                continue
            pkg_name = line.split("/", 1)[0].strip()
            if pkg_name and _PACKAGE_NAME_RE.fullmatch(pkg_name):
                launchable.add(pkg_name)
        return launchable or None

    def _add_bridge_metadata(
        self, serial: str, packages: list[PackageInfo], *, bridge_enabled: bool = False
    ) -> list[PackageInfo]:
        """Add real names, versions, sizes and icon IDs if the device has the companion app."""
        if self.bridge_manager is None:
            return packages
        if not bridge_enabled:
            self.bridge_manager.mark_bridge_unavailable()
            return packages
        apps = {app.package_name: app for app in self.bridge_manager.get_apps(serial)}
        return [
            dataclasses.replace(
                package,
                label=app.label,
                version_name=app.version_name,
                version_code=app.version_code,
                icon_id=app.icon_id,
                app_bytes=app.app_bytes,
                data_bytes=app.data_bytes,
                cache_bytes=app.cache_bytes,
                total_bytes=app.total_bytes,
            )
            if (app := apps.get(package.package_name)) is not None
            else package
            for package in packages
        ]

    def install_bridge(self, serial: str, report: Callable[[str], None]) -> OperationResult:
        """Install the bundled companion app, open it, and wait until it answers."""
        bridge = self.bridge_manager
        if bridge is None or bridge.bundled is None:
            return OperationResult(
                success=False,
                error=OperationError(message=_("This copy of A11yAdbUI has no companion app.")),
            )
        result = self.install_apk(serial, bridge.bundled.apk_path)
        if not result.success:
            return result

        bridge.open_app(serial)
        report(
            _(
                "The companion app is installed. "
                "If your device asks to allow notifications, accept the request."
            )
        )
        if bridge.wait_until_ready(serial, BRIDGE_FIRST_START_TIMEOUT):
            return OperationResult(
                success=True,
                data=_("Connected to the companion app. Loading app names and icons."),
            )
        return OperationResult(
            success=False,
            error=OperationError(
                message=_(
                    "The companion app was installed but is not answering. Unlock the device, "
                    "open A11yAdbUI Android Bridge, then refresh the applications list."
                )
            ),
        )

    def get_package_details(self, serial: str, package_name: str) -> PackageInfo:
        """Fetch detailed metadata for a specific package via dumpsys."""
        cmd = AdbCommand(
            command="shell",
            arguments=["dumpsys", "package", package_name],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)
        version_name: str | None = None
        version_code: int | None = None
        installer: str | None = None
        code_path: str | None = None
        is_system = False
        is_enabled = True

        if res.success and res.stdout:
            for raw_line in res.stdout.splitlines():
                line = raw_line.strip()
                if line.startswith("versionName="):
                    version_name = line.split("=", 1)[1].strip()
                elif line.startswith("versionCode="):
                    parts = line.split("=", 1)[1].strip().split()
                    try:
                        version_code = int(parts[0])
                    except (ValueError, IndexError):
                        pass
                elif line.startswith("installerPackageName="):
                    installer = line.split("=", 1)[1].strip() or None
                elif line.startswith("codePath="):
                    code_path = line.split("=", 1)[1].strip()
                    if code_path:
                        is_system = any(
                            code_path.startswith(prefix) for prefix in SYSTEM_PATH_PREFIXES
                        )
                elif "enabled=2" in line or "enabled=3" in line or "enabled=4" in line:
                    is_enabled = False

        return PackageInfo(
            package_name=package_name,
            version_name=version_name,
            version_code=version_code,
            is_system_app=is_system,
            is_enabled=is_enabled,
            installer=installer,
            code_path=code_path,
        )

    def install_apk(
        self,
        serial: str,
        apk_path: Path | str,
        reinstall: bool = True,
        cancellation_token: CancellationToken | None = None,
    ) -> OperationResult:
        """Install an APK file onto the target device."""
        path = Path(apk_path)
        logger.info("Installing APK %s onto device %s (reinstall=%s)", path.name, serial, reinstall)
        if not path.exists():
            logger.warning("APK file not found: %s", path)
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_("The selected APK file could not be found."),
                    technical_details=f"File does not exist: {path}",
                ),
            )
        if not path.is_file():
            logger.warning("APK path is not a file: %s", path)
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_("The selected path is not a valid file."),
                    technical_details=f"Path is not a regular file: {path}",
                ),
            )

        args = ["-r", str(path)] if reinstall else [str(path)]
        cmd = AdbCommand(command="install", arguments=args, target_device=serial)

        res = self.adb_client.execute_command(
            cmd,
            target_device=serial,
            cancellation_token=cancellation_token,
        )

        output = (res.stdout + " " + res.stderr).strip()
        if cancellation_token and cancellation_token.is_cancelled:
            logger.info("APK installation cancelled by user for %s on device %s", path.name, serial)
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_("APK installation was cancelled."),
                    technical_details="Cancelled by user.",
                    is_cancelled=True,
                ),
            )

        if "Success" in res.stdout:
            logger.info("Successfully installed APK %s on device %s", path.name, serial)
            return OperationResult(
                success=True,
                data=_("Application installed successfully."),
            )

        explanation = explain_adb_install_error(output)
        logger.error(
            "Failed to install APK %s on device %s: %s (exit: %d)",
            path.name,
            serial,
            explanation,
            res.exit_code,
        )
        return OperationResult(
            success=False,
            error=OperationError(
                message=explanation,
                technical_details=output or f"Exit code {res.exit_code}",
                exit_code=res.exit_code,
            ),
        )

    def install_apks(
        self,
        serial: str,
        apk_paths: Sequence[Path | str],
        reinstall: bool = True,
        cancellation_token: CancellationToken | None = None,
        on_progress: Callable[[int, int, str, ApkInstallItemResult | None], None] | None = None,
    ) -> OperationResult:
        """Install one or more APK files sequentially and report per-file outcomes."""
        paths = [Path(p) for p in apk_paths]
        total = len(paths)
        if total == 0:
            return OperationResult(
                success=False,
                error=OperationError(message=_("No APK files were selected.")),
            )

        items: list[ApkInstallItemResult] = []
        batch_cancelled = False

        for index, path in enumerate(paths, start=1):
            if cancellation_token and cancellation_token.is_cancelled:
                batch_cancelled = True
                for remaining in paths[index - 1 :]:
                    skip_msg = _("Skipped (installation cancelled).")
                    skipped_item = ApkInstallItemResult(
                        apk_name=remaining.name,
                        apk_path=str(remaining),
                        success=False,
                        message=skip_msg,
                        cancelled=True,
                    )
                    items.append(skipped_item)
                    if on_progress is not None:
                        on_progress(len(items), total, skip_msg, skipped_item)
                break

            start_msg = _("Installing {index} of {total}: {name}...").format(
                index=index, total=total, name=path.name
            )
            if on_progress is not None:
                on_progress(index, total, start_msg, None)

            res = self.install_apk(
                serial=serial,
                apk_path=path,
                reinstall=reinstall,
                cancellation_token=cancellation_token,
            )

            was_cancelled = bool(res.error and res.error.is_cancelled) or bool(
                cancellation_token and cancellation_token.is_cancelled
            )
            if res.success:
                item_msg = (
                    str(res.data)
                    if (isinstance(res.data, str) and res.data)
                    else _("Application installed successfully.")
                )
                item = ApkInstallItemResult(
                    apk_name=path.name,
                    apk_path=str(path),
                    success=True,
                    message=item_msg,
                )
            elif was_cancelled:
                batch_cancelled = True
                item = ApkInstallItemResult(
                    apk_name=path.name,
                    apk_path=str(path),
                    success=False,
                    message=res.error_message or _("APK installation was cancelled."),
                    technical_details=res.error.technical_details or "" if res.error else "",
                    cancelled=True,
                )
            else:
                item = ApkInstallItemResult(
                    apk_name=path.name,
                    apk_path=str(path),
                    success=False,
                    message=res.error_message or _("Unknown error"),
                    technical_details=res.error.technical_details or "" if res.error else "",
                )

            items.append(item)
            if on_progress is not None:
                on_progress(index, total, item.message, item)

            if was_cancelled:
                for remaining in paths[index:]:
                    skip_msg = _("Skipped (installation cancelled).")
                    skipped_item = ApkInstallItemResult(
                        apk_name=remaining.name,
                        apk_path=str(remaining),
                        success=False,
                        message=skip_msg,
                        cancelled=True,
                    )
                    items.append(skipped_item)
                    if on_progress is not None:
                        on_progress(len(items), total, skip_msg, skipped_item)
                break

        summary = BatchInstallResult(items=tuple(items), cancelled=batch_cancelled)
        if batch_cancelled:
            return OperationResult(
                success=False,
                data=summary,
                error=OperationError(
                    message=_("APK installation was cancelled."),
                    is_cancelled=True,
                ),
            )
        if summary.failed > 0:
            if total == 1:
                only = summary.items[0]
                return OperationResult(
                    success=False,
                    data=summary,
                    error=OperationError(
                        message=only.message,
                        technical_details=only.technical_details or None,
                    ),
                )
            return OperationResult(
                success=False,
                data=summary,
                error=OperationError(
                    message=_(
                        "Installed {succeeded} of {total} applications ({failed} failed)."
                    ).format(
                        succeeded=summary.succeeded,
                        total=summary.total,
                        failed=summary.failed,
                    )
                ),
            )
        return OperationResult(success=True, data=summary)

    def get_package_apk_paths(self, serial: str, package_name: str) -> list[str]:
        """Return all remote APK paths installed for the given package via 'pm path'."""
        cmd = AdbCommand(
            command="shell",
            arguments=["pm", "path", package_name],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)
        if not res.success and not res.stdout:
            return []
        paths: list[str] = []
        for raw_line in res.stdout.splitlines():
            line = raw_line.strip()
            if line.startswith("package:"):
                remote_path = line[len("package:") :].strip()
                if remote_path:
                    paths.append(remote_path)
        return paths

    def extract_apk(
        self,
        serial: str,
        package_name: str,
        destination: Path | str,
        cancellation_token: CancellationToken | None = None,
    ) -> OperationResult:
        """Pull installed APK file(s) for a package from the device to the computer.

        Supports both single APKs and split APKs returned by ``pm path``.
        """
        logger.info(
            "Extracting APK(s) for %s from device %s to %s", package_name, serial, destination
        )
        if cancellation_token and cancellation_token.is_cancelled:
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_("APK extraction was cancelled."),
                    technical_details="Cancelled before start.",
                    is_cancelled=True,
                ),
            )

        remote_paths = self.get_package_apk_paths(serial, package_name)
        if not remote_paths:
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_("Could not locate APK files for '{package_name}'.").format(
                        package_name=package_name
                    ),
                    technical_details=f"pm path {package_name} returned no entries.",
                ),
            )

        dest_path = Path(destination)
        safe_pkg = _sanitize_filename(package_name) or "application"

        if len(remote_paths) == 1:
            remote_path = remote_paths[0]
            if dest_path.exists() and dest_path.is_dir():
                target_file = dest_path / f"{safe_pkg}.apk"
            else:
                target_file = dest_path
            target_file.parent.mkdir(parents=True, exist_ok=True)
            pull_res = self.adb_client.execute_command(
                AdbCommand(
                    command="pull",
                    arguments=[remote_path, str(target_file)],
                    target_device=serial,
                ),
                target_device=serial,
                cancellation_token=cancellation_token,
            )
            if cancellation_token and cancellation_token.is_cancelled:
                return OperationResult(
                    success=False,
                    error=OperationError(
                        message=_("APK extraction was cancelled."),
                        technical_details="Cancelled by user.",
                        is_cancelled=True,
                    ),
                )
            output = (pull_res.stdout + " " + pull_res.stderr).strip()
            if pull_res.success and target_file.is_file():
                logger.info("Extracted APK %s to %s", package_name, target_file)
                return OperationResult(
                    success=True,
                    data=_("APK extracted successfully to:\n{path}").format(path=str(target_file)),
                )
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_("Failed to extract APK for '{package_name}'.").format(
                        package_name=package_name
                    ),
                    technical_details=output or f"Exit code {pull_res.exit_code}",
                    exit_code=pull_res.exit_code,
                ),
            )

        # Split APKs: place every APK inside a dedicated folder.
        if dest_path.suffix.lower() == ".apk":
            target_dir = dest_path.with_suffix("")
        else:
            target_dir = dest_path / safe_pkg
        target_dir.mkdir(parents=True, exist_ok=True)

        used_names: set[str] = set()
        extracted_count = 0
        for remote_path in remote_paths:
            if cancellation_token and cancellation_token.is_cancelled:
                return OperationResult(
                    success=False,
                    error=OperationError(
                        message=_("APK extraction was cancelled."),
                        technical_details="Cancelled by user.",
                        is_cancelled=True,
                    ),
                )
            raw_name = PurePosixPath(remote_path).name or "split.apk"
            safe_name = _unique_apk_filename(raw_name, used_names)
            target_file = target_dir / safe_name
            pull_res = self.adb_client.execute_command(
                AdbCommand(
                    command="pull",
                    arguments=[remote_path, str(target_file)],
                    target_device=serial,
                ),
                target_device=serial,
                cancellation_token=cancellation_token,
            )
            output = (pull_res.stdout + " " + pull_res.stderr).strip()
            if cancellation_token and cancellation_token.is_cancelled:
                return OperationResult(
                    success=False,
                    error=OperationError(
                        message=_("APK extraction was cancelled."),
                        technical_details="Cancelled by user.",
                        is_cancelled=True,
                    ),
                )
            if not (pull_res.success and target_file.is_file()):
                return OperationResult(
                    success=False,
                    error=OperationError(
                        message=_("Failed to extract split APK '{name}'.").format(name=safe_name),
                        technical_details=output or f"Exit code {pull_res.exit_code}",
                        exit_code=pull_res.exit_code,
                    ),
                )
            extracted_count += 1

        logger.info(
            "Extracted %d split APKs for %s to %s", extracted_count, package_name, target_dir
        )
        return OperationResult(
            success=True,
            data=_("Extracted {count} APK files (split APK) to:\n{path}").format(
                count=extracted_count,
                path=str(target_dir),
            ),
        )

    def uninstall_package(
        self,
        serial: str,
        package_name: str,
        keep_data: bool = False,
        force_system: bool = False,
    ) -> OperationResult:
        """Uninstall an application, optionally trying stronger system-app fallbacks."""
        logger.info(
            "Uninstalling package %s from device %s (keep_data=%s, force_system=%s)",
            package_name,
            serial,
            keep_data,
            force_system,
        )
        args = ["-k", package_name] if keep_data else [package_name]
        cmd = AdbCommand(command="uninstall", arguments=args, target_device=serial)
        res = self.adb_client.execute_command(cmd, target_device=serial)

        output = (res.stdout + " " + res.stderr).strip()
        if "Success" in res.stdout:
            logger.info("Successfully uninstalled package %s from device %s", package_name, serial)
            return OperationResult(
                success=True,
                data=_("Package '{package_name}' uninstalled successfully.").format(
                    package_name=package_name
                ),
            )

        if not force_system:
            logger.error(
                "Failed to uninstall package %s from device %s: %s", package_name, serial, output
            )
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_("Could not uninstall '{package_name}'.").format(
                        package_name=package_name
                    ),
                    technical_details=output,
                ),
            )

        return self._uninstall_system_fallbacks(
            serial=serial,
            package_name=package_name,
            keep_data=keep_data,
            initial_output=output,
        )

    def _uninstall_system_fallbacks(
        self,
        *,
        serial: str,
        package_name: str,
        keep_data: bool,
        initial_output: str,
    ) -> OperationResult:
        """Try stronger non-root ADB removal/disable commands for stubborn system apps."""
        attempts: list[str] = [f"adb uninstall: {initial_output or 'failed'}"]

        # 1 & 2: User-0 package removal via `pm uninstall` then `cmd package uninstall`
        user0_base = (
            ["uninstall", "-k", "--user", "0", package_name]
            if keep_data
            else [
                "uninstall",
                "--user",
                "0",
                package_name,
            ]
        )
        user0_commands: list[tuple[str, list[str]]] = [
            ("pm uninstall --user 0", ["pm", *user0_base]),
            ("cmd package uninstall --user 0", ["cmd", "package", *user0_base]),
        ]
        for label, shell_args in user0_commands:
            res = self.adb_client.execute_command(
                AdbCommand(command="shell", arguments=shell_args, target_device=serial),
                target_device=serial,
            )
            out = (res.stdout + " " + res.stderr).strip()
            if "Success" in res.stdout:
                logger.info(
                    "Successfully uninstalled system package %s on %s via '%s'",
                    package_name,
                    serial,
                    label,
                )
                return OperationResult(
                    success=True,
                    data=_(
                        "Package '{package_name}' uninstalled for the current user (user 0)."
                    ).format(package_name=package_name),
                )
            attempts.append(f"{label}: {out or f'exit {res.exit_code}'}")

        # 3: Disable for user 0 when OEM firmware blocks uninstall (e.g. MIUI protected apps)
        disable_res = self.adb_client.execute_command(
            AdbCommand(
                command="shell",
                arguments=["pm", "disable-user", "--user", "0", package_name],
                target_device=serial,
            ),
            target_device=serial,
        )
        disable_out = (disable_res.stdout + " " + disable_res.stderr).strip()
        if disable_res.success and (
            "disabled" in disable_out.lower() or "new state" in disable_out.lower()
        ):
            logger.info(
                "Disabled protected system package %s for user 0 on %s", package_name, serial
            )
            return OperationResult(
                success=True,
                data=_(
                    "Could not uninstall '{package_name}' due to system restrictions, "
                    "so it was disabled for the current user instead."
                ).format(package_name=package_name),
            )
        attempts.append(
            f"pm disable-user --user 0: {disable_out or f'exit {disable_res.exit_code}'}"
        )

        # 4: Hide package as final non-root fallback
        hide_res = self.adb_client.execute_command(
            AdbCommand(
                command="shell",
                arguments=["pm", "hide", "--user", "0", package_name],
                target_device=serial,
            ),
            target_device=serial,
        )
        hide_out = (hide_res.stdout + " " + hide_res.stderr).strip()
        if hide_res.success and "hidden state: true" in hide_out.lower():
            logger.info("Hid protected system package %s for user 0 on %s", package_name, serial)
            return OperationResult(
                success=True,
                data=_(
                    "Could not uninstall '{package_name}' due to system restrictions, "
                    "so it was hidden for the current user instead."
                ).format(package_name=package_name),
            )
        attempts.append(f"pm hide --user 0: {hide_out or f'exit {hide_res.exit_code}'}")

        details = "\n".join(attempts)
        logger.error(
            "All system removal attempts failed for %s on %s:\n%s",
            package_name,
            serial,
            details,
        )
        return OperationResult(
            success=False,
            error=OperationError(
                message=_(
                    "Could not remove or disable '{package_name}'. This system package is "
                    "protected by the device firmware and cannot be removed without root access."
                ).format(package_name=package_name),
                technical_details=details,
            ),
        )

    def clear_data(self, serial: str, package_name: str) -> OperationResult:
        """Clear application data and cache."""
        cmd = AdbCommand(
            command="shell",
            arguments=["pm", "clear", package_name],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)

        output = (res.stdout + " " + res.stderr).strip()
        if "Success" in res.stdout:
            return OperationResult(
                success=True,
                data=_("Application data cleared for '{package_name}'.").format(
                    package_name=package_name
                ),
            )

        return OperationResult(
            success=False,
            error=OperationError(
                message=_("Could not clear data for '{package_name}'.").format(
                    package_name=package_name
                ),
                technical_details=output,
            ),
        )

    def clear_cache(self, serial: str, package_name: str) -> OperationResult:
        """Clear only application cache via 'pm clear --cache-only' (Android 14+).

        Never falls back to ``pm clear`` without ``--cache-only``, since that would
        wipe user data, logins, and databases.
        """
        cmd = AdbCommand(
            command="shell",
            arguments=["pm", "clear", "--cache-only", package_name],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)

        output = (res.stdout + " " + res.stderr).strip()
        if "Success" in res.stdout:
            return OperationResult(
                success=True,
                data=_("Application cache cleared for '{package_name}'.").format(
                    package_name=package_name
                ),
            )

        lowered = output.lower()
        if "unknown option" in lowered or "--cache-only" in lowered:
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_(
                        "Clearing cache only is not supported on this Android version "
                        "(Android 14 or newer is required). Use Clear Data instead, or "
                        "clear the cache from Android Settings."
                    ),
                    technical_details=output,
                ),
            )

        return OperationResult(
            success=False,
            error=OperationError(
                message=_("Could not clear cache for '{package_name}'.").format(
                    package_name=package_name
                ),
                technical_details=output,
            ),
        )

    def force_stop(self, serial: str, package_name: str) -> OperationResult:
        """Force stop a running application."""
        cmd = AdbCommand(
            command="shell",
            arguments=["am", "force-stop", package_name],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)

        if res.success:
            return OperationResult(
                success=True,
                data=_("Force stopped '{package_name}'.").format(package_name=package_name),
            )

        return OperationResult(
            success=False,
            error=OperationError(
                message=_("Could not force stop '{package_name}'.").format(
                    package_name=package_name
                ),
                technical_details=res.stderr or res.stdout,
            ),
        )

    def enable_package(self, serial: str, package_name: str) -> OperationResult:
        """Enable a disabled package."""
        cmd = AdbCommand(
            command="shell",
            arguments=["pm", "enable", package_name],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)

        output = (res.stdout + " " + res.stderr).strip()
        if res.success and ("enabled" in output.lower() or "new state" in output.lower()):
            return OperationResult(
                success=True,
                data=_("Package '{package_name}' enabled successfully.").format(
                    package_name=package_name
                ),
            )

        return OperationResult(
            success=False,
            error=OperationError(
                message=_("Could not enable '{package_name}'.").format(package_name=package_name),
                technical_details=output,
            ),
        )

    def disable_package(self, serial: str, package_name: str) -> OperationResult:
        """Disable an application package for user 0."""
        cmd = AdbCommand(
            command="shell",
            arguments=["pm", "disable-user", "--user", "0", package_name],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)

        output = (res.stdout + " " + res.stderr).strip()
        if res.success and ("disabled" in output.lower() or "new state" in output.lower()):
            return OperationResult(
                success=True,
                data=_("Package '{package_name}' disabled successfully.").format(
                    package_name=package_name
                ),
            )

        return OperationResult(
            success=False,
            error=OperationError(
                message=_("Could not disable '{package_name}'.").format(package_name=package_name),
                technical_details=output,
            ),
        )

    def launch_package(self, serial: str, package_name: str) -> OperationResult:
        """Launch the default launcher activity of an application using monkey."""
        cmd = AdbCommand(
            command="shell",
            arguments=["monkey", "-p", package_name, "-c", "android.intent.category.LAUNCHER", "1"],
            target_device=serial,
        )
        res = self.adb_client.execute_command(cmd, target_device=serial)

        output = (res.stdout + " " + res.stderr).strip()
        if "No activities found to run" in output:
            return OperationResult(
                success=False,
                error=OperationError(
                    message=_(
                        "Cannot launch '{package_name}': This package does not provide "
                        "a launchable home-screen activity."
                    ).format(package_name=package_name),
                    technical_details=output,
                ),
            )

        if res.success or "Events injected: 1" in output:
            return OperationResult(
                success=True,
                data=_("Launched '{package_name}' successfully.").format(package_name=package_name),
            )

        return OperationResult(
            success=False,
            error=OperationError(
                message=_("Could not launch '{package_name}'.").format(package_name=package_name),
                technical_details=output,
            ),
        )


_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_PACKAGE_NAME_RE = re.compile(r"[A-Za-z0-9._]+")


def _sanitize_filename(name: str) -> str:
    """Replace characters unsafe for Windows/POSIX file names."""
    cleaned = _INVALID_FILENAME_CHARS.sub("_", name).strip().strip(".")
    return cleaned


def _unique_apk_filename(raw_name: str, used: set[str]) -> str:
    """Return a sanitized, collision-free APK filename within a target directory."""
    cleaned = _sanitize_filename(raw_name) or "part.apk"
    if not cleaned.lower().endswith(".apk"):
        cleaned = f"{cleaned}.apk"
    candidate = cleaned
    stem = candidate[:-4]
    counter = 2
    while candidate.lower() in used:
        candidate = f"{stem}_{counter}.apk"
        counter += 1
    used.add(candidate.lower())
    return candidate
