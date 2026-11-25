import os
import html as html_lib

class GenDRVLevel1Mixin:
    def gen_drv_level1_html(self):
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

                table_headers = ["Type", "ALL"]
                table_headers.extend([display_name for display_name, _ in dynamic_block_columns])
                table_headers.append("TOP")
                header_html = "".join([f"                        <th>{h}</th>\n" for h in table_headers])

                # Initialize metrics per view and overall
                view_metrics = {}
                per_view_block_metrics = {}

                cursor.execute("SELECT view_id, view_name FROM view_info WHERE version_id = ?", (version_id,))
                views = cursor.fetchall()
                if not views:
                    continue

                for v in views:
                    view_metrics[v['view_name']] = {
                        "Capacitance": 0,
                        "Min Pulse": 0,
                        "Clock Transition": 0,
                        "Data Transition": 0,
                        "Noise (at source)": 0,
                        "Noise (at endpoint)": 0,
                        "Double Switch SI": 0,
                        "Forbidden Cell": 0
                    }
                    per_view_block_metrics[v['view_name']] = {}
                sorted_views = sorted(view_metrics.keys(), key=self._view_sort_key)

                self._gen_drv_transition_level2_pages(
                    cursor,
                    version_name,
                    version_id,
                    dynamic_block_columns,
                    sorted_views,
                )

                self._gen_drv_capacitance_level2_pages(
                    cursor,
                    version_name,
                    version_id,
                    dynamic_block_columns,
                    sorted_views,
                )

                self._gen_drv_min_pulse_level2_pages(
                    cursor,
                    version_name,
                    version_id,
                    dynamic_block_columns,
                    sorted_views,
                )

                self._gen_drv_noise_level2_pages(
                    cursor,
                    version_name,
                    version_id,
                    dynamic_block_columns,
                    sorted_views,
                )

                self._gen_drv_double_switch_si_level2_pages(
                    cursor,
                    version_name,
                    version_id,
                    dynamic_block_columns,
                    sorted_views,
                )

                cursor.execute("""
                    SELECT
                        v.view_name,
                        LOWER(b.block_key) AS block_key,
                        d1.capacitance_cnt,
                        d1.min_pulse_cnt,
                        d1.clock_transition_cnt,
                        d1.data_transition_cnt,
                        d1.noise_source_cnt,
                        d1.noise_endpoint_cnt,
                        d1.double_switch_si_cnt,
                        d1.forbidden_cell_cnt
                    FROM drv_level1_summary d1
                    JOIN view_info v ON d1.view_id = v.view_id
                    JOIN block_mapping b ON d1.block_id = b.block_id
                    WHERE d1.version_id = ?
                """, (version_id,))
                for r in cursor.fetchall():
                    v_name = r["view_name"]
                    b_key = r["block_key"]
                    if v_name not in view_metrics:
                        continue
                    metric_item = {
                        "Capacitance": int(r["capacitance_cnt"]),
                        "Min Pulse": int(r["min_pulse_cnt"]),
                        "Clock Transition": int(r["clock_transition_cnt"]),
                        "Data Transition": int(r["data_transition_cnt"]),
                        "Noise (at source)": int(r["noise_source_cnt"]),
                        "Noise (at endpoint)": int(r["noise_endpoint_cnt"]),
                        "Double Switch SI": int(r["double_switch_si_cnt"]),
                        "Forbidden Cell": int(r["forbidden_cell_cnt"]),
                    }
                    per_view_block_metrics[v_name][b_key] = metric_item
                    for metric_name, metric_value in metric_item.items():
                        view_metrics[v_name][metric_name] += metric_value

                block_totals = {}
                cursor.execute("""
                    SELECT
                        LOWER(b.block_key) AS block_key,
                        d0.capacitance_cnt,
                        d0.min_pulse_cnt,
                        d0.clock_transition_cnt,
                        d0.data_transition_cnt,
                        d0.noise_source_cnt,
                        d0.noise_endpoint_cnt,
                        d0.double_switch_si_cnt,
                        d0.forbidden_cell_cnt
                    FROM drv_level0_summary d0
                    JOIN block_mapping b ON d0.block_id = b.block_id
                    WHERE d0.version_id = ?
                """, (version_id,))
                for r in cursor.fetchall():
                    block_totals[r["block_key"]] = {
                        "Capacitance": int(r["capacitance_cnt"]),
                        "Min Pulse": int(r["min_pulse_cnt"]),
                        "Clock Transition": int(r["clock_transition_cnt"]),
                        "Data Transition": int(r["data_transition_cnt"]),
                        "Noise (at source)": int(r["noise_source_cnt"]),
                        "Noise (at endpoint)": int(r["noise_endpoint_cnt"]),
                        "Double Switch SI": int(r["double_switch_si_cnt"]),
                        "Forbidden Cell": int(r["forbidden_cell_cnt"]),
                    }

                all_metrics = {
                    "Capacitance": sum(vm["Capacitance"] for vm in view_metrics.values()),
                    "Min Pulse": sum(vm["Min Pulse"] for vm in view_metrics.values()),
                    "Clock Transition": sum(vm["Clock Transition"] for vm in view_metrics.values()),
                    "Data Transition": sum(vm["Data Transition"] for vm in view_metrics.values()),
                    "Noise (at source)": sum(vm["Noise (at source)"] for vm in view_metrics.values()),
                    "Noise (at endpoint)": sum(vm["Noise (at endpoint)"] for vm in view_metrics.values()),
                    "Double Switch SI": sum(vm["Double Switch SI"] for vm in view_metrics.values()),
                    "Forbidden Cell": sum(vm["Forbidden Cell"] for vm in view_metrics.values()),
                }

                zero_metrics = {
                    "Capacitance": 0,
                    "Min Pulse": 0,
                    "Clock Transition": 0,
                    "Data Transition": 0,
                    "Noise (at source)": 0,
                    "Noise (at endpoint)": 0,
                    "Double Switch SI": 0,
                    "Forbidden Cell": 0,
                }
                block_metrics = {
                    block_key: dict(block_totals.get(block_key, zero_metrics))
                    for _, block_key in dynamic_block_columns
                }
                top_metrics = dict(block_totals.get("top", zero_metrics))
                block_view_metrics = {
                    block_key: {
                        view_name: dict(per_view_block_metrics.get(view_name, {}).get(block_key, zero_metrics))
                        for view_name in view_metrics
                    }
                    for _, block_key in dynamic_block_columns
                }
                top_view_metrics = {
                    view_name: dict(per_view_block_metrics.get(view_name, {}).get("top", zero_metrics))
                    for view_name in view_metrics
                }

                def build_expandable_cell(main_val, view_value_map, detail_type="", block_key="all"):
                    v_str = f'<span class="{"fail" if main_val > 0 else "pass"}">{main_val}</span>'
                    main_val_html = f'<div onclick="toggleViewDetails(this)" style="cursor: pointer; text-decoration: none;" onmouseover="this.style.textDecoration=\'underline\'" onmouseout="this.style.textDecoration=\'none\'" title="Click to expand/collapse views">{v_str}</div>'

                    view_rows = []
                    for v_name in sorted_views:
                        v_val = int(view_value_map.get(v_name, 0))
                        v_id_str = self._format_view_id(v_name)
                        v_formatted = f'<span class="{"fail" if v_val > 0 else "pass"}">{v_val}</span>'
                        if detail_type:
                            sub_dir = (
                                "level2_noise" if "noise" in detail_type.lower() else (
                                "level2_double_switch" if "double_switch" in detail_type.lower() else (
                                "level2_capacitance" if detail_type == "capacitance" else (
                                "level2_min_pulse" if detail_type == "min_pulse" else "level2_transition"
                            )
                            )))
                            detail_filename = (
                                "level2_noise.html" if "noise" in detail_type.lower() else (
                                "level2_double_switch.html" if "double_switch" in detail_type.lower() else (
                                "level2_capacitance.html" if detail_type == "capacitance" else (
                                "level2_min_pulse.html" if detail_type == "min_pulse" else "level2_transition.html"
                            )
                            )))
                            detail_href = (
                                f"{sub_dir}/{detail_type}/{str(block_key).lower()}/"
                                f"{v_id_str}/{detail_filename}"
                            )
                            view_row_html = (
                                f'<div style="margin-top: 2px;">'
                                f'<a href="{detail_href}" style="text-decoration: none;" '
                                f'onmouseover="this.style.textDecoration=\'underline\'" '
                                f'onmouseout="this.style.textDecoration=\'none\'">'
                                f"{v_id_str}: {v_formatted}</a></div>"
                            )
                        else:
                            view_row_html = f'<div style="margin-top: 2px;">{v_id_str}: {v_formatted}</div>'
                        view_rows.append(view_row_html)
                    
                    details_html = ""
                    if view_rows:
                        details_html = f"""
                        <div class="view-details" style="display: none; padding-top: 5px; font-size: 0.9em; white-space: nowrap;">
                            {''.join(view_rows)}
                        </div>"""
                        
                    return f'<td>{main_val_html}{details_html}</td>'

                def row_to_html(row_cells):
                    return "                    <tr>\n                        " + "\n                        ".join(row_cells) + "\n                    </tr>"

                def build_metric_row(metric_name):
                    detail_type_map = {
                        "Capacitance": "capacitance",
                        "Min Pulse": "min_pulse",
                        "Clock Transition": "clock_transition",
                        "Data Transition": "data_transition",
                        "Noise (at source)": "noise_at_source",
                        "Noise (at endpoint)": "noise_at_endpoint",
                        "Double Switch SI": "double_switch_si",
                    }
                    detail_type = detail_type_map.get(metric_name, "")
                    row = [f"<td><strong>{metric_name}</strong></td>"]
                    all_view_map = {
                        view_name: metrics.get(metric_name, 0)
                        for view_name, metrics in view_metrics.items()
                    }
                    row.append(
                        build_expandable_cell(
                            all_metrics[metric_name],
                            all_view_map,
                            detail_type=detail_type,
                            block_key="all",
                        )
                    )
                    for _, block_key in dynamic_block_columns:
                        val = block_metrics.get(block_key, {}).get(metric_name, 0)
                        per_view = block_view_metrics.get(block_key, {})
                        block_view_map = {
                            view_name: metrics.get(metric_name, 0)
                            for view_name, metrics in per_view.items()
                        }
                        row.append(
                            build_expandable_cell(
                                val,
                                block_view_map,
                                detail_type=detail_type,
                                block_key=block_key,
                            )
                        )
                    top_val = top_metrics.get(metric_name, 0)
                    top_view_map = {
                        view_name: metrics.get(metric_name, 0)
                        for view_name, metrics in top_view_metrics.items()
                    }
                    row.append(
                        build_expandable_cell(
                            top_val,
                            top_view_map,
                            detail_type=detail_type,
                            block_key="top",
                        )
                    )
                    return row_to_html(row)

                metric_rows = [
                    build_metric_row("Capacitance"),
                    build_metric_row("Min Pulse"),
                    build_metric_row("Clock Transition"),
                    build_metric_row("Data Transition"),
                    build_metric_row("Noise (at source)"),
                    build_metric_row("Noise (at endpoint)"),
                    build_metric_row("Double Switch SI"),
                    build_metric_row("Forbidden Cell")
                ]

                html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DRV Summary - LEVEL 1</title>
    <link rel="stylesheet" href="../../../style.css">
    <script src="../../../js/sortTable.js"></script>
