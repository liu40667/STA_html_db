import sqlite3
import tempfile
import unittest
from pathlib import Path

from fp_shape_parser.main.parser_model.fp_shape_parser import FPShapeParser


class FPShapeImportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / 'report.db'
        self.parser = FPShapeParser(db_path=str(self.db_path))

    def rows(self):
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute('SELECT * FROM fp_shape ORDER BY design_name, version_name, item').fetchall()

    def test_import_and_rerun_b_preserve_a_and_other_design(self):
        preserved = [('chip', 'A', 'u1', 1., 2., 3., 4.),
                     ('other', 'B', 'u1', 5., 6., 7., 8.)]
        self.parser.insert_db(preserved)
        old_b = [('chip', 'B', 'obsolete', 0., 0., 1., 1.)]
        self.parser.insert_db(old_b)
        self.assertEqual(self.rows(), sorted(preserved + old_b))
        new_b = [('chip', 'B', 'u1', 10., 20., 30., 40.)]
        for _ in range(2):
            self.assertEqual(self.parser.insert_db(new_b), 1)
            self.assertEqual(self.rows(), sorted(preserved + new_b))

    def test_empty_import_preserves_existing_data(self):
        original = [('chip', 'A', 'u1', 1., 2., 3., 4.)]
        self.parser.insert_db(original)
        self.assertEqual(self.parser.insert_db([]), 0)
        self.assertEqual(self.rows(), original)

    def test_failed_replacement_rolls_back(self):
        original = [('chip', version, 'u1', 1., 2., 3., 4.) for version in ('A', 'B')]
        self.parser.insert_db(original)
        invalid = [('chip', 'B', 'duplicate', 10., 20., 30., 40.)] * 2
        with self.assertRaises(sqlite3.IntegrityError):
            self.parser.insert_db(invalid)
        self.assertEqual(self.rows(), original)


if __name__ == '__main__':
    unittest.main()
