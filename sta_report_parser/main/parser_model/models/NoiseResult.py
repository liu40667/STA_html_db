from dataclasses import asdict, dataclass, field
from typing import List, Optional


@dataclass
class NoiseAggressorResult:
    agg_net: Optional[str] = None
    width: Optional[float] = None
    height: Optional[float] = None

    def to_record(self):
        return asdict(self)


@dataclass
class NoiseResult:
    nid: Optional[int] = None
    mode: Optional[str] = None
    noise_region: Optional[str] = None
    pin: Optional[str] = None
    net: Optional[str] = None
    width: Optional[float] = None
    height: Optional[float] = None
    slack: Optional[float] = None
    aggressors: List[NoiseAggressorResult] = field(default_factory=list)

    def to_record(self):
        return asdict(self)
