-- Refresh materialized level0~level3 tables from timing_path.
--
-- Usage:
-- - Bind :version_id to refresh one version.
-- - Bind NULL (or leave unbound in many sqlite clients) to refresh all versions.
--
-- This script is intended to run after parser finishes writing timing_path rows.

PRAGMA foreign_keys = ON;

BEGIN;

-- 1) Clear old materialized level data (scoped by version if provided).
DELETE FROM level3_paths
WHERE (:version_id IS NULL OR version_id = :version_id);

DELETE FROM level2_groups
WHERE (:version_id IS NULL OR version_id = :version_id);

DELETE FROM level1_summary
WHERE (:version_id IS NULL OR version_id = :version_id);

DELETE FROM level0_summary
WHERE (:version_id IS NULL OR version_id = :version_id);

DELETE FROM gid_pid_mapping
WHERE (:version_id IS NULL OR version_id = :version_id);

DELETE FROM drv_level1_summary
WHERE (:version_id IS NULL OR version_id = :version_id);

DELETE FROM drv_level0_summary
WHERE (:version_id IS NULL OR version_id = :version_id);

-- Reset backfilled routing fields on timing_path before re-ranking.
UPDATE timing_path
SET gid = NULL,
    pid = NULL
WHERE (:version_id IS NULL OR version_id = :version_id);

-- HOME_AGGREGATION_BEGIN
DELETE FROM home_all_summary WHERE (:version_id IS NULL OR version_id = :version_id);
DELETE FROM home_summary_ready WHERE (:version_id IS NULL OR version_id = :version_id);
-- 2) Build Level1 summary from timing_path.
INSERT INTO level1_summary (
    path_group,
    setup_path_count,
    hold_path_count,
    version_id,
    view_id,
    block_id,
    setup_wns,
    hold_wns,
    setup_tns,
    hold_tns,
    setup_cnt,
    hold_cnt
)
SELECT
    tp.path_group,
    SUM(CASE WHEN tp.mode = 'setup' THEN 1 ELSE 0 END),
    SUM(CASE WHEN tp.mode = 'hold' THEN 1 ELSE 0 END),
    tp.version_id,
    tp.view_id,
    tp.block_id,
    COALESCE(MIN(CASE WHEN tp.mode = 'setup' THEN tp.slack END), 0.0) AS setup_wns,
    COALESCE(MIN(CASE WHEN tp.mode = 'hold'  THEN tp.slack END), 0.0) AS hold_wns,
    COALESCE(SUM(CASE WHEN tp.mode = 'setup' AND tp.status = 'VIOLATED' THEN tp.slack ELSE 0.0 END), 0.0) AS setup_tns,
    COALESCE(SUM(CASE WHEN tp.mode = 'hold'  AND tp.status = 'VIOLATED' THEN tp.slack ELSE 0.0 END), 0.0) AS hold_tns,
    COALESCE(SUM(CASE WHEN tp.mode = 'setup' AND tp.status = 'VIOLATED' THEN 1 ELSE 0 END), 0) AS setup_cnt,
    COALESCE(SUM(CASE WHEN tp.mode = 'hold'  AND tp.status = 'VIOLATED' THEN 1 ELSE 0 END), 0) AS hold_cnt
FROM timing_path tp
WHERE (:version_id IS NULL OR tp.version_id = :version_id)
GROUP BY tp.version_id, tp.view_id, tp.block_id, tp.path_group;

-- 3) Build Level0 summary from Level1 summary.
INSERT INTO level0_summary (
    version_id,
    block_id,
    setup_wns,
    hold_wns
)
SELECT
    l1.version_id,
    l1.block_id,
    COALESCE(MIN(CASE WHEN l1.setup_path_count > 0 THEN l1.setup_wns END), 0.0) AS setup_wns,
    COALESCE(MIN(CASE WHEN l1.hold_path_count > 0 THEN l1.hold_wns END), 0.0) AS hold_wns
FROM level1_summary l1
WHERE (:version_id IS NULL OR l1.version_id = :version_id)
GROUP BY l1.version_id, l1.block_id;

INSERT INTO home_all_summary
SELECT version_id, view_id, path_group,
       SUM(setup_path_count), SUM(hold_path_count),
       MIN(CASE WHEN setup_path_count > 0 THEN setup_wns END),
       MIN(CASE WHEN hold_path_count > 0 THEN hold_wns END),
       SUM(setup_tns), SUM(hold_tns), SUM(setup_cnt), SUM(hold_cnt)