</head>
<body>
    <nav class="breadcrumb">
        <a href="../../../index.html">Home</a>
        <span>{version_name} DRV (Level1)</span>
    </nav>

    <header>
        <h1>{version_name} DRV Summary</h1>
        <p>Design Rule Violations by view</p>
    </header>

    <section>
        <h2>Violations Count (CNT)</h2>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
{header_html}                    </tr>
                </thead>
                <tbody>
{chr(10).join(metric_rows)}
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
                version_dir = os.path.join(self.output_dir, "python_proc", "reports", version_name, "drv_report")
                os.makedirs(version_dir, exist_ok=True)
                output_path = os.path.join(version_dir, "level1.html")
                with open(output_path, "w", encoding="utf-8") as f:
                    f.write(html)

    def _gen_drv_transition_level2_pages(self, cursor, version_name, version_id, dynamic_block_columns, sorted_views):
        metric_defs = [
            ("clock_transition", "Clock Transition"),
            ("data_transition", "Data Transition"),
        ]
        rows_per_page = max(1, int(getattr(self, "drv_level2_rows_per_page", 5000)))
        block_keys = ["all"] + [block_key for _, block_key in dynamic_block_columns] + ["top"]
        dedup_block_keys = []
        for key in block_keys:
            key_lower = str(key).lower()
            if key_lower not in dedup_block_keys:
                dedup_block_keys.append(key_lower)

        for table_name, metric_display in metric_defs:
            for block_key in dedup_block_keys:
                for view_name in sorted_views:
                    total_rows = self._count_drv_transition_rows(
                        cursor, table_name, version_id, view_name, block_key
                    )
                    total_pages = max(1, (total_rows + rows_per_page - 1) // rows_per_page)

                    for page_idx in range(1, total_pages + 1):
                        offset = (page_idx - 1) * rows_per_page
                        rows = [] if not total_rows else self._query_drv_transition_rows(
                            cursor,
                            table_name,
                            version_id,
                            view_name,
                            block_key,
                            limit=rows_per_page,
                            offset=offset,
                        )
                        output_filename = (
                            "level2_transition.html"
                            if page_idx == 1
                            else f"level2_transition_p{page_idx:04d}.html"
                        )
                        self._write_drv_transition_level2_html(
                            version_name=version_name,
                            table_name=table_name,
                            metric_display=metric_display,
                            block_key=block_key,
                            view_name=view_name,
                            rows=rows,
                            page_idx=page_idx,
                            total_pages=total_pages,
                            total_rows=total_rows,
                            rows_per_page=rows_per_page,
                            output_filename=output_filename,
                        )

    def _count_drv_transition_rows(self, cursor, table_name, version_id, view_name, block_key):
        if table_name not in ("clock_transition", "data_transition"):
            raise ValueError(f"不支援的 DRV transition table: {table_name}")

        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())

        sql = f"""
            SELECT COUNT(*)
            FROM {table_name} t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ?
              AND v.view_name = ?
              {block_clause}
        """
        cursor.execute(sql, params)
        result = cursor.fetchone()
        return int(result[0]) if result else 0

    def _query_drv_transition_rows(self, cursor, table_name, version_id, view_name, block_key, limit, offset):
        if table_name not in ("clock_transition", "data_transition"):
            raise ValueError(f"不支援的 DRV transition table: {table_name}")

        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())
        params.extend([int(limit), int(offset)])

        sql = f"""
            SELECT
                t.nid,
                sp_dp.value AS drive_pin,
                sp_dc.value AS drive_cell,
                sp_vp.value AS violation_pin,
                sp_vc.value AS violation_cell,
                t.max_tr,
                t.worst_tr,
                t.slack
            FROM {table_name} t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            LEFT JOIN string_pool sp_dp ON t.drive_pin_id = sp_dp.id
            LEFT JOIN string_pool sp_dc ON t.drive_cell_id = sp_dc.id
            LEFT JOIN string_pool sp_vp ON t.violation_pin_id = sp_vp.id
            LEFT JOIN string_pool sp_vc ON t.violation_cell_id = sp_vc.id
            WHERE t.version_id = ?
              AND v.view_name = ?
              {block_clause}
            ORDER BY t.nid ASC
            LIMIT ? OFFSET ?
        """
        cursor.execute(sql, params)
        return cursor.fetchall()

    @staticmethod
    def _format_transition_float(value, digits: int) -> str:
        try:
            return f"{float(value):.{digits}f}"
        except (ValueError, TypeError):
            return "-"

    def _write_drv_transition_level2_html(
        self,
        version_name,
        table_name,
        metric_display,
        block_key,
        view_name,
        rows,
        page_idx,
        total_pages,
        total_rows,
        rows_per_page,
        output_filename,
    ):
        view_str = self._format_view_id(view_name)
        block_display = str(block_key).upper()
        row_number_start = ((page_idx - 1) * rows_per_page) + 1

        row_html_list = []
        if rows:
            for idx, row in enumerate(rows, start=row_number_start):
                nid = int(row["nid"]) if row["nid"] is not None else 0
                drive_pin = html_lib.escape(str(row["drive_pin"] or ""))
                drive_cell = html_lib.escape(str(row["drive_cell"] or ""))
                violation_pin = html_lib.escape(str(row["violation_pin"] or ""))
                violation_cell = html_lib.escape(str(row["violation_cell"] or ""))
                max_tr = self._format_transition_float(row["max_tr"], 3)
                worst_tr = self._format_transition_float(row["worst_tr"], 3)
                slack_val = self._format_transition_float(row["slack"], 4)

                drive_pin_id = f"drive_pin_{idx}"
                violation_pin_id = f"violation_pin_{idx}"
                drive_pin_cell = (
                    f'<td class="point-cell"><div id="{drive_pin_id}" class="point-text" title="{drive_pin}">{drive_pin}</div>'
                    f'<button type="button" class="point-toggle" data-target="{drive_pin_id}" aria-expanded="false">展開</button></td>'
                )
                violation_pin_cell = (
                    f'<td class="point-cell"><div id="{violation_pin_id}" class="point-text" title="{violation_pin}">{violation_pin}</div>'
                    f'<button type="button" class="point-toggle" data-target="{violation_pin_id}" aria-expanded="false">展開</button></td>'
                )

                row_html_list.append(
                    "                    <tr>\n"
                    f"                        <td>{nid}</td>\n"
                    f"                        {drive_pin_cell}\n"
                    f"                        <td>{drive_cell}</td>\n"
                    f"                        {violation_pin_cell}\n"
                    f"                        <td>{violation_cell}</td>\n"
                    f"                        <td>{max_tr}</td>\n"
                    f"                        <td>{worst_tr}</td>\n"
                    f"                        <td>{slack_val}</td>\n"
                    "                    </tr>"
                )
            control_html = """        <div class="level2-controls">
            <button type="button" id="toggle-all-points" class="point-toggle point-toggle-global" data-expanded="false">全部展開全文</button>
        </div>
"""
        else:
            row_html_list.append(
                """                    <tr>
                        <td colspan="8">No data.</td>
                    </tr>"""
            )
            control_html = ""

        css_path = "../../../../../../../style.css"
        js_path = "../../../../../../../js/sortTable.js"
        home_path = "../../../../../../../index.html"
        level1_path = "../../../../level1.html"

        if total_rows > 0:
            row_begin = ((page_idx - 1) * rows_per_page) + 1
            row_end = min(total_rows, page_idx * rows_per_page)
        else:
            row_begin = 0
            row_end = 0

        def page_file_name(idx: int) -> str:
            return "level2_transition.html" if idx == 1 else f"level2_transition_p{idx:04d}.html"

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
                '        <div class="level2-pagination">'
                f'<span class="page-meta">第 {page_idx}/{total_pages} 頁 '
                f'(Rows {row_begin}-{row_end} / {total_rows})</span>'
                f'{prev_link}<span class="sep">|</span>'
                f'<span class="page-numbers">{"".join(page_num_parts)}</span>'
                f'<span class="sep">|</span>{next_link}'
                '</div>\n'
            )

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{version_name} {metric_display} Level2</title>
    <link rel="stylesheet" href="{css_path}">
    <script src="{js_path}"></script>
        <style>
            .transition-level2-table {{
                table-layout: fixed;
                width: 100%;
                font-size: 10px;
            }}
            .transition-level2-table th, .transition-level2-table td {{
                vertical-align: top;
            }}
            .transition-level2-table th {{
                text-transform: none;
                font-size: 10px;
                color: var(--text-main);
            }}
            .transition-level2-table th:nth-child(1), .transition-level2-table td:nth-child(1) {{ width: 5%; }}
            .transition-level2-table th:nth-child(2), .transition-level2-table td:nth-child(2) {{ width: 30%; }}
            .transition-level2-table th:nth-child(3), .transition-level2-table td:nth-child(3) {{ width: 10%; }}
            .transition-level2-table th:nth-child(4), .transition-level2-table td:nth-child(4) {{ width: 30%; }}
            .transition-level2-table th:nth-child(5), .transition-level2-table td:nth-child(5) {{ width: 10%; }}
            .transition-level2-table th:nth-child(6), .transition-level2-table td:nth-child(6) {{ width: 5%; }}
            .transition-level2-table th:nth-child(7), .transition-level2-table td:nth-child(7) {{ width: 5%; }}
            .transition-level2-table th:nth-child(8), .transition-level2-table td:nth-child(8) {{ width: 5%; }}
            .transition-level2-table td {{
                font-size: 10px;
                white-space: normal;
                word-break: break-word;
                overflow-wrap: anywhere;
            }}
            .point-cell {{ min-width: 0; }}
            .point-text {{
                display: block;
                line-height: 1.35;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }}
            .point-text.is-expanded {{
                white-space: normal;
                word-break: break-word;
                overflow-wrap: anywhere;
                overflow: visible;
                text-overflow: clip;
            }}
            .level2-controls {{ margin-bottom: 0.75rem; }}
            .point-toggle {{
                margin-top: 0.35rem;
                padding: 0.15rem 0.45rem;
                font-size: 10px;
                border: 1px solid var(--border-color);
                border-radius: 6px;
                background: var(--bg-tertiary);
                color: var(--text-main);
                cursor: pointer;
            }}
            .point-toggle:hover {{ background: var(--bg-secondary); }}
            .level2-pagination {{
                display: flex;
                align-items: center;
                gap: 0.5rem;
                margin-bottom: 0.5rem;
                font-size: 10px;
            }}
            .level2-pagination .page-meta {{ margin-right: 0.5rem; }}
            .level2-pagination a {{ text-decoration: none; }}
            .level2-pagination .disabled {{ color: var(--text-muted); }}
            .level2-pagination .sep {{ color: var(--text-muted); }}
            .level2-pagination .page-numbers {{
                display: inline-flex;
                align-items: center;
                gap: 0.25rem;
            }}
            .level2-pagination .page-number {{
                display: inline-block;
                min-width: 1.8em;
                text-align: center;
                padding: 0.05rem 0.2rem;
                border-radius: 4px;
            }}
            .level2-pagination .page-number.current {{
                background: var(--bg-secondary);
                border: 1px solid var(--border-color);
                font-weight: 700;
            }}
            .level2-pagination .page-dot {{
                color: var(--text-muted);
                padding: 0 0.1rem;
            }}
        </style>
