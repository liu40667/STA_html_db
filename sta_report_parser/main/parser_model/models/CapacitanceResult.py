from dataclasses import asdict, dataclass
from typing import Optional


@dataclass
class CapacitanceResult:
    cid: Optional[int] = None
    pin: Optional[str] = None
    require_cap: Optional[float] = None
    actual_cap: Optional[float] = None
    slack: Optional[float] = None

    def to_record(self):
        return asdict(self)