FROM level1_summary
WHERE (:version_id IS NULL OR version_id = :version_id)
GROUP BY version_id, view_id, path_group;
INSERT INTO home_summary_ready
SELECT version_id FROM basic_info WHERE (:version_id IS NULL OR version_id = :version_id);
-- HOME_AGGREGATION_END

-- 3.1) Build DRV Level1 summary from transition tables.
WITH drv_base_combos AS (
    SELECT
        v.version_id,
        v.view_id,
        bm.block_id
    FROM view_info v
    JOIN block_mapping bm
      ON bm.version_id = v.version_id
    WHERE (:version_id IS NULL OR v.version_id = :version_id)
),
clock_cnt AS (
    SELECT
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id) AS block_id,
        COUNT(t.nid) AS cnt
    FROM clock_transition t
    LEFT JOIN block_mapping bm_top
      ON bm_top.version_id = t.version_id
     AND LOWER(bm_top.block_key) = 'top'
    WHERE (:version_id IS NULL OR t.version_id = :version_id)
    GROUP BY
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id)
),
data_cnt AS (
    SELECT
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id) AS block_id,
        COUNT(t.nid) AS cnt
    FROM data_transition t
    LEFT JOIN block_mapping bm_top
      ON bm_top.version_id = t.version_id
     AND LOWER(bm_top.block_key) = 'top'
    WHERE (:version_id IS NULL OR t.version_id = :version_id)
    GROUP BY
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id)
),
cap_cnt AS (
    SELECT
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id) AS block_id,
        COUNT(t.cid) AS cnt
    FROM capacitance t
    LEFT JOIN block_mapping bm_top
      ON bm_top.version_id = t.version_id
     AND LOWER(bm_top.block_key) = 'top'
    WHERE (:version_id IS NULL OR t.version_id = :version_id)
    GROUP BY
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id)
),
min_pulse_cnt AS (
    SELECT
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id) AS block_id,
        COUNT(t.id) AS cnt
    FROM min_pulse t
    LEFT JOIN block_mapping bm_top
      ON bm_top.version_id = t.version_id
     AND LOWER(bm_top.block_key) = 'top'
    WHERE (:version_id IS NULL OR t.version_id = :version_id)
    GROUP BY
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id)
),
noise_source_cnt AS (
    SELECT
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id) AS block_id,
        COUNT(t.nid) AS cnt
    FROM noise t
    LEFT JOIN block_mapping bm_top
      ON bm_top.version_id = t.version_id
     AND LOWER(bm_top.block_key) = 'top'
    WHERE t.mode = 'noise_at_source'
      AND (:version_id IS NULL OR t.version_id = :version_id)
    GROUP BY
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id)
),
noise_endpoint_cnt AS (
    SELECT
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id) AS block_id,
        COUNT(t.nid) AS cnt
    FROM noise t
    LEFT JOIN block_mapping bm_top
      ON bm_top.version_id = t.version_id
     AND LOWER(bm_top.block_key) = 'top'
    WHERE t.mode = 'noise_at_endpoint'
      AND (:version_id IS NULL OR t.version_id = :version_id)
    GROUP BY
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id)
),
double_switch_si_cnt AS (
    SELECT
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id) AS block_id,
        COUNT(t.id) AS cnt
    FROM double_switch_si t
    LEFT JOIN block_mapping bm_top
      ON bm_top.version_id = t.version_id
     AND LOWER(bm_top.block_key) = 'top'
    WHERE (:version_id IS NULL OR t.version_id = :version_id)
    GROUP BY
        t.version_id,
        t.view_id,
        COALESCE(t.block_id, bm_top.block_id)
)
INSERT INTO drv_level1_summary (
    version_id,
    view_id,
    block_id,
    capacitance_cnt,
    min_pulse_cnt,
    clock_transition_cnt,
    data_transition_cnt,
    noise_source_cnt,
    noise_endpoint_cnt,
    double_switch_si_cnt,
    forbidden_cell_cnt
)
SELECT
    dbc.version_id,
    dbc.view_id,
    dbc.block_id,
    COALESCE(cp.cnt, 0) AS capacitance_cnt,
    COALESCE(mp.cnt, 0) AS min_pulse_cnt,
    COALESCE(cc.cnt, 0) AS clock_transition_cnt,
    COALESCE(dc.cnt, 0) AS data_transition_cnt,
    COALESCE(ns.cnt, 0) AS noise_source_cnt,
    COALESCE(ne.cnt, 0) AS noise_endpoint_cnt,
    COALESCE(ds.cnt, 0) AS double_switch_si_cnt,
    0 AS forbidden_cell_cnt
