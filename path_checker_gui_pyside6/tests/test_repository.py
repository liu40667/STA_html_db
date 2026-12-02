from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from path_checker_gui_pyside6.main.repository import StaReportRepository


def build_test_db() -> Path:
    temp_dir = tempfile.TemporaryDirectory()
    db_path = Path(temp_dir.name) / "report.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE basic_info (
            version_id INTEGER PRIMARY KEY,
            version_name TEXT NOT NULL,
            parser_path TEXT NOT NULL DEFAULT '',
            process_number INTEGER NOT NULL DEFAULT 0,
            create_date TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE block_mapping (
            block_id INTEGER PRIMARY KEY,
            version_id INTEGER NOT NULL,
            block_key TEXT NOT NULL,
            block_value TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE view_info (
            view_id INTEGER PRIMARY KEY,
            version_id INTEGER NOT NULL,
            view_name TEXT NOT NULL
        );
        CREATE TABLE level1_summary (
            setup_path_count INTEGER NOT NULL DEFAULT 0,
            hold_path_count INTEGER NOT NULL DEFAULT 0,
            version_id INTEGER NOT NULL,
            view_id INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            setup_wns REAL NOT NULL DEFAULT 0.0,
            hold_wns REAL NOT NULL DEFAULT 0.0,
            setup_tns REAL NOT NULL DEFAULT 0.0,
            hold_tns REAL NOT NULL DEFAULT 0.0,
            setup_cnt INTEGER NOT NULL DEFAULT 0,
            hold_cnt INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE level2_groups (
            version_id INTEGER NOT NULL,
            view_id INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            path_group TEXT NOT NULL DEFAULT '',
            gid INTEGER NOT NULL,
            launch_clock TEXT NOT NULL,
            capture_clock TEXT NOT NULL,
            wns REAL NOT NULL DEFAULT 0.0,
            tns REAL NOT NULL DEFAULT 0.0,
            cnt INTEGER NOT NULL DEFAULT 0,
            max_skew REAL NOT NULL DEFAULT 0.0
        );
        CREATE TABLE level3_paths (
            level3_id INTEGER PRIMARY KEY,
            timing_path_id INTEGER NOT NULL,
            version_id INTEGER NOT NULL,
            view_id INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            gid INTEGER NOT NULL,
            pid INTEGER NOT NULL,
            start_point_pin TEXT NOT NULL DEFAULT '',
            end_point_pin TEXT NOT NULL DEFAULT '',
            launch_latency REAL NOT NULL DEFAULT 0.0,
            capture_latency REAL NOT NULL DEFAULT 0.0,
            data_latency REAL NOT NULL DEFAULT 0.0,
            clock_skew REAL NOT NULL DEFAULT 0.0,
            slack_no_derate REAL NOT NULL DEFAULT 0.0,
            slack REAL NOT NULL DEFAULT 0.0
        );
        CREATE TABLE timing_path (
            id INTEGER PRIMARY KEY,
            version_id INTEGER NOT NULL,
            view_id INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'MET',
            path_group TEXT NOT NULL DEFAULT '',
            launch_clock TEXT NOT NULL DEFAULT '',
            capture_clock TEXT NOT NULL DEFAULT '',
            gid INTEGER,
            pid INTEGER,
            start_point_pin TEXT NOT NULL DEFAULT '',
            end_point_pin TEXT NOT NULL DEFAULT '',
            raw_timing_path TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE gid_pid_mapping (
            version_id INTEGER NOT NULL,
            view_id INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            gid INTEGER NOT NULL,
            pid INTEGER NOT NULL,
            level3_id INTEGER NOT NULL,
            timing_path_id INTEGER NOT NULL
        );
        CREATE TABLE critical_path_finder (
            timing_path_id INTEGER NOT NULL,
            setup_at_same_cycle_flag INTEGER NOT NULL DEFAULT 0,
            setup_at_same_cycle_target TEXT NOT NULL DEFAULT '[]',
            hold_at_diff_cycle_flag INTEGER NOT NULL DEFAULT 0,
            hold_at_diff_cycle_target TEXT NOT NULL DEFAULT '[]',
            different_clock_source_flag INTEGER NOT NULL DEFAULT 0,
            different_clock_source_target TEXT NOT NULL DEFAULT '[]',
            latest_common_point_flag INTEGER NOT NULL DEFAULT 0,
            latest_common_point_target TEXT NOT NULL DEFAULT '[]',
            cell_delay_flag INTEGER NOT NULL DEFAULT 0,
            cell_delay_target TEXT NOT NULL DEFAULT '[]',
            transition_delay_flag INTEGER NOT NULL DEFAULT 0,
            transition_delay_target TEXT NOT NULL DEFAULT '[]',
            large_fanout_flag INTEGER NOT NULL DEFAULT 0,
            large_fanout_target TEXT NOT NULL DEFAULT '[]',
            large_cap_flag INTEGER NOT NULL DEFAULT 0,
            large_cap_target TEXT NOT NULL DEFAULT '[]',
            large_uncertainty_flag INTEGER NOT NULL DEFAULT 0,
            large_uncertainty_target TEXT NOT NULL DEFAULT '[]',
            IO_delay_flag INTEGER NOT NULL DEFAULT 0,
            IO_delay_target TEXT NOT NULL DEFAULT '[]',
            wrong_rc_annotated_type_flag INTEGER NOT NULL DEFAULT 0,
            wrong_rc_annotated_type_target TEXT NOT NULL DEFAULT '[]',
            delta_trans_flag INTEGER NOT NULL DEFAULT 0,
            delta_trans_target TEXT NOT NULL DEFAULT '[]',
            delta_delay_flag INTEGER NOT NULL DEFAULT 0,
            delta_delay_target TEXT NOT NULL DEFAULT '[]',
            large_library_setup_value_flag INTEGER NOT NULL DEFAULT 0,
            large_library_setup_value_target TEXT NOT NULL DEFAULT '[]',
            large_library_hold_value_flag INTEGER NOT NULL DEFAULT 0,
            large_library_hold_value_target TEXT NOT NULL DEFAULT '[]',
            clock_network_ideal_flag INTEGER NOT NULL DEFAULT 0,
            clock_network_ideal_target TEXT NOT NULL DEFAULT '[]',
            helf_cycle_path_flag INTEGER NOT NULL DEFAULT 0,
            helf_cycle_path_target TEXT NOT NULL DEFAULT '[]'
        );
        CREATE TABLE timing_path_detail (
            id INTEGER PRIMARY KEY,
            timing_path_id INTEGER NOT NULL,
            data_type TEXT NOT NULL,
            line_idx INTEGER NOT NULL,
            point TEXT NOT NULL DEFAULT '',
            cell_type TEXT NOT NULL DEFAULT '',
            incr TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE fp_shape (
            design_name TEXT NOT NULL DEFAULT '',
            version_name TEXT NOT NULL DEFAULT '',
            item TEXT NOT NULL DEFAULT '',
            llx REAL NOT NULL DEFAULT 0.0,
            lly REAL NOT NULL DEFAULT 0.0,
            urx REAL NOT NULL DEFAULT 0.0,
            ury REAL NOT NULL DEFAULT 0.0
        );
        CREATE TABLE drv_level0_summary (
            version_id INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            capacitance_cnt INTEGER NOT NULL DEFAULT 0,
            min_pulse_cnt INTEGER NOT NULL DEFAULT 0,
            clock_transition_cnt INTEGER NOT NULL DEFAULT 0,
            data_transition_cnt INTEGER NOT NULL DEFAULT 0,
            noise_source_cnt INTEGER NOT NULL DEFAULT 0,
            noise_endpoint_cnt INTEGER NOT NULL DEFAULT 0,
            double_switch_si_cnt INTEGER NOT NULL DEFAULT 0,
            forbidden_cell_cnt INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE drv_level1_summary (
            version_id INTEGER NOT NULL,
            view_id INTEGER NOT NULL,
            block_id INTEGER NOT NULL,
            capacitance_cnt INTEGER NOT NULL DEFAULT 0,
            min_pulse_cnt INTEGER NOT NULL DEFAULT 0,
            clock_transition_cnt INTEGER NOT NULL DEFAULT 0,
            data_transition_cnt INTEGER NOT NULL DEFAULT 0,
            noise_source_cnt INTEGER NOT NULL DEFAULT 0,
            noise_endpoint_cnt INTEGER NOT NULL DEFAULT 0,
            double_switch_si_cnt INTEGER NOT NULL DEFAULT 0,
            forbidden_cell_cnt INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE capacitance (
            version_id INTEGER NOT NULL,
            view_id INTEGER NOT NULL,
            cid INTEGER NOT NULL,
            block_id INTEGER,
            pin TEXT NOT NULL DEFAULT '',
            require_cap REAL NOT NULL DEFAULT 0.0,
            actual_cap REAL NOT NULL DEFAULT 0.0,
            slack REAL NOT NULL DEFAULT 0.0
        );
        """
    )
    conn.executemany(
        "INSERT INTO basic_info(version_id, version_name) VALUES(?, ?)",
        [(1, "sta_A"), (2, "sta_B")],
    )
    conn.executemany(
        "INSERT INTO block_mapping(block_id, version_id, block_key) VALUES(?, ?, ?)",
        [(1, 1, "top"), (2, 1, "CDPHY"), (3, 2, "top"), (4, 2, "CDPHY")],
    )
    conn.executemany(
        "INSERT INTO view_info(view_id, version_id, view_name) VALUES(?, ?, ?)",
        [(1, 1, "2"), (2, 2, "10")],
    )
    conn.executemany(
        """
        INSERT INTO level1_summary(
            version_id, view_id, block_id, setup_wns, hold_wns,
            setup_tns, hold_tns, setup_cnt, hold_cnt
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, 1, 1, -1.0, 0.0, -2.0, 0.0, 3, 0),
            (1, 1, 2, -0.5, -0.2, -1.0, -0.8, 2, 4),
            (2, 2, 3, 0.0, 0.0, 0.0, 0.0, 0, 0),
        ],
    )
    conn.execute("UPDATE level1_summary SET setup_path_count=setup_cnt, hold_path_count=hold_cnt")
    conn.execute(
        """
        INSERT INTO level2_groups(
            version_id, view_id, block_id, mode, path_group, gid, launch_clock, capture_clock,
            wns, tns, cnt, max_skew
        ) VALUES(1, 1, 2, 'setup', 'in2reg', 1, 'clk_a', 'clk_b', -0.5, -1.0, 2, 0.0)
        """
    )
    conn.execute(
        """
        INSERT INTO level3_paths(
            level3_id, timing_path_id, version_id, view_id, block_id, mode, gid, pid,
            start_point_pin, end_point_pin, launch_latency, capture_latency,
            data_latency, clock_skew, slack_no_derate, slack
        ) VALUES(1, 100, 1, 1, 2, 'setup', 1, 1, 'start/A (in)', 'end/Z (out)', 0.1, 0.2, 0.3, 0.4, -0.6, -0.5)
        """
    )
    conn.execute(
        """
        INSERT INTO timing_path(
            id, version_id, view_id, block_id, mode, gid, pid,
            start_point_pin, end_point_pin, raw_timing_path
        ) VALUES(100, 1, 1, 2, 'setup', 1, 1, 'start/A (in)', 'end/Z (out)', ?)
        """,
        ("line0\nline1",),
    )
    conn.execute(
        """
        INSERT INTO gid_pid_mapping(
            version_id, view_id, block_id, mode, gid, pid, level3_id, timing_path_id
        ) VALUES(1, 1, 2, 'setup', 1, 1, 1, 100)
        """
    )
    conn.execute(
        """
        INSERT INTO critical_path_finder(
            timing_path_id, latest_common_point_flag, latest_common_point_target
        ) VALUES(100, 1, '[{"line_idx": 1}]')
        """
    )
    conn.execute(
        """
        INSERT INTO timing_path_detail(timing_path_id, data_type, line_idx, point)
        VALUES(100, 'arrival', 1, 'common/U0')
        """
    )
    conn.executemany(
        """
        INSERT INTO timing_path_detail(
            timing_path_id, data_type, line_idx, point, cell_type, location
        ) VALUES(?, ?, ?, ?, ?, ?)
        """,
        [
            (100, "arrival", 2, "top/u_launch/A", "BUF", "(10.0,20.0)"),
            (100, "arrival", 3, "top/u_mid/Z", "BUF", "(30.0,60.0)"),
            (100, "required", 4, "top/u_capture/D", "DFF", "(70.0,120.0)"),
        ],
    )
    conn.executemany(
        """
        INSERT INTO fp_shape(design_name, version_name, item, llx, lly, urx, ury)
        VALUES(?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("design_alpha", "v1", "fplan_box", 0.0, 0.0, 100.0, 200.0),
            ("design_alpha", "v1", "u_sram_0_MSRAM", 10.0, 20.0, 40.0, 80.0),
            ("design_beta", "v2", "fplan_box", 0.0, 0.0, 50.0, 50.0),
            ("design_beta", "v2", "u_ip_0", 5.0, 5.0, 25.0, 25.0),
        ],
    )
    conn.executemany(
        """
        INSERT INTO drv_level0_summary(
            version_id, block_id, capacitance_cnt, min_pulse_cnt,
            clock_transition_cnt, data_transition_cnt, noise_source_cnt,
            noise_endpoint_cnt, double_switch_si_cnt, forbidden_cell_cnt
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, 1, 0, 0, 0, 1, 0, 0, 0, 0),
            (1, 2, 3, 0, 0, 0, 0, 0, 0, 0),
        ],
    )
    conn.executemany(
        """
        INSERT INTO drv_level1_summary(
            version_id, view_id, block_id, capacitance_cnt, min_pulse_cnt,
            clock_transition_cnt, data_transition_cnt, noise_source_cnt,
            noise_endpoint_cnt, double_switch_si_cnt, forbidden_cell_cnt
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0),
            (1, 1, 2, 3, 0, 0, 0, 0, 0, 0, 0),
        ],
    )
    conn.executemany(
        """
        INSERT INTO capacitance(
            version_id, view_id, cid, block_id, pin, require_cap, actual_cap, slack
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, 1, 1, 2, "top/u0/A", 0.1000, 0.2100, -0.1100),
            (1, 1, 2, 2, "top/u1/A", 0.1000, 0.2200, -0.1200),
            (1, 1, 3, 2, "top/u2/A", 0.1000, 0.2300, -0.1300),
        ],
    )
    conn.commit()
    conn.close()
    build_test_db.temp_dirs.append(temp_dir)
    return db_path


build_test_db.temp_dirs = []


class TestStaReportRepository(unittest.TestCase):
    def setUp(self):
        self.db_path = build_test_db()
        self.repo = StaReportRepository(self.db_path)

    def _add_level3_paths(self, count: int) -> None:
        if count <= 1:
            return
        rows = []
        for pid in range(2, count + 1):
            rows.append(
                (
                    pid,
                    100 + pid,
                    1,
                    1,
                    2,
                    "setup",
                    1,
                    pid,
                    f"start/{pid}",
                    f"end/{pid}",
                    0.1,
                    0.2,
                    0.3,
                    0.4,
                    -0.6,
                    -0.5,
                )
            )
        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO level3_paths(
                    level3_id, timing_path_id, version_id, view_id, block_id, mode, gid, pid,
                    start_point_pin, end_point_pin, launch_latency, capture_latency,
                    data_latency, clock_skew, slack_no_derate, slack
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def test_home_data_uses_versions_and_drv_fallback(self):
        data = self.repo.get_home_data()
        self.assertEqual([row.version.version_name for row in data.timing_rows], ["sta_B", "sta_A"])
        self.assertIn("ALL", data.timing_headers)
        self.assertEqual(data.drv_rows[0].counts["Forbidden Cell"], 0)

    def test_level1_data_has_metric_tables(self):
        data = self.repo.get_level1_data(1)
        self.assertEqual(data.version.version_name, "sta_A")
        self.assertIn("wns", data.metric_tables)
        self.assertEqual(data.metric_tables["cnt"][0].values["all"].status, "fail")

    def test_level1_view_metrics_expand_like_html(self):
        metrics = self.repo.get_level1_view_metrics(1, "all", "setup", "cnt")
        self.assertEqual(len(metrics), 1)
        self.assertEqual(metrics[0].view_label, "002")
        self.assertEqual(metrics[0].value, 5.0)
        self.assertEqual(metrics[0].status, "fail")

    def test_level2_level3_level4_flow(self):
        level2 = self.repo.get_level2_data(1, block_key="cdphy", mode="setup")
        self.assertEqual(len(level2.rows), 1)
        group = level2.rows[0]
        self.assertEqual(group.gid_label, "0001")

        level3 = self.repo.get_level3_data(1, group.view_id, group.block_id, group.mode, group.gid)
        self.assertEqual(level3.rows[0].pid_label, "0001")
        self.assertEqual(level3.rows[0].start_point_pin, "start/A")

        level4 = self.repo.get_level4_data(1, group.view_id, group.block_id, group.mode, group.gid, 1)
        self.assertEqual(level4.last_common_point, "common/U0")
        self.assertIn("line1", level4.raw_timing_path)
        self.assertEqual(level4.critical_actions[0].action_id, "latest_common_point")

    def test_level3_data_uses_db_pagination(self):
        self._add_level3_paths(3)

        level3 = self.repo.get_level3_data(
            1,
            1,
            2,
            "setup",
            1,
            page=2,
            rows_per_page=1,
        )

        self.assertEqual(level3.total_rows, 3)
        self.assertEqual(level3.page, 2)
        self.assertEqual(level3.rows_per_page, 1)
        self.assertEqual(len(level3.rows), 1)
        self.assertEqual(level3.rows[0].pid_label, "0002")

    def test_drv_level2_data_uses_db_pagination(self):
        drv = self.repo.get_drv_level2_data(
            1,
            "capacitance",
            block_key="cdphy",
            page=2,
            rows_per_page=2,
        )

        self.assertEqual(drv.metric_label, "Capacitance")
        self.assertEqual(drv.headers[:4], ["CID", "View", "Block", "Pin"])
        self.assertEqual(drv.total_rows, 3)
        self.assertEqual(drv.page, 2)
        self.assertEqual(drv.rows_per_page, 2)
        self.assertEqual(len(drv.rows), 1)
        self.assertEqual(drv.rows[0]["CID"], "3")
        self.assertEqual(drv.rows[0]["Slack"], "-0.1300")

    def test_drv_level1_data_matches_html_summary_shape(self):
        drv = self.repo.get_drv_level1_data(1)

        self.assertEqual(drv.headers, ["Type", "ALL", "CDPHY", "TOP"])
        cap_row = next(row for row in drv.rows if row.metric_label == "Capacitance")
        data_row = next(row for row in drv.rows if row.metric_label == "Data Transition")
        forbidden_row = next(row for row in drv.rows if row.metric_label == "Forbidden Cell")

        self.assertEqual(cap_row.cells["all"].value, 3)
        self.assertEqual(cap_row.cells["cdphy"].value, 3)
        self.assertEqual(cap_row.cells["top"].value, 0)
        self.assertEqual(cap_row.cells["cdphy"].view_values[0].view_label, "002")
        self.assertEqual(cap_row.cells["cdphy"].view_values[0].value, 3)
        self.assertEqual(data_row.cells["all"].value, 1)
        self.assertEqual(data_row.cells["top"].value, 1)
        self.assertEqual(forbidden_row.cells["all"].detail_metric_key, "")

    def test_cleanup_timing_path_matches_html_level4_display_rules(self):
        raw = "data arrival time   1.0000 \\\\\nclock clk_a \\\\\n\n\nrequired time"

        cleaned = self.repo.cleanup_timing_path(raw)

        self.assertEqual(cleaned, "data arrival time   1.0000\n\nclock clk_a\n\nrequired time")

    def test_fp_shape_datasets_are_grouped_by_design_and_version(self):
        datasets = self.repo.get_fp_shape_datasets()

        self.assertEqual(
            [dataset.label for dataset in datasets],
            [
                "design_name: design_alpha version: v1",
                "design_name: design_beta version: v2",
            ],
        )
        self.assertEqual([dataset.shape_count for dataset in datasets], [2, 2])

    def test_fp_shape_rects_filter_selected_dataset(self):
        rects = self.repo.get_fp_shape_rects("design_alpha", "v1")

        self.assertEqual([rect.item for rect in rects], ["fplan_box", "u_sram_0_MSRAM"])
        self.assertEqual(rects[1].llx, 10.0)
        self.assertEqual(rects[1].ury, 80.0)

    def test_timing_path_cells_parse_locations_and_instance_names(self):
        cells = self.repo.get_timing_path_cells(100)

        self.assertEqual(
            [cell.instance_name for cell in cells],
            ["top/u_launch", "top/u_mid", "top/u_capture"],
        )
        self.assertEqual(cells[0].x, 10.0)
        self.assertEqual(cells[0].y, 20.0)
        self.assertEqual(cells[0].incr, "")
        self.assertEqual(cells[2].data_type, "required")

        with self.repo.connect() as conn:
            conn.execute(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, location
                ) VALUES(100, 'arrival', 5, 'top/u_launch/clk_net', 'net', '')
                """
            )

        cells = self.repo.get_timing_path_cells(100)
        net_cell = next(cell for cell in cells if cell.cell_type == "net")
        self.assertTrue(net_cell.is_net)
        self.assertFalse(net_cell.has_location)
        self.assertEqual(net_cell.instance_name, "top/u_launch/clk_net")

        with self.repo.connect() as conn:
            conn.execute(
                """
                UPDATE timing_path_detail
                   SET incr = '0.0026'
                 WHERE timing_path_id = 100
                   AND point = 'top/u_mid/Z'
                """
            )

        cells = self.repo.get_timing_path_cells(100)
        mid_cell = next(cell for cell in cells if cell.instance_name == "top/u_mid")
        self.assertEqual(mid_cell.incr, "0.0026")


if __name__ == "__main__":
    unittest.main()
