import re
import os
import concurrent.futures
import gzip
import json
import logging

from ..BaseParser import BaseParser

try:
    from critical_path_finder import create_critical_path_finder
except ImportError:
    from ...critical_path_finder import create_critical_path_finder

class STAParser(BaseParser):
    """Parses raw STA timing reports into structured data."""
    
    def __init__(self, block_mapping=None, critical_path_config=None):
        self.block_mapping = block_mapping or {}
        self.critical_path_config = critical_path_config or {}
        self.critical_path_finder = create_critical_path_finder("primetime")
        
        self.re_startpoint = re.compile(r"Startpoint:\s+(.*)")
        self.re_endpoint = re.compile(r"Endpoint:\s+(.*)")
        self.re_path_group = re.compile(r"Path Group:\s+(.*)")
        self.re_slack = re.compile(r"slack\s+\((VIOLATED|MET)\)(.*)", re.IGNORECASE)
        self.re_slack_status = re.compile(r"\b(VIOLATED|MET)\b", re.IGNORECASE)
        self.re_slack_no_derate = re.compile(
            r"slack\s+\(with no derating\)\s+\((VIOLATED|MET)\)"
            r"\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)",
            re.IGNORECASE,
        )
        self.re_data_arrival = re.compile(r"data arrival time\s+([-\d\.]+)")
        self.re_data_required = re.compile(r"data required time\s+([-\d\.]+)")
        self.re_startpoint_clock = re.compile(r"Startpoint:.*clocked by ([^)]+)\)", re.IGNORECASE)
        self.re_startpoint_clock_source = re.compile(
            r"Startpoint:.*\(\s*clock\s+source\s+['\"]([^'\"]+)['\"]\s*\)",
            re.IGNORECASE,
        )
        self.re_endpoint_clock = re.compile(r"Endpoint:.*clocked by ([^)]+)\)", re.IGNORECASE)
        self.re_endpoint_async_check_clock = re.compile(
            r"Endpoint:.*\(\s*(?:recovery|removal)\s+check\s+against\s+"
            r"(?:rising|falling)-edge\s+clock\s+([^)]+)\)",
            re.IGNORECASE,
        )
        self.re_input_port_clock = re.compile(
            r"^\s*(\S+)\s+\(\s*input\s+port\s+clock\s*\)",
            re.IGNORECASE | re.MULTILINE,
        )
        self.re_clock_skew = re.compile(r"clock\s+skew[^-\d]*([-\d\.]+)", re.IGNORECASE)

    def _build_critical_path_context(self, parsed_data: dict, timing_path_detail: list, mode: str) -> dict:
        context = dict(parsed_data or {})
        context.update(
            {
                "mode": str(mode or "").strip().lower(),
                "timing_path_detail": timing_path_detail,
                "critical_path_config": self.critical_path_config,
                "library_threshold": self.critical_path_config.get("library_threshold", {}),
                "process_number": self.critical_path_config.get("process_number", 0),
            }
        )
        return context

    def _check_critical_path(self, raw_timing_path: str, parsed_data: dict, timing_path_detail: list, mode: str) -> dict:
        context = self._build_critical_path_context(parsed_data, timing_path_detail, mode)
        try:
            return self.critical_path_finder.check_critical_path(
                mode,
                raw_timing_path,
                context=context,
            )
        except Exception as exc:
            logging.exception(f"[STAParser] critical_path_finder failed: {exc}")
            return {}

    def get_block_name(self, startpoint: str) -> str:
        """依據 startpoint 找出對應的 block_name，若皆不符則歸類為 top"""
        for b_name, keywords in self.block_mapping.items():
            for kw in keywords:
                if kw in startpoint:
                    return b_name
        return "top"

    def _clean_value(self, value: str) -> str:
        return str(value).strip().rstrip("\\/").strip()

    def _normalize_group(self, path_group: str) -> str:
        return self._clean_value(path_group).lower()

    def get_launch_clock(self, raw_text: str, path_group: str) -> str:
        group = self._normalize_group(path_group)

        if group.startswith("in2reg"):
            m_input_port = re.search(
                r"Startpoint:.*\(\s*input\s+port\s+clocked\s+by\s+([^)]+)\)",
                raw_text,
                re.IGNORECASE,
            )
            if m_input_port:
                clk = self._clean_value(m_input_port.group(1))
                return f"input_port({clk})"

            # fallback: 同樣從 Startpoint 的 clocked by 抓 clock 名稱
            m_generic = self.re_startpoint_clock.search(raw_text)
            if m_generic:
                clk = self._clean_value(m_generic.group(1))
                return f"input_port({clk})"

            # Recovery paths can describe the asynchronous input simply as
            # "Startpoint: aresetn (input port)".  In that form the launch
            # clock is printed in the Point table, for example:
            #   clock (input port clock) (rise edge)
            m_point_clock = self.re_input_port_clock.search(raw_text)
            if m_point_clock:
                clk = self._clean_value(m_point_clock.group(1))
                return f"input_port({clk})"

            return "input_port(UNKNOWN_LAUNCH)"

        # 規則 2: 其他 timing_group
        # Startpoint: ... (rising edge-triggered flip-flop clocked by vsp_clk_in)
        # launch_clock -> vsp_clk_in
        m = self.re_startpoint_clock.search(raw_text)
        if m:
            return self._clean_value(m.group(1))

        # PrimeTime may describe a top-level clock port this way:
        # Startpoint: clk_in (clock source 'clk_in')
        m = self.re_startpoint_clock_source.search(raw_text)
        if m:
            return self._clean_value(m.group(1))

        return "UNKNOWN_LAUNCH"

    def get_capture_clock(self, raw_text: str, path_group: str) -> str:
        group = self._normalize_group(path_group)

        if group.startswith("reg2out"):
            m_output_port = re.search(
                r"Endpoint:.*\(\s*output\s+port\s+clocked\s+by\s+([^)]+)\)",
                raw_text,
                re.IGNORECASE,
            )
            if m_output_port:
                clk = self._clean_value(m_output_port.group(1))
                return f"outport({clk})"

            # fallback: 同樣從 Endpoint 的 clocked by 抓 clock 名稱
            m_generic = self.re_endpoint_clock.search(raw_text)
            if m_generic:
                clk = self._clean_value(m_generic.group(1))
                return f"outport({clk})"

            return "outport(UNKNOWN_CAPTURE)"

        # 規則 2: 其他 timing_group
        # Endpoint: ... (rising edge-triggered flip-flop clocked by vsp_clk_in)
        # capture_clock -> vsp_clk_in
        m = self.re_endpoint_clock.search(raw_text)
        if m:
            return self._clean_value(m.group(1))

        # PrimeTime recovery/removal checks use a different Endpoint
        # description from ordinary setup/hold paths:
        #   (recovery check against rising-edge clock aclk_peri0_p)
        #   (removal check against rising-edge clock clk_xtal_cptra)
        m = self.re_endpoint_async_check_clock.search(raw_text)
        if m:
            return self._clean_value(m.group(1))

        return "UNKNOWN_CAPTURE"

    def _get_startpoint_instance(self, raw_text: str) -> str:
        m_start = self.re_startpoint.search(raw_text)
        if not m_start:
            return ""

        startpoint_text = self._clean_value(m_start.group(1))
        if " (" in startpoint_text:
            return startpoint_text.split(" (", 1)[0].strip()
        return startpoint_text

    def _is_input_port_startpoint(self, raw_text: str) -> bool:
        m_start = self.re_startpoint.search(raw_text)
        return bool(m_start and re.search(r"\(\s*input\s+port\b", m_start.group(1), re.IGNORECASE))

    def _path_header_info(self, raw_text: str):
        for line in raw_text.splitlines():
            if re.match(r"^\s*Point(?:\s|$)", line, re.IGNORECASE):
                return self._resolve_timing_detail_header_spans(line)
        return None

    def _extract_path_value_from_point_line(self, point_line: str, header_info=None):
        # Use the same column parser as timing_path_detail. Preserve indentation:
        # Voltage and Location follow Path and must never become timing values.
        if header_info and "path" in header_info.get("spans", {}):
            row = self._parse_timing_detail_row(point_line, 0, "arrival", header_info)
            value = str((row or {}).get("path", "")).split()
            return float(value[0]) if value else None

        # Legacy reports without a Path header: do not interpret coordinates or
        # voltage as Path. An explicit r/f marker identifies a pin arrival.
        line = re.sub(r"\([^()]*,[^()]*\)\s*$", "", point_line)
        number = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
        edge = re.search(rf"({number})\s+[rf](?=\s|$)", line, re.IGNORECASE)
        if edge:
            return float(edge.group(1))
        right_part = line.rsplit(")", 1)[-1]
        values = re.findall(number, right_part)
        return float(values[-1]) if values else None

    def _extract_point_name_from_line(self, point_line: str) -> str:
        line = str(point_line).rstrip()
        m = re.match(r"^\s*(.*?)\s{2,}[-+]?\d+(?:\.\d+)?(?:\s+|$)", line)
        if m:
            return self._clean_value(m.group(1))
        # fallback: 即使欄位間只有單一空白，也只取 point 欄位名稱
        m = re.match(r"^\s*(.+?)\s+[-+]?\d+(?:\.\d+)?(?:\s+|$)", line)
        if m:
            return self._clean_value(m.group(1))
        return self._clean_value(line)

    def _is_instance_pin_line(self, line: str, instance: str) -> bool:
        if not instance:
            return False
        # 使用 instance 邊界比對，避免把 "..._MSRAM_bisr_inst/..." 誤認成 "..._MSRAM/..."
        return line.startswith(f"{instance}/") or line.startswith(f"{instance} (")

    def _get_first_pin_for_instance(self, raw_text: str, instance: str) -> str:
        inst = self._clean_value(instance)
        if not inst:
            return ""

        for line in raw_text.splitlines():
            stripped_line = line.strip()
            if not stripped_line:
                continue
            if stripped_line.lower().startswith("data arrival time"):
                break
            if not self._is_instance_pin_line(stripped_line, inst):
                continue
            point, cell_type = self._split_point_and_cell_type(
                self._extract_point_name_from_line(stripped_line)
            )
            if cell_type.lower() == "net":
                continue
            return point
        return ""

    def _get_last_pin_for_instance(self, raw_text: str, instance: str) -> str:
        """Return the data-output boundary for a startpoint instance.

        PrimeTime prints the startpoint clock/control input first and its data
        output last.  Use that ordering instead of depending on pin names such
        as CK, EN, CP, Q, or QN.
        """
        inst = self._clean_value(instance)
        if not inst:
            return ""

        last_pin = ""
        for line in raw_text.splitlines():
            stripped_line = line.strip()
            if stripped_line.lower().startswith("data arrival time"):
                break
            if not self._is_instance_pin_line(stripped_line, inst):
                continue
            point, cell_type = self._split_point_and_cell_type(
                self._extract_point_name_from_line(stripped_line)
            )
            if cell_type.lower() == "net":
                continue
            last_pin = point
        return last_pin

    def _get_endpoint_instance(self, raw_text: str) -> str:
        m_end = self.re_endpoint.search(raw_text)
        if not m_end:
            return ""

        endpoint_text = self._clean_value(m_end.group(1))
        if " (" in endpoint_text:
            return endpoint_text.split(" (", 1)[0].strip()
        return endpoint_text

    def get_start_point_pin(self, raw_text: str, start_point: str = "") -> str:
        start_instance = self._clean_value(start_point)
        if " (" in start_instance:
            start_instance = start_instance.split(" (", 1)[0].strip()
        if not start_instance:
            start_instance = self._get_startpoint_instance(raw_text)

        # start_point_pin is the beginning of the data path, so use the last
        # startpoint row (the cell output), not its clock/control input.
        pin = self._get_last_pin_for_instance(raw_text, start_instance)
        return pin if pin else start_instance

    def get_end_point_pin(self, raw_text: str, end_point: str = "") -> str:
        end_instance = self._clean_value(end_point)
        if " (" in end_instance:
            end_instance = end_instance.split(" (", 1)[0].strip()
        if not end_instance:
            end_instance = self._get_endpoint_instance(raw_text)

        pin = self._get_first_pin_for_instance(raw_text, end_instance)
        return pin if pin else end_instance

    def get_launch_delay(self, raw_text: str, path_group: str) -> float:
        group = self._normalize_group(path_group)
        # A top-level input port has no launch sequential cell and therefore no
        # source-to-FF launch clock path. Its input delay belongs to the data
        # arrival path and launch latency is intentionally zero.
        if group.startswith("in2reg") or self._is_input_port_startpoint(raw_text):
            return 0.0

        lines = raw_text.splitlines()
        header_info = self._path_header_info(raw_text)
        arrival_idx = len(lines)
        for idx, line in enumerate(lines):
            if line.strip().lower().startswith("data arrival time"):
                arrival_idx = idx
                break

        # 1) 抓 launch 這段的 clock source latency path (在 data arrival 前)
        launch_source_latency = None
        for idx in range(0, arrival_idx):
            stripped_line = lines[idx].strip().lower()
            if not stripped_line.startswith("clock source latency"):
                continue
            value = self._extract_path_value_from_point_line(lines[idx], header_info)
            if value is not None:
                launch_source_latency = float(value)
                break

        if launch_source_latency is None:
            logging.warning("get_launch_delay: missing launch root Path")
            return 0.0

        # 2) 抓 startpoint instance 對應第一行 path (在 data arrival 前)
        startpoint_instance = self._get_startpoint_instance(raw_text)
        if not startpoint_instance:
            return 0.0

        startpoint_path = None
        for idx in range(0, arrival_idx):
            stripped_line = lines[idx].strip()
            if not self._is_instance_pin_line(stripped_line, startpoint_instance):
                continue
            _, cell_type = self._split_point_and_cell_type(
                self._extract_point_name_from_line(stripped_line)
            )
            if cell_type.lower() == "net":
                continue

            path_value = self._extract_path_value_from_point_line(lines[idx], header_info)
            # The first pin is the latency boundary. Missing EN/CP must not
            # silently shift the boundary to Q.
            startpoint_path = float(path_value) if path_value is not None else None
            break

        if startpoint_path is None:
            logging.warning("get_launch_delay: missing Path for %s", startpoint_instance)
            return 0.0

        # 3) launch_delay = startpoint_path - launch_source_latency
        return float(startpoint_path) - float(launch_source_latency)

    def get_capture_delay(self, raw_text: str, path_group: str, file_type: str) -> float:
        group = self._normalize_group(path_group)

        # setup/hold 共用規則 1: reg2out 直接為 0
        if group.startswith("reg2out"):
            return 0.0

        # setup/hold 共用規則 2:
        # data arrival time 後先抓週期起點(cycle_path)定位，再抓 clock source latency path 與 endpoint path
        # capture_delay = endpoint_path - clock_source_latency_path
        endpoint_instance = self._get_endpoint_instance(raw_text)
        if not endpoint_instance:
            return 0.0

        lines = raw_text.splitlines()
        header_info = self._path_header_info(raw_text)
        arrival_idx = -1
        for idx, line in enumerate(lines):
            if line.strip().lower().startswith("data arrival time"):
                arrival_idx = idx
                break

        if arrival_idx < 0:
            return 0.0

        cycle_path = None
        cycle_idx = -1
        for idx in range(arrival_idx + 1, len(lines)):
            stripped_line = lines[idx].strip()
            if not stripped_line or stripped_line.startswith("-"):
                continue
            value = self._extract_path_value_from_point_line(lines[idx], header_info)
            if value is not None:
                cycle_path = value
                cycle_idx = idx
                break

        if cycle_path is None:
            logging.warning("get_capture_delay: missing capture cycle Path")
            return 0.0

        capture_source_latency = None
        for idx in range(cycle_idx + 1, len(lines)):
            stripped_line = lines[idx].strip().lower()
            if not stripped_line.startswith("clock source latency"):
                continue
            value = self._extract_path_value_from_point_line(lines[idx], header_info)
            if value is not None:
                capture_source_latency = float(value)
                break

        if capture_source_latency is None:
            logging.warning("get_capture_delay: missing capture root Path")
            return 0.0

        endpoint_prefix = f"{endpoint_instance}/"
        endpoint_path = None
        for idx in range(cycle_idx + 1, len(lines)):
            stripped_line = lines[idx].strip()
            if not stripped_line.startswith(endpoint_prefix):
                continue
            value = self._extract_path_value_from_point_line(lines[idx], header_info)
            # The first endpoint row in the required section is the capture
            # clock-input boundary. Do not silently move to another pin.
            endpoint_path = float(value) if value is not None else None
            break

        if endpoint_path is None:
            logging.warning(
                "get_capture_delay: missing capture endpoint Path for %s",
                endpoint_instance,
            )
            return 0.0

        return float(endpoint_path) - float(capture_source_latency)

    def get_clock_skew(self, raw_text: str, path_group: str, file_type: str) -> float:
        launch_delay = self.get_launch_delay(raw_text, path_group)
        capture_delay = self.get_capture_delay(raw_text, path_group, file_type)
        clock_skew = float(capture_delay) - float(launch_delay)
        return clock_skew

    def get_data_latency(self, raw_text: str, path_group: str) -> float:
        # 規則：
        # data_latency = (第一個 data arrival time 的 Path)
        #              - (data arrival 前 startpoint instance 最後一列的 Path)
        # PrimeTime 固定順序為 clock/control input 在前、data output 在後；
        # 因此不需辨識 CK/EN/CP/Q/QN 等 pin 名稱。
        # 備註：此處不依 path_group 分流，統一使用同一套規則
        _ = path_group

        startpoint_instance = self._get_startpoint_instance(raw_text)
        if not startpoint_instance:
            return 0.0

        lines = raw_text.splitlines()
        header_info = self._path_header_info(raw_text)

        arrival_idx = -1
        arrival_path = None
        for idx, line in enumerate(lines):
            stripped_line = line.strip()
            if not stripped_line.lower().startswith("data arrival time"):
                continue
            value = self._extract_path_value_from_point_line(lines[idx], header_info)
            if value is not None:
                arrival_idx = idx
                arrival_path = float(value)
                break

        if arrival_idx < 0 or arrival_path is None:
            return 0.0

        startpoint_output_path = None
        found_startpoint_row = False
        for idx in range(0, arrival_idx):
            stripped_line = lines[idx].strip()
            if not stripped_line or stripped_line.lower().startswith("startpoint:"):
                continue
            if not self._is_instance_pin_line(stripped_line, startpoint_instance):
                continue

            _, cell_type = self._split_point_and_cell_type(
                self._extract_point_name_from_line(stripped_line)
            )
            if cell_type.lower() == "net":
                continue

            found_startpoint_row = True
            value = self._extract_path_value_from_point_line(lines[idx], header_info)
            # Keep updating so the final matching row is the cell data output.
            # If that final row has no Path, report failure instead of falling
            # back to the earlier clock/control input.
            startpoint_output_path = float(value) if value is not None else None

        if not found_startpoint_row or startpoint_output_path is None:
            logging.warning(
                "get_data_latency: missing startpoint output Path for %s",
                startpoint_instance,
            )
            return 0.0

        return float(arrival_path) - float(startpoint_output_path)

    def _parse_slack_fields(self, raw_text: str):
        """
        解析 slack 行：
        - slack_no_derate = Derate Summary Report 的 with no derating 值
        - slack = slack 行最後一個數字

        舊格式若沒有 Derate Summary Report，暫時維持既有行為，使用 slack
        行第一個數字。這個 fallback 是相容舊 report，不代表該數字必然具有
        no-derate 語意。
        """
        parsed_status = None
        parsed_slack = None
        parsed_slack_no_derate = None
        lines = raw_text.splitlines()

        # PrimeTime 的主 slack 是 statistical adjustment 後第一個 slack 欄位。
        # 括號內可能帶額外說明，例如「VIOLATED: increase significant
        # digits」，因此只讀取欄位名稱、VIOLATED/MET 與最右側 Path 值。
        after_statistical_adjustment = False
        for line in lines:
            stripped = line.strip()
            lowered = stripped.lower()
            if lowered.startswith("statistical adjustment"):
                after_statistical_adjustment = True
                continue
            if not after_statistical_adjustment or not lowered.startswith("slack"):
                continue

            status_match = self.re_slack_status.search(stripped)
            numeric_tokens = re.findall(r"[-+]?\d+\.\d+|[-+]?\d+", stripped)
            if status_match and numeric_tokens:
                parsed_status = status_match.group(1).upper()
                parsed_slack = float(numeric_tokens[-1])
                # 沒有 Derate Summary Report 的舊格式仍以第一個數字作為
                # slack_no_derate fallback，後面的明確欄位會覆蓋它。
                parsed_slack_no_derate = float(numeric_tokens[0])
            break

        # 相容沒有 statistical adjustment 欄位的舊 PrimeTime report。
        if parsed_slack is None:
            for line in lines:
                m = self.re_slack.search(line)
                if not m:
                    continue
                numeric_tokens = re.findall(r"[-+]?\d+\.\d+|[-+]?\d+", m.group(2))
                if not numeric_tokens:
                    continue
                parsed_status = self._clean_value(m.group(1)).upper()
                parsed_slack_no_derate = float(numeric_tokens[0])
                parsed_slack = float(numeric_tokens[-1])
                break

        no_derate_match = self.re_slack_no_derate.search(raw_text)
        if no_derate_match:
            try:
                parsed_slack_no_derate = float(no_derate_match.group(2))
                if parsed_status is None:
                    status_text = self._clean_value(no_derate_match.group(1)).upper()
                    parsed_status = "VIOLATED" if status_text == "VIOLATED" else "MET"
            except ValueError:
                pass

        return parsed_slack_no_derate, parsed_slack, parsed_status

    def _sanitize_level4_timing_path(self, raw_text: str) -> str:
        """
        將 RTF 來源的 timing path 轉為純文字，避免 Level4 出現 \\pard/\\cf0 等控制碼。
        僅影響 Level4 的顯示資料，不改動原始解析流程。
        """
        text = str(raw_text).replace("\r\n", "\n").replace("\r", "\n")
        looks_like_rtf = ("{\\rtf" in text) or ("\\pard" in text) or ("\\cf0" in text)
        if not looks_like_rtf:
            return text

        cleaned_lines = []
        for raw_line in text.split("\n"):
            line = raw_line.strip("\ufeff")
            stripped = line.strip()
            if not stripped:
                if cleaned_lines and cleaned_lines[-1] != "":
                    cleaned_lines.append("")
                continue

            if stripped in ("{", "}"):
                continue

            # 移除前綴大括號與 RTF control words (ex: \\f0\\fs24 \\cf0)
            line = line.lstrip("{").strip()
            line = re.sub(r"^(?:\\[a-zA-Z]+-?\d* ?)+", "", line).lstrip()

            # RTF 內容常以反斜線作為行尾控制符，顯示前先去除
            line = re.sub(r"\\+$", "", line).rstrip()
            line = line.rstrip("}").rstrip()

            if not line:
                continue
            cleaned_lines.append(line)

        if not cleaned_lines:
            return text
        return "\n".join(cleaned_lines)

    @staticmethod
    def _strip_trailing_backslashes(text: str) -> str:
        return re.sub(r"\\+$", "", str(text)).rstrip()

    @staticmethod
    def _is_separator_line(line: str) -> bool:
        cleaned = STAParser._strip_trailing_backslashes(line).strip()
        return bool(cleaned) and bool(re.match(r"^-{5,}$", cleaned))

    @staticmethod
    def _resolve_timing_detail_header_spans(header_line: str):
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
        header_text = str(header_line or "")
        for col_name in known_columns:
            match = re.search(rf"\b{col_name}\b", header_text, flags=re.IGNORECASE)
            if not match:
                continue
            found_positions.append((match.start(), col_name))
        found_positions.sort(key=lambda item: item[0])

        spans = {}
        for idx, (start, col_name) in enumerate(found_positions):
            if idx + 1 < len(found_positions):
                end = found_positions[idx + 1][0]
            else:
                end = len(header_text)
            spans[col_name] = (int(start), int(max(start, end)))

        first_col_start = found_positions[0][0] if found_positions else None
        return {
            "spans": spans,
            "first_col_start": int(first_col_start) if first_col_start is not None else None,
        }

    @staticmethod
    def _split_point_and_cell_type(point_text: str):
        point = str(point_text or "").strip()
        if not point:
            return "", ""
        m = re.search(r"\(([^()]+)\)\s*$", point)
        if not m:
            return point, ""
        cell_type = str(m.group(1)).strip()
        point_name = str(point[: m.start()]).rstrip()
        if not point_name:
            return point, cell_type
        return point_name, cell_type

    @staticmethod
    def _extract_cell_type(point_text: str) -> str:
        _, cell_type = STAParser._split_point_and_cell_type(point_text)
        return cell_type

    @staticmethod
    def _timing_detail_instance_name(point_text: str) -> str:
        point, _cell_type = STAParser._split_point_and_cell_type(point_text)
        point = str(point or "").strip()
        if "/" not in point:
            return point
        return point.rsplit("/", 1)[0].strip()

    @staticmethod
    def _timing_detail_row_matches_instance(row: dict, instance_name: str) -> bool:
        expected = str(instance_name or "").strip()
        if not expected:
            return False
        point = str((row or {}).get("point", "")).strip()
        if not point:
            return False
        return STAParser._timing_detail_instance_name(point) == expected

    def _parse_timing_detail_row(self, line: str, line_idx: int, data_type: str, header_info):
        spans = (header_info or {}).get("spans", {})
        first_col_start = (header_info or {}).get("first_col_start")
        raw_line = self._strip_trailing_backslashes(line)

        row = {
            "data_type": str(data_type),
            "line_idx": int(line_idx),
            "point": "",
            "cell_type": "",
            "fanout": "",
            "cap": "",
            "mean": "",
            "sensit": "",
            "trans": "",
            "dtrans": "",
            "derate": "",
            "delta": "",
            "incr": "",
            "annotation_symbol": "",
            "path": "",
            "voltage": "",
            "location": "",
        }

        num_pattern = r"[-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?"
        present_columns = set(spans.keys())

        try:
            first_value_col = int(first_col_start)
        except (TypeError, ValueError):
            first_value_col = None

        ordered_columns = sorted(
            (
                int(span[0]),
                int(span[1]),
                str(col_name).lower(),
            )
            for col_name, span in spans.items()
            if isinstance(span, tuple) and len(span) == 2
        )

        def column_for_token(start: int, end: int):
            if not ordered_columns:
                return None
            center = (int(start) + int(end)) / 2.0
            for col_start, col_end, col_name in ordered_columns:
                if center >= col_start and (center < col_end or col_name == ordered_columns[-1][2]):
                    return col_name

            best_col = None
            best_overlap = 0
            for col_start, col_end, col_name in ordered_columns:
                overlap = min(int(end), col_end) - max(int(start), col_start)
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_col = col_name
            return best_col if best_overlap > 0 else None

        value_region_end = len(raw_line)
        if "location" in present_columns and first_value_col is not None:
            location_match = re.search(r"\([^()]*\)\s*$", raw_line)
            if (
                location_match
                and location_match.start() >= first_value_col
                and "," in location_match.group(0)
            ):
                row["location"] = location_match.group(0).strip()
                value_region_end = location_match.start()

        scan_text = raw_line[:value_region_end]
        min_token_start = max(0, (first_value_col or 0) - 8)
        number_token_pattern = (
            rf"(?<![A-Za-z0-9_./])({num_pattern})(?![A-Za-z0-9_./])"
        )
        value_start_positions = []

        for match in re.finditer(number_token_pattern, scan_text):
            if match.start() < min_token_start:
                continue
            column_name = column_for_token(match.start(), match.end())
            if not column_name or column_name not in present_columns:
                continue

            value = match.group(1).strip()
            if column_name == "path":
                edge_match = re.match(r"\s*([rRfF])(?=\s|$)", scan_text[match.end() :])
                if edge_match:
                    value = f"{value} {edge_match.group(1).lower()}"

            if not row.get(column_name):
                row[column_name] = value
                value_start_positions.append(match.start())

        annotation_match = re.search(r"[&＆]", scan_text[min_token_start:])
        if annotation_match:
            row["annotation_symbol"] = annotation_match.group(0)

        if row["location"]:
            value_start_positions.append(value_region_end)

        if value_start_positions:
            point_text = raw_line[: min(value_start_positions)].rstrip()
        else:
            point_text = raw_line.strip()
        row["point"], row["cell_type"] = self._split_point_and_cell_type(point_text)

        has_content = bool(row["point"]) or any(
            bool(str(row.get(key, "")).strip())
            for key in (
                "fanout",
                "cap",
                "mean",
                "sensit",
                "trans",
                "dtrans",
                "derate",
                "delta",
                "incr",
                "path",
                "voltage",
                "location",
            )
        )
        if not has_content:
            return None
        return row

    def _parse_timing_path_detail(self, timing_path_text: str, start_point_pin: str = ""):
        lines = str(timing_path_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if not lines:
            return []

        header_idx = -1
        for idx, raw_line in enumerate(lines):
            line = self._strip_trailing_backslashes(raw_line)
            if re.match(r"^\s*Point(\s|$)", str(line), flags=re.IGNORECASE):
                header_idx = idx
                break
        if header_idx < 0:
            return []

        header_line = self._strip_trailing_backslashes(lines[header_idx])
        header_info = self._resolve_timing_detail_header_spans(header_line)

        start_idx = header_idx + 1
        for idx in range(header_idx + 1, len(lines)):
            if self._is_separator_line(lines[idx]):
                start_idx = idx + 1
                break

        detail_rows = []
        current_type = "arrival"
        has_entered_required = False
        startpoint_instance = self._timing_detail_instance_name(start_point_pin)

        for line_idx in range(start_idx, len(lines)):
            raw_line = lines[line_idx]
            cleaned_line = self._strip_trailing_backslashes(raw_line)
            stripped = cleaned_line.strip()
            if not stripped:
                continue

            lowered = stripped.lower()
            if re.match(r"^\s*point(\s|$)", stripped, flags=re.IGNORECASE):
                continue

            if lowered.startswith("slack"):
                break
            if lowered.startswith("statistical adjustment"):
                break
            if lowered.startswith("data required time"):
                row = self._parse_timing_detail_row(
                    cleaned_line,
                    line_idx,
                    current_type,
                    header_info,
                )
                if row is not None:
                    detail_rows.append(row)
                has_entered_required = True
                continue

            if self._is_separator_line(cleaned_line):
                if has_entered_required:
                    break
                continue

            if lowered.startswith("data arrival time"):
                row = self._parse_timing_detail_row(
                    cleaned_line,
                    line_idx,
                    current_type,
                    header_info,
                )
                if row is not None:
                    detail_rows.append(row)
                current_type = "required"
                continue

            row = self._parse_timing_detail_row(
                cleaned_line,
                line_idx,
                current_type,
                header_info,
            )
            if row is not None:
                if (
                    current_type == "arrival"
                    and self._timing_detail_row_matches_instance(
                        row,
                        startpoint_instance,
                    )
                ):
                    current_type = "data_path"
                    row["data_type"] = current_type
                detail_rows.append(row)

            if current_type == "required":
                has_entered_required = True

        return detail_rows

    def get_slack_no_derate(self, raw_text: str, path_group: str):
        _ = path_group
        slack_no_derate, _, _ = self._parse_slack_fields(raw_text)
        return slack_no_derate

    def get_required_time(self, raw_text: str) -> float:
        """Return the Path-column value on the first data-required-time row."""
        header_info = self._path_header_info(raw_text)
        for line in raw_text.splitlines():
            if not line.strip().lower().startswith("data required time"):
                continue
            value = self._extract_path_value_from_point_line(line, header_info)
            return float(value) if value is not None else 0.0
        return 0.0

    def parse_path(self, raw_text, file_type: str = ""):
        """Extracts key metrics from a single path report block."""
        data = {
            "startpoint": "",
            "endpoint": "",
            "start_point_pin": "",
            "end_point_pin": "",
            "path_group": "",
            "slack": 0.0,
            "slack_no_derate": 0.0,
            "arrival_time": 0.0,
            "required_time": 0.0,
            "status": "MET",
            "launch_clock": "",
            "capture_clock": "",
            "launch_latency": 0.0,
            "capture_latency": 0.0,
            "data_latency": 0.0,
            "clock_skew": 0.0,
        }
        
        m_start = self.re_startpoint.search(raw_text)
        if m_start:
            data["startpoint"] = self._clean_value(m_start.group(1))

        m_end = self.re_endpoint.search(raw_text)
        if m_end:
            data["endpoint"] = self._clean_value(m_end.group(1))

        data["start_point_pin"] = self.get_start_point_pin(raw_text, data["startpoint"])
        data["end_point_pin"] = self.get_end_point_pin(raw_text, data["endpoint"])

        m_group = self.re_path_group.search(raw_text)
        if m_group:
            data["path_group"] = self._clean_value(m_group.group(1))

        data["launch_clock"] = self.get_launch_clock(raw_text, data["path_group"])
        data["capture_clock"] = self.get_capture_clock(raw_text, data["path_group"])
        
        data["launch_latency"] = self.get_launch_delay(raw_text, data["path_group"])
        data["capture_latency"] = self.get_capture_delay(raw_text, data["path_group"], file_type)
        data["data_latency"] = self.get_data_latency(raw_text, data["path_group"])
        data["clock_skew"] = float(data["capture_latency"]) - float(data["launch_latency"])
        data["slack_no_derate"] = self.get_slack_no_derate(raw_text, data["path_group"])

        parsed_slack_no_derate, parsed_slack, parsed_status = self._parse_slack_fields(raw_text)
        data["slack_no_derate"] = parsed_slack_no_derate
        data["slack"] = parsed_slack
        data["status"] = parsed_status
            
        m_arrival = self.re_data_arrival.search(raw_text)
        if m_arrival:
            data["arrival_time"] = float(m_arrival.group(1))
        
        data["required_time"] = self.get_required_time(raw_text)

        return data

    def run_process(self, per_timingPath: str, file_type: str, version_id: int, view_id: int, block_id: int):
        """
        針對抓出來的每一段完整 data_path 執行解析流程，回傳符合 DB timing_path 行格式的 dict。
        """
        sanitized_timing_path = self._sanitize_level4_timing_path(per_timingPath)
        # 1. 取得基礎擷取資料
        parsed_data = self.parse_path(sanitized_timing_path, file_type)
        timing_path_detail = self._parse_timing_path_detail(
            sanitized_timing_path,
            parsed_data.get("start_point_pin", ""),
        )
        critical_path_result = self._check_critical_path(
            sanitized_timing_path,
            parsed_data,
            timing_path_detail,
            file_type,
        )
        
        return {
            "version_id": version_id,
            "view_id": view_id,
            "block_id": block_id,
            "mode": file_type,
            "status": parsed_data.get("status", "MET"),
            "path_group": parsed_data.get("path_group", ""),
            "launch_clock": parsed_data.get("launch_clock", ""),
            "capture_clock": parsed_data.get("capture_clock", ""),
            "start_point": parsed_data.get("startpoint", ""),
            "end_point": parsed_data.get("endpoint", ""),
            "start_point_pin": parsed_data.get("start_point_pin", ""),
            "end_point_pin": parsed_data.get("end_point_pin", ""),
            "launch_latency": parsed_data.get("launch_latency", 0.0),
            "capture_latency": parsed_data.get("capture_latency", 0.0),
            "data_latency": parsed_data.get("data_latency", 0.0),
            "clock_skew": parsed_data.get("clock_skew", 0.0),
            "slack_no_derate": parsed_data.get("slack_no_derate", 0.0),
            "slack": parsed_data.get("slack", 0.0),
            "arrival_time": parsed_data.get("arrival_time", 0.0),
            "required_time": parsed_data.get("required_time", 0.0),
            "raw_timing_path": sanitized_timing_path,
            "timing_path_detail": timing_path_detail,
            "critical_path_finder": critical_path_result,
        }

    def parse_file(self, file_path, version_id: int, view_id: int, block_id_map: dict, db_manager, file_type_override: str = "", timing_path_limit=None):
        """Parses a file containing multiple path reports. Extract and insert to DB."""
        # 尋找結尾的 slack (VIOLATED / MET) 的正則表達式
        re_slack_line = re.compile(r"slack\s*\([^)]+\)\s*[-0-9.]+")
        # 先輕度預覽 startpoint 的正則，加速辨識屬於哪個 block
        re_quick_startpoint = re.compile(r"Startpoint:\s+([^\s]+)")
        
        if timing_path_limit == 0:
            return 0

        # 優先使用 Flow 傳入的 mode，若沒帶才 fallback 用檔名判斷
        file_type = str(file_type_override or "").strip().lower()
        if file_type not in ("setup", "hold"):
            file_name_lower = os.path.basename(file_path).lower()
            file_type = "unknown"
            if "setup" in file_name_lower:
                file_type = "setup"
            elif "hold" in file_name_lower:
                file_type = "hold"
            
        BATCH_SIZE = 5000
        executor = None
            
        try:
            limit = 1
            if isinstance(self.critical_path_config, dict):
                limit = self.critical_path_config.get("multi_parser_timing_path_limit", 1)

            if limit > 1:
                executor = concurrent.futures.ProcessPoolExecutor(
                    max_workers=limit,
                    initializer=_init_worker,
                    initargs=(self.block_mapping, self.critical_path_config)
                )

            # 準備以正確的方式開啟檔案
            open_func = open
            open_args = {'mode': 'r', 'encoding': 'utf-8', 'errors': 'ignore'}
            
            if file_path.endswith('.gz'):
                try:
                    # 先試圖 peek 一下是否為真的 gz
                    with gzip.open(file_path, 'rt', encoding='utf-8', errors='ignore') as f_test:
                        f_test.readline()
                    # 如果沒報錯，就把 open_func 換成 gzip
                    open_func = gzip.open
                    open_args['mode'] = 'rt'
                except gzip.BadGzipFile:
                    # 假 gz，維持用一般 open
                    pass
            
            # [記憶體優化] 使用產生器(Generator)即時串流讀取，不必把整包幾萬筆檔案先塞爆 RAM
            with open_func(file_path, **open_args) as f:
                current_chunk = []
                recording = False
                path_tasks = []
                path_count = 0
                
                for line in f:
                    if "Startpoint:" in line:
                        recording = True
                        current_chunk = [line]
                        continue
                        
                    if recording:
                        current_chunk.append(line)
                        if re_slack_line.search(line):
                            # 當找到 slack 結尾時，代表這一個 data_path 區塊收集完畢！
                            d_path_str = "".join(current_chunk)
                            
                            # 1. 快速抓出 startpoint 以判斷隸屬哪個 block
                            m = re_quick_startpoint.search(d_path_str)
                            startpoint = m.group(1).strip() if m else ""
                            b_name = self.get_block_name(startpoint)
                            block_id = block_id_map.get(b_name, block_id_map.get("top"))
                            
                            path_tasks.append((path_count, d_path_str, file_type, version_id, view_id, block_id))
                            path_count += 1
                            
                            if timing_path_limit is not None and path_count >= timing_path_limit:
                                recording = False
                                break
                            
                            if len(path_tasks) >= BATCH_SIZE:
                                if executor:
                                    results = list(executor.map(_parse_path_worker_task, path_tasks))
                                    results.sort(key=lambda x: x[0])
                                    path_batch = [item[1] for item in results]
                                else:
                                    path_batch = []
                                    for task in path_tasks:
                                        _, res = _parse_path_worker_task_sequential(task, self)
                                        path_batch.append(res)
                                
                                db_manager.insert_timing_paths_bulk(path_batch)
                                path_tasks = []
                            
                            # 立即清除這段緩衝區文字，釋放記憶體進入下一個迴圈！
                            current_chunk = []
                            recording = False
                
                if path_tasks:
                    if executor:
                        results = list(executor.map(_parse_path_worker_task, path_tasks))
                        results.sort(key=lambda x: x[0])
                        path_batch = [item[1] for item in results]
                    else:
                        path_batch = []
                        for task in path_tasks:
                            _, res = _parse_path_worker_task_sequential(task, self)
                            path_batch.append(res)
                    db_manager.insert_timing_paths_bulk(path_batch)
                            
        except Exception as e:
            logging.exception(f"[STAParser] 讀取/解析檔案失敗 {file_path}: {e}")
        finally:
            if executor:
                executor.shutdown()


_worker_parser = None

def _init_worker(block_mapping, critical_path_config):
    global _worker_parser
    _worker_parser = STAParser(block_mapping, critical_path_config)

def _parse_path_worker_task(task_tuple):
    path_index, d_path_str, file_type, version_id, view_id, block_id = task_tuple
    global _worker_parser
    if _worker_parser is None:
        _worker_parser = STAParser()
    res = _worker_parser.run_process(d_path_str, file_type, version_id, view_id, block_id)
    return path_index, res

def _parse_path_worker_task_sequential(task_tuple, parser_inst):
    path_index, d_path_str, file_type, version_id, view_id, block_id = task_tuple
    res = parser_inst.run_process(d_path_str, file_type, version_id, view_id, block_id)
    return path_index, res

if __name__ == "__main__":
    # Simple test logic
    sample_report = """
    Startpoint: reg_a/CP
    Endpoint: reg_b/D
    Path Group: clk
    slack (VIOLATED) -0.05
    data arrival time 1.2
    data required time 1.15
    """
    parser = STAParser()
    print(json.dumps(parser.parse_path(sample_report), indent=2))
