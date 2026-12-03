"""Complete ownership catalog for the parser's persisted SQLite columns.

This module is development metadata.  It is deliberately kept outside the
database: its job is to make schema changes and new vendor parsers fail tests
until every persisted column has an identified producer and validation rule.
"""

from dataclasses import dataclass
from typing import Dict, Iterable, Tuple


@dataclass(frozen=True)
class FieldSpec:
    table: str
    column: str
    source_type: str
    producer: str
    inputs: Tuple[str, ...]
    required_when: str
    not_applicable_when: str
    validation: str
    primetime_status: str
    tempus_status: str
    notes: str = ""


# Every persisted table and column is intentionally named here.  The schema
# coverage test compares this list with schema_sqlite.sql.
TABLE_COLUMNS: Dict[str, Tuple[str, ...]] = {
    "home_all_summary": ("version_id", "view_id", "path_group", "setup_path_count", "hold_path_count", "setup_wns", "hold_wns", "setup_tns", "hold_tns", "setup_cnt", "hold_cnt"),
    "home_summary_ready": ("version_id",),
    "skip_error": ("skip_error_id", "version_id", "view_id", "block_id", "mode", "source_file", "path_number", "path_group", "start_point", "end_point", "raw_timing_path", "create_date"),
    "basic_info": ("version_id", "version_name", "parser_path", "process_number", "create_date"),
    "block_mapping": ("block_id", "version_id", "block_key", "block_value"),
    "capacitance": ("version_id", "view_id", "cid", "block_id", "pin", "require_cap", "actual_cap", "slack"),
    "clock_transition": ("version_id", "view_id", "nid", "block_id", "drive_pin_id", "drive_cell_id", "violation_pin_id", "violation_cell_id", "max_tr", "worst_tr", "slack"),
    "critical_path_finder": ("id", "timing_path_id", "setup_at_same_cycle_flag", "setup_at_same_cycle_target", "hold_at_diff_cycle_flag", "hold_at_diff_cycle_target", "different_clock_source_flag", "different_clock_source_target", "latest_common_point_flag", "latest_common_point_target", "cell_delay_flag", "cell_delay_target", "transition_delay_flag", "transition_delay_target", "large_fanout_flag", "large_fanout_target", "large_cap_flag", "large_cap_target", "large_uncertainty_flag", "large_uncertainty_target", "IO_delay_flag", "IO_delay_target", "wrong_rc_annotated_type_flag", "wrong_rc_annotated_type_target", "delta_trans_flag", "delta_trans_target", "delta_delay_flag", "delta_delay_target", "large_library_setup_value_flag", "large_library_setup_value_target", "large_library_hold_value_flag", "large_library_hold_value_target", "clock_network_ideal_flag", "clock_network_ideal_target", "helf_cycle_path_flag", "helf_cycle_path_target", "create_date"),
    "data_transition": ("version_id", "view_id", "nid", "block_id", "drive_pin_id", "drive_cell_id", "violation_pin_id", "violation_cell_id", "max_tr", "worst_tr", "slack"),
    "double_switch_si": ("id", "version_id", "view_id", "block_id", "victim_net", "switch_direction", "actual_bump_height", "required_bump_height", "double_switch_slack", "create_date"),
    "drv_level0_summary": ("version_id", "block_id", "capacitance_cnt", "min_pulse_cnt", "clock_transition_cnt", "data_transition_cnt", "noise_source_cnt", "noise_endpoint_cnt", "double_switch_si_cnt", "forbidden_cell_cnt", "create_date"),
    "drv_level1_summary": ("version_id", "view_id", "block_id", "capacitance_cnt", "min_pulse_cnt", "clock_transition_cnt", "data_transition_cnt", "noise_source_cnt", "noise_endpoint_cnt", "double_switch_si_cnt", "forbidden_cell_cnt", "create_date"),
    "fp_shape": ("version_name", "design_name", "item", "llx", "lly", "urx", "ury"),
    "gid_pid_mapping": ("version_id", "view_id", "block_id", "mode", "gid", "pid", "level3_id", "timing_path_id", "create_date"),
    "level0_summary": ("version_id", "block_id", "setup_wns", "hold_wns", "create_date"),
    "level1_summary": ("version_id", "view_id", "block_id", "path_group", "setup_path_count", "hold_path_count", "setup_wns", "hold_wns", "setup_tns", "hold_tns", "setup_cnt", "hold_cnt", "create_date"),
    "level2_groups": ("version_id", "view_id", "block_id", "mode", "path_group", "gid", "launch_clock", "capture_clock", "wns", "tns", "cnt", "max_skew"),
    "level3_paths": ("level3_id", "timing_path_id", "version_id", "view_id", "block_id", "mode", "gid", "pid", "start_point", "end_point", "start_point_pin", "end_point_pin", "launch_latency", "capture_latency", "data_latency", "clock_skew", "slack_no_derate", "slack"),
    "min_pulse": ("version_id", "view_id", "id", "block_id", "pin_id", "require_pulse_width", "actual_pulse_width", "slack", "clock_id"),
    "noise": ("version_id", "view_id", "nid", "block_id", "mode", "noise_region", "pin", "net", "width", "height", "slack"),
    "noise_detail": ("id", "version_id", "view_id", "mode", "nid", "agg_net", "width", "height"),
    "parser_files": ("id", "version_id", "view_id", "mode", "file_path"),
    "string_pool": ("id", "value"),
    "timing_path": ("id", "_temp_old_id", "version_id", "view_id", "block_id", "mode", "status", "path_group", "launch_clock_id", "capture_clock_id", "gid", "pid", "start_point_id", "end_point_id", "start_point_pin_id", "end_point_pin_id", "launch_latency", "capture_latency", "data_latency", "clock_skew", "slack_no_derate", "slack", "arrival_time", "required_time", "raw_timing_path", "create_date"),
    "timing_path_detail": ("id", "timing_path_id", "data_type", "line_idx", "point_id", "cell_type_id", "net", "fanout", "cap", "mean", "sensit", "trans", "dtrans", "derate", "delta", "incr", "annotation_symbol", "flags", "path", "voltage", "location"),
    "view_info": ("view_id", "version_id", "view_name"),
}


