-- STA HTML SQLite schema
-- Parser writes base data to timing_path.
-- After parser done, run refresh_level_tables.sql to populate/rebuild level0~level3 tables.
-- Level4 raw text is read directly from timing_path.raw_timing_path.

PRAGMA foreign_keys = ON;

BEGIN;

-- ==================================
-- 1) Base dimension / file metadata
-- ==================================

CREATE TABLE IF NOT EXISTS string_pool (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    value  TEXT NOT NULL UNIQUE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_string_pool_value ON string_pool(value);

CREATE TABLE IF NOT EXISTS basic_info (
    version_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    version_name  TEXT NOT NULL,
    parser_path   TEXT NOT NULL,
    process_number INTEGER NOT NULL DEFAULT 0,
    create_date   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (version_name)
);

CREATE TABLE IF NOT EXISTS view_info (
    view_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id   INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_name    TEXT NOT NULL,                      -- ex: '002', '003'
    UNIQUE (version_id, view_name)
);

CREATE TABLE IF NOT EXISTS block_mapping (
    block_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id    INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    block_key     TEXT NOT NULL,                     -- normalized block name
    block_value   TEXT NOT NULL DEFAULT '',          -- mapping value (keyword / JSON string)
    UNIQUE (version_id, block_key)
);

CREATE TABLE IF NOT EXISTS parser_files (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id   INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id      INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    mode         TEXT NOT NULL DEFAULT '',
    file_path    TEXT NOT NULL,
    UNIQUE (version_id, view_id, file_path)
);

CREATE TABLE IF NOT EXISTS fp_shape (
    version_name   TEXT NOT NULL DEFAULT '',
    design_name    TEXT NOT NULL DEFAULT '',
    item           TEXT NOT NULL DEFAULT '',
    llx            REAL NOT NULL DEFAULT 0.0,
    lly            REAL NOT NULL DEFAULT 0.0,
    urx            REAL NOT NULL DEFAULT 0.0,
    ury            REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS data_transition (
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
);

CREATE TABLE IF NOT EXISTS clock_transition (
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
);

CREATE TABLE IF NOT EXISTS capacitance (
    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    cid             INTEGER NOT NULL CHECK (cid >= 0),
    block_id        INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    pin             TEXT NOT NULL DEFAULT '',
    require_cap     REAL NOT NULL DEFAULT 0.0,
    actual_cap      REAL NOT NULL DEFAULT 0.0,
    slack           REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (version_id, view_id, cid)
);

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
);

CREATE TABLE IF NOT EXISTS noise (
    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    nid             INTEGER NOT NULL CHECK (nid >= 0),
    block_id        INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    mode            TEXT NOT NULL DEFAULT '',           -- noise at source or endpoint
    noise_region    TEXT NOT NULL DEFAULT '',           -- above_low or below_high
    pin             TEXT NOT NULL DEFAULT '',
    net             TEXT NOT NULL DEFAULT '',
    width           REAL NOT NULL DEFAULT 0.0,
    height          REAL NOT NULL DEFAULT 0.0,
    slack           REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (version_id, view_id, mode, nid)
);

CREATE TABLE IF NOT EXISTS noise_detail (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    mode            TEXT NOT NULL DEFAULT '',
    nid             INTEGER NOT NULL,
    agg_net         TEXT NOT NULL DEFAULT '',
    width           REAL NOT NULL DEFAULT 0.0,
    height          REAL NOT NULL DEFAULT 0.0,
    FOREIGN KEY (version_id, view_id, mode, nid) REFERENCES noise(version_id, view_id, mode, nid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS double_switch_si (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id            INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id               INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    block_id              INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    victim_net            TEXT NOT NULL DEFAULT '',
    switch_direction      TEXT NOT NULL DEFAULT '',
    actual_bump_height    REAL NOT NULL DEFAULT 0.0,
    required_bump_height  REAL NOT NULL DEFAULT 0.0,
    double_switch_slack   REAL NOT NULL DEFAULT 0.0,
    create_date           TEXT NOT NULL DEFAULT (datetime('now'))
);



-- ==================================
-- 2) Parser output fact table
-- ==================================

CREATE TABLE IF NOT EXISTS timing_path (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    _temp_old_id      INTEGER DEFAULT NULL,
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
);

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
    large_fanout_flag            INTEGER NOT NULL DEFAULT 0,
    large_fanout_target          TEXT NOT NULL DEFAULT '[]',
    large_cap_flag               INTEGER NOT NULL DEFAULT 0,
    large_cap_target             TEXT NOT NULL DEFAULT '[]',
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
    clock_network_ideal_flag INTEGER NOT NULL DEFAULT 0,
    clock_network_ideal_target TEXT NOT NULL DEFAULT '[]',
    helf_cycle_path_flag INTEGER NOT NULL DEFAULT 0,
    helf_cycle_path_target TEXT NOT NULL DEFAULT '[]',
    create_date                  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- CREATE INDEX IF NOT EXISTS idx_critical_path_finder_timing_path
--    ON critical_path_finder (timing_path_id);

CREATE TABLE IF NOT EXISTS timing_path_detail (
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
);

-- Paths rejected by validation are retained for inspection without entering timing_path.
CREATE TABLE IF NOT EXISTS skip_error (
    skip_error_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    block_id        INTEGER REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    mode            TEXT NOT NULL DEFAULT '',
    source_file     TEXT NOT NULL DEFAULT '',
    path_number     INTEGER NOT NULL,
    path_group      TEXT NOT NULL DEFAULT '',
    start_point     TEXT NOT NULL DEFAULT '',
    end_point       TEXT NOT NULL DEFAULT '',
    raw_timing_path TEXT NOT NULL DEFAULT '',
    create_date     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- CREATE INDEX IF NOT EXISTS idx_timing_path_detail_timing_path
--     ON timing_path_detail (timing_path_id, data_type);

-- ==================================
-- 3) Materialized Level tables
-- ==================================

-- Level0: one row per (version, block)
CREATE TABLE IF NOT EXISTS level0_summary (
    version_id   INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    block_id     INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    setup_wns    REAL NOT NULL DEFAULT 0.0,
    hold_wns     REAL NOT NULL DEFAULT 0.0,
    create_date  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (version_id, block_id)
);

-- Level1: one row per (version, view, block)
CREATE TABLE IF NOT EXISTS level1_summary (
    version_id   INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id      INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    block_id     INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    path_group TEXT NOT NULL DEFAULT '',
    setup_path_count INTEGER NOT NULL DEFAULT 0,
    hold_path_count INTEGER NOT NULL DEFAULT 0,
    setup_wns    REAL NOT NULL DEFAULT 0.0,
    hold_wns     REAL NOT NULL DEFAULT 0.0,
    setup_tns    REAL NOT NULL DEFAULT 0.0,
    hold_tns     REAL NOT NULL DEFAULT 0.0,
    setup_cnt    INTEGER NOT NULL DEFAULT 0,
    hold_cnt     INTEGER NOT NULL DEFAULT 0,
    create_date  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (version_id, view_id, block_id, path_group)
);

-- Compatibility projection: old Level1 consumers retain their original grain.
CREATE VIEW IF NOT EXISTS level1_totals AS
SELECT version_id, view_id, block_id,
       SUM(setup_path_count) AS setup_path_count, SUM(hold_path_count) AS hold_path_count,
       COALESCE(MIN(CASE WHEN setup_path_count > 0 THEN setup_wns END), 0.0) AS setup_wns,
       COALESCE(MIN(CASE WHEN hold_path_count > 0 THEN hold_wns END), 0.0) AS hold_wns,
       SUM(setup_tns) AS setup_tns, SUM(hold_tns) AS hold_tns,
       SUM(setup_cnt) AS setup_cnt, SUM(hold_cnt) AS hold_cnt
FROM level1_summary GROUP BY version_id, view_id, block_id;

-- ALL is materialized from Level1, never scanned/aggregated from raw paths by GUI.
CREATE TABLE IF NOT EXISTS home_all_summary (
    version_id INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    path_group TEXT NOT NULL,
    setup_path_count INTEGER NOT NULL, hold_path_count INTEGER NOT NULL,
    setup_wns REAL, hold_wns REAL,
    setup_tns REAL NOT NULL, hold_tns REAL NOT NULL,
    setup_cnt INTEGER NOT NULL, hold_cnt INTEGER NOT NULL,
    PRIMARY KEY (version_id, view_id, path_group)
);
CREATE TABLE IF NOT EXISTS home_summary_ready (
    version_id INTEGER PRIMARY KEY REFERENCES basic_info(version_id) ON DELETE CASCADE
);

-- DRV Level0: one row per (version, block)
CREATE TABLE IF NOT EXISTS drv_level0_summary (
    version_id             INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    block_id               INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    capacitance_cnt        INTEGER NOT NULL DEFAULT 0,
    min_pulse_cnt          INTEGER NOT NULL DEFAULT 0,
    clock_transition_cnt   INTEGER NOT NULL DEFAULT 0,
    data_transition_cnt    INTEGER NOT NULL DEFAULT 0,
    noise_source_cnt       INTEGER NOT NULL DEFAULT 0,
    noise_endpoint_cnt     INTEGER NOT NULL DEFAULT 0,
    double_switch_si_cnt   INTEGER NOT NULL DEFAULT 0,
    forbidden_cell_cnt     INTEGER NOT NULL DEFAULT 0,
    create_date            TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (version_id, block_id)
);

-- DRV Level1: one row per (version, view, block)
CREATE TABLE IF NOT EXISTS drv_level1_summary (
    version_id             INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id                INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    block_id               INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    capacitance_cnt        INTEGER NOT NULL DEFAULT 0,
    min_pulse_cnt          INTEGER NOT NULL DEFAULT 0,
    clock_transition_cnt   INTEGER NOT NULL DEFAULT 0,
    data_transition_cnt    INTEGER NOT NULL DEFAULT 0,
    noise_source_cnt       INTEGER NOT NULL DEFAULT 0,
    noise_endpoint_cnt     INTEGER NOT NULL DEFAULT 0,
    double_switch_si_cnt   INTEGER NOT NULL DEFAULT 0,
    forbidden_cell_cnt     INTEGER NOT NULL DEFAULT 0,
    create_date            TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (version_id, view_id, block_id)
);

-- Level2: one row per group (GID)
CREATE TABLE IF NOT EXISTS level2_groups (
    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    block_id        INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    mode            TEXT NOT NULL CHECK (mode IN ('setup', 'hold')),
    path_group      TEXT NOT NULL DEFAULT '',
    gid             INTEGER NOT NULL CHECK (gid > 0),
    launch_clock    TEXT NOT NULL,
    capture_clock   TEXT NOT NULL,
    wns             REAL NOT NULL DEFAULT 0.0,
    tns             REAL NOT NULL DEFAULT 0.0,
    cnt             INTEGER NOT NULL DEFAULT 0,
    max_skew        REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (version_id, view_id, mode, gid),
    UNIQUE (version_id, view_id, block_id, mode, path_group, launch_clock, capture_clock)
);

-- Level3: one row per path (PID)
CREATE TABLE IF NOT EXISTS level3_paths (
    level3_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    timing_path_id    INTEGER NOT NULL UNIQUE REFERENCES timing_path(id) ON DELETE CASCADE,
    version_id        INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id           INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    block_id          INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    mode              TEXT NOT NULL CHECK (mode IN ('setup', 'hold')),
    gid               INTEGER NOT NULL CHECK (gid > 0),
    pid               INTEGER NOT NULL CHECK (pid > 0),
    start_point       TEXT NOT NULL DEFAULT '',
    end_point         TEXT NOT NULL DEFAULT '',
    start_point_pin   TEXT NOT NULL DEFAULT '',
    end_point_pin     TEXT NOT NULL DEFAULT '',
    launch_latency    REAL NOT NULL DEFAULT 0.0,
    capture_latency   REAL NOT NULL DEFAULT 0.0,
    data_latency      REAL NOT NULL DEFAULT 0.0,
    clock_skew        REAL NOT NULL DEFAULT 0.0,
    slack_no_derate   REAL DEFAULT NULL,
    slack             REAL NOT NULL DEFAULT 0.0,
    UNIQUE (version_id, view_id, mode, gid, pid)
);

-- GID/PID mapping: for fast "click GID -> list PID" navigation
CREATE TABLE IF NOT EXISTS gid_pid_mapping (
    version_id      INTEGER NOT NULL REFERENCES basic_info(version_id) ON DELETE CASCADE,
    view_id         INTEGER NOT NULL REFERENCES view_info(view_id) ON DELETE CASCADE,
    block_id        INTEGER NOT NULL REFERENCES block_mapping(block_id) ON DELETE CASCADE,
    mode            TEXT NOT NULL CHECK (mode IN ('setup', 'hold')),
    gid             INTEGER NOT NULL CHECK (gid > 0),
    pid             INTEGER NOT NULL CHECK (pid > 0),
    level3_id       INTEGER NOT NULL UNIQUE REFERENCES level3_paths(level3_id) ON DELETE CASCADE,
    timing_path_id  INTEGER NOT NULL UNIQUE REFERENCES timing_path(id) ON DELETE CASCADE,
    create_date     TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (version_id, view_id, mode, gid, pid)
);

-- ==================================
-- 4) Indexes
-- ==================================

CREATE INDEX IF NOT EXISTS idx_view_info_version_name
    ON view_info (version_id, view_name);

CREATE INDEX IF NOT EXISTS idx_block_mapping_version_key
    ON block_mapping (version_id, block_key);

CREATE INDEX IF NOT EXISTS idx_parser_files_route
    ON parser_files (version_id, view_id, mode);

CREATE INDEX IF NOT EXISTS idx_skip_error_route
    ON skip_error (version_id, view_id, block_id, mode, path_number);

CREATE INDEX IF NOT EXISTS idx_fp_shape_design_item
    ON fp_shape (design_name, item);

-- CREATE INDEX IF NOT EXISTS idx_timing_path_group_scan
--     ON timing_path (
--         version_id,
--         view_id,
--         mode,
--         block_id,
--         launch_clock_id,
--         capture_clock_id,
--         slack
--     );

-- CREATE INDEX IF NOT EXISTS idx_timing_path_gid_pid
--     ON timing_path (version_id, view_id, mode, gid, pid);

CREATE INDEX IF NOT EXISTS idx_timing_path_merge_helper
    ON timing_path (view_id, _temp_old_id);

CREATE INDEX IF NOT EXISTS idx_level1_route
    ON level1_summary (version_id, block_id, view_id);

CREATE INDEX IF NOT EXISTS idx_drv_level0_route
    ON drv_level0_summary (version_id, block_id);

CREATE INDEX IF NOT EXISTS idx_drv_level1_route
    ON drv_level1_summary (version_id, view_id, block_id);

CREATE INDEX IF NOT EXISTS idx_min_pulse_route
    ON min_pulse (version_id, view_id, block_id, id);

CREATE INDEX IF NOT EXISTS idx_level2_block
    ON level2_groups (version_id, mode, block_id, view_id, gid);

CREATE INDEX IF NOT EXISTS idx_level3_timing_path
    ON level3_paths (timing_path_id);

CREATE INDEX IF NOT EXISTS idx_gid_pid_mapping_block
    ON gid_pid_mapping (version_id, mode, block_id, view_id, gid, pid);

COMMIT;
