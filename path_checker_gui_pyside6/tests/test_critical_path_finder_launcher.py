from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from sta_report_parser.main.critical_path_finder_launcher import (
    CriticalPathFinderLauncher,
)
from sta_report_parser.main.db.DBManager import DBManager


class TestCriticalPathFinderLauncher(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "report.db"
        self.db_manager = DBManager(str(self.db_path))
        self.db_manager.conn.execute(
            """
            INSERT INTO basic_info(version_id, version_name, parser_path, process_number)
            VALUES(1, 'sta_test', '', 7)
            """
        )
        self.db_manager.conn.execute(
            "INSERT INTO view_info(view_id, version_id, view_name) VALUES(1, 1, 'view')"
        )
        self.db_manager.conn.execute(
            """
            INSERT INTO block_mapping(block_id, version_id, block_key)
            VALUES(1, 1, 'top')
            """
        )
        self.db_manager.conn.commit()
        details = [
            {
                "data_type": "arrival",
                "line_idx": 10 + offset,
                "point": f"net_small_{offset}",
                "cell_type": "net",
                "fanout": "1",
            }
            for offset in range(10)
        ]
        details.append(
            {
                "data_type": "arrival",
                "line_idx": 20,
                "point": "net_big",
                "cell_type": "net",
                "fanout": "20",
            }
        )
        self.db_manager.insert_timing_paths_bulk(
            [
                {
                    "version_id": 1,
                    "view_id": 1,
                    "block_id": 1,
                    "mode": "setup",
                    "status": "VIOLATED",
                    "path_group": "clk",
                    "launch_clock": "clk",
                    "capture_clock": "clk",
                    "start_point": "a",
                    "end_point": "b",
                    "start_point_pin": "a/Q",
                    "end_point_pin": "b/D",
                    "launch_latency": 0.1,
                    "capture_latency": 0.2,
                    "data_latency": 0.3,
                    "clock_skew": 0.1,
                    "slack_no_derate": -0.1,
                    "slack": -0.1,
                    "arrival_time": 0.5,
                    "required_time": 0.4,
                    "raw_timing_path": "Startpoint: a\nEndpoint: b",
                    "timing_path_detail": details,
                    "critical_path_finder": {},
                }
            ]
        )
        self.db_manager.conn.execute(
            "UPDATE timing_path SET gid = 4, pid = 1 WHERE id = 1"
        )
        self.db_manager.conn.commit()
        self.db_manager.conn.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_reruns_and_writes_critical_path_finder_only(self):
        launcher = CriticalPathFinderLauncher(
            init_config={
                "report_type": "primetime",
                "db_output_path": str(self.db_path),
                "critical_path_finder": {
                    "process_number": 7,
                    "library_threshold": {"sram": {}, "ip": {}, "std_cell": 0.05},
                },
            }
        )

        summaries = launcher.run(
            version_id=1,
            view_id=1,
            block_id=1,
            mode="setup",
            gid=4,
            pid=1,
        )
        launcher.db_manager.conn.close()

        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["timing_path_id"], 1)
        self.assertIn("large_fanout", summaries[0]["true_flags"])

        conn = sqlite3.connect(self.db_path)
        row = conn.execute(
            """
            SELECT large_fanout_flag, large_fanout_target
            FROM critical_path_finder
            WHERE timing_path_id = 1
            """
        ).fetchone()
        conn.close()

        self.assertEqual(row[0], 1)
        self.assertEqual(json.loads(row[1]), [{"line_idx": 20}])


if __name__ == "__main__":
    unittest.main()
