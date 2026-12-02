import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
with patch.object(sys, 'path', [str(ROOT / 'sta_report_parser/main')] + sys.path):
    from db_queue.QueueReader import merge_temp_db


class MergeStringCacheTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.schema = (ROOT / 'sta_report_parser/main/db/schema_sqlite.sql').read_text()
        self.conn = sqlite3.connect(Path(self.directory.name) / 'main.db')
        self.addCleanup(self.conn.close)
        self.conn.executescript(self.schema)
        self.conn.executescript("""
            INSERT INTO basic_info(version_id,version_name,parser_path) VALUES(1,'A','test');
            INSERT INTO view_info(view_id,version_id,view_name) VALUES(1,1,'view');
            INSERT INTO block_mapping(block_id,version_id,block_key) VALUES(1,1,'top');
            INSERT INTO string_pool(id,value) VALUES(100,'shared_clock');
        """)
        self.cache = {'shared_clock': 100}

    def worker(self, name, clock):
        path = Path(self.directory.name) / (name + '.db')
        with sqlite3.connect(path) as conn:
            conn.executescript(self.schema)
            conn.execute('PRAGMA foreign_keys=OFF')
            conn.executemany('INSERT INTO string_pool(id,value) VALUES(?,?)',
                             [(7, clock), (23, 'shared_clock')])
            conn.execute("""INSERT INTO timing_path
                (id,version_id,view_id,block_id,mode,launch_clock_id,capture_clock_id)
                VALUES(1,1,1,1,'setup',7,23)""")
            conn.execute("""INSERT INTO timing_path_detail
                (timing_path_id,data_type,line_idx,point_id,cell_type_id)
                VALUES(1,'data_path',1,7,23)""")
        return str(path)

    def test_commit_failure_does_not_publish_cache(self):
        failed = self.worker('commit_failed', 'failed_clock')
        connection = Mock(wraps=self.conn)
        connection.commit.side_effect = sqlite3.OperationalError('injected commit failure')
        with self.assertRaisesRegex(sqlite3.OperationalError, 'injected commit failure'):
            merge_temp_db(connection, failed, 1, self.cache)
        self.assertEqual(self.cache, {'shared_clock': 100})
        self.assertEqual(self.conn.execute('SELECT count(*) FROM string_pool').fetchone()[0], 1)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM timing_path').fetchone()[0], 0)
        self.assertFalse(self.conn.in_transaction)
        self.assertTrue(Path(failed).exists())
        merge_temp_db(self.conn, failed, 1, self.cache)
        self.assertEqual(self.cache['failed_clock'], 101)
        self.assertFalse(Path(failed).exists())

    def test_rollback_then_id_reuse_and_retry(self):
        failed = self.worker('failed', 'failed_clock')
        # Fail after strings and timing paths have been inserted.
        self.conn.execute("""CREATE TEMP TRIGGER fail_detail BEFORE INSERT ON timing_path_detail
            BEGIN SELECT RAISE(ABORT, 'injected merge failure'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'injected merge failure'):
            merge_temp_db(self.conn, failed, 1, self.cache)
        self.assertTrue(Path(failed).exists())
        self.assertEqual(self.cache, {'shared_clock': 100})
        self.assertEqual(self.conn.execute('SELECT id,value FROM string_pool').fetchall(),
                         [(100, 'shared_clock')])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM timing_path').fetchone()[0], 0)
        self.assertFalse(self.conn.in_transaction)
        self.conn.execute('DROP TRIGGER fail_detail')

        other = self.worker('other', 'new_clock')
        result = merge_temp_db(self.conn, other, 1, self.cache)
        self.assertFalse(Path(other).exists())
        self.assertFalse(result['detach_error'])
        self.assertEqual(self.cache['new_clock'], 101)
        merge_temp_db(self.conn, failed, 1, self.cache)
        self.assertFalse(Path(failed).exists())
        self.assertNotEqual(self.cache['failed_clock'], self.cache['new_clock'])
        self.assertEqual(self.conn.execute("""SELECT launch.value,capture.value,point.value,cell.value
            FROM timing_path t JOIN timing_path_detail d ON d.timing_path_id=t.id
            JOIN string_pool launch ON launch.id=t.launch_clock_id
            JOIN string_pool capture ON capture.id=t.capture_clock_id
            JOIN string_pool point ON point.id=d.point_id
            JOIN string_pool cell ON cell.id=d.cell_type_id ORDER BY t.id""").fetchall(),
            [('new_clock', 'shared_clock', 'new_clock', 'shared_clock'),
             ('failed_clock', 'shared_clock', 'failed_clock', 'shared_clock')])
        self.assertEqual(self.conn.execute('PRAGMA foreign_key_check').fetchall(), [])


if __name__ == '__main__':
    unittest.main()