</head>
<body>
    <nav class="breadcrumb">
        <a href="{home_path}">Home</a>
        <a href="{level1_path}">{version_name} DRV (Level1)</a>
        <span>{metric_display} / Block:{block_display} / View:{view_str}</span>
    </nav>
    <header>
        <h1>{version_name} {metric_display} Details</h1>
        <p>Block: {block_display} | View: {view_str}</p>
    </header>
    <section>
        <h2>{metric_display} Paths</h2>
{control_html}
{page_nav_html}
        <div class="table-container">
            <table class="transition-level2-table">
                <thead>
                    <tr>
                        <th>NID</th>
                        <th>Drive Pin</th>
                        <th>Drive Cell</th>
                        <th>Violation Pin</th>
                        <th>Violation Cell</th>
                        <th>Max TR</th>
                        <th>Worst</th>
                        <th>Slack</th>
                    </tr>
                </thead>
                <tbody>
{chr(10).join(row_html_list)}
                </tbody>
            </table>
        </div>
{page_nav_html}
    </section>
    <script>
    (function () {{
        const textNodes = Array.from(document.querySelectorAll(".point-text"));
        const cellButtons = Array.from(document.querySelectorAll(".point-toggle[data-target]"));
        const globalButton = document.getElementById("toggle-all-points");
        function setExpanded(target, expand) {{
            if (!target) return;
            target.classList.toggle("is-expanded", expand);
            const button = document.querySelector('.point-toggle[data-target="' + target.id + '"]');
            if (button) {{
                button.setAttribute("aria-expanded", expand ? "true" : "false");
                button.textContent = expand ? "收合" : "展開";
            }}
        }}
        function refreshGlobalButton() {{
            if (!globalButton) return;
            const allExpanded = textNodes.length > 0 && textNodes.every((node) => node.classList.contains("is-expanded"));
            globalButton.setAttribute("data-expanded", allExpanded ? "true" : "false");
            globalButton.textContent = allExpanded ? "全部收合回1行" : "全部展開全文";
        }}
        cellButtons.forEach((button) => {{
            button.addEventListener("click", () => {{
                const target = document.getElementById(button.getAttribute("data-target"));
                if (target) {{
                    setExpanded(target, !target.classList.contains("is-expanded"));
                    refreshGlobalButton();
                }}
            }});
        }});
        if (globalButton) {{
            globalButton.addEventListener("click", () => {{
                const expandAll = globalButton.getAttribute("data-expanded") !== "true";
                textNodes.forEach((target) => setExpanded(target, expandAll));
                refreshGlobalButton();
            }});
        }}
    }})();
    </script>
