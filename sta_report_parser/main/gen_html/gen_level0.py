import os

class GenLevel0Mixin:
    def gen_level0_html(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT DISTINCT block_key FROM block_mapping WHERE LOWER(block_key) NOT IN ('all', 'top') ORDER BY block_key")
            dynamic_block_columns = [(row['block_key'].upper(), row['block_key'].lower()) for row in cursor.fetchall()]

            timing_headers = ["STA Version", "ALL"]
            timing_headers.extend([display_name for display_name, _ in dynamic_block_columns])
            timing_headers.append("TOP")
            timing_colspan = len(timing_headers)

            cursor.execute("SELECT version_id, version_name FROM basic_info ORDER BY version_name DESC")
            versions = cursor.fetchall()
            
            timing_rows = []
            drv_rows = []

            def build_timing_history_item():
                return {
                    "versions": [],
                    "setup_wns": [],
                    "hold_wns": [],
                    "setup_tns": [],
                    "hold_tns": [],
                    "setup_cnt": [],
                    "hold_cnt": [],
                }

            timing_history = { "ALL": build_timing_history_item(), "TOP": build_timing_history_item() }
            for display_name, _ in dynamic_block_columns:
                timing_history[display_name] = build_timing_history_item()

            drv_keys = [
                ("Capacitance", "cap_cnt"), 
                ("Min Pulse", "min_pulse_cnt"), 
                ("Noise (Src)", "ns_cnt"), 
                ("Noise (EP)", "ne_cnt"), 
                ("Double Switch SI", "ds_si_cnt"), 
                ("Clock Trans", "clk_trans_cnt"), 
                ("Data Trans", "data_trans_cnt"), 
                ("Forbidden Cell", "forbidden_cnt")
            ]
            drv_history = { k[0]: {"versions": [], "counts": []} for k in drv_keys }

            for version in versions:
                v_id = version['version_id']
                version_name = version['version_name']

                cursor.execute("""
                    SELECT b.block_key,
                           l1.setup_wns, l1.hold_wns,
                           l1.setup_tns, l1.hold_tns,
                           l1.setup_cnt, l1.hold_cnt
                    FROM level1_summary l1
                    JOIN block_mapping b ON l1.block_id = b.block_id
                    WHERE l1.version_id = ?
                """, (v_id,))
                
                rows = cursor.fetchall()
                if not rows:
                    continue
                    
                block_summary = {}
                for row in rows:
                    b_key = str(row['block_key']).lower()
                    if b_key not in block_summary:
                        block_summary[b_key] = {
                            "setup_wns": float(row['setup_wns'] or 0.0),
                            "hold_wns": float(row['hold_wns'] or 0.0),
                            "setup_tns": float(row['setup_tns'] or 0.0),
                            "hold_tns": float(row['hold_tns'] or 0.0),
                            "setup_cnt": int(row['setup_cnt'] or 0),
                            "hold_cnt": int(row['hold_cnt'] or 0),
                        }
                    else:
                        block_summary[b_key]["setup_wns"] = min(block_summary[b_key]["setup_wns"], float(row['setup_wns'] or 0.0))
                        block_summary[b_key]["hold_wns"] = min(block_summary[b_key]["hold_wns"], float(row['hold_wns'] or 0.0))
                        block_summary[b_key]["setup_tns"] += float(row['setup_tns'] or 0.0)
                        block_summary[b_key]["hold_tns"] += float(row['hold_tns'] or 0.0)
                        block_summary[b_key]["setup_cnt"] += int(row['setup_cnt'] or 0)
                        block_summary[b_key]["hold_cnt"] += int(row['hold_cnt'] or 0)

                zero_item = {
                    "setup_wns": 0.0,
                    "hold_wns": 0.0,
                    "setup_tns": 0.0,
                    "hold_tns": 0.0,
                    "setup_cnt": 0,
                    "hold_cnt": 0,
                }

                def get_metric_item(block_key):
                    return block_summary.get(str(block_key).lower(), zero_item)

                all_item = {
                    "setup_wns": min(v["setup_wns"] for v in block_summary.values()),
                    "hold_wns": min(v["hold_wns"] for v in block_summary.values()),
                    "setup_tns": sum(v["setup_tns"] for v in block_summary.values()),
                    "hold_tns": sum(v["hold_tns"] for v in block_summary.values()),
                    "setup_cnt": sum(v["setup_cnt"] for v in block_summary.values()),
                    "hold_cnt": sum(v["hold_cnt"] for v in block_summary.values()),
                } if block_summary else dict(zero_item)
                top_item = get_metric_item("top")

                row_cells = [
                    f'<td><a href="reports/{version_name}/sta_report/level1.html">{version_name}</a></td>',
                    f"<td>{self._format_slack_pair_cell(all_item['setup_wns'], all_item['hold_wns'])}</td>",
                ]
                for _, lookup_key in dynamic_block_columns:
                    blk_item = get_metric_item(lookup_key)
                    row_cells.append(f"<td>{self._format_slack_pair_cell(blk_item['setup_wns'], blk_item['hold_wns'])}</td>")
                row_cells.append(f"<td>{self._format_slack_pair_cell(top_item['setup_wns'], top_item['hold_wns'])}</td>")

                timing_rows.append(
                    "                    <tr>\n"
                    + "                        "
                    + "\n                        ".join(row_cells)
                    + "\n                    </tr>"
                )

                cursor.execute("SELECT COUNT(nid) FROM clock_transition WHERE version_id = ?", (v_id,))
                row_clk = cursor.fetchone()
                clk_trans_cnt = row_clk[0] if row_clk else 0

                cursor.execute("SELECT COUNT(nid) FROM data_transition WHERE version_id = ?", (v_id,))
                row_data = cursor.fetchone()
                data_trans_cnt = row_data[0] if row_data else 0

                cursor.execute("SELECT COUNT(cid) FROM capacitance WHERE version_id = ?", (v_id,))
                row_cap = cursor.fetchone()
                cap_cnt = row_cap[0] if row_cap else 0

                cursor.execute("SELECT COUNT(id) FROM min_pulse WHERE version_id = ?", (v_id,))
                row_min_pulse = cursor.fetchone()
                min_pulse_cnt = row_min_pulse[0] if row_min_pulse else 0

                cursor.execute("SELECT COUNT(nid) FROM noise WHERE version_id = ? AND mode = 'noise_at_source'", (v_id,))
                ns_cnt = cursor.fetchone()[0] or 0

                cursor.execute("SELECT COUNT(nid) FROM noise WHERE version_id = ? AND mode = 'noise_at_endpoint'", (v_id,))
                ne_cnt = cursor.fetchone()[0] or 0

                cursor.execute("SELECT COUNT(id) FROM double_switch_si WHERE version_id = ?", (v_id,))
                ds_si_cnt = cursor.fetchone()[0] or 0

                timing_history["ALL"]["versions"].append(version_name)
                timing_history["ALL"]["setup_wns"].append(all_item["setup_wns"])
                timing_history["ALL"]["hold_wns"].append(all_item["hold_wns"])
                timing_history["ALL"]["setup_tns"].append(all_item["setup_tns"])
                timing_history["ALL"]["hold_tns"].append(all_item["hold_tns"])
                timing_history["ALL"]["setup_cnt"].append(all_item["setup_cnt"])
                timing_history["ALL"]["hold_cnt"].append(all_item["hold_cnt"])

                timing_history["TOP"]["versions"].append(version_name)
                timing_history["TOP"]["setup_wns"].append(top_item["setup_wns"])
                timing_history["TOP"]["hold_wns"].append(top_item["hold_wns"])
                timing_history["TOP"]["setup_tns"].append(top_item["setup_tns"])
                timing_history["TOP"]["hold_tns"].append(top_item["hold_tns"])
                timing_history["TOP"]["setup_cnt"].append(top_item["setup_cnt"])
                timing_history["TOP"]["hold_cnt"].append(top_item["hold_cnt"])

                for display_name, lookup_key in dynamic_block_columns:
                    blk_item = get_metric_item(lookup_key)
                    timing_history[display_name]["versions"].append(version_name)
                    timing_history[display_name]["setup_wns"].append(blk_item["setup_wns"])
                    timing_history[display_name]["hold_wns"].append(blk_item["hold_wns"])
                    timing_history[display_name]["setup_tns"].append(blk_item["setup_tns"])
                    timing_history[display_name]["hold_tns"].append(blk_item["hold_tns"])
                    timing_history[display_name]["setup_cnt"].append(blk_item["setup_cnt"])
                    timing_history[display_name]["hold_cnt"].append(blk_item["hold_cnt"])

                drv_history["Capacitance"]["versions"].append(version_name)
                drv_history["Capacitance"]["counts"].append(cap_cnt)
                drv_history["Min Pulse"]["versions"].append(version_name)
                drv_history["Min Pulse"]["counts"].append(min_pulse_cnt)
                drv_history["Noise (Src)"]["versions"].append(version_name)
                drv_history["Noise (Src)"]["counts"].append(ns_cnt)
                drv_history["Noise (EP)"]["versions"].append(version_name)
                drv_history["Noise (EP)"]["counts"].append(ne_cnt)
                drv_history["Double Switch SI"]["versions"].append(version_name)
                drv_history["Double Switch SI"]["counts"].append(ds_si_cnt)
                drv_history["Clock Trans"]["versions"].append(version_name)
                drv_history["Clock Trans"]["counts"].append(clk_trans_cnt)
                drv_history["Data Trans"]["versions"].append(version_name)
                drv_history["Data Trans"]["counts"].append(data_trans_cnt)
                drv_history["Forbidden Cell"]["versions"].append(version_name)
                drv_history["Forbidden Cell"]["counts"].append(0)

                def format_cnt(cnt):
                    return f'<span class="{"fail" if cnt > 0 else "pass"}">{cnt}</span>'

                clk_trans_html = format_cnt(clk_trans_cnt)
                data_trans_html = format_cnt(data_trans_cnt)
                cap_html = format_cnt(cap_cnt)
                min_pulse_html = format_cnt(min_pulse_cnt)
                ns_html = format_cnt(ns_cnt)
                ne_html = format_cnt(ne_cnt)
                ds_si_html = format_cnt(ds_si_cnt)

                drv_rows.append(
                    f"""                    <tr>
                        <td><a href="reports/{version_name}/drv_report/level1.html">{version_name}</a></td>
                        <td>{cap_html}</td>
                        <td>{min_pulse_html}</td>
                        <td>{ns_html}</td>
                        <td>{ne_html}</td>
                        <td>{ds_si_html}</td>
                        <td>{clk_trans_html}</td>
                        <td>{data_trans_html}</td>
                        <td>{format_cnt(0)}</td>
                    </tr>"""
                )

            if not timing_rows:
                timing_rows.append(
                    f"""                    <tr>
                        <td colspan="{timing_colspan}">No parsed version data.</td>
                    </tr>"""
                )

            if not drv_rows:
                drv_rows.append(
                    """                    <tr>
                        <td colspan="9">No DRV data.</td>
                    </tr>"""
                )

            chart_icon_svg = '<svg class="chart-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" xmlns="http://www.w3.org/2000/svg"><rect width="24" height="24" rx="4" fill="#334155" stroke="none"/><path d="M6 18V12H9V18 M10 18V6H13V18 M14 18V9H17V18" stroke="#f8fafc" stroke-width="1.5"/><line x1="5" y1="19" x2="19" y2="19" stroke="#10b981" stroke-width="2"/></svg>'
            
            timing_header_html = ""
            for h in timing_headers:
                if h == "STA Version":
                    timing_header_html += f"                        <th>{h}</th>\n"
                else:
                    timing_header_html += f"                        <th>{h} <span onclick=\"openChartModal('{h}', 'timing')\">{chart_icon_svg}</span></th>\n"

            drv_header_html = "<th>STA Version</th>\n"
            for k, _ in drv_keys:
                drv_header_html += f"                        <th>{k} <span onclick=\"openChartModal('{k}', 'drv')\">{chart_icon_svg}</span></th>\n"

            html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>STA Summary Dashboard - LEVEL 0</title>
    <link rel="stylesheet" href="style.css">
    <script src="js/sortTable.js"></script>
    <script src="js/homeTable.js"></script>
</head>
<body>
    <div class="breadcrumb">
        <span>Home (Level 0)</span>
    </div>

    <header>
        <h1>STA Summary Dashboard</h1>
        <p>Overview of all Static Timing Analysis runs</p>
    </header>

    <section>
        <h2>Timing Report</h2>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
{timing_header_html}                    </tr>
                </thead>
                <tbody>
{''.join(timing_rows)}
                </tbody>
            </table>
        </div>
    </section>

    <section>
        <h2>DRV Report</h2>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
{drv_header_html}
                    </tr>
                </thead>
                <tbody>
{''.join(drv_rows)}
                </tbody>
            </table>
        </div>
    </section>
    </section>
"""

            import json
            js_script = """
    <!-- Chart Modal -->
    <div id="chartModal" class="modal" onclick="closeChartModal(event)">
        <div class="modal-content" onclick="event.stopPropagation()">
            <span class="close-btn" onclick="closeChartModal(event)">&times;</span>
            <h2 id="chartTitle" style="margin-bottom: 10px;">Historical Trend</h2>
            <div id="chartTabGroup" class="chart-tab-group">
                <button id="btnSetup" class="chart-tab-btn active" onclick="switchData('setup')">Setup</button>
                <button id="btnHold" class="chart-tab-btn" onclick="switchData('hold')">Hold</button>
            </div>
            
            <div style="width: 100%; display: flex; flex-direction: column; max-height: 70vh;">
                <div id="axisPanel" style="width: 100%;"></div>
                <div id="chartScroll" style="flex: 1; overflow-y: auto; width: 100%; overflow-x: hidden; border-top: 1px solid rgba(255,255,255,0.1); border-bottom: 1px solid rgba(255,255,255,0.1);">
                    <div id="chartInner" style="width: 100%;"><canvas id="chartMain"></canvas></div>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script>
        // 設定 Chart.js 預設為深色模式友善
        Chart.defaults.color = '#f8fafc';
        Chart.defaults.borderColor = 'rgba(255, 255, 255, 0.1)';
        Chart.defaults.font.family = "'Inter', system-ui, -apple-system, sans-serif";

        const timingHistory = __TIMING_JSON__;
        const drvHistory = __DRV_JSON__;
        
        let chartMainInst = null;
        let currentKey = '';
        let currentType = '';

        function formatMetricValue(metric, value) {
            const num = Number(value);
            if (!Number.isFinite(num)) return String(value);
            if (metric === 'cnt') return Math.round(num).toLocaleString('en-US');
            if (Math.abs(num - Math.round(num)) < 1e-9) return Math.round(num).toLocaleString('en-US');
            return num.toFixed(3).replace(/\.?0+$/, '');
        }

        function chooseNiceStep(maxValue, targetIntervals) {
            const rawStep = maxValue / targetIntervals;
            const baseSet = [1, 2, 3, 5];
            const exp = Math.floor(Math.log10(rawStep));
            let bestStep = rawStep;
            let bestScore = Infinity;

            for (let k = exp - 1; k <= exp + 1; k += 1) {
                const magnitude = Math.pow(10, k);
                for (const base of baseSet) {
                    const step = base * magnitude;
                    if (!Number.isFinite(step) || step <= 0) continue;
                    const intervals = Math.ceil(maxValue / step);
                    const score = Math.abs(intervals - targetIntervals);
                    if (score < bestScore || (score === bestScore && step > bestStep)) {
                        bestScore = score;
                        bestStep = step;
                    }
                }
            }
            return bestStep;
        }

        function renderDrvAxis(title, unit, maxValue) {
            const safeMaxValue = maxValue > 0 ? maxValue : 1;
            const step = chooseNiceStep(safeMaxValue, 5);
            const intervalCount = Math.max(1, Math.ceil(safeMaxValue / step));
            const xMax = intervalCount * step;
            const ticks = [];
            for (let i = 0; i <= intervalCount; i += 1) {
                ticks.push(Math.round(i * step).toLocaleString('en-US'));
            }
            document.getElementById('axisPanel').innerHTML =
                '<div style="margin-left: 160px; width: calc(100% - 160px); text-align: center; color: #e2e8f0; font-family: \\'Inter\\', system-ui, -apple-system, sans-serif; font-size: 12px; font-weight: 400; line-height: 1.2; margin-bottom: 12px;">' + title + ' (' + unit + ')</div>' +
                '<div style="margin-left: 160px; width: calc(100% - 160px); display: flex; justify-content: space-between; align-items: center; color: #f8fafc; font-family: \\'Inter\\', system-ui, -apple-system, sans-serif; font-size: 12px; line-height: 1; margin-bottom: 10px;">' +
                ticks.map(function(v) { return '<span>' + v + '</span>'; }).join('') +
                '</div>';
            return xMax;
        }

        function clearAxisPanel() {
            document.getElementById('axisPanel').innerHTML = '';
        }

        function createDrvChart(labels, rawData, color, title, unit) {
            if (chartMainInst) chartMainInst.destroy();

            const absData = rawData.map(function(v) { return Math.abs(Number(v) || 0); });
            const maxAbsValue = absData.length ? Math.max(...absData) : 0;
            const xMax = renderDrvAxis(title, unit, maxAbsValue);
            const innerHeight = Math.max(100, labels.length * 60);
            document.getElementById('chartInner').style.height = innerHeight + 'px';

            const yAxisCommon = {
                afterFit: function(scale) { scale.width = 160; },
                grid: { display: false }
            };

            const barValueLabelPlugin = {
                id: 'drvBarValueLabelPlugin',
                afterDatasetsDraw: function(chart) {
                    const meta = chart.getDatasetMeta(0);
                    const ctx = chart.ctx;
                    ctx.save();
                    ctx.fillStyle = '#f8fafc';
                    ctx.font = "12px 'Inter', system-ui, -apple-system, sans-serif";
                    ctx.textBaseline = 'middle';
                    meta.data.forEach(function(bar, idx) {
                        const label = formatMetricValue('cnt', rawData[idx]);
                        const textWidth = ctx.measureText(label).width;
                        const insideX = bar.x - 8;
                        const minInsideX = bar.base + textWidth + 8;
                        if (insideX >= minInsideX) {
                            ctx.textAlign = 'right';
                            ctx.fillText(label, insideX, bar.y);
                        } else {
                            ctx.textAlign = 'left';
                            ctx.fillText(label, bar.x + 6, bar.y);
                        }
                    });
                    ctx.restore();
                }
            };

            chartMainInst = new Chart(document.getElementById('chartMain').getContext('2d'), {
                type: 'bar',
                plugins: [barValueLabelPlugin],
                data: {
                    labels: labels,
                    datasets: [{
                        data: absData,
                        backgroundColor: color,
                        maxBarThickness: 25,
                        borderRadius: 4
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    indexAxis: 'y',
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            enabled: true,
                            callbacks: {
                                label: function(ctx) {
                                    return 'Value: ' + formatMetricValue('cnt', rawData[ctx.dataIndex]) + ' ' + unit;
                                }
                            }
                        }
                    },
                    scales: {
                        x: { display: false, min: 0, max: xMax },
                        y: { ...yAxisCommon }
                    }
                }
            });
        }

        function createTimingChart(labels, modeData, modeKey) {
            if (chartMainInst) chartMainInst.destroy();
            clearAxisPanel();

            const wnsValues = (modeData.wns || []).map(function(v) { return Number(v) || 0; });
            const tnsValues = (modeData.tns || []).map(function(v) { return Number(v) || 0; });
            const cntValues = (modeData.cnt || []).map(function(v) { return Number(v) || 0; });

            const maxWns = Math.max(1, ...wnsValues.map(function(v) { return Math.abs(v); }));
            const maxTns = Math.max(1, ...tnsValues.map(function(v) { return Math.abs(v); }));
            const maxCnt = Math.max(1, ...cntValues.map(function(v) { return Math.abs(v); }));

            const wnsColor = modeKey === 'setup' ? '#ef4444' : '#10b981';
            const tnsColor = '#06b6d4';
            const cntColor = '#f59e0b';

            const flatLabels = [];
            const flatValues = [];
            const flatRaw = [];
            const flatMetric = [];
            const flatColor = [];
            const versionTextByIndex = [];

            for (let i = 0; i < labels.length; i += 1) {
                const versionName = labels[i];
                flatLabels.push('');
                flatValues.push((Math.abs(wnsValues[i] || 0) / maxWns) * 100);
                flatRaw.push(wnsValues[i] || 0);
                flatMetric.push('wns');
                flatColor.push(wnsColor);
                versionTextByIndex.push('');

                flatLabels.push('');
                flatValues.push((Math.abs(tnsValues[i] || 0) / maxTns) * 100);
                flatRaw.push(tnsValues[i] || 0);
                flatMetric.push('tns');
                flatColor.push(tnsColor);
                versionTextByIndex.push(versionName);

                flatLabels.push('');
                flatValues.push((Math.abs(cntValues[i] || 0) / maxCnt) * 100);
                flatRaw.push(cntValues[i] || 0);
                flatMetric.push('cnt');
                flatColor.push(cntColor);
                versionTextByIndex.push('');
            }

            const innerHeight = Math.max(140, labels.length * 110);
            document.getElementById('chartInner').style.height = innerHeight + 'px';

            const yAxisCommon = {
                afterFit: function(scale) { scale.width = 280; },
                grid: { display: false },
                ticks: { display: false }
            };

            const timingValueLabelPlugin = {
                id: 'timingValueLabelPlugin',
                afterDatasetsDraw: function(chart) {
                    const meta = chart.getDatasetMeta(0);
                    const yScale = chart.scales.y;
                    const ctx = chart.ctx;
                    const metricX = chart.chartArea.left - 14;
                    const versionX = yScale.left + 8;
                    ctx.save();
                    ctx.fillStyle = '#f8fafc';
                    ctx.font = "12px 'Inter', system-ui, -apple-system, sans-serif";
                    ctx.textBaseline = 'middle';
                    meta.data.forEach(function(bar, idx) {
                        const metric = flatMetric[idx];
                        const label = metric + ' ' + formatMetricValue(metric, flatRaw[idx]);
                        const textWidth = ctx.measureText(label).width;
                        const insideX = bar.x - 8;
                        const minInsideX = bar.base + textWidth + 8;
                        if (insideX >= minInsideX) {
                            ctx.textAlign = 'right';
                            ctx.fillText(label, insideX, bar.y);
                        } else {
                            ctx.textAlign = 'left';
                            ctx.fillText(label, bar.x + 6, bar.y);
                        }

                        // Draw metric tag in its own column (separate from version text).
                        ctx.textAlign = 'right';
                        ctx.fillText(metric, metricX, bar.y);

                        // Draw version only on the middle (tns) row.
                        const versionText = versionTextByIndex[idx];
                        if (versionText) {
                            ctx.textAlign = 'left';
                            ctx.fillText(versionText, versionX, bar.y);
                        }
                    });
                    ctx.restore();
                }
            };

            chartMainInst = new Chart(document.getElementById('chartMain').getContext('2d'), {
                type: 'bar',
                plugins: [timingValueLabelPlugin],
                data: {
                    labels: flatLabels,
                    datasets: [{
                        data: flatValues,
                        backgroundColor: flatColor,
                        maxBarThickness: 18,
                        borderRadius: 4
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    indexAxis: 'y',
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            enabled: true,
                            callbacks: {
                                label: function(ctx) {
                                    const metric = flatMetric[ctx.dataIndex];
                                    return metric + ': ' + formatMetricValue(metric, flatRaw[ctx.dataIndex]);
                                }
                            }
                        }
                    },
                    scales: {
                        x: { display: false, min: 0, max: 100 },
                        y: { ...yAxisCommon }
                    }
                }
            });
        }

        function switchData(tab) {
            if (tab === 'setup') {
                document.getElementById('btnSetup').classList.add('active');
                document.getElementById('btnHold').classList.remove('active');
            } else {
                document.getElementById('btnSetup').classList.remove('active');
                document.getElementById('btnHold').classList.add('active');
            }

            const data = timingHistory[currentKey];
            if (!data) return;
            const modeData = tab === 'setup'
                ? { wns: data.setup_wns, tns: data.setup_tns, cnt: data.setup_cnt }
                : { wns: data.hold_wns, tns: data.hold_tns, cnt: data.hold_cnt };
            createTimingChart(data.versions, modeData, tab);
        }

        function openChartModal(key, type) {
            document.getElementById('chartModal').style.display = 'flex';
            document.getElementById('chartTitle').innerText = key + " - Historical Trend";
            currentKey = key;
            currentType = type;

            if (type === 'timing') {
                document.getElementById('chartTabGroup').style.display = 'block';
                switchData('setup');
            } else {
                document.getElementById('chartTabGroup').style.display = 'none';
                const data = drvHistory[key];
                createDrvChart(data.versions, data.counts, '#f59e0b', 'Violation Count', 'Count');
            }
        }

        function closeChartModal(e) {
            document.getElementById('chartModal').style.display = 'none';
        }
    </script>
</body>
</html>
"""
            js_script = js_script.replace("__TIMING_JSON__", json.dumps(timing_history))
            js_script = js_script.replace("__DRV_JSON__", json.dumps(drv_history))
            html += js_script

            output_path = os.path.join(self.output_dir, "python_proc", "index.html")
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(html)
