from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from path_checker_gui_pyside6.main.bootstrap import (
    VENDOR_LIB_ROOT_DIR,
    configure_vendor_lib,
    resolve_vendor_lib_path,
)


class TestVendorBootstrap(unittest.TestCase):
    def test_configure_vendor_lib_adds_vendor_path_before_imports(self):
        original_path = list(sys.path)
        original_qt_plugin_path = os.environ.get("QT_PLUGIN_PATH")
        original_qml_path = os.environ.get("QML2_IMPORT_PATH")
        original_webengine_path = os.environ.get("QTWEBENGINEPROCESS_PATH")

        with tempfile.TemporaryDirectory() as tmp_dir:
            vendor_dir = Path(tmp_dir)
            qt_dir = vendor_dir / "PySide6" / "Qt"
            (qt_dir / "plugins").mkdir(parents=True)
            (qt_dir / "qml").mkdir(parents=True)
            (qt_dir / "libexec").mkdir(parents=True)
            (qt_dir / "libexec" / "QtWebEngineProcess").touch()

            try:
                configured_path = configure_vendor_lib(vendor_dir, log=False)

                self.assertEqual(configured_path, vendor_dir.resolve())
                self.assertEqual(sys.path[0], str(vendor_dir.resolve()))
                self.assertIn(
                    str((qt_dir / "plugins").resolve()),
                    os.environ.get("QT_PLUGIN_PATH", ""),
                )
                self.assertIn(
                    str((qt_dir / "qml").resolve()),
                    os.environ.get("QML2_IMPORT_PATH", ""),
                )
                self.assertEqual(
                    os.environ.get("QTWEBENGINEPROCESS_PATH"),
                    str((qt_dir / "libexec" / "QtWebEngineProcess").resolve()),
                )
            finally:
                sys.path[:] = original_path
                _restore_env("QT_PLUGIN_PATH", original_qt_plugin_path)
                _restore_env("QML2_IMPORT_PATH", original_qml_path)
                _restore_env("QTWEBENGINEPROCESS_PATH", original_webengine_path)

    def test_default_vendor_lib_uses_mac_folder_on_darwin(self):
        with patch("path_checker_gui_pyside6.main.bootstrap.platform.system", return_value="Darwin"):
            path, source = resolve_vendor_lib_path()

        self.assertEqual(path, (VENDOR_LIB_ROOT_DIR / "mac_lib").resolve())
        self.assertEqual(source, "platform:Darwin")

    def test_default_vendor_lib_uses_linux_folder_on_linux(self):
        with patch("path_checker_gui_pyside6.main.bootstrap.platform.system", return_value="Linux"):
            path, source = resolve_vendor_lib_path()

        self.assertEqual(path, (VENDOR_LIB_ROOT_DIR / "linux_lib").resolve())
        self.assertEqual(source, "platform:Linux")


def _restore_env(env_name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(env_name, None)
    else:
        os.environ[env_name] = value


if __name__ == "__main__":
    unittest.main()
