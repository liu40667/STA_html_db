from abc import abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .BaseParser import BaseParser
from .validation import validate_sta_result
from ..models.STAPathResult import STAPathResult
from ..models.TimingPathDetailResult import TimingPathDetailResult


@dataclass
class STAParseContext:
    raw_text: str
    lines: List[str]
    mode: str
    report_type: str
    path_group: Optional[str] = None
    arrival_section: List[str] = field(default_factory=list)
    required_section: List[str] = field(default_factory=list)
    timing_rows: List[Dict[str, Any]] = field(default_factory=list)
    slack_fields: Dict[str, Any] = field(default_factory=dict)
    vendor_data: Dict[str, Any] = field(default_factory=dict)


class STA_BaseParser(BaseParser):
    """Template contract that every STA report vendor must implement."""

    report_type = "unknown"

    def build_context(self, raw_text: str, mode: str) -> STAParseContext:
        return STAParseContext(
            raw_text=str(raw_text or ""),
            lines=str(raw_text or "").splitlines(),
            mode=str(mode or "").strip().lower(),
            report_type=self.report_type,
        )

    @abstractmethod
    def get_start_point(self, context: STAParseContext) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_end_point(self, context: STAParseContext) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_start_point_pin(self, context: STAParseContext, start_point: Optional[str]) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_end_point_pin(self, context: STAParseContext, end_point: Optional[str]) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_path_group(self, context: STAParseContext) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_launch_clock(self, context: STAParseContext) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_capture_clock(self, context: STAParseContext) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_launch_latency(self, context: STAParseContext) -> Optional[float]: raise NotImplementedError

    @abstractmethod
    def get_capture_latency(self, context: STAParseContext) -> Optional[float]: raise NotImplementedError

    @abstractmethod
    def get_data_latency(self, context: STAParseContext) -> Optional[float]: raise NotImplementedError

    @abstractmethod
    def get_arrival_time(self, context: STAParseContext) -> Optional[float]: raise NotImplementedError

    @abstractmethod
    def get_required_time(self, context: STAParseContext) -> Optional[float]: raise NotImplementedError

    @abstractmethod
    def get_slack(self, context: STAParseContext) -> Optional[float]: raise NotImplementedError

    @abstractmethod
    def get_slack_no_derate(self, context: STAParseContext) -> Optional[float]: raise NotImplementedError

    @abstractmethod
    def get_status(self, context: STAParseContext) -> Optional[str]: raise NotImplementedError

    @abstractmethod
    def get_timing_path_detail(self, context: STAParseContext, start_point_pin: Optional[str]) -> List[TimingPathDetailResult]: raise NotImplementedError

    def calculate_clock_skew(self, launch_latency: Optional[float], capture_latency: Optional[float]) -> Optional[float]:
        if launch_latency is None or capture_latency is None:
            return None
        return float(capture_latency) - float(launch_latency)

    def parse_path(self, raw_text: str, mode: str = "") -> STAPathResult:
        context = self.build_context(raw_text, mode)
        result = STAPathResult(raw_timing_path=context.raw_text)
        result.start_point = self.get_start_point(context)
        result.end_point = self.get_end_point(context)
        context.path_group = self.get_path_group(context)
        result.path_group = context.path_group
        result.start_point_pin = self.get_start_point_pin(context, result.start_point)
        result.end_point_pin = self.get_end_point_pin(context, result.end_point)
        result.launch_clock = self.get_launch_clock(context)
        result.capture_clock = self.get_capture_clock(context)
        result.launch_latency = self.get_launch_latency(context)
        result.capture_latency = self.get_capture_latency(context)
        result.data_latency = self.get_data_latency(context)
        result.clock_skew = self.calculate_clock_skew(result.launch_latency, result.capture_latency)
        result.arrival_time = self.get_arrival_time(context)
        result.required_time = self.get_required_time(context)
        result.slack_no_derate = self.get_slack_no_derate(context)
        result.slack = self.get_slack(context)
        result.status = self.get_status(context)
        result.timing_path_detail = self.get_timing_path_detail(context, result.start_point_pin)
        result.validation_issues = validate_sta_result(result)
        return result
