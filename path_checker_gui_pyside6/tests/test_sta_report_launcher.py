from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from sta_report_parser.main.main_launcher import STAReportLauncher


def write_minimal_init(path: Path, extra_basic_info: str = "") -> None:
    path.write_text(
        "\n".join(
            [
                "[basic_info]",
                "report_type = primetime",
                "output_dir = ../output/output_html",
                "db_output_path = ../output/output_db/report.db",
                'parser_path = ["/tmp/sta"]',
                'block_list = {"top": ["top"]}',
                'version_name = ["v1"]',
                'sta_file = {"setup": ["setup.rpt"], "hold": ["hold.rpt"]}',
                "drv_file = {}",
                extra_basic_info,
            ]
        ),
        encoding="utf-8",
    )


class TestSTAReportLauncherConfig(unittest.TestCase):
    def test_generate_html_defaults_to_false(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "init.ini"
            write_minimal_init(init_path)

            config = STAReportLauncher.load_init_config(str(init_path))

        self.assertFalse(config["generate_html"])

    def test_generate_html_can_be_enabled_explicitly(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "init.ini"
            write_minimal_init(init_path, extra_basic_info="generate_html = true")

            config = STAReportLauncher.load_init_config(str(init_path))

        self.assertTrue(config["generate_html"])

    def test_record_limits_accept_all_as_unlimited(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "init.ini"
            write_minimal_init(
                init_path,
                extra_basic_info=(
                    "timing_path_limit = all\n"
                    "drv_max_violations_limit = ALL"
                ),
            )

            config = STAReportLauncher.load_init_config(str(init_path))

        self.assertIsNone(config["timing_path_limit"])
        self.assertIsNone(config["drv_max_violations_limit"])

    def test_record_limits_keep_zero_and_positive_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "init.ini"
            write_minimal_init(
                init_path,
                extra_basic_info=(
                    "timing_path_limit = 0\n"
                    "drv_max_violations_limit = 25"
                ),
            )

            config = STAReportLauncher.load_init_config(str(init_path))

        self.assertEqual(config["timing_path_limit"], 0)
        self.assertEqual(config["drv_max_violations_limit"], 25)

    def test_record_limits_default_to_unlimited(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "init.ini"
            write_minimal_init(init_path)

            config = STAReportLauncher.load_init_config(str(init_path))

        self.assertIsNone(config["timing_path_limit"])
        self.assertIsNone(config["drv_max_violations_limit"])

    def test_record_limits_reject_invalid_values(self):
        for value in ("-1", "auto", "everything"):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as temp_dir:
                init_path = Path(temp_dir) / "init.ini"
                write_minimal_init(
                    init_path,
                    extra_basic_info=f"timing_path_limit = {value}",
                )

                with self.assertRaisesRegex(
                    ValueError,
                    "timing_path_limit 必須是非負整數或 'all'",
                ):
                    STAReportLauncher.load_init_config(str(init_path))


if __name__ == "__main__":
    unittest.main()