</body>
</html>
"""

        output_dir = os.path.join(
            self.output_dir,
            "python_proc",
            "reports",
            version_name,
            "drv_report",
            "level2_transition",
            table_name,
            str(block_key).lower(),
            view_str,
        )
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, output_filename), "w", encoding="utf-8") as f:
            f.write(html)

    def _gen_drv_capacitance_level2_pages(self, cursor, version_name, version_id, dynamic_block_columns, sorted_views):
        rows_per_page = max(1, int(getattr(self, "drv_level2_rows_per_page", 5000)))
        block_keys = ["all"] + [block_key for _, block_key in dynamic_block_columns] + ["top"]
        dedup_block_keys = []
        for key in block_keys:
            key_lower = str(key).lower()
            if key_lower not in dedup_block_keys:
                dedup_block_keys.append(key_lower)

        for block_key in dedup_block_keys:
            for view_name in sorted_views:
                total_rows = self._count_drv_capacitance_rows(
                    cursor, version_id, view_name, block_key
                )
                total_pages = max(1, (total_rows + rows_per_page - 1) // rows_per_page)

                for page_idx in range(1, total_pages + 1):
                    offset = (page_idx - 1) * rows_per_page
                    rows = [] if not total_rows else self._query_drv_capacitance_rows(
                        cursor,
                        version_id,
                        view_name,
                        block_key,
                        limit=rows_per_page,
                        offset=offset,
                    )
                    output_filename = (
                        "level2_capacitance.html"
                        if page_idx == 1
                        else f"level2_capacitance_p{page_idx:04d}.html"
                    )
                    self._write_drv_capacitance_level2_html(
                        version_name=version_name,
                        block_key=block_key,
                        view_name=view_name,
                        rows=rows,
                        page_idx=page_idx,
                        total_pages=total_pages,
                        total_rows=total_rows,
                        rows_per_page=rows_per_page,
                        output_filename=output_filename,
                    )

    def _count_drv_capacitance_rows(self, cursor, version_id, view_name, block_key):
        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())

        sql = f"""
            SELECT COUNT(*)
            FROM capacitance t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ?
              AND v.view_name = ?
              {block_clause}
        """
        cursor.execute(sql, params)
        result = cursor.fetchone()
        return int(result[0]) if result else 0

    def _query_drv_capacitance_rows(self, cursor, version_id, view_name, block_key, limit, offset):
        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())
        params.extend([int(limit), int(offset)])

        sql = f"""
            SELECT
                t.cid,
                t.pin,
                t.require_cap,
                t.actual_cap,
                t.slack
            FROM capacitance t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ?
              AND v.view_name = ?
              {block_clause}
            ORDER BY t.cid ASC
            LIMIT ? OFFSET ?
        """
        cursor.execute(sql, params)
        return cursor.fetchall()

    def _write_drv_capacitance_level2_html(
        self,
        version_name,
        block_key,
        view_name,
        rows,
        page_idx,
        total_pages,
        total_rows,
        rows_per_page,
        output_filename,
    ):
        view_str = self._format_view_id(view_name)
        block_display = str(block_key).upper()
        row_number_start = ((page_idx - 1) * rows_per_page) + 1

        row_html_list = []
        if rows:
            for idx, row in enumerate(rows, start=row_number_start):
                cid = int(row["cid"]) if row["cid"] is not None else 0
                pin = html_lib.escape(str(row["pin"] or ""))
                require_cap = self._format_transition_float(row["require_cap"], 4)
                actual_cap = self._format_transition_float(row["actual_cap"], 4)
                slack_val = self._format_transition_float(row["slack"], 4)

                pin_id = f"pin_{idx}"
                pin_cell = (
                    f'<td class="point-cell"><div id="{pin_id}" class="point-text" title="{pin}">{pin}</div>'
                    f'<button type="button" class="point-toggle" data-target="{pin_id}" aria-expanded="false">展開</button></td>'
                )

                row_html_list.append(
                    "                    <tr>\n"
                    f"                        <td>{cid}</td>\n"
                    f"                        {pin_cell}\n"
                    f"                        <td>{require_cap}</td>\n"
                    f"                        <td>{actual_cap}</td>\n"
                    f"                        <td>{slack_val}</td>\n"
                    "                    </tr>"
                )
            control_html = """        <div class="level2-controls">
            <button type="button" id="toggle-all-points" class="point-toggle point-toggle-global" data-expanded="false">全部展開全文</button>
        </div>
