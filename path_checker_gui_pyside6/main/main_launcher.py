from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path


MAIN_DIR = Path(__file__).resolve().parent
PACKAGE_DIR = MAIN_DIR.parent


def setup_error_logging() -> None:
    log_dir = PACKAGE_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / (datetime.now().strftime("%m%d_%H%M") + ".log")

    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if getattr(handler, "_path_checker_error_log", False):
            return

    handler = logging.FileHandler(log_path, encoding="utf-8", delay=True)
    handler.setLevel(logging.ERROR)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    )
    handler._path_checker_error_log = True
    root_logger.addHandler(handler)


def log_uncaught_exception(exc_type, exc_value, exc_traceback) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    logging.getLogger(__name__).error(
        "Uncaught exception",
        exc_info=(exc_type, exc_value, exc_traceback),
    )
    sys.__excepthook__(exc_type, exc_value, exc_traceback)


setup_error_logging()
sys.excepthook = log_uncaught_exception

try:
    from .bootstrap import VendorLibConfigurationError, configure_vendor_lib
except ImportError:
    package_root = PACKAGE_DIR.parent
    if str(package_root) not in sys.path:
        sys.path.insert(0, str(package_root))
    from path_checker_gui_pyside6.main.bootstrap import (
        VendorLibConfigurationError,
        configure_vendor_lib,
    )

try:
    configure_vendor_lib()
except VendorLibConfigurationError as exc:
    print(f"ERROR: {exc}", file=sys.stderr)
    raise SystemExit(1) from None

from PySide6 import QtWidgets

try:
    from .config import load_app_config
    from .main_window import MainWindow
    from .repository import StaReportRepository
    from .views.base import apply_app_style
except ImportError:
    package_root = PACKAGE_DIR.parent
    if str(package_root) not in sys.path:
        sys.path.insert(0, str(package_root))
    from path_checker_gui_pyside6.main.config import load_app_config
    from path_checker_gui_pyside6.main.main_window import MainWindow
    from path_checker_gui_pyside6.main.repository import StaReportRepository
    from path_checker_gui_pyside6.main.views.base import apply_app_style


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Launch PySide STA report viewer.")
    parser.add_argument("--db", help="Path to report.db. Defaults to path_checker_gui_pyside6/init.ini.")
    parser.add_argument("--init", help="Path to PySide viewer init.ini.")
    return parser


def main(argv=None) -> int:
    args = build_arg_parser().parse_args(argv)
    app_config = load_app_config(db_path=args.db, init_ini_path=args.init)
    app = QtWidgets.QApplication(sys.argv[:1])
    apply_app_style(app)
    window = MainWindow(StaReportRepository(app_config.db_path), app_config.ui)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
