import os
import shutil
import html as html_lib
import re
import json
import zlib
from urllib.parse import quote

from critical_path_finder import critical_path_finder, create_critical_path_finder

class GenLevel234Mixin:

    @staticmethod
    def _cleanup_level4_display_text(raw_timing_path: str) -> str:
        return critical_path_finder.build_display_text(raw_timing_path)

    @staticmethod
    def _strip_trailing_parenthetical(text: str) -> str:
        return re.sub(r"\s*\([^()]*\)\s*$", "", str(text)).strip()

    def _get_critical_path_finder(self):
        finder = getattr(self, "_critical_path_finder", None)
        if finder is not None:
            return finder

        report_type = str(getattr(self, "report_type", "primetime") or "primetime")
        finder = create_critical_path_finder(report_type)
        self._critical_path_finder = finder
        return finder

    def generate_levels_2_3_4(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT version_id, version_name FROM basic_info ORDER BY version_name DESC")
            versions = cursor.fetchall()
            
            for version in versions:
                v_id = version['version_id']
                v_name = version['version_name']
                
                # Fetch Level 2 Groups
                cursor.execute("""
                    SELECT g.view_id, v.view_name, g.block_id, b.block_key as block,
                           g.mode, g.gid, g.launch_clock, g.capture_clock,
                           g.wns, g.tns, g.cnt, g.max_skew
                    FROM level2_groups g
                    JOIN view_info v ON g.view_id = v.view_id
                    JOIN block_mapping b ON g.block_id = b.block_id
                    WHERE g.version_id = ?
                    ORDER BY g.mode, g.wns ASC
                """, (v_id,))
                
                groups = cursor.fetchall()
                
                # We need to organize groups by mode for the Level 2 master HTML
                level2_master_rows = {"setup": [], "hold": []}
                
                for group in groups:
                    gid_str = f"{group['gid']:04d}"
                    row_dict = {
                        "view_id": group['view_id'], # needed for next levels
                        "view": group['view_name'],
                        "block_id": group['block_id'],
                        "block": group['block'],
                        "launch_clock": group['launch_clock'],
                        "capture_clock": group['capture_clock'],
                        "wns": group['wns'],
                        "tns": group['tns'],
                        "cnt": group['cnt'],
                        "max_skew": group['max_skew'],
                        "gid": group['gid'],
                        "gid_str": gid_str,
                        "mode": group['mode']
                    }
                    level2_master_rows[group['mode']].append(row_dict)
                
                # ---------------- LEVEL 2 MASTER ----------------
                self._gen_level2_master_html(v_name, level2_master_rows)
                
                # Process each block/mode/view (Like gen_level2_groups_pages in original)
                self._gen_level2_group_drilldowns(v_name, level2_master_rows)
                
                # Process Level 3 and 4 
                for mode, mode_groups in level2_master_rows.items():
                    for group_row in mode_groups:
                        # query Level 3 paths for this group
                        cursor.execute("""
                            SELECT p.pid, p.start_point_pin, p.end_point_pin,
                                   p.launch_latency, p.capture_latency, p.data_latency,
                                   p.clock_skew, p.slack, p.slack_no_derate
                            FROM level3_paths p
                            WHERE p.version_id = ? AND p.view_id = ? AND p.block_id = ?
                              AND p.mode = ? AND p.gid = ?
                            ORDER BY p.pid ASC
                        """, (v_id, group_row['view_id'], group_row['block_id'], mode, group_row['gid']))
                        
                        paths = cursor.fetchall()
                        
                        v_str = self._format_view_id(group_row['view'])
                        
                        # Generate LEVEL 3 Path HTML
                        self._gen_level3_paths_html(
                            v_name, group_row, paths,
                            v_str, mode
                        )
                        
                        # Generate LEVEL 4 Details HTML directly using gid_pid_mapping
                        for path in paths:
                            cursor.execute("""
                                SELECT
                                    t.id AS timing_path_id,
                                    t.raw_timing_path,
                                    cpf.setup_at_same_cycle_flag,
                                    cpf.setup_at_same_cycle_target,
                                    cpf.hold_at_diff_cycle_flag,
                                    cpf.hold_at_diff_cycle_target,
                                    cpf.different_clock_source_flag,
                                    cpf.different_clock_source_target,
                                    cpf.latest_common_point_flag,
                                    cpf.latest_common_point_target,
                                    cpf.cell_delay_flag,
                                    cpf.cell_delay_target,
                                    cpf.transition_delay_flag,
                                    cpf.transition_delay_target,
                                    cpf.large_fanout_flag,
                                    cpf.large_fanout_target,
                                    cpf.large_cap_flag,
                                    cpf.large_cap_target,
                                    cpf.large_uncertainty_flag,
                                    cpf.large_uncertainty_target,
                                    cpf.IO_delay_flag,
                                    cpf.IO_delay_target,
                                    cpf.wrong_rc_annotated_type_flag,
                                    cpf.wrong_rc_annotated_type_target,
                                    cpf.delta_trans_flag,
                                    cpf.delta_trans_target,
                                    cpf.delta_delay_flag,
                                    cpf.delta_delay_target,
                                    cpf.large_library_setup_value_flag,
                                    cpf.large_library_setup_value_target,
                                    cpf.large_library_hold_value_flag,
                                    cpf.large_library_hold_value_target,
                                    cpf.clock_network_ideal_flag,
                                    cpf.clock_network_ideal_target,
                                    cpf.helf_cycle_path_flag,
                                    cpf.helf_cycle_path_target
                                FROM timing_path t
                                JOIN gid_pid_mapping m ON t.id = m.timing_path_id
                                LEFT JOIN critical_path_finder cpf ON cpf.timing_path_id = t.id
                                WHERE m.version_id = ? AND m.view_id = ? AND m.block_id = ?
                                  AND m.mode = ? AND m.gid = ? AND m.pid = ?
                            """, (v_id, group_row['view_id'], group_row['block_id'], mode, group_row['gid'], path['pid']))
                            
                            timing_row = cursor.fetchone()
                            if timing_row and timing_row['raw_timing_path']:
                                raw_val = timing_row['raw_timing_path']
                                if isinstance(raw_val, bytes):
                                    raw_timing_path = zlib.decompress(raw_val).decode('utf-8')
                                else:
                                    raw_timing_path = str(raw_val)
                            else:
                                raw_timing_path = "No raw timing path text available."
                            last_common_point = self._resolve_latest_common_point(cursor, timing_row)
                            
                            self._gen_level4_detail_html(
                                v_name, group_row, path, v_str, mode, raw_timing_path, timing_row, last_common_point
                            )

    def _gen_level2_master_html(self, version_name, level2_master_rows):
        headers = ["GID", "View", "Block", "Launch Clock", "Capture Clock", "WNS", "TNS", "CNT", "Max Skew"]
        header_html = "".join([f"                        <th>{h}</th>\n" for h in headers])

        def build_rows_html(rows, mode_str):
            if not rows:
                return f"""                    <tr>
                        <td colspan="{len(headers)}">No data.</td>
                    </tr>"""

            row_html = []
            for row in rows:
                view_str = self._format_view_id(row['view'])
                row_html.append(
                    "                    <tr>\n"
                    f"                        <td><a href=\"level3_GID/{mode_str}/{view_str}/{row['gid_str']}.html\">{row['gid_str']}</a></td>\n"
                    f"                        <td>{view_str}</td>\n"
                    f"                        <td>{row['block']}</td>\n"
                    f"                        <td>{row['launch_clock']}</td>\n"
                    f"                        <td>{row['capture_clock']}</td>\n"
                    f"                        <td>{self._format_single_metric_cell(row['wns'], 'wns')}</td>\n"
                    f"                        <td>{self._format_single_metric_cell(row['tns'], 'tns')}</td>\n"
                    f"                        <td>{self._format_single_metric_cell(row['cnt'], 'cnt')}</td>\n"
                    f"                        <td>{self._format_single_metric_cell(row['max_skew'], 'wns')}</td>\n"
                    "                    </tr>"
                )
            return "\n".join(row_html)

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Version Summary - LEVEL 2</title>
    <link rel="stylesheet" href="../../style.css">
    <script src="../../js/sortTable.js"></script>
</head>
<body>
    <nav class="breadcrumb">
        <a href="../../index.html">Home</a>
        <a href="sta_report/level1.html">{version_name} (Level1)</a>
        <span>{version_name} (Level2)</span>
    </nav>
    <header>
        <h1>{version_name} Level 2 Summary</h1>
        <p>Clock pair statistics sorted by WNS</p>
    </header>
    <section>
        <h2>Setup</h2>
        <div class="table-container">
            <table>
                <thead><tr>{header_html}</tr></thead>
                <tbody>{build_rows_html(level2_master_rows['setup'], "setup")}</tbody>
            </table>
        </div>
    </section>
    <section>
        <h2>Hold</h2>
        <div class="table-container">
            <table>
                <thead><tr>{header_html}</tr></thead>
                <tbody>{build_rows_html(level2_master_rows['hold'], "hold")}</tbody>
            </table>
        </div>
    </section>
</body>
</html>
"""
        version_dir = os.path.join(self.output_dir, "python_proc", "reports", version_name)
        os.makedirs(version_dir, exist_ok=True)
        with open(os.path.join(version_dir, "level2.html"), "w", encoding="utf-8") as f:
            f.write(html)

    def _build_level2_groups_table_html(self, headers, rows, show_block_col, level3_base_path, mode):
        header_html = "".join([f"                        <th>{h}</th>\n" for h in headers])
        if rows:
            row_html_list = []
            for row in rows:
                view_str = self._format_view_id(row['view'])
                cells = [f"<td><a href=\"{level3_base_path}/{mode}/{view_str}/{row['gid_str']}.html\">{row['gid_str']}</a></td>"]
                if show_block_col:
                    cells.append(f"<td>{row['block']}</td>")
                cells.extend([
                    f"<td>{row['launch_clock']}</td>",
                    f"<td>{row['capture_clock']}</td>",
                    f"<td>{self._format_single_metric_cell(row['wns'], 'wns')}</td>",
                    f"<td>{self._format_single_metric_cell(row['tns'], 'tns')}</td>",
                    f"<td>{self._format_single_metric_cell(row['cnt'], 'cnt')}</td>",
                    f"<td>{self._format_single_metric_cell(row['max_skew'], 'wns')}</td>",
                ])
                row_html_list.append("                    <tr>\n" + "                        \n                        ".join(cells) + "\n                    </tr>")
            rows_html = "\n".join(row_html_list)
        else:
            rows_html = f"""                    <tr><td colspan="{len(headers)}">No data.</td></tr>"""
        return f"""        <div class="table-container">
            <table>
                <thead><tr>{header_html}</tr></thead>
                <tbody>
{rows_html}
                </tbody>
            </table>
        </div>
"""

    def _gen_level2_group_drilldowns(self, version_name, level2_master_rows):
        # We need to recreate the block/mode/view pages
        def get_unique_blocks(rows):
            return list(set([r['block'].lower() for r in rows]))
            
        all_blocks_across_modes = []
        for m in ("setup", "hold"):
            all_blocks_across_modes.extend(get_unique_blocks(level2_master_rows[m]))
        unique_blocks = list(set(all_blocks_across_modes))

        block_defs = [("all", "ALL"), ("top", "TOP")]
        for b in unique_blocks:
            if b not in ("all", "top"):
                block_defs.append((b, b))

        for block_folder, block_display in block_defs:
            for mode in ("setup", "hold"):
                all_rows = level2_master_rows[mode]
                if block_folder == "all":
                    rows = all_rows
                else:
                    rows = [r for r in all_rows if r['block'].lower() == block_folder]

                groups_by_view = {}
                for r in rows:
                    v = r['view']
                    if v not in groups_by_view:
                        groups_by_view[v] = []
                    groups_by_view[v].append(r)
                
                sorted_views = sorted(groups_by_view.keys(), key=self._view_sort_key)
                view_rows = [(v, groups_by_view[v]) for v in sorted_views]

                # Main block page
                self._write_level2_drilldown_file(version_name, block_folder, block_display, mode, view_rows)

                # Per view pages
                for v_name, v_rows in view_rows:
                    self._write_level2_drilldown_file(version_name, block_folder, block_display, mode, [(v_name, v_rows)], self._format_view_id(v_name))

    def _write_level2_drilldown_file(self, version_name, block_folder, block_display, mode, view_rows, specific_view=None):
        show_block_col = block_folder == "all"
        headers = ["GID", "Launch Clock", "Capture Clock", "WNS", "TNS", "CNT", "Max Skew"]
        if show_block_col:
            headers.insert(1, "Block")

        mode_title = "Setup" if mode == "setup" else "Hold"
        level3_base_path = "../../../../level3_GID" if specific_view else "../../../level3_GID"

        section_html_list = []
        for v_name, rows in view_rows:
            section_title = f"Block: {block_display}  View: {self._format_view_id(v_name)}"
            section_html_list.append(
                f"    <section>\n        <h2>{section_title}</h2>\n"
                f"{self._build_level2_groups_table_html(headers, rows, show_block_col, level3_base_path, mode)}"
                "    </section>"
            )

        if not section_html_list:
            section_html_list.append(
                f"    <section>\n        <h2>Block: {block_display}</h2>\n"
                f"{self._build_level2_groups_table_html(headers, [], show_block_col, level3_base_path, mode)}"
                "    </section>"
            )

        if specific_view:
            css_path = "../../../../../../style.css"
            js_path = "../../../../../../js/sortTable.js"
            nav = f'<nav class="breadcrumb"><a href="../../../../../../index.html">Home</a> <a href="../../../../sta_report/level1.html">{version_name} (Level1)</a> <span>{block_display}_{mode_title}_{specific_view}(level2)</span></nav>'
            out_dir = os.path.join(self.output_dir, "python_proc", "reports", version_name, "level2_groups", block_folder, mode, specific_view)
        else:
            css_path = "../../../../../style.css"
            js_path = "../../../../../js/sortTable.js"
            nav = f'<nav class="breadcrumb"><a href="../../../../../index.html">Home</a> <a href="../../../sta_report/level1.html">{version_name} (Level1)</a> <span>{block_display}_{mode_title}(level2)</span></nav>'
            out_dir = os.path.join(self.output_dir, "python_proc", "reports", version_name, "level2_groups", block_folder, mode)

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{version_name} Clock Group Summary</title>
    <link rel="stylesheet" href="{css_path}">
    <script src="{js_path}"></script>
</head>
<body>
{nav}
    <header>
        <h1>{version_name} Clock Group Summary</h1>
        <p>Corner detail by launch and capture clock pairs</p>
        <p>Block: {block_display} | Mode: {mode_title}</p>
    </header>
{''.join(section_html_list)}
</body>
</html>"""
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "level2_groups.html"), "w", encoding="utf-8") as f:
            f.write(html)


    def _gen_level3_paths_html(self, version_name, group_row, paths, view_str, mode):
        gid_str = group_row["gid_str"]
        mode_title = "Setup" if mode == "setup" else "Hold"
        
        output_dir = os.path.join(
            self.output_dir, "python_proc", "reports", version_name, "level3_GID", mode, view_str
        )
        os.makedirs(output_dir, exist_ok=True)
        rows_per_page = max(1, int(getattr(self, "level3_rows_per_page", 1000)))
        total_rows = len(paths)
        total_pages = max(1, (total_rows + rows_per_page - 1) // rows_per_page)

        headers = ["PID", "Start Point", "End Point", "Launch Latency", "Capture Latency", "Data Latency", "Clock Skew", "Slack (No Derate)", "Slack"]
        header_html = "".join([f"                        <th>{h}</th>\n" for h in headers])

        nav_prefix = f"""    <nav class="breadcrumb"><a href="../../../../../index.html">Home</a> <a href="../../../level2.html">{version_name} (Level2)</a>"""
        css_path = "../../../../../style.css"
        js_path = "../../../../../js/sortTable.js"

        inline_style = """
    <style>
        .level3-table-wrap { overflow-x: hidden; }
        .level3-table { table-layout: fixed; width: 100%; }
        .level3-table th, .level3-table td { vertical-align: top; }
        .level3-table th:nth-child(1), .level3-table td:nth-child(1) { width: 4%; }
        .level3-table th:nth-child(2), .level3-table th:nth-child(3), .level3-table td:nth-child(2), .level3-table td:nth-child(3) { width: 33%; }
        .level3-table th:nth-child(4), .level3-table td:nth-child(4), .level3-table td:nth-child(5), .level3-table td:nth-child(6), .level3-table td:nth-child(7), .level3-table td:nth-child(8), .level3-table td:nth-child(9), .level3-table th:nth-child(5), .level3-table th:nth-child(6), .level3-table th:nth-child(7), .level3-table th:nth-child(8), .level3-table th:nth-child(9) { width: 5%; }
        .point-cell { min-width: 0; }
        .point-text { display: block; line-height: 1.35; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .point-text.is-expanded { white-space: normal; word-break: break-word; overflow-wrap: anywhere; overflow: visible; text-overflow: clip; }
        .level3-controls { margin-bottom: 0.75rem; }
        .point-toggle { margin-top: 0.45rem; padding: 0.2rem 0.5rem; font-size: 0.75rem; border: 1px solid var(--border-color); border-radius: 6px; background: var(--bg-tertiary); color: var(--text-main); cursor: pointer; }
        .point-toggle:hover { background: var(--bg-secondary); }
        .level3-pagination { display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.5rem; font-size: 0.8rem; }
        .level3-pagination .page-meta { margin-right: 0.5rem; }
        .level3-pagination a { text-decoration: none; }
        .level3-pagination .disabled, .level3-pagination .sep { color: var(--text-muted); }
        .level3-pagination .page-numbers { display: inline-flex; align-items: center; gap: 0.25rem; }
        .level3-pagination .page-number { display: inline-block; min-width: 1.8em; text-align: center; padding: 0.05rem 0.2rem; border-radius: 4px; }
        .level3-pagination .page-number.current { background: var(--bg-secondary); border: 1px solid var(--border-color); font-weight: 700; }
        .level3-pagination .page-dot { color: var(--text-muted); padding: 0 0.1rem; }
    </style>
"""

        inline_script = """
    <script>
    (function () {
        const textNodes = Array.from(document.querySelectorAll(".point-text"));
        const cellButtons = Array.from(document.querySelectorAll(".point-toggle[data-target]"));
        const globalButton = document.getElementById("toggle-all-points");
        function setExpanded(target, expand) {
            if (!target) return;
            target.classList.toggle("is-expanded", expand);
            const button = document.querySelector('.point-toggle[data-target="' + target.id + '"]');
            if (button) { button.setAttribute("aria-expanded", expand ? "true" : "false"); button.textContent = expand ? "收合" : "展開"; }
        }
        function refreshGlobalButton() {
            if (!globalButton) return;
            const allExpanded = textNodes.length > 0 && textNodes.every((node) => node.classList.contains("is-expanded"));
            globalButton.setAttribute("data-expanded", allExpanded ? "true" : "false");
            globalButton.textContent = allExpanded ? "全部收合回1行" : "全部展開全文";
        }
        cellButtons.forEach((button) => {
            button.addEventListener("click", () => {
                const target = document.getElementById(button.getAttribute("data-target"));
                if (target) { setExpanded(target, !target.classList.contains("is-expanded")); refreshGlobalButton(); }
            });
        });
        if (globalButton) {
            globalButton.addEventListener("click", () => {
                const expandAll = globalButton.getAttribute("data-expanded") !== "true";
                textNodes.forEach((target) => setExpanded(target, expandAll));
                refreshGlobalButton();
            });
        }
    })();
    </script>
"""
        for page_idx in range(1, total_pages + 1):
            page_start = (page_idx - 1) * rows_per_page
            page_end = page_start + rows_per_page
            page_rows = paths[page_start:page_end]

            if page_rows:
                row_html_list = []
                for path in page_rows:
                    pid_str = f"{path['pid']:04d}"
                    slack_no_derate_html = self._format_single_metric_cell(path["slack_no_derate"], "wns")
                    slack_html = self._format_single_metric_cell(path["slack"], "wns")

                    start_point_text = html_lib.escape(self._strip_trailing_parenthetical(path["start_point_pin"]))
                    end_point_text = html_lib.escape(self._strip_trailing_parenthetical(path["end_point_pin"]))
                    
                    sp_id = f"start_point_{path['pid']}"
                    ep_id = f"end_point_{path['pid']}"

                    start_point_cell = f'<td class="point-cell"><div id="{sp_id}" class="point-text" title="{start_point_text}">{start_point_text}</div><button type="button" class="point-toggle" data-target="{sp_id}" aria-expanded="false">展開</button></td>'
                    end_point_cell = f'<td class="point-cell"><div id="{ep_id}" class="point-text" title="{end_point_text}">{end_point_text}</div><button type="button" class="point-toggle" data-target="{ep_id}" aria-expanded="false">展開</button></td>'

                    pid_href = f"../../../level4_PID/{mode}/{view_str}/{gid_str}_{path['pid']}.html"
                    pid_cell = f'<td><a href="{pid_href}">{pid_str}</a></td>'

                    cells = [
                        pid_cell, start_point_cell, end_point_cell,
                        f"<td>{path['launch_latency']:.4f}</td>",
                        f"<td>{path['capture_latency']:.4f}</td>",
                        f"<td>{path['data_latency']:.4f}</td>",
                        f"<td>{path['clock_skew']:.4f}</td>",
                        f"<td>{slack_no_derate_html}</td>",
                        f"<td>{slack_html}</td>",
                    ]
                    row_html_list.append("                    <tr>\n                        " + "\n                        ".join(cells) + "\n                    </tr>")
                rows_html = "\n".join(row_html_list)
                control_html = """        <div class="level3-controls">
            <button type="button" id="toggle-all-points" class="point-toggle point-toggle-global" data-expanded="false">全部展開全文</button>
        </div>"""
            else:
                rows_html = f"""                    <tr><td colspan="{len(headers)}">No data available.</td></tr>"""
                control_html = ""

            if total_rows > 0:
                row_begin = page_start + 1
                row_end = min(total_rows, page_end)
            else:
                row_begin = 0
                row_end = 0

            def page_file_name(idx: int) -> str:
                return f"{gid_str}.html" if idx == 1 else f"{gid_str}_p{idx:04d}.html"

            prev_href = page_file_name(page_idx - 1) if page_idx > 1 else ""
            next_href = page_file_name(page_idx + 1) if page_idx < total_pages else ""

            def build_compact_page_tokens(current: int, total: int):
                if total <= 0:
                    return []
                keep = {1, total, current - 1, current, current + 1}
                keep.update(range(10, total + 1, 10))
                keep = sorted([p for p in keep if 1 <= p <= total])
                tokens = []
                prev = None
                for p in keep:
                    if prev is not None and p - prev > 1:
                        tokens.append("..")
                    tokens.append(p)
                    prev = p
                return tokens

            page_nav_html = ""
            if total_pages > 1:
                prev_link = f'<a href="{prev_href}">上一頁</a>' if prev_href else '<span class="disabled">上一頁</span>'
                next_link = f'<a href="{next_href}">下一頁</a>' if next_href else '<span class="disabled">下一頁</span>'
                page_tokens = build_compact_page_tokens(page_idx, total_pages)
                page_num_parts = []
                for token in page_tokens:
                    if token == "..":
                        page_num_parts.append('<span class="page-dot">..</span>')
                    elif token == page_idx:
                        page_num_parts.append(f'<span class="page-number current">{token}</span>')
                    else:
                        page_num_parts.append(f'<a class="page-number" href="{page_file_name(int(token))}">{token}</a>')
                page_nav_html = (
                    '        <div class="level3-pagination">'
                    f'<span class="page-meta">第 {page_idx}/{total_pages} 頁 '
                    f'(Rows {row_begin}-{row_end} / {total_rows})</span>'
                    f'{prev_link}<span class="sep">|</span>'
                    f'<span class="page-numbers">{"".join(page_num_parts)}</span>'
                    f'<span class="sep">|</span>{next_link}'
                    '</div>\n'
                )

            nav = (
                f'{nav_prefix} <span>{mode_title} / Block:{group_row["block"]}/View:{view_str} '
                f'/ GID: {gid_str}(level3) / Page {page_idx}/{total_pages}</span></nav>'
            )

            html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Level3 Detail - GID {gid_str}</title>
    <link rel="stylesheet" href="{css_path}">
    <script src="{js_path}"></script>
{inline_style}
</head>
<body>
{nav}
    <header>
        <h1>Path Summary</h1>
        <p>{mode_title} | Block: {group_row["block"]} | View:{view_str} | Launch Clock: {group_row["launch_clock"]} | Capture Clock: {group_row["capture_clock"]}</p>
    </header>
    <section>
{control_html}
{page_nav_html}        <div class="table-container level3-table-wrap">
            <table class="level3-table">
                <thead><tr>{header_html}</tr></thead>
                <tbody>{rows_html}</tbody>
            </table>
        </div>
{page_nav_html}
    </section>
{inline_script}
</body>
</html>"""
            with open(os.path.join(output_dir, page_file_name(page_idx)), "w", encoding="utf-8") as f:
                f.write(html)

    @staticmethod
    def _parse_target_list(raw_value):
        if not raw_value:
            return []
        if isinstance(raw_value, list):
            return raw_value
        if isinstance(raw_value, str):
            try:
                parsed = json.loads(raw_value)
            except json.JSONDecodeError:
                return []
            return parsed if isinstance(parsed, list) else []
        return []

    @staticmethod
    def _target_text(target):
        if isinstance(target, str):
            return target.strip()
        if isinstance(target, dict):
            for key in ("point", "text", "name", "value"):
                value = str(target.get(key, "")).strip()
                if value:
                    return value
        return ""

    def _resolve_latest_common_point(self, cursor, timing_row):
        if timing_row is None:
            return ""

        try:
            timing_path_id = int(timing_row["timing_path_id"])
        except Exception:
            timing_path_id = None

        try:
            raw_targets = timing_row["latest_common_point_target"]
        except Exception:
            raw_targets = None

        for target in self._parse_target_list(raw_targets):
            target_text = self._target_text(target)
            if target_text:
                return target_text

            if not isinstance(target, dict) or timing_path_id is None:
                continue
            try:
                line_idx = int(target.get("line_idx"))
            except (TypeError, ValueError):
                continue

            detail_columns = {row[1] for row in cursor.execute("PRAGMA table_info(timing_path_detail)")}
            point_expr = "sp.value" if "point_id" in detail_columns else "d.point"
            point_join = "LEFT JOIN string_pool sp ON d.point_id = sp.id" if "point_id" in detail_columns else ""
            cursor.execute(
                f"""
                SELECT {point_expr} AS point
                  FROM timing_path_detail d
                  {point_join}
                 WHERE timing_path_id = ?
                   AND line_idx = ?
                   AND TRIM(COALESCE({point_expr}, '')) != ''
                 ORDER BY CASE data_type
                          WHEN 'arrival' THEN 0
                          WHEN 'data_path' THEN 1
                          WHEN 'required' THEN 2
                          ELSE 3
                          END
                 LIMIT 1
                """,
                (timing_path_id, line_idx),
            )
            row = cursor.fetchone()
            if row and str(row["point"]).strip():
                return str(row["point"]).strip()

        return ""

    def _gen_level4_detail_html(self, version_name, group_row, path, view_str, mode, raw_timing_path, timing_row=None, last_common_point=""):
        gid_str = group_row["gid_str"]
        pid_val = path["pid"]
        mode_title = "Setup" if mode == "setup" else "Hold"

        def _path_value(key, default=None):
            try:
                return path[key]
            except Exception:
                return default

        critical_context = {
            "version_name": version_name,
            "block": group_row.get("block", ""),
            "view": view_str,
            "mode": mode,
            "gid": gid_str,
            "pid": pid_val,
            "start_point_pin": _path_value("start_point_pin", ""),
            "end_point_pin": _path_value("end_point_pin", ""),
            "last_common_point": last_common_point,
            "slack": _path_value("slack", None),
            "slack_no_derate": _path_value("slack_no_derate", None),
        }
        finder = self._get_critical_path_finder()
        display_text = finder.build_display_text(raw_timing_path)
        setup_at_same_cycle_flag = False
        setup_at_same_cycle_target = []
        hold_at_diff_cycle_flag = False
        hold_at_diff_cycle_target = []
        different_clock_source_flag = False
        different_clock_source_target = []
        latest_common_point_flag = False
        latest_common_point_target = []
        cell_delay_flag = False
        cell_delay_target = []
        transition_delay_flag = False
        transition_delay_target = []
        large_fanout_flag = False
        large_fanout_target = []
        large_cap_flag = False
        large_cap_target = []
        large_uncertainty_flag = False
        large_uncertainty_target = []
        IO_delay_flag = False
        IO_delay_target = []
        wrong_rc_annotated_type_flag = False
        wrong_rc_annotated_type_target = []
        delta_trans_flag = False
        delta_trans_target = []
        delta_delay_flag = False
        delta_delay_target = []
        large_library_setup_value_flag = False
        large_library_setup_value_target = []
        large_library_hold_value_flag = False
        large_library_hold_value_target = []
        clock_network_ideal_flag = False
        clock_network_ideal_target = []
        helf_cycle_path_flag = False
        helf_cycle_path_target = []
        if timing_row is not None:
            try:
                setup_at_same_cycle_flag = bool(int(timing_row["setup_at_same_cycle_flag"] or 0))
            except Exception:
                setup_at_same_cycle_flag = bool(timing_row["setup_at_same_cycle_flag"])

            try:
                setup_at_same_cycle_target_raw = timing_row["setup_at_same_cycle_target"]
            except Exception:
                setup_at_same_cycle_target_raw = None
            if setup_at_same_cycle_target_raw:
                try:
                    parsed = json.loads(setup_at_same_cycle_target_raw)
                    if isinstance(parsed, list):
                        setup_at_same_cycle_target = parsed
                except json.JSONDecodeError:
                    setup_at_same_cycle_target = []

            try:
                hold_at_diff_cycle_flag = bool(int(timing_row["hold_at_diff_cycle_flag"] or 0))
            except Exception:
                hold_at_diff_cycle_flag = bool(timing_row["hold_at_diff_cycle_flag"])

            try:
                hold_at_diff_cycle_target_raw = timing_row["hold_at_diff_cycle_target"]
            except Exception:
                hold_at_diff_cycle_target_raw = None
            if hold_at_diff_cycle_target_raw:
                try:
                    parsed = json.loads(hold_at_diff_cycle_target_raw)
                    if isinstance(parsed, list):
                        hold_at_diff_cycle_target = parsed
                except json.JSONDecodeError:
                    hold_at_diff_cycle_target = []

            try:
                different_clock_source_flag = bool(
                    int(timing_row["different_clock_source_flag"] or 0)
                )
            except Exception:
                different_clock_source_flag = bool(
                    timing_row["different_clock_source_flag"]
                )

            try:
                different_clock_source_target_raw = timing_row[
                    "different_clock_source_target"
                ]
            except Exception:
                different_clock_source_target_raw = None
            if different_clock_source_target_raw:
                try:
                    parsed = json.loads(different_clock_source_target_raw)
                    if isinstance(parsed, list):
                        different_clock_source_target = parsed
                except json.JSONDecodeError:
                    different_clock_source_target = []

            try:
                latest_common_point_flag = bool(
                    int(timing_row["latest_common_point_flag"] or 0)
                )
            except Exception:
                latest_common_point_flag = bool(
                    timing_row["latest_common_point_flag"]
                )

            try:
                latest_common_point_target_raw = timing_row["latest_common_point_target"]
            except Exception:
                latest_common_point_target_raw = None
            if latest_common_point_target_raw:
                try:
                    parsed = json.loads(latest_common_point_target_raw)
                    if isinstance(parsed, list):
                        latest_common_point_target = parsed
                except json.JSONDecodeError:
                    latest_common_point_target = []

            try:
                cell_delay_flag = bool(int(timing_row["cell_delay_flag"] or 0))
            except Exception:
                cell_delay_flag = bool(timing_row["cell_delay_flag"])

            try:
                cell_delay_target_raw = timing_row["cell_delay_target"]
            except Exception:
                cell_delay_target_raw = None
            if cell_delay_target_raw:
                try:
                    parsed = json.loads(cell_delay_target_raw)
                    if isinstance(parsed, list):
                        cell_delay_target = parsed
                except json.JSONDecodeError:
                    cell_delay_target = []

            try:
                transition_delay_flag = bool(
                    int(timing_row["transition_delay_flag"] or 0)
                )
            except Exception:
                transition_delay_flag = bool(timing_row["transition_delay_flag"])

            try:
                transition_delay_target_raw = timing_row["transition_delay_target"]
            except Exception:
                transition_delay_target_raw = None
            if transition_delay_target_raw:
                try:
                    parsed = json.loads(transition_delay_target_raw)
                    if isinstance(parsed, list):
                        transition_delay_target = parsed
                except json.JSONDecodeError:
                    transition_delay_target = []

            try:
                large_fanout_flag = bool(
                    int(timing_row["large_fanout_flag"] or 0)
                )
            except Exception:
                large_fanout_flag = bool(timing_row["large_fanout_flag"])

            try:
                large_fanout_target_raw = timing_row["large_fanout_target"]
            except Exception:
                large_fanout_target_raw = None
            if large_fanout_target_raw:
                try:
                    parsed = json.loads(large_fanout_target_raw)
                    if isinstance(parsed, list):
                        large_fanout_target = parsed
                except json.JSONDecodeError:
                    large_fanout_target = []

            try:
                large_cap_flag = bool(
                    int(timing_row["large_cap_flag"] or 0)
                )
            except Exception:
                large_cap_flag = bool(timing_row["large_cap_flag"])

            try:
                large_cap_target_raw = timing_row["large_cap_target"]
            except Exception:
                large_cap_target_raw = None
            if large_cap_target_raw:
                try:
                    parsed = json.loads(large_cap_target_raw)
                    if isinstance(parsed, list):
                        large_cap_target = parsed
                except json.JSONDecodeError:
                    large_cap_target = []

            try:
                large_uncertainty_flag = bool(
                    int(timing_row["large_uncertainty_flag"] or 0)
                )
            except Exception:
                large_uncertainty_flag = bool(timing_row["large_uncertainty_flag"])

            try:
                large_uncertainty_target_raw = timing_row["large_uncertainty_target"]
            except Exception:
                large_uncertainty_target_raw = None
            if large_uncertainty_target_raw:
                try:
                    parsed = json.loads(large_uncertainty_target_raw)
                    if isinstance(parsed, list):
                        large_uncertainty_target = parsed
                except json.JSONDecodeError:
                    large_uncertainty_target = []

            try:
                IO_delay_flag = bool(int(timing_row["IO_delay_flag"] or 0))
            except Exception:
                IO_delay_flag = bool(timing_row["IO_delay_flag"])

            try:
                IO_delay_target_raw = timing_row["IO_delay_target"]
            except Exception:
                IO_delay_target_raw = None
            if IO_delay_target_raw:
                try:
                    parsed = json.loads(IO_delay_target_raw)
                    if isinstance(parsed, list):
                        IO_delay_target = parsed
                except json.JSONDecodeError:
                    IO_delay_target = []

            try:
                wrong_rc_annotated_type_flag = bool(
                    int(timing_row["wrong_rc_annotated_type_flag"] or 0)
                )
            except Exception:
                wrong_rc_annotated_type_flag = bool(
                    timing_row["wrong_rc_annotated_type_flag"]
                )

            try:
                wrong_rc_annotated_type_target_raw = timing_row[
                    "wrong_rc_annotated_type_target"
                ]
            except Exception:
                wrong_rc_annotated_type_target_raw = None
            if wrong_rc_annotated_type_target_raw:
                try:
                    parsed = json.loads(wrong_rc_annotated_type_target_raw)
                    if isinstance(parsed, list):
                        wrong_rc_annotated_type_target = parsed
                except json.JSONDecodeError:
                    wrong_rc_annotated_type_target = []

            try:
                delta_trans_flag = bool(int(timing_row["delta_trans_flag"] or 0))
            except Exception:
                delta_trans_flag = bool(timing_row["delta_trans_flag"])

            try:
                delta_trans_target_raw = timing_row["delta_trans_target"]
            except Exception:
                delta_trans_target_raw = None
            if delta_trans_target_raw:
                try:
                    parsed = json.loads(delta_trans_target_raw)
                    if isinstance(parsed, list):
                        delta_trans_target = parsed
                except json.JSONDecodeError:
                    delta_trans_target = []

            try:
                delta_delay_flag = bool(int(timing_row["delta_delay_flag"] or 0))
            except Exception:
                delta_delay_flag = bool(timing_row["delta_delay_flag"])

            try:
                delta_delay_target_raw = timing_row["delta_delay_target"]
            except Exception:
                delta_delay_target_raw = None
            if delta_delay_target_raw:
                try:
                    parsed = json.loads(delta_delay_target_raw)
                    if isinstance(parsed, list):
                        delta_delay_target = parsed
                except json.JSONDecodeError:
                    delta_delay_target = []

            try:
                large_library_setup_value_flag = bool(
                    int(timing_row["large_library_setup_value_flag"] or 0)
                )
            except Exception:
                large_library_setup_value_flag = bool(
                    timing_row["large_library_setup_value_flag"]
                )

            try:
                large_library_setup_value_target_raw = timing_row[
                    "large_library_setup_value_target"
                ]
            except Exception:
                large_library_setup_value_target_raw = None
            if large_library_setup_value_target_raw:
                try:
                    parsed = json.loads(large_library_setup_value_target_raw)
                    if isinstance(parsed, list):
                        large_library_setup_value_target = parsed
                except json.JSONDecodeError:
                    large_library_setup_value_target = []

            try:
                large_library_hold_value_flag = bool(
                    int(timing_row["large_library_hold_value_flag"] or 0)
                )
            except Exception:
                large_library_hold_value_flag = bool(
                    timing_row["large_library_hold_value_flag"]
                )

            try:
                large_library_hold_value_target_raw = timing_row[
                    "large_library_hold_value_target"
                ]
            except Exception:
                large_library_hold_value_target_raw = None
            if large_library_hold_value_target_raw:
                try:
                    parsed = json.loads(large_library_hold_value_target_raw)
                    if isinstance(parsed, list):
                        large_library_hold_value_target = parsed
                except json.JSONDecodeError:
                    large_library_hold_value_target = []

            try:
                clock_network_ideal_flag = bool(
                    int(timing_row["clock_network_ideal_flag"] or 0)
                )
            except Exception:
                clock_network_ideal_flag = bool(
                    timing_row["clock_network_ideal_flag"]
                )

            try:
                clock_network_ideal_target_raw = timing_row[
                    "clock_network_ideal_target"
                ]
            except Exception:
                clock_network_ideal_target_raw = None
            if clock_network_ideal_target_raw:
                try:
                    parsed = json.loads(clock_network_ideal_target_raw)
                    if isinstance(parsed, list):
                        clock_network_ideal_target = parsed
                except json.JSONDecodeError:
                    clock_network_ideal_target = []

            try:
                helf_cycle_path_flag = bool(
                    int(timing_row["helf_cycle_path_flag"] or 0)
                )
            except Exception:
                helf_cycle_path_flag = bool(
                    timing_row["helf_cycle_path_flag"]
                )

            try:
                helf_cycle_path_target_raw = timing_row[
                    "helf_cycle_path_target"
                ]
            except Exception:
                helf_cycle_path_target_raw = None
            if helf_cycle_path_target_raw:
                try:
                    parsed = json.loads(helf_cycle_path_target_raw)
                    if isinstance(parsed, list):
                        helf_cycle_path_target = parsed
                except json.JSONDecodeError:
                    helf_cycle_path_target = []

        critical_result = {
            "mode": mode,
            "source": "db",
            "setup_at_same_cycle_flag": setup_at_same_cycle_flag,
            "hold_at_different_cycle_flag": hold_at_diff_cycle_flag,
            "different_clock_source_flag": different_clock_source_flag,
            "latest_common_point_flag": latest_common_point_flag,
            "cell_delay_flag": cell_delay_flag,
            "transition_delay_flag": transition_delay_flag,
            "large_fanout_flag": large_fanout_flag,
            "large_cap_flag": large_cap_flag,
            "large_uncertainty_flag": large_uncertainty_flag,
            "IO_delay_flag": IO_delay_flag,
            "wrong_rc_annotated_type_flag": wrong_rc_annotated_type_flag,
            "delta_trans_flag": delta_trans_flag,
            "delta_delay_flag": delta_delay_flag,
            "large_library_setup_value_flag": large_library_setup_value_flag,
            "large_library_hold_value_flag": large_library_hold_value_flag,
            "clock_network_ideal_flag": clock_network_ideal_flag,
            "helf_cycle_path_flag": helf_cycle_path_flag,
            "actions": [],
        }
        if setup_at_same_cycle_flag:
            critical_result["actions"].append(
                {
                    "id": "setup_at_same_cycle",
                    "type": "toggle_highlight_lines",
                    "targets": setup_at_same_cycle_target,
                    "style": "cyan",
                    "label": "setup_at_same_cycle",
                }
            )
        if hold_at_diff_cycle_flag:
            critical_result["actions"].append(
                {
                    "id": "hold_at_different_cycle",
                    "type": "toggle_highlight_lines",
                    "targets": hold_at_diff_cycle_target,
                    "style": "amber",
                    "label": "hold_at_different_cycle",
                }
            )
        if different_clock_source_flag:
            critical_result["actions"].append(
                {
                    "id": "different_clock_source",
                    "type": "toggle_highlight_lines",
                    "targets": different_clock_source_target,
                    "style": "rose",
                    "label": "different_clock_source",
                }
            )
        if latest_common_point_flag:
            critical_result["actions"].append(
                {
                    "id": "latest_common_point",
                    "type": "toggle_highlight_lines",
                    "targets": latest_common_point_target,
                    "style": "violet",
                    "label": "latest_common_point",
                }
            )
        if cell_delay_flag:
            critical_result["actions"].append(
                {
                    "id": "cell_delay",
                    "type": "toggle_highlight_lines",
                    "targets": cell_delay_target,
                    "style": "emerald",
                    "label": "cell_delay",
                }
            )
        if transition_delay_flag:
            critical_result["actions"].append(
                {
                    "id": "transition_delay",
                    "type": "toggle_highlight_lines",
                    "targets": transition_delay_target,
                    "style": "indigo",
                    "label": "transition_delay",
                }
            )
        if large_fanout_flag:
            critical_result["actions"].append(
                {
                    "id": "large_fanout",
                    "type": "toggle_highlight_lines",
                    "targets": large_fanout_target,
                    "style": "magenta",
                    "label": "large_fanout",
                }
            )
        if large_cap_flag:
            critical_result["actions"].append(
                {
                    "id": "large_cap",
                    "type": "toggle_highlight_lines",
                    "targets": large_cap_target,
                    "style": "olive",
                    "label": "large_cap",
                }
            )
        if large_uncertainty_flag:
            critical_result["actions"].append(
                {
                    "id": "large_uncertainty",
                    "type": "toggle_highlight_lines",
                    "targets": large_uncertainty_target,
                    "style": "crimson",
                    "label": "large_uncertainty",
                }
            )
        if IO_delay_flag:
            critical_result["actions"].append(
                {
                    "id": "IO_delay",
                    "type": "toggle_highlight_lines",
                    "targets": IO_delay_target,
                    "style": "azure",
                    "label": "IO_delay",
                }
            )
        if wrong_rc_annotated_type_flag:
            critical_result["actions"].append(
                {
                    "id": "wrong_rc_annotated_type",
                    "type": "toggle_highlight_lines",
                    "targets": wrong_rc_annotated_type_target,
                    "style": "yellow",
                    "label": "wrong_rc_annotated_type",
                }
            )
        if delta_trans_flag:
            critical_result["actions"].append(
                {
                    "id": "delta_trans",
                    "type": "toggle_highlight_lines",
                    "targets": delta_trans_target,
                    "style": "fuchsia",
                    "label": "delta_trans",
                }
            )
        if delta_delay_flag:
            critical_result["actions"].append(
                {
                    "id": "delta_delay",
                    "type": "toggle_highlight_lines",
                    "targets": delta_delay_target,
                    "style": "lime",
                    "label": "delta_delay",
                }
            )
        if large_library_setup_value_flag:
            critical_result["actions"].append(
                {
                    "id": "large_library_setup_value",
                    "type": "toggle_highlight_lines",
                    "targets": large_library_setup_value_target,
                    "style": "copper",
                    "label": "large_library_setup_value",
                }
            )
        if large_library_hold_value_flag:
            critical_result["actions"].append(
                {
                    "id": "large_library_hold_value",
                    "type": "toggle_highlight_lines",
                    "targets": large_library_hold_value_target,
                    "style": "teal",
                    "label": "large_library_hold_value",
                }
            )
        if clock_network_ideal_target:
            critical_result["actions"].append(
                {
                    "id": "clock_network_ideal",
                    "type": "toggle_highlight_lines",
                    "targets": clock_network_ideal_target,
                    "style": "gold",
                    "label": "clock_network_ideal"
                    if clock_network_ideal_flag
                    else "clock_network_propagated",
                }
            )
        if helf_cycle_path_flag:
            critical_result["actions"].append(
                {
                    "id": "helf_cycle_path",
                    "type": "toggle_highlight_lines",
                    "targets": helf_cycle_path_target,
                    "style": "brown",
                    "label": "helf_cycle_path",
                }
            )
        action_tags = []
        for action in critical_result.get("actions", []):
            if not isinstance(action, dict):
                continue
            action_id = str(action.get("id", "")).strip()
            if not action_id:
                continue
            action_label = str(action.get("label") or action_id).strip()
            action_style = str(action.get("style") or "slate").strip().lower()
            if not re.match(r"^[a-z0-9_-]+$", action_style):
                action_style = "slate"
            action_tags.append(
                f'<button type="button" class="critical-tag critical-tag-{html_lib.escape(action_style, quote=True)}" data-critical-action="{html_lib.escape(action_id, quote=True)}" data-critical-style="{html_lib.escape(action_style, quote=True)}">{html_lib.escape(action_label)}</button>'
            )
        tags_html = "\n            ".join(action_tags) if action_tags else '<span class="critical-empty">No active critical flags.</span>'
        critical_context_json = json.dumps(critical_context, ensure_ascii=False).replace("</", "<\\/")
        critical_result_json = json.dumps(critical_result, ensure_ascii=False).replace("</", "<\\/")
        path_checker_url = (
            "pathchecker://open"
            f"?startpoint={quote(str(critical_context.get('start_point_pin', '')))}"
            f"&endpoint={quote(str(critical_context.get('end_point_pin', '')))}"
            f"&lastcommonpoint={quote(str(critical_context.get('last_common_point', '')))}"
        )
        path_checker_icon_html = f"""
            <a class="path-checker-mainui-link" href="{html_lib.escape(path_checker_url, quote=True)}" title="Open Main UI">
                <svg class="path-checker-mainui-icon" viewBox="0 0 48 48" role="img" aria-label="Open Main UI">
                    <rect x="3" y="3" width="42" height="42" rx="5" fill="#1e293b" stroke="#64748b" stroke-width="2"/>
                    <rect x="10" y="26" width="7" height="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
                    <rect x="20" y="12" width="7" height="26" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
                    <rect x="30" y="20" width="7" height="18" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
                    <rect x="8" y="38" width="32" height="5" fill="#10b981"/>
                </svg>
            </a>
        """
        
        output_dir = os.path.join(
            self.output_dir, "python_proc", "reports", version_name, "level4_PID", mode, view_str
        )
        os.makedirs(output_dir, exist_ok=True)
        
        escaped_raw = html_lib.escape(display_text)

        nav = f"""    <nav class="breadcrumb">
        <a href="../../../../../index.html">Home</a>
        <a href="../../../level2.html">{version_name} (Level2)</a>
        <a href="../../../level3_GID/{mode}/{view_str}/{gid_str}.html">GID {gid_str} (Level3)</a>
        <span>PID {pid_val} (Detail)(Level4)</span>
    </nav>"""

        inline_style = """
    <style>
        .path-meta {
            display: flex;
            align-items: center;
            gap: 0.85rem;
            flex-wrap: wrap;
        }
        .path-checker-mainui-link {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 44px;
            height: 44px;
            background: rgba(15, 23, 42, 0.8);
            text-decoration: none;
        }
        .path-checker-mainui-link:hover {
            filter: brightness(1.15);
        }
        .path-checker-mainui-icon {
            width: 34px;
            height: 34px;
        }
        .critical-path-panel {
            margin-bottom: 1rem;
        }
        .critical-tag-list {
            display: flex;
            gap: 0.5rem;
            flex-wrap: wrap;
            align-items: center;
        }
        .critical-tag {
            border: 1px solid var(--tag-border, #64748b);
            background: var(--tag-bg, #1e293b);
            color: var(--tag-text, #f8fafc);
            border-radius: 0.375rem;
            padding: 0.42rem 1.1rem;
            cursor: pointer;
            font-size: 0.95rem;
            line-height: 1.2;
            min-height: 2.2rem;
            white-space: nowrap;
            transition: all 0.15s ease;
            opacity: 0.76;
        }
        .critical-tag:hover {
            filter: brightness(1.08);
        }
        .critical-tag.active {
            border-color: var(--tag-active-border, var(--tag-border, #94a3b8));
            color: var(--tag-active-text, #ffffff);
            background: var(--tag-active-bg, var(--tag-bg, #273449));
            box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.25);
            opacity: 1;
        }
        .critical-tag-cyan {
            --tag-border: #06b6d4;
            --tag-bg: #032b3a;
            --tag-text: #cffafe;
            --tag-active-border: #22d3ee;
            --tag-active-bg: #0c4a6e;
            --tag-active-text: #ecfeff;
        }
        .critical-tag-amber {
            --tag-border: #f59e0b;
            --tag-bg: #3b2403;
            --tag-text: #fffbeb;
            --tag-active-border: #fbbf24;
            --tag-active-bg: #92400e;
            --tag-active-text: #ffffff;
        }
        .critical-tag-rose {
            --tag-border: #f43f5e;
            --tag-bg: #3f0a24;
            --tag-text: #ffe4e6;
            --tag-active-border: #fb7185;
            --tag-active-bg: #9f1239;
            --tag-active-text: #fff1f2;
        }
        .critical-tag-violet {
            --tag-border: #8b5cf6;
            --tag-bg: #2e1065;
            --tag-text: #f3e8ff;
            --tag-active-border: #a78bfa;
            --tag-active-bg: #5b21b6;
            --tag-active-text: #faf5ff;
        }
        .critical-tag-emerald {
            --tag-border: #10b981;
            --tag-bg: #022c22;
            --tag-text: #d1fae5;
            --tag-active-border: #34d399;
            --tag-active-bg: #047857;
            --tag-active-text: #ecfdf5;
        }
        .critical-tag-indigo {
            --tag-border: #6366f1;
            --tag-bg: #1e1b4b;
            --tag-text: #e0e7ff;
            --tag-active-border: #818cf8;
            --tag-active-bg: #4338ca;
            --tag-active-text: #eef2ff;
        }
        .critical-tag-magenta {
            --tag-border: #ec4899;
            --tag-bg: #4a044e;
            --tag-text: #fce7f3;
            --tag-active-border: #f472b6;
            --tag-active-bg: #be185d;
            --tag-active-text: #fff1f2;
        }
        .critical-tag-olive {
            --tag-border: #65a30d;
            --tag-bg: #1f2f06;
            --tag-text: #f7fee7;
            --tag-active-border: #84cc16;
            --tag-active-bg: #4d7c0f;
            --tag-active-text: #fefce8;
        }
        .critical-tag-crimson {
            --tag-border: #ef4444;
            --tag-bg: #450a0a;
            --tag-text: #fee2e2;
            --tag-active-border: #f87171;
            --tag-active-bg: #b91c1c;
            --tag-active-text: #fef2f2;
        }
        .critical-tag-azure {
            --tag-border: #3b82f6;
            --tag-bg: #0b1736;
            --tag-text: #dbeafe;
            --tag-active-border: #60a5fa;
            --tag-active-bg: #1d4ed8;
            --tag-active-text: #eff6ff;
        }
        .critical-tag-yellow {
            --tag-border: #f59e0b;
            --tag-bg: #3b2a05;
            --tag-text: #fef3c7;
            --tag-active-border: #facc15;
            --tag-active-bg: #a16207;
            --tag-active-text: #fffbeb;
        }
        .critical-tag-fuchsia {
            --tag-border: #d946ef;
            --tag-bg: #4a044e;
            --tag-text: #fae8ff;
            --tag-active-border: #e879f9;
            --tag-active-bg: #a21caf;
            --tag-active-text: #fdf4ff;
        }
        .critical-tag-lime {
            --tag-border: #84cc16;
            --tag-bg: #1a2e05;
            --tag-text: #ecfccb;
            --tag-active-border: #a3e635;
            --tag-active-bg: #4d7c0f;
            --tag-active-text: #f7fee7;
        }
        .critical-tag-gold {
            --tag-border: #fbbf24;
            --tag-bg: #3a2a03;
            --tag-text: #fef3c7;
            --tag-active-border: #fcd34d;
            --tag-active-bg: #a16207;
            --tag-active-text: #fffbeb;
        }
        .critical-tag-copper {
            --tag-border: #c47a3a;
            --tag-bg: #3a210d;
            --tag-text: #fde7d7;
            --tag-active-border: #dd9f67;
            --tag-active-bg: #8c4f20;
            --tag-active-text: #fff2e8;
        }
        .critical-tag-teal {
            --tag-border: #14b8a6;
            --tag-bg: #042f2e;
            --tag-text: #ccfbf1;
            --tag-active-border: #2dd4bf;
            --tag-active-bg: #0f766e;
            --tag-active-text: #f0fdfa;
        }
        .critical-tag-brown {
            --tag-border: #92400e;
            --tag-bg: #451a03;
            --tag-text: #fef3c7;
            --tag-active-border: #d97706;
            --tag-active-bg: #78350f;
            --tag-active-text: #fffbeb;
        }
        .critical-empty {
            color: #94a3b8;
            font-size: 0.95rem;
        }
        .report-line[class*="cpf-highlight-"],
        .raw-report span[class*="cpf-highlight-"] {
            border-radius: 2px;
            box-decoration-break: clone;
            -webkit-box-decoration-break: clone;
        }
        .report-line.cpf-highlight-cyan,
        .cpf-highlight-cyan {
            color: #22d3ee;
            background-color: rgba(34, 211, 238, 0.24);
            box-shadow: inset 0 0 0 1px rgba(34, 211, 238, 0.42);
        }
        .report-line.cpf-highlight-amber,
        .cpf-highlight-amber {
            color: #f59e0b;
            background-color: rgba(245, 158, 11, 0.24);
            box-shadow: inset 0 0 0 1px rgba(245, 158, 11, 0.42);
        }
        .report-line.cpf-highlight-rose,
        .cpf-highlight-rose {
            color: #fb7185;
            background-color: rgba(251, 113, 133, 0.24);
            box-shadow: inset 0 0 0 1px rgba(251, 113, 133, 0.42);
        }
        .report-line.cpf-highlight-violet,
        .cpf-highlight-violet {
            color: #a78bfa;
            background-color: rgba(167, 139, 250, 0.24);
            box-shadow: inset 0 0 0 1px rgba(167, 139, 250, 0.42);
        }
        .report-line.cpf-highlight-emerald,
        .cpf-highlight-emerald {
            color: #34d399;
            background-color: rgba(52, 211, 153, 0.24);
            box-shadow: inset 0 0 0 1px rgba(52, 211, 153, 0.42);
        }
        .report-line.cpf-highlight-indigo,
        .cpf-highlight-indigo {
            color: #818cf8;
            background-color: rgba(129, 140, 248, 0.24);
            box-shadow: inset 0 0 0 1px rgba(129, 140, 248, 0.42);
        }
        .report-line.cpf-highlight-magenta,
        .cpf-highlight-magenta {
            color: #f472b6;
            background-color: rgba(244, 114, 182, 0.24);
            box-shadow: inset 0 0 0 1px rgba(244, 114, 182, 0.42);
        }
        .report-line.cpf-highlight-olive,
        .cpf-highlight-olive {
            color: #84cc16;
            background-color: rgba(132, 204, 22, 0.24);
            box-shadow: inset 0 0 0 1px rgba(132, 204, 22, 0.42);
        }
        .report-line.cpf-highlight-crimson,
        .cpf-highlight-crimson {
            color: #f87171;
            background-color: rgba(248, 113, 113, 0.24);
            box-shadow: inset 0 0 0 1px rgba(248, 113, 113, 0.42);
        }
        .report-line.cpf-highlight-azure,
        .cpf-highlight-azure {
            color: #60a5fa;
            background-color: rgba(96, 165, 250, 0.24);
            box-shadow: inset 0 0 0 1px rgba(96, 165, 250, 0.42);
        }
        .report-line.cpf-highlight-yellow,
        .cpf-highlight-yellow {
            color: #facc15;
            background-color: rgba(250, 204, 21, 0.24);
            box-shadow: inset 0 0 0 1px rgba(250, 204, 21, 0.42);
        }
        .report-line.cpf-highlight-fuchsia,
        .cpf-highlight-fuchsia {
            color: #e879f9;
            background-color: rgba(232, 121, 249, 0.24);
            box-shadow: inset 0 0 0 1px rgba(232, 121, 249, 0.42);
        }
        .report-line.cpf-highlight-lime,
        .cpf-highlight-lime {
            color: #a3e635;
            background-color: rgba(163, 230, 53, 0.24);
            box-shadow: inset 0 0 0 1px rgba(163, 230, 53, 0.42);
        }
        .report-line.cpf-highlight-gold,
        .cpf-highlight-gold {
            color: #fcd34d;
            background-color: rgba(252, 211, 77, 0.24);
            box-shadow: inset 0 0 0 1px rgba(252, 211, 77, 0.42);
        }
        .report-line.cpf-highlight-copper,
        .cpf-highlight-copper {
            color: #dd9f67;
            background-color: rgba(221, 159, 103, 0.24);
            box-shadow: inset 0 0 0 1px rgba(221, 159, 103, 0.42);
        }
        .report-line.cpf-highlight-teal,
        .cpf-highlight-teal {
            color: #2dd4bf;
            background-color: rgba(45, 212, 191, 0.24);
            box-shadow: inset 0 0 0 1px rgba(45, 212, 191, 0.42);
        }
        .report-line.cpf-highlight-brown,
        .cpf-highlight-brown {
            color: #d97706;
            background-color: rgba(217, 119, 6, 0.24);
            box-shadow: inset 0 0 0 1px rgba(217, 119, 6, 0.42);
        }
        .report-line.cpf-highlight-slate,
        .cpf-highlight-slate {
            color: #38bdf8;
            background-color: rgba(56, 189, 248, 0.24);
            box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.42);
        }
        .raw-report {
            white-space: pre;
            overflow-x: auto;
            max-width: 100%;
            font-size: 14px;
            line-height: 1.4;
        }
    </style>
"""

        inline_script = """
    <script>
    (function () {
        const report = document.querySelector(".raw-report");
        if (!report) return;

        const maxFontPx = 14;
        const minFontPx = 10;
        const stepPx = 0.5;

        function fitReportText() {
            let current = maxFontPx;
            report.style.fontSize = current + "px";

            while (current > minFontPx && report.scrollWidth > report.clientWidth + 1) {
                current -= stepPx;
                report.style.fontSize = current.toFixed(1) + "px";
            }

            if (report.scrollWidth > report.clientWidth + 1) {
                report.style.fontSize = minFontPx + "px";
            }
        }

        const criticalContextNode = document.getElementById("critical-path-context");
        const criticalResultNode = document.getElementById("critical-path-result");
        let criticalContext = {};
        let criticalResult = {};
        try {
            criticalContext = criticalContextNode ? JSON.parse(criticalContextNode.textContent) : {};
            criticalResult = criticalResultNode ? JSON.parse(criticalResultNode.textContent) : {};
            window.__criticalPathContext = criticalContext;
            window.__criticalPathResult = criticalResult;
        } catch (err) {
            console.warn("Failed to parse critical path JSON payload", err);
        }

        const normalizedText = (report.textContent || "").replace(/\\r\\n/g, "\\n").replace(/\\r/g, "\\n");
        const reportLines = normalizedText.split("\\n");
        const originalLineTexts = reportLines.slice();
        const lineElements = [];

        report.textContent = "";
        reportLines.forEach((line, idx) => {
            const span = document.createElement("span");
            span.className = "report-line";
            span.dataset.lineIndex = String(idx);
            span.textContent = line;
            report.appendChild(span);
            lineElements.push(span);
            if (idx < reportLines.length - 1) {
                report.appendChild(document.createTextNode("\\n"));
            }
        });

        const actions = Array.isArray(criticalResult.actions) ? criticalResult.actions : [];
        const actionsById = new Map();
        actions.forEach((action) => {
            if (!action || typeof action.id !== "string") return;
            actionsById.set(action.id, action);
        });

        const tagButtons = Array.from(document.querySelectorAll(".critical-tag[data-critical-action]"));
        const highlightClassByStyle = Object.freeze({
            cyan: "cpf-highlight-cyan",
            amber: "cpf-highlight-amber",
            rose: "cpf-highlight-rose",
            violet: "cpf-highlight-violet",
            emerald: "cpf-highlight-emerald",
            indigo: "cpf-highlight-indigo",
            magenta: "cpf-highlight-magenta",
            olive: "cpf-highlight-olive",
            crimson: "cpf-highlight-crimson",
            azure: "cpf-highlight-azure",
            yellow: "cpf-highlight-yellow",
            fuchsia: "cpf-highlight-fuchsia",
            lime: "cpf-highlight-lime",
            gold: "cpf-highlight-gold",
            copper: "cpf-highlight-copper",
            teal: "cpf-highlight-teal",
            brown: "cpf-highlight-brown",
            slate: "cpf-highlight-slate",
        });
        const allHighlightClasses = Array.from(new Set(Object.values(highlightClassByStyle)));
        const activeActionIds = new Set(
            tagButtons
                .map((button) => button.dataset.criticalAction || "")
                .filter((actionId) => Boolean(actionId))
        );

        function resetHighlights() {
            lineElements.forEach((lineElement, idx) => {
                allHighlightClasses.forEach((className) => {
                    lineElement.classList.remove(className);
                });
                lineElement.textContent = originalLineTexts[idx] || "";
            });
        }

        function normalizeStyleName(styleValue) {
            if (typeof styleValue !== "string") return "slate";
            const normalized = styleValue.trim().toLowerCase();
            return Object.prototype.hasOwnProperty.call(highlightClassByStyle, normalized)
                ? normalized
                : "slate";
        }

        function getHighlightClassForAction(action) {
            const styleName = normalizeStyleName(action ? action.style : "");
            return highlightClassByStyle[styleName] || highlightClassByStyle.slate;
        }

        function normalizeActionTargets(action, highlightClass) {
            if (!action || !Array.isArray(action.targets)) return [];
            const normalized = [];
            action.targets.forEach((target) => {
                if (!target || typeof target !== "object") return;
                const lineIdx = target.line_idx;
                if (!Number.isInteger(lineIdx)) return;
                if (lineIdx < 0 || lineIdx >= lineElements.length) return;

                const startIdx = target.start_idx;
                const endIdx = target.end_idx;
                const text = originalLineTexts[lineIdx] || "";
                const hasRange =
                    Number.isInteger(startIdx) &&
                    Number.isInteger(endIdx) &&
                    startIdx >= 0 &&
                    endIdx > startIdx &&
                    endIdx <= text.length;

                normalized.push({
                    line_idx: lineIdx,
                    start_idx: hasRange ? startIdx : null,
                    end_idx: hasRange ? endIdx : null,
                    class_name: highlightClass,
                });
            });
            return normalized;
        }

        function renderRangeHighlights(lineElement, lineText, ranges) {
            if (!lineElement) return;
            if (!ranges || !ranges.length) {
                lineElement.textContent = lineText;
                return;
            }

            const sorted = ranges
                .filter((r) => r && Number.isInteger(r.start_idx) && Number.isInteger(r.end_idx))
                .sort((a, b) => a.start_idx - b.start_idx);
            if (!sorted.length) {
                lineElement.textContent = lineText;
                return;
            }

            const fragment = document.createDocumentFragment();
            let cursor = 0;
            sorted.forEach((range) => {
                const start = Math.max(cursor, range.start_idx);
                const end = Math.max(start, range.end_idx);
                if (start > cursor) {
                    fragment.appendChild(document.createTextNode(lineText.slice(cursor, start)));
                }
                if (end > start) {
                    const mark = document.createElement("span");
                    mark.className = range.class_name || highlightClassByStyle.slate;
                    mark.textContent = lineText.slice(start, end);
                    fragment.appendChild(mark);
                }
                cursor = Math.max(cursor, end);
            });
            if (cursor < lineText.length) {
                fragment.appendChild(document.createTextNode(lineText.slice(cursor)));
            }

            lineElement.textContent = "";
            lineElement.appendChild(fragment);
        }

        function applyActiveActions() {
            resetHighlights();
            const rangesByLine = new Map();
            const fullLineClassByLine = new Map();

            activeActionIds.forEach((actionId) => {
                const action = actionsById.get(actionId);
                if (!action) return;
                const highlightClass = getHighlightClassForAction(action);
                const normalizedTargets = normalizeActionTargets(action, highlightClass);

                normalizedTargets.forEach((target) => {
                    const idx = target.line_idx;
                    const targetLine = lineElements[idx];
                    if (!targetLine) return;
                    if (Number.isInteger(target.start_idx) && Number.isInteger(target.end_idx)) {
                        if (!rangesByLine.has(idx)) {
                            rangesByLine.set(idx, []);
                        }
                        rangesByLine.get(idx).push(target);
                        return;
                    }
                    if (!fullLineClassByLine.has(idx)) {
                        fullLineClassByLine.set(idx, target.class_name || highlightClassByStyle.slate);
                    }
                });
            });

            fullLineClassByLine.forEach((className, idx) => {
                const targetLine = lineElements[idx];
                if (!targetLine) return;
                targetLine.classList.add(className);
            });

            rangesByLine.forEach((ranges, idx) => {
                const targetLine = lineElements[idx];
                const lineText = originalLineTexts[idx] || "";
                renderRangeHighlights(targetLine, lineText, ranges);
            });
        }

        function refreshTagActiveState() {
            tagButtons.forEach((button) => {
                const actionId = button.dataset.criticalAction || "";
                if (actionId && activeActionIds.has(actionId)) {
                    button.classList.add("active");
                } else {
                    button.classList.remove("active");
                }
            });
        }

        tagButtons.forEach((button) => {
            button.addEventListener("click", () => {
                const actionId = button.dataset.criticalAction || "";
                if (!actionId) return;

                if (activeActionIds.has(actionId)) {
                    activeActionIds.delete(actionId);
                } else {
                    activeActionIds.add(actionId);
                }
                applyActiveActions();
                refreshTagActiveState();
            });
        });

        applyActiveActions();
        refreshTagActiveState();
        window.addEventListener("resize", fitReportText);
        fitReportText();
    })();
    </script>
"""

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Path Detail - LEVEL 4</title>
    <link rel="stylesheet" href="../../../../../style.css">
{inline_style}
</head>
<body>
	{nav}
	    <header>
	        <h1>Timing Path Detail</h1>
	        <p class="path-meta"><span>{mode_title} | Block: {group_row["block"]} | View: {view_str} | GID: {gid_str} | PID: {pid_val}</span>{path_checker_icon_html}</p>
	    </header>
    <section class="critical-path-panel">
        <h2>Critical Path Finder</h2>
        <div class="critical-tag-list">
            {tags_html}
        </div>
    </section>
    <script id="critical-path-context" type="application/json">{critical_context_json}</script>
    <script id="critical-path-result" type="application/json">{critical_result_json}</script>
    <section><div class="raw-report">{escaped_raw}</div></section>
{inline_script}
</body>
</html>"""
        with open(os.path.join(output_dir, f"{gid_str}_{pid_val}.html"), "w", encoding="utf-8") as f:
            f.write(html)
