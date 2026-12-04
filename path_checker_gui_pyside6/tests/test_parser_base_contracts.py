import unittest
from pathlib import Path
from unittest.mock import patch

from sta_report_parser.main.parser_model.PrimeTime.DRVParser import DRVParser
from sta_report_parser.main.parser_model.PrimeTime.STAParser import STAParser
from sta_report_parser.main.parser_model.base import DRV_BaseParser, STA_BaseParser
from sta_report_parser.main.parser_model.models import TimingPathDetailResult
from sta_report_parser.main.parser_model.PrimeTime import PrimeTime_STAParser
from sta_report_parser.main.parser_model.tempus import Tempus_DRVParser, Tempus_STAParser
from sta_report_parser.main.db.DBManager import _required_timing_float


class IncompleteSTAParser(STA_BaseParser):
    def parse_file(self, file_path, *args, **kwargs):
        return None


class CompleteSTAParser(STA_BaseParser):
    report_type = "test"

    def __init__(self, values=None):
        self.values = values or {}

    def parse_file(self, file_path, *args, **kwargs):
        return None

    def _value(self, name, default=None):
        return self.values.get(name, default)

    def get_start_point(self, context):
        return self._value("start_point", "u_launch/CP")

    def get_end_point(self, context):
        return self._value("end_point", "u_capture/D")

    def get_start_point_pin(self, context, start_point):
        return self._value("start_point_pin", "u_launch/CP")

    def get_end_point_pin(self, context, end_point):
        return self._value("end_point_pin", "u_capture/D")

    def get_path_group(self, context):
        return self._value("path_group", "reg2reg")

    def get_launch_clock(self, context):
        return self._value("launch_clock", "clk")

    def get_capture_clock(self, context):
        return self._value("capture_clock", "clk")

    def get_launch_latency(self, context):
        return self._value("launch_latency", 0.2)

    def get_capture_latency(self, context):
        return self._value("capture_latency", 0.3)

    def get_data_latency(self, context):
        return self._value("data_latency", 0.4)

    def get_arrival_time(self, context):
        return self._value("arrival_time", 0.6)

    def get_required_time(self, context):
        return self._value("required_time", 0.7)

    def get_slack(self, context):
        return self._value("slack", 0.1)

    def get_slack_no_derate(self, context):
        return self._value("slack_no_derate", 0.11)

    def get_status(self, context):
        return self._value("status", "MET")

    def get_timing_path_detail(self, context, start_point_pin):
        return [TimingPathDetailResult(data_type="data", point=start_point_pin)]


class IncompleteDRVParser(DRV_BaseParser):
    def parse_file(self, file_path, *args, **kwargs):
        return None


class RecordingDBManager:
    def __init__(self):
        self.paths = []

    def insert_timing_paths_bulk(self, paths):
        self.paths.extend(paths)