TABLE_PRODUCERS = {
    "home_all_summary": "refresh_level_tables.sql from level1_summary",
    "home_summary_ready": "refresh_level_tables.sql after home aggregation completes",
    "skip_error": "STA parser validation failures",
    "basic_info": "DBManager.insert_or_get_version (init.ini/launcher)",
    "block_mapping": "DBManager.insert_block_mapping (init.ini block_list)",
    "capacitance": "PrimeTime DRV CapacitanceParser -> DBManager/QueueReader",
    "clock_transition": "PrimeTime DRV TransitionParser -> DBManager/QueueReader",
    "critical_path_finder": "critical_path_finder.check_critical_path -> DBManager/QueueReader",
    "data_transition": "PrimeTime DRV TransitionParser -> DBManager/QueueReader",
    "double_switch_si": "PrimeTime DRV DoubleSwitchParser -> DBManager/QueueReader",
    "drv_level0_summary": "refresh_level_tables.sql from drv_level1_summary",
    "drv_level1_summary": "refresh_level_tables.sql from DRV base tables",
    "fp_shape": "fp_shape_parser/main/parser_model/fp_shape_parser.py",
    "gid_pid_mapping": "refresh_level_tables.sql from level3_paths",
    "level0_summary": "refresh_level_tables.sql from level1_summary",
    "level1_summary": "refresh_level_tables.sql from timing_path",
    "level2_groups": "refresh_level_tables.sql from timing_path/string_pool",
    "level3_paths": "refresh_level_tables.sql from timing_path/string_pool/level2_groups",
    "min_pulse": "PrimeTime DRV MinPulseParser -> DBManager/QueueReader",
    "noise": "PrimeTime DRV NoiseParser -> DBManager/QueueReader",
    "noise_detail": "PrimeTime DRV NoiseParser aggressors -> DBManager/QueueReader",
    "parser_files": "DBManager.register_parser_file (file discovery)",
    "string_pool": "DBManager/QueueReader string interning",
    "timing_path": "PrimeTime STAParser.run_process -> DBManager/QueueReader",
    "timing_path_detail": "PrimeTime STAParser._parse_timing_path_detail -> DBManager/QueueReader",
    "view_info": "DBManager.get_or_create_view (directory/view discovery)",
}


