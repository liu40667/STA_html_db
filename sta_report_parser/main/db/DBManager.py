import sqlite3
import os
import json
import zlib
import math
import re
from typing import Optional


def _required_timing_float(path, field_name):
    """Convert one required timing metric without disguising absence as zero."""
    value = path.get(field_name)
    if field_name == "slack_no_derate" and value is None and path.get("report_type") == "tempus":
        return None
    if value is None:
        raise ValueError(f"timing_path.{field_name} is missing; refusing to store it as 0.0")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"timing_path.{field_name} must be finite, got {value!r}")
    return numeric

class DBManager:
    """Manages SQLite connection and performs basic initial setup and data insertion."""

    CRITICAL_PATH_FINDER_FIELD_PAIRS = (
        ("setup_at_same_cycle_flag", "setup_at_same_cycle_target"),
        ("hold_at_diff_cycle_flag", "hold_at_diff_cycle_target"),
        ("different_clock_source_flag", "different_clock_source_target"),
        ("latest_common_point_flag", "latest_common_point_target"),
        ("cell_delay_flag", "cell_delay_target"),
        ("transition_delay_flag", "transition_delay_target"),
        ("large_fanout_flag", "large_fanout_target"),
        ("large_cap_flag", "large_cap_target"),
        ("large_uncertainty_flag", "large_uncertainty_target"),
        ("IO_delay_flag", "IO_delay_target"),
        ("wrong_rc_annotated_type_flag", "wrong_rc_annotated_type_target"),
        ("delta_trans_flag", "delta_trans_target"),
        ("delta_delay_flag", "delta_delay_target"),
        ("large_library_setup_value_flag", "large_library_setup_value_target"),
        ("large_library_hold_value_flag", "large_library_hold_value_target"),
        ("clock_network_ideal_flag", "clock_network_ideal_target"),
        ("helf_cycle_path_flag", "helf_cycle_path_target"),
    )

    def __init__(self, db_path: str, enable_wal: bool = True):
        self.db_path = db_path
        self._ensure_db_and_schema()
        # Shared connection for bulk inserts
        self.conn = sqlite3.connect(self.db_path, timeout=600.0)
        # Enable PRAGMA foreign_keys = ON by default for safety
        self.conn.execute("PRAGMA foreign_keys = ON;")
        if enable_wal:
            self.conn.execute("PRAGMA journal_mode = WAL;")
        else:
            self.conn.execute("PRAGMA journal_mode = DELETE;")
        self._migrate_basic_info_schema()
        self._migrate_parser_files_schema()
        self._migrate_transition_table_names()
        self._migrate_transition_block_column()
        self._migrate_min_pulse_schema()
        self._migrate_critical_path_finder_schema()
        self._migrate_timing_path_detail_schema()
        self._migrate_tempus_detail_columns()
        self._migrate_fp_shape_schema()
        self._migrate_string_pool_schema()
        self._migrate_timing_path_string_pool_schema()
        self._migrate_nullable_no_derate()
        self._migrate_level1_path_groups()
        self._migrate_level1_mode_presence()
        self._ensure_level1_totals_view()
        
        # Ensure timing_path has _temp_old_id column for ATTACH merging
        if not self._table_has_column("timing_path", "_temp_old_id"):
            self.conn.execute("ALTER TABLE timing_path ADD COLUMN _temp_old_id INTEGER DEFAULT NULL;")
        
        # 載入全域唯讀快取
        self.global_string_cache = {}
        cursor = self.conn.cursor()
        cursor.execute("SELECT value, id FROM string_pool")
        for val, id_val in cursor.fetchall():
            self.global_string_cache[val] = id_val

    def __del__(self):
        if hasattr(self, 'conn') and self.conn:
            self.conn.close()

    def _ensure_db_and_schema(self):
        db_dir = os.path.dirname(self.db_path)
        if not os.path.exists(db_dir):
            os.makedirs(db_dir)

        schema_path = os.path.join(os.path.dirname(__file__), "schema_sqlite.sql")
        
        with sqlite3.connect(self.db_path, timeout=600.0) as conn:
            # We don't overwrite if tables exist, schema_sqlite.sql uses IF NOT EXISTS
            with open(schema_path, "r", encoding="utf-8") as f:
                schema_script = f.read()
            conn.executescript(schema_script)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(level1_summary)")}
            if not {"setup_path_count", "hold_path_count"} <= columns:
                # A view referring to not-yet-migrated columns can prevent SQLite
                # ALTER TABLE migrations on other old tables from running.
                conn.execute("DROP VIEW IF EXISTS level1_totals")

    def _ensure_level1_totals_view(self):
        with open(os.path.join(os.path.dirname(__file__), "schema_sqlite.sql"), encoding="utf-8") as source:
            definition = source.read().split("CREATE VIEW IF NOT EXISTS level1_totals AS", 1)[1].split(";", 1)[0]
        self.conn.execute("CREATE VIEW IF NOT EXISTS level1_totals AS" + definition)

    def _migrate_level1_mode_presence(self):
        """Persist mode presence separately from violation counts and zero slack."""
        missing = [mode for mode in ("setup", "hold")
                   if not self._table_has_column("level1_summary", f"{mode}_path_count")]
        if not missing:
            return
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            for mode in missing:
                self.conn.execute(
                    f"ALTER TABLE level1_summary ADD COLUMN {mode}_path_count INTEGER NOT NULL DEFAULT 0"
                )
            # One SQL aggregation for legacy DBs; no Python materialization of paths.
            self.conn.execute("""
                CREATE TEMP TABLE _mode_presence AS
                SELECT version_id, view_id, block_id,
                       SUM(mode = 'setup') AS setup_count, SUM(mode = 'hold') AS hold_count
                FROM timing_path GROUP BY version_id, view_id, block_id
            """)
            self.conn.execute("CREATE UNIQUE INDEX _mode_presence_key ON _mode_presence(version_id, view_id, block_id)")
            for mode in ("setup", "hold"):
                self.conn.execute(f"""
                    UPDATE level1_summary SET {mode}_path_count = COALESCE((
                        SELECT {mode}_count FROM _mode_presence p
                        WHERE p.version_id = level1_summary.version_id
                          AND p.view_id = level1_summary.view_id
                          AND p.block_id = level1_summary.block_id), 0)
                """)
            self.conn.execute("DROP TABLE _mode_presence")
            # Existing Level0 rows also need the corrected mode-specific minimum.
            for mode in ("setup", "hold"):
                self.conn.execute(f"""
                    UPDATE level0_summary SET {mode}_wns = COALESCE((
                        SELECT MIN(l.{mode}_wns) FROM level1_summary l
                        WHERE l.version_id = level0_summary.version_id
                          AND l.block_id = level0_summary.block_id
                          AND l.{mode}_path_count > 0), 0.0)
                """)

    def _migrate_level1_path_groups(self):
        if self._table_has_column("level1_summary", "path_group"):
            return
        with open(os.path.join(os.path.dirname(__file__), "schema_sqlite.sql"), encoding="utf-8") as source:
            schema = source.read()
        create = schema.split("CREATE TABLE IF NOT EXISTS level1_summary (", 1)[1].split(";", 1)[0]
        # Level1 has no inbound foreign keys. Rebuild atomically without touching
        # Level2/3, GID/PID, raw paths or other application data.
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self.conn.execute("DROP TABLE level1_summary")
            self.conn.execute("CREATE TABLE level1_summary (" + create)
            self.conn.execute("CREATE INDEX idx_level1_route ON level1_summary(version_id, block_id, view_id)")
            self._refresh_home_summaries(None)

    def _refresh_home_summaries(self, version_id):
        with open(os.path.join(os.path.dirname(__file__), "refresh_level_tables.sql"), encoding="utf-8") as source:
            script = source.read().split("-- HOME_AGGREGATION_BEGIN", 1)[1].split("-- HOME_AGGREGATION_END", 1)[0]
        self.conn.execute("DELETE FROM level1_summary WHERE (? IS NULL OR version_id=?)", (version_id, version_id))
        self.conn.execute("DELETE FROM level0_summary WHERE (? IS NULL OR version_id=?)", (version_id, version_id))
        statement = ""
        for line in script.splitlines():
            statement += line + "\n"
            if sqlite3.complete_statement(statement):
                self.conn.execute(statement, {"version_id": version_id})
                statement = ""

    def refresh_home_summaries(self, version_id: Optional[int] = None):
        """Explicit backfill of home/Level1/Level0 only; preserve Level2/3 IDs."""
        with self.conn:
            self._refresh_home_summaries(version_id)

    def _migrate_nullable_no_derate(self):
        """Rebuild only old NOT NULL tables, preserving rows, IDs and indexes."""
        tables = [name for name in ("timing_path", "level3_paths")
                  if any(row[1] == "slack_no_derate" and row[3]
                         for row in self.conn.execute(f'PRAGMA table_info("{name}")'))]
        if not tables:
            return
        self.conn.commit()
        foreign_keys = self.conn.execute("PRAGMA foreign_keys").fetchone()[0]
        legacy_alter = self.conn.execute("PRAGMA legacy_alter_table").fetchone()[0]
        self.conn.execute("PRAGMA foreign_keys = OFF")
        self.conn.execute("PRAGMA legacy_alter_table = ON")
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            for name in tables:
                sequence = self.conn.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (name,)).fetchone()
                original = self.conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)
                ).fetchone()[0]
                indexes = self.conn.execute(
                    "SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL",
                    (name,),
                ).fetchall()
                temporary = name + "_nullable_migration"
                definition = re.sub(r"^(CREATE\s+TABLE\s+)(?:IF\s+NOT\s+EXISTS\s+)?(?:\"[^\"]+\"|\w+)",
                                    lambda m: m[1] + '"' + temporary + '"', original, count=1, flags=re.I)
                definition, changed = re.subn(
                    r"(\bslack_no_derate\s+REAL)\s+NOT\s+NULL(?:\s+DEFAULT\s+0(?:\.0)?)?",
                    r"\1 DEFAULT NULL", definition, count=1, flags=re.I)
                if changed != 1:
                    raise RuntimeError(f"Cannot migrate {name}.slack_no_derate: unrecognized schema")
                self.conn.execute(definition)
                columns = ', '.join('"' + row[1] + '"' for row in self.conn.execute(f'PRAGMA table_info("{name}")'))
                self.conn.execute(f'INSERT INTO "{temporary}" ({columns}) SELECT {columns} FROM "{name}"')
                self.conn.execute(f'DROP TABLE "{name}"')
                self.conn.execute(f'ALTER TABLE "{temporary}" RENAME TO "{name}"')
                if sequence:
                    updated = self.conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq, ?) WHERE name=?", (sequence[0], name))
                    if not updated.rowcount:
                        self.conn.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (name, sequence[0]))
                for (sql,) in indexes:
                    self.conn.execute(sql)
            if foreign_keys and self.conn.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Foreign-key check failed during no-derate migration")
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            self.conn.execute(f"PRAGMA legacy_alter_table = {legacy_alter}")
            self.conn.execute(f"PRAGMA foreign_keys = {foreign_keys}")

    def _table_has_column(self, table_name: str, column_name: str) -> bool:
        cursor = self.conn.cursor()
        cursor.execute(f"PRAGMA table_info({table_name})")
        for row in cursor.fetchall():
            if row[1] == column_name:
                return True
        return False

    def _get_table_columns(self, table_name: str):
        cursor = self.conn.cursor()
        cursor.execute(f"PRAGMA table_info({table_name})")
        return [str(row[1]) for row in cursor.fetchall()]

    def _table_exists(self, table_name: str) -> bool:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        )
        return cursor.fetchone() is not None

    def _table_sql(self, table_name: str) -> str:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        )
        row = cursor.fetchone()
        return str(row[0]) if row and row[0] else ""

    def _timing_path_detail_allows_data_path(self) -> bool:
        table_sql = self._table_sql("timing_path_detail").lower()
        if not table_sql:
            return False
        if "check" not in table_sql or "data_type" not in table_sql:
            return True
        return "'data_path'" in table_sql or '"data_path"' in table_sql

    @staticmethod
    def _normalize_target_list(raw_value):
        if isinstance(raw_value, list):
            return raw_value
        if isinstance(raw_value, str) and raw_value.strip():
            try:
                parsed_targets = json.loads(raw_value)
            except json.JSONDecodeError:
                return []
            if isinstance(parsed_targets, list):
                return parsed_targets
        return []

    @classmethod
    def normalize_critical_path_finder_payload(cls, cpf_payload):
        payload = cpf_payload or {}
        normalized = {}
        for flag_column, target_column in cls.CRITICAL_PATH_FINDER_FIELD_PAIRS:
            normalized[flag_column] = int(bool(payload.get(flag_column, False)))
            normalized[target_column] = json.dumps(
                cls._normalize_target_list(payload.get(target_column, [])),
                ensure_ascii=False,
            )
        return normalized

    def upsert_critical_path_finder(self, timing_path_id: int, cpf_payload, commit: bool = True):
        normalized = self.normalize_critical_path_finder_payload(cpf_payload)
        columns = ["timing_path_id"]
        for flag_column, target_column in self.CRITICAL_PATH_FINDER_FIELD_PAIRS:
            columns.extend([flag_column, target_column])

        placeholders = ", ".join(["?"] * len(columns))
        update_clause = ", ".join(
            f"{column} = excluded.{column}" for column in columns[1:]
        )
        sql = f"""
            INSERT INTO critical_path_finder ({", ".join(columns)})
            VALUES ({placeholders})
            ON CONFLICT(timing_path_id) DO UPDATE SET
                {update_clause}
        """
        values = [int(timing_path_id)]
        values.extend(normalized[column] for column in columns[1:])

        self.conn.execute(sql, values)
        if commit:
            self.conn.commit()

    def _migrate_basic_info_schema(self):
        """
        Ensure basic_info contains process_number for parser parallelism metadata.
        """
        cursor = self.conn.cursor()
        if not self._table_has_column("basic_info", "process_number"):
            cursor.execute(
                "ALTER TABLE basic_info "
                "ADD COLUMN process_number INTEGER NOT NULL DEFAULT 0"
            )
            self.conn.commit()

    def _migrate_parser_files_schema(self):
        """
        Migrate parser_files from old schema:
        (version_id, view_id, parser_type, mode, file_path)
        to new schema:
        (version_id, view_id, mode, file_path)
        """
        if not self._table_has_column("parser_files", "parser_type"):
            return

        cursor = self.conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS parser_files_new (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                version_id   INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
                view_id      INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
                mode         TEXT NOT NULL DEFAULT '',
                file_path    TEXT NOT NULL,
                UNIQUE (version_id, view_id, file_path)
            )
        """)
        cursor.execute("""
            INSERT INTO parser_files_new (id, version_id, view_id, mode, file_path)
            SELECT
                id,
                version_id,
                view_id,
                CASE
                    WHEN TRIM(COALESCE(mode, '')) = '' THEN 'unknown'
                    ELSE LOWER(TRIM(mode))
                END AS mode,
                file_path
            FROM parser_files
        """)
        cursor.execute("DROP TABLE parser_files")
        cursor.execute("ALTER TABLE parser_files_new RENAME TO parser_files")
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_parser_files_route
            ON parser_files (version_id, view_id, mode)
        """)
        self.conn.commit()

    def _migrate_transition_table_names(self):
        """
        Rename legacy transition tables:
        - drv_data_transition  -> data_transition
        - drv_clock_transition -> clock_transition
        Keep existing data by upserting into the new table names first.
        """
        cursor = self.conn.cursor()
        transition_pairs = [
            ("drv_data_transition", "data_transition"),
            ("drv_clock_transition", "clock_transition"),
        ]
        for old_table, new_table in transition_pairs:
            if not self._table_exists(old_table):
                continue
            if not self._table_exists(new_table):
                # schema_sqlite.sql should have created the new table,
                # but guard here for compatibility.
                cursor.execute(f"""
                    CREATE TABLE IF NOT EXISTS {new_table} (
                        version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
                        view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
                        nid             INTEGER NOT NULL CHECK (nid >= 0),
                        block_id        INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
                        drive_pin       TEXT NOT NULL DEFAULT '',
                        drive_cell      TEXT NOT NULL DEFAULT '',
                        violation_pin   TEXT NOT NULL DEFAULT '',
                        violation_cell  TEXT NOT NULL DEFAULT '',
                        max_tr          REAL NOT NULL DEFAULT 0.0,
                        worst_tr        REAL NOT NULL DEFAULT 0.0,
                        slack           REAL NOT NULL DEFAULT 0.0,
                        PRIMARY KEY (version_id, view_id, nid)
                    )
                """)
            old_has_block = self._table_has_column(old_table, "block_id")
            new_has_block = self._table_has_column(new_table, "block_id")
            if old_has_block and new_has_block:
                cursor.execute(f"""
                    INSERT OR REPLACE INTO {new_table} (
                        version_id, view_id, nid, block_id,
                        drive_pin, drive_cell,
                        violation_pin, violation_cell,
                        max_tr, worst_tr, slack
                    )
                    SELECT
                        version_id, view_id, nid, block_id,
                        drive_pin, drive_cell,
                        violation_pin, violation_cell,
                        max_tr, worst_tr, slack
                    FROM {old_table}
                """)
            elif new_has_block:
                cursor.execute(f"""
                    INSERT OR REPLACE INTO {new_table} (
                        version_id, view_id, nid, block_id,
                        drive_pin, drive_cell,
                        violation_pin, violation_cell,
                        max_tr, worst_tr, slack
                    )
                    SELECT
                        version_id, view_id, nid, NULL,
                        drive_pin, drive_cell,
                        violation_pin, violation_cell,
                        max_tr, worst_tr, slack
                    FROM {old_table}
                """)
            else:
                cursor.execute(f"""
                    INSERT OR REPLACE INTO {new_table} (
                        version_id, view_id, nid,
                        drive_pin, drive_cell,
                        violation_pin, violation_cell,
                        max_tr, worst_tr, slack
                    )
                    SELECT
                        version_id, view_id, nid,
                        drive_pin, drive_cell,
                        violation_pin, violation_cell,
                        max_tr, worst_tr, slack
                    FROM {old_table}
                """)
            cursor.execute(f"DROP TABLE {old_table}")

        self.conn.commit()

    def _migrate_transition_block_column(self):
        """
        Ensure transition tables have block_id column for DRV block mapping.
        Existing rows are backfilled with top block when available.
        """
        cursor = self.conn.cursor()
        transition_tables = ("data_transition", "clock_transition")

        for table_name in transition_tables:
            if not self._table_exists(table_name):
                continue
            if self._table_has_column(table_name, "block_id"):
                continue
            cursor.execute(
                f"ALTER TABLE {table_name} "
                "ADD COLUMN block_id INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE"
            )

        for table_name in transition_tables:
            if not self._table_exists(table_name):
                continue
            if not self._table_has_column(table_name, "block_id"):
                continue
            cursor.execute(f"""
                UPDATE {table_name}
                   SET block_id = (
                       SELECT bm.block_id
                         FROM block_mapping bm
                        WHERE bm.version_id = {table_name}.version_id
                          AND bm.block_key = 'top'
                        LIMIT 1
                   )
                 WHERE block_id IS NULL
            """)

        self.conn.commit()

    def _migrate_min_pulse_schema(self):
        """
        Ensure min_pulse table and summary columns exist for backward compatibility.
        """
        cursor = self.conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS min_pulse (
                version_id           INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
                view_id              INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
                id                   INTEGER NOT NULL CHECK (id >= 0),
                block_id             INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
                pin_id                  INTEGER,
                require_pulse_width  REAL NOT NULL DEFAULT 0.0,
                actual_pulse_width   REAL NOT NULL DEFAULT 0.0,
                slack                REAL NOT NULL DEFAULT 0.0,
                clock_id                INTEGER,
                PRIMARY KEY (version_id, view_id, id)
            )
        """)

        if not self._table_has_column("drv_level0_summary", "min_pulse_cnt"):
            cursor.execute(
                "ALTER TABLE drv_level0_summary "
                "ADD COLUMN min_pulse_cnt INTEGER NOT NULL DEFAULT 0"
            )

        if not self._table_has_column("drv_level1_summary", "min_pulse_cnt"):
            cursor.execute(
                "ALTER TABLE drv_level1_summary "
                "ADD COLUMN min_pulse_cnt INTEGER NOT NULL DEFAULT 0"
            )

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_min_pulse_route
            ON min_pulse (version_id, view_id, block_id, id)
        """)

        self.conn.commit()

    def _migrate_string_pool_schema(self):
        cursor = self.conn.cursor()
        
        # 1. 建立 string_pool 表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS string_pool (
                id     INTEGER PRIMARY KEY AUTOINCREMENT,
                value  TEXT NOT NULL UNIQUE
            )
        """)
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_string_pool_value ON string_pool(value)")
        
        # 2. 檢測 data_transition 是否需要遷移 (若有 drive_pin 且是舊 TEXT 欄位)
        if self._table_exists("data_transition") and self._table_has_column("data_transition", "drive_pin"):
            print("[Migration] 偵測到舊版 data_transition 表，開始進行 String Pool 遷移...")
            
            # 收集所有不重複字串，插入到 string_pool 中
            cursor.execute("""
                INSERT OR IGNORE INTO string_pool (value)
                SELECT DISTINCT drive_pin FROM data_transition WHERE drive_pin != ''
                UNION
                SELECT DISTINCT drive_cell FROM data_transition WHERE drive_cell != ''
                UNION
                SELECT DISTINCT violation_pin FROM data_transition WHERE violation_pin != ''
                UNION
                SELECT DISTINCT violation_cell FROM data_transition WHERE violation_cell != ''
                UNION
                SELECT DISTINCT drive_pin FROM clock_transition WHERE drive_pin != ''
                UNION
                SELECT DISTINCT drive_cell FROM clock_transition WHERE drive_cell != ''
                UNION
                SELECT DISTINCT violation_pin FROM clock_transition WHERE violation_pin != ''
                UNION
                SELECT DISTINCT violation_cell FROM clock_transition WHERE violation_cell != ''
                UNION
                SELECT DISTINCT pin FROM min_pulse WHERE pin != ''
                UNION
                SELECT DISTINCT clock FROM min_pulse WHERE clock != ''
            """)
            self.conn.commit()
            
            # 開始遷移 data_transition
            cursor.execute("ALTER TABLE data_transition RENAME TO data_transition_old")
            cursor.execute("""
                CREATE TABLE data_transition (
                    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
                    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
                    nid             INTEGER NOT NULL CHECK (nid >= 0),
                    block_id        INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
                    drive_pin_id       INTEGER,
                    drive_cell_id      INTEGER,
                    violation_pin_id   INTEGER,
                    violation_cell_id  INTEGER,
                    max_tr          REAL NOT NULL DEFAULT 0.0,
                    worst_tr        REAL NOT NULL DEFAULT 0.0,
                    slack           REAL NOT NULL DEFAULT 0.0,
                    PRIMARY KEY (version_id, view_id, nid)
                )
            """)
            cursor.execute("""
                INSERT INTO data_transition (
                    version_id, view_id, nid, block_id,
                    drive_pin_id, drive_cell_id, violation_pin_id, violation_cell_id,
                    max_tr, worst_tr, slack
                )
                SELECT 
                    t.version_id, t.view_id, t.nid, t.block_id,
                    sp_dp.id, sp_dc.id, sp_vp.id, sp_vc.id,
                    t.max_tr, t.worst_tr, t.slack
                FROM data_transition_old t
                LEFT JOIN string_pool sp_dp ON t.drive_pin = sp_dp.value
                LEFT JOIN string_pool sp_dc ON t.drive_cell = sp_dc.value
                LEFT JOIN string_pool sp_vp ON t.violation_pin = sp_vp.value
                LEFT JOIN string_pool sp_vc ON t.violation_cell = sp_vc.value
            """)
            cursor.execute("DROP TABLE data_transition_old")
            self.conn.commit()
            
            # 遷移 clock_transition
            cursor.execute("ALTER TABLE clock_transition RENAME TO clock_transition_old")
            cursor.execute("""
                CREATE TABLE clock_transition (
                    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
                    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
                    nid             INTEGER NOT NULL CHECK (nid >= 0),
                    block_id        INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
                    drive_pin_id       INTEGER,
                    drive_cell_id      INTEGER,
                    violation_pin_id   INTEGER,
                    violation_cell_id  INTEGER,
                    max_tr          REAL NOT NULL DEFAULT 0.0,
                    worst_tr        REAL NOT NULL DEFAULT 0.0,
                    slack           REAL NOT NULL DEFAULT 0.0,
                    PRIMARY KEY (version_id, view_id, nid)
                )
            """)
            cursor.execute("""
                INSERT INTO clock_transition (
                    version_id, view_id, nid, block_id,
                    drive_pin_id, drive_cell_id, violation_pin_id, violation_cell_id,
                    max_tr, worst_tr, slack
                )
                SELECT 
                    t.version_id, t.view_id, t.nid, t.block_id,
                    sp_dp.id, sp_dc.id, sp_vp.id, sp_vc.id,
                    t.max_tr, t.worst_tr, t.slack
                FROM clock_transition_old t
                LEFT JOIN string_pool sp_dp ON t.drive_pin = sp_dp.value
                LEFT JOIN string_pool sp_dc ON t.drive_cell = sp_dc.value
                LEFT JOIN string_pool sp_vp ON t.violation_pin = sp_vp.value
                LEFT JOIN string_pool sp_vc ON t.violation_cell = sp_vc.value
            """)
            cursor.execute("DROP TABLE clock_transition_old")
            self.conn.commit()
            
            # 遷移 min_pulse
            cursor.execute("ALTER TABLE min_pulse RENAME TO min_pulse_old")
            cursor.execute("""
                CREATE TABLE min_pulse (
                    version_id           INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
                    view_id              INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
                    id                   INTEGER NOT NULL CHECK (id >= 0),
                    block_id             INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
                    pin_id                  INTEGER,
                    require_pulse_width  REAL NOT NULL DEFAULT 0.0,
                    actual_pulse_width   REAL NOT NULL DEFAULT 0.0,
                    slack                REAL NOT NULL DEFAULT 0.0,
                    clock_id                INTEGER,
                    PRIMARY KEY (version_id, view_id, id)
                )
            """)
            cursor.execute("""
                INSERT INTO min_pulse (
                    version_id, view_id, id, block_id,
                    pin_id, require_pulse_width, actual_pulse_width, slack, clock_id
                )
                SELECT 
                    t.version_id, t.view_id, t.id, t.block_id,
                    sp_p.id, t.require_pulse_width, t.actual_pulse_width, t.slack, sp_c.id
                FROM min_pulse_old t
                LEFT JOIN string_pool sp_p ON t.pin = sp_p.value
                LEFT JOIN string_pool sp_c ON t.clock = sp_c.value
            """)
            cursor.execute("DROP TABLE min_pulse_old")
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_min_pulse_route
                ON min_pulse (version_id, view_id, block_id, id)
            """)
            self.conn.commit()
            print("[Migration] String Pool 遷移完成。")

    def _migrate_timing_path_string_pool_schema(self):
        cursor = self.conn.cursor()
        
        # 1. 檢測 timing_path 是否需要遷移 (若有 start_point 且是舊 TEXT 欄位)
        if self._table_exists("timing_path") and self._table_has_column("timing_path", "start_point"):
            print("[Migration] 偵測到舊版 timing_path 表，開始進行 String Pool 遷移...")
            
            # 收集所有不重複字串，插入到 string_pool 中
            cursor.execute("""
                INSERT OR IGNORE INTO string_pool (value)
                SELECT DISTINCT start_point FROM timing_path WHERE start_point != ''
                UNION
                SELECT DISTINCT end_point FROM timing_path WHERE end_point != ''
                UNION
                SELECT DISTINCT start_point_pin FROM timing_path WHERE start_point_pin != ''
                UNION
                SELECT DISTINCT end_point_pin FROM timing_path WHERE end_point_pin != ''
                UNION
                SELECT DISTINCT launch_clock FROM timing_path WHERE launch_clock != ''
                UNION
                SELECT DISTINCT capture_clock FROM timing_path WHERE capture_clock != ''
            """)
            self.conn.commit()
            
            if self._table_exists("timing_path_detail") and self._table_has_column("timing_path_detail", "point"):
                cursor.execute("""
                    INSERT OR IGNORE INTO string_pool (value)
                    SELECT DISTINCT point FROM timing_path_detail WHERE point != ''
                    UNION
                    SELECT DISTINCT cell_type FROM timing_path_detail WHERE cell_type != ''
                """)
                self.conn.commit()
                
            # 遷移 timing_path 表
            cursor.execute("ALTER TABLE timing_path RENAME TO timing_path_old")
            cursor.execute("""
                CREATE TABLE timing_path (
                    id                INTEGER PRIMARY KEY AUTOINCREMENT,
                    version_id        INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
                    view_id           INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
                    block_id          INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
                    mode              TEXT NOT NULL CHECK (mode IN ('setup', 'hold')),
                    status            TEXT NOT NULL CHECK (status IN ('VIOLATED', 'MET')) DEFAULT 'MET',
                    path_group        TEXT NOT NULL DEFAULT '',
                    launch_clock_id   INTEGER,
                    capture_clock_id  INTEGER,
                    gid               INTEGER CHECK (gid IS NULL OR gid > 0),
                    pid               INTEGER CHECK (pid IS NULL OR pid > 0),
                    start_point_id    INTEGER,
                    end_point_id      INTEGER,
                    start_point_pin_id INTEGER,
                    end_point_pin_id  INTEGER,
                    launch_latency    REAL NOT NULL DEFAULT 0.0,
                    capture_latency   REAL NOT NULL DEFAULT 0.0,
                    data_latency      REAL NOT NULL DEFAULT 0.0,
                    clock_skew        REAL NOT NULL DEFAULT 0.0,
                    slack_no_derate   REAL DEFAULT NULL,
                    slack             REAL NOT NULL DEFAULT 0.0,
                    arrival_time      REAL NOT NULL DEFAULT 0.0,
                    required_time     REAL NOT NULL DEFAULT 0.0,
                    raw_timing_path   TEXT NOT NULL DEFAULT '',
                    create_date       TEXT NOT NULL DEFAULT (datetime('now'))
                )
            """)
            cursor.execute("""
                INSERT INTO timing_path (
                    id, version_id, view_id, block_id, mode, status, path_group,
                    launch_clock_id, capture_clock_id, gid, pid,
                    start_point_id, end_point_id, start_point_pin_id, end_point_pin_id,
                    launch_latency, capture_latency, data_latency, clock_skew,
                    slack_no_derate, slack, arrival_time, required_time,
                    raw_timing_path, create_date
                )
                SELECT 
                    t.id, t.version_id, t.view_id, t.block_id, t.mode, t.status, t.path_group,
                    sp_lc.id, sp_cc.id, t.gid, t.pid,
                    sp_sp.id, sp_ep.id, sp_spp.id, sp_epp.id,
                    t.launch_latency, t.capture_latency, t.data_latency, t.clock_skew,
                    t.slack_no_derate, t.slack, t.arrival_time, t.required_time,
                    t.raw_timing_path, t.create_date
                FROM timing_path_old t
                LEFT JOIN string_pool sp_lc ON t.launch_clock = sp_lc.value
                LEFT JOIN string_pool sp_cc ON t.capture_clock = sp_cc.value
                LEFT JOIN string_pool sp_sp ON t.start_point = sp_sp.value
                LEFT JOIN string_pool sp_ep ON t.end_point = sp_ep.value
                LEFT JOIN string_pool sp_spp ON t.start_point_pin = sp_spp.value
                LEFT JOIN string_pool sp_epp ON t.end_point_pin = sp_epp.value
            """)
            cursor.execute("DROP TABLE timing_path_old")
            self.conn.commit()
            
            # 重新建立 timing_path 的 indexes
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_timing_path_group_scan
                ON timing_path (version_id, view_id, block_id, mode, path_group)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_timing_path_gid_pid
                ON timing_path (version_id, view_id, mode, gid, pid)
            """)
            self.conn.commit()
            
            # 遷移 timing_path_detail 表
            if self._table_exists("timing_path_detail") and self._table_has_column("timing_path_detail", "point"):
                cursor.execute("ALTER TABLE timing_path_detail RENAME TO timing_path_detail_old")
                cursor.execute("""
                    CREATE TABLE timing_path_detail (
                        id               INTEGER PRIMARY KEY AUTOINCREMENT,
                        timing_path_id   INTEGER NOT NULL REFERENCES timing_path(id) ON DELETE CASCADE,
                        data_type        TEXT NOT NULL CHECK (data_type IN ('arrival', 'data_path', 'required')),
                        line_idx         INTEGER NOT NULL,
                        point_id         INTEGER,
                        cell_type_id     INTEGER,
                        net              TEXT NOT NULL DEFAULT '',
                        fanout           TEXT NOT NULL DEFAULT '',
                        cap              TEXT NOT NULL DEFAULT '',
                        mean             TEXT NOT NULL DEFAULT '',
                        sensit           TEXT NOT NULL DEFAULT '',
                        trans            TEXT NOT NULL DEFAULT '',
                        dtrans           TEXT NOT NULL DEFAULT '',
                        derate           TEXT NOT NULL DEFAULT '',
                        delta            TEXT NOT NULL DEFAULT '',
                        incr             TEXT NOT NULL DEFAULT '',
                        annotation_symbol TEXT NOT NULL DEFAULT '',
                        flags            TEXT NOT NULL DEFAULT '',
                        path             TEXT NOT NULL DEFAULT '',
                        voltage          TEXT NOT NULL DEFAULT '',
                        location         TEXT NOT NULL DEFAULT ''
                    )
                """)
                cursor.execute("""
                    INSERT INTO timing_path_detail (
                        id, timing_path_id, data_type, line_idx, point_id, cell_type_id, net,
                        fanout, cap, mean, sensit, trans, dtrans, derate, delta, incr,
                        annotation_symbol, flags, path, voltage, location
                    )
                    SELECT 
                        t.id, t.timing_path_id, t.data_type, t.line_idx, sp_p.id, sp_c.id, t.net,
                        t.fanout, t.cap, t.mean, t.sensit, t.trans, t.dtrans, t.derate, t.delta, t.incr,
                        t.annotation_symbol, t.flags, t.path, t.voltage, t.location
                    FROM timing_path_detail_old t
                    LEFT JOIN string_pool sp_p ON t.point = sp_p.value
                    LEFT JOIN string_pool sp_c ON t.cell_type = sp_c.value
                """)
                cursor.execute("DROP TABLE timing_path_detail_old")
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_timing_path_detail_timing_path
                    ON timing_path_detail (timing_path_id, data_type)
                """)
                self.conn.commit()
            print("[Migration] timing_path 與 detail 遷移完成。")

    def get_or_create_string_ids_bulk(self, strings: list) -> dict:
        if not strings:
            return {}
        
        unique_strings = list(set(str(s) for s in strings if s is not None and str(s).strip() != ""))
        if not unique_strings:
            return {}
            
        cursor = self.conn.cursor()
        
        # 1. 查詢已經存在的 string_id
        existing = {}
        BATCH_LIMIT = 900
        for i in range(0, len(unique_strings), BATCH_LIMIT):
            chunk = unique_strings[i:i+BATCH_LIMIT]
            placeholders = ",".join(["?"] * len(chunk))
            cursor.execute(f"SELECT value, id FROM string_pool WHERE value IN ({placeholders})", chunk)
            for val, s_id in cursor.fetchall():
                existing[val] = s_id
                
        # 2. 找出哪些是缺失的，並 INSERT OR IGNORE
        missing = [s for s in unique_strings if s not in existing]
        if missing:
            insert_sql = "INSERT OR IGNORE INTO string_pool (value) VALUES (?)"
            cursor.executemany(insert_sql, [(m,) for m in missing])
            
            # 3. 再次查詢缺失的，把新生成的 id 補齊
            for i in range(0, len(missing), BATCH_LIMIT):
                chunk = missing[i:i+BATCH_LIMIT]
                placeholders = ",".join(["?"] * len(chunk))
                cursor.execute(f"SELECT value, id FROM string_pool WHERE value IN ({placeholders})", chunk)
                for val, s_id in cursor.fetchall():
                    existing[val] = s_id
                    
        return existing

    def _migrate_critical_path_finder_schema(self):
        """
        Ensure critical_path_finder has all required columns for current checkers.
        """
        cursor = self.conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS critical_path_finder (
                id                           INTEGER PRIMARY KEY AUTOINCREMENT,
                timing_path_id               INTEGER NOT NULL UNIQUE REFERENCES timing_path(id) ON DELETE CASCADE,
                setup_at_same_cycle_flag     INTEGER NOT NULL DEFAULT 0,
                setup_at_same_cycle_target   TEXT NOT NULL DEFAULT '[]',
                hold_at_diff_cycle_flag      INTEGER NOT NULL DEFAULT 0,
                hold_at_diff_cycle_target    TEXT NOT NULL DEFAULT '[]',
                different_clock_source_flag  INTEGER NOT NULL DEFAULT 0,
                different_clock_source_target TEXT NOT NULL DEFAULT '[]',
                latest_common_point_flag     INTEGER NOT NULL DEFAULT 0,
                latest_common_point_target   TEXT NOT NULL DEFAULT '[]',
                cell_delay_flag              INTEGER NOT NULL DEFAULT 0,
                cell_delay_target            TEXT NOT NULL DEFAULT '[]',
                transition_delay_flag        INTEGER NOT NULL DEFAULT 0,
                transition_delay_target      TEXT NOT NULL DEFAULT '[]',
                large_fanout_flag           INTEGER NOT NULL DEFAULT 0,
                large_fanout_target         TEXT NOT NULL DEFAULT '[]',
                large_cap_flag              INTEGER NOT NULL DEFAULT 0,
                large_cap_target            TEXT NOT NULL DEFAULT '[]',
                large_uncertainty_flag       INTEGER NOT NULL DEFAULT 0,
                large_uncertainty_target     TEXT NOT NULL DEFAULT '[]',
                IO_delay_flag                INTEGER NOT NULL DEFAULT 0,
                IO_delay_target              TEXT NOT NULL DEFAULT '[]',
                wrong_rc_annotated_type_flag INTEGER NOT NULL DEFAULT 0,
                wrong_rc_annotated_type_target TEXT NOT NULL DEFAULT '[]',
                delta_trans_flag             INTEGER NOT NULL DEFAULT 0,
                delta_trans_target           TEXT NOT NULL DEFAULT '[]',
                delta_delay_flag             INTEGER NOT NULL DEFAULT 0,
                delta_delay_target           TEXT NOT NULL DEFAULT '[]',
                large_library_setup_value_flag INTEGER NOT NULL DEFAULT 0,
                large_library_setup_value_target TEXT NOT NULL DEFAULT '[]',
                large_library_hold_value_flag INTEGER NOT NULL DEFAULT 0,
                large_library_hold_value_target TEXT NOT NULL DEFAULT '[]',
                clock_network_ideal_flag    INTEGER NOT NULL DEFAULT 0,
                clock_network_ideal_target  TEXT NOT NULL DEFAULT '[]',
                create_date                  TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_critical_path_finder_timing_path
            ON critical_path_finder (timing_path_id)
        """)
        if not self._table_has_column("critical_path_finder", "hold_at_diff_cycle_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN hold_at_diff_cycle_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "hold_at_diff_cycle_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN hold_at_diff_cycle_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "different_clock_source_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN different_clock_source_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "different_clock_source_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN different_clock_source_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "latest_common_point_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN latest_common_point_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "latest_common_point_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN latest_common_point_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "cell_delay_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN cell_delay_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "cell_delay_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN cell_delay_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "transition_delay_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN transition_delay_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "transition_delay_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN transition_delay_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "large_fanout_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_fanout_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "large_fanout_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_fanout_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "large_cap_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_cap_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "large_cap_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_cap_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "large_uncertainty_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_uncertainty_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "large_uncertainty_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_uncertainty_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "IO_delay_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN IO_delay_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "IO_delay_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN IO_delay_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "wrong_rc_annotated_type_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN wrong_rc_annotated_type_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "wrong_rc_annotated_type_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN wrong_rc_annotated_type_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "delta_trans_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN delta_trans_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "delta_trans_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN delta_trans_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "delta_delay_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN delta_delay_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "delta_delay_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN delta_delay_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "large_library_setup_value_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_library_setup_value_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "large_library_setup_value_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_library_setup_value_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "large_library_hold_value_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_library_hold_value_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "large_library_hold_value_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN large_library_hold_value_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "clock_network_ideal_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN clock_network_ideal_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "clock_network_ideal_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN clock_network_ideal_target TEXT NOT NULL DEFAULT '[]'"
            )
        if not self._table_has_column("critical_path_finder", "helf_cycle_path_flag"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN helf_cycle_path_flag INTEGER NOT NULL DEFAULT 0"
            )
        if not self._table_has_column("critical_path_finder", "helf_cycle_path_target"):
            cursor.execute(
                "ALTER TABLE critical_path_finder "
                "ADD COLUMN helf_cycle_path_target TEXT NOT NULL DEFAULT '[]'"
            )
        self.conn.commit()

    def _migrate_timing_path_detail_schema(self):
        """
        Ensure timing_path_detail table exists and aligns with latest schema:
        - remove legacy tans
        - add dtrans / derate / delta / cell_type / fanout / cap / annotation_symbol / voltage / location
        - keep column order as: point, cell_type, fanout, cap, mean...
        """
        cursor = self.conn.cursor()
        if self._table_has_column("timing_path_detail", "point_id"):
            return
        if not self._table_exists("timing_path_detail"):
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS timing_path_detail (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    timing_path_id   INTEGER NOT NULL REFERENCES timing_path(id) ON DELETE CASCADE,
                    data_type        TEXT NOT NULL CHECK (data_type IN ('arrival', 'data_path', 'required')),
                    line_idx         INTEGER NOT NULL,
                    point            TEXT NOT NULL DEFAULT '',
                    cell_type        TEXT NOT NULL DEFAULT '',
                    fanout           TEXT NOT NULL DEFAULT '',
                    cap              TEXT NOT NULL DEFAULT '',
                    mean             TEXT NOT NULL DEFAULT '',
                    sensit           TEXT NOT NULL DEFAULT '',
                    trans            TEXT NOT NULL DEFAULT '',
                    dtrans           TEXT NOT NULL DEFAULT '',
                    derate           TEXT NOT NULL DEFAULT '',
                    delta            TEXT NOT NULL DEFAULT '',
                    incr             TEXT NOT NULL DEFAULT '',
                    annotation_symbol TEXT NOT NULL DEFAULT '',
                    path             TEXT NOT NULL DEFAULT '',
                    voltage          TEXT NOT NULL DEFAULT '',
                    location         TEXT NOT NULL DEFAULT ''
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_timing_path_detail_timing_path
                ON timing_path_detail (timing_path_id, data_type)
            """)
            self.conn.commit()
            return

        has_trans = self._table_has_column("timing_path_detail", "trans")
        has_tans = self._table_has_column("timing_path_detail", "tans")
        has_dtrans = self._table_has_column("timing_path_detail", "dtrans")
        has_derate = self._table_has_column("timing_path_detail", "derate")
        has_delta = self._table_has_column("timing_path_detail", "delta")
        has_cell_type = self._table_has_column("timing_path_detail", "cell_type")
        has_fanout = self._table_has_column("timing_path_detail", "fanout")
        has_cap = self._table_has_column("timing_path_detail", "cap")
        has_voltage = self._table_has_column("timing_path_detail", "voltage")
        has_location = self._table_has_column("timing_path_detail", "location")
        has_annotation_symbol = self._table_has_column(
            "timing_path_detail", "annotation_symbol"
        )
        allows_data_path = self._timing_path_detail_allows_data_path()

        current_columns = self._get_table_columns("timing_path_detail")
        try:
            point_idx = current_columns.index("point")
        except ValueError:
            point_idx = -1
        try:
            cell_type_idx = current_columns.index("cell_type")
        except ValueError:
            cell_type_idx = -1
        try:
            fanout_idx = current_columns.index("fanout")
        except ValueError:
            fanout_idx = -1
        try:
            cap_idx = current_columns.index("cap")
        except ValueError:
            cap_idx = -1
        try:
            annotation_symbol_idx = current_columns.index("annotation_symbol")
        except ValueError:
            annotation_symbol_idx = -1
        cell_type_after_point = (
            point_idx >= 0 and cell_type_idx >= 0 and cell_type_idx == point_idx + 1
        )
        fanout_cap_after_cell_type = (
            cell_type_idx >= 0
            and fanout_idx >= 0
            and cap_idx >= 0
            and fanout_idx == cell_type_idx + 1
            and cap_idx == fanout_idx + 1
        )
        annotation_between_incr_path = False
        try:
            incr_idx = current_columns.index("incr")
            path_idx = current_columns.index("path")
            annotation_between_incr_path = (
                annotation_symbol_idx >= 0 and annotation_symbol_idx == incr_idx + 1 and path_idx == annotation_symbol_idx + 1
            )
        except ValueError:
            annotation_between_incr_path = False

        # Rebuild when schema/order does not match.
        rebuild_needed = (
            has_tans
            or not has_dtrans
            or not has_derate
            or not has_delta
            or not has_cell_type
            or not has_fanout
            or not has_cap
            or not has_voltage
            or not has_location
            or not has_annotation_symbol
            or not allows_data_path
            or not cell_type_after_point
            or not fanout_cap_after_cell_type
            or not annotation_between_incr_path
        )

        if rebuild_needed:
            source_trans = "trans" if has_trans else "''"
            if has_dtrans:
                source_dtrans = "dtrans"
            elif has_tans:
                source_dtrans = "tans"
            else:
                source_dtrans = "''"
            source_derate = "derate" if has_derate else "''"
            source_delta = "delta" if has_delta else "''"
            source_cell_type = "cell_type" if has_cell_type else "''"
            source_fanout = "fanout" if has_fanout else "''"
            source_cap = "cap" if has_cap else "''"
            source_voltage = "voltage" if has_voltage else "''"
            source_location = "location" if has_location else "''"
            source_annotation_symbol = (
                "annotation_symbol" if has_annotation_symbol else "''"
            )

            cursor.execute("DROP TABLE IF EXISTS timing_path_detail_new")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS timing_path_detail_new (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    timing_path_id   INTEGER NOT NULL REFERENCES timing_path(id) ON DELETE CASCADE,
                    data_type        TEXT NOT NULL CHECK (data_type IN ('arrival', 'data_path', 'required')),
                    line_idx         INTEGER NOT NULL,
                    point            TEXT NOT NULL DEFAULT '',
                    cell_type        TEXT NOT NULL DEFAULT '',
                    fanout           TEXT NOT NULL DEFAULT '',
                    cap              TEXT NOT NULL DEFAULT '',
                    mean             TEXT NOT NULL DEFAULT '',
                    sensit           TEXT NOT NULL DEFAULT '',
                    trans            TEXT NOT NULL DEFAULT '',
                    dtrans           TEXT NOT NULL DEFAULT '',
                    derate           TEXT NOT NULL DEFAULT '',
                    delta            TEXT NOT NULL DEFAULT '',
                    incr             TEXT NOT NULL DEFAULT '',
                    annotation_symbol TEXT NOT NULL DEFAULT '',
                    path             TEXT NOT NULL DEFAULT '',
                    voltage          TEXT NOT NULL DEFAULT '',
                    location         TEXT NOT NULL DEFAULT ''
                )
            """)
            cursor.execute(
                f"""
                INSERT INTO timing_path_detail_new (
                    id, timing_path_id, data_type, line_idx, point,
                    cell_type, fanout, cap,
                    mean, sensit, trans, dtrans, derate, delta, incr, annotation_symbol, path, voltage, location
                )
                SELECT
                    id, timing_path_id, data_type, line_idx, point,
                    {source_cell_type},
                    {source_fanout},
                    {source_cap},
                    mean, sensit,
                    {source_trans},
                    {source_dtrans},
                    {source_derate},
                    {source_delta},
                    incr,
                    {source_annotation_symbol},
                    path,
                    {source_voltage},
                    {source_location}
                FROM timing_path_detail
                """
            )
            cursor.execute("DROP TABLE timing_path_detail")
            cursor.execute("ALTER TABLE timing_path_detail_new RENAME TO timing_path_detail")

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_timing_path_detail_timing_path
            ON timing_path_detail (timing_path_id, data_type)
        """)
        self.conn.commit()

    def _migrate_tempus_detail_columns(self):
        """Add optional Tempus full-clock columns without rebuilding existing detail data."""
        if not self._table_exists("timing_path_detail"):
            return
        for column in ("net", "flags"):
            if not self._table_has_column("timing_path_detail", column):
                self.conn.execute(
                    f"ALTER TABLE timing_path_detail ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
                )
        self.conn.commit()

    def _migrate_fp_shape_schema(self):
        """
        Ensure fp_shape table exists for floorplan shape data.
        """
        cursor = self.conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fp_shape (
                version_name   TEXT NOT NULL DEFAULT '',
                design_name    TEXT NOT NULL DEFAULT '',
                item           TEXT NOT NULL DEFAULT '',
                llx            REAL NOT NULL DEFAULT 0.0,
                lly            REAL NOT NULL DEFAULT 0.0,
                urx            REAL NOT NULL DEFAULT 0.0,
                ury            REAL NOT NULL DEFAULT 0.0
            )
        """)

        required_columns = [
            ("version_name", "TEXT NOT NULL DEFAULT ''"),
            ("design_name", "TEXT NOT NULL DEFAULT ''"),
            ("item", "TEXT NOT NULL DEFAULT ''"),
            ("llx", "REAL NOT NULL DEFAULT 0.0"),
            ("lly", "REAL NOT NULL DEFAULT 0.0"),
            ("urx", "REAL NOT NULL DEFAULT 0.0"),
            ("ury", "REAL NOT NULL DEFAULT 0.0"),
        ]
        for column_name, column_def in required_columns:
            if not self._table_has_column("fp_shape", column_name):
                cursor.execute(
                    f"ALTER TABLE fp_shape ADD COLUMN {column_name} {column_def}"
                )

        if self._table_has_column("fp_shape", "version"):
            cursor.execute("""
                UPDATE fp_shape
                   SET version_name = version
                 WHERE TRIM(COALESCE(version_name, '')) = ''
                   AND TRIM(COALESCE(version, '')) != ''
            """)

        cursor.execute("""
            DELETE FROM fp_shape
             WHERE rowid NOT IN (
                 SELECT MIN(rowid)
                   FROM fp_shape
                  GROUP BY design_name, version_name, item
             )
        """)

        cursor.execute("DROP INDEX IF EXISTS idx_fp_shape_version_item")
        cursor.execute("DROP INDEX IF EXISTS idx_fp_shape_design_version_item")
        cursor.execute("DROP INDEX IF EXISTS idx_fp_shape_design_item")
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_fp_shape_design_version_item
            ON fp_shape (design_name, version_name, item)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_fp_shape_design_item
            ON fp_shape (design_name, item)
        """)
        self.conn.commit()

    def insert_or_get_version(
        self, version_name: str, parser_path: str, process_number: int = 0
    ) -> int:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT version_id FROM basic_info WHERE version_name = ?", 
            (version_name,)
        )
        row = cursor.fetchone()
        if row:
            cursor.execute(
                "UPDATE basic_info SET parser_path = ?, process_number = ? "
                "WHERE version_id = ?",
                (parser_path, int(process_number), int(row[0])),
            )
            self.conn.commit()
            return row[0]
            
        cursor.execute(
            "INSERT INTO basic_info (version_name, parser_path, process_number) "
            "VALUES (?, ?, ?)",
            (version_name, parser_path, int(process_number))
        )
        self.conn.commit()
        row_id = cursor.lastrowid
        if row_id is None:
            raise RuntimeError("insert_or_get_version: 無法取得新建立的 version_id")
        return int(row_id)

    def get_process_number(self, version_id: int) -> int:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT process_number FROM basic_info WHERE version_id = ?",
            (int(version_id),),
        )
        row = cursor.fetchone()
        if not row:
            return 0
        try:
            return int(row[0] or 0)
        except (TypeError, ValueError):
            return 0

    def insert_block_mapping(self, version_id: int, block_mapping: dict):
        cursor = self.conn.cursor()
        normalized = {}
        for b_name, keywords in (block_mapping or {}).items():
            block_key = str(b_name).strip()
            if not block_key:
                continue
            if isinstance(keywords, list):
                value_str = ",".join(str(x) for x in keywords)
            else:
                value_str = str(keywords)
            normalized[block_key] = value_str

        # Keep deterministic fallback block for unmapped paths.
        if "top" not in normalized:
            normalized["top"] = "fallback_for_unmapped"

        upsert_sql = """
            INSERT INTO block_mapping (version_id, block_key, block_value)
            VALUES (?, ?, ?)
            ON CONFLICT(version_id, block_key) DO UPDATE SET
                block_value = excluded.block_value
        """
        upsert_rows = [(version_id, key, value) for key, value in normalized.items()]
        cursor.executemany(upsert_sql, upsert_rows)

        # Remove obsolete blocks for this version when block_list is changed.
        keep_keys = list(normalized.keys())
        placeholders = ", ".join(["?"] * len(keep_keys))
        cursor.execute(
            f"""
            DELETE FROM block_mapping
             WHERE version_id = ?
               AND block_key NOT IN ({placeholders})
            """,
            [version_id, *keep_keys],
        )
        self.conn.commit()

    def clear_version_raw_data(self, version_id: int):
        """
        Clear parser raw tables for one version before re-parse.
        This keeps rerun behavior deterministic and prevents timing_path accumulation.
        """
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM home_summary_ready WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM home_all_summary WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM parser_files WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM skip_error WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM timing_path WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM data_transition WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM clock_transition WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM capacitance WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM min_pulse WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM noise WHERE version_id = ?", (version_id,))
        cursor.execute("DELETE FROM double_switch_si WHERE version_id = ?", (version_id,))
        self.conn.commit()

    def insert_skip_errors_bulk(self, rows: list):
        """Store rejected paths separately from the validated timing-path facts."""
        if not rows:
            return
        self.conn.executemany(
            """INSERT INTO skip_error
               (version_id, view_id, block_id, mode, source_file, path_number,
                path_group, start_point, end_point, raw_timing_path)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(
                row.get("version_id"), row.get("view_id"), row.get("block_id"),
                row.get("mode", ""), row.get("source_file", ""), int(row.get("path_number", 0)),
                row.get("path_group", ""), row.get("start_point", ""), row.get("end_point", ""),
                row.get("raw_timing_path", ""),
            ) for row in rows],
        )
        self.conn.commit()

    def get_block_id_map(self, version_id: int) -> dict:
        """Returns {block_key: block_id} dictionary for quick lookup."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT block_key, block_id FROM block_mapping WHERE version_id = ?", (version_id,))
        return {row[0]: row[1] for row in cursor.fetchall()}

    def get_or_create_view(self, version_id: int, view_name: str) -> int:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT view_id FROM view_info WHERE version_id = ? AND view_name = ?", 
            (version_id, view_name)
        )
        row = cursor.fetchone()
        if row:
            return row[0]
            
        cursor.execute(
            "INSERT INTO view_info (version_id, view_name) VALUES (?, ?)",
            (version_id, view_name)
        )
        self.conn.commit()
        row_id = cursor.lastrowid
        if row_id is None:
            raise RuntimeError("get_or_create_view: 無法取得新建立的 view_id")
        return int(row_id)

    def register_parser_file(self, version_id: int, view_id: int, mode: str, file_path: str):
        normalized_mode = str(mode or "").strip().lower() or "unknown"
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT INTO parser_files (version_id, view_id, mode, file_path)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(version_id, view_id, file_path) DO UPDATE SET
                mode = excluded.mode
        """, (version_id, view_id, normalized_mode, file_path))
        self.conn.commit()

    def insert_timing_paths_bulk(self, paths: list):
        """
        paths is a list of dictionaries with matching keys for the timing_path table.
        It assumes the data is fully populated for inserting into timing_path.
        """
        if not paths:
            return

        required_numeric_fields = (
            "launch_latency", "capture_latency", "data_latency", "clock_skew",
            "slack_no_derate", "slack", "arrival_time", "required_time",
        )
        # Validate the whole batch before opening a transaction. A missing parser
        # result must fail with its field name instead of becoming database 0.0.
        for path_index, path in enumerate(paths):
            for field_name in required_numeric_fields:
                try:
                    _required_timing_float(path, field_name)
                except (TypeError, ValueError) as exc:
                    startpoint = path.get("start_point") or "<unknown>"
                    raise ValueError(
                        f"timing path batch item {path_index} ({startpoint}): {exc}"
                    ) from exc

        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.cursor()

        # 1. 收集該批次 timing_path 及其 details 中所有需要轉換的字串
        strings_to_resolve = []
        for path in paths:
            strings_to_resolve.append(str(path.get("launch_clock", "")))
            strings_to_resolve.append(str(path.get("capture_clock", "")))
            strings_to_resolve.append(str(path.get("start_point", "")))
            strings_to_resolve.append(str(path.get("end_point", "")))
            strings_to_resolve.append(str(path.get("start_point_pin", "")))
            strings_to_resolve.append(str(path.get("end_point_pin", "")))
            for d in (path.get("timing_path_detail") or []):
                strings_to_resolve.append(str(d.get("point", "")))
                strings_to_resolve.append(str(d.get("cell_type", "")))

        # 2. 轉換為 ID (雙層快取與延遲寫入邏輯)
        unique_strings = list(set(s for s in strings_to_resolve if s is not None and s.strip() != ""))
        str_to_id = {}
        dirty_strings = []

        for s in unique_strings:
            if s in self.global_string_cache:
                str_to_id[s] = self.global_string_cache[s]
            else:
                dirty_strings.append(s)

        # 對於未命中的 dirty_strings，我們在同一 Transaction 內一次性 INSERT OR IGNORE 與 SELECT
        if dirty_strings:
            # 2.1 批量插入
            BATCH_LIMIT = 900
            for i in range(0, len(dirty_strings), BATCH_LIMIT):
                chunk = dirty_strings[i : i + BATCH_LIMIT]
                placeholders = ", ".join(["(?)"] * len(chunk))
                cursor.execute(f"INSERT OR IGNORE INTO string_pool (value) VALUES {placeholders}", chunk)

            # 2.2 重新 SELECT 真實 ID
            for i in range(0, len(dirty_strings), BATCH_LIMIT):
                chunk = dirty_strings[i : i + BATCH_LIMIT]
                placeholders = ", ".join(["?"] * len(chunk))
                cursor.execute(f"SELECT value, id FROM string_pool WHERE value IN ({placeholders})", chunk)
                for val, id_val in cursor.fetchall():
                    str_to_id[val] = id_val
                    # 同時更新到進程私有快取
                    self.global_string_cache[val] = id_val

        # 3. 批量寫入 timing_path
        timing_columns = [
            "version_id",
            "view_id",
            "block_id",
            "mode",
            "status",
            "path_group",
            "launch_clock_id",
            "capture_clock_id",
            "start_point_id",
            "end_point_id",
            "start_point_pin_id",
            "end_point_pin_id",
            "launch_latency",
            "capture_latency",
            "data_latency",
            "clock_skew",
            "slack_no_derate",
            "slack",
            "arrival_time",
            "required_time",
            "raw_timing_path",
        ]
        columns = ", ".join(timing_columns)
        placeholders = ", ".join(["?"] * len(timing_columns))
        sql = f"INSERT INTO timing_path ({columns}) VALUES ({placeholders})"

        cpf_sql = """
            INSERT INTO critical_path_finder (
                timing_path_id,
                setup_at_same_cycle_flag,
                setup_at_same_cycle_target,
                hold_at_diff_cycle_flag,
                hold_at_diff_cycle_target,
                different_clock_source_flag,
                different_clock_source_target,
                latest_common_point_flag,
                latest_common_point_target,
                cell_delay_flag,
                cell_delay_target,
                transition_delay_flag,
                transition_delay_target,
                large_fanout_flag,
                large_fanout_target,
                large_cap_flag,
                large_cap_target,
                large_uncertainty_flag,
                large_uncertainty_target,
                IO_delay_flag,
                IO_delay_target,
                wrong_rc_annotated_type_flag,
                wrong_rc_annotated_type_target,
                delta_trans_flag,
                delta_trans_target,
                delta_delay_flag,
                delta_delay_target,
                large_library_setup_value_flag,
                large_library_setup_value_target,
                large_library_hold_value_flag,
                large_library_hold_value_target,
                clock_network_ideal_flag,
                clock_network_ideal_target,
                helf_cycle_path_flag,
                helf_cycle_path_target
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(timing_path_id) DO UPDATE SET
                setup_at_same_cycle_flag = excluded.setup_at_same_cycle_flag,
                setup_at_same_cycle_target = excluded.setup_at_same_cycle_target,
                hold_at_diff_cycle_flag = excluded.hold_at_diff_cycle_flag,
                hold_at_diff_cycle_target = excluded.hold_at_diff_cycle_target,
                different_clock_source_flag = excluded.different_clock_source_flag,
                different_clock_source_target = excluded.different_clock_source_target,
                latest_common_point_flag = excluded.latest_common_point_flag,
                latest_common_point_target = excluded.latest_common_point_target,
                cell_delay_flag = excluded.cell_delay_flag,
                cell_delay_target = excluded.cell_delay_target,
                transition_delay_flag = excluded.transition_delay_flag,
                transition_delay_target = excluded.transition_delay_target,
                large_fanout_flag = excluded.large_fanout_flag,
                large_fanout_target = excluded.large_fanout_target,
                large_cap_flag = excluded.large_cap_flag,
                large_cap_target = excluded.large_cap_target,
                large_uncertainty_flag = excluded.large_uncertainty_flag,
                large_uncertainty_target = excluded.large_uncertainty_target,
                IO_delay_flag = excluded.IO_delay_flag,
                IO_delay_target = excluded.IO_delay_target,
                wrong_rc_annotated_type_flag = excluded.wrong_rc_annotated_type_flag,
                wrong_rc_annotated_type_target = excluded.wrong_rc_annotated_type_target,
                delta_trans_flag = excluded.delta_trans_flag,
                delta_trans_target = excluded.delta_trans_target,
                delta_delay_flag = excluded.delta_delay_flag,
                delta_delay_target = excluded.delta_delay_target,
                large_library_setup_value_flag = excluded.large_library_setup_value_flag,
                large_library_setup_value_target = excluded.large_library_setup_value_target,
                large_library_hold_value_flag = excluded.large_library_hold_value_flag,
                large_library_hold_value_target = excluded.large_library_hold_value_target,
                clock_network_ideal_flag = excluded.clock_network_ideal_flag,
                clock_network_ideal_target = excluded.clock_network_ideal_target,
                helf_cycle_path_flag = excluded.helf_cycle_path_flag,
                helf_cycle_path_target = excluded.helf_cycle_path_target
        """

        for path in paths:
            row_values = [
                int(path.get("version_id")),
                int(path.get("view_id")),
                int(path.get("block_id")),
                str(path.get("mode")),
                str(path.get("status")),
                str(path.get("path_group")),
                str_to_id.get(str(path.get("launch_clock", ""))),
                str_to_id.get(str(path.get("capture_clock", ""))),
                str_to_id.get(str(path.get("start_point", ""))),
                str_to_id.get(str(path.get("end_point", ""))),
                str_to_id.get(str(path.get("start_point_pin", ""))),
                str_to_id.get(str(path.get("end_point_pin", ""))),
                _required_timing_float(path, "launch_latency"),
                _required_timing_float(path, "capture_latency"),
                _required_timing_float(path, "data_latency"),
                _required_timing_float(path, "clock_skew"),
                _required_timing_float(path, "slack_no_derate"),
                _required_timing_float(path, "slack"),
                _required_timing_float(path, "arrival_time"),
                _required_timing_float(path, "required_time"),
                zlib.compress(str(path.get("raw_timing_path", "")).encode('utf-8')) if path.get("raw_timing_path") else b'',
            ]
            cursor.execute(sql, tuple(row_values))
            timing_path_id = int(cursor.lastrowid)

            cpf_payload = path.get("critical_path_finder") or {}
            setup_flag = bool(cpf_payload.get("setup_at_same_cycle_flag", False))
            setup_target_raw = cpf_payload.get("setup_at_same_cycle_target", [])
            hold_flag = bool(cpf_payload.get("hold_at_diff_cycle_flag", False))
            hold_target_raw = cpf_payload.get("hold_at_diff_cycle_target", [])
            different_clock_source_flag = bool(
                cpf_payload.get("different_clock_source_flag", False)
            )
            different_clock_source_target_raw = cpf_payload.get(
                "different_clock_source_target", []
            )
            latest_common_point_flag = bool(
                cpf_payload.get("latest_common_point_flag", False)
            )
            latest_common_point_target_raw = cpf_payload.get(
                "latest_common_point_target", []
            )
            cell_delay_flag = bool(cpf_payload.get("cell_delay_flag", False))
            cell_delay_target_raw = cpf_payload.get("cell_delay_target", [])
            transition_delay_flag = bool(
                cpf_payload.get("transition_delay_flag", False)
            )
            transition_delay_target_raw = cpf_payload.get(
                "transition_delay_target", []
            )
            large_fanout_flag = bool(
                cpf_payload.get("large_fanout_flag", False)
            )
            large_fanout_target_raw = cpf_payload.get(
                "large_fanout_target", []
            )
            large_cap_flag = bool(
                cpf_payload.get("large_cap_flag", False)
            )
            large_cap_target_raw = cpf_payload.get(
                "large_cap_target", []
            )
            large_uncertainty_flag = bool(
                cpf_payload.get("large_uncertainty_flag", False)
            )
            large_uncertainty_target_raw = cpf_payload.get(
                "large_uncertainty_target", []
            )
            IO_delay_flag = bool(cpf_payload.get("IO_delay_flag", False))
            IO_delay_target_raw = cpf_payload.get("IO_delay_target", [])
            wrong_rc_annotated_type_flag = bool(
                cpf_payload.get("wrong_rc_annotated_type_flag", False)
            )
            wrong_rc_annotated_type_target_raw = cpf_payload.get(
                "wrong_rc_annotated_type_target", []
            )
            delta_trans_flag = bool(cpf_payload.get("delta_trans_flag", False))
            delta_trans_target_raw = cpf_payload.get("delta_trans_target", [])
            delta_delay_flag = bool(cpf_payload.get("delta_delay_flag", False))
            delta_delay_target_raw = cpf_payload.get("delta_delay_target", [])
            large_library_setup_value_flag = bool(
                cpf_payload.get("large_library_setup_value_flag", False)
            )
            large_library_setup_value_target_raw = cpf_payload.get(
                "large_library_setup_value_target", []
            )
            large_library_hold_value_flag = bool(
                cpf_payload.get("large_library_hold_value_flag", False)
            )
            large_library_hold_value_target_raw = cpf_payload.get(
                "large_library_hold_value_target", []
            )
            clock_network_ideal_flag = bool(
                cpf_payload.get("clock_network_ideal_flag", False)
            )
            clock_network_ideal_target_raw = cpf_payload.get(
                "clock_network_ideal_target", []
            )
            helf_cycle_path_flag = bool(
                cpf_payload.get("helf_cycle_path_flag", False)
            )
            helf_cycle_path_target_raw = cpf_payload.get(
                "helf_cycle_path_target", []
            )

            def normalize_targets(raw_value):
                normalized = []
                if isinstance(raw_value, list):
                    normalized = raw_value
                elif isinstance(raw_value, str) and raw_value.strip():
                    try:
                        parsed_targets = json.loads(raw_value)
                        if isinstance(parsed_targets, list):
                            normalized = parsed_targets
                    except json.JSONDecodeError:
                        normalized = []
                return normalized

            normalized_setup_targets = normalize_targets(setup_target_raw)
            normalized_hold_targets = normalize_targets(hold_target_raw)
            normalized_different_clock_source_targets = normalize_targets(
                different_clock_source_target_raw
            )
            normalized_latest_common_point_targets = normalize_targets(
                latest_common_point_target_raw
            )
            normalized_cell_delay_targets = normalize_targets(cell_delay_target_raw)
            normalized_transition_delay_targets = normalize_targets(
                transition_delay_target_raw
            )
            normalized_large_fanout_targets = normalize_targets(
                large_fanout_target_raw
            )
            normalized_large_cap_targets = normalize_targets(
                large_cap_target_raw
            )
            normalized_large_uncertainty_targets = normalize_targets(
                large_uncertainty_target_raw
            )
            normalized_IO_delay_targets = normalize_targets(IO_delay_target_raw)
            normalized_wrong_rc_annotated_type_targets = normalize_targets(
                wrong_rc_annotated_type_target_raw
            )
            normalized_delta_trans_targets = normalize_targets(delta_trans_target_raw)
            normalized_delta_delay_targets = normalize_targets(delta_delay_target_raw)
            normalized_large_library_setup_value_targets = normalize_targets(
                large_library_setup_value_target_raw
            )
            normalized_large_library_hold_value_targets = normalize_targets(
                large_library_hold_value_target_raw
            )
            normalized_clock_network_ideal_targets = normalize_targets(
                clock_network_ideal_target_raw
            )
            normalized_helf_cycle_path_targets = normalize_targets(
                helf_cycle_path_target_raw
            )

            should_insert_cpf = (
                setup_flag
                or hold_flag
                or different_clock_source_flag
                or latest_common_point_flag
                or cell_delay_flag
                or transition_delay_flag
                or large_fanout_flag
                or large_cap_flag
                or large_uncertainty_flag
                or IO_delay_flag
                or wrong_rc_annotated_type_flag
                or delta_trans_flag
                or delta_delay_flag
                or large_library_setup_value_flag
                or large_library_hold_value_flag
                or clock_network_ideal_flag
                or helf_cycle_path_flag
                or bool(normalized_setup_targets)
                or bool(normalized_hold_targets)
                or bool(normalized_different_clock_source_targets)
                or bool(normalized_latest_common_point_targets)
                or bool(normalized_cell_delay_targets)
                or bool(normalized_transition_delay_targets)
                or bool(normalized_large_fanout_targets)
                or bool(normalized_large_cap_targets)
                or bool(normalized_large_uncertainty_targets)
                or bool(normalized_IO_delay_targets)
                or bool(normalized_wrong_rc_annotated_type_targets)
                or bool(normalized_delta_trans_targets)
                or bool(normalized_delta_delay_targets)
                or bool(normalized_large_library_setup_value_targets)
                or bool(normalized_large_library_hold_value_targets)
                or bool(normalized_clock_network_ideal_targets)
                or bool(normalized_helf_cycle_path_targets)
            )
            if should_insert_cpf:
                setup_target_json = json.dumps(normalized_setup_targets, ensure_ascii=False)
                hold_target_json = json.dumps(normalized_hold_targets, ensure_ascii=False)
                different_clock_source_target_json = json.dumps(
                    normalized_different_clock_source_targets, ensure_ascii=False
                )
                latest_common_point_target_json = json.dumps(
                    normalized_latest_common_point_targets, ensure_ascii=False
                )
                cell_delay_target_json = json.dumps(
                    normalized_cell_delay_targets, ensure_ascii=False
                )
                transition_delay_target_json = json.dumps(
                    normalized_transition_delay_targets, ensure_ascii=False
                )
                large_fanout_target_json = json.dumps(
                    normalized_large_fanout_targets, ensure_ascii=False
                )
                large_cap_target_json = json.dumps(
                    normalized_large_cap_targets, ensure_ascii=False
                )
                large_uncertainty_target_json = json.dumps(
                    normalized_large_uncertainty_targets, ensure_ascii=False
                )
                IO_delay_target_json = json.dumps(
                    normalized_IO_delay_targets, ensure_ascii=False
                )
                wrong_rc_annotated_type_target_json = json.dumps(
                    normalized_wrong_rc_annotated_type_targets, ensure_ascii=False
                )
                delta_trans_target_json = json.dumps(
                    normalized_delta_trans_targets, ensure_ascii=False
                )
                delta_delay_target_json = json.dumps(
                    normalized_delta_delay_targets, ensure_ascii=False
                )
                large_library_setup_value_target_json = json.dumps(
                    normalized_large_library_setup_value_targets, ensure_ascii=False
                )
                large_library_hold_value_target_json = json.dumps(
                    normalized_large_library_hold_value_targets, ensure_ascii=False
                )
                clock_network_ideal_target_json = json.dumps(
                    normalized_clock_network_ideal_targets, ensure_ascii=False
                )
                helf_cycle_path_target_json = json.dumps(
                    normalized_helf_cycle_path_targets, ensure_ascii=False
                )
                cursor.execute(
                    cpf_sql,
                    (
                        timing_path_id,
                        int(setup_flag),
                        setup_target_json,
                        int(hold_flag),
                        hold_target_json,
                        int(different_clock_source_flag),
                        different_clock_source_target_json,
                        int(latest_common_point_flag),
                        latest_common_point_target_json,
                        int(cell_delay_flag),
                        cell_delay_target_json,
                        int(transition_delay_flag),
                        transition_delay_target_json,
                        int(large_fanout_flag),
                        large_fanout_target_json,
                        int(large_cap_flag),
                        large_cap_target_json,
                        int(large_uncertainty_flag),
                        large_uncertainty_target_json,
                        int(IO_delay_flag),
                        IO_delay_target_json,
                        int(wrong_rc_annotated_type_flag),
                        wrong_rc_annotated_type_target_json,
                        int(delta_trans_flag),
                        delta_trans_target_json,
                        int(delta_delay_flag),
                        delta_delay_target_json,
                        int(large_library_setup_value_flag),
                        large_library_setup_value_target_json,
                        int(large_library_hold_value_flag),
                        large_library_hold_value_target_json,
                        int(clock_network_ideal_flag),
                        clock_network_ideal_target_json,
                        int(helf_cycle_path_flag),
                        helf_cycle_path_target_json,
                    ),
                )

            # Insert timing_path_detail
            detail_rows = path.get("timing_path_detail") or []
            if detail_rows:
                detail_sql = """
                    INSERT INTO timing_path_detail (
                        timing_path_id, data_type, line_idx, point_id, cell_type_id, net, fanout, cap,
                        mean, sensit, trans, dtrans, derate, delta, incr, annotation_symbol, flags, path, voltage, location
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                detail_values = []
                for d in detail_rows:
                    trans_value = str(d.get("trans", ""))
                    dtrans_value = str(d.get("dtrans", ""))
                    derate_value = str(d.get("derate", ""))
                    delta_value = str(d.get("delta", ""))
                    annotation_symbol_value = str(d.get("annotation_symbol", ""))
                    detail_values.append((
                        timing_path_id,
                        str(d.get("data_type", "")),
                        int(d.get("line_idx", 0)),
                        str_to_id.get(str(d.get("point", ""))),
                        str_to_id.get(str(d.get("cell_type", ""))),
                        str(d.get("net", "")),
                        str(d.get("fanout", "")),
                        str(d.get("cap", "")),
                        str(d.get("mean", "")),
                        str(d.get("sensit", "")),
                        trans_value,
                        dtrans_value,
                        derate_value,
                        delta_value,
                        str(d.get("incr", "")),
                        annotation_symbol_value,
                        str(d.get("flags", "")),
                        str(d.get("path", "")),
                        str(d.get("voltage", "")),
                        str(d.get("location", "")),
                    ))
                cursor.executemany(detail_sql, detail_values)

        self.conn.commit()

    def _insert_transition_bulk(self, table_name: str, rows: list):
        """
        Insert transition rows into one of:
        - data_transition
        - clock_transition
        """
        if not rows:
            return

        if table_name not in ("data_transition", "clock_transition"):
            raise ValueError(f"不支援的 transition table: {table_name}")

        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.cursor()
        
        # 1. 收集字串
        strings_to_resolve = []
        for row in rows:
            for key in ("drive_pin", "drive_cell", "violation_pin", "violation_cell"):
                value = row.get(key)
                if value not in (None, ""):
                    strings_to_resolve.append(str(value))
            
        # 2. 獲取 ID 映射表
        str_to_id = self.get_or_create_string_ids_bulk(strings_to_resolve)

        sql = f"""
            INSERT INTO {table_name} (
                version_id, view_id, nid, block_id,
                drive_pin_id, drive_cell_id,
                violation_pin_id, violation_cell_id,
                max_tr, worst_tr, slack
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(version_id, view_id, nid) DO UPDATE SET
                block_id = excluded.block_id,
                drive_pin_id = excluded.drive_pin_id,
                drive_cell_id = excluded.drive_cell_id,
                violation_pin_id = excluded.violation_pin_id,
                violation_cell_id = excluded.violation_cell_id,
                max_tr = excluded.max_tr,
                worst_tr = excluded.worst_tr,
                slack = excluded.slack
        """

        values_list = []
        for row in rows:
            values_list.append((
                int(row.get("version_id")),
                int(row.get("view_id")),
                int(row.get("nid")),
                int(row.get("block_id")) if row.get("block_id") is not None else None,
                str_to_id.get(str(row.get("drive_pin"))) if row.get("drive_pin") not in (None, "") else None,
                str_to_id.get(str(row.get("drive_cell"))) if row.get("drive_cell") not in (None, "") else None,
                str_to_id.get(str(row.get("violation_pin"))) if row.get("violation_pin") not in (None, "") else None,
                str_to_id.get(str(row.get("violation_cell"))) if row.get("violation_cell") not in (None, "") else None,
                float(row.get("max_tr", 0.0)),
                float(row.get("worst_tr", 0.0)),
                float(row.get("slack", 0.0)),
            ))

        cursor.executemany(sql, values_list)
        self.conn.commit()

    def insert_data_transition_bulk(self, rows: list):
        self._insert_transition_bulk("data_transition", rows)

    def insert_clock_transition_bulk(self, rows: list):
        self._insert_transition_bulk("clock_transition", rows)

    # Backward-compatible wrappers
    def insert_drv_data_transition_bulk(self, rows: list):
        self.insert_data_transition_bulk(rows)

    def insert_drv_clock_transition_bulk(self, rows: list):
        self.insert_clock_transition_bulk(rows)

    def insert_capacitance_bulk(self, rows: list):
        """
        Insert capacitance rows into the capacitance table.
        """
        if not rows:
            return

        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.cursor()
        sql = """
            INSERT INTO capacitance (
                version_id, view_id, cid, block_id,
                pin, require_cap, actual_cap, slack
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(version_id, view_id, cid) DO UPDATE SET
                block_id = excluded.block_id,
                pin = excluded.pin,
                require_cap = excluded.require_cap,
                actual_cap = excluded.actual_cap,
                slack = excluded.slack
        """

        values_list = []
        for row in rows:
            values_list.append((
                int(row.get("version_id")),
                int(row.get("view_id")),
                int(row.get("cid")),
                int(row.get("block_id")) if row.get("block_id") is not None else None,
                str(row.get("pin", "")),
                float(row.get("require_cap", 0.0)),
                float(row.get("actual_cap", 0.0)),
                float(row.get("slack", 0.0)),
            ))

        cursor.executemany(sql, values_list)
        self.conn.commit()

    def insert_min_pulse_bulk(self, rows: list):
        """
        Insert min_pulse rows into the min_pulse table.
        """
        if not rows:
            return

        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.cursor()
        
        # 1. 收集字串
        strings_to_resolve = []
        for row in rows:
            strings_to_resolve.append(str(row.get("pin", "")))
            strings_to_resolve.append(str(row.get("clock", "")))
            
        # 2. 獲取 ID 映射表
        str_to_id = self.get_or_create_string_ids_bulk(strings_to_resolve)

        sql = """
            INSERT INTO min_pulse (
                version_id, view_id, id, block_id,
                pin_id, require_pulse_width, actual_pulse_width, slack, clock_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(version_id, view_id, id) DO UPDATE SET
                block_id = excluded.block_id,
                pin_id = excluded.pin_id,
                require_pulse_width = excluded.require_pulse_width,
                actual_pulse_width = excluded.actual_pulse_width,
                slack = excluded.slack,
                clock_id = excluded.clock_id
        """

        values_list = []
        for row in rows:
            values_list.append((
                int(row.get("version_id")),
                int(row.get("view_id")),
                int(row.get("id")),
                int(row.get("block_id")) if row.get("block_id") is not None else None,
                str_to_id.get(str(row.get("pin", ""))),
                float(row.get("require_pulse_width", 0.0)),
                float(row.get("actual_pulse_width", 0.0)),
                float(row.get("slack", 0.0)),
                str_to_id.get(str(row.get("clock", ""))),
            ))

        cursor.executemany(sql, values_list)
        self.conn.commit()

    def execute_refresh_level_tables(self, version_id: Optional[int] = None):
        """Executes the refresh_level_tables.sql to build Level 0~3 tables."""
        script_path = os.path.join(os.path.dirname(__file__), "refresh_level_tables.sql")
        
        with open(script_path, "r", encoding="utf-8") as f:
            script_raw = f.read()
            
        # SQLite python module execute script does not support easily passing named params (:version_id) 
        # across massive batches of statements in executescript.
        # We will split on standard statement boundaries if needed, but sqlite3 handles binds in execute()
        # Because we need parameter binding, we might have to manually split and execute, or just
        # inject the ID directly for simplicity since it's an integer.
        
        # Safe injection since version_id is int or None
        if version_id is not None:
            # Replace :version_id with actual integer.
            script_content = script_raw.replace(":version_id", str(version_id))
        else:
            # Replace with NULL
            script_content = script_raw.replace(":version_id", "NULL")
            
        # Old Level2 uniqueness cannot be changed with ADD COLUMN. Rebuild the
        # derived table and all routing atomically on the first explicit refresh.
        if not self._table_has_column("level2_groups", "path_group"):
            with open(os.path.join(os.path.dirname(__file__), "schema_sqlite.sql"), encoding="utf-8") as source:
                definition = source.read().split("CREATE TABLE IF NOT EXISTS level2_groups (", 1)[1].split(";", 1)[0]
            script_content = script_raw.replace(":version_id", "NULL")
            migration = ("DROP TABLE level2_groups;\nCREATE TABLE level2_groups (" + definition +
                         ";\nCREATE INDEX idx_level2_block ON level2_groups "
                         "(version_id, mode, block_id, view_id, gid);\n")
            script_content = script_content.replace("BEGIN;", "BEGIN;\n" + migration, 1)
        try:
            self.conn.executescript(script_content)
        except Exception:
            self.conn.rollback()
            raise
        self.conn.commit()

    def insert_noise_bulk(self, rows: list):
        """
        Insert noise rows into the noise table.
        """
        if not rows:
            return

        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.cursor()
        sql = """
            INSERT INTO noise (
                version_id, view_id, nid, block_id,
                mode, noise_region, pin, net,
                width, height, slack
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(version_id, view_id, mode, nid) DO UPDATE SET
                block_id = excluded.block_id,
                noise_region = excluded.noise_region,
                pin = excluded.pin,
                net = excluded.net,
                width = excluded.width,
                height = excluded.height,
                slack = excluded.slack
        """

        values_list = []
        for row in rows:
            values_list.append((
                int(row.get("version_id")),
                int(row.get("view_id")),
                int(row.get("nid")),
                int(row.get("block_id")) if row.get("block_id") is not None else None,
                str(row.get("mode", "")),
                str(row.get("noise_region", "")),
                str(row.get("pin", "")),
                str(row.get("net", "")),
                float(row.get("width", 0.0)),
                float(row.get("height", 0.0)),
                float(row.get("slack", 0.0)),
            ))

        cursor.executemany(sql, values_list)
        self.conn.commit()

    def insert_noise_detail_bulk(self, rows: list):
        """
        Insert aggressor details into the noise_detail table.
        """
        if not rows:
            return

        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.cursor()
        sql = """
            INSERT INTO noise_detail (
                version_id, view_id, mode, nid, agg_net, width, height
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """

        values_list = []
        for row in rows:
            values_list.append((
                int(row.get("version_id")),
                int(row.get("view_id")),
                str(row.get("mode", "")),
                int(row.get("nid")),
                str(row.get("agg_net", "")),
                float(row.get("width", 0.0)),
                float(row.get("height", 0.0)),
            ))

        cursor.executemany(sql, values_list)
        self.conn.commit()

    def insert_double_switch_si_bulk(self, rows):
        if not rows:
            return
        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.cursor()
        sql = """
            INSERT INTO double_switch_si (
                version_id, view_id, block_id,
                victim_net, switch_direction, actual_bump_height, required_bump_height, double_switch_slack
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """

        values_list = []
        for row in rows:
            values_list.append((
                int(row.get("version_id")),
                int(row.get("view_id")),
                row.get("block_id"),
                str(row.get("victim_net", "")),
                str(row.get("switch_direction", "")),
                float(row.get("actual_bump_height", 0.0)),
                float(row.get("required_bump_height", 0.0)),
                float(row.get("double_switch_slack", 0.0)),
            ))

        cursor.executemany(sql, values_list)
        self.conn.commit()

    def create_post_indexes(self):
        """
        方案四：延遲在大數據庫寫入完成後，一次性批次高速構建所有大表索引。
        """
        import time
        start_time = time.perf_counter()
        print("[DBManager] 開始批次構建延遲的巨型表索引...")
        
        # 暫時提高 cache 以便快速排序建構索引
        self.conn.execute("PRAGMA temp_store = MEMORY;")
        
        indexes = [
            ("idx_critical_path_finder_timing_path", "critical_path_finder (timing_path_id)"),
            ("idx_timing_path_detail_timing_path", "timing_path_detail (timing_path_id, data_type)"),
            ("idx_timing_path_gid_pid", "timing_path (version_id, view_id, mode, gid, pid)"),
            ("idx_timing_path_group_scan", "timing_path (version_id, view_id, mode, block_id, path_group, launch_clock_id, capture_clock_id, slack)"),
        ]
        
        expected_group_columns = ["version_id", "view_id", "mode", "block_id", "path_group",
                                  "launch_clock_id", "capture_clock_id", "slack"]
        existing = [row[2] for row in self.conn.execute("PRAGMA index_info(idx_timing_path_group_scan)")]
        if existing and existing != expected_group_columns:
            self.conn.execute("DROP INDEX idx_timing_path_group_scan")

        for index_name, target in indexes:
            sql = f"CREATE INDEX IF NOT EXISTS {index_name} ON {target};"
            t0 = time.perf_counter()
            self.conn.execute(sql)
            print(f"  [-] 索引 {index_name} 構建完成，耗時: {time.perf_counter() - t0:.3f}s")
            
        self.conn.commit()
        
        # 清理臨時的 merge_helper 索引以保持 DB 乾淨
        t_drop = time.perf_counter()
        self.conn.execute("DROP INDEX IF EXISTS idx_timing_path_merge_helper;")
        self.conn.commit()
        print(f"  [-] 臨時合併索引 idx_timing_path_merge_helper 刪除完成，耗時: {time.perf_counter() - t_drop:.3f}s")
        
        print(f"[DBManager] 所有大表索引批次構建完畢，總耗時: {time.perf_counter() - start_time:.3f}s")