class ParserBaseContractTest(unittest.TestCase):
    def test_primetime_slack_no_derate_uses_explicit_derate_summary(self):
        raw = """
        slack (VIOLATED) -2.2556 0.0185 -2.3111
        Derate Summary Report
        slack (with derating applied) (VIOLATED) -2.3111
        slack (with no derating) (VIOLATED) -2.2692
        """

        slack_no_derate, slack, status = STAParser()._parse_slack_fields(raw)

        self.assertEqual(slack_no_derate, -2.2692)
        self.assertEqual(slack, -2.3111)
        self.assertEqual(status, "VIOLATED")

    def test_primetime_slack_no_derate_keeps_legacy_fallback_without_summary(self):
        raw = "slack (MET) 0.1250 0.0100 0.0950"

        slack_no_derate, slack, status = STAParser()._parse_slack_fields(raw)

        self.assertEqual(slack_no_derate, 0.1250)
        self.assertEqual(slack, 0.0950)
        self.assertEqual(status, "MET")

    def test_primetime_slack_parser_is_the_only_slack_producer(self):
        raw = """
        Startpoint: ptest_scan_mode (input port)
        Endpoint: u_capture (recovery check against rising-edge clock clk_cptra)
        Path Group: in2reg
        slack (VIOLATED) -0.3180 0.0365 -0.4274
        slack (with no derating) (VIOLATED) -0.3722
        """

        context = PrimeTime_STAParser().build_context(raw, "setup")

        self.assertEqual(context.slack_fields["slack"], -0.4274)
        self.assertEqual(context.slack_fields["slack_no_derate"], -0.3722)
        self.assertEqual(context.slack_fields["status"], "VIOLATED")

    def test_primetime_missing_slack_returns_none_from_the_source_parser(self):
        slack_no_derate, slack, status = STAParser()._parse_slack_fields(
            "Startpoint: data_in (input port)"
        )

        self.assertIsNone(slack_no_derate)
        self.assertIsNone(slack)
        self.assertIsNone(status)

    def test_incomplete_sta_vendor_cannot_be_instantiated(self):
        with self.assertRaises(TypeError):
            IncompleteSTAParser()

    def test_sta_template_runs_getters_into_canonical_model(self):
        result = CompleteSTAParser().parse_path("sample", mode="setup")

        self.assertEqual(result.start_point, "u_launch/CP")
        self.assertAlmostEqual(result.clock_skew, 0.1)
        self.assertEqual(result.timing_path_detail[0].point, "u_launch/CP")
        self.assertEqual(result.validation_issues, [])

    def test_valid_zero_latency_depends_on_path_type(self):
        result = CompleteSTAParser(
            {
                "start_point": "data_in",
                "start_point_pin": "data_in",
                "end_point": "data_out",
                "end_point_pin": "data_out",
                "path_group": "in2out",
                "launch_latency": 0.0,
                "capture_latency": 0.0,
            }
        ).parse_path("sample")

        zero_issues = [issue for issue in result.validation_issues if issue.code == "unexpected_zero"]
        self.assertEqual(zero_issues, [])

    def test_missing_numeric_remains_none_and_creates_validation_issue(self):
        result = CompleteSTAParser({"data_latency": None}).parse_path("sample")

        self.assertIsNone(result.data_latency)
        self.assertIn(
            ("data_latency", "missing"),
            [(issue.field, issue.code) for issue in result.validation_issues],
        )

    def test_db_required_timing_float_rejects_missing_instead_of_storing_zero(self):
        with self.assertRaisesRegex(ValueError, "data_latency is missing"):
            _required_timing_float({"data_latency": None}, "data_latency")

        self.assertEqual(_required_timing_float({"data_latency": 0.0}, "data_latency"), 0.0)

    def test_primetime_missing_latency_is_none_instead_of_zero(self):
        raw = """
        Startpoint: u_launch (rising edge-triggered flip-flop clocked by clk)
        Endpoint: u_capture (rising edge-triggered flip-flop clocked by clk)
        Path Group: reg2reg
        Point    Mean    Sensit    Path
        data arrival time 0.5000 0.5000
        data required time 1.0000 1.0000
        slack (MET) 0.5000 0.5000
        """

        result = PrimeTime_STAParser().parse_path(raw, "setup")

        self.assertIsNone(result.launch_latency)
        self.assertEqual(result.capture_latency, 0.0)
        self.assertIsNone(result.data_latency)
        self.assertIsNone(result.clock_skew)
        missing = {(issue.field, issue.code) for issue in result.validation_issues}
        self.assertIn(("launch_latency", "missing"), missing)
        self.assertNotIn(("capture_latency", "missing"), missing)
        self.assertIn(("data_latency", "missing"), missing)
        self.assertIn(("clock_skew", "missing"), missing)

    def test_incomplete_drv_vendor_cannot_be_instantiated(self):
        with self.assertRaises(TypeError):
            IncompleteDRVParser()

    def test_legacy_primetime_parsers_still_instantiate(self):
        self.assertIsInstance(STAParser(), STAParser)
        self.assertIsInstance(DRVParser(), DRVParser)

    def test_tempus_setup_and_drv_are_concrete(self):
        self.assertIsInstance(Tempus_STAParser(), STA_BaseParser)
        self.assertIsInstance(Tempus_DRVParser(), DRV_BaseParser)

    def test_primetime_adapter_matches_legacy_path_result(self):
        raw = (
            Path(__file__).parent / "fixtures" / "primetime_reg2out_location.rpt"
        ).read_text()
        legacy = STAParser().parse_path(raw, "setup")
        result = PrimeTime_STAParser().parse_path(raw, "setup")

        mapping = {
            "start_point": "startpoint",
            "end_point": "endpoint",
            "start_point_pin": "start_point_pin",
            "end_point_pin": "end_point_pin",
            "path_group": "path_group",
            "launch_clock": "launch_clock",
            "capture_clock": "capture_clock",
            "launch_latency": "launch_latency",
            "capture_latency": "capture_latency",
            "data_latency": "data_latency",
            "clock_skew": "clock_skew",
            "slack_no_derate": "slack_no_derate",
            "slack": "slack",
            "arrival_time": "arrival_time",
            "required_time": "required_time",
            "status": "status",
        }
        for model_field, legacy_field in mapping.items():
            self.assertEqual(getattr(result, model_field), legacy[legacy_field], model_field)

        self.assertEqual(
            len(result.timing_path_detail),
            len(STAParser()._parse_timing_path_detail(raw, legacy["start_point_pin"])),
        )

        old_record = STAParser().run_process(raw, "setup", 1, 2, 3)
        parser = PrimeTime_STAParser()
        new_result = parser.parse_path(raw, "setup")
        new_record = parser.to_db_record(new_result, 1, 2, 3, "setup")
        self.assertEqual(new_record, old_record)

    def test_primetime_source_sections_are_parsed_once_per_path(self):
        raw = (
            Path(__file__).parent / "fixtures" / "primetime_reg2out_location.rpt"
        ).read_text()
        parser = PrimeTime_STAParser()

        with patch.object(
            parser.legacy,
            "_parse_timing_path_detail",
            wraps=parser.legacy._parse_timing_path_detail,
        ) as parse_rows, patch.object(
            parser.legacy,
            "_parse_slack_fields",
            wraps=parser.legacy._parse_slack_fields,
        ) as parse_slack, patch.object(
            parser.legacy,
            "parse_path",
            wraps=parser.legacy.parse_path,
        ) as legacy_parse_path:
            context = parser.build_context(raw, "setup")
            parser.get_launch_latency(context)
            parser.get_launch_latency(context)
            parser.get_data_latency(context)
            parser.get_capture_latency(context)
            parser.get_timing_path_detail(context, parser.get_start_point_pin(context, None))

        self.assertEqual(parse_rows.call_count, 1)
        self.assertEqual(parse_slack.call_count, 1)
        self.assertEqual(legacy_parse_path.call_count, 0)

    def test_primetime_full_file_pipeline_matches_legacy(self):
        report = Path(__file__).parent / "fixtures" / "primetime_reg2out_location.rpt"
        block_ids = {"top": 7}
        old_db = RecordingDBManager()
        new_db = RecordingDBManager()

        STAParser().parse_file(str(report), 1, 2, block_ids, old_db, "setup")
        PrimeTime_STAParser().parse_file(str(report), 1, 2, block_ids, new_db, "setup")

        self.assertEqual(len(new_db.paths), len(old_db.paths))
        for new_path, old_path in zip(new_db.paths, old_db.paths):
            # The new splitter intentionally retains the Derate Summary Report
            # after the ordinary slack row so slack_no_derate can be parsed.
            self.assertIn("Derate Summary Report", new_path["raw_timing_path"])
            new_comparable = {k: v for k, v in new_path.items() if k != "raw_timing_path"}
            old_comparable = {k: v for k, v in old_path.items() if k != "raw_timing_path"}
            self.assertEqual(new_comparable, old_comparable)

    def test_primetime_file_pipeline_keeps_derate_summary_with_path(self):
        report = Path(__file__).parent / "fixtures" / "primetime_derate_summary.rpt"
        db = RecordingDBManager()
        parser = PrimeTime_STAParser()

        def parse_split_path(raw, mode, version_id, view_id, block_id):
            slack_no_derate, slack, status = parser.legacy._parse_slack_fields(raw)
            return {
                "version_id": version_id,
                "view_id": view_id,
                "block_id": block_id,
                "mode": mode,
                "status": status,
                "path_group": "in2out",
                "start_point": "data_in",
                "end_point": "data_out",
                "launch_latency": 0.0,
                "capture_latency": 0.0,
                "data_latency": 0.1,
                "clock_skew": 0.0,
                "slack_no_derate": slack_no_derate,
                "slack": slack,
                "arrival_time": 0.1,
                "required_time": 0.0,
                "raw_timing_path": raw,
                "_validation_issues": [],
            }

        with patch.object(parser, "run_process", side_effect=parse_split_path):
            parser.parse_file(str(report), 1, 2, {"top": 7}, db, "setup")

        self.assertEqual(len(db.paths), 2)
        self.assertEqual(db.paths[0]["slack_no_derate"], -0.08)
        self.assertEqual(db.paths[0]["slack"], -0.10)
        self.assertEqual(db.paths[1]["slack_no_derate"], -0.18)
        self.assertEqual(db.paths[1]["slack"], -0.20)

    def test_primetime_file_skips_invalid_path_and_continues_with_locator_log(self):
        report = Path(__file__).parent / "fixtures" / "primetime_derate_summary.rpt"
        db = RecordingDBManager()
        parser = PrimeTime_STAParser()
        call_count = 0

        def parse_split_path(raw, mode, version_id, view_id, block_id):
            nonlocal call_count
            index = call_count
            call_count += 1
            return {
                "version_id": version_id, "view_id": view_id, "block_id": block_id,
                "mode": mode, "status": "VIOLATED", "path_group": "in2out",
                "start_point": f"launch_{index}", "end_point": f"capture_{index}",
                "launch_latency": 0.0, "capture_latency": 0.0,
                "data_latency": None if index == 0 else 0.1,
                "clock_skew": 0.0, "slack_no_derate": -0.08,
                "slack": -0.1, "arrival_time": 0.1, "required_time": 0.0,
                "raw_timing_path": raw,
                "_validation_issues": ([{
                    "field": "data_latency", "code": "missing",
                    "message": "required numeric value is missing", "severity": "error",
                }] if index == 0 else []),
            }

        with patch.object(parser, "run_process", side_effect=parse_split_path):
            with self.assertLogs(level="ERROR") as captured:
                parser.parse_file(str(report), 1, 2, {"top": 7}, db, "setup")

        self.assertEqual(len(db.paths), 1)
        self.assertEqual(db.paths[0]["start_point"], "launch_1")
        log = "\n".join(captured.output)
        self.assertIn(str(report), log)
        self.assertIn("path_number=1", log)
        self.assertIn("startpoint=launch_0", log)
        self.assertIn("endpoint=capture_0", log)
        self.assertIn("missing_fields=data_latency", log)

    def test_primetime_parallel_worker_uses_new_parser(self):
        report = Path(__file__).parent / "fixtures" / "primetime_reg2out_location.rpt"
        db = RecordingDBManager()
        parser = PrimeTime_STAParser(
            critical_path_config={"multi_parser_timing_path_limit": 2}
        )

        parser.parse_file(str(report), 1, 2, {"top": 7}, db, "setup")

        self.assertEqual(len(db.paths), 1)
        self.assertAlmostEqual(db.paths[0]["data_latency"], 0.6281)

    def test_primetime_endpoint_pin_comes_from_data_section(self):
        parser = PrimeTime_STAParser()
        context = parser.build_context("", "setup")
        context.arrival_section = [
            {"point": "u_capture/D", "cell_type": "DFF", "path": "2.0"}
        ]
        context.required_section = [
            {"point": "u_capture/CP", "cell_type": "DFF", "path": "1.0"}
        ]

        self.assertEqual(parser._endpoint_pin(context, "u_capture"), "u_capture/D")

    def test_primetime_required_time_uses_path_column(self):
        parser = PrimeTime_STAParser()
        context = parser.build_context("", "setup")
        context.timing_rows = [{
            "point": "data required time",
            "mean": "2.3946",
            "sensit": "0.0062",
            "path": "2.3760",
        }]

        self.assertAlmostEqual(parser.get_required_time(context), 2.3760)


if __name__ == "__main__":
    unittest.main()
