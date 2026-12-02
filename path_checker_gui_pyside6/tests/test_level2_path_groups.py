"""Path groups must isolate statistics and every GID/PID route."""
from path_checker_gui_pyside6.tests.test_mode_aggregation import ModeAggregationTests


class Level2PathGroupTests(ModeAggregationTests):
    def test_group_statistics_routing_and_scoped_refresh(self):
        c = self.db.conn
        before = c.execute('SELECT * FROM level2_groups WHERE version_id=2').fetchall()
        c.execute("UPDATE timing_path SET path_group='reg2reg', clock_skew=-3 WHERE version_id=1")
        self.insert(1, 1, 1, 'setup', -.7, 'VIOLATED')
        self.insert(1, 1, 1, 'setup', -.2, 'VIOLATED')
        c.execute("UPDATE timing_path SET path_group='in2reg', clock_skew=3 WHERE path_group='' AND version_id=1")
        c.commit()
        self.db.execute_refresh_level_tables(1)
        rows = c.execute("SELECT path_group,wns,tns,cnt,max_skew,gid FROM level2_groups WHERE view_id=1 ORDER BY path_group").fetchall()
        self.assertEqual([(r[0],r[1],round(r[2],6),r[3],r[4]) for r in rows], [('in2reg',-.7,-.9,2,3),('reg2reg',.1,0,0,-3)])
        self.assertNotEqual(rows[0][5], rows[1][5])
        self.assertEqual(c.execute('''SELECT count(*) FROM timing_path t
            JOIN level2_groups g USING(version_id,view_id,mode,gid)
            WHERE t.path_group != g.path_group''').fetchone()[0], 0)
        self.assertEqual(c.execute('SELECT count(*) FROM timing_path').fetchone(), c.execute('SELECT count(*) FROM gid_pid_mapping').fetchone())
        self.assertEqual(before, c.execute('SELECT * FROM level2_groups WHERE version_id=2').fetchall())
        self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
        # Absolute skew ties preserve the previous positive-first ordering.
        c.execute("UPDATE timing_path SET clock_skew=-3 WHERE slack=-.2")
        c.commit()
        self.db.execute_refresh_level_tables(1)
        self.assertEqual(c.execute("SELECT max_skew FROM level2_groups WHERE view_id=1 AND path_group='in2reg'").fetchone()[0], 3)

    def test_repository_path_group_scope(self):
        c = self.db.conn
        c.execute("UPDATE timing_path SET path_group='reg2reg'")
        self.insert(1, 1, 1, 'setup', -.7, 'VIOLATED')
        c.execute("UPDATE timing_path SET path_group='in2reg' WHERE path_group='' AND version_id=1")
        c.commit()
        self.db.execute_refresh_level_tables(1)

        data = self.repo.get_level2_data(
            1, block_key='all', mode='setup', view_id=1,
            path_group='in2reg',
        )
        self.assertEqual(data.selected_path_group, 'in2reg')
        self.assertEqual(data.path_group_options, ['in2reg', 'reg2reg'])
        self.assertTrue(data.rows)
        self.assertEqual({row.path_group for row in data.rows}, {'in2reg'})

    def test_legacy_refresh_rebuilds_unique_constraint(self):
        c = self.db.conn
        c.execute('DROP TABLE level2_groups')
        c.execute('''CREATE TABLE level2_groups (
            version_id INTEGER, view_id INTEGER, block_id INTEGER, mode TEXT,
            gid INTEGER, launch_clock TEXT, capture_clock TEXT,
            wns REAL, tns REAL, cnt INTEGER, max_skew REAL,
            PRIMARY KEY(version_id,view_id,mode,gid),
            UNIQUE(version_id,view_id,block_id,mode,launch_clock,capture_clock))''')
        c.commit()
        self.db.execute_refresh_level_tables(1)
        self.assertIn('path_group', [r[1] for r in c.execute('PRAGMA table_info(level2_groups)')])
        self.assertEqual(c.execute('SELECT count(*) FROM level2_groups WHERE version_id=2').fetchone()[0], 1)
        self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
