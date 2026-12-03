from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView, ChartHeaderView, USER_ROLE
from .chart_dialog import SummaryChartDialog
from .home_timing import BASIC_GROUPS, TimingCell, LoadDetails


class HomeView(BaseReportView):
    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.data = self.repository.get_home_data()
        self.add_header(
            "STA Summary Home",
            "Timing report and DRV violations from the selected database.",
        )
        skip_button = AnimatedButton("Skip Path")
        skip_button.setObjectName("homeSkipPath")
        skip_button.clicked.connect(lambda: self.navigate_requested.emit("skip_error", {}))
        self.root_layout.addWidget(skip_button, 0, QtCore.Qt.AlignmentFlag.AlignRight)
        self._build_timing_table()
        self._build_drv_table()

    def _build_timing_table(self) -> None:
        self.add_section_title("Timing Report")
        table = QtWidgets.QTableWidget(self)
        self.timing_table = table
        table.setStyleSheet("QTableWidget::item {padding:0;} QTableWidget {background:#202a40;}")
        table.setColumnCount(len(self.data.timing_headers))
        table.setHorizontalHeaderLabels(self.data.timing_headers)
        table.setRowCount(len(self.data.timing_rows))
        table.verticalHeader().hide()
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        table.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._attach_chart_headers(table, self.data.timing_headers, "timing")
        table.horizontalHeader().setMinimumSectionSize(40)
        table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Fixed)
        self._cells = {}
        self._jobs = {}
        self._group_requests = {}
        self._block_requests = {}
        self._resizing = False
        for row_idx, row in enumerate(self.data.timing_rows):
            payload = {"version_id": row.version.version_id, "version_name": row.version.version_name}
            table.setItem(row_idx, 0, self.make_table_item("", payload=payload))
            table.setCellWidget(row_idx, 0, self._build_version_link(row.version.version_name, payload))
            for col_idx, block_key in enumerate(self.data.timing_block_keys, 1):
                metrics = row.cells.get(self.data.timing_headers[col_idx], {})
                key = (row.version.version_id, block_key)
                cell = TimingCell(key, metrics, table)
                cell.toggled.connect(self._toggle_home_cell)
                self._cells[key] = (row_idx, col_idx, cell)
                table.setCellWidget(row_idx, col_idx, cell)
        table.horizontalHeader().sectionResized.connect(self._block_resized)
        self.add_table(table)
        self.root_layout.setStretchFactor(table, 3)
        self._sync_home_widths()

    def _toggle_home_cell(self, cell):
        if cell.opened and cell.detail is None and not cell.loading:
            cell.loading = True
            cell.message.setText("載入中…")
            job = LoadDetails(self.repository, cell.key)
            job.signals.finished.connect(self._home_details_loaded)
            self._jobs[cell.key] = job
            QtCore.QThreadPool.globalInstance().start(job)
        self._sync_home_widths()

    @QtCore.Slot(object, object, str)
    def _home_details_loaded(self, key, records, error):
        self._jobs.pop(key, None)
        cell = self._cells[key][2]
        cell.loading = False
        if error:
            cell.message.setText(error)
            cell.message.setVisible(cell.opened)
        else:
            cell.set_records(records)
            if cell.detail:
                cell.detail.group_resized.connect(self._group_resized)
                cell.detail.metric_activated.connect(
                    lambda record, version_id=key[0], block_key=key[1]: self._open_home_level2(
                        record, version_id, block_key
                    )
                )
        self._sync_home_widths()

    def _open_home_level2(self, record, version_id, block_key):
        self.navigate_requested.emit(
            "level2",
            {
                "version_id": version_id,
                "block_key": block_key,
                "mode": record.mode,
                "view_id": record.view_id,
                "path_group": record.path_group,
            },
        )

    def _group_resized(self, group, width):
        if not self._resizing:
            self._group_requests[group] = width
            self._sync_home_widths()

    def _block_resized(self, column, old, width):
        if not self._resizing and column:
            self._block_requests[column] = width
            self._sync_home_widths()

    def _sync_home_widths(self):
        if self._resizing:
            return
        self._resizing = True
        try:
            widths = {group:104 for group in BASIC_GROUPS}
            for _, _, cell in self._cells.values():
                if cell.opened and cell.detail:
                    for group, width in cell.detail.required_widths().items():
                        widths[group] = max(widths.get(group, 0), width)
            for group in widths:
                widths[group] = max(widths[group], self._group_requests.get(group,0))
            table = self.timing_table
            table.setColumnWidth(0,190)
            for column in range(1,table.columnCount()):
                cells = [cell for _, col, cell in self._cells.values() if col == column]
                baseline = max([190] + [cell.label.sizeHint().width()+28 for cell in cells])
                opened = [cell for cell in cells if cell.opened]
                width = baseline
                if opened:
                    width = max(baseline, self._block_requests.get(column,0),
                                60+sum(widths[group] for group in BASIC_GROUPS)+4+
                                max(self.style().pixelMetric(QtWidgets.QStyle.PixelMetric.PM_ScrollBarExtent),
                                    max([0]+[c.detail.verticalScrollBar().sizeHint().width() for c in opened if c.detail])))
                table.setColumnWidth(column,width)
            for _, _, cell in self._cells.values():
                if cell.detail:
                    # Hidden tables also get the same widths for the next opening.
                    cell.detail.apply_widths({g:widths.get(g,104) for g in cell.detail.model().groups})
            for row in range(table.rowCount()):
                heights = [cell.preferred_height() for r, _, cell in self._cells.values() if r == row]
                table.setRowHeight(row,max([36]+heights))
        finally:
            self._resizing = False

    def _build_drv_table(self) -> None:
        self.add_section_title("DRV Home")
        table = self.make_table(
            self.data.drv_headers,
            column_weights=[1.25] + [0.9] * (len(self.data.drv_headers) - 1),
        )
        self._attach_chart_headers(table, self.data.drv_headers, "drv")
        table.setRowCount(len(self.data.drv_rows))

        for row_idx, row in enumerate(self.data.drv_rows):
            version_payload = {
                "version_id": row.version.version_id,
                "version_name": row.version.version_name,
            }
            table.setItem(row_idx, 0, self.make_table_item("", payload=version_payload))
            table.setCellWidget(
                row_idx,
                0,
                self._build_drv_version_link(row.version.version_name, version_payload),
            )
            for col_idx, header in enumerate(self.data.drv_headers[1:], start=1):
                count = int(row.counts.get(header, 0))
                status = "fail" if count > 0 else "pass"
                metric_key = self.repository.drv_metric_key_for_header(header)
                payload = None
                if metric_key:
                    payload = {
                        "version_id": row.version.version_id,
                        "metric_key": metric_key,
                    }
                if payload and count > 0:
                    table.setItem(
                        row_idx,
                        col_idx,
                        self.make_table_item("", payload=payload),
                    )
                    table.setCellWidget(
                        row_idx,
                        col_idx,
                        self._build_drv_count_link(str(count), status, payload),
                    )
                else:
                    table.setItem(
                        row_idx,
                        col_idx,
                        self.make_table_item(str(count), status=status, payload=payload),
                    )

        table.apply_column_widths()
        self.add_table(table)

    def _open_level1(self, item: QtWidgets.QTableWidgetItem) -> None:
        payload = item.data(USER_ROLE)
        if not payload:
            return
        self.navigate_requested.emit("level1", {"version_id": payload["version_id"]})

    def _build_version_link(self, text: str, payload: dict) -> QtWidgets.QPushButton:
        button = AnimatedButton(text)
        button.setObjectName("homeVersionLink")
        button.setFlat(True)
        button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        button.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: 0;
                border-radius: 3px;
                color: #f8fafc;
                font-weight: 700;
                padding: 1px 3px;
                text-align: left;
            }
            QPushButton:hover {
                color: #38bdf8;
                text-decoration: underline;
                background: rgba(56, 189, 248, 0.16);
            }
            """
        )
        button.clicked.connect(
            lambda _checked=False, version_id=payload["version_id"]: self.navigate_requested.emit(
                "level1",
                {"version_id": version_id},
            )
        )
        return button

    def _build_drv_version_link(self, text: str, payload: dict) -> QtWidgets.QPushButton:
        button = AnimatedButton(text)
        button.setObjectName("homeDrvVersionLink")
        button.setFlat(True)
        button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        button.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: 0;
                border-radius: 3px;
                color: #f8fafc;
                font-weight: 700;
                padding: 1px 3px;
                text-align: left;
            }
            QPushButton:hover {
                color: #38bdf8;
                text-decoration: underline;
                background: rgba(56, 189, 248, 0.16);
            }
            """
        )
        button.clicked.connect(
            lambda _checked=False, version_id=payload["version_id"]: self.navigate_requested.emit(
                "drv_level1",
                {"version_id": version_id},
            )
        )
        return button

    def _build_drv_count_link(
        self,
        text: str,
        status: str,
        payload: dict,
    ) -> QtWidgets.QPushButton:
        button = AnimatedButton(text)
        button.setObjectName("homeDrvCountLink")
        button.setFlat(True)
        button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        button.setStyleSheet(
            self._count_button_style("#ff3b4f" if status == "fail" else "#10b981")
        )
        button.clicked.connect(
            lambda _checked=False, route_payload=dict(payload): self.navigate_requested.emit(
                "drv_level2",
                route_payload,
            )
        )
        return button

    @staticmethod
    def _count_button_style(color: str) -> str:
        return (
            "QPushButton {"
            "background: transparent;"
            "border: 0;"
            "border-radius: 3px;"
            "padding: 1px 3px;"
            f"color: {color};"
            "font-weight: 700;"
            "text-align: left;"
            "}"
            "QPushButton:hover {"
            "text-decoration: underline;"
            "background: rgba(56, 189, 248, 0.16);"
            "}"
        )

    def _attach_chart_headers(
        self,
        table: QtWidgets.QTableWidget,
        headers: list[str],
        chart_type: str,
    ) -> None:
        chart_header = ChartHeaderView(QtCore.Qt.Orientation.Horizontal, table)
        chart_header.set_chart_sections(range(1, len(headers)))
        chart_header.setStretchLastSection(False)
        chart_header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        chart_header.setMinimumHeight(48)
        chart_header.chart_requested.connect(
            lambda section, headers=headers, chart_type=chart_type: self._open_chart_from_header(
                headers,
                chart_type,
                section,
            )
        )
        table.setHorizontalHeader(chart_header)

        for col_idx, header in enumerate(headers):
            table.setHorizontalHeaderItem(col_idx, QtWidgets.QTableWidgetItem(header))

    def _open_chart_from_header(
        self,
        headers: list[str],
        chart_type: str,
        section: int,
    ) -> None:
        if section <= 0 or section >= len(headers):
            return
        self._open_chart(headers[section], chart_type)

    def _open_chart(self, key: str, chart_type: str) -> None:
        dialog = SummaryChartDialog(f"{key} - Historical Trend", self)
        if chart_type == "timing":
            dialog.set_timing_data(key, self._timing_chart_rows(key))
        else:
            dialog.set_drv_data(key, self._drv_chart_rows(key))
        dialog.exec()

    def _timing_chart_rows(self, key: str) -> list[dict]:
        rows = []
        for row in self.data.timing_rows:
            metrics = row.cells.get(key, {})
            rows.append(
                {
                    "version": row.version.version_name,
                    "setup_wns": float(metrics.get("setup_wns", 0.0)),
                    "hold_wns": float(metrics.get("hold_wns", 0.0)),
                    "setup_tns": float(metrics.get("setup_tns", 0.0)),
                    "hold_tns": float(metrics.get("hold_tns", 0.0)),
                    "setup_cnt": float(metrics.get("setup_cnt", 0)),
                    "hold_cnt": float(metrics.get("hold_cnt", 0)),
                }
            )
        return rows

    def _drv_chart_rows(self, key: str) -> list[dict]:
        return [
            {
                "version": row.version.version_name,
                "count": int(row.counts.get(key, 0)),
            }
            for row in self.data.drv_rows
        ]