TABLE_INPUTS = {
    "home_all_summary": ("level1_summary",),
    "home_summary_ready": ("basic_info", "level1_summary", "home_all_summary"),
    "skip_error": ("basic_info", "view_info", "block_mapping"),
    "basic_info": ("init.ini", "launcher CPU/process configuration"),
    "block_mapping": ("init.ini block_list",),
    "capacitance": ("CapacitanceResult", "version/view/block context"),
    "clock_transition": ("TransitionResult(clock)", "version/view/block context"),
    "critical_path_finder": ("STAPathResult", "TimingPathDetailResult", "critical_path_config"),
    "data_transition": ("TransitionResult(data)", "version/view/block context"),
    "double_switch_si": ("DoubleSwitchResult", "version/view/block context"),
    "drv_level0_summary": ("drv_level1_summary",),
    "drv_level1_summary": ("capacitance", "min_pulse", "clock_transition", "data_transition", "noise", "double_switch_si"),
    "fp_shape": ("floorplan shape input",),
    "gid_pid_mapping": ("level3_paths",),
    "level0_summary": ("level1_summary",),
    "level1_summary": ("timing_path",),
    "level2_groups": ("timing_path", "string_pool"),
    "level3_paths": ("timing_path", "string_pool", "level2_groups"),
    "min_pulse": ("MinPulseResult", "version/view/block context"),
    "noise": ("NoiseResult", "version/view/block context"),
    "noise_detail": ("NoiseResult.aggressors", "noise parent key"),
    "parser_files": ("file discovery result", "version/view context"),
    "string_pool": ("all interned result strings",),
    "timing_path": ("STAPathResult", "version/view/block context"),
    "timing_path_detail": ("TimingPathDetailResult", "timing_path parent ID"),
    "view_info": ("directory/view discovery", "version ID"),
}


SHARED_TABLES = {
    "basic_info", "block_mapping", "critical_path_finder",
    "drv_level0_summary", "drv_level1_summary", "gid_pid_mapping",
    "level0_summary", "level1_summary", "level2_groups", "level3_paths", "home_all_summary", "home_summary_ready", "skip_error",
    "parser_files", "string_pool", "view_info",
}


REPORT_SOURCE_COLUMNS = {
    "capacitance": {"pin", "require_cap", "actual_cap", "slack"},
    "clock_transition": {"max_tr", "worst_tr", "slack"},
    "data_transition": {"max_tr", "worst_tr", "slack"},
    "double_switch_si": {"victim_net", "switch_direction", "actual_bump_height", "required_bump_height", "double_switch_slack"},
    "fp_shape": {"version_name", "design_name", "item", "llx", "lly", "urx", "ury"},
    "min_pulse": {"require_pulse_width", "actual_pulse_width", "slack"},
    "noise": {"noise_region", "pin", "net", "width", "height", "slack"},
    "noise_detail": {"agg_net", "width", "height"},
    "timing_path": {"status", "path_group", "slack_no_derate", "slack", "arrival_time", "required_time", "raw_timing_path"},
    "timing_path_detail": {"net", "fanout", "cap", "mean", "sensit", "trans", "dtrans", "derate", "delta", "incr", "annotation_symbol", "flags", "path", "voltage", "location"},
}