"""
        else:
            row_html_list.append(
                """                    <tr>
                        <td colspan="5">No data.</td>
                    </tr>"""
            )
            control_html = ""

        css_path = "../../../../../../../style.css"
        js_path = "../../../../../../../js/sortTable.js"
        home_path = "../../../../../../../index.html"
        level1_path = "../../../../level1.html"

        def page_file_name(idx: int) -> str:
            return "level2_capacitance.html" if idx == 1 else f"level2_capacitance_p{idx:04d}.html"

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
                '        <div class="level2-pagination">'
                f'<span class="page-meta">第 {page_idx}/{total_pages} 頁 '
                f'(Rows {((page_idx - 1) * rows_per_page) + 1}-{min(total_rows, page_idx * rows_per_page)} / {total_rows})</span>'
                f'{prev_link}<span class="sep">|</span>'
                f'<span class="page-numbers">{"".join(page_num_parts)}</span>'
                f'<span class="sep">|</span>{next_link}'
                '</div>\n'
            )

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{version_name} Capacitance Level2</title>
    <link rel="stylesheet" href="{css_path}">
    <script src="{js_path}"></script>
        <style>
            .cap-level2-table {{
                table-layout: fixed;
                width: 100%;
                font-size: 10px;
            }}
            .cap-level2-table th, .cap-level2-table td {{
                vertical-align: top;
            }}
            .cap-level2-table th {{
                text-transform: none;
                font-size: 10px;
                color: var(--text-main);
            }}
            .cap-level2-table th:nth-child(1), .cap-level2-table td:nth-child(1) {{ width: 8%; }}
            .cap-level2-table th:nth-child(2), .cap-level2-table td:nth-child(2) {{ width: 60%; }}
            .cap-level2-table th:nth-child(3), .cap-level2-table td:nth-child(3) {{ width: 10%; }}
            .cap-level2-table th:nth-child(4), .cap-level2-table td:nth-child(4) {{ width: 10%; }}
            .cap-level2-table th:nth-child(5), .cap-level2-table td:nth-child(5) {{ width: 12%; }}
            .cap-level2-table td {{
                font-size: 10px;
                white-space: normal;
                word-break: break-word;
                overflow-wrap: anywhere;
            }}
            .point-cell {{ min-width: 0; }}
            .point-text {{
                display: block;
                line-height: 1.35;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }}
            .point-text.is-expanded {{
                white-space: normal;
                word-break: break-word;
                overflow-wrap: anywhere;
                overflow: visible;
                text-overflow: clip;
            }}
            .level2-controls {{ margin-bottom: 0.75rem; }}
            .point-toggle {{
                margin-top: 0.35rem;
                padding: 0.15rem 0.45rem;
                font-size: 10px;
                border: 1px solid var(--border-color);
                border-radius: 6px;
                background: var(--bg-tertiary);
                color: var(--text-main);
                cursor: pointer;
            }}
            .point-toggle:hover {{ background: var(--bg-secondary); }}
            .level2-pagination {{
                display: flex;
                align-items: center;
                gap: 0.5rem;
                margin-bottom: 0.5rem;
                font-size: 10px;
            }}
        </style>
</head>
<body>
    <nav class="breadcrumb">
        <a href="{home_path}">Home</a>
        <a href="{level1_path}">{version_name} DRV (Level1)</a>
        <span>Capacitance / Block:{block_display} / View:{view_str}</span>
    </nav>
    <header>
        <h1>{version_name} Capacitance Details</h1>
        <p>Block: {block_display} | View: {view_str}</p>
    </header>
    <section>
        <h2>Capacitance Paths</h2>
{control_html}
{page_nav_html}
        <div class="table-container">
            <table class="cap-level2-table">
                <thead>
                    <tr>
                        <th>CID</th>
                        <th>pin</th>
                        <th>require_cap</th>
                        <th>actual_cap</th>
                        <th>Slack</th>
                    </tr>
                </thead>
                <tbody>
{chr(10).join(row_html_list)}
                </tbody>
            </table>
        </div>
{page_nav_html}
    </section>
    <script>
    (function () {{
        const textNodes = Array.from(document.querySelectorAll(".point-text"));
        const cellButtons = Array.from(document.querySelectorAll(".point-toggle[data-target]"));
        const globalButton = document.getElementById("toggle-all-points");
        function setExpanded(target, expand) {{
            if (!target) return;
            target.classList.toggle("is-expanded", expand);
            const button = document.querySelector('.point-toggle[data-target="' + target.id + '"]');
            if (button) {{
                button.setAttribute("aria-expanded", expand ? "true" : "false");
                button.textContent = expand ? "收合" : "展開";
            }}
        }}
        function refreshGlobalButton() {{
            if (!globalButton) return;
            const allExpanded = textNodes.length > 0 && textNodes.every((node) => node.classList.contains("is-expanded"));
            globalButton.setAttribute("data-expanded", allExpanded ? "true" : "false");
            globalButton.textContent = allExpanded ? "全部收合回1行" : "全部展開全文";
        }}
        cellButtons.forEach((button) => {{
            button.addEventListener("click", () => {{
                const target = document.getElementById(button.getAttribute("data-target"));
                if (target) {{
                    setExpanded(target, !target.classList.contains("is-expanded"));
                    refreshGlobalButton();
                }}
            }});
        }});
        if (globalButton) {{
            globalButton.addEventListener("click", () => {{
                const expandAll = globalButton.getAttribute("data-expanded") !== "true";
                textNodes.forEach((target) => setExpanded(target, expandAll));
                refreshGlobalButton();
            }});
        }}
    }})();
    </script>
</body>
</html>
"""
        output_dir = os.path.join(
            self.output_dir,
            "python_proc",
            "reports",
            version_name,
            "drv_report",
            "level2_capacitance",
            "capacitance",
            str(block_key).lower(),
            view_str,
        )
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, output_filename), "w", encoding="utf-8") as f:
            f.write(html)

    def _gen_drv_min_pulse_level2_pages(self, cursor, version_name, version_id, dynamic_block_columns, sorted_views):
        rows_per_page = max(1, int(getattr(self, "drv_level2_rows_per_page", 5000)))
        block_keys = ["all"] + [block_key for _, block_key in dynamic_block_columns] + ["top"]
        dedup_block_keys = []
        for key in block_keys:
            key_lower = str(key).lower()
            if key_lower not in dedup_block_keys:
                dedup_block_keys.append(key_lower)

        for block_key in dedup_block_keys:
            for view_name in sorted_views:
                total_rows = self._count_drv_min_pulse_rows(
                    cursor, version_id, view_name, block_key
                )
                total_pages = max(1, (total_rows + rows_per_page - 1) // rows_per_page)

                for page_idx in range(1, total_pages + 1):
                    offset = (page_idx - 1) * rows_per_page
                    rows = [] if not total_rows else self._query_drv_min_pulse_rows(
                        cursor,
                        version_id,
                        view_name,
                        block_key,
                        limit=rows_per_page,
                        offset=offset,
                    )
                    output_filename = (
                        "level2_min_pulse.html"
                        if page_idx == 1
                        else f"level2_min_pulse_p{page_idx:04d}.html"
                    )
                    self._write_drv_min_pulse_level2_html(
                        version_name=version_name,
                        block_key=block_key,
                        view_name=view_name,
                        rows=rows,
                        page_idx=page_idx,
                        total_pages=total_pages,
                        total_rows=total_rows,
                        rows_per_page=rows_per_page,
                        output_filename=output_filename,
                    )

    def _count_drv_min_pulse_rows(self, cursor, version_id, view_name, block_key):
        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())

        sql = f"""
            SELECT COUNT(*)
            FROM min_pulse t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ?
              AND v.view_name = ?
              {block_clause}
        """
        cursor.execute(sql, params)
        result = cursor.fetchone()
        return int(result[0]) if result else 0

    def _query_drv_min_pulse_rows(self, cursor, version_id, view_name, block_key, limit, offset):
        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())
        params.extend([int(limit), int(offset)])

        sql = f"""
            SELECT
                t.id,
                t.pin,
                t.require_pulse_width AS required_pulse_width,
                t.actual_pulse_width,
                t.slack,
                t.clock
            FROM min_pulse t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ?
              AND v.view_name = ?
              {block_clause}
            ORDER BY t.id ASC
            LIMIT ? OFFSET ?
        """
        cursor.execute(sql, params)
        return cursor.fetchall()

    def _write_drv_min_pulse_level2_html(
        self,
        version_name,
        block_key,
        view_name,
        rows,
        page_idx,
        total_pages,
        total_rows,
        rows_per_page,
        output_filename,
    ):
        view_str = self._format_view_id(view_name)
        block_display = str(block_key).upper()

        row_html_list = []
        if rows:
            for row in rows:
                pin = html_lib.escape(str(row["pin"] or ""))
                require_pw = self._format_transition_float(row["required_pulse_width"], 4)
                actual_pw = self._format_transition_float(row["actual_pulse_width"], 4)
                slack_val = self._format_transition_float(row["slack"], 4)
                clock_name = html_lib.escape(str(row["clock"] or ""))

                row_html_list.append(
                    "                    <tr>\n"
                    f"                        <td>{pin}</td>\n"
                    f"                        <td>{require_pw}</td>\n"
                    f"                        <td>{actual_pw}</td>\n"
                    f"                        <td>{slack_val}</td>\n"
                    f"                        <td>{clock_name}</td>\n"
                    "                    </tr>"
                )
        else:
            row_html_list.append(
                """                    <tr>
                        <td colspan="5">No data.</td>
                    </tr>"""
            )

        css_path = "../../../../../../../style.css"
        js_path = "../../../../../../../js/sortTable.js"
        home_path = "../../../../../../../index.html"
        level1_path = "../../../../level1.html"

        def page_file_name(idx: int) -> str:
            return "level2_min_pulse.html" if idx == 1 else f"level2_min_pulse_p{idx:04d}.html"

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
                '        <div class="level2-pagination">'
                f'<span class="page-meta">第 {page_idx}/{total_pages} 頁 '
                f'(Rows {((page_idx - 1) * rows_per_page) + 1}-{min(total_rows, page_idx * rows_per_page)} / {total_rows})</span>'
                f'{prev_link}<span class="sep">|</span>'
                f'<span class="page-numbers">{"".join(page_num_parts)}</span>'
                f'<span class="sep">|</span>{next_link}'
                '</div>\n'
            )

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{version_name} Min Pulse Level2</title>
    <link rel="stylesheet" href="{css_path}">
    <script src="{js_path}"></script>
    <style>
        .min-pulse-level2-table {{
            table-layout: fixed;
            width: 100%;
            font-size: 10px;
        }}
        .min-pulse-level2-table th, .min-pulse-level2-table td {{
            vertical-align: top;
            font-size: 10px;
            white-space: normal;
            word-break: break-word;
            overflow-wrap: anywhere;
        }}
        .min-pulse-level2-table th {{
            text-transform: none;
            color: var(--text-main);
        }}
        .min-pulse-level2-table th:nth-child(1) {{ width: 54%; }}
        .min-pulse-level2-table th:nth-child(2) {{ width: 12%; }}
        .min-pulse-level2-table th:nth-child(3) {{ width: 12%; }}
        .min-pulse-level2-table th:nth-child(4) {{ width: 10%; }}
        .min-pulse-level2-table th:nth-child(5) {{ width: 12%; }}
        .level2-pagination {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            margin-bottom: 0.5rem;
            font-size: 10px;
        }}
        .level2-pagination .page-meta {{ margin-right: 0.5rem; }}
        .level2-pagination a {{ text-decoration: none; }}
        .level2-pagination .disabled {{ color: var(--text-muted); }}
        .level2-pagination .sep {{ color: var(--text-muted); }}
        .level2-pagination .page-numbers {{
            display: inline-flex;
            align-items: center;
            gap: 0.25rem;
        }}
        .level2-pagination .page-number {{
            display: inline-block;
            min-width: 1.8em;
            text-align: center;
            padding: 0.05rem 0.2rem;
            border-radius: 4px;
        }}
        .level2-pagination .page-number.current {{
            background: var(--bg-secondary);
            border: 1px solid var(--border-color);
            font-weight: 700;
        }}
        .level2-pagination .page-dot {{
            color: var(--text-muted);
            padding: 0 0.1rem;
        }}
    </style>
