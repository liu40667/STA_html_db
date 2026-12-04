import unittest
from pathlib import Path

from sta_report_parser.main.parser_model.PrimeTime.STAParser import STAParser


class PrimeTimeLatencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (Path(__file__).parent / 'fixtures' / 'primetime_reg2out_location.rpt').read_text()

    def setUp(self):
        self.parser = STAParser()

    def test_clock_source_startpoint_produces_launch_clock_name(self):
        raw = (
            Path(__file__).parent
            / "fixtures"
            / "path_118609_unknown_launch_clock_source.txt"
        ).read_text()

        self.assertEqual(self.parser.get_launch_clock(raw, "in2out"), "clk_in")
        self.assertEqual(self.parser.get_launch_delay(raw, "in2out"), 0.0)

    def test_recovery_input_port_and_capture_clocks(self):
        raw = '\n'.join([
            'Startpoint: aresetn (input port)',
            'Endpoint: u_peri0_subsys/u_ms_axi_async_master_sram/U_AR_FIFO_MEM/mem_reg_2__59_52_ '
            '(recovery check against rising-edge clock aclk_peri0_p)',
            'Path Group: in2reg',
            'Path Type: max (recalculated)',
            'clock (input port clock) (rise edge)',
            'clock network delay (ideal)',
            'input external delay',
            'aresetn (in)',
        ])

        # PrimeTime places recovery paths in the setup report.  Their clocks
        # must still be resolved even though the header wording differs from
        # an ordinary setup path.
        self.assertEqual(
            self.parser.get_launch_clock(raw, 'in2reg'),
            'input_port(clock)',
        )
        self.assertEqual(
            self.parser.get_capture_clock(raw, 'in2reg'),
            'aclk_peri0_p',
        )
        self.assertNotIn('UNKNOWN', self.parser.get_launch_clock(raw, 'in2reg'))
        self.assertNotIn('UNKNOWN', self.parser.get_capture_clock(raw, 'in2reg'))

    def _point_row(self, point, path):
        """Build a minimal row aligned to this fixture's PrimeTime columns."""
        header = self.parser._path_header_info(self.raw)
        path_start = header['spans']['path'][0]
        return f"  {point}".ljust(path_start) + f"{path:8.4f}"

    def test_report_summary_and_detail_agree(self):
        result = self.parser.run_process(self.raw, 'setup', 1, 1, 1)
        for key, value in {
            'launch_latency': 1.5222, 'data_latency': 0.6281,
            'capture_latency': 0.0, 'clock_skew': -1.5222,
            'arrival_time': 2.7111, 'required_time': 0.4,
            'slack': -2.3111, 'slack_no_derate': -2.2556,
        }.items():
            self.assertAlmostEqual(result[key], value, places=7, msg=key)
        self.assertEqual(result['status'], 'VIOLATED')
        self.assertEqual(result['launch_clock'], 'vsp_clk_in')
        self.assertEqual(result['capture_clock'], 'outport(clk_in)')
        self.assertTrue(result['start_point_pin'].endswith('/Q'))
        self.assertNotIn('(', result['start_point_pin'])
        self.assertEqual(result['end_point_pin'], 'ts_ext_mode_so[45]')
        rows = result['timing_path_detail']
        self.assertEqual(len(rows), 171)
        q = next(row for row in rows if row['point'] == result['start_point_pin'])
        self.assertEqual(q['path'], '2.0830 f')
        self.assertEqual(q['voltage'], '0.6750')
        self.assertEqual(q['location'], '(234270.0000,2599300.0000)')
        internal_delay = 2.0830 - 2.0222
        self.assertAlmostEqual(
            .5 + result['launch_latency'] + internal_delay + result['data_latency'],
            result['arrival_time'],
        )
        checks = result['critical_path_finder']
        self.assertTrue(checks['helf_cycle_path_flag'])
        self.assertEqual([t['line_idx'] for t in checks['helf_cycle_path_target']], [8, 174])

    def test_missing_launch_input_path_is_not_voltage_or_location(self):
        header = self.parser._path_header_info(self.raw)
        line = next(line for line in self.raw.splitlines() if '/EN (LNQD4' in line)
        damaged = line.replace('2.0222 f', '        ')
        self.assertIsNone(self.parser._extract_path_value_from_point_line(damaged, header))
        with self.assertLogs(level='WARNING') as logs:
            result = self.parser.parse_path(self.raw.replace(line, damaged))
        self.assertEqual(result['launch_latency'], 0.0)
        self.assertAlmostEqual(result['data_latency'], 0.6281)
        self.assertTrue(any('missing launch boundary Path' in message for message in logs.output))

    def test_missing_startpoint_output_path_does_not_fall_back_to_input(self):
        header = self.parser._path_header_info(self.raw)
        line = next(line for line in self.raw.splitlines() if '/Q (LNQD4' in line)
        damaged = line.replace('2.0830 f', '        ')
        self.assertIsNone(self.parser._extract_path_value_from_point_line(damaged, header))
        with self.assertLogs(level='WARNING') as logs:
            result = self.parser.parse_path(self.raw.replace(line, damaged))
        self.assertAlmostEqual(result['launch_latency'], 1.5222)
        self.assertEqual(result['data_latency'], 0.0)
        self.assertTrue(any('startpoint output Path' in message for message in logs.output))

    def test_same_edge_is_not_half_cycle(self):
        raw = self.raw.replace('clock vsp_clk_in (fall edge)', 'clock vsp_clk_in (rise edge)')
        result = self.parser.run_process(raw, 'setup', 1, 1, 1)
        self.assertFalse(result['critical_path_finder']['helf_cycle_path_flag'])

    def test_capture_latency_uses_first_endpoint_row_in_required_section(self):
        raw = '\n'.join([
            'Startpoint: u_launch (rising edge-triggered flip-flop clocked by clk)',
            'Endpoint: u_capture (rising edge-triggered flip-flop clocked by clk)',
            'Path Group: reg2reg',
            next(line for line in self.raw.splitlines() if line.lstrip().startswith('Point ')),
            self._point_row('clock clk (rise edge)', 0.0000),
            self._point_row('clock source latency', 0.5000),
            self._point_row('u_launch/CK (DFF)', 2.0000),
            self._point_row('u_launch/Q (DFF)', 2.1000),
            self._point_row('data arrival time', 3.0000),
            self._point_row('clock clk (rise edge)', 1.0000),
            self._point_row('clock source latency', 1.5000),
            self._point_row('clk (in)', 1.5000),
            self._point_row('u_capture/CK (DFF)', 2.2500),
            self._point_row('u_capture/D (DFF)', 9.0000),
            self._point_row('data required time', 2.2000),
        ])

        self.assertAlmostEqual(
            self.parser.get_capture_delay(raw, 'reg2reg', 'setup'),
            0.7500,
        )

    def test_input_port_has_zero_launch_and_data_starts_at_port(self):
        raw = '\n'.join([
            'Startpoint: prtn_clk (input port clocked by clk_in)',
            'Endpoint: prtn_clk_daisy_out (output port clocked by clk_in)',
            'Path Group: in2out',
            next(line for line in self.raw.splitlines() if line.lstrip().startswith('Point ')),
            self._point_row('clock clk_in (rise edge)', 0.0000),
            self._point_row('input external delay', 0.5000),
            self._point_row('prtn_clk (in)', 0.5000),
            '  prtn_clk (net)',
            self._point_row('prtn_clk_daisy_out (out)', 1.9697),
            self._point_row('data arrival time', 1.9697),
        ])

        self.assertEqual(self.parser.get_launch_delay(raw, 'in2out'), 0.0)
        self.assertAlmostEqual(self.parser.get_data_latency(raw, 'in2out'), 1.4697)
        self.assertEqual(self.parser.get_start_point_pin(raw), 'prtn_clk')

    def test_clock_source_startpoint_matches_top_level_port_row(self):
        raw = '\n'.join([
            "Startpoint: clk_in (clock source 'clk_in')",
            'Endpoint: clk_out (output port clocked by clk_in)',
            'Path Group: in2out',
            next(line for line in self.raw.splitlines() if line.lstrip().startswith('Point ')),
            self._point_row('clock clk_in (fall edge)', 0.5000),
            self._point_row('clock source latency', 0.5000),
            self._point_row('clk_in (in)', 0.5000),
            '  clk_in (net)',
            self._point_row('clk_out (out)', 1.2500),
            self._point_row('data arrival time', 1.2500),
        ])

        self.assertEqual(self.parser.get_launch_delay(raw, 'in2out'), 0.0)
        self.assertAlmostEqual(self.parser.get_data_latency(raw, 'in2out'), 0.7500)


if __name__ == '__main__':
    unittest.main()
