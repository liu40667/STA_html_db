from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from ..models import DrvLevel1Cell
from .base import AnimatedButton, BaseReportView


class DrvLevel1View(BaseReportView):
    def __init__(self, repository, version_id: int, parent=None):
        super().__init__(repository, parent)
        self.version_id = int(version_id)
        self.data = self.repository.get_drv_level1_data(self.version_id)
        self.add_header(
            f"{self.data.version.version_name} DRV Level1",
            "Design rule violation count by block and view.",
        )
        self._build_table()

    def _build_table(self) -> None:
        table = self.make_table(
            self.data.headers,
            column_weights=[0.9] + [1.0] * (len(self.data.headers) - 1),
        )
        table.setObjectName("drvLevel1Table")
        table.setRowCount(len(self.data.rows))

        for row_idx, row in enumerate(self.data.rows):
            table.setItem(row_idx, 0, self.make_table_item(row.metric_label))
            for col_idx, block_key in enumerate(self.data.block_keys, start=1):
                cell = row.cells[block_key]
                payload = {
                    "version_id": self.version_id,
                    "metric_key": cell.detail_metric_key,
                    "block_key": block_key,
                }
                table.setItem(
                    row_idx,
                    col_idx,
                    self.make_table_item(
                        str(cell.value),
                        status="fail" if cell.value > 0 else "pass",
                        payload=payload if cell.detail_metric_key else None,
                    ),
                )
                table.setCellWidget(
                    row_idx,
                    col_idx,
                    self._build_metric_cell(table, row_idx, cell),
                )

        table.apply_column_widths()
        self.add_table(table)
        table.resizeRowsToContents()

    def _build_metric_cell(
        self,
        table: QtWidgets.QTableWidget,
        row_idx: int,
        cell: DrvLevel1Cell,
    ) -> QtWidgets.QWidget:
        container = QtWidgets.QWidget()
        container.setObjectName("drvLevel1MetricCell")
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(2)

        main_button = AnimatedButton(str(cell.value))
        main_button.setObjectName("drvLevel1MetricMain")
        main_button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        main_button.setFlat(True)
        main_button.setStyleSheet(self._metric_button_style(cell.value, bold=True))
        layout.addWidget(main_button, 0, QtCore.Qt.AlignmentFlag.AlignLeft)

        detail_container = QtWidgets.QWidget(container)
        detail_container.setObjectName("drvLevel1MetricDetail")
        detail_layout = QtWidgets.QVBoxLayout(detail_container)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(0)
        detail_container.setVisible(False)
        layout.addWidget(detail_container)

        for view_value in cell.view_values:
            detail_button = AnimatedButton(f"{view_value.view_label}: {view_value.value}")
            detail_button.setObjectName("drvLevel1MetricView")
            detail_button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
            detail_button.setFlat(True)
            detail_button.setStyleSheet(self._metric_button_style(view_value.value))
            if cell.detail_metric_key:
                detail_button.clicked.connect(
                    lambda _checked=False, route_payload={
                        "version_id": self.version_id,
                        "metric_key": cell.detail_metric_key,
                        "block_key": cell.block_key,
                        "view_id": view_value.view_id,
                    }: self.navigate_requested.emit("drv_level2", route_payload)
                )
            else:
                detail_button.setEnabled(False)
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
    def _metric_button_style(value: int, bold: bool = False) -> str:
        color = "#ff3b4f" if int(value or 0) > 0 else "#10b981"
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
