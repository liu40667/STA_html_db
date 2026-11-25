import os
import shutil

class GenLevel1Mixin:
    def gen_level1_html(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("SELECT version_id, version_name FROM basic_info ORDER BY version_name DESC")
            versions = cursor.fetchall()

            for version in versions:
                version_id = version['version_id']
                version_name = version['version_name']

                cursor.execute(
                    """
                    SELECT block_key
                    FROM block_mapping
                    WHERE version_id = ?
                      AND LOWER(block_key) NOT IN ('all', 'top')
                    ORDER BY block_key
                    """,
                    (version_id,),
                )
                dynamic_block_columns = [
                    (row['block_key'].upper(), row['block_key'].lower())
                    for row in cursor.fetchall()
                ]

                table_headers = ["Block", "ALL"]
                table_headers.extend([display_name for display_name, _ in dynamic_block_columns])
                table_headers.append("TOP")
                header_html = "".join([f"                        <th>{h}</th>\n" for h in table_headers])

                cursor.execute("""
                    SELECT v.view_name, b.block_key, 
                           l.setup_wns, l.hold_wns, 
                           l.setup_tns, l.hold_tns, 
                           l.setup_cnt, l.hold_cnt
                    FROM level1_summary l
                    JOIN view_info v ON l.view_id = v.view_id
                    JOIN block_mapping b ON l.block_id = b.block_id
                    WHERE l.version_id = ?
                """, (version_id,))
                
                rows = cursor.fetchall()
                
                # Reconstruct view-block tree
                per_version_view_dict = {} # view_name -> { block_key -> row }
                block_summary = {} # block_key -> aggregated stats
                
                for r in rows:
                    v_name = r['view_name']
                    b_key = r['block_key'].lower()
                    
                    if v_name not in per_version_view_dict:
                        per_version_view_dict[v_name] = {}
                    per_version_view_dict[v_name][b_key] = dict(r)
                    
                    if b_key not in block_summary:
                        block_summary[b_key] = {
                            "setup_wns": r['setup_wns'],
                            "hold_wns": r['hold_wns'],
                            "setup_tns": r['setup_tns'],
                            "hold_tns": r['hold_tns'],
                            "setup_cnt": r['setup_cnt'],
                            "hold_cnt": r['hold_cnt'],
                        }
                    else:
                        block_summary[b_key]["setup_wns"] = min(block_summary[b_key]["setup_wns"], r['setup_wns'])
                        block_summary[b_key]["hold_wns"] = min(block_summary[b_key]["hold_wns"], r['hold_wns'])
                        block_summary[b_key]["setup_tns"] += r['setup_tns']
                        block_summary[b_key]["hold_tns"] += r['hold_tns']
                        block_summary[b_key]["setup_cnt"] += r['setup_cnt']
                        block_summary[b_key]["hold_cnt"] += r['hold_cnt']

                zero_item = {
                    "setup_wns": 0.0,
                    "hold_wns": 0.0,
                    "setup_tns": 0.0,
                    "hold_tns": 0.0,
                    "setup_cnt": 0,
                    "hold_cnt": 0,
                }

                def get_metric_item(block_key):
                    return block_summary.get(block_key.lower(), zero_item)

                if block_summary:
                    all_item = {
                        "setup_wns": min([v["setup_wns"] for v in block_summary.values()]),
                        "hold_wns": min([v["hold_wns"] for v in block_summary.values()]),
                        "setup_tns": sum([v["setup_tns"] for v in block_summary.values()]),
                        "hold_tns": sum([v["hold_tns"] for v in block_summary.values()]),
                        "setup_cnt": sum([v["setup_cnt"] for v in block_summary.values()]),
                        "hold_cnt": sum([v["hold_cnt"] for v in block_summary.values()]),
                    }
                else:
                    all_item = dict(zero_item)

                top_item = get_metric_item("top")

                def row_to_html(row_cells):
                    return (
                        "                    <tr>\n"
                        + "                        "
                        + "\n                        ".join(row_cells)
                        + "\n                    </tr>"
                    )

                def build_expandable_cell(main_val, metric_type, block_key, mode):
                    main_formatted = self._format_single_metric_cell(main_val, metric_type)
                    main_val_html = f'<div onclick="toggleViewDetails(this)" style="cursor: pointer; text-decoration: none;" onmouseover="this.style.textDecoration=\'underline\'" onmouseout="this.style.textDecoration=\'none\'" title="Click to expand/collapse views">{main_formatted}</div>'
                    
                    sorted_views = sorted(per_version_view_dict.keys(), key=self._view_sort_key)
                    view_rows = []
                    for v_name in sorted_views:
                        v_row = per_version_view_dict[v_name].get(block_key.lower())
                        if v_row:
                            v_val = v_row[f"{mode}_{metric_type}"]
                        else:
                            # For 'all' block, aggregate across all blocks in this view
                            if block_key.lower() == 'all':
                                blocks_in_view = per_version_view_dict[v_name].values()
                                if not blocks_in_view:
                                    v_val = 0.0 if metric_type != 'cnt' else 0
                                elif metric_type == 'wns':
                                    v_val = min(r[f"{mode}_{metric_type}"] for r in blocks_in_view)
                                else:
                                    v_val = sum(r[f"{mode}_{metric_type}"] for r in blocks_in_view)
                            else:
                                v_val = 0.0 if metric_type != 'cnt' else 0
                        
                        v_str = self._format_view_id(v_name)
                        v_formatted = self._format_single_metric_cell(v_val, metric_type)
                        v_href = f"../level2_groups/{block_key.lower()}/{mode}/{v_str}/level2_groups.html"
                        
                        view_row_html = f'<div style="margin-top: 2px;"><a href="{v_href}" style="text-decoration: none; display: inline-block; width: 100%;" onmouseover="this.style.textDecoration=\'underline\'" onmouseout="this.style.textDecoration=\'none\'">{v_str}: {v_formatted}</a></div>'
                        view_rows.append(view_row_html)
                    
                    details_html = ""
                    if view_rows:
                        details_html = f"""
                        <div class="view-details" style="display: none; padding-top: 5px; font-size: 0.9em; white-space: nowrap;">
                            {''.join(view_rows)}
                        </div>"""
                        
                    return f'<td>{main_val_html}{details_html}</td>'

                def build_metric_rows(metric_type):
                    href_setup = f"../level2_groups/all/setup/level2_groups.html"
                    href_hold = f"../level2_groups/all/hold/level2_groups.html"
                    setup_label = f'<a href="{href_setup}"><strong>setup</strong></a>'
                    hold_label = f'<a href="{href_hold}"><strong>hold</strong></a>'

                    setup_row = [f"<td>{setup_label}</td>"]
                    hold_row = [f"<td>{hold_label}</td>"]

                    setup_row.append(build_expandable_cell(all_item.get(f'setup_{metric_type}', 0), metric_type, 'all', 'setup'))
                    hold_row.append(build_expandable_cell(all_item.get(f'hold_{metric_type}', 0), metric_type, 'all', 'hold'))

                    for display_name, lookup_key in dynamic_block_columns:
                        item = get_metric_item(lookup_key)
                        setup_row.append(build_expandable_cell(item.get(f'setup_{metric_type}', 0), metric_type, lookup_key, 'setup'))
                        hold_row.append(build_expandable_cell(item.get(f'hold_{metric_type}', 0), metric_type, lookup_key, 'hold'))

                    setup_row.append(build_expandable_cell(top_item.get(f'setup_{metric_type}', 0), metric_type, 'top', 'setup'))
                    hold_row.append(build_expandable_cell(top_item.get(f'hold_{metric_type}', 0), metric_type, 'top', 'hold'))

                    return [row_to_html(setup_row), row_to_html(hold_row)]

                wns_rows = build_metric_rows("wns")
                tns_rows = build_metric_rows("tns")
                cnt_rows = build_metric_rows("cnt")

                html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Version Summary - LEVEL 1</title>
    <link rel="stylesheet" href="../../../style.css">
    <script src="../../../js/sortTable.js"></script>
</head>
<body>
    <nav class="breadcrumb">
        <a href="../../../index.html">Home</a>
        <span>{version_name} (Level1)</span>
    </nav>

    <header>
        <h1>{version_name} Summary</h1>
        <p>Detailed WNS / TNS / CNT per block and corner</p>
    </header>

    <section>
        <h2>WNS (Worst Negative Slack)</h2>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
{header_html}                    </tr>
                </thead>
                <tbody>
{''.join(wns_rows)}
                </tbody>
            </table>
        </div>
    </section>

    <section>
        <h2>TNS (Total Negative Slack)</h2>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
{header_html}                    </tr>
                </thead>
                <tbody>
{''.join(tns_rows)}
                </tbody>
            </table>
        </div>
    </section>

    <section>
        <h2>Violation Count (CNT)</h2>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
{header_html}                    </tr>
                </thead>
                <tbody>
{''.join(cnt_rows)}
                </tbody>
            </table>
        </div>
    </section>
    
    <script>
        function toggleViewDetails(element) {{
            const detailsDiv = element.nextElementSibling;
            if (detailsDiv && detailsDiv.classList.contains('view-details')) {{
                if (detailsDiv.style.display === 'none') {{
                    detailsDiv.style.display = 'block';
                }} else {{
                    detailsDiv.style.display = 'none';
                }}
            }}
        }}
    </script>
</body>
</html>
"""
                version_dir = os.path.join(self.output_dir, "python_proc", "reports", version_name, "sta_report")
                os.makedirs(version_dir, exist_ok=True)
                output_path = os.path.join(version_dir, "level1.html")
                with open(output_path, "w", encoding="utf-8") as f:
                    f.write(html)
