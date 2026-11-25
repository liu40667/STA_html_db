import argparse
import json
import os
import sqlite3
import sys
import zlib

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from critical_path_finder import create_critical_path_finder
from db.DBManager import DBManager
from main_launcher import STAReportLauncher


class CriticalPathFinderLauncher:
    """Rerun only critical_path_finder against timing paths already stored in DB."""

    DETAIL_COLUMNS = (
        "data_type",
        "line_idx",
        "point",
        "cell_type",
        "net",
        "fanout",
        "cap",
        "mean",
        "sensit",
        "trans",
        "dtrans",
        "derate",
        "delta",
        "incr",
        "annotation_symbol",
        "flags",
        "path",
        "voltage",
        "location",
    )

    @staticmethod
    def default_init_ini_path():
        return os.path.abspath(os.path.join(CURRENT_DIR, "..", "init.ini"))

    def __init__(self, init_ini_path=None, init_config=None, db_path=None):
        self.init_ini_path = init_ini_path or self.default_init_ini_path()
        self.init_config = init_config or STAReportLauncher.load_init_config(
            self.init_ini_path
        )
        self.db_path = db_path or self.init_config["db_output_path"]
        self.report_type = self.init_config.get("report_type", "primetime")
        self.critical_path_config = self.init_config.get("critical_path_finder", {})
        self.db_manager = DBManager(self.db_path)
        self.db_manager.conn.row_factory = sqlite3.Row
        self.finder = create_critical_path_finder(self.report_type)

    def _fetch_timing_path(self, timing_path_id: int):
        row = self.db_manager.conn.execute(
            "SELECT * FROM timing_path WHERE id = ?",
            (int(timing_path_id),),
        ).fetchone()
        if row is None:
            return None
        record = dict(row)
        for name in ("launch_clock", "capture_clock", "start_point", "end_point", "start_point_pin", "end_point_pin"):
            if name + "_id" in record:
                value = self.db_manager.conn.execute("SELECT value FROM string_pool WHERE id=?", (record[name + "_id"],)).fetchone()
                record[name] = value[0] if value else ""
        return record

    def _fetch_detail_rows(self, timing_path_id: int):
        schema = {row[1] for row in self.db_manager.conn.execute("PRAGMA table_info(timing_path_detail)")}
        pooled = "point_id" in schema
        columns = ", ".join(
            ("sp.value AS point" if name == "point" else "sc.value AS cell_type")
            if pooled and name in ("point", "cell_type") else "d." + name
            for name in self.DETAIL_COLUMNS)
        joins = ("LEFT JOIN string_pool sp ON d.point_id=sp.id "
                 "LEFT JOIN string_pool sc ON d.cell_type_id=sc.id") if pooled else ""
        rows = self.db_manager.conn.execute(
            f"""
            SELECT {columns}
            FROM timing_path_detail d
            {joins}
            WHERE timing_path_id = ?
            ORDER BY
                CASE data_type
                    WHEN 'arrival' THEN 0
                    WHEN 'data_path' THEN 1
                    WHEN 'required' THEN 2
                    ELSE 3
                END,
                line_idx
            """,
            (int(timing_path_id),),
        ).fetchall()
        return [dict(row) for row in rows]

    def resolve_timing_path_ids(
        self,
        timing_path_ids=None,
        all_paths=False,
        version_id=None,
        view_id=None,
        block_id=None,
        mode=None,
        gid=None,
        pid=None,
    ):
        if timing_path_ids:
            return [int(path_id) for path_id in timing_path_ids]

        filters = {
            "version_id": version_id,
            "view_id": view_id,
            "block_id": block_id,
            "mode": str(mode).strip().lower() if mode else None,
            "gid": gid,
            "pid": pid,
        }
        active_filters = {
            column: value for column, value in filters.items() if value is not None
        }
        if not all_paths and not active_filters:
            raise ValueError("請指定 --timing-path-id、篩選條件，或 --all")

        where_parts = []
        params = []
        for column, value in active_filters.items():
            where_parts.append(f"{column} = ?")
            params.append(value)

        where_clause = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
        rows = self.db_manager.conn.execute(
            f"SELECT id FROM timing_path {where_clause} ORDER BY id",
            params,
        ).fetchall()
        return [int(row["id"]) for row in rows]

    def rerun_timing_path(self, timing_path_id: int, dry_run: bool = False):
        timing_path = self._fetch_timing_path(timing_path_id)
        if timing_path is None:
            raise ValueError(f"找不到 timing_path_id={timing_path_id}")

        raw_val = timing_path.get("raw_timing_path", "")
        if isinstance(raw_val, bytes):
            timing_path["raw_timing_path"] = zlib.decompress(raw_val).decode('utf-8')

        detail_rows = self._fetch_detail_rows(timing_path_id)
        context = dict(timing_path)
        context.update(
            {
                "timing_path_detail": detail_rows,
                "critical_path_config": self.critical_path_config,
                "library_threshold": self.critical_path_config.get(
                    "library_threshold", {}
                ),
                "process_number": self.critical_path_config.get("process_number", 0),
            }
        )
        if self.report_type == "tempus" and timing_path.get("mode") == "hold":
            try:
                from parser_model.tempus.clock_parser import clock_info_for_timing_report
            except ImportError:
                from .parser_model.tempus.clock_parser import clock_info_for_timing_report
            source = self.db_manager.conn.execute(
                """
                SELECT file_path
                FROM parser_files
                WHERE version_id = ? AND view_id = ? AND mode = 'hold'
                ORDER BY id
                LIMIT 1
                """,
                (timing_path.get("version_id"), timing_path.get("view_id")),
            ).fetchone()
            if source:
                context["clock_info"] = clock_info_for_timing_report(source[0])

        result = self.finder.check_critical_path(
            timing_path.get("mode", ""),
            timing_path.get("raw_timing_path", ""),
            context=context,
            display_text=timing_path.get("raw_timing_path", ""),
        )
        if not dry_run:
            self.db_manager.upsert_critical_path_finder(
                int(timing_path_id),
                result,
                commit=False,
            )

        true_flags = sorted(
            key[:-5]
            for key, value in result.items()
            if key.endswith("_flag") and bool(value)
        )
        return {
            "timing_path_id": int(timing_path_id),
            "mode": str(timing_path.get("mode", "")),
            "true_flags": true_flags,
            "dry_run": bool(dry_run),
        }

    def run(self, timing_path_ids=None, dry_run: bool = False, **filters):
        resolved_ids = self.resolve_timing_path_ids(
            timing_path_ids=timing_path_ids,
            **filters,
        )
        summaries = [
            self.rerun_timing_path(path_id, dry_run=dry_run)
            for path_id in resolved_ids
        ]
        if not dry_run:
            self.db_manager.conn.commit()
        return summaries


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Rerun only critical_path_finder for existing timing_path rows."
    )
    parser.add_argument("--init-ini", default=None, help="Path to sta_report_parser/init.ini")
    parser.add_argument("--db", default=None, help="Override DB path from init.ini")
    parser.add_argument(
        "--timing-path-id",
        type=int,
        action="append",
        default=[],
        help="Timing path id to rerun. Can be repeated.",
    )
    parser.add_argument("--all", action="store_true", help="Rerun all timing paths")
    parser.add_argument("--version-id", type=int, default=None)
    parser.add_argument("--view-id", type=int, default=None)
    parser.add_argument("--block-id", type=int, default=None)
    parser.add_argument("--mode", choices=("setup", "hold"), default=None)
    parser.add_argument("--gid", type=int, default=None)
    parser.add_argument("--pid", type=int, default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute and print results without writing critical_path_finder.",
    )
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    launcher = CriticalPathFinderLauncher(
        init_ini_path=args.init_ini,
        db_path=args.db,
    )
    summaries = launcher.run(
        timing_path_ids=args.timing_path_id,
        dry_run=args.dry_run,
        all_paths=args.all,
        version_id=args.version_id,
        view_id=args.view_id,
        block_id=args.block_id,
        mode=args.mode,
        gid=args.gid,
        pid=args.pid,
    )
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    print(
        f"[CriticalPathFinderLauncher] processed={len(summaries)} "
        f"db={launcher.db_path} dry_run={bool(args.dry_run)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
