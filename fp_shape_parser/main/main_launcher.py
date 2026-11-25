"""Entry point for FPShapeParser."""

import logging
from datetime import datetime
from pathlib import Path

try:
    from .parser_model.fp_shape_parser import FPShapeParser
except ImportError:
    from parser_model.fp_shape_parser import FPShapeParser


def setup_error_logging() -> None:
    log_dir = Path(__file__).resolve().parents[1] / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / (datetime.now().strftime("%m%d_%H%M") + ".log")

    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if getattr(handler, "_fp_shape_error_log", False):
            return

    handler = logging.FileHandler(log_path, encoding="utf-8", delay=True)
    handler.setLevel(logging.ERROR)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    )
    handler._fp_shape_error_log = True
    root_logger.addHandler(handler)


def main() -> None:
    setup_error_logging()
    try:
        result = FPShapeParser().process()
        print(result)
    except Exception:
        logging.exception("FPShapeParser failed")
        raise


if __name__ == "__main__":
    main()
