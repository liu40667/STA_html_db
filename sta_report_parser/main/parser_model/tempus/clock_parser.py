"""Read the small per-view Tempus report_clocks output."""
import re
from pathlib import Path


CLOCK_ROW = re.compile(
    r"^\s*(?P<name>\S+)\s+(?P<source>\S+)\s+"
    r"(?P<period>\d+(?:\.\d+)?)\s+(?P<lead>\d+(?:\.\d+)?)\s+"
    r"(?P<trail>\d+(?:\.\d+)?)\s+(?P<generated>[ny])\s+"
    r"(?P<propagated>[ny])\s*$"
)


def all_clocks_path_for_timing_report(file_path):
    return Path(file_path).resolve().parents[1] / "rpts" / "all_clocks.rpt"


def parse_all_clocks(path):
    path = Path(path)
    if not path.is_file():
        return {}
    clocks = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = CLOCK_ROW.match(line)
        if not match:
            continue
        row = match.groupdict()
        clocks[row["name"]] = {
            "source": row["source"],
            "period": float(row["period"]),
            "lead": float(row["lead"]),
            "trail": float(row["trail"]),
            "generated": row["generated"] == "y",
            "propagated": row["propagated"] == "y",
            "source_file": str(path),
        }
    return clocks


def clock_info_for_timing_report(file_path):
    return parse_all_clocks(all_clocks_path_for_timing_report(file_path))
