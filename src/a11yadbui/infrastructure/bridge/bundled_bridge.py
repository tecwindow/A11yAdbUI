"""Locates the companion APK shipped with A11yAdbUI."""

import hashlib
import json
import logging
from pathlib import Path

from a11yadbui.core.models.bridge import BundledBridge

logger = logging.getLogger(__name__)

APK_NAME = "a11yadbui-bridge.apk"


def find_bundled_bridge(search_dirs: list[Path]) -> BundledBridge | None:
    """Return the bundled companion APK, or None if this build has none or it fails verification."""
    for base in search_dirs:
        directory = base / "resources" / "android-bridge"
        apk_path = directory / APK_NAME
        if not apk_path.is_file():
            continue
        try:
            info = json.loads((directory / "bridge.json").read_text(encoding="utf-8"))
            expected_sha = info.get("sha256")
            if isinstance(expected_sha, str) and expected_sha.strip():
                actual_sha = hashlib.sha256(apk_path.read_bytes()).hexdigest()
                if actual_sha.lower() != expected_sha.strip().lower():
                    logger.warning(
                        "Ignoring bundled companion APK in %s: SHA-256 mismatch", directory
                    )
                    continue
            return BundledBridge(apk_path=apk_path, version_code=int(info["version_code"]))
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.warning("Ignoring bundled companion APK in %s: %s", directory, e)
    return None