</head>
<body>
    <nav class="breadcrumb">
        <a href="{home_path}">Home</a>
        <a href="{level1_path}">{version_name} DRV (Level1)</a>
        <span>Min Pulse / Block:{block_display} / View:{view_str}</span>
    </nav>
    <header>
        <h1>{version_name} Min Pulse Details</h1>
        <p>Block: {block_display} | View: {view_str}</p>
    </header>
    <section>
        <h2>Min Pulse Violations</h2>
{page_nav_html}
        <div class="table-container">
            <table class="min-pulse-level2-table">
                <thead>
                    <tr>
                        <th>pin</th>
                        <th>required_pulse_width</th>
                        <th>actual_pulse_width</th>
                        <th>slack</th>
                        <th>clock</th>
                    </tr>
                </thead>
                <tbody>
{chr(10).join(row_html_list)}
                </tbody>
            </table>
        </div>
{page_nav_html}
    </section>
</body>
</html>
"""
        output_dir = os.path.join(
            self.output_dir,
            "python_proc",
            "reports",
            version_name,
            "drv_report",
            "level2_min_pulse",
            "min_pulse",
            str(block_key).lower(),
            view_str,
        )
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, output_filename), "w", encoding="utf-8") as f:
            f.write(html)

    def _gen_drv_noise_level2_pages(self, cursor, version_name, version_id, dynamic_block_columns, sorted_views):
        modes = ["noise_at_source", "noise_at_endpoint"]
        rows_per_page = max(1, int(getattr(self, "drv_level2_rows_per_page", 5000)))
        block_keys = ["all"] + [block_key for _, block_key in dynamic_block_columns] + ["top"]
        dedup_block_keys = []
        for key in block_keys:
            key_lower = str(key).lower()
            if key_lower not in dedup_block_keys:
                dedup_block_keys.append(key_lower)

        for mode in modes:
            for block_key in dedup_block_keys:
                for view_name in sorted_views:
                    total_rows = self._count_drv_noise_rows(
                        cursor, mode, version_id, view_name, block_key
                    )
                    total_pages = max(1, (total_rows + rows_per_page - 1) // rows_per_page)

                    for page_idx in range(1, total_pages + 1):
                        offset = (page_idx - 1) * rows_per_page
                        rows = self._query_drv_noise_rows(
                            cursor,
                            mode,
                            version_id,
                            view_name,
                            block_key,
                            limit=rows_per_page,
                            offset=offset,
                        )
                        output_filename = (
                            "level2_noise.html"
                            if page_idx == 1
                            else f"level2_noise_p{page_idx:04d}.html"
                        )
                        self._write_drv_noise_level2_html(
                            version_name=version_name,
                            mode=mode,
                            block_key=block_key,
                            view_name=view_name,
                            rows=rows,
                            cursor=cursor,
                            version_id=version_id,
                            page_idx=page_idx,
                            total_pages=total_pages,
                            total_rows=total_rows,
                            rows_per_page=rows_per_page,
                            output_filename=output_filename,
                        )

    def _count_drv_noise_rows(self, cursor, mode, version_id, view_name, block_key):
        params = [version_id, view_name, mode]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())

        sql = f"""
            SELECT COUNT(*)
            FROM noise t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ?
              AND v.view_name = ?
              AND t.mode = ?
              {block_clause}
        """
        cursor.execute(sql, params)
        result = cursor.fetchone()
        return int(result[0]) if result else 0

    def _query_drv_noise_rows(self, cursor, mode, version_id, view_name, block_key, limit, offset):
        params = [version_id, view_name, mode]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())
        params.extend([int(limit), int(offset)])

        sql = f"""
            SELECT
                t.nid,
                t.noise_region,
                t.pin,
                t.net,
                t.width,
                t.height,
                t.slack
            FROM noise t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ?
              AND v.view_name = ?
              AND t.mode = ?
              {block_clause}
            ORDER BY t.nid ASC
            LIMIT ? OFFSET ?
        """
        cursor.execute(sql, params)
        return cursor.fetchall()

    def _write_drv_noise_level2_html(
        self,
        version_name,
        mode,
        block_key,
        view_name,
        rows,
        cursor,
        version_id,
        page_idx,
        total_pages,
        total_rows,
        rows_per_page,
        output_filename,
    ):
        view_str = self._format_view_id(view_name)
        block_display = str(block_key).upper()
        mode_display = mode.replace("noise_at_", "Noise at ").capitalize()
        row_number_start = ((page_idx - 1) * rows_per_page) + 1

        row_html_list = []
        if rows:
            # Pre-fetch view_id for aggressors
            cursor.execute("SELECT view_id FROM view_info WHERE version_id = ? AND view_name = ?", (version_id, view_name))
            v_id_row = cursor.fetchone()
            v_id = v_id_row["view_id"] if v_id_row else 0

            for idx, row in enumerate(rows, start=row_number_start):
                nid = int(row["nid"])
                region = html_lib.escape(str(row["noise_region"] or ""))
                pin = html_lib.escape(str(row["pin"] or ""))
                net = html_lib.escape(str(row["net"] or ""))
                width = self._format_transition_float(row["width"], 4)
                height = self._format_transition_float(row["height"], 4)
                slack_val = self._format_transition_float(row["slack"], 4)

                # Query aggressors for this nid
                cursor.execute(
                    "SELECT agg_net, width, height FROM noise_detail WHERE version_id = ? AND view_id = ? AND mode = ? AND nid = ?",
                    (version_id, v_id, mode, nid)
                )
                aggs = cursor.fetchall()
                agg_rows = []
                for a in aggs:
                    agg_rows.append(
                        f'<tr><td>{html_lib.escape(a["agg_net"])}</td><td>{a["width"]:.4f}</td><td>{a["height"]:.4f}</td></tr>'
                    )
                
                agg_html = ""
                if agg_rows:
                    agg_html = (
                        f'<tr class="agg-details-row" id="agg-details-{nid}" style="display: none;">'
                        '<td colspan="7" style="padding: 10px; background: var(--bg-tertiary);">'
                        '<div style="font-weight: bold; margin-bottom: 5px;">Aggressors:</div>'
                        '<table style="width: 100%; border-collapse: collapse; font-size: 9px; table-layout: fixed;">'
                        '<thead><tr><th style="width: 70%;">Agg Net</th><th style="width: 15%;">Width</th><th style="width: 15%;">Height</th></tr></thead>'
                        '<tbody>' + "".join(agg_rows) + '</tbody>'
                        '</table></td></tr>'
                    )

                pin_id = f"pin_{nid}"
                net_id = f"net_{nid}"
                pin_cell = (
                    f'<td class="point-cell"><div id="{pin_id}" class="point-text" title="{pin}">{pin}</div>'
                    f'<button type="button" class="point-toggle" data-target="{pin_id}" aria-expanded="false">展開</button></td>'
                )
                net_cell = (
                    f'<td class="point-cell"><div id="{net_id}" class="point-text" title="{net}">{net}</div>'
                    f'<button type="button" class="point-toggle" data-target="{net_id}" aria-expanded="false">展開</button></td>'
                )

                row_html_list.append(
                    "                    <tr>\n"
                    f"                        <td><a href=\"#\" onclick=\"toggleAggressors({nid}); return false;\" style=\"color: var(--accent-main); text-decoration: underline;\">{nid}</a></td>\n"
                    f"                        <td>{region}</td>\n"
                    f"                        {pin_cell}\n"
                    f"                        {net_cell}\n"
                    f"                        <td>{width}</td>\n"
                    f"                        <td>{height}</td>\n"
                    f"                        <td>{slack_val}</td>\n"
                    "                    </tr>\n"
                    f"{agg_html}"
                )
            control_html = """        <div class="level2-controls">
            <button type="button" id="toggle-all-points" class="point-toggle point-toggle-global" data-expanded="false">全部展開全文</button>
        </div>
