from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from .TimingPathDetailResult import TimingPathDetailResult


@dataclass
class STAPathResult:
    """Canonical STA path data produced by PrimeTime and Tempus parsers."""

    start_point: Optional[str] = None
    end_point: Optional[str] = None
    start_point_pin: Optional[str] = None
    end_point_pin: Optional[str] = None
    path_group: Optional[str] = None
    launch_clock: Optional[str] = None
    capture_clock: Optional[str] = None
    launch_latency: Optional[float] = None
    capture_latency: Optional[float] = None
    data_latency: Optional[float] = None
    clock_skew: Optional[float] = None
    slack_no_derate: Optional[float] = None
    slack: Optional[float] = None
    arrival_time: Optional[float] = None
    required_time: Optional[float] = None
    status: Optional[str] = None
    raw_timing_path: str = ""
    timing_path_detail: List[TimingPathDetailResult] = field(default_factory=list)
    critical_path_finder: Dict[str, Any] = field(default_factory=dict)
    validation_issues: List[Any] = field(default_factory=list)

    def to_record(self) -> Dict[str, Any]:
        record = asdict(self)
        record["timing_path_detail"] = [detail.to_record() for detail in self.timing_path_detail]
        record.pop("validation_issues", None)
        return record
