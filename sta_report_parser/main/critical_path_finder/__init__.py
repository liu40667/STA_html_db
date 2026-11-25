from .critical_path_finder import critical_path_finder
from .primetime_finder import primetime_finder


def create_critical_path_finder(report_type: str):
    normalized = str(report_type or "").strip().lower()
    if normalized in ("", "primetime"):
        return primetime_finder()
    if normalized == "tempus":
        from .tempus_finder import tempus_finder
        return tempus_finder()
    raise ValueError(f"Unsupported critical_path_finder report_type: {report_type}")


__all__ = [
    "critical_path_finder",
    "primetime_finder",
    "create_critical_path_finder",
]
