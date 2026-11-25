from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView, USER_ROLE


class Level1View(BaseReportView):
    def __init__(self, repository, version_id: int, parent=None):
        super().__init__(repository, parent)
        self.version_id = int(version_id)
        self.data = self.repository.get_level1_data(self.version_id)
        self.add_header(
            f"{self.data.version.version_name} Timing Level1",
            "WNS / TNS / CNT per block. Click a value to expand per-view values in the same cell.",
        )
        for metric_type, section_title in (
            ("wns", "WNS (Worst Negative Slack)"),
            ("tns", "TNS (Total Negative Slack)"),
            ("cnt", "Violation Count"),
        ):
            self._build_metric_table(metric_type, section_title)

    def _build_metric_table(self, metric_type: str, section_title: str) -> None:
        self.add_section_title(section_title)
        table = self.make_table(
            self.data.headers,
            column_weights=[0.8] + [1.0] * (len(self.data.headers) - 1),
        )
        rows = self.data.metric_tables[metric_type]
        table.setRowCount(len(rows))

        for row_idx, row in enumerate(rows):
            mode_label = row.mode.capitalize()
            table.setItem(
                row_idx,
                0,
                self.make_table_item(
                    mode_label,
                    payload={
                        "version_id": self.version_id,
                        "mode": row.mode,
                        "block_key": "all",
                    },
                ),
            )
            for col_idx, block_key in enumerate(self.data.block_keys, start=1):
                value = row.values[block_key]
                payload = {
                    "version_id": self.version_id,
                    "mode": row.mode,
                    "block_key": block_key,
                }
                table.setItem(row_idx, col_idx, self.make_table_item("", payload=payload))
                table.setCellWidget(
                    row_idx,
                    col_idx,
                    self._build_expandable_metric_cell(
                        table,
                        row_idx,
                        metric_type,
                        value.value,
                        value.status,
                        payload,
                    ),
                )

        table.apply_column_widths()
        self.add_table(table)
        table.resizeRowsToContents()

    def _open_level2(self, item: QtWidgets.QTableWidgetItem) -> None:
        payload = item.data(USER_ROLE)
        if not payload:
            return
        self.navigate_requested.emit("level2", payload)

    def _build_expandable_metric_cell(
        self,
        table: QtWidgets.QTableWidget,
        row_idx: int,
        metric_type: str,
        value: float,
        status: str,
        payload: dict,
    ) -> QtWidgets.QWidget:
        container = QtWidgets.QWidget()
        container.setObjectName("level1MetricCell")
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(2)

        main_button = AnimatedButton(
            self.repository.format_metric(value, metric_type)
        )
        main_button.setObjectName("level1MetricMain")
        main_button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        main_button.setFlat(True)
        main_button.setStyleSheet(self._metric_button_style(status, bold=True))
        layout.addWidget(main_button, 0, QtCore.Qt.AlignmentFlag.AlignLeft)

        detail_container = QtWidgets.QWidget(container)
        detail_container.setObjectName("level1MetricDetail")
        detail_layout = QtWidgets.QVBoxLayout(detail_container)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(0)
        detail_container.setVisible(False)
        layout.addWidget(detail_container)

        metrics = self.repository.get_level1_view_metrics(
            self.version_id,
            payload["block_key"],
            payload["mode"],
            metric_type,
        )
        for metric in metrics:
            row_payload = {
                "version_id": metric.version_id,
                "mode": metric.mode,
                "block_key": metric.block_key,
                "view_id": metric.view_id,
            }
            detail_button = AnimatedButton(
                f"{metric.view_label}: "
                f"{self.repository.format_metric(metric.value, metric.metric_type)}"
            )
            detail_button.setObjectName("level1MetricView")
            detail_button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
            detail_button.setFlat(True)
            detail_button.setStyleSheet(self._metric_button_style(metric.status))
            detail_button.clicked.connect(
                lambda _checked=False, route_payload=row_payload: self.navigate_requested.emit(
                    "level2",
                    route_payload,
                )
            )
            detail_layout.addWidget(
                detail_button,
                0,
                QtCore.Qt.AlignmentFlag.AlignLeft,
            )

        def toggle_details() -> None:
            detail_container.setVisible(detail_container.isHidden())
            table.resizeRowToContents(row_idx)

        main_button.clicked.connect(toggle_details)
        return container

    @staticmethod
    def _metric_button_style(status: str, bold: bool = False) -> str:
        color = {
            "fail": "#ff3b4f",
            "pass": "#10b981",
        }.get(status, "#f8fafc")
        weight = "700" if bold else "500"
        hover_bg = "rgba(56, 189, 248, 0.16)" if not bold else "rgba(248, 250, 252, 0.08)"
        return (
            "QPushButton {"
            "background: transparent;"
            "border: 0;"
            "border-radius: 3px;"
            "padding: 1px 3px;"
            f"color: {color};"
            f"font-weight: {weight};"
            "text-align: left;"
            "}"
            "QPushButton:hover {"
            "text-decoration: underline;"
            f"background: {hover_bg};"
            "}"
        )
