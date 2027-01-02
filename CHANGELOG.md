# Changelog

All notable changes to **A11yAdbUI** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned
- Advanced APK install flags (`allow downgrade` `-d` and `grant runtime permissions` `-g`).
- In-tab screenshot preview and clipboard copy.
- Expanded integration with the optional `A11yAdbUI Android Bridge` companion app (app details, permissions inspection, conditional icon caching).

## [1.2.0] - 2027-01-02

### Added
- Bundled latest official Google Android SDK `platform-tools` (`ADB`) across Windows, Linux, and macOS release packages via `scripts/fetch_platform_tools.py`, with safe archive extraction and executable permission preservation.
- Multi-APK batch installation in the Apps tab using multi-file selection (`QFileDialog.getOpenFileNames`).
- Accessible live installation report dialog (`ApkInstallDialog`) reusing `AccessibleTextEditReadOnly`, with real progress (`%v / %m`), Copy Report, Cancel Installation, and safe close handling while installing.
- Drag-and-drop APK installation inside the Apps tab, accepting local `.apk` files and reusing the batch installation flow and report dialog.
- APK extraction (`E&xtract APK...`, `Alt+X`, and context menu action) from connected devices to the computer, supporting both single APKs and split APKs (saved into a folder with sanitized, collision-free file names).
- Advanced Apps tab filters (Status, Installer Source via `pm list packages -i -u`, Launchable vs Background/Services via `cmd package query-activities`, and Size buckets) with ascending/descending sorting by Name, Package ID, Type, Status, Version, Total Size, App Data Size, APK Size, or Cache Size.
- Real application size display (Total / App / Data / Cache) powered by the optional `A11yAdbUI Android Bridge` companion app (`StorageStatsManager`, `PACKAGE_USAGE_STATS` declared in XML only and never granted via ADB), with non-blocking status notices and an `Open Bridge App` button when Usage Access is missing.
- Cache-only `Clear Cache` action (`pm clear --cache-only`, Android 14+) in the Apps tab and context menu, refusing to fall back to `pm clear` so user data is never wiped accidentally.
- Complete English and Arabic translations aligned with official Google Android Arabic documentation terminology.

### Changed
- Updated `scripts/build.bat`, `scripts/build.sh`, and `.github/workflows/release.yml` to fetch, bundle, verify, and preserve executable permissions for `platform-tools` (`ADB`) automatically on all platforms; bundled ADB remains the default provider with fallback to system `PATH` when absent.
- Updated Apps tab installation button label to `Install A&PK(s)...`.
- Updated `scripts/build.bat` to auto-detect any Inno Setup 6 or newer installation.
- Updated documentation, User Guide, and What's New notes for version 1.2.0.

### Fixed
- Skipped the custom uninstall confirmation modal dialog during silent Inno Setup uninstalls (`UninstallSilent()`), preventing automated verification and upgrades (such as Chocolatey and WinGet) from hanging.

## [1.1.0] - 2027-01-02

### Added
- Application icon and desktop branding across Windows (`.ico`), Linux (`.png`), and macOS (`.icns` / `.app` bundle).
- Bundled **A11yAdbUI Android Bridge v1.1.0** companion APK (`version_code` 2) with updated launcher icon and runtime reliability fixes.
- `CHANGELOG.md` and `SECURITY.md` documentation files.

### Changed
- Improved the release workflow with a lint, type-check, and test gate, bilingual release notes, Linux package dependencies, and macOS `.app` bundle packaging.
- Updated documentation to align with shipped features, repository links under `tecwindow`, and simplified formatting without emojis.
- Documented the command console timeout (2 minutes) and output cap in the English and Arabic user guides.

### Fixed
- Unplugging a device no longer stalls device monitoring (and, behind it, the window) while a Logcat stream is shutting down.
- The command console now bounds every command it runs: a command that never returns is stopped, and output that never ends is truncated instead of growing in memory until the application dies.
- A timed-out process no longer waits forever for pipes a detached grandchild may still hold, which previously lost the worker thread running the operation.
- Typing in the Apps search box and in the Logcat text filters is coalesced, so filtering no longer rebuilds the whole view on every keystroke.
- Device discovery no longer holds the application-state lock across the `adb devices` query, and its lifecycle events are published after the new state is committed, so every handler sees the state the event describes.
- Device discovery is now bounded in time, so an unresponsive ADB server cannot freeze the device list indefinitely.
- Stopping a screen recording is bounded during shutdown and no longer falls back to signalling every `screenrecord` process on the device.
- The companion-app request timeout now outlasts the device's own, so a late answer can no longer be mistaken for a corrupted stream and drop a healthy connection.
- The Apps tab now explains why application names and icons are missing when the companion app fails to start, instead of silently showing raw package ids.
- The command console's scrollback is capped, so a command with very large output no longer freezes the window and floods screen readers.
- Verified bundled Android Bridge APK hash, protocol frame bounds, and system app filtering.
- Fixed HTML documentation generation (`</tbody>` tag, italic parsing, and Markdown fallback).

### Notes
- Android Debug Bridge (`ADB` / `platform-tools`) is **not bundled** in 1.1.0; see [Installing ADB](README.md#installing-adb) for per-platform installation instructions.

## [1.0.0] - 2026-12-14

### Added
- Accessible cross-platform PySide6 GUI supporting Windows, Linux, and macOS with screen-reader labels, focus management, keyboard navigation, and mnemonics (`Alt+letter`).
- Real-time device discovery, diagnostics, safe reboot options, wireless TCP/IP connection, and Android 11+ wireless pairing (QR code with mDNS and 6-digit pairing code).
- Application management: list and filter packages (`All`, `User`, `System`), cancellable APK installation (`-r`), launch, force stop, view details, clear data, enable/disable, and uninstall with stronger non-root system app fallbacks (`--user 0` / `pm disable-user` / `pm hide`).
- Optional bundled companion APK (`A11yAdbUI Android Bridge`) for localized app labels and cached app icons over local ADB forwarding (`localabstract:a11yadbui_bridge`).
- Safe ADB command console with persistent command history and explicit advanced/interactive shell mode.
- Live Logcat viewer with circular buffer, priority filtering, search, pause/resume, and `.txt` export.
- Screen tools: full-resolution PNG screenshot capture/save and MP4 screen recording with elapsed timer.
- Bilingual English and Arabic UI (LTR/RTL) with Dark, Light, and High Contrast themes.
- Built-in updater with HTTPS host allowlist, mandatory SHA-256 verification, and visible installer/package launch.
- Configurable ADB server exit policy and smart ADB path resolution (`PATH`, optional local `platform-tools`, or custom executable).
- Desktop application icons across Windows (`.ico`), Linux (`.png`), and macOS (`.icns` / `.app` bundle).

### Notes
- Android Debug Bridge (`ADB` / `platform-tools`) is **not bundled** in v1.0.0; see [Installing ADB](README.md#installing-adb) for per-platform installation instructions.
