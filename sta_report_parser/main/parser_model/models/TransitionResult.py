from dataclasses import asdict, dataclass
from typing import Optional


@dataclass
class TransitionResult:
    transition_type: str
    nid: Optional[int] = None
    drive_pin: Optional[str] = None
    drive_cell: Optional[str] = None
    violation_pin: Optional[str] = None
    violation_cell: Optional[str] = None
    max_tr: Optional[float] = None
    worst_tr: Optional[float] = None
    slack: Optional[float] = None

    def to_record(self):
        return asdict(self)
