# What's New in A11yAdbUI {#whats-new-title}

## Version 1.2.0 {#v1-2-0}

This release bundles Android Debug Bridge (`ADB` / `platform-tools`) across all operating system packages by default and adds batch APK installation, drag-and-drop install, APK extraction, and a silent uninstall fix on Windows.

- Bundled the latest official Google Android SDK `platform-tools` (`ADB`) inside Windows, Linux, and macOS release packages as the default provider (with automatic fallback to system `PATH` when absent).
- Added multi-APK batch installation from the Apps tab so you can select and install several `.apk` files at once.
- Added an accessible live installation report dialog reusing `AccessibleTextEditReadOnly`, displaying real progress (`%v / %m`), per-file results, Copy Report, and Cancel Installation controls.
- Added drag-and-drop APK installation inside the Apps tab, routed through the same batch installer and live report dialog.
- Added APK extraction (`E&xtract APK...`, `Alt+X`, and context menu) from connected devices to the computer, supporting both single APKs and split APKs saved inside a folder with safe, collision-free file names.
- Added advanced Apps tab filters (Status, Installer Source, Launchable vs Background/Services, and Size buckets) and ascending/descending sorting by Name, Package ID, Type, Status, Version, Total Size, App Data Size, APK Size, or Cache Size.
- Added real application size reporting (App, Data, Cache, Total) via `A11yAdbUI Android Bridge` using `StorageStatsManager` (`PACKAGE_USAGE_STATS` declared in XML only, never granted via ADB), with a non-blocking notice and an Open Bridge App button when permission is missing.
- Added cache-only **Clear Cache** action (`pm clear --cache-only` on **Android 14+**) in the Apps tab and context menu without wiping user data, showing a clear notice on older Android versions.
- Fixed silent Inno Setup uninstalls on Windows (`UninstallSilent()`) so automated package manager checks and upgrades (such as WinGet and Chocolatey) no longer hang on the custom confirmation modal.
- Updated `scripts/build.bat` to auto-detect any Inno Setup 6 or newer installation.
- Updated English and Arabic translations (aligned with official Google Android Arabic terminology), the User Guide, and documentation for version 1.2.0.

## Version 1.1.0 {#v1-1-0}

This release focuses on stability and performance fixes, an updated Android Bridge companion app, a new application icon across platforms, and simpler documentation.

We recommend installing this update for the latest improvements.

- Added the A11yAdbUI application icon across Windows, Linux, and macOS.
- Updated the bundled A11yAdbUI Android Bridge companion APK to version 1.1.0 with its new icon and runtime stability fixes.
- Fixed a stall where unplugging a device could block device monitoring and the window while shutting down Logcat.
- Added a two-minute timeout, output truncation, and a scrollback cap to the ADB command console so runaway commands cannot exhaust memory or flood screen readers.
- Fixed timed-out processes so they no longer wait indefinitely on pipes held by detached child processes.
- Improved responsiveness in the Apps and Logcat search filters by coalescing rapid typing instead of rebuilding the view on every keystroke.
- Freed the application-state lock during device discovery, published lifecycle events after committing state, and bounded discovery time.
- Bounded stopping screen recording during shutdown and removed the device-wide fallback signal.
- Increased the companion-app request timeout to outlast the device timeout and added a clear explanation in the Apps tab when the companion app fails to start.
- Added verification for the bundled companion APK hash, protocol frame bounds, and system app filtering.
- Fixed HTML documentation generation issues, documented the command console limits in the user guide, and simplified the presentation without emojis.
- Improved the release workflow with lint, type-check, and test gates, and updated repository links to `tecwindow`.

Note: ADB (`platform-tools`) is still not bundled in 1.1.0; install it separately using the instructions in the User Guide.

## Version 1.0.0 (Initial Official Release) {#v1-0-0}

We are pleased to introduce the first official, stable release of **A11yAdbUI**; an accessible, open-source graphical user interface for the Android Debug Bridge (ADB).

This release is designed to deliver a modern, comfortable, and seamless desktop experience that puts accessibility and screen reader compatibility at the top of its priorities, ensuring the tool is straightforward for beginners and dependable for developers and advanced users alike.

---

### Highlights of this Release:

- **Cross-Platform Desktop Support**: Full native support for **Windows**, **Linux**, and **macOS**, featuring tailored installers, portable archives, and seamless platform integration.
- **Accessibility-First Experience**: Complete compatibility with major desktop screen readers across operating systems—including NVDA, JAWS, and Windows Narrator on Windows, Orca on Linux, and VoiceOver on macOS—featuring concise labels, descriptive announcements, and high-contrast theming.
- **Smooth Keyboard Navigation**: Full keyboard navigation across all features and dialogs with logical focus order and no mouse dependency.
- **Direct Global Function Keys**:
  - `F1`: Open the comprehensive User Guide in interactive HTML format matching the selected interface language.
  - `F2`: Open the What's New dialog and release notes to explore recent changes.
  - `F3`: Check for new application updates immediately on demand.
- **Advanced Device Management**:
  - Instant automatic discovery of connected USB devices and emulators.
  - Wireless Wi-Fi connection and numeric pairing code support for Android 11+ devices.
  - Comprehensive diagnostic panel reporting device model, Android OS version, API level, and live battery percentage.
  - Safe reboot controls (Reboot System, Recovery mode, and Bootloader/Fastboot).
- **Comprehensive Application Management (Apps)**:
  - Browse and filter installed packages (User apps, System apps, and All apps).
  - Install APK packages with reinstall keeping data (`-r`) and cancellable installation.
  - Optional bundled companion app (**A11yAdbUI Android Bridge**, shipped as an APK) for real localized app names and icons.
  - Full app lifecycle control: Launch app, Force Stop unresponsive processes, Clear Data, Enable/Disable, and Uninstall (including stronger non-root system app fallbacks).
- **ADB Command Console & Shell**:
  - Safe command execution mode with command history navigation using Up and Down arrow keys.
  - Interactive terminal mode for continuous tools requiring live terminal sessions.
  - Fully accessible output viewer supporting arrow key reading and clipboard copying.
- **Live System Logs (Logcat)**:
  - High-performance circular buffer architecture preventing interface lag during heavy log bursts.
  - Instant filtering by log priority levels (Verbose, Debug, Info, Warning, Error, Fatal).
  - Real-time search, pause/resume streaming, and one-click text file export.
- **Screen & Media Tools**:
  - High-resolution screenshot capture saved as PNG files.
  - Device screen video recording in MP4 format with a live elapsed counter and safe file transfer.
- **Integrated In-App Updater**:
  - Optional non-intrusive update check upon program startup (configurable in Settings).
  - Accessible update dialog displaying release notes, download progress bar, and visible installer wizard launch protected by cryptographic SHA-256 checksum verification.
- **Visual & Linguistic Customization**:
  - Native bilingual support for Arabic and English with full RTL and LTR layout switching.
  - Three distinct themes: Dark theme, Light theme, and High Contrast theme tailored for low-vision users.

---

### Planned for the Next Release:

- **Advanced APK install flags** (allow downgrade `-d` and grant runtime permissions `-g`).
- **Screenshot preview and copy to clipboard** directly inside the Screen tab.
- **Expanded Android Bridge features** (deeper metadata, permissions inspection, and conditional icon caching).
