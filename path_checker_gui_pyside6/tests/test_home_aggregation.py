import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from path_checker_gui_pyside6.tests.test_mode_aggregation import ModeAggregationTests
from sta_report_parser.main.db.DBManager import DBManager
from path_checker_gui_pyside6.main.repository import StaReportRepository


class HomeAggregationTests(ModeAggregationTests):
    def test_groups_all_and_old_level1_totals(self):
        self.db.conn.execute("UPDATE timing_path SET path_group='reg2reg'")
        self.insert(1,1,1,'setup',-.5,'VIOLATED')
        self.db.conn.execute("UPDATE timing_path SET path_group='custom' WHERE path_group=''")
        self.db.conn.commit()
        self.db.refresh_home_summaries(1)
        records = self.repo.get_home_path_groups(1,'top')
        self.assertEqual({r.path_group for r in records}, {'reg2reg','custom'})
        custom = next(r for r in records if r.path_group == 'custom')
        self.assertEqual((custom.wns,custom.tns,custom.cnt),(-.5,-.5,1))
        self.assertEqual(self.repo._get_view_block_summary(1)[1]['top']['setup_wns'], -.5)
        all_records = self.repo.get_home_path_groups(1,'all')
        hold = next(r for r in all_records if r.mode == 'hold')
        self.assertEqual((hold.wns,hold.tns,hold.cnt),(-.3,-.5,2))
        # Missing setup in hold-only view never appears as a fake row.
        self.assertFalse(any(r.view_id == 2 and r.mode == 'setup' for r in all_records))
        with self.repo.connect() as conn:
            plan = conn.execute('EXPLAIN QUERY PLAN SELECT * FROM level1_summary WHERE version_id=1 AND block_id=1').fetchall()
        self.assertTrue(any('SEARCH' in row[3] for row in plan))

    def test_home_only_refresh_preserves_level2_and_other_version(self):
        before2 = self.db.conn.execute('SELECT * FROM level2_groups').fetchall()
        before3 = self.db.conn.execute('SELECT * FROM level3_paths').fetchall()
        beforeb = self.db.conn.execute('SELECT * FROM level1_summary WHERE version_id=2').fetchall()
        self.db.refresh_home_summaries(1)
        self.assertEqual(before2, self.db.conn.execute('SELECT * FROM level2_groups').fetchall())
        self.assertEqual(before3, self.db.conn.execute('SELECT * FROM level3_paths').fetchall())
        self.assertEqual(beforeb, self.db.conn.execute('SELECT * FROM level1_summary WHERE version_id=2').fetchall())
        self.db.clear_version_raw_data(1)
        with self.assertRaisesRegex(RuntimeError,'聚合尚未建立'):
            self.repo.get_home_path_groups(1,'all')
        self.assertTrue(self.repo.get_home_path_groups(2,'all'))
        self.db.refresh_home_summaries(1)
        self.assertEqual(self.repo.get_home_path_groups(1,'all'), [])

    def test_migrate_old_level1_without_touching_routing(self):
        before = self.db.conn.execute('SELECT * FROM level2_groups').fetchall()
        self.db.conn.execute('DROP VIEW level1_totals')
        self.db.conn.execute('DROP TABLE level1_summary')
        self.db.conn.execute('''CREATE TABLE level1_summary (
            version_id INTEGER, view_id INTEGER, block_id INTEGER,
            setup_wns REAL, hold_wns REAL, setup_tns REAL, hold_tns REAL,
            setup_cnt INTEGER, hold_cnt INTEGER, PRIMARY KEY(version_id,view_id,block_id))''')
        self.db.conn.commit()
        # Simulate opening an old DB through the real schema/migration entry point.
        upgraded = DBManager(str(self.path), enable_wal=False)
        try:
            self.assertTrue(StaReportRepository(self.path).get_home_path_groups(1,'all'))
            self.assertEqual(before, upgraded.conn.execute('SELECT * FROM level2_groups').fetchall())
            self.assertEqual(upgraded.conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        finally:
            upgraded.conn.close()

    def test_home_query_does_not_scan_paths(self):
        statements=[]
        original=self.repo.connect
        def traced():
            conn=original();conn.set_trace_callback(statements.append);return conn
        with patch.object(self.repo,'connect',traced):
            self.repo.get_home_path_groups(1,'all')
            self.repo.get_home_path_groups(1,'top')
        self.assertFalse(any('timing_path' in sql.lower() for sql in statements))
        self.assertFalse(any('group by' in sql.lower() for sql in statements))
