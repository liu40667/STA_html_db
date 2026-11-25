import gzip
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from sta_report_parser.main.parser_model.tempus.Tempus_STAParser import Tempus_STAParser
from sta_report_parser.main.parser_model.tempus.Tempus_DRVParser import Tempus_DRVParser
from sta_report_parser.main.parser_model.tempus.timing_parser import parse_timing
from sta_report_parser.main.parser_model.PrimeTime.PrimeTime_STAParser import PrimeTime_STAParser
from sta_report_parser.main.db.DBManager import DBManager, _required_timing_float
from sta_report_parser.main.critical_path_finder import create_critical_path_finder
from sta_report_parser.main.flow_control import create_flow_control
from path_checker_gui_pyside6.main.repository import StaReportRepository

SAMPLES = Path(__file__).parent / 'fixtures'


class TempusSetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r2r = (SAMPLES / 'tempus_path84_r2r_full_path.rpt').read_text()
        cls.in2r = (SAMPLES / 'tempus_path28_in2r_full_path.rpt').read_text()
        cls.half = (SAMPLES / 'tempus_path1_half_cycle_full_path.rpt').read_text()
        cls.hold_in2r = (SAMPLES / 'tempus_hold_path11_in2r.rpt').read_text()
        cls.hold_r2r = (SAMPLES / 'tempus_hold_path182_r2r.rpt').read_text()
        cls.removal_in2r = (SAMPLES / 'tempus_hold_path1_removal_in2r.rpt').read_text()
        cls.removal_r2r = (SAMPLES / 'tempus_hold_path257_removal_r2r.rpt').read_text()
        cls.hold_r2out = (Path(__file__).parent / 'fixtures/tempus_hold_path1_r2out.rpt').read_text()
        cls.setup_r2out = (Path(__file__).parent / 'fixtures/tempus_setup_r2out.rpt').read_text()
        cls.new_format = (Path(__file__).parent / 'fixtures/tempus_new_format_path1.rpt').read_text()
        cls.hierarchy_hold = (
            Path(__file__).parent / 'fixtures/tempus_hold_path1245_hierarchy.rpt'
        ).read_text()

    def setUp(self):
        self.parser = Tempus_STAParser()

    def test_reviewed_r2r_metrics(self):
        result = self.parser.parse_path(self.r2r)
        for key, expected in dict(launch_latency=.360, capture_latency=.484,
                                  data_latency=.505, clock_skew=.124,
                                  slack=-.004, arrival_time=1.141, required_time=1.145).items():
            self.assertAlmostEqual(getattr(result, key), expected, msg=key)
        self.assertIsNone(result.slack_no_derate)
        self.assertEqual(result.validation_issues, [])
        q = next(row for row in result.timing_path_detail if row.point == result.start_point_pin)
        self.assertEqual(q.incr, '0.274')
        self.assertEqual(q.delta, '0.000')
        self.assertEqual(q.data_type, 'data_path')
        si = next(row for row in result.timing_path_detail if row.path == '0.712')
        self.assertEqual(si.incr, '0.076')
        self.assertEqual(si.delta, '0.043')
        self.assertTrue(any(row.derate == '0.945:0.998' for row in result.timing_path_detail))

    def test_input_classification_does_not_use_group(self):
        result = self.parser.parse_path(self.in2r.replace('{in2reg}', '{customer_clock_group}'))
        self.assertEqual(result.path_group, 'customer_clock_group')
        self.assertEqual(result.launch_latency, 0)
        self.assertAlmostEqual(result.capture_latency, .562)
        self.assertAlmostEqual(result.data_latency, .300)
        self.assertEqual(result.timing_path_detail[0].data_type, 'data_path')
        self.assertEqual(result.validation_issues, [])

    def test_finder_common_prefix_and_deferred_state(self):
        finder = create_critical_path_finder('tempus')
        result = finder.check_critical_path('setup', self.r2r)
        self.assertFalse(result['setup_at_same_cycle_flag'])
        self.assertTrue(result['latest_common_point_flag'])
        text = finder.build_display_text(self.r2r).splitlines()
        for target in result['latest_common_point_target']:
            self.assertIn('CTS_cfh_inv_00026', text[target['line_idx']])
            self.assertIn('I v -> ZN ^', text[target['line_idx']])
        for name in finder.deferred:
            self.assertFalse(result[name + '_flag'])
            self.assertEqual(result[name + '_target'], [])
            self.assertNotIn(name, result['executed_checks'])
            self.assertTrue(any(name in s for s in result['skipped_checks']))

    def test_half_cycle_and_equal_io_threshold(self):
        finder = create_critical_path_finder('tempus')
        result = finder.check_critical_path('setup', self.half)
        self.assertTrue(result['helf_cycle_path_flag'])
        self.assertFalse(result['setup_at_same_cycle_flag'])
        self.assertEqual(finder.info['period'], .714)
        result = finder.check_critical_path('setup', self.in2r)
        self.assertFalse(result['IO_delay_flag'])  # .357 == .714 * .5
        self.assertTrue(result['different_clock_source_flag'])
        changed = self.in2r.replace('Input Delay                        0.357', 'Input Delay                        0.358')
        self.assertTrue(finder.check_critical_path('setup', changed)['IO_delay_flag'])

    def test_uncertainty_is_optional_but_must_not_be_duplicated(self):
        without_uncertainty = '\n'.join(
            line for line in self.r2r.splitlines() if 'Uncertainty' not in line
        ) + '\n'
        info = parse_timing(without_uncertainty, mode='setup')
        self.assertEqual(info['uncertainty'], 0.0)
        self.assertIsNone(info['uncertainty_line'])

        parsed = self.parser.parse_path(without_uncertainty, 'setup')
        self.assertEqual(parsed.validation_issues, [])
        finder = create_critical_path_finder('tempus')
        result = finder.check_critical_path('setup', without_uncertainty)
        self.assertFalse(result['large_uncertainty_flag'])

        uncertainty_line = next(
            line for line in self.r2r.splitlines() if 'Uncertainty' in line
        )
        duplicated = self.r2r.replace(uncertainty_line, uncertainty_line + '\n' + uncertainty_line)
        with self.assertRaisesRegex(ValueError, 'expected at most one Uncertainty'):
            parse_timing(duplicated, mode='setup')

    def test_setup_library_value_uses_tempus_summary_not_detail_incr(self):
        finder = create_critical_path_finder('tempus')
        cases = ((self.half, 0.000), (self.in2r, 0.016), (self.r2r, 0.035))
        for report, expected in cases:
            with self.subTest(expected=expected):
                result = finder.check_critical_path(
                    'setup',
                    report,
                    context={'library_threshold': {'sram': {}, 'ip': {}, 'std_cell': 0.05}},
                )
                self.assertAlmostEqual(finder.info['library_setup'], expected)
                self.assertFalse(result['large_library_setup_value_flag'])
                self.assertEqual(result['large_library_setup_value_target'], [])

        matched = finder.check_critical_path(
            'setup',
            self.r2r,
            context={'library_threshold': {'sram': {}, 'ip': {}, 'std_cell': 0.03}},
        )
        self.assertTrue(matched['large_library_setup_value_flag'])
        target = matched['large_library_setup_value_target'][0]
        line = self.r2r.splitlines()[target['line_idx']]
        self.assertIn('- Setup', line)
        self.assertEqual(line[target['start_idx']:target['end_idx']], '0.035')

    def test_new_format_net_arc_annotation_flags_and_cell_roles(self):
        parsed = self.parser.parse_path(self.new_format, 'setup')
        self.assertEqual(parsed.timing_path_detail[0].net, 'CLKIN')
        self.assertEqual(parsed.timing_path_detail[0].annotation_symbol, 'SPEF')
        self.assertEqual(parsed.timing_path_detail[0].flags, '(g)')
        self.assertEqual(parsed.timing_path_detail[1].flags, '(g) C1C2')

        finder = create_critical_path_finder('tempus')
        result = finder.check_critical_path('setup', self.new_format)
        self.assertFalse(result['wrong_rc_annotated_type_flag'])
        self.assertFalse(result['clock_network_ideal_flag'])
        self.assertNotIn('wrong_rc_annotated_type', result['skipped_checks'])
        self.assertNotIn('clock_network_ideal', result['skipped_checks'])
        output_lines = {row['line_idx'] for row in finder.info['rows'] if row['role'] == 'output'}
        self.assertTrue(result['cell_delay_target'])
        self.assertTrue(all(target['line_idx'] in output_lines
                            for target in result['cell_delay_target']))

        wrong_rc = self.new_format.replace('1.000:1.000  SPEF',
                                            '1.000:1.000  DSPF', 1)
        wrong_result = finder.check_critical_path('setup', wrong_rc)
        self.assertTrue(wrong_result['wrong_rc_annotated_type_flag'])
        rc_target = wrong_result['wrong_rc_annotated_type_target'][0]
        rc_line = wrong_rc.splitlines()[rc_target['line_idx']]
        self.assertEqual(rc_line[rc_target['start_idx']:rc_target['end_idx']], 'DSPF')

        # Only extracted/back-annotated SPEF proves that a net arc has real RC.
        # These are valid Tempus annotation values, but they are estimates,
        # simplified models, or delay annotations rather than extracted RC.
        for annotation in ('WLM', 'LumpedRC', 'DlyAssert', 'SDF'):
            with self.subTest(annotation=annotation):
                non_extracted = self.new_format.replace(
                    '1.000:1.000  SPEF', f'1.000:1.000  {annotation}', 1
                )
                non_extracted_result = finder.check_critical_path('setup', non_extracted)
                self.assertTrue(non_extracted_result['wrong_rc_annotated_type_flag'])
                self.assertEqual(
                    finder._last_wrong_rc_annotated_type_state[
                        'wrong_rc_annotated_type_hits'
                    ][0]['rc_source_kind'],
                    'non_extracted',
                )

        ideal = self.new_format.replace('(g) C1C2', '(g) (i) C1C2', 1)
        ideal_result = finder.check_critical_path('setup', ideal)
        self.assertTrue(ideal_result['clock_network_ideal_flag'])
        ideal_target = ideal_result['clock_network_ideal_target'][0]
        ideal_line = ideal.splitlines()[ideal_target['line_idx']]
        self.assertIn('(i)', ideal_line[ideal_target['start_idx']:ideal_target['end_idx']])

    def test_recovery_check_is_setup_mode(self):
        recovery = self.half.replace(
            'Clock Gating Setup Check', 'Recovery Check', 1
        ).replace(
            '- Clock Gating Setup            0.000',
            '- Recovery                      0.019',
            1,
        )
        info = parse_timing(recovery, mode='setup')
        self.assertEqual(info['check_type'], 'recovery')
        self.assertEqual(info['mode'], 'setup')
        self.assertAlmostEqual(info['library_setup'], 0.019)

    def test_hierarchy_boundary_pin_without_location(self):
        info = parse_timing(self.hierarchy_hold, mode='hold')
        boundary = next(row for row in info['rows'] if row['cell'] == 'mercury_cpu')
        self.assertEqual(
            boundary['point'],
            'g_mercury_cpu_3__u_mercury_cpu/DFTCGEN',
        )
        self.assertEqual(boundary['role'], 'input')
        self.assertEqual(boundary['location'], '-')
        self.assertEqual(boundary['incr'], '0.001')

        # Macro/block boundary rows can still carry informational flags even
        # though Tempus prints '-' instead of a physical pin location.
        flagged = self.hierarchy_hold.replace(
            '0.880    -                 -',
            '0.880    -                 (g)',
            1,
        )
        flagged_info = parse_timing(flagged, mode='hold')
        flagged_boundary = next(
            row for row in flagged_info['rows'] if row['cell'] == 'mercury_cpu'
        )
        self.assertEqual(flagged_boundary['flags'], '(g)')

    def test_hold_library_value_uses_tempus_hold_or_removal_summary(self):
        finder = create_critical_path_finder('tempus')
        cases = (
            (self.removal_in2r, 0.123, True, 'Removal'),
            (self.hold_in2r, 0.065, True, 'Hold'),
            (self.hold_r2r, 0.029, False, 'Hold'),
            (self.removal_r2r, 0.101, True, 'Removal'),
        )
        context = {'library_threshold': {'sram': {}, 'ip': {}, 'std_cell': 0.05}}
        for report, expected, expected_flag, label in cases:
            with self.subTest(expected=expected, label=label):
                result = finder.check_critical_path('hold', report, context=context)
                self.assertAlmostEqual(finder.info['library_hold'], expected)
                self.assertEqual(result['large_library_hold_value_flag'], expected_flag)
                targets = result['large_library_hold_value_target']
                self.assertEqual(bool(targets), expected_flag)
                if targets:
                    target = targets[0]
                    line = report.splitlines()[target['line_idx']]
                    self.assertIn('+ ' + label, line)
                    self.assertEqual(
                        line[target['start_idx']:target['end_idx']],
                        f'{expected:.3f}',
                    )

        clock_gating = self.hold_in2r.replace(
            'Hold Check with Pin', 'Clock Gating Hold Check with Pin', 1
        ).replace('+ Hold                          0.065',
                  '+ Clock Gating Hold             0.065', 1)
        result = finder.check_critical_path('hold', clock_gating, context=context)
        self.assertAlmostEqual(finder.info['library_hold'], 0.065)
        self.assertTrue(result['large_library_hold_value_flag'])

    def test_hold_r2r_metrics_and_finder(self):
        result = self.parser.parse_path(self.hold_r2r, 'hold')
        for key, expected in dict(
            launch_latency=.472,
            capture_latency=.595,
            data_latency=.052,
            clock_skew=.123,
            slack=-.008,
            arrival_time=.587,
            required_time=.586,
        ).items():
            self.assertAlmostEqual(getattr(result, key), expected, msg=key)
        self.assertIsNone(result.slack_no_derate)
        self.assertEqual(result.validation_issues, [])

        finder = create_critical_path_finder('tempus')
        flags = finder.check_critical_path('hold', self.hold_r2r)
        self.assertFalse(flags['hold_at_different_cycle_flag'])
        self.assertTrue(flags['latest_common_point_flag'])
        self.assertFalse(flags['large_library_hold_value_flag'])
        self.assertTrue(flags['large_uncertainty_flag'])
        self.assertIn('large_uncertainty', flags['executed_checks'])
        self.assertNotIn('IO_delay', flags['executed_checks'])
        self.assertTrue(any('IO_delay' in value for value in flags['skipped_checks']))

        with_clock = finder.check_critical_path(
            'hold',
            self.hold_in2r,
            context={
                'process_number': 12,
                'clock_info': {
                    'clk': {'period': .714},
                    'VCLK': {'period': .714},
                },
            },
        )
        self.assertIn('IO_delay', with_clock['executed_checks'])
        self.assertFalse(with_clock['IO_delay_flag'])  # Input Delay is 0.000.
        self.assertFalse(any('IO_delay' in value for value in with_clock['skipped_checks']))

    def test_macro_beginpoint_uses_connected_previous_output_as_launch_reference(self):
        """A macro can expose internal clock arcs before its data output arc."""
        info = parse_timing(self.hold_r2r, 'hold')
        start_index = next(i for i, row in enumerate(info['rows'])
                           if row['point'] == info['start'])
        reference = info['rows'][start_index - 1]
        self.assertEqual(reference['role'], 'input')
        lines = self.hold_r2r.splitlines()
        start, end = reference['spans']['arc']
        # Model Path 1045: an internal macro output names the input point of
        # the following Beginpoint arc.
        replacement = 'CLK_INTERNAL ^ -> CP ^'
        line = lines[reference['line_idx']]
        lines[reference['line_idx']] = line[:start] + replacement + line[end:]
        report = '\n'.join(lines) + '\n'
        parsed = parse_timing(report, 'hold')
        self.assertEqual(parsed['launch_clock_rows'][-1]['role'], 'output')
        self.assertEqual(parsed['launch_clock_rows'][-1]['point'],
                         reference['instance'] + '/CP')
        result = self.parser.parse_path(report, 'hold')
        self.assertAlmostEqual(result.launch_latency, .472)
        self.assertAlmostEqual(result.data_latency, .052)
        startpoint = next(row for row in result.timing_path_detail
                          if row.point == result.start_point_pin)
        self.assertEqual(startpoint.incr, '0.061')  # Macro CP-to-Q cell delay.

    def test_hold_input_and_removal_are_hold_mode(self):
        hold = self.parser.parse_path(self.hold_in2r, 'hold')
        removal = self.parser.parse_path(self.removal_in2r, 'hold')
        self.assertEqual(hold.launch_latency, 0)
        self.assertEqual(removal.launch_latency, 0)
        self.assertAlmostEqual(hold.data_latency, .030)
        self.assertAlmostEqual(removal.data_latency, .035)
        self.assertEqual(parse_timing(self.hold_in2r, mode='hold')['check_type'], 'hold')
        self.assertEqual(parse_timing(self.removal_in2r, mode='hold')['check_type'], 'removal')

        removal_r2r = self.parser.parse_path(self.removal_r2r, 'hold')
        self.assertAlmostEqual(removal_r2r.launch_latency, .466)
        self.assertAlmostEqual(removal_r2r.capture_latency, .643)
        self.assertAlmostEqual(removal_r2r.data_latency, .176)

    def test_hold_early_external_delay_is_r2out_from_path_structure(self):
        result = self.parser.parse_path(self.hold_r2out, 'hold')
        self.assertEqual(
            result.start_point_pin,
            'u_mercury_noram/u_mercury_biu/u_mercury_biu_data_write_buffers/wbuf_last_reg/Q',
        )
        self.assertEqual(result.end_point, 'biu_dw_last_o')
        self.assertEqual(result.end_point_pin, 'biu_dw_last_o')
        self.assertAlmostEqual(result.launch_latency, .397)
        self.assertEqual(result.capture_latency, 0)
        self.assertAlmostEqual(result.data_latency, .061)
        self.assertAlmostEqual(result.arrival_time, .504)
        self.assertAlmostEqual(result.required_time, .605)
        self.assertAlmostEqual(result.slack, -.101)
        self.assertEqual(result.validation_issues, [])
        self.assertEqual(result.timing_path_detail[-1].point, 'biu_dw_last_o')
        self.assertEqual(result.timing_path_detail[-1].data_type, 'data_path')

        info = parse_timing(self.hold_r2out, mode='hold')
        self.assertEqual(info['kind'], 'reg2out')
        self.assertEqual(info['check_type'], 'early_external')
        self.assertEqual(info['io_delays'], [(9, 0.0)])

    def test_setup_late_external_delay_is_r2out(self):
        result = self.parser.parse_path(self.setup_r2out, 'setup')
        info = parse_timing(self.setup_r2out, mode='setup')
        self.assertEqual(info['kind'], 'reg2out')
        self.assertEqual(info['check_type'], 'late_external')
        self.assertEqual(result.end_point, 'stb_wfx_ready_o')
        self.assertEqual(result.end_point_pin, 'stb_wfx_ready_o')
        self.assertEqual(result.capture_latency, 0)
        self.assertAlmostEqual(result.arrival_time, 1.088)
        self.assertAlmostEqual(result.required_time, 1.084)
        self.assertAlmostEqual(result.slack, -.005)
        self.assertEqual(info['io_delays'], [(9, .178)])
        self.assertEqual(result.validation_issues, [])

    def test_tempus_sta_golden_regression(self):
        golden_path = Path(__file__).parent / 'golden/tempus_sta_golden.json'
        golden = json.loads(golden_path.read_text())
        self.assertEqual(golden['review_status'], 'approved_expected_values')
        comparison = SAMPLES
        for case in golden['cases']:
            with self.subTest(source=case['source']):
                base = Path(__file__).parent if case.get('fixture_dir') else comparison
                source = base / case.get('fixture_dir', '') / case['source']
                raw = source.read_text()
                result = self.parser.parse_path(raw, case['mode'])
                info = parse_timing(raw, case['mode'])
                self.assertEqual(info['kind'], case['kind'])
                self.assertEqual(info['check_type'], case['check_type'])
                for key, expected in case['expected'].items():
                    actual = len(result.timing_path_detail) if key == 'detail_rows' else getattr(result, key)
                    if isinstance(expected, float):
                        self.assertAlmostEqual(actual, expected, msg=f"{case['source']}:{key}")
                    else:
                        self.assertEqual(actual, expected, f"{case['source']}:{key}")

    def test_tempus_mode_must_match_report_check_type(self):
        with self.assertRaisesRegex(ValueError, 'does not match mode'):
            self.parser.parse_path(self.hold_r2r, 'setup')
        with self.assertRaisesRegex(ValueError, 'does not match mode'):
            self.parser.parse_path(self.r2r, 'hold')

    def test_delta_highlights_actual_column(self):
        finder = create_critical_path_finder('tempus')
        result = finder.check_critical_path('setup', self.r2r)
        self.assertTrue(result['delta_delay_flag'])
        lines = finder.build_display_text(self.r2r).splitlines()
        for t in result['delta_delay_target']:
            self.assertEqual(lines[t['line_idx']][t['start_idx']:t['end_idx']], t['text'])
            self.assertEqual(t['text'], parse_timing(finder.build_display_text(self.r2r))['rows'][
                next(i for i,r in enumerate(finder.info['rows']) if r['line_idx'] == t['line_idx'])]['delta'])

    def test_missing_arrival_fails_without_skipping_point(self):
        row = next(line for line in self.r2r.splitlines() if 'CLK ^ -> Q[22] ^' in line)
        damaged = self.r2r.replace(row, row.replace('0.636', '-'))
        with self.assertRaisesRegex(ValueError, 'Arrival Time'):
            self.parser.parse_path(damaged)

    def test_missing_pin_mapping_and_summary_fail(self):
        with self.assertRaisesRegex(ValueError, 'Slack Time'):
            self.parser.parse_path(self.r2r.replace('= Slack Time ', '= Something Else '))
        with self.assertRaisesRegex(ValueError, 'cannot recover pin'):
            self.parser.parse_path(self.r2r.replace('I ^ -> Z ^', 'BROKEN', 1))

    def test_misaligned_header_and_nonfinite_detail_fail(self):
        # Editing only the first header line changes its widths without moving
        # the lower header lines or row values; this is not a valid reorder.
        with self.assertRaisesRegex(ValueError, 'missing timing columns'):
            self.parser.parse_path(self.r2r.replace('Fanout  Load', 'Load    Fanout', 1))
        info = parse_timing(self.r2r)
        row = info['rows'][2]
        lines = self.r2r.splitlines()
        start, end = row['spans']['trans']
        line = lines[row['line_idx']]
        lines[row['line_idx']] = line[:start] + 'NaN' + line[end:]
        with self.assertRaisesRegex(ValueError, 'trans'):
            self.parser.parse_path('\n'.join(lines))

    def test_batching_is_bounded_and_last_batch_written(self):
        from unittest.mock import patch
        sizes = []
        class Sink:
            def insert_timing_paths_bulk(self, rows): sizes.append(len(rows))
        with patch.object(self.parser, 'iter_paths', return_value=(self.r2r for _ in range(205))):
            self.assertEqual(self.parser.parse_file('setup.rpt', 1, 1, {'top': 1}, Sink(), 'setup'), 205)
        self.assertEqual(sizes, [100, 100, 5])

    def test_gzip_stream_and_limit(self):
        class Sink:
            def __init__(self): self.rows = []
            def insert_timing_paths_bulk(self, rows): self.rows.extend(rows)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'setup.rpt.gz'
            with gzip.open(path, 'wt') as stream:
                stream.write(self.r2r + '\n' + self.in2r)
            sink = Sink()
            self.assertEqual(self.parser.parse_file(path, 1, 1, {'top': 1}, sink, 'setup', 1), 1)
            self.assertEqual(len(sink.rows), 1)

    def test_flow_selects_tempus_sta_and_drv_in_workers(self):
        flow = create_flow_control('tempus', {}, None)
        self.assertIsInstance(flow._build_parser_by_type('STA', {}), Tempus_STAParser)
        hold_flow = create_flow_control('tempus', {}, None, {'hold': ['hold.rpt']})
        self.assertIsInstance(hold_flow, type(flow))
        drv_flow = create_flow_control(
            'tempus', {}, None, {'setup': []},
            {'capacitance': ['cap.rpt'], 'clock_transition': ['clock.rpt']},
        )
        self.assertIsInstance(drv_flow._build_parser_by_type('DRV', {}), Tempus_DRVParser)
        with self.assertRaisesRegex(ValueError, 'not implemented'):
            create_flow_control('tempus', {}, None, {'setup': []}, {'noise_at_source': ['noise.rpt']})

    def test_tempus_drv_transition_and_capacitance_contracts(self):
        parser = Tempus_DRVParser()
        raw = (
            'Pin Name Required Actual Slack\n'
            'u_top/u1/A1 0.114 0.188 -0.074\n'
        )
        transition = list(parser.parse_transition(raw, 'data_transition'))[0]
        self.assertEqual(transition.nid, 0)
        self.assertEqual(transition.violation_pin, 'u_top/u1/A1')
        self.assertIsNone(transition.drive_pin)
        self.assertIsNone(transition.drive_cell)
        self.assertIsNone(transition.violation_cell)
        self.assertAlmostEqual(transition.max_tr, .114)
        self.assertAlmostEqual(transition.worst_tr, .188)
        self.assertAlmostEqual(transition.slack, -.074)

        cap = list(parser.parse_capacitance('u_top/tie/ZN 0.021 0.022 -0.001'))[0]
        self.assertEqual(cap.cid, 0)
        self.assertEqual(cap.pin, 'u_top/tie/ZN')
        self.assertAlmostEqual(cap.require_cap, .021)
        self.assertAlmostEqual(cap.actual_cap, .022)

    def test_tempus_drv_db_preserves_unavailable_transition_fields_as_null(self):
        with tempfile.TemporaryDirectory() as temp:
            db = DBManager(str(Path(temp) / 'drv.db'))
            version = db.insert_or_get_version('test', temp, 12)
            db.insert_block_mapping(version, {})
            view = db.get_or_create_view(version, '001')
            block = db.get_block_id_map(version)['top']
            db.insert_data_transition_bulk([{
                'version_id': version, 'view_id': view, 'nid': 0, 'block_id': block,
                'drive_pin': None, 'drive_cell': None,
                'violation_pin': 'u_top/u1/A1', 'violation_cell': None,
                'max_tr': .114, 'worst_tr': .188, 'slack': -.074,
            }])
            row = db.conn.execute(
                'SELECT drive_pin_id,drive_cell_id,violation_pin_id,violation_cell_id '
                'FROM data_transition'
            ).fetchone()
            self.assertIsNone(row[0])
            self.assertIsNone(row[1])
            self.assertIsNotNone(row[2])
            self.assertIsNone(row[3])
            self.assertEqual(
                db.conn.execute('SELECT value FROM string_pool WHERE id=?', (row[2],)).fetchone()[0],
                'u_top/u1/A1',
            )
            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM string_pool WHERE value='None'").fetchone()[0], 0)
            db.conn.close()

    def test_primetime_missing_no_derate_still_fails(self):
        with self.assertRaisesRegex(ValueError, 'slack_no_derate'):
            _required_timing_float({'slack_no_derate': None}, 'slack_no_derate')
        self.assertIsNone(_required_timing_float({'report_type': 'tempus', 'slack_no_derate': None}, 'slack_no_derate'))

    def seed(self, db, raw=None, primetime=False):
        version = db.insert_or_get_version('test', '/tmp', 12)
        db.insert_block_mapping(version, {})
        view = db.get_or_create_view(version, '001')
        block = db.get_block_id_map(version)['top']
        parser = PrimeTime_STAParser() if primetime else self.parser
        record = parser.run_process(raw or self.r2r, 'setup', version, view, block)
        db.insert_timing_paths_bulk([record])
        db.execute_refresh_level_tables()

    def test_db_null_survives_aggregation_and_gui_read(self):
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / 'report.db')
            db = DBManager(path)
            self.seed(db)
            self.assertEqual(db.conn.execute('SELECT slack_no_derate FROM timing_path').fetchone(), (None,))
            row = db.conn.execute('SELECT version_id,view_id,block_id,mode,gid,pid FROM level3_paths').fetchone()
            repo = StaReportRepository(path)
            item = repo.get_level3_path(*row)
            self.assertIsNone(item.slack_no_derate)
            self.assertEqual(repo.format_metric(item.slack_no_derate, 'wns'), '-')
            self.assertEqual(db.conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            db.conn.close()

    def test_gui_null_cell_renders_without_pass_color(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6 import QtWidgets
        from path_checker_gui_pyside6.main.views.level3_view import Level3View
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / 'report.db')
            db = DBManager(path)
            self.seed(db)
            route = db.conn.execute('SELECT version_id,view_id,block_id,mode,gid FROM level3_paths').fetchone()
            view = Level3View(StaReportRepository(path), *route)
            table = view.findChild(QtWidgets.QTableWidget)
            self.assertEqual(table.item(0, 7).text(), '-')
            self.assertNotEqual(table.item(0, 7).foreground(), table.item(0, 8).foreground())
            view.close()
            app.processEvents()
            db.conn.close()

    def test_html_and_standalone_finder_on_pooled_schema(self):
        from sta_report_parser.main.critical_path_finder_launcher import CriticalPathFinderLauncher
        from sta_report_parser.main.gen_html import DBHTMLGenerator
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / 'report.db')
            db = DBManager(path)
            self.seed(db)
            path_id = db.conn.execute('SELECT id FROM timing_path').fetchone()[0]
            db.conn.close()
            launcher = CriticalPathFinderLauncher(init_config={'report_type': 'tempus', 'db_output_path': path})
            launcher.rerun_timing_path(path_id)
            stored = launcher.db_manager.conn.execute('SELECT latest_common_point_flag FROM critical_path_finder').fetchone()[0]
            self.assertEqual(stored, 1)
            launcher.db_manager.conn.close()
            out = str(Path(temp) / 'html')
            generator = DBHTMLGenerator(out, path)
            generator.report_type = 'tempus'
            generator.generate_all()
            html = '\n'.join(p.read_text() for p in Path(out).rglob('*.html'))
            self.assertIn('CTS_cfh_inv_00026/ZN', html)
            self.assertIn('Slack (No Derate)', html)

    def test_hold_standalone_finder_reloads_same_view_clock_period(self):
        from sta_report_parser.main.critical_path_finder_launcher import CriticalPathFinderLauncher
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            report = root / '007' / 'reports' / 'all_violators_hold_full_clock.rpt'
            clocks = root / '007' / 'rpts' / 'all_clocks.rpt'
            report.parent.mkdir(parents=True)
            clocks.parent.mkdir(parents=True)
            raw = self.hold_in2r.replace(
                'Input Delay                        0.000',
                'Input Delay                        0.400',
            )
            report.write_text(raw)
            clocks.write_text(
                'Clock  Source  Period  Lead  Trail  Generated  Propagated\n'
                'VCLK   -       0.714   0.000 0.357  n          n\n'
                'clk    clk     0.714   0.000 0.357  n          y\n'
            )
            db_path = str(root / 'report.db')
            db = DBManager(db_path)
            version = db.insert_or_get_version('test', str(root), 12)
            db.insert_block_mapping(version, {})
            view = db.get_or_create_view(version, '007')
            block = db.get_block_id_map(version)['top']
            record = self.parser.run_process(raw, 'hold', version, view, block)
            db.insert_timing_paths_bulk([record])
            path_id = db.conn.execute('SELECT id FROM timing_path').fetchone()[0]
            db.register_parser_file(version, view, 'hold', str(report))
            db.conn.close()

            launcher = CriticalPathFinderLauncher(
                init_config={'report_type': 'tempus', 'db_output_path': db_path}
            )
            launcher.rerun_timing_path(path_id)
            stored = launcher.db_manager.conn.execute(
                'SELECT IO_delay_flag FROM critical_path_finder WHERE timing_path_id = ?',
                (path_id,),
            ).fetchone()[0]
            self.assertEqual(stored, 1)  # 0.400 > 0.714 * 0.5
            launcher.db_manager.conn.close()

    def test_old_db_migration_preserves_data_indexes_and_foreign_keys(self):
        with tempfile.TemporaryDirectory() as temp:
            db = DBManager(str(Path(temp) / 'source.db'))
            pt = (Path(__file__).parent / 'fixtures/primetime_reg2out_location.rpt').read_text()
            self.seed(db, pt, primetime=True)
            db.create_post_indexes()
            db.conn.execute("UPDATE sqlite_sequence SET seq=1000 WHERE name='timing_path'")
            old_metrics = db.conn.execute('SELECT id, slack, slack_no_derate FROM timing_path').fetchall()
            old_details = db.conn.execute('SELECT * FROM timing_path_detail').fetchall()
            old_indexes = db.conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name").fetchall()
            dump = '\n'.join(db.conn.iterdump()).replace('REAL DEFAULT NULL', 'REAL NOT NULL DEFAULT 0.0')
            db.conn.close()
            path = str(Path(temp) / 'old.db')
            with sqlite3.connect(path) as old:
                old.executescript(dump)
                self.assertTrue(next(r[3] for r in old.execute('PRAGMA table_info(timing_path)') if r[1]=='slack_no_derate'))
            upgraded = DBManager(path)
            self.assertEqual(upgraded.conn.execute('SELECT id, slack, slack_no_derate FROM timing_path').fetchall(), old_metrics)
            self.assertEqual(upgraded.conn.execute('SELECT * FROM timing_path_detail').fetchall(), old_details)
            new_indexes = upgraded.conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name").fetchall()
            self.assertTrue(set(old_indexes).issubset(new_indexes))
            self.assertEqual(upgraded.conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(upgraded.conn.execute("SELECT seq FROM sqlite_sequence WHERE name='timing_path'").fetchone()[0], 1000)
            for table in ('timing_path', 'level3_paths'):
                self.assertFalse(next(r[3] for r in upgraded.conn.execute(f'PRAGMA table_info({table})') if r[1]=='slack_no_derate'))
            upgraded.conn.close()
            reopened = DBManager(path)
            self.assertEqual(reopened.conn.execute('SELECT id, slack, slack_no_derate FROM timing_path').fetchall(), old_metrics)
            reopened.conn.close()


if __name__ == '__main__':
    unittest.main()
