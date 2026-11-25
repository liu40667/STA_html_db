from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView, ChartHeaderView, USER_ROLE
from .chart_dialog import SummaryChartDialog


class HomeView(BaseReportView):
    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.data = self.repository.get_home_data()
        self.add_header(
            "STA Summary Home",
            "Timing report and DRV violations from the selected database.",
        )
        self._build_timing_table()
        self._build_drv_table()

    def _build_timing_table(self) -> None:
        self.add_section_title("Timing Report")
        table = self.make_table(
            self.data.timing_headers,
            column_weights=[1.15] + [1.0] * (len(self.data.timing_headers) - 1),
        )
        self._attach_chart_headers(table, self.data.timing_headers, "timing")
        table.setRowCount(len(self.data.timing_rows))

        for row_idx, row in enumerate(self.data.timing_rows):
            version_payload = {
                "version_id": row.version.version_id,
                "version_name": row.version.version_name,
            }
            table.setItem(row_idx, 0, self.make_table_item("", payload=version_payload))
            table.setCellWidget(
                row_idx,
                0,
                self._build_version_link(row.version.version_name, version_payload),
            )
            for col_idx, header in enumerate(self.data.timing_headers[1:], start=1):
                metrics = row.cells.get(header, {})
                setup = metrics.get("setup_wns", 0.0)
                hold = metrics.get("hold_wns", 0.0)
                text = f"{setup:.4f} / {hold:.4f}"
                status = "fail" if setup < 0 or hold < 0 else "pass"
                table.setItem(
                    row_idx,
                    col_idx,
                    self.make_table_item(text, status=status, payload=version_payload),
                )

        table.apply_column_widths()
        self.add_table(table)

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
