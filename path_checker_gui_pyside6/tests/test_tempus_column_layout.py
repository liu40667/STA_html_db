"""Column movement coverage using the user's 11-screenshot Path 1 transcription."""
import re
import tempfile
import unittest
from pathlib import Path

from sta_report_parser.main.parser_model.tempus.timing_parser import parse_timing
from sta_report_parser.main.parser_model.tempus.Tempus_STAParser import Tempus_STAParser
from sta_report_parser.main.critical_path_finder import create_critical_path_finder

SOURCE = Path(__file__).parent / 'fixtures/tempus_view025_path1_recovery_generated_clock.rpt'


def rearrange(text, position=16, value='', order=None, remove=None, flags=None):
    """Reformat source text, not parsed model values; preserve row count and indices."""
    lines = text.splitlines()
    for index, line in enumerate(lines[:]):
        if not line.lstrip().startswith('Instance '):
            continue
        starts = [m.start() for m in re.finditer(r'\S.*?(?=\s{2,}|$)', line)]
        def cells(raw):
            return [raw[start:starts[j + 1] if j + 1 < len(starts) else None].strip()
                    for j, start in enumerate(starts)]
        headings = [cells(lines[index + j]) for j in range(3)]
        end = index + 4
        while set(lines[end].strip()) != {'-'}:
            end += 1
        body = [cells(raw) for raw in lines[index + 4:end]]
        if flags is not None:
            for row in body:
                row[15] = flags
        # Remove the original additional column before inserting it elsewhere.
        count = 16
        indices = list(range(count)) if order is None else order
        if remove is not None:
            indices = [j for j in indices if j != remove]
        matrix = [[r[j] for j in indices] for r in headings + body]
        for j, r in enumerate(matrix):
            if position is not None:
                r.insert(position, ('Generated Clock', 'Adjustment', '')[j] if j < 3 else value)
        widths = [max(len(r[j]) for r in matrix) for j in range(len(matrix[0]))]
        formatted = ['      ' + '  '.join(v.ljust(w) for v, w in zip(r, widths)).rstrip()
                     for r in matrix]
        lines[index:index + 3] = formatted[:3]
        lines[index + 4:end] = formatted[3:]
    return '\n'.join(lines) + '\n'


def values(info):
    return {**info, 'rows': [{k: v for k, v in r.items() if k != 'spans'} for r in info['rows']],
            'launch_clock_rows': [{k: v for k, v in r.items() if k != 'spans'} for r in info['launch_clock_rows']],
            'capture_clock_rows': [{k: v for k, v in r.items() if k != 'spans'} for r in info['capture_clock_rows']]}


class TempusColumnLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text()
        cls.baseline = parse_timing(cls.source, 'setup')

    def test_full_user_path_and_db_record(self):
        info = self.baseline
        self.assertEqual(len(info['rows']), 123)
        self.assertEqual(len(info['capture_clock_rows']), 55)
        self.assertEqual(info['uncertainty'], 0)
        self.assertEqual(info['slack'], -0.230)
        self.assertEqual(info['required'], 2.569)
        self.assertEqual(info['arrival'], 2.814)
        self.assertEqual(info['capture_latency'], 0.574)
        boundary = next(r for r in info['rows'] if r['arc'] == 'clk_out ^')
        self.assertEqual(boundary['flags'], '(g)')
        self.assertEqual(boundary['location'], '-')
        self.assertEqual(boundary['path'], '0.345')
        self.assertEqual(boundary['annotation_symbol'], 'SPEF')
        record = Tempus_STAParser().run_process(self.source, 'setup', 1, 25, 1)
        self.assertEqual(record['slack'], -0.230)
        self.assertEqual(len(record['timing_path_detail']), 123)
        class Sink:
            def __init__(self):
                self.records = []
            def insert_timing_paths_bulk(self, records):
                self.records.extend(records)
        sink = Sink()
        self.assertEqual(Tempus_STAParser().parse_file(
            SOURCE, 1, 25, {'top': 1}, sink, 'setup'), 1)
        self.assertEqual(sink.records, [record])

    def test_extra_column_every_boundary_with_value_blank_and_dash(self):
        # 17 boundaries (15 internal + both ends), each on both path tables.
        for pos in range(17):
            for value in ('core_clk_phy Adj. = 0.123', '', '-'):
                with self.subTest(position=pos, value=value):
                    text = rearrange(self.source, pos, value)
                    with self.assertLogs(level='WARNING') as logs:
                        actual = parse_timing(text, 'setup')
                    self.assertTrue(any('Generated Clock Adjustment' in x for x in logs.output))
                    self.assertEqual(values(actual), values(self.baseline))
                    for row in actual['rows']:
                        for key, (start, end) in row['spans'].items():
                            self.assertEqual(text.splitlines()[row['line_idx']][start:end], row[key])
                    finder = create_critical_path_finder('tempus')
                    result = finder.check_critical_path('setup', text)
                    reference = finder.check_critical_path('setup', self.source)
                    self.assertEqual({k:v for k,v in result.items() if k.endswith('_flag')},
                                     {k:v for k,v in reference.items() if k.endswith('_flag')})

    def test_known_columns_reordered_including_repeated_retime_headers(self):
        orders = [list(reversed(range(16))), [*range(8), 9, 8, *range(10, 16)]]
        for order in orders:
            for position in (None, 5):
                with self.subTest(order=order, position=position):
                    self.assertEqual(values(parse_timing(rearrange(self.source, position, '999', order), 'setup')),
                                     values(self.baseline))

    def test_documented_flags_stay_inside_their_column(self):
        # Put an ideal-looking token in the adjacent, ignored column. It must
        # never become a Flags value, including when Flags itself is empty.
        for flag in ('(i)', '(P)', '(p)', '(b)', 'C1C2', 'C1CN', '(U,P) (g)', '-', ''):
            with self.subTest(flag=flag):
                text = rearrange(self.source, 16, '(i)', flags=flag)
                lines = text.splitlines()
                actual = parse_timing(text, 'setup')
                self.assertEqual([r['flags'] for r in actual['rows']], [flag] * 123)
                result = create_critical_path_finder('tempus').check_critical_path('setup', text)
                self.assertEqual(bool(result['clock_network_ideal_flag']), flag == '(i)')
                for row in actual['rows']:
                    start, end = row['spans']['flags']
                    self.assertEqual(lines[row['line_idx']][start:end], flag)

    def test_missing_and_duplicate_known_columns_fail(self):
        with self.assertRaisesRegex(ValueError, 'missing timing columns: path'):
            parse_timing(rearrange(self.source, remove=10), 'setup')
        with self.assertRaisesRegex(ValueError, 'duplicate timing column Arrival Time'):
            parse_timing(rearrange(self.source, order=[*range(16), 10]), 'setup')

    def test_explanations_keep_all_points_and_original_coordinates(self):
        insertion = self.baseline['rows'][3]['line_idx']
        for note in ('Note: additional report information', '# extra comment 123.456', '',
                     'Warning: additional analysis information'):
            with self.subTest(note=note):
                lines = self.source.splitlines()
                lines.insert(insertion, note)
                text = '\n'.join(lines) + '\n'
                with self.assertLogs(level='WARNING') as logs:
                    actual = parse_timing(text, 'setup')
                self.assertTrue(any('Path=1' in x and 'view=view_025_setup' in x
                                    and repr(note) in x for x in logs.output))
                self.assertEqual(len(actual['rows']), 123)
                for expected, row in zip(self.baseline['rows'], actual['rows']):
                    self.assertEqual({k:v for k,v in expected.items() if k != 'line_idx'},
                                     {k:v for k,v in row.items() if k != 'line_idx'})
                    self.assertEqual(row['line_idx'], expected['line_idx'] + (expected['line_idx'] >= insertion))
                    for key, (start, end) in row['spans'].items():
                        self.assertEqual(lines[row['line_idx']][start:end], row[key])
                parsed = Tempus_STAParser().parse_path(text, 'setup')
                self.assertIn(note, parsed.raw_timing_path.splitlines())
                self.assertEqual(parsed.raw_timing_path.splitlines(), text.splitlines())
                result = create_critical_path_finder('tempus').check_critical_path('setup', text)
                reference = create_critical_path_finder('tempus').check_critical_path('setup', self.source)
                for key in reference:
                    if key.endswith('_flag'):
                        self.assertEqual(result[key], reference[key])
                    if key.endswith('_target'):
                        for target, old in zip(result[key], reference[key]):
                            if 'line_idx' in old:
                                self.assertEqual(target['line_idx'], old['line_idx'] + (old['line_idx'] >= insertion))

    def test_incomplete_timing_point_logs_source_and_does_not_bridge_delay(self):
        row = self.baseline['rows'][3]
        start, end = row['spans']['path']
        lines = self.source.splitlines()
        original = lines[row['line_idx']]
        lines[row['line_idx']] = original[:start] + ' ' * (end-start) + original[end:]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'all_violators_setup_full_clock.rpt'
            path.write_text('\n'.join(lines) + '\n')
            from unittest.mock import Mock
            sink = Mock()
            with self.assertLogs(level='ERROR') as logs:
                with self.assertRaisesRegex(ValueError, 'Arrival Time|missing path'):
                    Tempus_STAParser().parse_file(path, 1, 25, {'top': 1}, sink, 'setup')
            message = '\n'.join(logs.output)
            for value in (str(path), 'view=view_025_setup', 'Path=1',
                          f"line={row['line_idx'] + 1}", repr(lines[row['line_idx']])):
                self.assertIn(value, message)
            sink.insert_timing_paths_bulk.assert_not_called()

    def test_ambiguous_unknown_row_is_not_silently_dropped(self):
        lines = self.source.splitlines()
        lines.insert(self.baseline['rows'][3]['line_idx'], '      unknown_instance unknown_cell')
        with self.assertLogs(level='ERROR'):
            with self.assertRaises(ValueError):
                parse_timing('\n'.join(lines), 'setup')


if __name__ == '__main__':
    unittest.main()
