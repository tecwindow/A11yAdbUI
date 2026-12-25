# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in **A11yAdbUI** or the companion **A11yAdbUI Android Bridge**, please **do not** disclose it in a public issue before it can be addressed.

Please report it privately via GitHub Security Advisories for the repository:
- https://github.com/tecwindow/A11yAdbUI/security/advisories/new

Include, where possible:
- A clear description of the issue and its potential impact.
- Steps to reproduce or a minimal proof of concept.
- Affected version, operating system, and ADB/Android version.

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `1.0.x` | Yes |

## Security Model

- **No hidden shell execution**: Normal ADB operations invoke `adb` using explicit argument arrays without `shell=True`. Advanced interactive shell mode is clearly labeled and requires explicit user opt-in.
- **No network exposure from the companion app**: The bundled `A11yAdbUI Android Bridge` APK declares no `INTERNET` permission and listens only on a local abstract Unix socket (`localabstract:a11yadbui_bridge`) reached through `adb forward` on `127.0.0.1`. It verifies peer UIDs (`shell`, `root`, or itself) and rejects other Android apps.
- **Verified updates**: The in-app updater accepts only HTTPS downloads from allowed GitHub release hosts (re-checked after redirects), requires a valid SHA-256 checksum, downloads into a private temporary directory with sanitized filenames, and keeps installer wizards visible instead of running silently.
- **Command history hygiene**: Sensitive wireless pairing values are excluded from persistent command history.
- **Confirmation for dangerous actions**: Destructive package operations request confirmation (configurable in Settings).