"""
        else:
            row_html_list.append(
                """                    <tr>
                        <td colspan="7">No data.</td>
                    </tr>"""
            )
            control_html = ""

        css_path = "../../../../../../../style.css"
        js_path = "../../../../../../../js/sortTable.js"
        home_path = "../../../../../../../index.html"
        level1_path = "../../../../level1.html"

        def page_file_name(p_idx: int) -> str:
            return "level2_noise.html" if p_idx == 1 else f"level2_noise_p{p_idx:04d}.html"

        page_nav_html = ""
        if total_pages > 1:
            prev_href = page_file_name(page_idx - 1) if page_idx > 1 else ""
            next_href = page_file_name(page_idx + 1) if page_idx < total_pages else ""
            prev_link = f'<a href="{prev_href}">上一頁</a>' if prev_href else '<span class="disabled">上一頁</span>'
            next_link = f'<a href="{next_href}">下一頁</a>' if next_href else '<span class="disabled">下一頁</span>'
            page_nav_html = (
                f'        <div class="level2-pagination">'
                f'<span class="page-meta">第 {page_idx}/{total_pages} 頁 '
                f'(Rows {((page_idx - 1) * rows_per_page) + 1}-{min(total_rows, page_idx * rows_per_page)} / {total_rows})</span>'
                f'{prev_link}<span class="sep">|</span>{next_link}</div>\n'
            )

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{version_name} {mode_display} Level2</title>
    <link rel="stylesheet" href="{css_path}">
    <script src="{js_path}"></script>
        <style>
            .noise-level2-table {{ table-layout: fixed; width: 100%; font-size: 10px; }}
            .noise-level2-table th, .noise-level2-table td {{ vertical-align: top; }}
            .noise-level2-table th {{ text-transform: none; font-size: 10px; color: var(--text-main); }}
            .noise-level2-table th:nth-child(1) {{ width: 5%; }}
            .noise-level2-table th:nth-child(2) {{ width: 8%; }}
            .noise-level2-table th:nth-child(3) {{ width: 25%; }}
            .noise-level2-table th:nth-child(4) {{ width: 25%; }}
            .noise-level2-table th:nth-child(5) {{ width: 8%; }}
            .noise-level2-table th:nth-child(6) {{ width: 8%; }}
            .noise-level2-table th:nth-child(7) {{ width: 10%; }}
            .noise-level2-table td {{ font-size: 10px; white-space: normal; word-break: break-word; overflow-wrap: anywhere; }}
            .point-text {{ display: block; line-height: 1.35; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
            .point-text.is-expanded {{ white-space: normal; word-break: break-word; overflow-wrap: anywhere; overflow: visible; text-overflow: clip; }}
            .point-toggle {{ margin-top: 0.35rem; padding: 0.15rem 0.45rem; font-size: 10px; border: 1px solid var(--border-color); border-radius: 6px; background: var(--bg-tertiary); cursor: pointer; color: white !important; }}
            .agg-details-row th, .agg-details-row td {{ border: 1px solid var(--border-color); padding: 4px; }}
        </style>
</head>
<body>
    <nav class="breadcrumb">
        <a href="{home_path}">Home</a>
        <a href="{level1_path}">{version_name} DRV (Level1)</a>
        <span>{mode_display} / Block:{block_display} / View:{view_str}</span>
    </nav>
    <header>
        <h1>{version_name} {mode_display} Details</h1>
        <p>Block: {block_display} | View: {view_str}</p>
    </header>
    <section>
        <h2>Violations (Click NID to see Aggressors)</h2>
{control_html}
{page_nav_html}
        <div class="table-container">
            <table class="noise-level2-table">
                <thead>
                    <tr>
                        <th>NID</th>
                        <th>Region</th>
                        <th>Pin</th>
                        <th>Net</th>
                        <th>Width</th>
                        <th>Height</th>
                        <th>Slack (%)</th>
                    </tr>
                </thead>
                <tbody>
{chr(10).join(row_html_list)}
                </tbody>
            </table>
        </div>
{page_nav_html}
    </section>
    <script>
    function toggleAggressors(nid) {{
        const row = document.getElementById('agg-details-' + nid);
        if (row) {{
            row.style.display = (row.style.display === 'none') ? 'table-row' : 'none';
        }}
    }}
    (function () {{
        const textNodes = Array.from(document.querySelectorAll(".point-text"));
        const cellButtons = Array.from(document.querySelectorAll(".point-toggle[data-target]"));
        const globalButton = document.getElementById("toggle-all-points");
        function setExpanded(target, expand) {{
            if (!target) return;
            target.classList.toggle("is-expanded", expand);
            const button = document.querySelector('.point-toggle[data-target="' + target.id + '"]');
            if (button) {{
                button.setAttribute("aria-expanded", expand ? "true" : "false");
                button.textContent = expand ? "收合" : "展開";
            }}
        }}
        cellButtons.forEach((button) => {{
            button.addEventListener("click", () => {{
                const target = document.getElementById(button.getAttribute("data-target"));
                if (target) {{
                    setExpanded(target, !target.classList.contains("is-expanded"));
                }}
            }});
        }});
        if (globalButton) {{
            globalButton.addEventListener("click", () => {{
                const expandAll = globalButton.getAttribute("data-expanded") !== "true";
                textNodes.forEach((target) => setExpanded(target, expandAll));
                globalButton.setAttribute("data-expanded", expandAll ? "true" : "false");
                globalButton.textContent = expandAll ? "全部收合回1行" : "全部展開全文";
            }});
        }}
    }})();
    </script>
</body>
</html>
"""
        output_dir = os.path.join(
            self.output_dir,
            "python_proc",
            "reports",
            version_name,
            "drv_report",
            "level2_noise",
            mode,
            str(block_key).lower(),
            view_str,
        )
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, output_filename), "w", encoding="utf-8") as f:
            f.write(html)

    def _gen_drv_double_switch_si_level2_pages(self, cursor, version_name, version_id, dynamic_block_columns, sorted_views):
        rows_per_page = 5000
        block_keys = ["all"] + [block_key for _, block_key in dynamic_block_columns] + ["top"]
        dedup_block_keys = []
        for key in block_keys:
            key_lower = str(key).lower()
            if key_lower not in dedup_block_keys:
                dedup_block_keys.append(key_lower)

        for block_key in dedup_block_keys:
            for view_name in sorted_views:
                total_rows = self._count_drv_double_switch_rows(cursor, version_id, view_name, block_key)
                total_pages = max(1, (total_rows + rows_per_page - 1) // rows_per_page)

                for page_idx in range(1, total_pages + 1):
                    offset = (page_idx - 1) * rows_per_page
                    rows = [] if not total_rows else self._query_drv_double_switch_rows(
                        cursor, version_id, view_name, block_key, limit=rows_per_page, offset=offset
                    )
                    output_filename = "level2_double_switch.html" if page_idx == 1 else f"level2_double_switch_p{page_idx:04d}.html"
                    self._write_drv_double_switch_level2_html(
                        version_name=version_name,
                        block_key=block_key,
                        view_name=view_name,
                        rows=rows,
                        page_idx=page_idx,
                        total_pages=total_pages,
                        total_rows=total_rows,
                        rows_per_page=rows_per_page,
                        output_filename=output_filename
                    )

    def _count_drv_double_switch_rows(self, cursor, version_id, view_name, block_key):
        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())

        sql = f"""
            SELECT COUNT(*) FROM double_switch_si t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ? AND v.view_name = ?
            {block_clause}
        """
        cursor.execute(sql, params)
        result = cursor.fetchone()
        return result[0] if result else 0

    def _query_drv_double_switch_rows(self, cursor, version_id, view_name, block_key, limit, offset):
        params = [version_id, view_name]
        block_clause = ""
        if str(block_key).lower() != "all":
            block_clause = "AND COALESCE(LOWER(b.block_key), 'top') = ?"
            params.append(str(block_key).lower())
        params.extend([limit, offset])

        sql = f"""
            SELECT t.victim_net, t.switch_direction, t.actual_bump_height, t.required_bump_height, t.double_switch_slack FROM double_switch_si t
            JOIN view_info v ON t.view_id = v.view_id
            LEFT JOIN block_mapping b ON t.block_id = b.block_id
            WHERE t.version_id = ? AND v.view_name = ?
            {block_clause}
            ORDER BY t.id ASC LIMIT ? OFFSET ?
        """
        cursor.execute(sql, params)
        return cursor.fetchall()

    def _write_drv_double_switch_level2_html(self, version_name, block_key, view_name, rows, page_idx, total_pages, total_rows, rows_per_page, output_filename):
        view_str = self._format_view_id(view_name)
        block_display = str(block_key).upper()
        row_html_list = []
        
        for idx, row in enumerate(rows, start=((page_idx - 1) * rows_per_page) + 1):
            victim = html_lib.escape(str(row["victim_net"]))
            direction = html_lib.escape(str(row["switch_direction"]))
            actual = f"{row['actual_bump_height']:.4f}"
            required = f"{row['required_bump_height']:.4f}"
            slack = f"{row['double_switch_slack']:.4f}"
            
            row_id = f"row_{idx}"
            net_cell = (
                f'<td class="point-cell"><div id="{row_id}" class="point-text" title="{victim}">{victim}</div>'
                f'<button type="button" class="point-toggle" data-target="{row_id}" aria-expanded="false">展開</button></td>'
            )
            
            row_html_list.append(
                f"<tr><td>{idx}</td>{net_cell}<td>{direction}</td><td>{actual}</td><td>{required}</td><td>{slack}</td></tr>"
            )

        if not rows:
            row_html_list.append("<tr><td colspan='5'>No data available.</td></tr>")

        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>{version_name} Double Switch SI</title>
    <link rel="stylesheet" href="../../../../../../../style.css">
    <script src="../../../../../../../js/sortTable.js"></script>
    <style>
        .point-toggle {{ color: white !important; cursor: pointer; background: var(--bg-tertiary); border: 1px solid var(--border-color); border-radius: 4px; padding: 2px 5px; font-size: 10px; }}
        .point-text {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 400px; display: block; }}
        .point-text.is-expanded {{ white-space: normal; word-break: break-all; overflow: visible; }}
    </style>
