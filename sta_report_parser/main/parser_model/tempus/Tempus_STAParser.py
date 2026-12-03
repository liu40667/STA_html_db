import gzip
import re
from pathlib import Path

from ..base.STA_BaseParser import STA_BaseParser
from ..base.validation import validate_sta_result
from ..models.TimingPathDetailResult import TimingPathDetailResult
from .timing_parser import parse_timing, REPORT_SOURCE, REPORT_VIEW
from .clock_parser import clock_info_for_timing_report
try:
    from ...critical_path_finder.critical_path_finder import critical_path_finder
except ImportError:
    from critical_path_finder.critical_path_finder import critical_path_finder


class Tempus_STAParser(STA_BaseParser):
    """Streaming Setup parser for Tempus full-clock SOCV timing reports."""

    report_type = "tempus"

    def __init__(self, block_mapping=None, critical_path_config=None):
        self.block_mapping = block_mapping or {}
        self.critical_path_config = critical_path_config or {}
        self.clock_info = {}

    def build_context(self, raw_text, mode):
        context = super().build_context(raw_text, mode)
        if mode not in ("setup", "hold"):
            raise ValueError("Tempus STA mode must be setup or hold")
        context.vendor_data = parse_timing(context.raw_text, mode=mode)
        return context

    def get_start_point(self, context):
        value = context.vendor_data["start"]
        return value if context.vendor_data["input_start"] else value.rsplit("/", 1)[0]

    def get_end_point(self, context):
        value = context.vendor_data["end"]
        return value if context.vendor_data["output_end"] else value.rsplit("/", 1)[0]

    def get_start_point_pin(self, context, start_point):
        return context.vendor_data["start"]

    def get_end_point_pin(self, context, end_point):
        return context.vendor_data["end"]

    def get_path_group(self, context):
        return context.vendor_data["group"]

    def get_launch_clock(self, context):
        return context.vendor_data["start_clock"]

    def get_capture_clock(self, context):
        return context.vendor_data["end_clock"]

    def get_launch_latency(self, context):
        return context.vendor_data["launch_latency"]

    def get_capture_latency(self, context):
        return context.vendor_data["capture_latency"]

    def get_data_latency(self, context):
        return context.vendor_data["data_latency"]

    def get_arrival_time(self, context):
        return context.vendor_data["arrival"]

    def get_required_time(self, context):
        return context.vendor_data["required"]

    def get_slack(self, context):
        return context.vendor_data["slack"]

    def get_slack_no_derate(self, context):
        return None

    def get_status(self, context):
        return context.vendor_data["status"]

    def get_timing_path_detail(self, context, start_point_pin):
        values = []
        for row in context.vendor_data["rows"]:
            detail = {key: row[key] for key in (
                "data_type", "line_idx", "point", "net", "fanout", "cap", "mean", "sensit",
                "trans", "derate", "delta", "incr", "annotation_symbol", "flags",
                "path", "voltage", "location")}
            detail.update(cell_type="in" if row["role"] == "port" else row["cell"],
                          dtrans="")
            values.append(TimingPathDetailResult(**detail))
        return values

    def parse_path(self, raw_text, mode="setup"):
        text = critical_path_finder.build_display_text(raw_text)
        result = super().parse_path(text, mode)
        input_start = result.timing_path_detail[0].point == result.start_point_pin
        output_end = result.end_point == result.end_point_pin
        kind = ("in" if input_start else "reg") + "2" + ("out" if output_end else "reg")
        result.validation_issues = validate_sta_result(result, allow_missing_no_derate=True, path_kind=kind)
        return result

    @staticmethod
    def iter_paths(file_path):
        opener = gzip.open if str(file_path).endswith(".gz") else open
        with opener(file_path, "rt", encoding="utf-8") as stream:
            chunk = []
            for line in stream:
                if re.match(r"^Path\s+\d+:", line):
                    if chunk:
                        yield "".join(chunk)
                    chunk = [line]
                elif chunk:
                    chunk.append(line)
            if chunk:
                yield "".join(chunk)

    def get_block_name(self, startpoint):
        for name, keywords in self.block_mapping.items():
            if any(keyword in startpoint for keyword in keywords):
                return name
        return "top"

    def to_db_record(self, result, version_id, view_id, block_id, mode):
        try:
            from ...critical_path_finder.tempus_finder import tempus_finder
        except ImportError:
            from critical_path_finder.tempus_finder import tempus_finder
        record = result.to_record()
        record.update(version_id=version_id, view_id=view_id, block_id=block_id, mode=mode,
                      report_type=self.report_type)
        context = {**record, "critical_path_config": self.critical_path_config,
                   "process_number": self.critical_path_config.get("process_number", 0),
                   "clock_info": self.clock_info}
        record["critical_path_finder"] = tempus_finder().check_critical_path(mode, result.raw_timing_path, context=context)
        return record

    def run_process(self, raw_text, mode, version_id, view_id, block_id):
        result = self.parse_path(raw_text, mode)
        blocking = [issue for issue in result.validation_issues if issue.code in ("missing", "non_finite", "unknown")]
        if blocking:
            raise ValueError("Tempus: " + "; ".join(f"{issue.field}: {issue.message}" for issue in blocking))
        return self.to_db_record(result, version_id, view_id, block_id, mode)

    def parse_file(self, file_path, version_id, view_id, block_id_map, db_manager,
                   file_type_override="", timing_path_limit=None):
        mode = file_type_override or ("setup" if "setup" in Path(file_path).name.lower() else "unknown")
        if mode not in ("setup", "hold"):
            raise ValueError("Tempus report filename/config must identify setup or hold")
        if timing_path_limit == 0:
            return 0
        self.clock_info = clock_info_for_timing_report(file_path) if mode == "hold" else {}
        batch = []
        count = 0
        for path_number, raw in enumerate(self.iter_paths(file_path), 1):
            source_token = REPORT_SOURCE.set(str(file_path))
            view_token = REPORT_VIEW.set(str(view_id))
            try:
                start = re.search(r"^Beginpoint:\s+(\S+)", raw, re.M)
                block = self.get_block_name(start[1] if start else "")
                batch.append(self.run_process(raw, mode, version_id, view_id,
                                              block_id_map.get(block, block_id_map.get("top"))))
            except Exception as exc:
                start_match = re.search(r"^Beginpoint:\s+(\S+)", raw, re.M)
                end_match = re.search(r"^Endpoint:\s+(\S+)", raw, re.M)
                try:
                    parsed = self.parse_path(critical_path_finder.build_display_text(raw), mode)
                    path_group = parsed.path_group or ""
                    missing_fields = "; ".join(
                        f"{issue.field}: {issue.message}" for issue in parsed.validation_issues
                    )
                except Exception:
                    path_group = ""
                    missing_fields = str(exc)
                db_manager.insert_skip_errors_bulk([{
                    "version_id": version_id, "view_id": view_id,
                    "block_id": block_id_map.get(block, block_id_map.get("top")),
                    "mode": mode, "source_file": str(file_path),
                    "path_number": path_number, "path_group": path_group,
                    "start_point": start_match.group(1) if start_match else "",
                    "end_point": end_match.group(1) if end_match else "",
                    "raw_timing_path": raw,
                }])
                logging.error("[STA_PATH_SKIPPED] file=%s path_number=%s mode=%s %s",
                              file_path, path_number, mode, exc)
                continue
            finally:
                REPORT_SOURCE.reset(source_token)
                REPORT_VIEW.reset(view_token)
            count += 1
            if len(batch) >= 100:
                db_manager.insert_timing_paths_bulk(batch)
                batch = []
            if timing_path_limit is not None and count >= timing_path_limit:
                break
        if batch:
            db_manager.insert_timing_paths_bulk(batch)
        if not count:
            raise ValueError(f"{file_path}: no Tempus timing paths found")
        return count
