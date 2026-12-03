from __future__ import annotations

import json
import re
import sqlite3
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .models import (
    BlockInfo,
    CriticalAction,
    DrvLevel1Cell,
    DrvLevel1Data,
    DrvLevel1MetricRow,
    DrvLevel1ViewValue,
    DrvLevel2Data,
    FPShapeDataset,
    FPShapeRect,
    HomeData,
    HomePathGroupMetric,
    HomeDrvRow,
    HomeTimingRow,
    Level1Data,
    Level1MetricRow,
    Level1ViewMetric,
    Level2Data,
    Level2Group,
    Level3Data,
    Level3Path,
    Level4Data,
    SkipError,
    MetricValue,
    TimingPathCell,
    VersionInfo,
    ViewInfo,
)


ZERO_METRICS = {
    "setup_wns": 0.0,
    "hold_wns": 0.0,
    "setup_tns": 0.0,
    "hold_tns": 0.0,
    "setup_cnt": 0,
    "hold_cnt": 0,
}

DRV_LEVEL2_DEFS: Dict[str, Dict[str, Any]] = {
    "capacitance": {
        "home_header": "Capacitance",
        "label": "Capacitance",
        "table": "capacitance",
        "mode": None,
        "order_by": "t.cid ASC",
        "columns": [
            ("cid", "CID", "int"),
            ("view_name", "View", "view"),
            ("block_key", "Block", "block"),
            ("pin", "Pin", "text"),
            ("require_cap", "Require Cap", "float4"),
            ("actual_cap", "Actual Cap", "float4"),
            ("slack", "Slack", "float4"),
        ],
        "select": [
            "t.cid AS cid",
            "t.pin AS pin",
            "t.require_cap AS require_cap",
            "t.actual_cap AS actual_cap",
            "t.slack AS slack",
        ],
    },
    "min_pulse": {
        "home_header": "Min Pulse",
        "label": "Min Pulse",
        "table": "min_pulse",
        "mode": None,
        "order_by": "t.id ASC",
        "columns": [
            ("id", "ID", "int"),
            ("view_name", "View", "view"),
            ("block_key", "Block", "block"),
            ("pin", "Pin", "text"),
            ("required_pulse_width", "Required Pulse Width", "float4"),
            ("actual_pulse_width", "Actual Pulse Width", "float4"),
            ("slack", "Slack", "float4"),
            ("clock", "Clock", "text"),
        ],
        "joins": "LEFT JOIN string_pool sp_pin ON t.pin_id = sp_pin.id LEFT JOIN string_pool sp_clk ON t.clock_id = sp_clk.id",
        "select": [
            "t.id AS id",
            "sp_pin.value AS pin",
            "t.require_pulse_width AS required_pulse_width",
            "t.actual_pulse_width AS actual_pulse_width",
            "t.slack AS slack",
            "sp_clk.value AS clock",
        ],
    },
    "noise_src": {
        "home_header": "Noise (Src)",
        "label": "Noise (Src)",
        "table": "noise",
        "mode": "noise_at_source",
        "order_by": "t.nid ASC",
        "columns": [
            ("nid", "NID", "int"),
            ("view_name", "View", "view"),
            ("block_key", "Block", "block"),
            ("noise_region", "Noise Region", "text"),
            ("pin", "Pin", "text"),
            ("net", "Net", "text"),
            ("width", "Width", "float4"),
            ("height", "Height", "float4"),
            ("slack", "Slack", "float4"),
        ],
        "select": [
            "t.nid AS nid",
            "t.noise_region AS noise_region",
            "t.pin AS pin",
            "t.net AS net",
            "t.width AS width",
            "t.height AS height",
            "t.slack AS slack",
        ],
    },
    "noise_ep": {
        "home_header": "Noise (EP)",
        "label": "Noise (EP)",
        "table": "noise",
        "mode": "noise_at_endpoint",
        "order_by": "t.nid ASC",
        "columns": [
            ("nid", "NID", "int"),
            ("view_name", "View", "view"),
            ("block_key", "Block", "block"),
            ("noise_region", "Noise Region", "text"),
            ("pin", "Pin", "text"),
            ("net", "Net", "text"),
            ("width", "Width", "float4"),
            ("height", "Height", "float4"),
            ("slack", "Slack", "float4"),
        ],
        "select": [
            "t.nid AS nid",
            "t.noise_region AS noise_region",
            "t.pin AS pin",
            "t.net AS net",
            "t.width AS width",
            "t.height AS height",
            "t.slack AS slack",
        ],
    },
    "double_switch_si": {
        "home_header": "Double Switch SI",
        "label": "Double Switch SI",
        "table": "double_switch_si",
        "mode": None,
        "order_by": "t.id ASC",
        "columns": [
            ("id", "ID", "int"),
            ("view_name", "View", "view"),
            ("block_key", "Block", "block"),
            ("victim_net", "Victim Net", "text"),
            ("switch_direction", "Switch Direction", "text"),
            ("actual_bump_height", "Actual Bump Height", "float4"),
            ("required_bump_height", "Required Bump Height", "float4"),
            ("double_switch_slack", "Slack", "float4"),
        ],
        "select": [
            "t.id AS id",
            "t.victim_net AS victim_net",
            "t.switch_direction AS switch_direction",
            "t.actual_bump_height AS actual_bump_height",
            "t.required_bump_height AS required_bump_height",
            "t.double_switch_slack AS double_switch_slack",
        ],
    },
    "clock_trans": {
        "home_header": "Clock Trans",
        "label": "Clock Transition",
        "table": "clock_transition",
        "mode": None,
        "order_by": "t.nid ASC",
        "columns": [
            ("nid", "NID", "int"),
            ("view_name", "View", "view"),
            ("block_key", "Block", "block"),
            ("drive_pin", "Drive Pin", "text"),
            ("drive_cell", "Drive Cell", "text"),
            ("violation_pin", "Violation Pin", "text"),
            ("violation_cell", "Violation Cell", "text"),
            ("max_tr", "Max TR", "float3"),
            ("worst_tr", "Worst TR", "float3"),
            ("slack", "Slack", "float4"),
        ],
        "joins": """LEFT JOIN string_pool sp_dp ON t.drive_pin_id = sp_dp.id 
                    LEFT JOIN string_pool sp_dc ON t.drive_cell_id = sp_dc.id 
                    LEFT JOIN string_pool sp_vp ON t.violation_pin_id = sp_vp.id 
                    LEFT JOIN string_pool sp_vc ON t.violation_cell_id = sp_vc.id""",
        "select": [
            "t.nid AS nid",
            "sp_dp.value AS drive_pin",
            "sp_dc.value AS drive_cell",
            "sp_vp.value AS violation_pin",
            "sp_vc.value AS violation_cell",
            "t.max_tr AS max_tr",
            "t.worst_tr AS worst_tr",
            "t.slack AS slack",
        ],
    },
    "data_trans": {
        "home_header": "Data Trans",
        "label": "Data Transition",
        "table": "data_transition",
        "mode": None,
        "order_by": "t.nid ASC",
        "columns": [
            ("nid", "NID", "int"),
            ("view_name", "View", "view"),
            ("block_key", "Block", "block"),
            ("drive_pin", "Drive Pin", "text"),
            ("drive_cell", "Drive Cell", "text"),
            ("violation_pin", "Violation Pin", "text"),
            ("violation_cell", "Violation Cell", "text"),
            ("max_tr", "Max TR", "float3"),
            ("worst_tr", "Worst TR", "float3"),
            ("slack", "Slack", "float4"),
        ],
        "joins": """LEFT JOIN string_pool sp_dp ON t.drive_pin_id = sp_dp.id 
                    LEFT JOIN string_pool sp_dc ON t.drive_cell_id = sp_dc.id 
                    LEFT JOIN string_pool sp_vp ON t.violation_pin_id = sp_vp.id 
                    LEFT JOIN string_pool sp_vc ON t.violation_cell_id = sp_vc.id""",
        "select": [
            "t.nid AS nid",
            "sp_dp.value AS drive_pin",
            "sp_dc.value AS drive_cell",
            "sp_vp.value AS violation_pin",
            "sp_vc.value AS violation_cell",
            "t.max_tr AS max_tr",
            "t.worst_tr AS worst_tr",
            "t.slack AS slack",
        ],
    },
}