</head>
<body>
    <nav class="breadcrumb">
        <a href="../../../../../../../index.html">Home</a>
        <a href="../../../../level1.html">{version_name} DRV</a>
        <span>Double Switch SI / Block:{block_display} / View:{view_name}</span>
    </nav>
    <header>
        <h1>Double Switch SI Details</h1>
        <p>Block: {block_display} | View: {view_name}</p>
    </header>
    <div class="level2-controls"><button id="toggle-all-points" class="point-toggle">全部展開全文</button></div>
    <div class="table-container">
        <table>
            <thead><tr><th>#</th><th>Victim Net</th><th>Direction</th><th>Actual Bump</th><th>Required Bump</th><th>Slack</th></tr></thead>
            <tbody>{"".join(row_html_list)}</tbody>
        </table>
    </div>
    <script>
    (function () {{
        const textNodes = Array.from(document.querySelectorAll(".point-text"));
        const cellButtons = Array.from(document.querySelectorAll(".point-toggle[data-target]"));
        const globalButton = document.getElementById("toggle-all-points");
        function setExpanded(target, expand) {{
            if (!target) return;
            target.classList.toggle("is-expanded", expand);
            const button = document.querySelector('.point-toggle[data-target="' + target.id + '"]');
            if (button) button.textContent = expand ? "收合" : "展開";
        }}
        cellButtons.forEach(btn => btn.onclick = () => setExpanded(document.getElementById(btn.dataset.target), !document.getElementById(btn.dataset.target).classList.contains("is-expanded")));
        if (globalButton) globalButton.onclick = () => {{
            const exp = globalButton.dataset.expanded !== "true";
            textNodes.forEach(t => setExpanded(t, exp));
            globalButton.dataset.expanded = exp ? "true" : "false";
            globalButton.textContent = exp ? "全部收合" : "全部展開全文";
        }};
    }})();
    </script>
</body>
</html>"""
        
        output_dir = os.path.join(self.output_dir, "python_proc", "reports", version_name, "drv_report", "level2_double_switch", "double_switch_si", str(block_key).lower(), view_str)
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, output_filename), "w", encoding="utf-8") as f:
            f.write(html)
