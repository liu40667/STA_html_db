from __future__ import annotations

import unittest

from sta_report_parser.main.critical_path_finder.primetime_finder import primetime_finder
from sta_report_parser.main.parser_model.PrimeTime.STAParser import STAParser


class TestPrimeTimeCriticalPathFinder(unittest.TestCase):
    def test_latest_common_point_uses_last_common_pin_line(self):
        finder = primetime_finder()
        context = {"path_group": "in2out"}
        display_text = "\n".join(
            [
                "Startpoint: launch/U0/Q",
                "  Last common pin: top/u_clk_buf/Z  ",
                "Endpoint: capture/U1/D",
            ]
        )

        self.assertTrue(finder.check_latest_common_point(display_text, context=context))

        targets = finder.build_latest_common_point_targets(display_text, context=context)
        self.assertEqual(context["latest_common_point_pin"], "top/u_clk_buf/Z")
        self.assertEqual(targets[0]["line_idx"], 1)
        self.assertEqual(targets[0]["point"], "top/u_clk_buf/Z")
        self.assertEqual(
            display_text.split("\n")[1][targets[0]["start_idx"] : targets[0]["end_idx"]],
            "top/u_clk_buf/Z",
        )

    def test_latest_common_point_highlights_launcher_and_capture_rows(self):
        finder = primetime_finder()
        common_pin = "top/u_clk_buf/Z"
        display_text = "\n".join(
            [
                "Startpoint: launch/U0/Q",
                "Last common pin: top/u_clk_buf/Z",
                "Point Incr",
                "  top/u_clk_buf/Z (BUFD4) 0.0100",
                "data arrival time 0.5000",
                "  top/u_clk_buf/Z (BUFD4) 0.0200",
                "data required time 0.6000",
            ]
        )
        context = {
            "timing_path_detail": [
                {
                    "data_type": "arrival",
                    "line_idx": 3,
                    "point": common_pin,
                    "cell_type": "BUFD4",
                },
                {
                    "data_type": "required",
                    "line_idx": 5,
                    "point": common_pin,
                    "cell_type": "BUFD4",
                },
            ],
        }

        self.assertTrue(finder.check_latest_common_point(display_text, context=context))

        targets = finder.build_latest_common_point_targets(display_text, context=context)
        self.assertEqual(
            [target.get("role") for target in targets],
            ["last_common_pin", "launcher_common_point", "capture_common_point"],
        )
        for target in targets:
            line = display_text.split("\n")[target["line_idx"]]
            self.assertEqual(
                line[target["start_idx"] : target["end_idx"]],
                common_pin,
            )

    def test_latest_common_point_dispatcher_does_not_require_reg2reg(self):
        finder = primetime_finder()
        context = {
            "path_group": "in2reg",
            "launch_clock": "clk_a",
            "capture_clock": "clk_a",
        }
        display_text = "Last common pin: top/u_common/Y"

        result = finder.check_critical_path(
            "setup",
            display_text,
            context=context,
            display_text=display_text,
        )

        self.assertTrue(result["latest_common_point_flag"])
        self.assertIn("latest_common_point", result["executed_checks"])
        self.assertNotIn(
            "latest_common_point (path_group reg2reg only)",
            result["skipped_checks"],
        )
        self.assertEqual(context["latest_common_point_pin"], "top/u_common/Y")

    def test_latest_common_point_accepts_fullwidth_colon(self):
        finder = primetime_finder()
        context = {}
        display_text = "Last common pin：top/u_buf/A"

        self.assertTrue(finder.check_latest_common_point(display_text, context=context))
        self.assertEqual(context["latest_common_point_pin"], "top/u_buf/A")

    def test_latest_common_point_no_longer_falls_back_to_detail_row_compare(self):
        finder = primetime_finder()
        context = {
            "path_group": "out2out",
            "timing_path_detail": [
                {
                    "data_type": "arrival",
                    "line_idx": 10,
                    "point": "top/old/A",
                    "cell_type": "BUF",
                },
                {
                    "data_type": "required",
                    "line_idx": 20,
                    "point": "top/old/A",
                    "cell_type": "BUF",
                },
            ],
        }

        self.assertFalse(finder.check_latest_common_point("no marker here", context=context))
        self.assertEqual(context["latest_common_point_reason"], "missing_last_common_pin")
        self.assertEqual(finder.build_latest_common_point_targets("", context=context), [])

    def test_cell_delay_uses_split_cell_type_and_excludes_non_cell_rows(self):
        finder = primetime_finder()
        detail_rows = [
            {
                "data_type": "data_path",
                "line_idx": 2,
                "point": "clock/clk",
                "cell_type": "rise edge",
                "incr": "9.0000",
            },
            {
                "data_type": "data_path",
                "line_idx": 3,
                "point": "top/u_port/A",
                "cell_type": "in",
                "incr": "8.0000",
            },
            {
                "data_type": "data_path",
                "line_idx": 4,
                "point": "top/u_port/Z",
                "cell_type": "out",
                "incr": "7.0000",
            },
            {
                "data_type": "data_path",
                "line_idx": 5,
                "point": "top/u_net/foo",
                "cell_type": "net",
                "incr": "6.0000",
            },
        ]
        detail_rows.extend(
            {
                "data_type": "data_path",
                "line_idx": line_idx,
                "point": f"top/u_small_{line_idx}/A",
                "cell_type": "BUFD1",
                "incr": "0.0100",
            }
            for line_idx in range(10, 20)
        )
        detail_rows.append(
            {
                "data_type": "data_path",
                "line_idx": 20,
                "point": "top/u_slow/A",
                "cell_type": "BUFD1",
                "incr": "0.2000",
            }
        )
        context = {"timing_path_detail": detail_rows}

        self.assertTrue(finder.check_cell_delay("", context=context))
        self.assertEqual(context["cell_delay_targets"], [{"line_idx": 20}])
        self.assertEqual(
            [hit["line_idx"] for hit in context["cell_delay_hits"]],
            [20],
        )
        self.assertAlmostEqual(
            context["cell_delay_mean"]["data_path"],
            (0.0100 * 10 + 0.2000) / 11,
        )

    def test_transition_delay_uses_split_cell_type_and_in_rows(self):
        finder = primetime_finder()
        detail_rows = [
            {
                "data_type": "arrival",
                "line_idx": 2,
                "point": "clock clk",
                "cell_type": "rise edge",
                "trans": "9.0000",
            },
            {
                "data_type": "arrival",
                "line_idx": 3,
                "point": "clk",
                "cell_type": "in",
                "trans": "0.2000",
            },
            {
                "data_type": "arrival",
                "line_idx": 4,
                "point": "top/out_port",
                "cell_type": "out",
                "trans": "8.0000",
            },
            {
                "data_type": "arrival",
                "line_idx": 5,
                "point": "top/u_net/foo",
                "cell_type": "net",
                "trans": "7.0000",
            },
        ]
        detail_rows.extend(
            {
                "data_type": "arrival",
                "line_idx": line_idx,
                "point": f"top/u_small_{line_idx}/A",
                "cell_type": "BUFD1",
                "trans": "0.0100",
            }
            for line_idx in range(10, 20)
        )
        context = {"timing_path_detail": detail_rows}

        self.assertTrue(finder.check_transition_delay("", context=context))
        self.assertEqual(context["transition_delay_targets"], [{"line_idx": 3}])
        self.assertEqual(
            [hit["line_idx"] for hit in context["transition_delay_hits"]],
            [3],
        )
        self.assertAlmostEqual(
            context["transition_delay_mean"]["arrival"],
            (0.0100 * 10 + 0.2000) / 11,
        )

    def test_large_fanout_uses_net_rows(self):
        finder = primetime_finder()
        detail_rows = [
            {
                "data_type": "arrival",
                "line_idx": 2,
                "point": "top/u_cell/A",
                "cell_type": "BUFD1",
                "fanout": "100",
            },
            {
                "data_type": "arrival",
                "line_idx": 3,
                "point": "clock clk",
                "cell_type": "rise edge",
                "fanout": "90",
            },
        ]
        detail_rows.extend(
            {
                "data_type": "arrival",
                "line_idx": line_idx,
                "point": f"net_small_{line_idx}",
                "cell_type": "net",
                "fanout": "1",
            }
            for line_idx in range(10, 20)
        )
        detail_rows.append(
            {
                "data_type": "arrival",
                "line_idx": 20,
                "point": "net_big",
                "cell_type": "net",
                "fanout": "20",
            }
        )
        context = {"timing_path_detail": detail_rows}

        self.assertTrue(finder.check_large_fanout("", context=context))
        self.assertEqual(context["large_fanout_targets"], [{"line_idx": 20}])
        self.assertEqual(
            [hit["line_idx"] for hit in context["large_fanout_hits"]],
            [20],
        )
        self.assertAlmostEqual(
            context["large_fanout_mean"]["arrival"],
            (1 * 10 + 20) / 11,
        )

    def test_large_cap_uses_net_rows(self):
        finder = primetime_finder()
        detail_rows = [
            {
                "data_type": "arrival",
                "line_idx": 2,
                "point": "top/u_cell/A",
                "cell_type": "BUFD1",
                "cap": "9.0000",
            },
            {
                "data_type": "arrival",
                "line_idx": 3,
                "point": "clock clk",
                "cell_type": "rise edge",
                "cap": "8.0000",
            },
        ]
        detail_rows.extend(
            {
                "data_type": "arrival",
                "line_idx": line_idx,
                "point": f"net_small_{line_idx}",
                "cell_type": "net",
                "cap": "0.0010",
            }
            for line_idx in range(10, 20)
        )
        detail_rows.append(
            {
                "data_type": "arrival",
                "line_idx": 20,
                "point": "net_big",
                "cell_type": "net",
                "cap": "0.1000",
            }
        )
        context = {"timing_path_detail": detail_rows}

        self.assertTrue(finder.check_large_cap("", context=context))
        self.assertEqual(context["large_cap_targets"], [{"line_idx": 20}])
        self.assertEqual(
            [hit["line_idx"] for hit in context["large_cap_hits"]],
            [20],
        )
        self.assertAlmostEqual(
            context["large_cap_mean"]["arrival"],
            (0.0010 * 10 + 0.1000) / 11,
        )

    def test_wrong_rc_annotated_type_only_checks_logic_cell_rows(self):
        finder = primetime_finder()
        context = {
            "timing_path_detail": [
                {
                    "data_type": "arrival",
                    "line_idx": 2,
                    "point": "top/net_a",
                    "cell_type": "net",
                    "annotation_symbol": "*",
                },
                {
                    "data_type": "arrival",
                    "line_idx": 3,
                    "point": "top/input_a",
                    "cell_type": "in",
                    "annotation_symbol": "*",
                },
                {
                    "data_type": "arrival",
                    "line_idx": 4,
                    "point": "top/output_a",
                    "cell_type": "out",
                    "annotation_symbol": "*",
                },
                {
                    "data_type": "arrival",
                    "line_idx": 5,
                    "point": "clock/clk",
                    "cell_type": "rise edge",
                    "annotation_symbol": "*",
                },
                {
                    "data_type": "arrival",
                    "line_idx": 10,
                    "point": "top/u_good/A",
                    "cell_type": "BUFD1",
                    "annotation_symbol": "&",
                },
                {
                    "data_type": "arrival",
                    "line_idx": 20,
                    "point": "top/u_bad/A",
                    "cell_type": "BUFD1",
                    "annotation_symbol": "*",
                },
            ]
        }

        self.assertTrue(finder.check_wrong_rc_annotated_type("", context=context))
        self.assertEqual(context["wrong_rc_annotated_type_targets"], [{"line_idx": 20}])
        self.assertEqual(
            [hit["line_idx"] for hit in context["wrong_rc_annotated_type_hits"]],
            [20],
        )

    def test_large_library_setup_value_only_checks_logic_cell_rows(self):
        finder = primetime_finder()
        context = {
            "mode": "setup",
            "library_threshold": {"sram": {}, "ip": {}, "std_cell": 0.05},
            "timing_path_detail": [
                {
                    "data_type": "data_path",
                    "line_idx": 2,
                    "point": "top/net_a",
                    "cell_type": "net",
                    "incr": "9.0000",
                },
                {
                    "data_type": "data_path",
                    "line_idx": 3,
                    "point": "top/input_a",
                    "cell_type": "in",
                    "incr": "8.0000",
                },
                {
                    "data_type": "data_path",
                    "line_idx": 4,
                    "point": "top/output_a",
                    "cell_type": "out",
                    "incr": "7.0000",
                },
                {
                    "data_type": "data_path",
                    "line_idx": 5,
                    "point": "clock/clk",
                    "cell_type": "rise edge",
                    "incr": "6.0000",
                },
                {
                    "data_type": "data_path",
                    "line_idx": 20,
                    "point": "top/u_bad/A",
                    "cell_type": "BUFD1",
                    "incr": "0.1000",
                },
            ],
        }

        self.assertTrue(finder.check_large_library_setup_value("", context=context))
        self.assertEqual(
            context["large_library_setup_value_targets"],
            [{"line_idx": 20}],
        )
        self.assertEqual(
            [hit["line_idx"] for hit in context["large_library_setup_value_hits"]],
            [20],
        )

    def test_large_library_hold_value_only_checks_logic_cell_rows(self):
        finder = primetime_finder()
        context = {
            "mode": "hold",
            "library_threshold": {"sram": {}, "ip": {}, "std_cell": 0.05},
            "timing_path_detail": [
                {
                    "data_type": "required",
                    "line_idx": 2,
                    "point": "top/net_a",
                    "cell_type": "net",
                    "incr": "9.0000",
                },
                {
                    "data_type": "required",
                    "line_idx": 3,
                    "point": "top/input_a",
                    "cell_type": "in",
                    "incr": "8.0000",
                },
                {
                    "data_type": "required",
                    "line_idx": 20,
                    "point": "top/u_bad/A",
                    "cell_type": "BUFD1",
                    "incr": "0.1000",
                },
            ],
        }

        self.assertTrue(finder.check_large_library_hold_value("", context=context))
        self.assertEqual(
            context["large_library_hold_value_targets"],
            [{"line_idx": 20}],
        )
        self.assertEqual(
            [hit["line_idx"] for hit in context["large_library_hold_value_hits"]],
            [20],
        )

    def test_sta_parser_attaches_critical_path_finder_payload(self):
        parser = STAParser(
            {},
            critical_path_config={
                "process_number": 7,
                "library_threshold": {"sram": {}, "ip": {}, "std_cell": 0.05},
            },
        )
        sample = "\n".join(
            [
                "Startpoint: u_launch/Q (rising edge-triggered flip-flop clocked by clk_a)",
                "Endpoint: u_capture/D (rising edge-triggered flip-flop clocked by clk_a)",
                "Last common pin: top/u_common/Y",
                "Path Group: in2reg",
                "Path Type: max",
                "Point    Incr",
                "clock clk_a (rise edge) 0.0000",
                "u_launch/Q (DFF) 0.0100",
                "data arrival time 1.0000",
                "clock clk_a (rise edge) 2.0000",
                "data required time 1.5000",
                "slack (VIOLATED) -0.5000",
            ]
        )

        parsed = parser.run_process(sample, "setup", 1, 1, 1)
        cpf = parsed["critical_path_finder"]

        self.assertTrue(cpf["latest_common_point_flag"])
        self.assertEqual(
            cpf["latest_common_point_target"][0]["point"],
            "top/u_common/Y",
        )

    def test_sta_parser_uses_header_positions_for_sparse_timing_rows(self):
        parser = STAParser({})
        header = (
            "  Point".ljust(228)
            + "Fanout   Cap    DTrans   Trans    Derate   Delta     Mean     Sensit   Incr       Path    Voltage  Location"
        )
        separator = "  " + "-" * 330
        net_line = "  vsp_clk_in (net)".ljust(230) + "2   0.0034"
        cell_i_line = (
            "  u_mmt_clk_buf/d0nt_clk_buf/I (CKBD8BWP240H11P57PDULVT)".ljust(243)
            + "0.0000   0.0500   1.0000   0.0000   0.0004   0.0000   0.0005 &   0.5005 f   0.6750  (2565.0000,484740.0000)"
        )
        cell_z_line = (
            "  u_mmt_clk_buf/d0nt_clk_buf/Z (CKBD8BWP240H11P57PDULVT)".ljust(252)
            + "0.0101   1.0349            0.0280   0.0010   0.0310 &   0.5315 f   0.6750  (2936.0000,484700.0000)"
        )
        detail_rows = parser._parse_timing_path_detail(
            "\n".join([header, separator, net_line, cell_i_line, cell_z_line])
        )
        rows_by_line = {row["line_idx"]: row for row in detail_rows}

        net_row = rows_by_line[2]
        self.assertEqual(net_row["point"], "vsp_clk_in")
        self.assertEqual(net_row["cell_type"], "net")
        self.assertEqual(net_row["fanout"], "2")
        self.assertEqual(net_row["cap"], "0.0034")
        self.assertEqual(net_row["incr"], "")
        self.assertEqual(net_row["path"], "")

        cell_i_row = rows_by_line[3]
        self.assertEqual(cell_i_row["dtrans"], "0.0000")
        self.assertEqual(cell_i_row["trans"], "0.0500")
        self.assertEqual(cell_i_row["derate"], "1.0000")
        self.assertEqual(cell_i_row["delta"], "0.0000")
        self.assertEqual(cell_i_row["mean"], "0.0004")
        self.assertEqual(cell_i_row["sensit"], "0.0000")
        self.assertEqual(cell_i_row["incr"], "0.0005")
        self.assertEqual(cell_i_row["annotation_symbol"], "&")
        self.assertEqual(cell_i_row["path"], "0.5005 f")
        self.assertEqual(cell_i_row["voltage"], "0.6750")
        self.assertEqual(cell_i_row["location"], "(2565.0000,484740.0000)")

        cell_z_row = rows_by_line[4]
        self.assertEqual(cell_z_row["dtrans"], "")
        self.assertEqual(cell_z_row["trans"], "0.0101")
        self.assertEqual(cell_z_row["derate"], "1.0349")
        self.assertEqual(cell_z_row["delta"], "")
        self.assertEqual(cell_z_row["mean"], "0.0280")
        self.assertEqual(cell_z_row["sensit"], "0.0010")
        self.assertEqual(cell_z_row["incr"], "0.0310")
        self.assertEqual(cell_z_row["path"], "0.5315 f")

        context = {
            "mode": "setup",
            "timing_path_detail": [net_row],
            "library_threshold": {"sram": {}, "ip": {}, "std_cell": 0.05},
        }
        finder = primetime_finder()
        self.assertFalse(finder.check_large_library_setup_value("", context=context))

    def test_sta_parser_splits_arrival_and_data_path_at_startpoint_cell(self):
        parser = STAParser({})
        header = "  Point".ljust(70) + "Incr       Path"
        separator = "  " + "-" * 100
        detail_rows = parser._parse_timing_path_detail(
            "\n".join(
                [
                    header,
                    separator,
                    "  clock clk_a (rise edge)".ljust(70) + "0.0000     0.0000",
                    "  clock source latency".ljust(70) + "0.0100     0.0100",
                    "  top/u_launch/CP (DFF)".ljust(70) + "0.0200     0.0300",
                    "  top/u_launch/Q (DFF)".ljust(70) + "0.0300     0.0600",
                    "  top/u_mid/A (BUF)".ljust(70) + "0.0400     0.1000",
                    "  data arrival time".ljust(70) + "0.1000",
                    "  clock clk_b (rise edge)".ljust(70) + "0.0000     0.0000",
                    "  data required time".ljust(70) + "0.2000",
                ]
            ),
            start_point_pin="top/u_launch/Q",
        )
        rows_by_line = {row["line_idx"]: row for row in detail_rows}

        self.assertEqual(rows_by_line[2]["data_type"], "arrival")
        self.assertEqual(rows_by_line[3]["data_type"], "arrival")
        self.assertEqual(rows_by_line[4]["data_type"], "data_path")
        self.assertEqual(rows_by_line[5]["data_type"], "data_path")
        self.assertEqual(rows_by_line[6]["data_type"], "data_path")
        self.assertEqual(rows_by_line[7]["data_type"], "data_path")
        self.assertEqual(rows_by_line[8]["data_type"], "required")
        self.assertEqual(rows_by_line[9]["data_type"], "required")

    def test_delta_delay_target_includes_leading_zero_and_decimal(self):
        finder = primetime_finder()
        header = (
            "  Point".ljust(228)
            + "Fanout   Cap    DTrans   Trans    Derate   Delta     Mean     Sensit   Incr       Path    Voltage  Location"
        )
        separator = "  " + "-" * 330
        line = (
            "  u_mmt_clk_buf/d0nt_clk_buf/I (CKBD8BWP240H11P57PDULVT)".ljust(243)
            + "0.0000   0.0500   1.0000   0.0000   0.0004   0.0000   0.0005 &   0.5005 f   0.6750  (2565.0000,484740.0000)"
        )
        display_text = "\n".join([header, separator, line])

        target = finder._build_column_value_target(
            display_text=display_text,
            line_idx=2,
            column_name="delta",
            preferred_value="0.0000",
        )

        selected = display_text.split("\n")[2][target["start_idx"] : target["end_idx"]]
        self.assertEqual(selected, "0.0000")
        self.assertEqual(target["text"], "0.0000")


if __name__ == "__main__":
    unittest.main()