FROM drv_base_combos dbc
LEFT JOIN clock_cnt cc
  ON cc.version_id = dbc.version_id
 AND cc.view_id = dbc.view_id
 AND cc.block_id = dbc.block_id
LEFT JOIN data_cnt dc
  ON dc.version_id = dbc.version_id
 AND dc.view_id = dbc.view_id
 AND dc.block_id = dbc.block_id
LEFT JOIN cap_cnt cp
  ON cp.version_id = dbc.version_id
 AND cp.view_id = dbc.view_id
 AND cp.block_id = dbc.block_id
LEFT JOIN min_pulse_cnt mp
  ON mp.version_id = dbc.version_id
 AND mp.view_id = dbc.view_id
 AND mp.block_id = dbc.block_id
LEFT JOIN noise_source_cnt ns
  ON ns.version_id = dbc.version_id
 AND ns.view_id = dbc.view_id
 AND ns.block_id = dbc.block_id
LEFT JOIN noise_endpoint_cnt ne
  ON ne.version_id = dbc.version_id
 AND ne.view_id = dbc.view_id
 AND ne.block_id = dbc.block_id
LEFT JOIN double_switch_si_cnt ds
  ON ds.version_id = dbc.version_id
 AND ds.view_id = dbc.view_id
 AND ds.block_id = dbc.block_id;

-- 3.2) Build DRV Level0 summary from DRV Level1 summary.
INSERT INTO drv_level0_summary (
    version_id,
    block_id,
    capacitance_cnt,
    min_pulse_cnt,
    clock_transition_cnt,
    data_transition_cnt,
    noise_source_cnt,
    noise_endpoint_cnt,
    double_switch_si_cnt,
    forbidden_cell_cnt
)
SELECT
    d1.version_id,
    d1.block_id,
    COALESCE(SUM(d1.capacitance_cnt), 0) AS capacitance_cnt,
    COALESCE(SUM(d1.min_pulse_cnt), 0) AS min_pulse_cnt,
    COALESCE(SUM(d1.clock_transition_cnt), 0) AS clock_transition_cnt,
    COALESCE(SUM(d1.data_transition_cnt), 0) AS data_transition_cnt,
    COALESCE(SUM(d1.noise_source_cnt), 0) AS noise_source_cnt,
    COALESCE(SUM(d1.noise_endpoint_cnt), 0) AS noise_endpoint_cnt,
    COALESCE(SUM(d1.double_switch_si_cnt), 0) AS double_switch_si_cnt,
    COALESCE(SUM(d1.forbidden_cell_cnt), 0) AS forbidden_cell_cnt
FROM drv_level1_summary d1
WHERE (:version_id IS NULL OR d1.version_id = :version_id)
GROUP BY d1.version_id, d1.block_id;

-- 4) Build Level2 groups (assign GID per version/view/mode).
-- Aggregate numeric clock IDs before resolving names. One raw GROUP BY also
-- computes max skew; no per-path window sort is needed for this statistic.
WITH groups_base AS (
    SELECT version_id, view_id, block_id, mode, path_group,
           launch_clock_id, capture_clock_id,
           MIN(slack) AS wns,
           SUM(CASE WHEN status = 'VIOLATED' THEN slack ELSE 0.0 END) AS tns,
           SUM(CASE WHEN status = 'VIOLATED' THEN 1 ELSE 0 END) AS cnt,
           CASE WHEN ABS(MIN(clock_skew)) > ABS(MAX(clock_skew))
                THEN MIN(clock_skew) ELSE MAX(clock_skew) END AS max_skew
    FROM timing_path
    WHERE (:version_id IS NULL OR version_id = :version_id)
    GROUP BY version_id, view_id, mode, block_id, path_group,
             launch_clock_id, capture_clock_id
), groups_named AS (
    SELECT g.*, lc.value AS launch_clock, cc.value AS capture_clock
    FROM groups_base g
    LEFT JOIN string_pool lc ON lc.id = g.launch_clock_id
    LEFT JOIN string_pool cc ON cc.id = g.capture_clock_id
), groups_ranked AS (
    SELECT g.*, ROW_NUMBER() OVER (
        PARTITION BY version_id, view_id, mode
        ORDER BY wns, block_id, path_group, launch_clock, capture_clock
    ) AS gid
    FROM groups_named g
)
INSERT INTO level2_groups (
    version_id, view_id, block_id, mode, path_group, gid,
    launch_clock, capture_clock, wns, tns, cnt, max_skew
)
SELECT version_id, view_id, block_id, mode, path_group, gid,
       launch_clock, capture_clock, wns, tns, cnt, COALESCE(max_skew, 0.0)
