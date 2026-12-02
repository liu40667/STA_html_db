"""Explicitly migrate/backfill home summaries without rerunning report parsing."""
import argparse
from pathlib import Path

from .DBManager import DBManager


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True, type=Path, help='Existing SQLite database')
    parser.add_argument('--version', type=int, default=None, help='Refresh one version (default: all)')
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error('--db must name an existing database')
    # Honor the existing journal mode; this maintenance command must not enable
    # WAL on a DB whose deployment selected rollback journaling.
    import sqlite3
    with sqlite3.connect(str(args.db)) as conn:
        wal = conn.execute('PRAGMA journal_mode').fetchone()[0].lower() == 'wal'
    db = DBManager(str(args.db), enable_wal=wal)
    try:
        if args.version is not None and not db.conn.execute(
            'SELECT 1 FROM basic_info WHERE version_id=?', (args.version,)
        ).fetchone():
            parser.error('unknown version ID')
        db.refresh_home_summaries(args.version)
    finally:
        db.conn.close()
    print('Home / Level1 / Level0 summaries refreshed; Level2 / Level3 routing preserved.')


if __name__ == '__main__':
    main()
