from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class VersionInfo:
    version_id: int
    version_name: str


@dataclass(frozen=True)
class ViewInfo:
    view_id: int
    view_name: str
    view_label: str


@dataclass(frozen=True)
class BlockInfo:
    block_id: Optional[int]
    block_key: str
    block_label: str


@dataclass(frozen=True)
class MetricValue:
    value: float
    metric_type: str
    status: str = ""


@dataclass(frozen=True)
class HomeTimingRow:
    version: VersionInfo
    cells: Dict[str, Dict[str, float]]


@dataclass(frozen=True)
class HomePathGroupMetric:
    view_id: int
    view_name: str
    mode: str
    path_group: str
    wns: float
    tns: float
    cnt: int


@dataclass(frozen=True)
class HomeDrvRow:
    version: VersionInfo
    counts: Dict[str, int]


@dataclass(frozen=True)
class HomeData:
    timing_headers: List[str]
    timing_block_keys: List[str]
    timing_rows: List[HomeTimingRow]
    drv_headers: List[str]
    drv_rows: List[HomeDrvRow]


@dataclass(frozen=True)
class DrvLevel2Data:
    version: VersionInfo
    metric_key: str
    metric_label: str
    block_options: List[BlockInfo]
    view_options: List[ViewInfo]
    selected_block_key: str
    selected_view_id: Optional[int]
    headers: List[str]
    rows: List[Dict[str, str]]
    total_rows: int = 0
    page: int = 1
    rows_per_page: int = 0


@dataclass(frozen=True)
class DrvLevel1ViewValue:
    view_id: int
    view_name: str
    view_label: str
    value: int


@dataclass(frozen=True)
class DrvLevel1Cell:
    block_key: str
    value: int
    view_values: List[DrvLevel1ViewValue]
    detail_metric_key: str = ""


@dataclass(frozen=True)
class DrvLevel1MetricRow:
    metric_key: str
    metric_label: str
    cells: Dict[str, DrvLevel1Cell]


@dataclass(frozen=True)
class DrvLevel1Data:
    version: VersionInfo
    headers: List[str]
    block_keys: List[str]
    rows: List[DrvLevel1MetricRow]


@dataclass(frozen=True)
class Level1MetricRow:
    mode: str
    values: Dict[str, MetricValue]


@dataclass(frozen=True)
class Level1Data:
    version: VersionInfo
    headers: List[str]
    block_keys: List[str]
    metric_tables: Dict[str, List[Level1MetricRow]]


@dataclass(frozen=True)
class Level1ViewMetric:
    version_id: int
    view_id: int
    view_name: str
    view_label: str
    block_key: str
    mode: str
    metric_type: str
    value: float
    status: str


@dataclass(frozen=True)
class Level2Group:
    version_id: int
    view_id: int
    view_name: str
    view_label: str
    block_id: int
    block_key: str
    mode: str
    gid: int
    launch_clock: str
    capture_clock: str
    wns: float
    tns: float
    cnt: int
    max_skew: float
    path_group: Optional[str] = None

    @property
    def gid_label(self) -> str:
        return f"{self.gid:04d}"


@dataclass(frozen=True)
class Level2Data:
    version: VersionInfo
    block_options: List[BlockInfo]
    view_options: List[ViewInfo]
    path_group_options: List[str]
    selected_block_key: str
    selected_mode: str
    selected_view_id: Optional[int]
    selected_path_group: Optional[str]
    rows: List[Level2Group]


@dataclass(frozen=True)
class Level3Path:
    version_id: int
    view_id: int
    block_id: int
    mode: str
    gid: int
    pid: int
    start_point_pin: str
    end_point_pin: str
    launch_latency: float
    capture_latency: float
    data_latency: float
    clock_skew: float
    slack_no_derate: Optional[float]
    slack: float

    @property
    def pid_label(self) -> str:
        return f"{self.pid:04d}"


@dataclass(frozen=True)
class Level3Data:
    group: Level2Group
    rows: List[Level3Path]
    total_rows: int = 0
    page: int = 1
    rows_per_page: int = 0


@dataclass(frozen=True)
class CriticalAction:
    action_id: str
    label: str
    style: str
    targets: List[dict] = field(default_factory=list)


@dataclass(frozen=True)
class Level4Data:
    version: VersionInfo
    group: Level2Group
    path: Level3Path
    timing_path_id: Optional[int]
    start_point_pin: str
    end_point_pin: str
    last_common_point: str
    raw_timing_path: str
    critical_actions: List[CriticalAction]


@dataclass(frozen=True)
class SkipError:
    skip_error_id: int
    version: VersionInfo
    view_name: str
    block_key: str
    mode: str
    source_file: str
    path_number: int
    path_group: str
    start_point: str
    end_point: str
    raw_timing_path: str


@dataclass(frozen=True)
class FPShapeDataset:
    design_name: str
    version_name: str
    shape_count: int

    @property
    def label(self) -> str:
        return f"design_name: {self.design_name} version: {self.version_name}"


@dataclass(frozen=True)
class FPShapeRect:
    design_name: str
    version_name: str
    item: str
    llx: float
    lly: float
    urx: float
    ury: float

    @property
    def width(self) -> float:
        return max(0.0, self.urx - self.llx)

    @property
    def height(self) -> float:
        return max(0.0, self.ury - self.lly)


@dataclass(frozen=True)
class TimingPathCell:
    timing_path_id: int
    data_type: str
    line_idx: int
    point: str
    cell_type: str
    instance_name: str
    incr: str
    x: float
    y: float
    has_location: bool = True

    @property
    def is_net(self) -> bool:
        return self.cell_type.strip().lower() == "net"
