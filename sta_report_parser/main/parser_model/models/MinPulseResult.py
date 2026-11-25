from dataclasses import asdict, dataclass
from typing import Optional


@dataclass
class MinPulseResult:
    row_id: Optional[int] = None
    pin: Optional[str] = None
    require_pulse_width: Optional[float] = None
    actual_pulse_width: Optional[float] = None
    slack: Optional[float] = None
    clock: Optional[str] = None

    def to_record(self):
        record = asdict(self)
        record["id"] = record.pop("row_id")
        return record
