import concurrent.futures
import gzip
import logging
import os
import re
from typing import List, Optional

from ..PrimeTime.STAParser import STAParser as LegacyPrimeTimeSTAParser
from ..base.STA_BaseParser import STA_BaseParser, STAParseContext
from ..models.STAPathResult import STAPathResult
from ..models.TimingPathDetailResult import TimingPathDetailResult


class PrimeTime_STAParser(STA_BaseParser):
    """PrimeTime adapter for the canonical STA parser contract.

    The established parser remains the report-text implementation during the
    migration.  This class converts its output to the shared result model so
    callers can verify the new contract before the file pipeline is switched.
    """

    report_type = "primetime"

    def __init__(self, block_mapping=None, critical_path_config=None):
        self.legacy = LegacyPrimeTimeSTAParser(block_mapping, critical_path_config)

    def build_context(self, raw_text: str, mode: str) -> STAParseContext:
        context = super().build_context(raw_text, mode)
        parsed = self._parse_header_fields(context.raw_text)
        context.path_group = parsed["path_group"]

        # The Point table and slack line are each parsed once per path. All
        # getters below read this cached structure and never rescan raw_text.
        context.timing_rows = self.legacy._parse_timing_path_detail(
            context.raw_text, f"{self._instance(parsed['startpoint'])}/__boundary__"
        )
        slack_no_derate, slack, status = self.legacy._parse_slack_fields(context.raw_text)
        context.slack_fields = {
            "slack_no_derate": slack_no_derate,
            "slack": slack,
            "status": status,
        }
        context.arrival_section = [
            row for row in context.timing_rows if row.get("data_type") in ("arrival", "data_path")
        ]
        context.required_section = [
            row for row in context.timing_rows if row.get("data_type") == "required"
        ]
        parsed["start_point_pin"] = self._startpoint_pin(context, parsed["startpoint"])
        parsed["end_point_pin"] = self._endpoint_pin(context, parsed["endpoint"])
        context.vendor_data["parsed"] = parsed
        return context

    def _parse_header_fields(self, raw_text):
        def match_value(pattern):
            match = pattern.search(raw_text)
            return self.legacy._clean_value(match.group(1)) if match else ""

        startpoint = match_value(self.legacy.re_startpoint)
        endpoint = match_value(self.legacy.re_endpoint)
        path_group = match_value(self.legacy.re_path_group)
        return {
            "startpoint": startpoint,
            "endpoint": endpoint,
            "path_group": path_group,
            "launch_clock": self.legacy.get_launch_clock(raw_text, path_group),
            "capture_clock": self.legacy.get_capture_clock(raw_text, path_group),
            "arrival_time": self._matched_float(self.legacy.re_data_arrival, raw_text),
        }

    @staticmethod
    def _matched_float(pattern, raw_text):
        match = pattern.search(raw_text)
        return float(match.group(1)) if match else None

    @staticmethod
    def _instance(value):
        return str(value or "").split(" (", 1)[0].strip()

    @staticmethod
    def _path_value(row):
        token = str((row or {}).get("path", "")).split()
        try:
            return float(token[0]) if token else None
        except ValueError:
            return None

    def _instance_rows(self, rows, instance):
        expected = self._instance(instance)
        matched = []
        for row in rows:
            if str(row.get("cell_type", "")).lower() == "net":
                continue
            point = str(row.get("point", "")).strip()
            if point == expected:
                matched.append(row)
                continue
            # For a header naming a cell instance, accept its direct pins.
            # The slash boundary prevents checkpin1 from matching checkpin10.
            if point.startswith(expected + "/") and "/" not in point[len(expected) + 1:]:
                matched.append(row)
        return matched

    def _startpoint_pin(self, context, startpoint):
        rows = self._instance_rows(context.arrival_section, startpoint)
        return rows[-1]["point"] if rows else self._instance(startpoint)

    def _endpoint_pin(self, context, endpoint):
        # end_point_pin is the data-path destination (normally D), not the
        # capture-clock pin printed later in the required section.
        rows = self._instance_rows(context.arrival_section, endpoint)
        return rows[0]["point"] if rows else self._instance(endpoint)

    def _parsed(self, context: STAParseContext):
        return context.vendor_data["parsed"]

    def get_start_point(self, context):
        return self._parsed(context).get("startpoint")

    def get_end_point(self, context):
        return self._parsed(context).get("endpoint")

    def get_start_point_pin(self, context, start_point):
        return self._parsed(context)["start_point_pin"]

    def get_end_point_pin(self, context, end_point):
        return self._parsed(context)["end_point_pin"]

    def get_path_group(self, context):
        return self._parsed(context).get("path_group")

    def get_launch_clock(self, context):
        return self._parsed(context).get("launch_clock")

    def get_capture_clock(self, context):
        return self._parsed(context).get("capture_clock")

    @staticmethod
    def _clock_start_row(rows):
        """Prefer the first input port; retain the first pin in the same pass.

        Select rows independently of numeric validity: a missing value on the
        chosen row must not silently move the clock boundary to a later pin.
        """
        first_pin = None
        for row in rows:
            point = str(row.get("point", "")).strip()
            cell_type = str(row.get("cell_type", "")).strip().lower()
            if point.lower().startswith(("clock ", "data ", "input external delay",
                                         "output external delay", "library ")):
                continue
            if cell_type == "in":
                return row
            if first_pin is None and cell_type and cell_type not in ("net", "out"):
                instance, separator, pin = point.rpartition("/")
                if separator and instance and pin and not any(c.isspace() for c in point):
                    first_pin = row
        return first_pin

    def get_launch_latency(self, context):
        group = str(context.path_group or "").strip().lower()
        startpoint = self._parsed(context)["startpoint"]
        if group in ("in2reg", "in2out"):
            return 0.0

        root = self._path_value(self._clock_start_row(context.arrival_section))
        rows = self._instance_rows(context.arrival_section, startpoint)
        boundary = self._path_value(rows[0]) if rows else None
        if root is None or boundary is None:
            logging.warning("get_launch_latency: missing launch boundary Path")
            return None
        return boundary - root

    def get_capture_latency(self, context):
        # Same network-latency definition for every group. Register endpoints
        # use their first capture pin; output endpoints use the reference clock
        # terminal, which need not have the data endpoint's name.
        clock_rows = []
        for row in context.required_section:
            point = str(row.get("point", "")).lower()
            if point.startswith(("clock reconvergence", "clock uncertainty",
                                 "output external delay", "library ",
                                 "data required time")):
                break
            clock_rows.append(row)
        root_row = self._clock_start_row(clock_rows)
        group = str(context.path_group or "").strip().lower()
        rows = self._instance_rows(clock_rows, self._parsed(context)["endpoint"])
        if group in ("reg2out", "in2out"):
            terminals = [r for r in clock_rows
                         if str(r.get("cell_type", "")).strip().lower() == "out"]
            boundary_row = terminals[-1] if terminals else None
        else:
            boundary_row = rows[0] if rows else None
        if root_row is not None or boundary_row is not None:
            root = self._path_value(root_row)
            boundary = self._path_value(boundary_row)
            if root is None or boundary is None:
                logging.warning("get_capture_latency: missing capture boundary Path")
                return None
            return boundary - root

        # Compact reports explicitly state network delay. Prefer its increment;
        # if only Path is available, subtract its source/edge baseline.
        network = next((r for r in clock_rows if str(r.get("point", "")).lower()
                        .startswith("clock network delay")), None)
        if network is not None:
            if str(network.get("incr", "")).strip():
                value = self._path_value({"path": network["incr"]})
            else:
                baseline = next((r for r in clock_rows
                                 if self.legacy._is_source_latency_row(r)), None)
                if baseline is None:
                    baseline = next((r for r in clock_rows
                                     if str(r.get("point", "")).lower().startswith("clock ")
                                     and str(r.get("cell_type", "")).lower()
                                     in ("rise edge", "fall edge")), None)
                end = self._path_value(network)
                start = self._path_value(baseline)
                value = end - start if end is not None and start is not None else None
            if value is None:
                logging.warning("get_capture_latency: missing network delay value")
            return value
        # User-selected policy: no reported capture path/network delay is zero.
        # A partial or malformed reported path above remains a missing value.
        return 0.0

    def get_data_latency(self, context):
        rows = self._instance_rows(context.arrival_section, self._parsed(context)["startpoint"])
        start = self._path_value(rows[-1]) if rows else None
        arrival_row = next(
            (row for row in context.timing_rows
             if str(row.get("point", "")).lower().startswith("data arrival time")),
            None,
        )
        end = self._path_value(arrival_row)
        if start is None or end is None:
            logging.warning("get_data_latency: missing data boundary Path")
            return None
        return end - start

    def get_arrival_time(self, context):
        return self._parsed(context)["arrival_time"]

    def get_required_time(self, context):
        row = next(
            (row for row in context.timing_rows
             if str(row.get("point", "")).lower().startswith("data required time")),
            None,
        )
        return self._path_value(row)

    def get_slack(self, context):
        return context.slack_fields["slack"]

    def get_slack_no_derate(self, context):
        return context.slack_fields["slack_no_derate"]

    def get_status(self, context):
        return context.slack_fields["status"]

    def get_timing_path_detail(
        self,
        context: STAParseContext,
        start_point_pin: Optional[str],
    ) -> List[TimingPathDetailResult]:
        return [TimingPathDetailResult(**row) for row in context.timing_rows]

    def parse_file(self, file_path, *args, **kwargs):
        return self._parse_file(file_path, *args, **kwargs)

    def get_block_name(self, startpoint):
        return self.legacy.get_block_name(startpoint)

    def run_process(self, raw_text, mode, version_id, view_id, block_id):
        sanitized = self.legacy._sanitize_level4_timing_path(raw_text)
        result = self.parse_path(sanitized, mode)
        record = self.to_db_record(result, version_id, view_id, block_id, mode)
        record["_validation_issues"] = [
            {
                "field": issue.field,
                "code": issue.code,
                "message": issue.message,
                "severity": issue.severity,
            }
            for issue in result.validation_issues
        ]
        return record

    def _parse_file(
        self,
        file_path,
        version_id,
        view_id,
        block_id_map,
        db_manager,
        file_type_override="",
        timing_path_limit=None,
    ):
        """Stream a PrimeTime report and write canonical path records in batches."""
        quick_startpoint = re.compile(r"Startpoint:\s+([^\s]+)")
        mode = str(file_type_override or "").strip().lower()
        if mode not in ("setup", "hold"):
            filename = os.path.basename(file_path).lower()
            mode = "setup" if "setup" in filename else "hold" if "hold" in filename else "unknown"

        if timing_path_limit == 0:
            return 0

        batch_size = 5000
        executor = None
        try:
            worker_count = int(self.legacy.critical_path_config.get("multi_parser_timing_path_limit", 1))
            if worker_count > 1:
                executor = concurrent.futures.ProcessPoolExecutor(
                    max_workers=worker_count,
                    initializer=_init_worker,
                    initargs=(self.legacy.block_mapping, self.legacy.critical_path_config),
                )

            open_func = open
            open_args = {"mode": "r", "encoding": "utf-8", "errors": "ignore"}
            if str(file_path).endswith(".gz"):
                try:
                    with gzip.open(file_path, "rt", encoding="utf-8", errors="ignore") as test_file:
                        test_file.readline()
                    open_func = gzip.open
                    open_args["mode"] = "rt"
                except gzip.BadGzipFile:
                    pass

            tasks = []
            path_count = 0
            recording = False
            current_chunk = []

            def queue_current_path():
                nonlocal tasks, path_count, current_chunk, recording
                if not recording or not current_chunk:
                    return False
                path_text = "".join(current_chunk)
                match = quick_startpoint.search(path_text)
                startpoint = match.group(1).strip() if match else ""
                block_name = self.get_block_name(startpoint)
                block_id = block_id_map.get(block_name, block_id_map.get("top"))
                tasks.append((path_count, path_text, mode, version_id, view_id, block_id))
                path_count += 1
                current_chunk = []
                recording = False

                reached_limit = (
                    timing_path_limit is not None
                    and path_count >= timing_path_limit
                )
                if len(tasks) >= batch_size or reached_limit:
                    self._write_task_batch(tasks, executor, db_manager, file_path)
                    tasks = []
                return reached_limit

            with open_func(file_path, **open_args) as report_file:
                for line in report_file:
                    if "Startpoint:" in line:
                        if queue_current_path():
                            break
                        recording = True
                        current_chunk = [line]
                        continue
                    if not recording:
                        continue
                    current_chunk.append(line)

                if recording:
                    queue_current_path()

            if tasks:
                self._write_task_batch(tasks, executor, db_manager, file_path)
        except Exception as exc:
            logging.exception("[PrimeTime_STAParser] 讀取/解析檔案失敗 %s: %s", file_path, exc)
        finally:
            if executor:
                executor.shutdown()

    def _write_task_batch(self, tasks, executor, db_manager, source_file=""):
        if executor:
            indexed_results = list(executor.map(_parse_path_worker_task, tasks))
        else:
            indexed_results = [_parse_path_worker_task_sequential(task, self) for task in tasks]
        indexed_results.sort(key=lambda item: item[0])
        valid_records = []
        skipped_records = []
        blocking_codes = {"missing", "non_finite"}
        required_numeric_fields = {
            "launch_latency", "capture_latency", "data_latency", "clock_skew",
            "slack_no_derate", "slack", "arrival_time", "required_time",
        }
        for path_index, record in indexed_results:
            issues = record.pop("_validation_issues", [])
            blocking = [
                issue for issue in issues
                if issue.get("field") in required_numeric_fields
                and issue.get("code") in blocking_codes
            ]
            if blocking:
                missing_fields = ", ".join(
                    sorted({str(issue.get("field")) for issue in blocking})
                )
                logging.error(
                    "[STA_PATH_SKIPPED] file=%s path_number=%s mode=%s "
                    "path_group=%s startpoint=%s endpoint=%s missing_fields=%s",
                    source_file,
                    path_index + 1,
                    record.get("mode", ""),
                    record.get("path_group", ""),
                    record.get("start_point", ""),
                    record.get("end_point", ""),
                    missing_fields,
                )
                skipped_records.append({
                    "version_id": record.get("version_id"),
                    "view_id": record.get("view_id"),
                    "block_id": record.get("block_id"),
                    "mode": record.get("mode", ""),
                    "source_file": source_file,
                    "path_number": path_index + 1,
                    "path_group": record.get("path_group", ""),
                    "start_point": record.get("start_point", ""),
                    "end_point": record.get("end_point", ""),
                    "raw_timing_path": record.get("raw_timing_path", ""),
                })
                continue
            valid_records.append(record)

        if valid_records:
            db_manager.insert_timing_paths_bulk(valid_records)
        if skipped_records:
            db_manager.insert_skip_errors_bulk(skipped_records)

    def to_db_record(
        self,
        result: STAPathResult,
        version_id: int,
        view_id: int,
        block_id: int,
        mode: str,
    ):
        record = result.to_record()
        record.update(
            version_id=version_id,
            view_id=view_id,
            block_id=block_id,
            mode=mode,
        )
        record["critical_path_finder"] = self.legacy._check_critical_path(
            result.raw_timing_path,
            {
                "startpoint": result.start_point,
                "endpoint": result.end_point,
                **{key: value for key, value in record.items() if key != "timing_path_detail"},
            },
            [detail.to_record() for detail in result.timing_path_detail],
            mode,
        )
        return record


_worker_parser = None


def _init_worker(block_mapping, critical_path_config):
    global _worker_parser
    _worker_parser = PrimeTime_STAParser(block_mapping, critical_path_config)


def _parse_path_worker_task(task):
    global _worker_parser
    if _worker_parser is None:
        _worker_parser = PrimeTime_STAParser()
    index, raw_text, mode, version_id, view_id, block_id = task
    return index, _worker_parser.run_process(raw_text, mode, version_id, view_id, block_id)


def _parse_path_worker_task_sequential(task, parser):
    index, raw_text, mode, version_id, view_id, block_id = task
    return index, parser.run_process(raw_text, mode, version_id, view_id, block_id)
