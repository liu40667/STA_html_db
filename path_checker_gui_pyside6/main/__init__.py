"""Main PySide6 viewer package for STA visual analysis reports."""

import sys

from .bootstrap import VendorLibConfigurationError, configure_vendor_lib

try:
    configure_vendor_lib()
except VendorLibConfigurationError as exc:
    print(f"ERROR: {exc}", file=sys.stderr)
    raise SystemExit(1) from None
