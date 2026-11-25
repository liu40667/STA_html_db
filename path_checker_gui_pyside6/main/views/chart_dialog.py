from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton


@dataclass(frozen=True)
class ChartBar:
    version: str
    metric: str
    value: float
    scale_value: float
    color: QtGui.QColor


class BarChartWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._bars: List[ChartBar] = []
        self._left_width = 240
        self._right_padding = 90
        self._bar_height = 18
        self._row_gap = 14
        self._version_line_height = 26
        self.setMinimumWidth(700)

    def set_bars(self, bars: Iterable[ChartBar]) -> None:
        self._bars = list(bars)
        version_count = sum(1 for bar in self._bars if bar.version)
        height = max(
            180,
            42
            + len(self._bars) * (self._bar_height + self._row_gap)
            + version_count * self._version_line_height,
        )
        self.setMinimumHeight(height)
        self.updateGeometry()
        self.update()

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor("#111827"))

        if not self._bars:
            painter.setPen(QtGui.QColor("#94a3b8"))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "No chart data.")
            return

        max_scale = max(1.0, max(abs(bar.scale_value) for bar in self._bars))
        chart_left = self._left_width
        chart_right = max(chart_left + 1, self.width() - self._right_padding)
        chart_width = chart_right - chart_left

        grid_pen = QtGui.QPen(QtGui.QColor("#334155"))
        grid_pen.setWidth(1)
        painter.setPen(grid_pen)
        for tick in range(0, 6):
            x = chart_left + int(chart_width * tick / 5)
            painter.drawLine(x, 18, x, self.height() - 18)

        font = painter.font()
        font.setPointSize(10)
        painter.setFont(font)
        y = 34
        current_version = None
        for bar in self._bars:
            if bar.version and bar.version != current_version:
                current_version = bar.version
                painter.setPen(QtGui.QColor("#f8fafc"))
                painter.drawText(10, y + 11, bar.version)
                y += self._version_line_height

            painter.setPen(QtGui.QColor("#cbd5e1"))
            painter.drawText(145, y + 11, bar.metric)

            length = int(chart_width * abs(bar.scale_value) / max_scale)
            rect = QtCore.QRect(chart_left, y, max(2, length), self._bar_height)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(bar.color)
            painter.drawRoundedRect(rect, 4, 4)

            label = self._format_value(bar.metric, bar.value)
            painter.setPen(QtGui.QColor("#f8fafc"))
            label_x = rect.right() + 8
            if rect.width() > 90:
                label_x = rect.right() - 82
            painter.drawText(label_x, y + 12, label)
            y += self._bar_height + self._row_gap

    @staticmethod
    def _format_value(metric: str, value: float) -> str:
        if metric == "cnt":
            return f"{int(round(value)):,}"
        return f"{value:.4f}"


class SummaryChartDialog(QtWidgets.QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(860, 560)
        self.setModal(False)
        self._timing_payload = None
        self._drv_payload = None

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.title_label = QtWidgets.QLabel(title)
        self.title_label.setObjectName("pageTitle")
        layout.addWidget(self.title_label)

        self.tab_layout = QtWidgets.QHBoxLayout()
        self.setup_button = AnimatedButton("Setup")
        self.hold_button = AnimatedButton("Hold")
        self.setup_button.setCheckable(True)
        self.hold_button.setCheckable(True)
        self.setup_button.setChecked(True)
        self.tab_layout.addWidget(self.setup_button)
        self.tab_layout.addWidget(self.hold_button)
        self.tab_layout.addStretch(1)
        layout.addLayout(self.tab_layout)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        self.chart = BarChartWidget()
        scroll.setWidget(self.chart)
        layout.addWidget(scroll, 1)

        close_button = AnimatedButton("Close")
        close_button.clicked.connect(self.close)
        layout.addWidget(close_button, 0, QtCore.Qt.AlignmentFlag.AlignRight)

        self.setup_button.clicked.connect(lambda: self._render_timing("setup"))
        self.hold_button.clicked.connect(lambda: self._render_timing("hold"))

    def set_timing_data(self, key: str, rows: list[dict]) -> None:
        self._timing_payload = (key, rows)
        self._drv_payload = None
        self.title_label.setText(f"{key} - Historical Trend")
        self.setup_button.setVisible(True)
        self.hold_button.setVisible(True)
        self.setup_button.setChecked(True)
        self.hold_button.setChecked(False)
        self._render_timing("setup")

    def set_drv_data(self, key: str, rows: list[dict]) -> None:
        self._drv_payload = (key, rows)
        self._timing_payload = None
        self.title_label.setText(f"{key} - Historical Trend")
        self.setup_button.setVisible(False)
        self.hold_button.setVisible(False)
        bars = [
            ChartBar(
                version=str(row["version"]),
                metric="cnt",
                value=float(row["count"]),
                scale_value=abs(float(row["count"])),
                color=QtGui.QColor("#f59e0b"),
            )
            for row in rows
        ]
        self.chart.set_bars(bars)

    def _render_timing(self, mode: str) -> None:
        if not self._timing_payload:
            return
        self.setup_button.setChecked(mode == "setup")
        self.hold_button.setChecked(mode == "hold")
        _key, rows = self._timing_payload
        max_wns = max(1.0, max(abs(float(row[f"{mode}_wns"])) for row in rows))
        max_tns = max(1.0, max(abs(float(row[f"{mode}_tns"])) for row in rows))
        max_cnt = max(1.0, max(abs(float(row[f"{mode}_cnt"])) for row in rows))
        wns_color = QtGui.QColor("#ef4444" if mode == "setup" else "#10b981")
        bars: list[ChartBar] = []
        for row in rows:
            version = str(row["version"])
            wns = float(row[f"{mode}_wns"])
            tns = float(row[f"{mode}_tns"])
            cnt = float(row[f"{mode}_cnt"])
            bars.extend(
                [
                    ChartBar(version, "wns", wns, abs(wns) / max_wns * 100.0, wns_color),
                    ChartBar("", "tns", tns, abs(tns) / max_tns * 100.0, QtGui.QColor("#06b6d4")),
                    ChartBar("", "cnt", cnt, abs(cnt) / max_cnt * 100.0, QtGui.QColor("#f59e0b")),
                ]
            )
        self.chart.set_bars(bars)
