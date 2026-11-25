"""Tempus source extraction with the existing PrimeTime numerical rules."""
import re

from .primetime_finder import primetime_finder
try:
    from ..parser_model.tempus.timing_parser import parse_timing
except ImportError:
    from parser_model.tempus.timing_parser import parse_timing


class tempus_finder(primetime_finder):
    deferred = ("delta_trans",)

    def check_critical_path(self, mode, raw_timing_path, context=None, display_text=None):
        if mode not in ("setup", "hold"):
            raise ValueError("Tempus Finder mode must be setup or hold")
        text = display_text if display_text is not None else self.build_display_text(raw_timing_path)
        self.info = parse_timing(text, mode=mode)
        self._mode = mode
        context = dict(context or {})
        context.update(mode=mode, launch_clock=self.info["start_clock"],
                       capture_clock=self.info["end_clock"], slack=self.info["slack"])
        # Standalone Finder reruns also work without stored detail rows.
        context["timing_path_detail"] = [
            {**r, "cell_type": "in" if r["role"] == "port" else r["cell"],
             "dtrans": ""} for r in self.info["rows"]]
        result = super().check_critical_path(mode, raw_timing_path, context, text)
        deferred = list(self.deferred)
        if mode == "hold" and self._hold_period(context) is None:
            deferred.append("IO_delay")
        for check in deferred:
            result[check + "_flag"] = False
            result[check + "_target"] = []
            result["executed_checks"] = [name for name in result["executed_checks"] if name != check]
            result["skipped_checks"].append(check + " (Tempus source deferred)")
        deferred_actions = set(deferred)
        result["actions"] = [
            action for action in result["actions"]
            if action.get("id") not in deferred_actions
        ]
        return result

    def _normalize_timing_path_detail_rows(self, context):
        rows = super()._normalize_timing_path_detail_rows(context)
        roles = {row["line_idx"]: row["role"] for row in self.info["rows"]}
        for row in rows:
            row["role"] = roles.get(row["line_idx"])
        return rows

    @staticmethod
    def _is_net_detail_row(row):
        return row.get("role") == "input"

    @staticmethod
    def _is_cell_delay_row(row):
        return row.get("role") == "output"

    def check_wrong_rc_annotated_type(self, display_text, context=None):
        rows = self._normalize_timing_path_detail_rows(context)
        # Old Tempus formats do not contain an Arc Annotation column.  In that
        # case the RC source is unknown and must not be reported as a bad type.
        has_annotation_column = any(
            "annotation_symbol" in row.get("spans", {}) for row in self.info["rows"]
        )
        hits = []
        targets = []
        if not has_annotation_column:
            state = {
                "wrong_rc_annotated_type_hits": [],
                "wrong_rc_annotated_type_targets": [],
                "wrong_rc_annotated_type_reason": "missing_arc_annotation_column",
            }
            self._last_wrong_rc_annotated_type_state = state
            if isinstance(context, dict):
                context.update(state)
            return False

        for row in rows:
            if row.get("role") != "input":
                continue
            annotation = str(row.get("annotation_symbol", "")).strip()
            normalized = annotation.upper()
            # SPEF means extracted/back-annotated parasitic RC.  WLM and
            # LumpedRC are estimates/simplifications; SDF and DlyAssert are
            # delay annotations rather than an extracted interconnect RC
            # network.  A blank/'-' net arc likewise provides no proof of
            # extracted RC, so all non-SPEF net arcs are targets.
            if normalized == "SPEF":
                continue
            line_idx = int(row["line_idx"])
            hits.append({"line_idx": line_idx, "point": row.get("point", ""),
                         "annotation_symbol": annotation,
                         "rc_source_kind": "missing" if not annotation or annotation == "-"
                         else "non_extracted"})
            targets.append(self._build_column_value_target(
                display_text, line_idx, "annotation_symbol", annotation))
        state = {
            "wrong_rc_annotated_type_hits": hits,
            "wrong_rc_annotated_type_targets": targets,
            "wrong_rc_annotated_type_reason": "matched" if hits else "no_match",
        }
        self._last_wrong_rc_annotated_type_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(hits)

    def check_clock_network_ideal(self, display_text, context=None):
        clock_lines = {row["line_idx"] for row in
                       self.info["launch_clock_rows"] + self.info["capture_clock_rows"]}
        hits = []
        targets = []
        for row in self.info["rows"]:
            if row["line_idx"] not in clock_lines or row.get("role") != "input":
                continue
            flags = str(row.get("flags", "")).strip()
            if not re.search(r"(?<!\S)\(i\)(?!\S)", flags):
                continue
            hits.append({"line_idx": row["line_idx"], "point": row.get("point", ""),
                         "flags": flags, "net": row.get("net", "")})
            targets.append(self._build_column_value_target(
                display_text, row["line_idx"], "flags", flags))
        state = {"clock_network_ideal_hits": hits,
                 "clock_network_ideal_targets": targets,
                 "clock_network_ideal_reason": "matched" if hits else "no_match"}
        self._last_clock_network_ideal_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(hits)

    def _build_column_value_target(self, display_text, line_idx, column_name, preferred_value=""):
        row = next((row for row in self.info["rows"] if row["line_idx"] == line_idx), None)
        # Derived Incr has no printed column: highlight the original row.
        if row is None or column_name == "incr" or column_name not in row["spans"]:
            return {"line_idx": line_idx}
        start, end = row["spans"][column_name]
        return {"line_idx": line_idx, "start_idx": start, "end_idx": end,
                "text": display_text.splitlines()[line_idx][start:end]}

    def check_setup_at_same_cycle(self, display_text, context=None):
        return self.info["capture_time"] + self.info["period"] <= self.info["launch_time"]

    def build_setup_at_same_cycle_targets(self, display_text, context=None):
        return [{"line_idx": self.info[key]} for key in ("launch_line", "capture_line", "period_line")]

    def check_hold_at_different_cycle(self, display_text, context=None):
        return self.info["capture_time"] + self.info["period"] != self.info["launch_time"]

    def build_hold_at_different_cycle_targets(self, display_text, context=None):
        return [{"line_idx": self.info[key]} for key in ("launch_line", "capture_line", "period_line")]

    def build_different_clock_source_targets(self, display_text, context=None):
        return [{"line_idx": i} for i, line in enumerate(display_text.splitlines())
                if line.startswith(("Beginpoint:", "Endpoint:"))]

    def check_latest_common_point(self, display_text, context=None):
        self.common_targets = []
        for launch, capture in zip(self.info["launch_clock_rows"], self.info["capture_clock_rows"]):
            if launch["point"] != capture["point"]:
                break
            self.common_targets = [{"line_idx": launch["line_idx"]}, {"line_idx": capture["line_idx"]}]
        return bool(self.common_targets)

    def build_latest_common_point_targets(self, display_text, context=None):
        return self.common_targets

    def check_large_library_setup_value(self, display_text, context=None):
        """Check Tempus' explicit NSigma Setup constraint against its library threshold."""
        value = self.info.get("library_setup")
        line_idx = self.info.get("library_setup_line")
        span = self.info.get("library_setup_span")
        state = {
            "large_library_setup_value_targets": [],
            "large_library_setup_value_hits": [],
            "large_library_setup_value_reason": "",
            "large_library_setup_value_mode": self._mode,
            "large_library_setup_value_threshold_config": {},
        }
        if value is None or line_idx is None or self._mode != "setup":
            state["large_library_setup_value_reason"] = "missing_data"
        else:
            library_cfg = self._resolve_library_threshold_config(context)
            state["large_library_setup_value_threshold_config"] = library_cfg
            endpoint = self.info.get("end", "")
            library_type, threshold, matched_pattern = self._resolve_point_library_threshold(
                endpoint, library_cfg
            )
            if abs(float(value)) > float(threshold):
                target = {"line_idx": int(line_idx)}
                if span is not None:
                    target.update(start_idx=int(span[0]), end_idx=int(span[1]))
                state["large_library_setup_value_targets"] = [target]
                state["large_library_setup_value_hits"] = [{
                    "line_idx": int(line_idx),
                    "point": endpoint,
                    "setup": float(value),
                    "threshold": float(threshold),
                    "library_type": library_type,
                    "matched_pattern": matched_pattern,
                }]
                state["large_library_setup_value_reason"] = "matched"
            else:
                state["large_library_setup_value_reason"] = "no_match"
        self._last_large_library_setup_value_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(state["large_library_setup_value_targets"])

    def check_large_library_hold_value(self, display_text, context=None):
        """Check Tempus' explicit NSigma Hold/Removal constraint."""
        value = self.info.get("library_hold")
        line_idx = self.info.get("library_hold_line")
        span = self.info.get("library_hold_span")
        state = {
            "large_library_hold_value_targets": [],
            "large_library_hold_value_hits": [],
            "large_library_hold_value_reason": "",
            "large_library_hold_value_mode": self._mode,
            "large_library_hold_value_threshold_config": {},
        }
        if value is None or line_idx is None or self._mode != "hold":
            state["large_library_hold_value_reason"] = "missing_data"
        else:
            library_cfg = self._resolve_library_threshold_config(context)
            state["large_library_hold_value_threshold_config"] = library_cfg
            endpoint = self.info.get("end", "")
            library_type, threshold, matched_pattern = self._resolve_point_library_threshold(
                endpoint, library_cfg
            )
            if abs(float(value)) > float(threshold):
                target = {"line_idx": int(line_idx)}
                if span is not None:
                    target.update(start_idx=int(span[0]), end_idx=int(span[1]))
                state["large_library_hold_value_targets"] = [target]
                state["large_library_hold_value_hits"] = [{
                    "line_idx": int(line_idx),
                    "point": endpoint,
                    "hold": float(value),
                    "threshold": float(threshold),
                    "library_type": library_type,
                    "matched_pattern": matched_pattern,
                }]
                state["large_library_hold_value_reason"] = "matched"
            else:
                state["large_library_hold_value_reason"] = "no_match"
        self._last_large_library_hold_value_state = state
        if isinstance(context, dict):
            context.update(state)
        return bool(state["large_library_hold_value_targets"])

    def check_helf_cycle_path(self, display_text, context=None):
        return self.info["launch_edge"] != self.info["capture_edge"]

    def build_helf_cycle_path_targets(self, display_text, context=None):
        return [{"line_idx": self.info[key]} for key in ("launch_line", "capture_line")]

    def check_large_uncertainty(self, display_text, context=None):
        if getattr(self, "_mode", "") == "hold":
            process_number = int((context or {}).get("process_number", 0))
            threshold = 0.003 if process_number <= 12 else 0.005
            return abs(self.info["uncertainty"]) > threshold
        return abs(self.info["uncertainty"]) > self.info["period"] * 0.1

    def build_large_uncertainty_targets(self, display_text, context=None):
        return [{"line_idx": self.info[key]} for key in ("uncertainty_line", "period_line")]

    def check_IO_delay(self, display_text, context=None):
        delays = self.info["io_delays"]
        if len(delays) > 2:
            raise ValueError("Tempus: ambiguous external delay rows")
        period = self.info["period"]
        if getattr(self, "_mode", "") == "hold":
            period = self._hold_period(context)
        if period is None or period <= 0:
            return False
        return bool(delays) and sum(abs(value) for _, value in delays) > period * (0.7 if len(delays) == 2 else 0.5)

    def _hold_period(self, context=None):
        clock_info = (context or {}).get("clock_info") or {}
        capture = clock_info.get(self.info.get("end_clock")) or {}
        try:
            period = float(capture.get("period"))
        except (TypeError, ValueError):
            return None
        return period if period > 0 else None

    def build_IO_delay_targets(self, display_text, context=None):
        return [{"line_idx": i} for i, _ in self.info["io_delays"]]

    def check_delta_trans(self, display_text, context=None):
        return False
