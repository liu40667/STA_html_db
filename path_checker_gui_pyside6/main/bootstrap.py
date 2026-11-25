from __future__ import annotations

import os
import platform
import site
import sys
from pathlib import Path


MAIN_DIR = Path(__file__).resolve().parent
PACKAGE_DIR = MAIN_DIR.parent
VENDOR_LIB_ROOT_DIR = PACKAGE_DIR / "vendor_lib"
PLATFORM_VENDOR_DIRS = {
    "Darwin": "mac_lib",
    "Linux": "linux_lib",
    "Windows": "windows_lib",
}
LINUX_VENDOR_SOURCE_DIR = Path("/project/utility/linux_lib")
_LAST_LOGGED_VENDOR_KEY: tuple[str, str] | None = None


class VendorLibConfigurationError(RuntimeError):
    """Raised when the Linux vendor library link cannot be configured."""


def configure_vendor_lib(vendor_dir: str | Path | None = None, log: bool = True) -> Path:
    global _LAST_LOGGED_VENDOR_KEY

    vendor_path, source = resolve_vendor_lib_path(vendor_dir)
    if source == "platform:Linux":
        _ensure_linux_vendor_link(vendor_path)

    log_key = (source, str(vendor_path))
    if source != "platform:Linux" and log and log_key != _LAST_LOGGED_VENDOR_KEY:
        log_vendor_lib_selection(vendor_path, source)
        _LAST_LOGGED_VENDOR_KEY = log_key
    if not vendor_path.exists():
        return vendor_path

    site.addsitedir(str(vendor_path))
    if str(vendor_path) in sys.path:
        sys.path.remove(str(vendor_path))
    sys.path.insert(0, str(vendor_path))

    _prepend_env_path("QT_PLUGIN_PATH", vendor_path / "PySide6" / "Qt" / "plugins")
    _prepend_env_path("QML2_IMPORT_PATH", vendor_path / "PySide6" / "Qt" / "qml")
    _set_if_exists(
        "QTWEBENGINEPROCESS_PATH",
        vendor_path / "PySide6" / "Qt" / "libexec" / "QtWebEngineProcess",
    )
    return vendor_path


def _ensure_linux_vendor_link(vendor_path: Path) -> None:
    if vendor_path.exists():
        return

    if not LINUX_VENDOR_SOURCE_DIR.exists():
        raise VendorLibConfigurationError(
            "Linux vendor library source does not exist: "
            f"{LINUX_VENDOR_SOURCE_DIR}"
        )

    try:
        vendor_path.symlink_to(LINUX_VENDOR_SOURCE_DIR, target_is_directory=True)
    except OSError as exc:
        raise VendorLibConfigurationError(
            f"Failed to create Linux vendor library link: {exc}"
        ) from None


def resolve_vendor_lib_path(vendor_dir: str | Path | None = None) -> tuple[Path, str]:
    if vendor_dir:
        return Path(vendor_dir).expanduser().resolve(), "argument"

    env_path = os.environ.get("STA_PYSIDE_VENDOR_LIB")
    if env_path:
        return Path(env_path).expanduser().resolve(), "env:STA_PYSIDE_VENDOR_LIB"

    system_name = platform.system() or "Unknown"
    folder_name = PLATFORM_VENDOR_DIRS.get(system_name, f"{system_name.lower()}_lib")
    return VENDOR_LIB_ROOT_DIR / folder_name, f"platform:{system_name}"


def log_vendor_lib_selection(vendor_path: Path, source: str) -> None:
    print(
        "[STA PySide bootstrap] "
        f"system={platform.system() or 'Unknown'} "
        f"machine={platform.machine() or 'Unknown'} "
        f"python={sys.version_info.major}.{sys.version_info.minor} "
        f"source={source} "
        f"vendor_lib={vendor_path} "
        f"exists={vendor_path.exists()}",
        file=sys.stderr,
    )


def _prepend_env_path(env_name: str, path: Path) -> None:
    if not path.exists():
        return
    path_text = str(path)
    old_value = os.environ.get(env_name, "")
    parts = [item for item in old_value.split(os.pathsep) if item]
    if path_text in parts:
        parts.remove(path_text)
    os.environ[env_name] = os.pathsep.join([path_text] + parts)


def _set_if_exists(env_name: str, path: Path) -> None:
    if path.exists():
        os.environ.setdefault(env_name, str(path))