FROM groups_ranked;

-- 5) Rank path rows by group and materialize a reusable temp set.
DROP TABLE IF EXISTS _ranked_paths;

CREATE TEMP TABLE _ranked_paths AS
SELECT
    tp.id AS timing_path_id,
    tp.version_id,
    tp.view_id,
    tp.block_id,
    tp.mode,
    l2.gid,
    ROW_NUMBER() OVER (
        PARTITION BY tp.version_id, tp.view_id, tp.mode, l2.gid
        ORDER BY tp.slack, tp.id
    ) AS pid,
    sp_sp.value AS start_point,
    sp_ep.value AS end_point,
    sp_spp.value AS start_point_pin,
    sp_epp.value AS end_point_pin,
    tp.launch_latency,
    tp.capture_latency,
    tp.data_latency,
    tp.clock_skew,
    tp.slack_no_derate,
    tp.slack
FROM timing_path tp
LEFT JOIN string_pool sp_lc ON tp.launch_clock_id = sp_lc.id
LEFT JOIN string_pool sp_cc ON tp.capture_clock_id = sp_cc.id
LEFT JOIN string_pool sp_sp ON tp.start_point_id = sp_sp.id
LEFT JOIN string_pool sp_ep ON tp.end_point_id = sp_ep.id
LEFT JOIN string_pool sp_spp ON tp.start_point_pin_id = sp_spp.id
LEFT JOIN string_pool sp_epp ON tp.end_point_pin_id = sp_epp.id
JOIN level2_groups l2
  ON l2.version_id = tp.version_id
 AND l2.view_id = tp.view_id
 AND l2.block_id = tp.block_id
 AND l2.mode = tp.mode
 AND l2.path_group = tp.path_group
 AND l2.launch_clock = sp_lc.value
 AND l2.capture_clock = sp_cc.value
WHERE (:version_id IS NULL OR tp.version_id = :version_id);

-- Create a unique index on the temp table to speed up the backfill UPDATE step (O(N^2) -> O(N log N))
CREATE UNIQUE INDEX IF NOT EXISTS idx_ranked_paths_id ON _ranked_paths (timing_path_id);

-- 6) Build Level3 from ranked rows (only keep level3/4 html needed columns).
INSERT INTO level3_paths (
    timing_path_id,
    version_id,
    view_id,
    block_id,
    mode,
    gid,
    pid,
    start_point,
    end_point,
    start_point_pin,
    end_point_pin,
    launch_latency,
    capture_latency,
    data_latency,
    clock_skew,
    slack_no_derate,
    slack
)
SELECT
    timing_path_id,
    version_id,
    view_id,
    block_id,
    mode,
    gid,
    pid,
    start_point,
    end_point,
    start_point_pin,
    end_point_pin,
    launch_latency,
    capture_latency,
    data_latency,
    clock_skew,
    slack_no_derate,
    slack
FROM _ranked_paths;

-- 7) Build GID/PID mapping table from Level3.
INSERT INTO gid_pid_mapping (
    version_id,
    view_id,
    block_id,
    mode,
    gid,
    pid,
    level3_id,
    timing_path_id
)
SELECT
    l3.version_id,
    l3.view_id,
    l3.block_id,
    l3.mode,
    l3.gid,
    l3.pid,
    l3.level3_id,
    l3.timing_path_id
FROM level3_paths l3
WHERE (:version_id IS NULL OR l3.version_id = :version_id);

-- 8) Backfill timing_path.gid / timing_path.pid (using EXISTS for 100% SQLite backward compatibility)
UPDATE timing_path
SET gid = (
        SELECT rp.gid
        FROM _ranked_paths rp
        WHERE rp.timing_path_id = timing_path.id
    ),
    pid = (
        SELECT rp.pid
        FROM _ranked_paths rp
        WHERE rp.timing_path_id = timing_path.id
    )
WHERE (:version_id IS NULL OR version_id = :version_id)
  AND EXISTS (
      SELECT 1
      FROM _ranked_paths rp
      WHERE rp.timing_path_id = timing_path.id
  );

DROP TABLE IF EXISTS _ranked_paths;

COMMIT;
