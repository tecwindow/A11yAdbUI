# Changelog

All notable changes to **A11yAdbUI** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased] — Planned for Next Release

### Planned
- APK extraction directly from connected devices to the computer.
- Drag-and-drop APK installation inside the Apps tab.
- Advanced APK install flags (`allow downgrade` `-d` and `grant runtime permissions` `-g`).
- In-tab screenshot preview and clipboard copy.
- Bundled per-platform Android SDK `platform-tools` (`ADB`) inside release packages.
- Expanded integration with the optional `A11yAdbUI Android Bridge` companion app (app details, permissions inspection, conditional icon caching).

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
