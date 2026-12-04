"""Synthetic Point tables covering clock boundaries, not production reports."""
import unittest
from pathlib import Path
from sta_report_parser.main.parser_model.PrimeTime.PrimeTime_STAParser import PrimeTime_STAParser


class CaptureFormatsTests(unittest.TestCase):
    def setUp(self):
        self.parser = PrimeTime_STAParser()
        raw = (Path(__file__).parent / 'fixtures/primetime_reg2out_location.rpt').read_text()
        self.header = next(x for x in raw.splitlines() if x.lstrip().startswith('Point '))
        self.path_start = self.parser.legacy._path_header_info(raw)['spans']['path'][0]

    def row(self, point, value):
        return ('  ' + point).ljust(self.path_start) + (f'{value:8.4f}' if value is not None else '')

    def context(self, group, mode, source, output=True, terminal=4.8989):
        endpoint = 'data_out (output port clocked by io_clk)' if output else 'capture (rising edge-triggered flip-flop clocked by clk)'
        points = [('clock clk (rise edge)', 4), (source, 4), ('clk_in (in)', 4),
                  ('launch/CP (DFF)', 4.7227), ('launch/Q (DFF)', 4.8026),
                  ('data_out (out)', 5.6269), ('data arrival time', 5.6269),
                  ('clock io_clk (fall edge)', 4), (source, 4), ('clk_in (in)', 4)]
        if output:
            points += [('clock_buf/Z (BUF)', 4.7), ('reference_clk (out)', terminal)]
        else:
            points += [('capture/CP (DFF)', terminal), ('capture/D (DFF)', 9)]
        points += [('clock reconvergence pessimism', 4.9433), ('clock uncertainty', 4.6733),
                   ('output external delay', 5.5733), ('data required time', 5.5733)]
        text = '\n'.join(['Startpoint: launch (rising edge-triggered flip-flop clocked by clk)',
                          'Endpoint: ' + endpoint, 'Path Group: ' + group, self.header]
                         + [self.row(p, v) for p, v in points])
        return self.parser.build_context(text, mode)

    def test_both_source_formats_all_groups_and_modes(self):
        for source in ('clock source latency', 'clock clk_eth1_p (source latency)'):
            for mode in ('setup', 'hold'):
                for group in ('reg2reg', 'in2reg', 'reg2out', 'in2out'):
                    with self.subTest(source=source, mode=mode, group=group):
                        c = self.context(group, mode, source, output=group in ('reg2out', 'in2out'))
                        launch = self.parser.get_launch_latency(c)
                        self.assertAlmostEqual(launch, 0 if group.startswith('in2') else .7227)
                        capture = self.parser.get_capture_latency(c)
                        self.assertAlmostEqual(capture, .8989)
                        self.assertAlmostEqual(self.parser.calculate_clock_skew(launch, capture), capture-launch)
                        self.assertAlmostEqual(self.parser.legacy.get_capture_delay(c.raw_text, group, mode), .8989)

    def test_missing_terminal_is_not_replaced_by_previous_pin_or_adjustment(self):
        for output in (True, False):
            c = self.context('reg2out' if output else 'reg2reg', 'setup', 'clock clk_eth1_p (source latency)', output, None)
            with self.assertLogs(level='WARNING'):
                self.assertIsNone(self.parser.get_capture_latency(c))

    def test_compact_network_report_uses_actual_value(self):
        for delay in (0, .35):
            c = self.context('in2out', 'hold', 'clock source latency')
            c.required_section = [
                {'point': 'clock io', 'cell_type': 'fall edge', 'path': '4.0'},
                {'point': 'clock network delay', 'cell_type': 'propagated', 'path': str(4+delay)},
                {'point': 'clock uncertainty', 'path': '99'},
            ]
            self.assertAlmostEqual(self.parser.get_capture_latency(c), delay)

    def test_source_is_not_required_for_expanded_tree(self):
        for mode in ('setup', 'hold'):
            c = self.context('reg2out', mode, 'clock clk_eth1_p (source latency)')
            c.arrival_section = [r for r in c.arrival_section if not self.parser.legacy._is_source_latency_row(r)]
            c.required_section = [r for r in c.required_section if not self.parser.legacy._is_source_latency_row(r)]
            self.assertAlmostEqual(self.parser.get_launch_latency(c), .7227)
            self.assertAlmostEqual(self.parser.get_capture_latency(c), .8989)

    def test_port_baseline_differs_from_source_baseline(self):
        c = self.context('reg2reg', 'setup', 'clock source latency', output=False)
        for r in c.arrival_section + c.required_section:
            if self.parser.legacy._is_source_latency_row(r):
                r['path'] = '3.5'
        self.assertAlmostEqual(self.parser.get_launch_latency(c), .7227)
        self.assertAlmostEqual(self.parser.get_capture_latency(c), .8989)

    def test_absent_capture_defaults_zero_for_all_four_groups(self):
        for group in ('in2reg', 'reg2reg', 'reg2out', 'in2out'):
            c = self.context(group, 'setup', 'clock source latency')
            c.required_section = []
            self.assertEqual(self.parser.get_capture_latency(c), 0)

    def test_abbreviations_and_prefixes_are_not_input_group_aliases(self):
        for group in ('in2r', 'in2reg_extra', 'in2out_extra'):
            c = self.context(group, 'setup', 'clock source latency', output=False)
            self.assertAlmostEqual(self.parser.get_launch_latency(c), .7227)

    def test_missing_input_numeric_does_not_select_later_input(self):
        c = self.context('reg2reg', 'setup', 'clock source latency', output=False)
        for section, getter in ((c.arrival_section, self.parser.get_launch_latency),
                                (c.required_section, self.parser.get_capture_latency)):
            next(r for r in section if r.get('cell_type') == 'in')['path'] = ''
            section.append({'point': 'later', 'cell_type': 'in', 'path': '4'})
            with self.assertLogs(level='WARNING'):
                self.assertIsNone(getter(c))

    def test_compact_nonzero_source_and_invalid_increment(self):
        c = self.context('reg2out', 'setup', 'clock source latency')
        c.required_section = [
            {'point': 'clock io', 'cell_type': 'rise edge', 'path': '4'},
            {'point': 'clock source latency', 'path': '4.2'},
            {'point': 'clock network delay', 'path': '4.5', 'incr': '.3'},
        ]
        self.assertAlmostEqual(self.parser.get_capture_latency(c), .3)
        c.required_section[-1]['incr'] = ''
        self.assertAlmostEqual(self.parser.get_capture_latency(c), .3)
        c.required_section[-1]['incr'] = 'invalid'
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(self.parser.get_capture_latency(c))

    def test_internal_pin_fallback_and_later_port_priority(self):
        for mode in ('setup', 'hold'):
            c = self.context('reg2reg', mode, 'clock source latency', output=False)
            for section, getter, expected in (
                    (c.arrival_section, self.parser.get_launch_latency, .7227),
                    (c.required_section, self.parser.get_capture_latency, .8989)):
                section[:] = [r for r in section if r.get('cell_type') != 'in']
                section.insert(0, {'point': 'clock internal/name', 'cell_type': 'rise edge', 'path': '99'})
                section.insert(1, {'point': 'macro/net', 'cell_type': 'net', 'path': '99'})
                section.insert(2, {'point': 'macro/PCLKOUT', 'cell_type': 'MACRO', 'path': '4'})
                self.assertAlmostEqual(getter(c), expected)
                section.insert(3, {'point': 'clk', 'cell_type': 'in', 'path': '3.5'})
                self.assertAlmostEqual(getter(c), expected + .5)

    def test_start_search_consumes_iterator_once_and_stops_at_input(self):
        fallback = {'point': 'macro/CLK', 'cell_type': 'MACRO', 'path': ''}
        port = {'point': 'clk', 'cell_type': 'in', 'path': ''}
        def rows():
            yield fallback
            yield port
            raise AssertionError('start search continued after first input')
        self.assertIs(self.parser._clock_start_row(rows()), port)
        self.assertIs(self.parser._clock_start_row(iter([fallback])), fallback)

    def test_missing_fallback_value_does_not_select_next_pin(self):
        c = self.context('reg2reg', 'setup', 'clock source latency', output=False)
        for section, getter in ((c.arrival_section, self.parser.get_launch_latency),
                                (c.required_section, self.parser.get_capture_latency)):
            section[:] = [r for r in section if r.get('cell_type') != 'in']
            section.insert(0, {'point': 'macro/CLK', 'cell_type': 'MACRO', 'path': ''})
            with self.assertLogs(level='WARNING'):
                self.assertIsNone(getter(c))

    def test_pin_startpoint_uses_exact_pin_and_slash_boundary(self):
        rows = [
            {'point': 'u/checkpin10', 'cell_type': 'CELL', 'path': '9'},
            {'point': 'u/checkpin1/CP', 'cell_type': 'CELL', 'path': '8'},
            {'point': 'u/checkpin1', 'cell_type': 'CELL', 'path': '7'},
        ]
        self.assertEqual(
            self.parser._instance_rows(rows, 'u/checkpin1'),
            [rows[1], rows[2]],
        )