DRV_HOME_HEADER_TO_LEVEL2_KEY = {
    str(definition["home_header"]): key
    for key, definition in DRV_LEVEL2_DEFS.items()
}

DRV_LEVEL1_METRICS: List[Tuple[str, str, str, str]] = [
    ("capacitance", "Capacitance", "capacitance_cnt", "capacitance"),
    ("min_pulse", "Min Pulse", "min_pulse_cnt", "min_pulse"),
    ("clock_trans", "Clock Transition", "clock_transition_cnt", "clock_trans"),
    ("data_trans", "Data Transition", "data_transition_cnt", "data_trans"),
    ("noise_src", "Noise (at source)", "noise_source_cnt", "noise_src"),
    ("noise_ep", "Noise (at endpoint)", "noise_endpoint_cnt", "noise_ep"),
    ("double_switch_si", "Double Switch SI", "double_switch_si_cnt", "double_switch_si"),
    ("forbidden_cell", "Forbidden Cell", "forbidden_cell_cnt", ""),
]


class StaReportRepository:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path).expanduser().resolve()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def table_exists(self, table_name: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table_name,),
            ).fetchone()
        return row is not None

    def table_columns(self, table_name: str) -> set[str]:
        with self.connect() as conn:
            rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        return {str(row["name"]) for row in rows}

    def get_fp_shape_datasets(self) -> List[FPShapeDataset]:
        if not self.table_exists("fp_shape"):
            return []

        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT COALESCE(design_name, '') AS design_name,
                       COALESCE(version_name, '') AS version_name,
                       COUNT(*) AS shape_count
                  FROM fp_shape
                 GROUP BY COALESCE(design_name, ''), COALESCE(version_name, '')
                 ORDER BY design_name, version_name
                """
            ).fetchall()

        return [
            FPShapeDataset(
                design_name=str(row["design_name"]),
                version_name=str(row["version_name"]),
                shape_count=int(row["shape_count"] or 0),
            )
            for row in rows
        ]

    def get_fp_shape_rects(
        self,
        design_name: str,
        version_name: str,
    ) -> List[FPShapeRect]:
        if not self.table_exists("fp_shape"):
            return []

        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT COALESCE(design_name, '') AS design_name,
                       COALESCE(version_name, '') AS version_name,
                       COALESCE(item, '') AS item,
                       llx, lly, urx, ury
                  FROM fp_shape
                 WHERE COALESCE(design_name, '') = ?
                   AND COALESCE(version_name, '') = ?
                 ORDER BY CASE WHEN LOWER(COALESCE(item, '')) = 'fplan_box' THEN 0 ELSE 1 END,
                          item
                """,
                (str(design_name or ""), str(version_name or "")),
            ).fetchall()

        return [
            FPShapeRect(
                design_name=str(row["design_name"]),
                version_name=str(row["version_name"]),
                item=str(row["item"]),
                llx=float(row["llx"] or 0.0),
                lly=float(row["lly"] or 0.0),
                urx=float(row["urx"] or 0.0),
                ury=float(row["ury"] or 0.0),
            )
            for row in rows
        ]

    def get_timing_path_cells(self, timing_path_id: int) -> List[TimingPathCell]:
        if not self.table_exists("timing_path_detail"):
            return []

        columns = self.table_columns("timing_path_detail")
        incr_expr = "COALESCE(incr, '') AS incr" if "incr" in columns else "'' AS incr"
        with self.connect() as conn:
            if self.table_exists('string_pool'):
                rows = conn.execute(
                    f"""
                    SELECT timing_path_id,
                           COALESCE(data_type, '') AS data_type,
                           line_idx,
                           COALESCE(sp_p.value, '') AS point,
                           COALESCE(sp_c.value, '') AS cell_type,
                           {incr_expr},
                           COALESCE(location, '') AS location
                      FROM timing_path_detail
                      LEFT JOIN string_pool sp_p ON point_id = sp_p.id
                      LEFT JOIN string_pool sp_c ON cell_type_id = sp_c.id
                     WHERE timing_path_id = ?
                       AND TRIM(COALESCE(sp_p.value, '')) != ''
                     ORDER BY CASE LOWER(COALESCE(data_type, ''))
                               WHEN 'arrival' THEN 0
                               WHEN 'data_path' THEN 1
                               WHEN 'required' THEN 2
                               ELSE 3
                               END,
                               line_idx
                    """,
                    (int(timing_path_id),),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""
                    SELECT timing_path_id,
                           COALESCE(data_type, '') AS data_type,
                           line_idx,
                           COALESCE(point, '') AS point,
                           COALESCE(cell_type, '') AS cell_type,
                           {incr_expr},
                           COALESCE(location, '') AS location
                      FROM timing_path_detail
                     WHERE timing_path_id = ?
                       AND TRIM(COALESCE(point, '')) != ''
                     ORDER BY CASE LOWER(COALESCE(data_type, ''))
                               WHEN 'arrival' THEN 0
                               WHEN 'data_path' THEN 1
                               WHEN 'required' THEN 2
                               ELSE 3
                               END,
                               line_idx
                    """,
                    (int(timing_path_id),),
                ).fetchall()

        cells: List[TimingPathCell] = []
        for row in rows:
            location = self.parse_location(row["location"])
            cell_type = str(row["cell_type"])
            is_net = cell_type.strip().lower() == "net"
            if location is None and not is_net:
                continue
            point = str(row["point"])
            instance_name = point if is_net else self.instance_name_from_point(point)
            cells.append(
                TimingPathCell(
                    timing_path_id=int(row["timing_path_id"]),
                    data_type=str(row["data_type"]),
                    line_idx=int(row["line_idx"]),
                    point=point,
                    cell_type=cell_type,
                    instance_name=instance_name,
                    incr=str(row["incr"]),
                    x=location[0] if location is not None else 0.0,
                    y=location[1] if location is not None else 0.0,
                    has_location=location is not None,
                )
            )
        return cells

    @staticmethod
    def parse_location(location: str) -> Optional[Tuple[float, float]]:
        match = re.search(
            r"\(\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\)",
            str(location or ""),
        )
        if not match:
            return None
        return float(match.group(1)), float(match.group(2))

    @staticmethod
    def instance_name_from_point(point: str) -> str:
        text = str(point or "").strip()
        if "/" not in text:
            return text
        instance_name, pin_name = text.rsplit("/", 1)
        if instance_name and re.fullmatch(r"[A-Za-z0-9_.$\[\]-]+", pin_name):
            return instance_name
        return text

    def get_versions(self) -> List[VersionInfo]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT version_id, version_name FROM basic_info ORDER BY version_name DESC"
            ).fetchall()
        return [
            VersionInfo(int(row["version_id"]), str(row["version_name"]))
            for row in rows
        ]

    def get_version(self, version_id: int) -> VersionInfo:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT version_id, version_name FROM basic_info WHERE version_id = ?",
                (version_id,),
            ).fetchone()
        if row is None:
            raise ValueError(f"Unknown version_id: {version_id}")
        return VersionInfo(int(row["version_id"]), str(row["version_name"]))

    def get_skip_errors(self, page=1, rows_per_page=1000):
        page = max(1, int(page or 1)); rows_per_page = max(1, int(rows_per_page or 1000))
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM skip_error").fetchone()[0]
            rows = conn.execute("""SELECT s.*, b.version_name, v.view_name, bm.block_key
                FROM skip_error s JOIN basic_info b ON b.version_id=s.version_id
                JOIN view_info v ON v.view_id=s.view_id
                LEFT JOIN block_mapping bm ON bm.block_id=s.block_id
                ORDER BY s.skip_error_id LIMIT ? OFFSET ?""",
                (rows_per_page, (page-1)*rows_per_page)).fetchall()
        return [self._row_to_skip_error(row) for row in rows], int(total)

    def get_skip_error(self, skip_error_id: int) -> SkipError:
        with self.connect() as conn:
            row = conn.execute("""SELECT s.*, b.version_name, v.view_name, bm.block_key
                FROM skip_error s JOIN basic_info b ON b.version_id=s.version_id
                JOIN view_info v ON v.view_id=s.view_id
                LEFT JOIN block_mapping bm ON bm.block_id=s.block_id
                WHERE s.skip_error_id=?""", (int(skip_error_id),)).fetchone()
        if not row: raise KeyError(f"skip_error {skip_error_id} not found")
        return self._row_to_skip_error(row)

    @staticmethod
    def _row_to_skip_error(row):
        return SkipError(int(row["skip_error_id"]), VersionInfo(int(row["version_id"]), str(row["version_name"])),
            str(row["view_name"]), str(row["block_key"] or "top"), str(row["mode"]),
            str(row["source_file"]), int(row["path_number"]), str(row["path_group"]),
            str(row["start_point"]), str(row["end_point"]), str(row["raw_timing_path"]))

    def get_block_options(self, version_id: int) -> List[BlockInfo]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT block_id, block_key
                  FROM block_mapping
                 WHERE version_id = ?
                 ORDER BY CASE LOWER(block_key)
                          WHEN 'all' THEN 0
                          WHEN 'top' THEN 2
                          ELSE 1
                          END,
                          block_key
                """,
                (version_id,),
            ).fetchall()

        seen = set()
        options = [BlockInfo(None, "all", "ALL")]
        seen.add("all")
        for row in rows:
            block_key = str(row["block_key"]).strip()
            normalized = block_key.lower()
            if normalized in seen:
                continue
            label = normalized.upper() if normalized in {"top", "all"} else block_key
            options.append(BlockInfo(int(row["block_id"]), normalized, label))
            seen.add(normalized)
        if "top" not in seen:
            options.append(BlockInfo(None, "top", "TOP"))
        return options

    def get_view_options(self, version_id: int) -> List[ViewInfo]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT view_id, view_name FROM view_info WHERE version_id = ?",
                (version_id,),
            ).fetchall()
        return [
            ViewInfo(int(row["view_id"]), str(row["view_name"]), self.format_view_id(row["view_name"]))
            for row in sorted(rows, key=lambda row: self.view_sort_key(row["view_name"]))
        ]

    def get_home_data(self) -> HomeData:
        versions = self.get_versions()
        dynamic_blocks = self._get_home_dynamic_blocks()
        timing_headers = ["STA Version", "ALL"]
        timing_headers.extend(label for label, _ in dynamic_blocks)
        timing_headers.append("TOP")
        timing_block_keys = ["all"]
        timing_block_keys.extend(key for _, key in dynamic_blocks)
        timing_block_keys.append("top")

        timing_rows = []
        drv_rows = []
        drv_headers = [
            "STA Version",
            "Capacitance",
            "Min Pulse",
            "Noise (Src)",
            "Noise (EP)",
            "Double Switch SI",
            "Clock Trans",
            "Data Trans",
            "Forbidden Cell",
        ]
        for version in versions:
            summary = self._get_block_summary(version.version_id)
            timing_rows.append(
                HomeTimingRow(
                    version=version,
                    cells=self._build_home_cells(summary, dynamic_blocks),
                )
            )
            drv_rows.append(
                HomeDrvRow(
                    version=version,
                    counts=self._get_drv_counts(version.version_id),
                )
            )
        return HomeData(timing_headers, timing_block_keys, timing_rows, drv_headers, drv_rows)

    def get_home_path_groups(self, version_id: int, block_key: str) -> List[HomePathGroupMetric]:
        """Read only precomputed Level1 metrics, including materialized ALL.

        Missing aggregates must not be confused with an empty successful result.
        Connections are owned by the calling thread and closed after each load.
        """
        block_key = str(block_key).strip().lower()
        result = []
        conn = self.connect()
        try:
            conn.execute("BEGIN")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(level1_summary)")}
            ready_exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='home_summary_ready'"
            ).fetchone()
            if "path_group" not in columns or not ready_exists or not conn.execute(
                "SELECT 1 FROM home_summary_ready WHERE version_id=?", (version_id,)
            ).fetchone():
                raise RuntimeError("首頁聚合尚未建立，請先以 DBManager.refresh_home_summaries() 更新資料庫。")
            if block_key == "all":
                source = "home_all_summary l"
                condition = "l.version_id = ?"
                params = (version_id,)
            else:
                source = "level1_summary l"
                condition = ("l.version_id = ? AND l.block_id = "
                             "(SELECT block_id FROM block_mapping WHERE version_id=? AND block_key=?)")
                params = (version_id, version_id, block_key)
            cursor = conn.execute(f"""
                SELECT l.*, v.view_name FROM {source}
                JOIN view_info v ON v.view_id=l.view_id
                WHERE {condition}
                ORDER BY l.view_id, l.path_group
            """, params)
            for row in cursor:
                for mode in ("setup", "hold"):
                    if row[f"{mode}_path_count"] > 0:
                        result.append(HomePathGroupMetric(
                            int(row["view_id"]), str(row["view_name"]), mode,
                            str(row["path_group"]), float(row[f"{mode}_wns"]),
                            float(row[f"{mode}_tns"]), int(row[f"{mode}_cnt"]),
                        ))
        finally:
            conn.close()
        result.sort(key=lambda item: (item.mode != "setup", self.view_sort_key(item.view_name), item.path_group))
        return result

    def get_level1_data(self, version_id: int) -> Level1Data:
        version = self.get_version(version_id)
        block_options = self.get_block_options(version_id)
        block_keys = [option.block_key for option in block_options]
        headers = ["Block"] + [option.block_label for option in block_options]
        summary = self._get_block_summary(version_id)

        metric_tables: Dict[str, List[Level1MetricRow]] = {}
        for metric_type in ("wns", "tns", "cnt"):
            rows = []
            for mode in ("setup", "hold"):
                values = {}
                for block_key in block_keys:
                    item = self._get_aggregate_item(summary, block_key)
                    value = item.get(f"{mode}_{metric_type}", 0)
                    values[block_key] = MetricValue(
                        value=float(value),
                        metric_type=metric_type,
                        status=self.metric_status(value, metric_type),
                    )
                rows.append(Level1MetricRow(mode=mode, values=values))
            metric_tables[metric_type] = rows
        return Level1Data(version, headers, block_keys, metric_tables)

    def get_level1_view_metrics(
        self,
        version_id: int,
        block_key: str,
        mode: str,
        metric_type: str,
    ) -> List[Level1ViewMetric]:
        block_key = (block_key or "all").strip().lower()
        mode = mode if mode in {"setup", "hold"} else "setup"
        metric_type = metric_type if metric_type in {"wns", "tns", "cnt"} else "wns"

        per_view = self._get_view_block_summary(version_id)
        metrics = []
        for view in self.get_view_options(version_id):
            view_summary = per_view.get(view.view_id, {})
            item = self._get_aggregate_item(view_summary, block_key)
            value = item.get(f"{mode}_{metric_type}", 0)
            metrics.append(
                Level1ViewMetric(
                    version_id=version_id,
                    view_id=view.view_id,
                    view_name=view.view_name,
                    view_label=view.view_label,
                    block_key=block_key,
                    mode=mode,
                    metric_type=metric_type,
                    value=float(value),
                    status=self.metric_status(value, metric_type),
                )
            )
        return metrics

    def get_level2_data(
        self,
        version_id: int,
        block_key: str = "all",
        mode: str = "setup",
        view_id: Optional[int] = None,
        path_group: Optional[str] = None,
    ) -> Level2Data:
        version = self.get_version(version_id)
        block_key = (block_key or "all").strip().lower()
        mode = mode if mode in {"setup", "hold"} else "setup"
        block_options = self.get_block_options(version_id)
        view_options = self.get_view_options(version_id)

        clauses = ["g.version_id = ?", "g.mode = ?"]
        params: List[Any] = [version_id, mode]
        if block_key != "all":
            clauses.append("LOWER(b.block_key) = ?")
            params.append(block_key)
        if view_id is not None:
            clauses.append("g.view_id = ?")
            params.append(view_id)
        with self.connect() as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(level2_groups)")}
            path_group_sql = "g.path_group" if "path_group" in columns else "NULL"
            option_clauses = ["g.version_id = ?", "g.mode = ?"]
            option_params: List[Any] = [version_id, mode]
            if block_key != "all":
                option_clauses.append("LOWER(b.block_key) = ?")
                option_params.append(block_key)
            if view_id is not None:
                option_clauses.append("g.view_id = ?")
                option_params.append(view_id)
            if "path_group" in columns:
                path_group_options = [
                    str(row[0])
                    for row in conn.execute(
                        f"""
                        SELECT DISTINCT g.path_group
                          FROM level2_groups g
                          JOIN block_mapping b ON g.block_id = b.block_id
                         WHERE {' AND '.join(option_clauses)}
                         ORDER BY g.path_group
                        """,
                        option_params,
                    ).fetchall()
                ]
            else:
                path_group_options = []
            if path_group is not None and "path_group" in columns:
                clauses.append("g.path_group = ?")
                params.append(path_group)
            rows = conn.execute(
                f"""
                SELECT g.view_id, v.view_name, g.block_id, b.block_key,
                       g.mode, g.gid, g.launch_clock, g.capture_clock,
                       g.wns, g.tns, g.cnt, g.max_skew, {path_group_sql} AS path_group
                  FROM level2_groups g
                  JOIN view_info v ON g.view_id = v.view_id
                  JOIN block_mapping b ON g.block_id = b.block_id
                 WHERE {' AND '.join(clauses)}
                 ORDER BY g.wns ASC, g.gid ASC
                """,
                params,
            ).fetchall()

        groups = [self._row_to_level2_group(version_id, row) for row in rows]
        return Level2Data(
            version, block_options, view_options, path_group_options,
            block_key, mode, view_id, path_group, groups,
        )

    def get_level3_data(
        self,
        version_id: int,
        view_id: int,
        block_id: int,
        mode: str,
        gid: int,
        page: int = 1,
        rows_per_page: Optional[int] = None,
    ) -> Level3Data:
        group = self.get_level2_group(version_id, view_id, block_id, mode, gid)
        # 移除 block_id 以完整套用 UNIQUE (version_id, view_id, mode, gid, pid) 聯合索引
        params: List[Any] = [version_id, view_id, mode, gid]
        where_sql = """
            version_id = ?
            AND view_id = ?
            AND mode = ?
            AND gid = ?
        """
        with self.connect() as conn:
            count_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM level3_paths WHERE {where_sql}",
                params,
            ).fetchone()
            total_rows = int(count_row["cnt"] or 0) if count_row else 0

            query_sql = f"""
                SELECT version_id, view_id, block_id, mode, gid, pid,
                       start_point_pin, end_point_pin,
                       launch_latency, capture_latency, data_latency,
                       clock_skew, slack_no_derate, slack
                  FROM level3_paths
                 WHERE {where_sql}
                 ORDER BY pid ASC
            """
            query_params = list(params)
            if rows_per_page is None:
                current_page = 1
                effective_rows_per_page = total_rows
            else:
                effective_rows_per_page = max(1, int(rows_per_page or 1))
                total_pages = max(1, (total_rows + effective_rows_per_page - 1) // effective_rows_per_page)
                current_page = min(max(1, int(page or 1)), total_pages)
                offset = (current_page - 1) * effective_rows_per_page
                query_sql += " LIMIT ? OFFSET ?"
                query_params.extend([effective_rows_per_page, offset])

            rows = conn.execute(
                query_sql,
                query_params,
            ).fetchall()
        return Level3Data(
            group=group,
            rows=[self._row_to_level3_path(row) for row in rows],
            total_rows=total_rows,
            page=current_page,
            rows_per_page=effective_rows_per_page,
        )

    def get_level4_data(
        self,
        version_id: int,
        view_id: int,
        block_id: int,
        mode: str,
        gid: int,
        pid: int,
    ) -> Level4Data:
        version = self.get_version(version_id)
        group = self.get_level2_group(version_id, view_id, block_id, mode, gid)
        path = self.get_level3_path(version_id, view_id, block_id, mode, gid, pid)

        with self.connect() as conn:
            timing_row = conn.execute(
                """
                SELECT
                    t.id AS timing_path_id,
                    t.raw_timing_path,
                    cpf.*
                  FROM timing_path t
                  JOIN gid_pid_mapping m ON t.id = m.timing_path_id
                  LEFT JOIN critical_path_finder cpf ON cpf.timing_path_id = t.id
                 WHERE m.version_id = ?
                   AND m.view_id = ?
                   AND m.block_id = ?
                   AND m.mode = ?
                   AND m.gid = ?
                   AND m.pid = ?
                """,
                (version_id, view_id, block_id, mode, gid, pid),
            ).fetchone()
            last_common_point = self._resolve_latest_common_point(conn, timing_row)

        timing_path_id = int(timing_row["timing_path_id"]) if timing_row else None
        if timing_row and timing_row["raw_timing_path"]:
            raw_val = timing_row["raw_timing_path"]
            if isinstance(raw_val, bytes):
                raw_timing_path = zlib.decompress(raw_val).decode('utf-8')
            else:
                raw_timing_path = str(raw_val)
        else:
            raw_timing_path = ""
        return Level4Data(
            version=version,
            group=group,
            path=path,
            timing_path_id=timing_path_id,
            start_point_pin=path.start_point_pin,
            end_point_pin=path.end_point_pin,
            last_common_point=last_common_point,
            raw_timing_path=self.cleanup_timing_path(raw_timing_path),
            critical_actions=self._critical_actions_from_row(timing_row),
        )

    def get_drv_level1_data(self, version_id: int) -> DrvLevel1Data:
        version = self.get_version(version_id)
        block_options = self.get_block_options(version_id)
        report_blocks = [
            block
            for block in block_options
            if block.block_key == "all" or block.block_id is not None
        ]
        headers = ["Type"] + [block.block_label for block in report_blocks]
        block_keys = [block.block_key for block in report_blocks]
        views = self.get_view_options(version_id)

        zero_metrics = {metric_key: 0 for metric_key, _label, _column, _detail in DRV_LEVEL1_METRICS}
        block_totals: Dict[str, Dict[str, int]] = {
            block_key: dict(zero_metrics) for block_key in block_keys if block_key != "all"
        }
        per_block_view: Dict[str, Dict[int, Dict[str, int]]] = {}
        per_view_totals: Dict[int, Dict[str, int]] = {
            view.view_id: dict(zero_metrics) for view in views
        }

        if self.table_exists("drv_level0_summary"):
            columns_sql = ", ".join(column for _metric_key, _label, column, _detail in DRV_LEVEL1_METRICS)
            with self.connect() as conn:
                rows = conn.execute(
                    f"""
                    SELECT LOWER(b.block_key) AS block_key, {columns_sql}
                      FROM drv_level0_summary d0
                      JOIN block_mapping b ON d0.block_id = b.block_id
                     WHERE d0.version_id = ?
                    """,
                    (version_id,),
                ).fetchall()
            for row in rows:
                block_key = str(row["block_key"]).lower()
                block_totals[block_key] = self._drv_summary_metrics_from_row(row)

        if self.table_exists("drv_level1_summary"):
            columns_sql = ", ".join(column for _metric_key, _label, column, _detail in DRV_LEVEL1_METRICS)
            with self.connect() as conn:
                rows = conn.execute(
                    f"""
                    SELECT d1.view_id, LOWER(b.block_key) AS block_key, {columns_sql}
                      FROM drv_level1_summary d1
                      JOIN block_mapping b ON d1.block_id = b.block_id
                     WHERE d1.version_id = ?
                    """,
                    (version_id,),
                ).fetchall()
            for row in rows:
                view_id = int(row["view_id"])
                block_key = str(row["block_key"]).lower()
                metrics = self._drv_summary_metrics_from_row(row)
                per_block_view.setdefault(block_key, {})[view_id] = metrics
                view_total = per_view_totals.setdefault(view_id, dict(zero_metrics))
                for metric_key, value in metrics.items():
                    view_total[metric_key] = int(view_total.get(metric_key, 0)) + int(value)

        all_totals = dict(zero_metrics)
        for view_metrics in per_view_totals.values():
            for metric_key, value in view_metrics.items():
                all_totals[metric_key] = int(all_totals.get(metric_key, 0)) + int(value)

        rows = []
        for metric_key, metric_label, _column, detail_metric_key in DRV_LEVEL1_METRICS:
            cells: Dict[str, DrvLevel1Cell] = {}
            for block_key in block_keys:
                if block_key == "all":
                    value = int(all_totals.get(metric_key, 0))
                    view_values = [
                        DrvLevel1ViewValue(
                            view_id=view.view_id,
                            view_name=view.view_name,
                            view_label=view.view_label,
                            value=int(per_view_totals.get(view.view_id, {}).get(metric_key, 0)),
                        )
                        for view in views
                    ]
                else:
                    value = int(block_totals.get(block_key, {}).get(metric_key, 0))
                    view_values = [
                        DrvLevel1ViewValue(
                            view_id=view.view_id,
                            view_name=view.view_name,
                            view_label=view.view_label,
                            value=int(
                                per_block_view.get(block_key, {})
                                .get(view.view_id, {})
                                .get(metric_key, 0)
                            ),
                        )
                        for view in views
                    ]
                cells[block_key] = DrvLevel1Cell(
                    block_key=block_key,
                    value=value,
                    view_values=view_values,
                    detail_metric_key=detail_metric_key,
                )
            rows.append(
                DrvLevel1MetricRow(
                    metric_key=metric_key,
                    metric_label=metric_label,
                    cells=cells,
                )
            )

        return DrvLevel1Data(
            version=version,
            headers=headers,
            block_keys=block_keys,
            rows=rows,
        )

    def get_drv_level2_data(
        self,
        version_id: int,
        metric_key: str,
        block_key: str = "all",
        view_id: Optional[int] = None,
        page: int = 1,
        rows_per_page: Optional[int] = None,
    ) -> DrvLevel2Data:
        version = self.get_version(version_id)
        metric_key = self.normalize_drv_metric_key(metric_key)
        definition = DRV_LEVEL2_DEFS[metric_key]
        block_key = (block_key or "all").strip().lower()
        selected_view_id = int(view_id) if view_id not in (None, "") else None
        block_options = self.get_block_options(version_id)
        view_options = self.get_view_options(version_id)
        table_name = str(definition["table"])
        headers = [str(column[1]) for column in definition["columns"]]

        if not self.table_exists(table_name):
            return DrvLevel2Data(
                version=version,
                metric_key=metric_key,
                metric_label=str(definition["label"]),
                block_options=block_options,
                view_options=view_options,
                selected_block_key=block_key,
                selected_view_id=selected_view_id,
                headers=headers,
                rows=[],
                total_rows=0,
                page=1,
                rows_per_page=max(1, int(rows_per_page or 1)),
            )

        where_sql, params = self._build_drv_level2_where(
            definition,
            version_id,
            block_key,
            selected_view_id,
        )
        joins_sql = definition.get("joins", "")
        select_list = list(definition["select"])
        if not self.table_exists("string_pool"):
            joins_sql = ""
            select_list = [
                s.replace("sp_pin.value AS pin", "t.pin AS pin")
                 .replace("sp_clk.value AS clock", "t.clock AS clock")
                 .replace("sp_dp.value AS drive_pin", "t.drive_pin AS drive_pin")
                 .replace("sp_dc.value AS drive_cell", "t.drive_cell AS drive_cell")
                 .replace("sp_vp.value AS violation_pin", "t.violation_pin AS violation_pin")
                 .replace("sp_vc.value AS violation_cell", "t.violation_cell AS violation_cell")
                for s in select_list
            ]
        with self.connect() as conn:
            count_row = conn.execute(
                f"""
                SELECT COUNT(*) AS cnt
                  FROM {table_name} t
                  JOIN view_info v ON t.view_id = v.view_id
                  LEFT JOIN block_mapping b ON t.block_id = b.block_id
                  {joins_sql}
                 WHERE {where_sql}
                """,
                params,
            ).fetchone()
            total_rows = int(count_row["cnt"] or 0) if count_row else 0

            if rows_per_page is None:
                current_page = 1
                effective_rows_per_page = max(1, total_rows or 1)
            else:
                effective_rows_per_page = max(1, int(rows_per_page or 1))
                total_pages = max(1, (total_rows + effective_rows_per_page - 1) // effective_rows_per_page)
                current_page = min(max(1, int(page or 1)), total_pages)

            offset = (current_page - 1) * effective_rows_per_page
            select_columns = [
                "v.view_name AS view_name",
                "COALESCE(b.block_key, 'top') AS block_key",
            ]
            select_columns.extend(str(column) for column in select_list)
            rows = conn.execute(
                f"""
                SELECT {', '.join(select_columns)}
                  FROM {table_name} t
                  JOIN view_info v ON t.view_id = v.view_id
                  LEFT JOIN block_mapping b ON t.block_id = b.block_id
                  {joins_sql}
                 WHERE {where_sql}
                 ORDER BY {definition["order_by"]}
                 LIMIT ? OFFSET ?
                """,
                [*params, effective_rows_per_page, offset],
            ).fetchall()

        return DrvLevel2Data(
            version=version,
            metric_key=metric_key,
            metric_label=str(definition["label"]),
            block_options=block_options,
            view_options=view_options,
            selected_block_key=block_key,
            selected_view_id=selected_view_id,
            headers=headers,
            rows=[self._format_drv_level2_row(definition, row) for row in rows],
            total_rows=total_rows,
            page=current_page,
            rows_per_page=effective_rows_per_page,
        )

    @staticmethod
    def normalize_drv_metric_key(metric_key: str) -> str:
        key = str(metric_key or "").strip()
        if key in DRV_LEVEL2_DEFS:
            return key
        if key in DRV_HOME_HEADER_TO_LEVEL2_KEY:
            return DRV_HOME_HEADER_TO_LEVEL2_KEY[key]
        normalized = key.lower().replace(" ", "_").replace("(", "").replace(")", "")
        if normalized in DRV_LEVEL2_DEFS:
            return normalized
        raise ValueError(f"Unsupported DRV metric: {metric_key}")

    @staticmethod
    def drv_metric_key_for_header(header: str) -> Optional[str]:
        return DRV_HOME_HEADER_TO_LEVEL2_KEY.get(str(header or "").strip())

    @staticmethod
    def _drv_summary_metrics_from_row(row: sqlite3.Row) -> Dict[str, int]:
        return {
            metric_key: int(row[column] or 0)
            for metric_key, _label, column, _detail in DRV_LEVEL1_METRICS
        }

    def _build_drv_level2_where(
        self,
        definition: Dict[str, Any],
        version_id: int,
        block_key: str,
        view_id: Optional[int],
    ) -> Tuple[str, List[Any]]:
        clauses = ["t.version_id = ?"]
        params: List[Any] = [int(version_id)]
        mode = definition.get("mode")
        if mode:
            clauses.append("t.mode = ?")
            params.append(str(mode))
        if block_key != "all":
            clauses.append("COALESCE(LOWER(b.block_key), 'top') = ?")
            params.append(block_key)
        if view_id is not None:
            clauses.append("t.view_id = ?")
            params.append(int(view_id))
        return " AND ".join(clauses), params

    def _format_drv_level2_row(
        self,
        definition: Dict[str, Any],
        row: sqlite3.Row,
    ) -> Dict[str, str]:
        formatted: Dict[str, str] = {}
        for key, header, value_type in definition["columns"]:
            value = row[str(key)]
            formatted[str(header)] = self._format_drv_value(value, str(value_type))
        return formatted

    def _format_drv_value(self, value: Any, value_type: str) -> str:
        if value is None:
            return ""
        if value_type == "view":
            return self.format_view_id(value)
        if value_type == "block":
            return str(value or "top").upper()
        if value_type == "int":
            try:
                return str(int(value))
            except (TypeError, ValueError):
                return str(value)
        if value_type.startswith("float"):
            digits_text = value_type.replace("float", "")
            digits = int(digits_text or "4")
            try:
                return f"{float(value):.{digits}f}"
            except (TypeError, ValueError):
                return "-"
        return str(value)

    def get_level2_group(
        self,
        version_id: int,
        view_id: int,
        block_id: int,
        mode: str,
        gid: int,
    ) -> Level2Group:
        with self.connect() as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(level2_groups)")}
            path_group_sql = "g.path_group" if "path_group" in columns else "NULL"
            row = conn.execute(
                f"""
                SELECT g.view_id, v.view_name, g.block_id, b.block_key,
                       g.mode, g.gid, g.launch_clock, g.capture_clock,
                       g.wns, g.tns, g.cnt, g.max_skew, {path_group_sql} AS path_group
                  FROM level2_groups g
                  JOIN view_info v ON g.view_id = v.view_id
                  JOIN block_mapping b ON g.block_id = b.block_id
                 WHERE g.version_id = ?
                   AND g.view_id = ?
                   AND g.block_id = ?
                   AND g.mode = ?
                   AND g.gid = ?
                """,
                (version_id, view_id, block_id, mode, gid),
            ).fetchone()
        if row is None:
            raise ValueError(
                "Unknown level2 group: "
                f"version_id={version_id}, view_id={view_id}, block_id={block_id}, "
                f"mode={mode}, gid={gid}"
            )
        return self._row_to_level2_group(version_id, row)

    def get_level3_path(
        self,
        version_id: int,
        view_id: int,
        block_id: int,
        mode: str,
        gid: int,
        pid: int,
    ) -> Level3Path:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT version_id, view_id, block_id, mode, gid, pid,
                       start_point_pin, end_point_pin,
                       launch_latency, capture_latency, data_latency,
                       clock_skew, slack_no_derate, slack
                  FROM level3_paths
                 WHERE version_id = ?
                   AND view_id = ?
                   AND block_id = ?
                   AND mode = ?
                   AND gid = ?
                   AND pid = ?
                """,
                (version_id, view_id, block_id, mode, gid, pid),
            ).fetchone()
        if row is None:
            raise ValueError(
                "Unknown level3 path: "
                f"version_id={version_id}, view_id={view_id}, block_id={block_id}, "
                f"mode={mode}, gid={gid}, pid={pid}"
            )
        return self._row_to_level3_path(row)

    def _get_home_dynamic_blocks(self) -> List[Tuple[str, str]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT block_key
                  FROM block_mapping
                 WHERE LOWER(block_key) NOT IN ('all', 'top')
                 ORDER BY block_key
                """
            ).fetchall()
        return [(str(row["block_key"]).upper(), str(row["block_key"]).lower()) for row in rows]

    @staticmethod
    def _mode_presence_sql(conn: sqlite3.Connection) -> str:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(level1_summary)")}
        if {"setup_path_count", "hold_path_count"} <= columns:
            return "l.setup_path_count > 0 AS setup_present, l.hold_path_count > 0 AS hold_present"
        # Legacy DBs have no presence counts. Read only existence, never infer
        # mode from violation count: a MET path is still a valid WNS candidate.
        return ", ".join(
            f"EXISTS (SELECT 1 FROM timing_path p WHERE p.version_id=l.version_id "
            f"AND p.view_id=l.view_id AND p.block_id=l.block_id AND p.mode='{mode}') AS {mode}_present"
            for mode in ("setup", "hold")
        )

    def _get_block_summary(self, version_id: int) -> Dict[str, Dict[str, float]]:
        with self.connect() as conn:
            presence = self._mode_presence_sql(conn)
            source = "level1_totals" if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='view' AND name='level1_totals'"
            ).fetchone() else "level1_summary"
            rows = conn.execute(
                f"""
                SELECT b.block_key,
                       l.setup_wns, l.hold_wns,
                       l.setup_tns, l.hold_tns,
                       l.setup_cnt, l.hold_cnt, {presence}
                  FROM {source} l
                  JOIN block_mapping b ON l.block_id = b.block_id
                 WHERE l.version_id = ?
                """,
                (version_id,),
            ).fetchall()

        summary: Dict[str, Dict[str, float]] = {}
        for row in rows:
            key = str(row["block_key"]).lower()
            item = {
                "setup_wns": float(row["setup_wns"] or 0.0),
                "setup_present": bool(row["setup_present"]),
                "hold_present": bool(row["hold_present"]),
                "hold_wns": float(row["hold_wns"] or 0.0),
                "setup_tns": float(row["setup_tns"] or 0.0),
                "hold_tns": float(row["hold_tns"] or 0.0),
                "setup_cnt": int(row["setup_cnt"] or 0),
                "hold_cnt": int(row["hold_cnt"] or 0),
            }
            if key not in summary:
                summary[key] = item
                continue
            for mode in ("setup", "hold"):
                if item[f"{mode}_present"]:
                    summary[key][f"{mode}_wns"] = (
                        min(summary[key][f"{mode}_wns"], item[f"{mode}_wns"])
                        if summary[key][f"{mode}_present"] else item[f"{mode}_wns"]
                    )
                summary[key][f"{mode}_present"] |= item[f"{mode}_present"]
            summary[key]["setup_tns"] += item["setup_tns"]
            summary[key]["hold_tns"] += item["hold_tns"]
            summary[key]["setup_cnt"] += item["setup_cnt"]
            summary[key]["hold_cnt"] += item["hold_cnt"]
        return summary

    def _get_view_block_summary(
        self,
        version_id: int,
    ) -> Dict[int, Dict[str, Dict[str, float]]]:
        with self.connect() as conn:
            presence = self._mode_presence_sql(conn)
            source = "level1_totals" if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='view' AND name='level1_totals'"
            ).fetchone() else "level1_summary"
            rows = conn.execute(
                f"""
                SELECT l.view_id, b.block_key,
                       l.setup_wns, l.hold_wns,
                       l.setup_tns, l.hold_tns,
                       l.setup_cnt, l.hold_cnt, {presence}
                  FROM {source} l
                  JOIN block_mapping b ON l.block_id = b.block_id
                 WHERE l.version_id = ?
                """,
                (version_id,),
            ).fetchall()

        per_view: Dict[int, Dict[str, Dict[str, float]]] = {}
        for row in rows:
            view_id = int(row["view_id"])
            block_key = str(row["block_key"]).lower()
            per_view.setdefault(view_id, {})[block_key] = {
                "setup_wns": float(row["setup_wns"] or 0.0),
                "setup_present": bool(row["setup_present"]),
                "hold_present": bool(row["hold_present"]),
                "hold_wns": float(row["hold_wns"] or 0.0),
                "setup_tns": float(row["setup_tns"] or 0.0),
                "hold_tns": float(row["hold_tns"] or 0.0),
                "setup_cnt": int(row["setup_cnt"] or 0),
                "hold_cnt": int(row["hold_cnt"] or 0),
            }
        return per_view

    def _build_home_cells(
        self,
        summary: Dict[str, Dict[str, float]],
        dynamic_blocks: Sequence[Tuple[str, str]],
    ) -> Dict[str, Dict[str, float]]:
        cells = {"ALL": self._get_aggregate_item(summary, "all")}
        for label, block_key in dynamic_blocks:
            cells[label] = self._get_aggregate_item(summary, block_key)
        cells["TOP"] = self._get_aggregate_item(summary, "top")
        return cells

    def _get_aggregate_item(
        self,
        summary: Dict[str, Dict[str, float]],
        block_key: str,
    ) -> Dict[str, float]:
        key = str(block_key).lower()
        if key != "all":
            return dict(summary.get(key, ZERO_METRICS))
        if not summary:
            return dict(ZERO_METRICS)
        return {
            "setup_wns": min((item["setup_wns"] for item in summary.values() if item.get("setup_present", True)), default=0.0),
            "hold_wns": min((item["hold_wns"] for item in summary.values() if item.get("hold_present", True)), default=0.0),
            "setup_tns": sum(item["setup_tns"] for item in summary.values()),
            "hold_tns": sum(item["hold_tns"] for item in summary.values()),
            "setup_cnt": sum(item["setup_cnt"] for item in summary.values()),
            "hold_cnt": sum(item["hold_cnt"] for item in summary.values()),
        }

    def _get_drv_counts(self, version_id: int) -> Dict[str, int]:
        return {
            "Capacitance": self._safe_count("capacitance", "version_id = ?", (version_id,)),
            "Min Pulse": self._safe_count("min_pulse", "version_id = ?", (version_id,)),
            "Noise (Src)": self._safe_count(
                "noise",
                "version_id = ? AND mode = 'noise_at_source'",
                (version_id,),
            ),
            "Noise (EP)": self._safe_count(
                "noise",
                "version_id = ? AND mode = 'noise_at_endpoint'",
                (version_id,),
            ),
            "Double Switch SI": self._safe_count("double_switch_si", "version_id = ?", (version_id,)),
            "Clock Trans": self._safe_count("clock_transition", "version_id = ?", (version_id,)),
            "Data Trans": self._safe_count("data_transition", "version_id = ?", (version_id,)),
            "Forbidden Cell": 0,
        }

    def _safe_count(self, table_name: str, where_sql: str, params: Iterable[Any]) -> int:
        if not self.table_exists(table_name):
            return 0
        with self.connect() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM {table_name} WHERE {where_sql}",
                tuple(params),
            ).fetchone()
        return int(row["cnt"] or 0) if row else 0

    @staticmethod
    def metric_status(value: Any, metric_type: str) -> str:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return ""
        if metric_type == "cnt":
            return "fail" if numeric > 0 else "pass"
        return "fail" if numeric < 0 else "pass"

    @staticmethod
    def format_metric(value: Any, metric_type: str) -> str:
        try:
            if metric_type == "cnt":
                return str(int(value))
            return f"{float(value):.4f}"
        except (TypeError, ValueError):
            return "-"

    @staticmethod
    def format_view_id(view_name: Any) -> str:
        view_str = str(view_name).strip()
        if view_str.isdigit():
            return view_str.zfill(3)
        return view_str

    @staticmethod
    def view_sort_key(view_name: Any) -> Tuple[int, Any]:
        view_str = str(view_name).strip()
        if view_str.isdigit():
            return (0, int(view_str))
        return (1, view_str)

    @staticmethod
    def strip_trailing_parenthetical(text: str) -> str:
        return re.sub(r"\s*\([^()]*\)\s*$", "", str(text)).strip()

    @staticmethod
    def cleanup_timing_path(raw_timing_path: str) -> str:
        text = str(raw_timing_path or "").replace("\r\n", "\n").replace("\r", "\n")
        cleaned_lines = []
        for line in text.split("\n"):
            cleaned = re.sub(r"\\+\s*$", "", line).rstrip()
            if not cleaned:
                if cleaned_lines and cleaned_lines[-1] != "":
                    cleaned_lines.append("")
                continue
            cleaned_lines.append(cleaned)

        normalized_lines = []
        total = len(cleaned_lines)
        for idx, line in enumerate(cleaned_lines):
            normalized_lines.append(line)
            if not line.lower().startswith("data arrival time"):
                continue
            if idx + 1 >= total:
                continue
            next_line = cleaned_lines[idx + 1]
            if next_line == "":
                continue
            if next_line.lstrip().lower().startswith("clock "):
                normalized_lines.append("")
        return "\n".join(normalized_lines).strip("\n") or "No raw timing path text available."

    def _row_to_level2_group(self, version_id: int, row: sqlite3.Row) -> Level2Group:
        view_name = str(row["view_name"])
        return Level2Group(
            version_id=version_id,
            view_id=int(row["view_id"]),
            view_name=view_name,
            view_label=self.format_view_id(view_name),
            block_id=int(row["block_id"]),
            block_key=str(row["block_key"]),
            mode=str(row["mode"]),
            gid=int(row["gid"]),
            launch_clock=str(row["launch_clock"]),
            capture_clock=str(row["capture_clock"]),
            wns=float(row["wns"] or 0.0),
            tns=float(row["tns"] or 0.0),
            cnt=int(row["cnt"] or 0),
            max_skew=float(row["max_skew"] or 0.0),
            path_group=row["path_group"],
        )

    def _row_to_level3_path(self, row: sqlite3.Row) -> Level3Path:
        return Level3Path(
            version_id=int(row["version_id"]),
            view_id=int(row["view_id"]),
            block_id=int(row["block_id"]),
            mode=str(row["mode"]),
            gid=int(row["gid"]),
            pid=int(row["pid"]),
            start_point_pin=self.strip_trailing_parenthetical(row["start_point_pin"]),
            end_point_pin=self.strip_trailing_parenthetical(row["end_point_pin"]),
            launch_latency=float(row["launch_latency"] or 0.0),
            capture_latency=float(row["capture_latency"] or 0.0),
            data_latency=float(row["data_latency"] or 0.0),
            clock_skew=float(row["clock_skew"] or 0.0),
            slack_no_derate=(None if row["slack_no_derate"] is None else float(row["slack_no_derate"])),
            slack=float(row["slack"] or 0.0),
        )

    @staticmethod
    def _parse_target_list(raw_value: Any) -> List[dict]:
        if not raw_value:
            return []
        if isinstance(raw_value, list):
            return [target for target in raw_value if isinstance(target, dict)]
        if not isinstance(raw_value, str):
            return []
        try:
            parsed = json.loads(raw_value)
        except json.JSONDecodeError:
            return []
        if not isinstance(parsed, list):
            return []
        return [target for target in parsed if isinstance(target, dict)]

    @staticmethod
    def _target_text(target: Any) -> str:
        if isinstance(target, str):
            return target.strip()
        if isinstance(target, dict):
            for key in ("point", "text", "name", "value"):
                value = str(target.get(key, "")).strip()
                if value:
                    return value
        return ""

    def _resolve_latest_common_point(
        self,
        conn: sqlite3.Connection,
        timing_row: Optional[sqlite3.Row],
    ) -> str:
        if timing_row is None:
            return ""
        raw_targets = timing_row["latest_common_point_target"] if "latest_common_point_target" in timing_row.keys() else None
        timing_path_id = int(timing_row["timing_path_id"]) if timing_row["timing_path_id"] is not None else None

        for target in self._parse_target_list(raw_targets):
            target_text = self._target_text(target)
            if target_text:
                return target_text
            if timing_path_id is None:
                continue
            try:
                line_idx = int(target.get("line_idx"))
            except (TypeError, ValueError):
                continue
            if self.table_exists('string_pool'):
                row = conn.execute(
                    """
                    SELECT sp_p.value AS point
                      FROM timing_path_detail t
                      LEFT JOIN string_pool sp_p ON t.point_id = sp_p.id
                     WHERE t.timing_path_id = ?
                       AND t.line_idx = ?
                       AND TRIM(COALESCE(sp_p.value, '')) != ''
                      ORDER BY CASE data_type
                               WHEN 'arrival' THEN 0
                               WHEN 'data_path' THEN 1
                               WHEN 'required' THEN 2
                               ELSE 3
                               END
                      LIMIT 1
                    """,
                    (timing_path_id, line_idx),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT point
                      FROM timing_path_detail
                     WHERE timing_path_id = ?
                       AND line_idx = ?
                       AND TRIM(COALESCE(point, '')) != ''
                      ORDER BY CASE data_type
                               WHEN 'arrival' THEN 0
                               WHEN 'data_path' THEN 1
                               WHEN 'required' THEN 2
                               ELSE 3
                               END
                      LIMIT 1
                    """,
                    (timing_path_id, line_idx),
                ).fetchone()
            if row and str(row["point"]).strip():
                return str(row["point"]).strip()
        return ""

    def _critical_actions_from_row(self, timing_row: Optional[sqlite3.Row]) -> List[CriticalAction]:
        if timing_row is None:
            return []

        action_defs = [
            ("setup_at_same_cycle", "setup_at_same_cycle_flag", "setup_at_same_cycle_target", "cyan"),
            ("hold_at_different_cycle", "hold_at_diff_cycle_flag", "hold_at_diff_cycle_target", "amber"),
            ("different_clock_source", "different_clock_source_flag", "different_clock_source_target", "rose"),
            ("latest_common_point", "latest_common_point_flag", "latest_common_point_target", "violet"),
            ("cell_delay", "cell_delay_flag", "cell_delay_target", "emerald"),
            ("transition_delay", "transition_delay_flag", "transition_delay_target", "indigo"),
            ("large_fanout", "large_fanout_flag", "large_fanout_target", "magenta"),
            ("large_cap", "large_cap_flag", "large_cap_target", "olive"),
            ("large_uncertainty", "large_uncertainty_flag", "large_uncertainty_target", "crimson"),
            ("IO_delay", "IO_delay_flag", "IO_delay_target", "azure"),
            ("wrong_rc_annotated_type", "wrong_rc_annotated_type_flag", "wrong_rc_annotated_type_target", "yellow"),
            ("delta_trans", "delta_trans_flag", "delta_trans_target", "fuchsia"),
            ("delta_delay", "delta_delay_flag", "delta_delay_target", "lime"),
            ("large_library_setup_value", "large_library_setup_value_flag", "large_library_setup_value_target", "copper"),
            ("large_library_hold_value", "large_library_hold_value_flag", "large_library_hold_value_target", "teal"),
            ("clock_network_ideal", "clock_network_ideal_flag", "clock_network_ideal_target", "gold"),
            ("helf_cycle_path", "helf_cycle_path_flag", "helf_cycle_path_target", "brown"),
        ]

        actions = []
        keys = set(timing_row.keys())
        for label, flag_key, target_key, style in action_defs:
            if flag_key not in keys or target_key not in keys:
                continue
            targets = self._parse_target_list(timing_row[target_key])
            flag = self._as_bool(timing_row[flag_key])
            if not flag and not targets:
                continue
            actions.append(
                CriticalAction(
                    action_id=label,
                    label=label,
                    style=style,
                    targets=targets,
                )
            )
        return actions

    @staticmethod
    def _as_bool(value: Any) -> bool:
        try:
            return bool(int(value or 0))
        except (TypeError, ValueError):
            return bool(value)
