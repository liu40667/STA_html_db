"""Parser for fp_shape_file.txt and insert records into shared report.db."""

import ast
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


class FPShapeParser:
    def __init__(
        self,
        init_ini_path: Optional[str] = None,
        db_path: Optional[str] = None,
    ):
        self._repo_root = Path(__file__).resolve().parents[3]
        self.init_ini_path = Path(
            init_ini_path
            or Path(__file__).resolve().parents[2] / "init.ini"
        ).resolve()
        self._init_cache: Optional[Dict[str, Any]] = None
        self._db_path_override = Path(db_path).resolve() if db_path else None
        self.db_path = self._resolve_report_db_path()

    def _resolve_ini_path(self, raw_value: Any) -> Optional[Path]:
        path_text = self._first_string(raw_value)
        if not path_text:
            return None

        candidate = Path(path_text)
        if not candidate.is_absolute():
            candidate = (self.init_ini_path.parent / candidate).resolve()
        else:
            candidate = candidate.resolve()
        return candidate

    def _resolve_report_db_path(self) -> Path:
        if self._db_path_override is not None:
            return self._db_path_override

        config = self._load_init_config()
        for config_key in ("report_db", "db_output_path"):
            configured_path = self._resolve_ini_path(config.get(config_key))
            if configured_path is not None:
                return configured_path

        raise ValueError("init.ini 缺少有效的 report_db 設定")

    def _load_init_config(self) -> Dict[str, Any]:
        if self._init_cache is not None:
            return self._init_cache

        if not self.init_ini_path.exists():
            raise FileNotFoundError(f"找不到 init.ini: {self.init_ini_path}")

        config: Dict[str, Any] = {}
        current_section = ""
        with self.init_ini_path.open("r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    current_section = line[1:-1].strip().lower()
                    continue
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                parsed_value = self._parse_ini_value(value.strip())
                key = key.strip()
                if current_section in ("", "fp_shape"):
                    config[key] = parsed_value
                else:
                    config[f"{current_section}.{key}"] = parsed_value

        self._init_cache = config
        return config

    @staticmethod
    def _parse_ini_value(raw_value: str) -> Any:
        text = raw_value.strip()
        if not text:
            return ""

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        try:
            return ast.literal_eval(text)
        except (ValueError, SyntaxError):
            pass

        if (text.startswith('"') and text.endswith('"')) or (
            text.startswith("'") and text.endswith("'")
        ):
            return text[1:-1].strip()
        return text

    @staticmethod
    def _first_string(value: Any) -> str:
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
            for item in value:
                if str(item).strip():
                    return str(item).strip()
        return ""

    @staticmethod
    def _name_list(raw_value: Any, default_value: str = "") -> List[str]:
        if raw_value is None:
            return [default_value]

        if isinstance(raw_value, str):
            return [raw_value.strip()]

        if isinstance(raw_value, Sequence) and not isinstance(
            raw_value, (bytes, bytearray)
        ):
            values = [str(item).strip() for item in raw_value]
            return values if values else [default_value]

        value = str(raw_value).strip()
        return [value] if value else [default_value]

    def _design_version_pairs(self) -> List[Tuple[str, str]]:
        config = self._load_init_config()
        designs = self._name_list(config.get("design_name"), default_value="")
        versions = self._name_list(config.get("version_name"), default_value="")

        if len(designs) == 1 and len(versions) > 1:
            designs = designs * len(versions)
        if len(versions) == 1 and len(designs) > 1:
            versions = versions * len(designs)

        pair_count = min(len(versions), len(designs))
        pairs = [(designs[idx], versions[idx]) for idx in range(pair_count)]
        if not pairs:
            pairs = [("", "")]
        return pairs

    def find_fp_shap_file(self) -> str:
        """
        Step 1: Find parser source file from init.ini key `fp_shape_file`.
        Method name follows requested spelling.
        """
        config = self._load_init_config()
        raw_value = config.get("fp_shape_file")
        candidate = self._resolve_ini_path(raw_value)
        if candidate is None:
            raise ValueError("init.ini 缺少有效的 fp_shape_file 設定")

        if candidate.is_dir():
            default_file = candidate / "fp_shape_file.txt"
            if default_file.exists():
                candidate = default_file
            else:
                txt_files = sorted(candidate.glob("*.txt"))
                if not txt_files:
                    raise FileNotFoundError(f"目錄找不到 txt 檔: {candidate}")
                candidate = txt_files[0]

        if not candidate.exists():
            raise FileNotFoundError(f"找不到 fp_shape_file: {candidate}")

        return str(candidate)

    def parser(
        self, fp_shape_path: str
    ) -> List[Tuple[str, str, str, float, float, float, float]]:
        """
        Step 2: Parse fp_shape file into rows for DB insertion.
        """
        design_version_pairs = self._design_version_pairs()
        rows: List[Tuple[str, str, str, float, float, float, float]] = []
        section_name = "shape"

        with open(fp_shape_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue

                if line.startswith("#"):
                    section_name = line.lstrip("#").strip().replace(" ", "_") or "shape"
                    continue

                tokens = line.split()
                if len(tokens) < 4:
                    continue

                try:
                    llx = float(tokens[0])
                    lly = float(tokens[1])
                    urx = float(tokens[2])
                    ury = float(tokens[3])
                except ValueError:
                    continue

                item = " ".join(tokens[4:]).strip()
                if item.endswith("}"):
                    item = item[:-1].strip()
                if not item:
                    item = section_name

                for design_name, version_name in design_version_pairs:
                    rows.append((design_name, version_name, item, llx, lly, urx, ury))

        return rows

    def insert_db(
        self,
        rows: List[Tuple[str, str, str, float, float, float, float]],
    ) -> int:
        """
        Step 3: Insert rows into shared DB: output/output_db/report.db.
        If DB does not exist, it will be created automatically.
        """
        os.makedirs(self.db_path.parent, exist_ok=True)

        conn = sqlite3.connect(str(self.db_path))
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS fp_shape (
                    design_name    TEXT NOT NULL DEFAULT '',
                    version_name   TEXT NOT NULL DEFAULT '',
                    item           TEXT NOT NULL DEFAULT '',
                    llx            REAL NOT NULL DEFAULT 0.0,
                    lly            REAL NOT NULL DEFAULT 0.0,
                    urx            REAL NOT NULL DEFAULT 0.0,
                    ury            REAL NOT NULL DEFAULT 0.0
                )
                """
            )

            cursor.execute("PRAGMA table_info(fp_shape)")
            existing_columns = {str(row[1]) for row in cursor.fetchall()}
            required_columns = [
                ("design_name", "TEXT NOT NULL DEFAULT ''"),
                ("version_name", "TEXT NOT NULL DEFAULT ''"),
                ("item", "TEXT NOT NULL DEFAULT ''"),
                ("llx", "REAL NOT NULL DEFAULT 0.0"),
                ("lly", "REAL NOT NULL DEFAULT 0.0"),
                ("urx", "REAL NOT NULL DEFAULT 0.0"),
                ("ury", "REAL NOT NULL DEFAULT 0.0"),
            ]
            for column_name, column_def in required_columns:
                if column_name not in existing_columns:
                    cursor.execute(
                        f"ALTER TABLE fp_shape ADD COLUMN {column_name} {column_def}"
                    )

            if "version" in existing_columns:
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
            cursor.execute("DROP INDEX IF EXISTS idx_fp_shape_design_version_item")
            cursor.execute("DROP INDEX IF EXISTS idx_fp_shape_version_item")
            cursor.execute("DROP INDEX IF EXISTS idx_fp_shape_design_item")
            cursor.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_fp_shape_design_version_item
                ON fp_shape (design_name, version_name, item)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_fp_shape_design_item
                ON fp_shape (design_name, item)
                """
            )

            if rows:
                unique_pairs = sorted({(row[0], row[1]) for row in rows})
                configured_versions_by_design: Dict[str, List[str]] = {}
                for design_name, version_name in unique_pairs:
                    configured_versions_by_design.setdefault(design_name, []).append(
                        version_name
                    )

                for design_name, version_names in configured_versions_by_design.items():
                    placeholders = ", ".join("?" for _ in version_names)
                    cursor.execute(
                        f"""
                        DELETE FROM fp_shape
                         WHERE design_name = ?
                           AND version_name NOT IN ({placeholders})
                        """,
                        [design_name, *version_names],
                    )

                cursor.executemany(
                    "DELETE FROM fp_shape WHERE design_name = ? AND version_name = ?",
                    unique_pairs,
                )
                cursor.executemany(
                    """
                    INSERT INTO fp_shape (design_name, version_name, item, llx, lly, urx, ury)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
            conn.commit()
            return len(rows)
        finally:
            conn.close()

    def process(self) -> Dict[str, Any]:
        """
        Orchestrate:
        1) find_fp_shap_file
        2) parser
        3) insert_db
        """
        fp_shape_path = self.find_fp_shap_file()
        rows = self.parser(fp_shape_path)
        inserted_count = self.insert_db(rows)
        return {
            "fp_shape_file": fp_shape_path,
            "db_path": str(self.db_path),
            "parsed_count": len(rows),
            "inserted_count": inserted_count,
        }
