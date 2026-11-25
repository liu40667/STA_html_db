from dataclasses import asdict, dataclass
from typing import Optional


@dataclass
class TimingPathDetailResult:
    """Vendor-neutral representation of one timing detail row."""

    data_type: Optional[str] = None
    line_idx: Optional[int] = None
    point: Optional[str] = None
    cell_type: Optional[str] = None
    net: Optional[str] = None
    fanout: Optional[str] = None
    cap: Optional[str] = None
    mean: Optional[str] = None
    sensit: Optional[str] = None
    trans: Optional[str] = None
    dtrans: Optional[str] = None
    derate: Optional[str] = None
    delta: Optional[str] = None
    incr: Optional[str] = None
    annotation_symbol: Optional[str] = None
    flags: Optional[str] = None
    path: Optional[str] = None
    voltage: Optional[str] = None
    location: Optional[str] = None

    def to_record(self):
        record = asdict(self)
        # Keep legacy PrimeTime records byte-for-byte compatible while exposing
        # the optional columns when a newer Tempus report actually provides them.
        for key in ("net", "flags"):
            if not record.get(key):
                record.pop(key, None)
        return record
