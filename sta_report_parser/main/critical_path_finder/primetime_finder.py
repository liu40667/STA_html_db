import math
import re
import fnmatch

from .critical_path_finder import critical_path_finder


class primetime_finder(critical_path_finder):
    """
    PrimeTime-specific critical path finder implementation.
    """

    _NON_CELL_TIMING_TYPES = {
        "net",
        "in",
        "out",
        "rise edge",
        "fall edge",
        "rising edge",
        "falling edge",
        "propagated",
    }

    def __init__(self):
        super().__init__()
        self._last_setup_at_same_cycle_state = {}
        self._last_hold_at_different_cycle_state = {}
        self._last_different_clock_source_state = {}
        self._last_latest_common_point_state = {}
        self._last_cell_delay_state = {}
        self._last_transition_delay_state = {}
        self._last_large_fanout_state = {}
        self._last_large_cap_state = {}
        self._last_large_uncertainty_state = {}
        self._last_IO_delay_state = {}
        self._last_wrong_rc_annotated_type_state = {}
        self._last_delta_trans_state = {}
        self._last_delta_delay_state = {}
        self._last_large_library_setup_value_state = {}
        self._last_large_library_hold_value_state = {}
        self._last_clock_network_ideal_state = {}

    @staticmethod
    def _is_separator_line(line: str) -> bool:
        trimmed = str(line or "").strip()
        return bool(trimmed) and bool(re.fullmatch(r"[-=]+", trimmed))

    @staticmethod
    def _extract_last_number(line: str):
        tokens = re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(line or ""))
        if not tokens:
            return None
        try:
            return float(tokens[-1])
        except ValueError:
            return None

    @staticmethod
    def _extract_last_common_pin_state(display_text: str) -> dict:
        lines = str(display_text or "").split("\n")
        state = {
            "latest_common_point_targets": [],
            "latest_common_point_last_match": None,
            "latest_common_point_pin": "",
            "latest_common_point_reason": "",
        }

        for line_idx, line in enumerate(lines):
            match = re.match(
                r"^\s*Last\s+common\s+pin\s*[:：]\s*(.*?)\s*$",
                str(line or ""),
                flags=re.IGNORECASE,
            )
            if not match:
                continue

            pin = str(match.group(1) or "").strip()
            if not pin:
                state["latest_common_point_reason"] = "empty_last_common_pin"
                return state

            start_idx = match.start(1)
            while start_idx < len(line) and str(line[start_idx]).isspace():
                start_idx += 1
            end_idx = start_idx + len(pin)
            target = {
                "line_idx": line_idx,
                "start_idx": start_idx,
                "end_idx": end_idx,
                "point": pin,
                "role": "last_common_pin",
            }
            state["latest_common_point_targets"] = [target]
            state["latest_common_point_last_match"] = {
                "line_idx": line_idx,
                "point": pin,
            }
            state["latest_common_point_pin"] = pin
            state["latest_common_point_reason"] = "matched"
            return state

        state["latest_common_point_reason"] = "missing_last_common_pin"
        return state

    @staticmethod
    def _build_point_text_target(
        display_text: str,
        line_idx: int,
        point: str,
        role: str = "",
        data_type: str = "",
    ) -> dict:
        target = {
            "line_idx": int(line_idx),
            "point": str(point or "").strip(),
        }
        if role:
            target["role"] = str(role)
        if data_type:
            target["data_type"] = str(data_type)

        lines = str(display_text or "").split("\n")
        if line_idx < 0 or line_idx >= len(lines):
            return target

        point_text = str(point or "").strip()
        if not point_text:
            return target

        line = lines[line_idx]
        start_idx = str(line).find(point_text)
        if start_idx < 0:
            return target

        target.update(
            {
                "start_idx": int(start_idx),
                "end_idx": int(start_idx + len(point_text)),
            }
        )
        return target

    def find_launcher_start_time_idx(self, display_text: str) -> int:
        lines = str(display_text or "").split("\n")
        point_index = -1
        for idx, line in enumerate(lines):
            if re.match(r"^\s*point(\s|$)", str(line), flags=re.IGNORECASE):
                point_index = idx
                break
        if point_index < 0:
            return -1

        for idx in range(point_index + 1, len(lines)):
            trimmed = lines[idx].strip()
            if not trimmed:
                continue
            if self._is_separator_line(trimmed):
                continue
            return idx
        return -1

    def _find_capture_start_time_idx(self, display_text: str) -> int:
        lines = str(display_text or "").split("\n")
        arrival_index = -1
        for idx, line in enumerate(lines):
            if str(line).strip().lower().startswith("data arrival time"):
                arrival_index = idx
                break
        if arrival_index < 0:
            return -1

        for idx in range(arrival_index + 1, len(lines)):
            if lines[idx].strip():
                return idx
        return -1

    def _resolve_launcher_capture_state(self, display_text: str):
        lines = str(display_text or "").split("\n")
        launcher_start_time_idx = self.find_launcher_start_time_idx(display_text)
        capture_start_time_idx = self._find_capture_start_time_idx(display_text)

        launcher_start_time = None
        capture_start_time = None
        if 0 <= launcher_start_time_idx < len(lines):
            launcher_start_time = self._extract_last_number(lines[launcher_start_time_idx])
        if 0 <= capture_start_time_idx < len(lines):
            capture_start_time = self._extract_last_number(lines[capture_start_time_idx])

        return {
            "launcher_start_time_idx": int(launcher_start_time_idx),
            "capture_start_time_idx": int(capture_start_time_idx),
            "launcher_start_time": launcher_start_time,
            "capture_start_time": capture_start_time,
        }

    def _build_targets_from_state(self, display_text: str, state: dict):
        targets = []
        launcher_start_time_idx = state.get("launcher_start_time_idx")
        capture_start_time_idx = state.get("capture_start_time_idx")

        if not isinstance(launcher_start_time_idx, int):
            launcher_start_time_idx = self.find_launcher_start_time_idx(display_text)
        if not isinstance(capture_start_time_idx, int):
            capture_start_time_idx = self._find_capture_start_time_idx(display_text)

        if launcher_start_time_idx >= 0:
            targets.append({"line_idx": int(launcher_start_time_idx)})
        if capture_start_time_idx >= 0 and capture_start_time_idx != launcher_start_time_idx:
            targets.append({"line_idx": int(capture_start_time_idx)})
        return targets

    def build_setup_at_same_cycle_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for setup_at_same_cycle highlighting.
        """
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_setup_at_same_cycle_state, dict):
            state = self._last_setup_at_same_cycle_state

        return self._build_targets_from_state(display_text, state)

    def build_hold_at_different_cycle_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for hold_at_different_cycle highlighting.
        Same A/B target strategy as setup_at_same_cycle.
        """
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_hold_at_different_cycle_state, dict):
            state = self._last_hold_at_different_cycle_state

        return self._build_targets_from_state(display_text, state)

    def build_different_clock_source_targets(self, display_text: str, context=None):
        """
        PrimeTime substring highlight rules for different_clock_source:
        only highlight the clock source token after 'by' inside the trailing
        parenthetical of Startpoint/Endpoint lines.
        """
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_different_clock_source_state, dict):
            state = self._last_different_clock_source_state

        targets = state.get("clock_source_hl_targets")
        if isinstance(targets, list):
            return targets
        return self._find_clock_source_hl_targets(display_text)

    def build_clock_network_ideal_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for clock_network_ideal highlighting.
        Highlight the 'clock network delay' line.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_clock_network_ideal_state, dict):
            state = self._last_clock_network_ideal_state

        targets = state.get("clock_network_ideal_targets")
        if isinstance(targets, list):
            return targets
        return []

    def check_setup_at_same_cycle(self, display_text, context=None) -> bool:
        """
        Rule:
        - 目標A: Point 區塊下第一個非空行
        - 目標B: data arrival time 後第一個非空行
        - 若 capture_start_time <= launcher_start_time，視為 setup_at_same_cycle 異常
        """
        setup_state = self._resolve_launcher_capture_state(display_text)
        launcher_start_time = setup_state["launcher_start_time"]
        capture_start_time = setup_state["capture_start_time"]
        self._last_setup_at_same_cycle_state = setup_state
        if isinstance(context, dict):
            context.update(setup_state)

        if launcher_start_time is None or capture_start_time is None:
            return False
        return capture_start_time <= launcher_start_time

    def check_hold_at_different_cycle(self, display_text, context=None) -> bool:
        """
        Rule:
        - 目標A: Point 區塊下第一個非空行
        - 目標B: data arrival time 後第一個非空行
        - A == B -> False
        - A != B -> True (different cycle)
        """
        hold_state = self._resolve_launcher_capture_state(display_text)
        launcher_start_time = hold_state["launcher_start_time"]
        capture_start_time = hold_state["capture_start_time"]

        self._last_hold_at_different_cycle_state = hold_state
        if isinstance(context, dict):
            context.update(hold_state)

        if launcher_start_time is None or capture_start_time is None:
            return False
        return capture_start_time != launcher_start_time

    @staticmethod
    def _normalize_clock_source(clock_value) -> str:
        value = str(clock_value or "").strip()
        if not value:
            return ""
        m = re.match(r"^(?:input_port|outport)\((.*)\)$", value, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
        return value

    def check_different_clock_source(self, display_text, context=None) -> bool:
        """
        Rule:
        - Normalize launch/capture clock names
          input_port(clk_in) -> clk_in
          outport(clk_in) -> clk_in
        - launch != capture -> True
        - launch == capture -> False
        - missing data -> False
        """
        _ = display_text
        if not isinstance(context, dict):
            return False

        launch_clock_raw = context.get("launch_clock")
        capture_clock_raw = context.get("capture_clock")
        launch_clock = self._normalize_clock_source(launch_clock_raw)
        capture_clock = self._normalize_clock_source(capture_clock_raw)

        line_state = self._resolve_launcher_capture_state(display_text)
        line_state["clock_source_hl_targets"] = self._find_clock_source_hl_targets(
            display_text
        )
        line_state.update(
            {
                "launch_clock_raw": launch_clock_raw,
                "capture_clock_raw": capture_clock_raw,
                "launch_clock": launch_clock,
                "capture_clock": capture_clock,
            }
        )
        self._last_different_clock_source_state = line_state
        context.update(line_state)

        if not launch_clock or not capture_clock:
            return False
        return launch_clock != capture_clock

    def _resolve_clock_network_ideal_state(self, display_text: str):
        state = {
            "clock_network_ideal_targets": [],
            "clock_network_ideal_reason": "",
            "clock_network_status": "",
            "clock_network_line_idx": -1,
            "clock_network_line": "",
        }
        lines = str(display_text or "").split("\n")

        for idx, line in enumerate(lines):
            lowered = str(line or "").lower()
            if "clock network delay" not in lowered:
                continue

            state["clock_network_line_idx"] = int(idx)
            state["clock_network_line"] = str(line)
            state["clock_network_ideal_targets"] = [{"line_idx": int(idx)}]

            paren_matches = list(re.finditer(r"\(([^()]*)\)", str(line)))
            for match in reversed(paren_matches):
                token = str(match.group(1) or "").strip().lower()
                if token in {"ideal", "propagated"}:
                    state["clock_network_status"] = token
                    break

            if state["clock_network_status"]:
                state["clock_network_ideal_reason"] = "matched"
            else:
                state["clock_network_ideal_reason"] = "status_missing"
            return state

        state["clock_network_ideal_reason"] = "missing_data"
        return state

    def check_clock_network_ideal(self, display_text, context=None) -> bool:
        """
        Rule:
        - Find the line containing "clock network delay"
        - Read the trailing parenthetical token: ideal / propagated
        - ideal -> True, otherwise False
        - missing data -> False
        """
        state = self._resolve_clock_network_ideal_state(display_text)
        self._last_clock_network_ideal_state = state
        if isinstance(context, dict):
            context.update(state)
        return state.get("clock_network_status") == "ideal"

    def build_latest_common_point_targets(self, display_text: str, context=None):
        """
        PrimeTime target rules for latest_common_point highlighting:
        keep the "Last common pin" range plus matching launcher/capture rows.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_latest_common_point_state, dict):
            state = self._last_latest_common_point_state

        targets = state.get("latest_common_point_targets")
        if isinstance(targets, list):
            return targets
        return []

    def _build_latest_common_point_detail_targets(self, display_text: str, context=None):
        if not isinstance(context, dict):
            return []

        common_pin = str(context.get("latest_common_point_pin", "")).strip()
        if not common_pin:
            return []

        detail_rows = self._normalize_timing_path_detail_rows(context)
        if not detail_rows:
            return []

        targets = []
        role_by_data_type = {
            "arrival": "launcher_common_point",
            "required": "capture_common_point",
        }
        seen_data_types = set()
        for expected_data_type in ("arrival", "required"):
            for row in detail_rows:
                data_type = str(row.get("data_type", "")).strip().lower()
                if data_type != expected_data_type or data_type in seen_data_types:
                    continue
                point = str(row.get("point", "")).strip()
                if point != common_pin:
                    continue
                try:
                    line_idx = int(row.get("line_idx"))
                except (TypeError, ValueError):
                    continue
                targets.append(
                    self._build_point_text_target(
                        display_text=display_text,
                        line_idx=line_idx,
                        point=point,
                        role=role_by_data_type.get(data_type, ""),
                        data_type=data_type,
                    )
                )
                seen_data_types.add(data_type)
                break
        return targets

    def build_cell_delay_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for cell_delay highlighting.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_cell_delay_state, dict):
            state = self._last_cell_delay_state

        targets = state.get("cell_delay_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_transition_delay_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for transition_delay highlighting.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_transition_delay_state, dict):
            state = self._last_transition_delay_state

        targets = state.get("transition_delay_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_large_fanout_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for large_fanout highlighting.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_large_fanout_state, dict):
            state = self._last_large_fanout_state

        targets = state.get("large_fanout_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_large_cap_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for large_cap highlighting.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_large_cap_state, dict):
            state = self._last_large_cap_state

        targets = state.get("large_cap_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_large_uncertainty_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for large_uncertainty highlighting.
        Highlight the "clock uncertainty" row in required clock section.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_large_uncertainty_state, dict):
            state = self._last_large_uncertainty_state

        targets = state.get("large_uncertainty_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_IO_delay_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for IO_delay highlighting.
        Highlight input/output external delay lines when rule matches.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_IO_delay_state, dict):
            state = self._last_IO_delay_state

        targets = state.get("IO_delay_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_delta_trans_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for delta_trans highlighting.
        Highlight only DTrans value range for rows crossing threshold.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_delta_trans_state, dict):
            state = self._last_delta_trans_state

        targets = state.get("delta_trans_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_delta_delay_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for delta_delay highlighting.
        Highlight only Delta value range for each contributing row.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_delta_delay_state, dict):
            state = self._last_delta_delay_state

        targets = state.get("delta_delay_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_wrong_rc_annotated_type_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for wrong_rc_annotated_type highlighting.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_wrong_rc_annotated_type_state, dict):
            state = self._last_wrong_rc_annotated_type_state

        targets = state.get("wrong_rc_annotated_type_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_large_library_setup_value_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for large_library_setup_value highlighting.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_large_library_setup_value_state, dict):
            state = self._last_large_library_setup_value_state

        targets = state.get("large_library_setup_value_targets")
        if isinstance(targets, list):
            return targets
        return []

    def build_large_library_hold_value_targets(self, display_text: str, context=None):
        """
        PrimeTime line_idx rules for large_library_hold_value highlighting.
        """
        _ = display_text
        state = {}
        if isinstance(context, dict):
            state = context
        elif isinstance(self._last_large_library_hold_value_state, dict):
            state = self._last_large_library_hold_value_state

        targets = state.get("large_library_hold_value_targets")
        if isinstance(targets, list):
            return targets
        return []

    @staticmethod
    def _normalize_timing_path_detail_rows(context):
        if not isinstance(context, dict):
            return []
        raw_rows = context.get("timing_path_detail")
        if not isinstance(raw_rows, list):
            return []

        normalized = []
        for row in raw_rows:
            if not isinstance(row, dict):
                continue
            data_type = str(row.get("data_type", "")).strip().lower()
            if data_type not in ("arrival", "data_path", "required"):
                continue
            try:
                line_idx = int(row.get("line_idx"))
            except (TypeError, ValueError):
                continue
            point = str(row.get("point", "")).strip()
            normalized.append(
                {
                    "data_type": data_type,
                    "line_idx": line_idx,
                    "point": point,
                    "cell_type": str(row.get("cell_type", "")).strip(),
                    "fanout": str(row.get("fanout", "")).strip(),
                    "cap": str(row.get("cap", "")).strip(),
                    "mean": str(row.get("mean", "")).strip(),
                    "sensit": str(row.get("sensit", "")).strip(),
                    "incr": str(row.get("incr", "")).strip(),
                    "annotation_symbol": str(row.get("annotation_symbol", "")).strip(),
                    "trans": str(row.get("trans", "")).strip(),
                    "dtrans": str(row.get("dtrans", "")).strip(),
                    "delta": str(row.get("delta", "")).strip(),
                }
            )

        normalized.sort(
            key=lambda item: (
                {
                    "arrival": 0,
                    "data_path": 1,
                    "required": 2,
                }.get(item["data_type"], 3),
                item["line_idx"],
            )
        )
        return normalized

    @staticmethod
    def _is_logic_cell_point(point: str) -> bool:
        text = str(point or "").strip()
        if not text:
            return False
        # Heuristic: leaf timing cell points usually contain instance/pin slash and
        # end with an uppercase cell type in parentheses.
        if "/" not in text:
            return False
        return bool(re.search(r"\(([A-Z0-9_]+)\)\s*$", text))

    @classmethod
    def _is_logic_cell_detail_row(cls, row) -> bool:
        if not isinstance(row, dict):
            return False
        point = str(row.get("point", "")).strip()
        if not point or "/" not in point:
            return False

        cell_type = str(row.get("cell_type", "")).strip()
        if not cell_type:
            return cls._is_logic_cell_point(point)

        normalized_type = re.sub(r"\s+", " ", cell_type.lower())
        return normalized_type not in cls._NON_CELL_TIMING_TYPES

    @classmethod
    def _is_cell_delay_row(cls, row) -> bool:
        return cls._is_logic_cell_detail_row(row)

    @classmethod
    def _is_transition_delay_row(cls, row) -> bool:
        if not isinstance(row, dict):
            return False

        cell_type = str(row.get("cell_type", "")).strip()
        normalized_type = re.sub(r"\s+", " ", cell_type.lower())
        if normalized_type == "in":
            return True

        return cls._is_cell_delay_row(row)

    @staticmethod
    def _is_net_detail_row(row) -> bool:
        if not isinstance(row, dict):
            return False

        cell_type = re.sub(
            r"\s+",
            " ",
            str(row.get("cell_type", "")).strip().lower(),
        )
        if cell_type == "net":
            return True

        point = str(row.get("point", "")).strip()
        return bool(re.search(r"\(net\)\s*$", point, flags=re.IGNORECASE))

    @staticmethod
    def _to_positive_float(value):
        try:
            num = float(str(value).strip())
        except (TypeError, ValueError):
            return None
        if num <= 0.0:
            return None
        return num

    @staticmethod
    def _to_float(value):
        try:
            return float(str(value).strip())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _extract_first_number(line: str):
        tokens = re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(line or ""))
        if not tokens:
            return None
        try:
            return float(tokens[0])
        except ValueError:
            return None

    @staticmethod
    def _to_int(value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return int(default)

    @staticmethod
    def _is_delay_cell(cell_type: str) -> bool:
        normalized = str(cell_type or "").strip().upper()
        if not normalized:
            return False
        return ("DLY" in normalized) or ("DELAY" in normalized)

    def _resolve_library_threshold_config(self, context):
        default_config = {
            "sram": {},
            "ip": {},
            "std_cell": 0.05,
        }
        if not isinstance(context, dict):
            return default_config

        raw_cfg = context.get("library_threshold")
        if not isinstance(raw_cfg, dict):
            cpf_cfg = context.get("critical_path_config")
            if isinstance(cpf_cfg, dict):
                raw_cfg = cpf_cfg.get("library_threshold")

        if not isinstance(raw_cfg, dict):
            return default_config

        def _normalize_rule_map(raw_rule_map):
            normalized = {}
            if not isinstance(raw_rule_map, dict):
                return normalized
            for raw_pattern, raw_value in raw_rule_map.items():
                pattern = str(raw_pattern or "").strip()
                if not pattern:
                    continue
                value = self._to_positive_float(raw_value)
                if value is None:
                    continue
                normalized[pattern.lower()] = float(value)
            return normalized

        std_cell_threshold = self._to_positive_float(raw_cfg.get("std_cell"))
        if std_cell_threshold is None:
            std_cell_threshold = 0.05

        return {
            "sram": _normalize_rule_map(raw_cfg.get("sram")),
            "ip": _normalize_rule_map(raw_cfg.get("ip")),
            "std_cell": float(std_cell_threshold),
        }

    @staticmethod
    def _extract_point_match_candidates(point: str):
        text = str(point or "").strip()
        if not text:
            return []

        no_cell = text.split(" (", 1)[0].strip()
        candidates = set()
        if text:
            candidates.add(text.lower())
        if no_cell:
            candidates.add(no_cell.lower())
            for segment in no_cell.split("/"):
                seg = str(segment).strip().lower()
                if seg:
                    candidates.add(seg)
        return sorted(candidates, key=len, reverse=True)

    @staticmethod
    def _pattern_match_any(candidates, pattern: str):
        rule = str(pattern or "").strip().lower()
        if not rule:
            return False
        has_wildcard = any(ch in rule for ch in ("*", "?", "[", "]"))
        for candidate in candidates:
            c = str(candidate or "").strip().lower()
            if not c:
                continue
            if has_wildcard:
                if fnmatch.fnmatch(c, rule):
                    return True
                continue
            if rule in c:
                return True
        return False

    def _resolve_point_library_threshold(self, point: str, library_cfg):
        candidates = self._extract_point_match_candidates(point)
        if not candidates:
            return "std_cell", float(library_cfg.get("std_cell", 0.05)), ""

        # Priority: SRAM -> IP -> std_cell fallback
        for category in ("sram", "ip"):
            rules = library_cfg.get(category, {})
            if not isinstance(rules, dict) or not rules:
                continue
            matched = []
            for pattern, threshold in rules.items():
                if self._pattern_match_any(candidates, pattern):
                    matched.append((str(pattern), float(threshold)))
            if matched:
                # Prefer the most specific (longest) pattern.
                matched.sort(key=lambda item: len(item[0]), reverse=True)
                selected_pattern, selected_threshold = matched[0]
                return category, float(selected_threshold), selected_pattern

        return "std_cell", float(library_cfg.get("std_cell", 0.05)), ""

    @staticmethod
    def _resolve_timing_detail_header_spans(display_text: str):
        lines = str(display_text or "").split("\n")
        header_idx = -1
        header_line = ""
        for idx, line in enumerate(lines):
            if re.match(r"^\s*Point\b", str(line), flags=re.IGNORECASE):
                header_idx = idx
                header_line = str(line)
                break
        if header_idx < 0:
            return {"header_idx": -1, "spans": {}, "first_col_start": None}

        known_columns = (
            "fanout",
            "cap",
            "dtrans",
            "trans",
            "derate",
            "delta",
            "mean",
            "sensit",
            "incr",
            "path",
            "voltage",
            "location",
        )
        found_positions = []
        for col_name in known_columns:
            match = re.search(rf"\b{col_name}\b", header_line, flags=re.IGNORECASE)
            if not match:
                continue
            found_positions.append((match.start(), col_name))
        found_positions.sort(key=lambda item: item[0])

        spans = {}
        for idx, (start, col_name) in enumerate(found_positions):
            if idx + 1 < len(found_positions):
                end = found_positions[idx + 1][0]
            else:
                end = len(header_line)
            spans[col_name] = (int(start), int(max(start, end)))

        first_col_start = found_positions[0][0] if found_positions else None
        return {
            "header_idx": int(header_idx),
            "spans": spans,
            "first_col_start": int(first_col_start) if first_col_start is not None else None,
        }

    def _build_column_value_target(
        self,
        display_text: str,
        line_idx: int,
        column_name: str,
        preferred_value: str = "",
    ):
        target = {"line_idx": int(line_idx)}
        lines = str(display_text or "").split("\n")
        if line_idx < 0 or line_idx >= len(lines):
            return target

        line = lines[line_idx]
        preferred = str(preferred_value or "").strip()
        header = self._resolve_timing_detail_header_spans(display_text)
        spans = header.get("spans", {})
        span = spans.get(str(column_name or "").strip().lower())

        search_start = 0
        search_end = len(line)
        column_start = 0
        column_end = len(line)
        if span is not None:
            span_start, span_end = span
            column_start = max(0, int(span_start))
            column_end = max(column_start, min(len(line), int(span_end)))
            search_start = max(0, column_start - 8)
            search_end = max(search_start, min(len(line), int(span_end)))

        segment = line[search_start:search_end]

        numeric_matches = list(
            re.finditer(r"[-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?", segment)
        )
        column_matches = []
        for match in numeric_matches:
            abs_start = search_start + match.start()
            abs_end = search_start + match.end()
            overlap = min(abs_end, column_end) - max(abs_start, column_start)
            if overlap > 0:
                column_matches.append(match)

        if not column_matches:
            return target

        selected = column_matches[0]
        if preferred:
            preferred_num = self._to_float(preferred)
            if preferred_num is not None:
                for match in column_matches:
                    token_num = self._to_float(match.group(0))
                    if token_num is None:
                        continue
                    if abs(token_num - preferred_num) < 1e-15:
                        selected = match
                        break

        abs_start = search_start + selected.start()
        abs_end = search_start + selected.end()
        target.update(
            {
                "start_idx": int(abs_start),
                "end_idx": int(abs_end),
                "text": selected.group(0),
            }
        )
        return target

    def _resolve_large_uncertainty_state(self, display_text: str, context=None):
        lines = str(display_text or "").split("\n")
        mode = ""
        process_number = 0
        if isinstance(context, dict):
            mode = str(context.get("mode", "")).strip().lower()
            process_number = self._to_int(context.get("process_number", 0), default=0)

        state = {
            "large_uncertainty_mode": mode,
            "large_uncertainty_process_number": process_number,
            "large_uncertainty_targets": [],
            "large_uncertainty_reason": "",
            "large_uncertainty_line_idx": -1,
            "large_uncertainty_value": None,
            "large_uncertainty_abs_value": None,
            "large_uncertainty_period": None,
            "large_uncertainty_threshold": None,
        }

        data_arrival_idx = -1
        for idx, line in enumerate(lines):
            if str(line).strip().lower().startswith("data arrival time"):
                data_arrival_idx = idx
                break

        search_start = data_arrival_idx + 1 if data_arrival_idx >= 0 else 0
        uncertainty_line_idx = -1
        uncertainty_line = ""
        for idx in range(search_start, len(lines)):
            if str(lines[idx]).strip().lower().startswith("clock uncertainty"):
                uncertainty_line_idx = idx
                uncertainty_line = lines[idx]
                break

        if uncertainty_line_idx < 0:
            for idx, line in enumerate(lines):
                if str(line).strip().lower().startswith("clock uncertainty"):
                    uncertainty_line_idx = idx
                    uncertainty_line = line
                    break

        if uncertainty_line_idx < 0:
            state["large_uncertainty_reason"] = "missing_uncertainty_line"
            return state

        uncertainty_value = None
        match_uncertainty = re.search(
            r"^\s*clock uncertainty\b\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)",
            uncertainty_line,
            flags=re.IGNORECASE,
        )
        if match_uncertainty:
            try:
                uncertainty_value = float(match_uncertainty.group(1))
            except ValueError:
                uncertainty_value = None
        if uncertainty_value is None:
            uncertainty_value = self._extract_first_number(uncertainty_line)

        if uncertainty_value is None:
            state["large_uncertainty_reason"] = "missing_uncertainty_value"
            return state

        state["large_uncertainty_line_idx"] = int(uncertainty_line_idx)
        state["large_uncertainty_value"] = float(uncertainty_value)
        state["large_uncertainty_abs_value"] = abs(float(uncertainty_value))
        state["large_uncertainty_targets"] = [{"line_idx": int(uncertainty_line_idx)}]

        period_value = None
        for idx in range(search_start, len(lines)):
            lower_line = str(lines[idx]).strip().lower()
            if not lower_line.startswith("clock "):
                continue
            if "rise edge" not in lower_line and "fall edge" not in lower_line:
                continue
            period_probe = lines[idx]
            if ")" in period_probe:
                period_probe = period_probe.rsplit(")", 1)[-1]
            period_candidate = self._extract_first_number(period_probe)
            if period_candidate is not None and period_candidate > 0:
                period_value = float(period_candidate)
                break

        state["large_uncertainty_period"] = period_value
        if mode == "setup":
            if period_value is None or period_value <= 0:
                state["large_uncertainty_reason"] = "missing_period"
                return state
            state["large_uncertainty_threshold"] = float(period_value) * 0.1
        elif mode == "hold":
            # Process <= 12nm -> 3ps, others -> 5ps
            state["large_uncertainty_threshold"] = (
                0.003 if process_number <= 12 else 0.005
            )
        else:
            state["large_uncertainty_reason"] = "unsupported_mode"
            return state

        state["large_uncertainty_reason"] = "ready"
        return state

    def _resolve_required_clock_period(self, lines, search_start: int):
        period_value = None
        for idx in range(max(0, int(search_start)), len(lines)):
            lower_line = str(lines[idx]).strip().lower()
            if not lower_line.startswith("clock "):
                continue
            if "rise edge" not in lower_line and "fall edge" not in lower_line:
                continue
            period_probe = lines[idx]
            if ")" in period_probe:
                period_probe = period_probe.rsplit(")", 1)[-1]
            period_candidate = self._extract_first_number(period_probe)
            if period_candidate is not None and period_candidate > 0:
                period_value = float(period_candidate)
                break
        return period_value

    def _resolve_IO_delay_state(self, display_text: str, context=None):
        lines = str(display_text or "").split("\n")
        mode = ""
        if isinstance(context, dict):
            mode = str(context.get("mode", "")).strip().lower()

        state = {
            "IO_delay_mode": mode,
            "IO_delay_targets": [],
            "IO_delay_reason": "",
            "IO_delay_period": None,
            "IO_delay_threshold": None,
            "IO_delay_input_value": None,
            "IO_delay_output_value": None,
            "IO_delay_input_line_idx": -1,
            "IO_delay_output_line_idx": -1,
            "IO_delay_input_abs": None,
            "IO_delay_output_abs": None,
            "IO_delay_total_abs": None,
            "IO_delay_has_input": False,
            "IO_delay_has_output": False,
        }

        data_arrival_idx = -1
        for idx, line in enumerate(lines):
            if str(line).strip().lower().startswith("data arrival time"):
                data_arrival_idx = idx
                break

        search_start = data_arrival_idx + 1 if data_arrival_idx >= 0 else 0
        period_value = self._resolve_required_clock_period(lines, search_start)
        state["IO_delay_period"] = period_value
        if period_value is None or period_value <= 0:
            state["IO_delay_reason"] = "missing_period"
            return state

        input_line_idx = -1
        input_line_text = ""
        output_line_idx = -1
        output_line_text = ""

        def _scan_external_delay(target_prefix: str, start_idx: int):
            for s_idx in range(start_idx, len(lines)):
                if str(lines[s_idx]).strip().lower().startswith(target_prefix):
                    return s_idx, lines[s_idx]
            for s_idx, s_line in enumerate(lines):
                if str(s_line).strip().lower().startswith(target_prefix):
                    return s_idx, s_line
            return -1, ""

        input_line_idx, input_line_text = _scan_external_delay(
            "input external delay", search_start
        )
        output_line_idx, output_line_text = _scan_external_delay(
            "output external delay", search_start
        )

        has_input = input_line_idx >= 0
        has_output = output_line_idx >= 0
        state["IO_delay_has_input"] = bool(has_input)
        state["IO_delay_has_output"] = bool(has_output)
        state["IO_delay_input_line_idx"] = int(input_line_idx)
        state["IO_delay_output_line_idx"] = int(output_line_idx)

        if not has_input and not has_output:
            state["IO_delay_reason"] = "missing_data"
            return state

        input_value = None
        output_value = None
        if has_input:
            match_input = re.search(
                r"^\s*input external delay\b\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)",
                input_line_text,
                flags=re.IGNORECASE,
            )
            if match_input:
                try:
                    input_value = float(match_input.group(1))
                except ValueError:
                    input_value = None
            if input_value is None:
                input_value = self._extract_first_number(input_line_text)
            if input_value is None:
                state["IO_delay_reason"] = "missing_data"
                return state
            state["IO_delay_input_value"] = float(input_value)
            state["IO_delay_input_abs"] = abs(float(input_value))
            state["IO_delay_targets"].append({"line_idx": int(input_line_idx)})

        if has_output:
            match_output = re.search(
                r"^\s*output external delay\b\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)",
                output_line_text,
                flags=re.IGNORECASE,
            )
            if match_output:
                try:
                    output_value = float(match_output.group(1))
                except ValueError:
                    output_value = None
            if output_value is None:
                output_value = self._extract_first_number(output_line_text)
            if output_value is None:
                state["IO_delay_reason"] = "missing_data"
                return state
            state["IO_delay_output_value"] = float(output_value)
            state["IO_delay_output_abs"] = abs(float(output_value))
            state["IO_delay_targets"].append({"line_idx": int(output_line_idx)})

        if has_input and has_output:
            total_abs = abs(float(input_value)) + abs(float(output_value))
            threshold = float(period_value) * 0.7
        else:
            total_abs = (
                abs(float(input_value)) if has_input else abs(float(output_value))
            )
            threshold = float(period_value) * 0.5

        dedup_targets = []
        seen_line_idx = set()
        for item in state["IO_delay_targets"]:
            try:
                li = int(item.get("line_idx"))
            except Exception:
                continue
            if li in seen_line_idx:
                continue
            seen_line_idx.add(li)
            dedup_targets.append({"line_idx": li})
        state["IO_delay_targets"] = dedup_targets

        state["IO_delay_total_abs"] = float(total_abs)
        state["IO_delay_threshold"] = float(threshold)
        state["IO_delay_reason"] = "ready"
        return state

    def _check_delay_outlier_by_column(
        self,
        context,
        column_name: str,
        state_prefix: str,
        exclude_delay_cell: bool = False,
        row_filter=None,
    ):
        state = {
            f"{state_prefix}_targets": [],
            f"{state_prefix}_mean": {},
            f"{state_prefix}_sigma": {},
            f"{state_prefix}_hits": [],
            f"{state_prefix}_reason": "",
        }

        if not isinstance(context, dict):
            state[f"{state_prefix}_reason"] = "missing_context"
            return False, state

        detail_rows = self._normalize_timing_path_detail_rows(context)
        data_type_order = ("arrival", "data_path", "required")
        grouped_rows = {data_type: [] for data_type in data_type_order}
        for row in detail_rows:
            point = row.get("point", "")
            if row_filter is not None:
                if not row_filter(row):
                    continue
            elif not self._is_logic_cell_point(point):
                continue
            if exclude_delay_cell and self._is_delay_cell(row.get("cell_type", "")):
                continue
            value = self._to_positive_float(row.get(column_name, ""))
            if value is None:
                continue
            data_type = str(row.get("data_type", "")).strip().lower()
            if data_type not in grouped_rows:
                continue
            grouped_rows[data_type].append(
                {
                    "data_type": data_type,
                    "line_idx": int(row["line_idx"]),
                    "point": point,
                    "value": value,
                }
            )

        has_any_group_data = any(grouped_rows[key] for key in data_type_order)
        if not has_any_group_data:
            state[f"{state_prefix}_reason"] = "missing_data"
            return False, state

        hits = []
        for data_type in data_type_order:
            rows = grouped_rows[data_type]
            if not rows:
                continue
            values = [row["value"] for row in rows]
            mean_val = sum(values) / len(values)
            variance = sum((value - mean_val) ** 2 for value in values) / len(values)
            sigma_val = math.sqrt(variance)
            limit = mean_val + 2.0 * sigma_val

            state[f"{state_prefix}_mean"][data_type] = mean_val
            state[f"{state_prefix}_sigma"][data_type] = sigma_val
            hits.extend([row for row in rows if row["value"] > limit])

        hit_line_idxs = sorted({int(row["line_idx"]) for row in hits})
        targets = [{"line_idx": idx} for idx in hit_line_idxs]

        state[f"{state_prefix}_hits"] = hits
        state[f"{state_prefix}_targets"] = targets
        state[f"{state_prefix}_reason"] = "matched" if hits else "no_outlier"

        return bool(hits), state

    def check_latest_common_point(self, display_text, context=None) -> bool:
        """
        Rule:
        - 只看 Level4 report 文字裡的 "Last common pin:" 行
        - 取冒號後面的內容作為 common pin
        - 有非空 common pin -> True
        - target 指向 "Last common pin" 文字範圍，並補上 matching launcher/capture timing rows
        - 找不到該行或冒號後為空 -> False
        """
        state = {
            "latest_common_point_targets": [],
            "latest_common_point_last_match": None,
            "latest_common_point_pin": "",
            "latest_common_point_reason": "",
        }

        state.update(self._extract_last_common_pin_state(display_text))
        if state.get("latest_common_point_pin"):
            detail_context = dict(context) if isinstance(context, dict) else {}
            detail_context.update(state)
            state["latest_common_point_targets"].extend(
                self._build_latest_common_point_detail_targets(
                    display_text,
                    context=detail_context,
                )
            )
        self._last_latest_common_point_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(state.get("latest_common_point_pin") and state["latest_common_point_targets"])

    def check_cell_delay(self, display_text, context=None) -> bool:
        """
        Rule:
        - Select logic-cell rows from timing_path_detail
        - Use incr values (>0 only) to compute:
            mean = average(values)
            sigma = sqrt(sum((x-mean)^2)/N)
            threshold = mean + 2*sigma
        - Any value > threshold -> True
        - Missing data -> False
        """
        _ = display_text
        matched, state = self._check_delay_outlier_by_column(
            context=context,
            column_name="incr",
            state_prefix="cell_delay",
            row_filter=self._is_cell_delay_row,
        )
        self._last_cell_delay_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(matched)

    def check_transition_delay(self, display_text, context=None) -> bool:
        """
        Rule:
        - Apply the same outlier rule as cell_delay but on trans values.
        - Missing/invalid trans data -> False
        """
        _ = display_text
        matched, state = self._check_delay_outlier_by_column(
            context=context,
            column_name="trans",
            state_prefix="transition_delay",
            row_filter=self._is_transition_delay_row,
        )
        self._last_transition_delay_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(matched)

    def check_large_fanout(self, display_text, context=None) -> bool:
        """
        Rule:
        - Apply the same outlier rule as transition_delay but on fanout values.
        - Exclude delay-cell rows.
        - Missing/invalid fanout data -> False
        """
        _ = display_text
        matched, state = self._check_delay_outlier_by_column(
            context=context,
            column_name="fanout",
            state_prefix="large_fanout",
            row_filter=self._is_net_detail_row,
        )
        self._last_large_fanout_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(matched)

    def check_large_cap(self, display_text, context=None) -> bool:
        """
        Rule:
        - Apply the same outlier rule as transition_delay but on cap values.
        - Exclude delay-cell rows.
        - Missing/invalid cap data -> False
        """
        _ = display_text
        matched, state = self._check_delay_outlier_by_column(
            context=context,
            column_name="cap",
            state_prefix="large_cap",
            row_filter=self._is_net_detail_row,
        )
        self._last_large_cap_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(matched)

    def check_large_uncertainty(self, display_text, context=None) -> bool:
        """
        Rule:
        - line_target: clock uncertainty 行
        - setup: abs(clock_uncertainty) > 10% of period
        - hold: process_number <= 12 -> threshold 3ps, else 5ps
        - missing data -> False
        """
        state = self._resolve_large_uncertainty_state(display_text, context=context)
        self._last_large_uncertainty_state = state
        if isinstance(context, dict):
            context.update(state)

        threshold = state.get("large_uncertainty_threshold")
        abs_value = state.get("large_uncertainty_abs_value")
        if threshold is None or abs_value is None:
            return False
        return float(abs_value) > float(threshold)

    def check_IO_delay(self, display_text, context=None) -> bool:
        """
        Rule:
        - setup/hold only
        - only one external delay (input or output): abs(value) > 50% of period
        - both input/output external delay: abs(input) + abs(output) > 70% of period
        - missing data -> False
        """
        state = self._resolve_IO_delay_state(display_text, context=context)
        self._last_IO_delay_state = state
        if isinstance(context, dict):
            context.update(state)

        threshold = state.get("IO_delay_threshold")
        total_abs = state.get("IO_delay_total_abs")
        if threshold is None or total_abs is None:
            return False
        return float(total_abs) > float(threshold)

    def check_wrong_rc_annotated_type(self, display_text, context=None) -> bool:
        """
        Rule:
        - For timing_path_detail rows:
          if cell_type is non-empty and annotation_symbol is not '&'/'＆' -> True
        - Highlight all matched line_idx rows.
        - Missing data -> False
        """
        _ = display_text
        state = {
            "wrong_rc_annotated_type_targets": [],
            "wrong_rc_annotated_type_hits": [],
            "wrong_rc_annotated_type_reason": "",
        }
        detail_rows = self._normalize_timing_path_detail_rows(context)
        if not detail_rows:
            state["wrong_rc_annotated_type_reason"] = "missing_data"
            self._last_wrong_rc_annotated_type_state = state
            if isinstance(context, dict):
                context.update(state)
            return False

        hits = []
        for row in detail_rows:
            if not self._is_logic_cell_detail_row(row):
                continue
            cell_type = str(row.get("cell_type", "")).strip()
            symbol = str(row.get("annotation_symbol", "")).strip()
            # Missing annotation symbol is treated as missing data for this row,
            # and should not be counted as wrong annotation type.
            if not symbol:
                continue
            if symbol in {"&", "＆"}:
                continue
            hits.append(
                {
                    "line_idx": int(row["line_idx"]),
                    "cell_type": cell_type,
                    "annotation_symbol": symbol,
                    "point": str(row.get("point", "")),
                }
            )

        if not hits:
            state["wrong_rc_annotated_type_reason"] = "no_match"
            self._last_wrong_rc_annotated_type_state = state
            if isinstance(context, dict):
                context.update(state)
            return False

        line_idxs = sorted({int(item["line_idx"]) for item in hits})
        state["wrong_rc_annotated_type_hits"] = hits
        state["wrong_rc_annotated_type_targets"] = [
            {"line_idx": int(idx)} for idx in line_idxs
        ]
        state["wrong_rc_annotated_type_reason"] = "matched"

        self._last_wrong_rc_annotated_type_state = state
        if isinstance(context, dict):
            context.update(state)
        return True

    def check_delta_trans(self, display_text, context=None) -> bool:
        """
        Rule:
        - abs(DTrans) > 0.005 -> True
        - highlight only DTrans value range for matched rows
        - missing data -> False
        """
        state = {
            "delta_trans_threshold": 0.005,
            "delta_trans_targets": [],
            "delta_trans_hits": [],
            "delta_trans_reason": "",
        }
        detail_rows = self._normalize_timing_path_detail_rows(context)
        if not detail_rows:
            state["delta_trans_reason"] = "missing_data"
            self._last_delta_trans_state = state
            if isinstance(context, dict):
                context.update(state)
            return False

        hits = []
        targets = []
        for row in detail_rows:
            raw_value = row.get("dtrans", "")
            value = self._to_float(raw_value)
            if value is None:
                continue
            if abs(value) <= 0.005:
                continue
            hits.append(
                {
                    "line_idx": int(row["line_idx"]),
                    "value": float(value),
                    "dtrans": str(raw_value),
                }
            )
            targets.append(
                self._build_column_value_target(
                    display_text=display_text,
                    line_idx=int(row["line_idx"]),
                    column_name="dtrans",
                    preferred_value=str(raw_value),
                )
            )

        state["delta_trans_hits"] = hits
        state["delta_trans_targets"] = targets
        state["delta_trans_reason"] = "matched" if targets else "no_match"

        self._last_delta_trans_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(targets)

    def check_delta_delay(self, display_text, context=None) -> bool:
        """
        Rule:
        - sum(abs(Delta)) > 40% * abs(slack) -> True
        - if matched, highlight Delta value range on each contributing row
        - missing data -> False
        """
        state = {
            "delta_delay_sum_abs": None,
            "delta_delay_threshold": None,
            "delta_delay_targets": [],
            "delta_delay_rows": [],
            "delta_delay_reason": "",
        }
        detail_rows = self._normalize_timing_path_detail_rows(context)
        if not detail_rows or not isinstance(context, dict):
            state["delta_delay_reason"] = "missing_data"
            self._last_delta_delay_state = state
            if isinstance(context, dict):
                context.update(state)
            return False

        slack_val = self._to_float(context.get("slack"))
        if slack_val is None:
            state["delta_delay_reason"] = "missing_slack"
            self._last_delta_delay_state = state
            context.update(state)
            return False

        delta_rows = []
        sum_abs_delta = 0.0
        for row in detail_rows:
            raw_delta = row.get("delta", "")
            delta_value = self._to_float(raw_delta)
            if delta_value is None:
                continue
            sum_abs_delta += abs(delta_value)
            delta_rows.append(
                {
                    "line_idx": int(row["line_idx"]),
                    "value": float(delta_value),
                    "delta": str(raw_delta),
                }
            )

        if not delta_rows:
            state["delta_delay_reason"] = "missing_data"
            self._last_delta_delay_state = state
            context.update(state)
            return False

        threshold = abs(float(slack_val)) * 0.4
        state["delta_delay_sum_abs"] = sum_abs_delta
        state["delta_delay_threshold"] = threshold
        state["delta_delay_rows"] = delta_rows

        if sum_abs_delta > threshold:
            state["delta_delay_targets"] = [
                self._build_column_value_target(
                    display_text=display_text,
                    line_idx=int(row["line_idx"]),
                    column_name="delta",
                    preferred_value=str(row.get("delta", "")),
                )
                for row in delta_rows
            ]
            state["delta_delay_reason"] = "matched"
        else:
            state["delta_delay_reason"] = "no_match"

        self._last_delta_delay_state = state
        context.update(state)
        return bool(state["delta_delay_targets"])

    def _check_large_library_value_impl(
        self,
        display_text,
        context=None,
        expected_mode: str = "",
        state_prefix: str = "",
    ):
        _ = display_text
        mode = ""
        if isinstance(context, dict):
            mode = str(context.get("mode", "")).strip().lower()
        expected = str(expected_mode or "").strip().lower()

        state = {
            f"{state_prefix}_targets": [],
            f"{state_prefix}_hits": [],
            f"{state_prefix}_reason": "",
            f"{state_prefix}_mode": mode,
            f"{state_prefix}_threshold_config": {},
        }

        if not isinstance(context, dict):
            state[f"{state_prefix}_reason"] = "missing_context"
            return False, state
        if mode != expected:
            state[f"{state_prefix}_reason"] = "mode_mismatch"
            return False, state

        detail_rows = self._normalize_timing_path_detail_rows(context)
        if not detail_rows:
            state[f"{state_prefix}_reason"] = "missing_data"
            return False, state

        library_cfg = self._resolve_library_threshold_config(context)
        state[f"{state_prefix}_threshold_config"] = library_cfg

        hits = []
        targets = []
        for row in detail_rows:
            if not self._is_logic_cell_detail_row(row):
                continue
            point = str(row.get("point", "")).strip()
            # Restrict to arc-like points to avoid summary/header rows.
            if "/" not in point:
                continue

            incr_value = self._to_float(row.get("incr", ""))
            if incr_value is None:
                continue

            library_type, threshold, matched_pattern = self._resolve_point_library_threshold(
                point,
                library_cfg,
            )
            if incr_value <= threshold:
                continue

            line_idx = int(row["line_idx"])
            hits.append(
                {
                    "line_idx": line_idx,
                    "point": point,
                    "incr": float(incr_value),
                    "threshold": float(threshold),
                    "library_type": library_type,
                    "matched_pattern": matched_pattern,
                }
            )
            targets.append({"line_idx": line_idx})

        if not hits:
            state[f"{state_prefix}_reason"] = "no_match"
            return False, state

        dedup_targets = []
        seen = set()
        for item in sorted(targets, key=lambda x: int(x.get("line_idx", -1))):
            line_idx = int(item.get("line_idx"))
            if line_idx in seen:
                continue
            seen.add(line_idx)
            dedup_targets.append({"line_idx": line_idx})

        state[f"{state_prefix}_hits"] = hits
        state[f"{state_prefix}_targets"] = dedup_targets
        state[f"{state_prefix}_reason"] = "matched"
        return True, state

    def check_large_library_setup_value(self, display_text, context=None) -> bool:
        matched, state = self._check_large_library_value_impl(
            display_text=display_text,
            context=context,
            expected_mode="setup",
            state_prefix="large_library_setup_value",
        )
        self._last_large_library_setup_value_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(matched)

    def check_large_library_hold_value(self, display_text, context=None) -> bool:
        matched, state = self._check_large_library_value_impl(
            display_text=display_text,
            context=context,
            expected_mode="hold",
            state_prefix="large_library_hold_value",
        )
        self._last_large_library_hold_value_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(matched)

    def check_helf_cycle_path(self, display_text, context=None) -> bool:
        if not isinstance(context, dict):
            return False
        detail_rows = self._normalize_timing_path_detail_rows(context)
        if not detail_rows:
            return False

        launcher_edge = None
        launcher_line_idx = None
        for row in detail_rows:
            if row.get("data_type") == "arrival":
                point = f"{row.get('point', '')} {row.get('cell_type', '')}".lower()
                if "rise edge" in point:
                    launcher_edge = "rise"
                    launcher_line_idx = row.get("line_idx")
                    break
                elif "fall edge" in point:
                    launcher_edge = "fall"
                    launcher_line_idx = row.get("line_idx")
                    break

        capture_edge = None
        capture_line_idx = None
        for row in detail_rows:
            if row.get("data_type") == "required":
                point = f"{row.get('point', '')} {row.get('cell_type', '')}".lower()
                if "rise edge" in point:
                    capture_edge = "rise"
                    capture_line_idx = row.get("line_idx")
                    break
                elif "fall edge" in point:
                    capture_edge = "fall"
                    capture_line_idx = row.get("line_idx")
                    break

        if not launcher_edge or not capture_edge:
            return False

        is_half_cycle = (launcher_edge != capture_edge)
        
        if is_half_cycle:
            targets = []
            if launcher_line_idx is not None:
                targets.append({"line_idx": int(launcher_line_idx)})
            if capture_line_idx is not None:
                targets.append({"line_idx": int(capture_line_idx)})
            context["_helf_cycle_path_targets"] = targets
        else:
            context["_helf_cycle_path_targets"] = []

        return is_half_cycle

    def build_helf_cycle_path_targets(self, display_text: str, context=None):
        if isinstance(context, dict):
            return context.get("_helf_cycle_path_targets", [])
        return []

    def _find_clock_source_hl_targets(self, display_text: str):
        lines = str(display_text or "").split("\n")
        targets = []

        for idx, line in enumerate(lines):
            stripped = line.lstrip()
            lowered = stripped.lower()
            if not (lowered.startswith("startpoint:") or lowered.startswith("endpoint:")):
                continue

            paren_matches = list(re.finditer(r"\(([^()]*)\)", line))
            if not paren_matches:
                continue

            last_match = paren_matches[-1]
            inside = last_match.group(1)
            by_match = re.search(r"\bby\s+([^\s)]+)\s*$", inside, flags=re.IGNORECASE)
            if not by_match:
                continue

            clock_source_text = by_match.group(1).strip()
            if not clock_source_text:
                continue

            abs_start = last_match.start(1) + by_match.start(1)
            abs_end = abs_start + len(clock_source_text)
            targets.append(
                {
                    "line_idx": int(idx),
                    "start_idx": int(abs_start),
                    "end_idx": int(abs_end),
                    "text": clock_source_text,
                }
            )

        return targets