COLUMN_OVERRIDES = {
    ("timing_path", "launch_latency"): ("PrimeTime_STAParser.get_launch_latency", ("launch root Path", "startpoint input Path"), "required except in2reg/in2out; legal zero when no launch FF"),
    ("timing_path", "capture_latency"): ("PrimeTime_STAParser.get_capture_latency", ("capture root Path", "endpoint clock input Path"), "required except reg2out/in2out; legal zero when no capture FF"),
    ("timing_path", "data_latency"): ("PrimeTime_STAParser.get_data_latency", ("data arrival Path", "data path start boundary Path"), "required for every timing path"),
    ("timing_path", "clock_skew"): ("STA_BaseParser.calculate_clock_skew", ("capture_latency", "launch_latency"), "must equal capture_latency - launch_latency"),
    ("timing_path", "launch_clock_id"): ("DBManager/QueueReader string interning", ("STAPathResult.launch_clock",), "must join to string_pool"),
    ("timing_path", "capture_clock_id"): ("DBManager/QueueReader string interning", ("STAPathResult.capture_clock",), "must join to string_pool"),
    ("timing_path", "start_point_id"): ("DBManager/QueueReader string interning", ("STAPathResult.start_point",), "must join to string_pool"),
    ("timing_path", "end_point_id"): ("DBManager/QueueReader string interning", ("STAPathResult.end_point",), "must join to string_pool"),
    ("timing_path", "start_point_pin_id"): ("DBManager/QueueReader string interning", ("STAPathResult.start_point_pin",), "must join to string_pool"),
    ("timing_path", "end_point_pin_id"): ("DBManager/QueueReader string interning", ("STAPathResult.end_point_pin",), "must join to string_pool"),
    ("timing_path_detail", "point_id"): ("DBManager/QueueReader string interning", ("TimingPathDetailResult.point",), "nullable only when report row has no point"),
    ("timing_path_detail", "cell_type_id"): ("DBManager/QueueReader string interning", ("TimingPathDetailResult.cell_type",), "nullable when report row has no cell type"),
    ("timing_path_detail", "data_type"): ("PrimeTime_STAParser timing section classifier", ("report row position", "startpoint boundary"), "arrival/data_path/required only"),
    ("timing_path_detail", "line_idx"): ("PrimeTime_STAParser line enumeration", ("raw_timing_path",), "non-negative and ordered within path"),
    ("string_pool", "value"): ("DBManager/QueueReader string interning", ("model string fields",), "unique and non-empty"),
    ("clock_transition", "drive_pin_id"): ("DBManager/QueueReader string interning", ("TransitionResult.drive_pin",), "must join to string_pool when source value is present"),
    ("clock_transition", "drive_cell_id"): ("DBManager/QueueReader string interning", ("TransitionResult.drive_cell",), "must join to string_pool when source value is present"),
    ("clock_transition", "violation_pin_id"): ("DBManager/QueueReader string interning", ("TransitionResult.violation_pin",), "must join to string_pool when source value is present"),
    ("clock_transition", "violation_cell_id"): ("DBManager/QueueReader string interning", ("TransitionResult.violation_cell",), "must join to string_pool when source value is present"),
    ("data_transition", "drive_pin_id"): ("DBManager/QueueReader string interning", ("TransitionResult.drive_pin",), "must join to string_pool when source value is present"),
    ("data_transition", "drive_cell_id"): ("DBManager/QueueReader string interning", ("TransitionResult.drive_cell",), "must join to string_pool when source value is present"),
    ("data_transition", "violation_pin_id"): ("DBManager/QueueReader string interning", ("TransitionResult.violation_pin",), "must join to string_pool when source value is present"),
    ("data_transition", "violation_cell_id"): ("DBManager/QueueReader string interning", ("TransitionResult.violation_cell",), "must join to string_pool when source value is present"),
    ("min_pulse", "pin_id"): ("DBManager/QueueReader string interning", ("MinPulseResult.pin",), "must join to string_pool"),
    ("min_pulse", "clock_id"): ("DBManager/QueueReader string interning", ("MinPulseResult.clock",), "must join to string_pool"),
    ("drv_level0_summary", "forbidden_cell_cnt"): ("refresh_level_tables.sql hard-coded constant", (), "currently always 0; no base producer table exists"),
    ("drv_level1_summary", "forbidden_cell_cnt"): ("refresh_level_tables.sql hard-coded constant", (), "currently always 0; no base producer table exists"),
}


