# DB Workflow (Parser Done -> Refresh)

## Tables
- `basic_info`: one version (`version_name`, `parser_path`)
- `view_info`: view list per version
- `block_mapping`: block mapping config per version
- `parser_files`: parser input file metadata (`mode` records setup/hold or DRV category)
- `timing_path`: parser output fact table (includes nullable `gid/pid`, backfilled by refresh, and `raw_timing_path` for Level4 detail)

Materialized level tables (for direct HTML read):
- `level0_summary`
- `level1_summary`
- `level2_groups`
- `level3_paths`
- `gid_pid_mapping` (click GID -> list PIDs, with mode)

## Data flow
1. Parser inserts rows into `timing_path` (plus dimension tables).
2. Parser done -> run `refresh_level_tables.sql`.
3. Refresh rebuilds `level0~level3`, rebuilds `gid_pid_mapping`, and backfills `timing_path.gid/pid`.
4. `gen_html` reads Level0~Level3 from materialized tables; Level4 raw detail reads `timing_path.raw_timing_path`.

## Refresh script
File: `refresh_level_tables.sql`

- Bind `:version_id` to refresh one version.
- Bind `NULL` (or leave unbound in many sqlite clients) to refresh all versions.

## Why this layout
- Write path stays simple: parser focuses on one fact table (`timing_path`).
- Read path is fast: HTML uses pre-built level tables.
- Rebuild is deterministic: rerun refresh safely after parser updates.
