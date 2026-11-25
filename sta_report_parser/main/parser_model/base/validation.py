import math
from dataclasses import dataclass
from typing import Any, List, Optional

from ..models.STAPathResult import STAPathResult


@dataclass(frozen=True)
class ValidationIssue:
    field: str
    code: str
    message: str
    severity: str = "error"


def _path_type(result: STAPathResult) -> str:
    group = str(result.path_group or "").strip().lower().replace("_", "")

    for kind in ("in2out", "in2reg", "reg2out", "reg2reg"):
        if group.startswith(kind):
            return "reg2reg" if kind == "reg2reg" else kind

    start = str(result.start_point or "").lower()
    end = str(result.end_point or "").lower()
    start_is_input = "input port" in start or "clock source" in start
    end_is_output = "output port" in end
    if start_is_input and end_is_output:
        return "in2out"
    if start_is_input:
        return "in2reg"
    if end_is_output:
        return "reg2out"
    return "reg2reg"


def validate_sta_result(result: STAPathResult, *, allow_missing_no_derate=False, path_kind=None) -> List[ValidationIssue]:
    """Validate canonical fields without deciding whether DB insertion stops."""
    issues: List[ValidationIssue] = []
    required_strings = (
        "start_point", "end_point", "start_point_pin", "end_point_pin",
        "path_group", "launch_clock", "capture_clock", "status",
    )
    for field_name in required_strings:
        value = getattr(result, field_name)
        if value is None or not str(value).strip():
            issues.append(ValidationIssue(field_name, "missing", "required string is missing"))
        elif str(value).upper().startswith("UNKNOWN_"):
            issues.append(ValidationIssue(field_name, "unknown", "required string contains an UNKNOWN placeholder"))

    required_numbers = (
        "launch_latency", "capture_latency", "data_latency", "clock_skew",
        "slack_no_derate", "slack", "arrival_time", "required_time",
    )
    for field_name in required_numbers:
        value = getattr(result, field_name)
        if field_name == "slack_no_derate" and value is None and allow_missing_no_derate:
            continue
        if value is None:
            issues.append(ValidationIssue(field_name, "missing", "required numeric value is missing"))
        elif not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            issues.append(ValidationIssue(field_name, "non_finite", "numeric value must be finite"))

    for field_name in ("launch_latency", "capture_latency", "data_latency"):
        value = getattr(result, field_name)
        if isinstance(value, (int, float)) and math.isfinite(float(value)) and value < 0:
            issues.append(ValidationIssue(field_name, "negative_latency", "latency must not be negative"))

    if result.launch_latency is not None and result.capture_latency is not None and result.clock_skew is not None:
        expected = float(result.capture_latency) - float(result.launch_latency)
        if not math.isclose(float(result.clock_skew), expected, abs_tol=1e-9):
            issues.append(ValidationIssue("clock_skew", "formula_mismatch", "must equal capture_latency - launch_latency"))

    if result.status == "VIOLATED" and result.slack is not None and result.slack >= 0:
        issues.append(ValidationIssue("status", "slack_status_mismatch", "VIOLATED path must have negative slack"))
    if result.status == "MET" and result.slack is not None and result.slack < 0:
        issues.append(ValidationIssue("status", "slack_status_mismatch", "MET path must not have negative slack"))

    kind = path_kind or _path_type(result)
    zero_rules = {
        "reg2reg": (),
        "reg2out": ("capture_latency",),
        "in2reg": ("launch_latency",),
        "in2out": ("launch_latency", "capture_latency"),
    }
    allowed_zero = zero_rules[kind]
    for field_name in ("launch_latency", "capture_latency", "data_latency"):
        value = getattr(result, field_name)
        if value == 0.0 and field_name not in allowed_zero:
            issues.append(ValidationIssue(field_name, "unexpected_zero", f"zero is not expected for {kind}"))

    return issues


def require_value(value: Any, field_name: str) -> Any:
    if value is None:
        raise ValueError(f"{field_name} is required")
    return value
