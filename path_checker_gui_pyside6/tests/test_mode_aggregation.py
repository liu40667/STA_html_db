"""Mode-specific WNS must ignore absent modes, but retain MET and zero slack."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from sta_report_parser.main.db.DBManager import DBManager
from path_checker_gui_pyside6.main.repository import StaReportRepository


class ModeAggregationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'test.db'
        self.db = DBManager(str(self.path), enable_wal=False)
        self.addCleanup(lambda: self.db.conn.close())
        self.db.conn.executescript("""
            INSERT INTO basic_info(version_id, version_name, parser_path) VALUES (1,'A',''),(2,'B','');
            INSERT INTO view_info(view_id,version_id,view_name) VALUES (1,1,'001'),(2,1,'002'),(3,2,'003');
            INSERT INTO block_mapping(block_id,version_id,block_key) VALUES (1,1,'top'),(2,1,'core'),(3,2,'top');
            INSERT INTO string_pool(id,value) VALUES (1,'clk');
        """)
        self.insert(1, 1, 1, 'setup', .1, 'MET')
        self.insert(1, 2, 1, 'hold', -.2, 'VIOLATED')
        self.insert(1, 2, 2, 'hold', -.3, 'VIOLATED')
        self.insert(2, 3, 3, 'setup', .7, 'MET')
        self.db.conn.commit()
        self.db.execute_refresh_level_tables()
        self.repo = StaReportRepository(self.path)

    def insert(self, version, view, block, mode, slack, status):
        self.db.conn.execute("""INSERT INTO timing_path
            (version_id,view_id,block_id,mode,slack,status,launch_clock_id,capture_clock_id,start_point_id,end_point_id,start_point_pin_id,end_point_pin_id)
            VALUES (?,?,?,?,?,?,1,1,1,1,1,1)""", (version,view,block,mode,slack,status))

    def test_positive_setup_excludes_hold_only_rows_and_blocks(self):
        self.assertEqual(self.db.conn.execute(
            'SELECT setup_wns,hold_wns FROM level0_summary WHERE version_id=1 AND block_id=1'
        ).fetchone(), (.1,-.2))
        summary = self.repo._get_block_summary(1)
        self.assertEqual(summary['top']['setup_wns'], .1)
        overall = self.repo._get_aggregate_item(summary, 'all')
        self.assertEqual(overall['setup_wns'], .1)
        self.assertEqual(overall['hold_wns'], -.3)
        self.assertEqual(overall['setup_cnt'], 0)  # MET is present, not absent.
        self.assertTrue(summary['top']['setup_present'])
        self.assertFalse(summary['core']['setup_present'])
        per_view = self.repo._get_view_block_summary(1)
        self.assertFalse(per_view[2]['top']['setup_present'])

    def test_real_zero_is_included_and_scoped_refresh_preserves_b(self):
        before = self.db.conn.execute('SELECT * FROM level0_summary WHERE version_id=2').fetchall()
        self.insert(1,1,1,'setup',0,'MET')
        self.db.conn.commit()
        self.db.execute_refresh_level_tables(1)
        self.assertEqual(self.repo._get_block_summary(1)['top']['setup_wns'], 0)
        self.assertEqual(before, self.db.conn.execute('SELECT * FROM level0_summary WHERE version_id=2').fetchall())
        self.assertEqual(self.db.conn.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_hold_positive_excludes_setup_only_rows(self):
        self.db.conn.execute("UPDATE timing_path SET slack=.4,status='MET' WHERE mode='hold'")
        self.db.conn.commit()
        self.db.execute_refresh_level_tables(1)
        self.assertEqual(self.repo._get_block_summary(1)['top']['hold_wns'], .4)
        self.assertEqual(self.db.conn.execute('SELECT hold_wns FROM level0_summary WHERE block_id=1').fetchone()[0], .4)

    def test_legacy_read_and_migration(self):
        self.db.conn.execute('DROP VIEW level1_totals')
        for mode in ('setup','hold'):
            self.db.conn.execute(f'ALTER TABLE level1_summary DROP COLUMN {mode}_path_count')
        self.db.conn.execute('UPDATE level0_summary SET setup_wns=0 WHERE version_id=1')
        self.db.conn.commit()
        # Read-only GUI compatibility does not mistake absent mode for zero.
        self.assertEqual(self.repo._get_block_summary(1)['top']['setup_wns'], .1)
        self.db._migrate_level1_mode_presence()
        self.assertEqual(self.db.conn.execute('SELECT setup_wns FROM level0_summary WHERE block_id=1').fetchone()[0], .1)
        self.assertEqual(self.db.conn.execute('SELECT setup_path_count,hold_path_count FROM level1_summary WHERE view_id=1').fetchone(), (1,0))
        self.db._migrate_level1_mode_presence()  # Idempotent.
        self.assertEqual(self.repo._get_aggregate_item(self.repo._get_block_summary(1),'all')['setup_wns'], .1)


if __name__ == '__main__':
    unittest.main()