ID_COLUMNS = {
    "id", "version_id", "view_id", "block_id", "timing_path_id", "level3_id",
    "nid", "cid", "gid", "pid", "point_id", "cell_type_id", "pin_id",
    "clock_id", "launch_clock_id", "capture_clock_id", "start_point_id",
    "end_point_id", "start_point_pin_id", "end_point_pin_id", "drive_pin_id",
    "drive_cell_id", "violation_pin_id", "violation_cell_id", "_temp_old_id",
}


def _build_catalog() -> Tuple[FieldSpec, ...]:
    specs = []
    for table, columns in TABLE_COLUMNS.items():
        for column in columns:
            source_type = "report_source" if column in REPORT_SOURCE_COLUMNS.get(table, set()) else "composed"
            producer = TABLE_PRODUCERS[table]
            inputs = TABLE_INPUTS[table]
            required = "schema NOT NULL/relationship rules; see schema and validation"
            validation = "must match declared SQLite type and constraints"
            if column in ID_COLUMNS:
                validation = "primary/foreign/generated ID must satisfy schema relationships"
            if column == "create_date":
                producer = "SQLite datetime('now') default"
                validation = "non-empty SQLite timestamp"
            override = COLUMN_OVERRIDES.get((table, column))
            if override:
                producer, inputs, validation = override
                source_type = "composed"
            if table == "fp_shape":
                primetime_status = "external_parser_present"
                tempus_status = "not_applicable_to_sta_drv_parser"
            elif source_type == "report_source" or (table == "timing_path" and column in {"launch_latency", "capture_latency", "data_latency"}):
                primetime_status = "implemented_pending_field_validation"
                tempus_status = "pending"
            elif table in SHARED_TABLES or "DBManager" in producer or "QueueReader" in producer or "SQLite" in producer or "refresh_level_tables.sql" in producer:
                primetime_status = "shared_implemented"
                tempus_status = "shared"
            else:
                primetime_status = "implemented_pending_field_validation"
                tempus_status = "pending"
            notes = ""
            if table in {"timing_path", "timing_path_detail"}:
                notes = "Tempus Setup: Tempus_STAParser/timing_parser; r2r and in2r samples validated; output endpoints and Hold pending. See TEMPUS_VALUE_DECISIONS.md."
                if tempus_status == "pending":
                    tempus_status = "setup_samples_validated_output_pending"
                if producer.startswith("PrimeTime"):
                    producer += " / Tempus_STAParser (Setup)"
            if table == "critical_path_finder" and column.endswith(("_flag", "_target")):
                producer += " / tempus_finder (Setup)"
                tempus_status = "setup_samples_validated_output_pending"
                if column.startswith(("delta_trans", "wrong_rc_annotated_type", "clock_network_ideal")):
                    tempus_status = "deferred_source"
                    notes = "Tempus: 0 / [] compatibility values mean not evaluated, not a passing check."
                elif column.startswith(("hold_at_diff", "large_library_hold")):
                    tempus_status = "pending_hold"
            if table in {"timing_path", "level3_paths"} and column == "slack_no_derate":
                required = "PrimeTime required; Tempus permits NULL while T01 is deferred"
                validation = "finite number, or Tempus NULL rendered as '-' (never coerce to zero)"
                tempus_status = "deferred_source_null_supported"
            if table == "timing_path_detail" and column in {"dtrans", "annotation_symbol"}:
                tempus_status = "deferred_source_empty_string"
                notes = "Tempus T02/T03: empty string, no fabricated numeric or annotation value."
            specs.append(FieldSpec(
                table=table,
                column=column,
                source_type=source_type,
                producer=producer,
                inputs=inputs,
                required_when=required,
                not_applicable_when="documented by field/path validation; otherwise never",
                validation=validation,
                primetime_status=primetime_status,
                tempus_status=tempus_status,
                notes=notes,
            ))
    return tuple(specs)


DB_FIELD_CATALOG = _build_catalog()


def catalog_keys(specs: Iterable[FieldSpec] = DB_FIELD_CATALOG):
    return {(spec.table, spec.column) for spec in specs}
