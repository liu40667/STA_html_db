from __future__ import annotations

from typing import Iterable, Optional, Sequence

from PySide6 import QtCore, QtGui, QtWidgets

from ..repository import StaReportRepository


USER_ROLE = QtCore.Qt.ItemDataRole.UserRole


class AnimatedButton(QtWidgets.QPushButton):
    def __init__(self, *args, hover_scale: float = 1.08, parent=None):
        super().__init__(*args, parent)
        self._hover_scale = max(1.0, float(hover_scale))
        self._base_font_size: Optional[float] = None
        self._base_icon_size = QtCore.QSize()
        self._hover_animation = QtCore.QVariantAnimation(self)
        self._hover_animation.setDuration(120)
        self._hover_animation.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._hover_animation.valueChanged.connect(self._apply_hover_progress)

    def enterEvent(self, event: QtCore.QEvent) -> None:
        self._ensure_base_metrics()
        self._animate_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def _ensure_base_metrics(self) -> None:
        if self._base_font_size is None:
            point_size = self.font().pointSizeF()
            self._base_font_size = point_size if point_size > 0 else 13.0
            self._base_icon_size = self.iconSize()

    def _animate_hover(self, target: float) -> None:
        current = float(self._hover_animation.currentValue() or 0.0)
        self._hover_animation.stop()
        self._hover_animation.setStartValue(current)
        self._hover_animation.setEndValue(target)
        self._hover_animation.start()

    def _apply_hover_progress(self, progress_value) -> None:
        self._ensure_base_metrics()
        progress = float(progress_value or 0.0)
        scale = 1.0 + ((self._hover_scale - 1.0) * progress)

        font = QtGui.QFont(self.font())
        font.setPointSizeF((self._base_font_size or 13.0) * scale)
        self.setFont(font)

        if not self._base_icon_size.isEmpty():
            self.setIconSize(
                QtCore.QSize(
                    max(1, int(self._base_icon_size.width() * scale)),
                    max(1, int(self._base_icon_size.height() * scale)),
                )
            )


class ProportionalTableWidget(QtWidgets.QTableWidget):
    def __init__(self, column_weights: Optional[Sequence[float]] = None, parent=None):
        super().__init__(parent)
        self._column_weights = list(column_weights or [])
        self._applying_column_widths = False

    def set_column_weights(self, column_weights: Optional[Sequence[float]]) -> None:
        self._column_weights = list(column_weights or [])
        QtCore.QTimer.singleShot(0, self.apply_column_widths)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        self.apply_column_widths()

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        self.apply_column_widths()

    def apply_column_widths(self) -> None:
        if self._applying_column_widths:
            return
        column_count = self.columnCount()
        if column_count <= 0:
            return
        viewport_width = self.viewport().width()
        if viewport_width <= 0:
            return

        weights = self._normalized_weights(column_count)
        total_weight = sum(weights)
        if total_weight <= 0:
            return

        widths = [int(viewport_width * weight / total_weight) for weight in weights]
        remainder = viewport_width - sum(widths)
        for idx in range(remainder):
            widths[idx % column_count] += 1

        self._applying_column_widths = True
        try:
            for col_idx, width in enumerate(widths):
                self.setColumnWidth(col_idx, max(1, width))
        finally:
            self._applying_column_widths = False

    def _normalized_weights(self, column_count: int) -> list[float]:
        if not self._column_weights:
            return [1.0] * column_count

        weights = [max(0.01, float(weight)) for weight in self._column_weights]
        if len(weights) < column_count:
            weights.extend([1.0] * (column_count - len(weights)))
        return weights[:column_count]


class ChartHeaderView(QtWidgets.QHeaderView):
    chart_requested = QtCore.Signal(int)

    def __init__(self, orientation: QtCore.Qt.Orientation, parent=None):
        super().__init__(orientation, parent)
        self._chart_sections: set[int] = set()
        self._hover_section = -1
        self._hover_progress = 0.0
        self._hover_animation = QtCore.QVariantAnimation(self)
        self._hover_animation.setDuration(120)
        self._hover_animation.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._hover_animation.valueChanged.connect(self._set_hover_progress)
        self.setMouseTracking(True)
        self.setSectionsClickable(True)

    def set_chart_sections(self, sections: Iterable[int]) -> None:
        self._chart_sections = set(int(section) for section in sections)
        self.viewport().update()

    def paintSection(
        self,
        painter: QtGui.QPainter,
        rect: QtCore.QRect,
        logical_index: int,
    ) -> None:
        painter.save()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        background = QtGui.QColor("#334155")
        if logical_index == self._hover_section:
            background = QtGui.QColor("#3f4f66")
        painter.fillRect(rect, background)

        painter.setPen(QtGui.QColor("#475569"))
        painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())

        model = self.model()
        text = ""
        if model is not None:
            value = model.headerData(
                logical_index,
                self.orientation(),
                QtCore.Qt.ItemDataRole.DisplayRole,
            )
            text = str(value or "")

        painter.setPen(QtGui.QColor("#cbd5e1"))
        font = QtGui.QFont(painter.font())
        font.setBold(True)
        painter.setFont(font)

        icon_rect = self._icon_rect(rect, logical_index)
        text_rect = QtCore.QRect(rect)
        if logical_index in self._chart_sections:
            text_rect.setRight(max(text_rect.left(), icon_rect.left() - 6))
        painter.drawText(text_rect, QtCore.Qt.AlignmentFlag.AlignCenter, text)

        if logical_index in self._chart_sections:
            self._draw_chart_icon(painter, icon_rect, logical_index == self._hover_section)

        painter.restore()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        section = self.logicalIndexAt(event.pos())
        next_hover = -1
        if section in self._chart_sections:
            rect = QtCore.QRect(
                self.sectionViewportPosition(section),
                0,
                self.sectionSize(section),
                self.height(),
            )
            if self._icon_rect(rect, section).contains(event.pos()):
                next_hover = section
        if next_hover != self._hover_section:
            self._hover_section = next_hover
            self._animate_hover(1.0 if next_hover >= 0 else 0.0)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        self._hover_section = -1
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        section = self.logicalIndexAt(event.pos())
        if section in self._chart_sections:
            rect = QtCore.QRect(
                self.sectionViewportPosition(section),
                0,
                self.sectionSize(section),
                self.height(),
            )
            if self._icon_rect(rect, section).contains(event.pos()):
                self.chart_requested.emit(section)
                return
        super().mousePressEvent(event)

    def _icon_rect(self, section_rect: QtCore.QRect, logical_index: int) -> QtCore.QRect:
        size = 18
        if logical_index == self._hover_section:
            size = int(size * (1.0 + 0.22 * self._hover_progress))
        x = section_rect.right() - size - 10
        y = section_rect.center().y() - size // 2
        return QtCore.QRect(x, y, size, size)

    def _draw_chart_icon(
        self,
        painter: QtGui.QPainter,
        rect: QtCore.QRect,
        is_hovered: bool,
    ) -> None:
        painter.save()
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        if is_hovered:
            painter.setBrush(QtGui.QColor(56, 189, 248, 44))
            painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 5, 5)

        painter.setBrush(QtGui.QColor("#f8fafc"))
        unit_w = max(2, rect.width() // 7)
        base_y = rect.bottom() - 3
        bar_gap = max(1, rect.width() // 12)
        heights = [rect.height() // 3, rect.height() * 2 // 3, rect.height() // 2]
        x = rect.left() + 3
        for height in heights:
            painter.drawRect(x, base_y - height, unit_w, height)
            x += unit_w + bar_gap
        painter.setBrush(QtGui.QColor("#10b981"))
        painter.drawRect(rect.left() + 2, rect.bottom() - 2, rect.width() - 4, 2)
        painter.restore()

    def _animate_hover(self, target: float) -> None:
        current = float(self._hover_animation.currentValue() or self._hover_progress)
        self._hover_animation.stop()
        self._hover_animation.setStartValue(current)
        self._hover_animation.setEndValue(target)
        self._hover_animation.start()

    def _set_hover_progress(self, value) -> None:
        self._hover_progress = float(value or 0.0)
        self.viewport().update()


class BaseReportView(QtWidgets.QWidget):
    navigate_requested = QtCore.Signal(str, dict)
    mainui_window_requested = QtCore.Signal(dict)
    instance_selected = QtCore.Signal(str)

    def __init__(self, repository: StaReportRepository, parent=None):
        super().__init__(parent)
        self.repository = repository
        self.root_layout = QtWidgets.QVBoxLayout(self)
        self.root_layout.setContentsMargins(18, 18, 18, 18)
        self.root_layout.setSpacing(14)

    def add_header(self, title: str, subtitle: str = "") -> None:
        title_label = QtWidgets.QLabel(title)
        title_label.setObjectName("pageTitle")
        self.root_layout.addWidget(title_label)
        if subtitle:
            subtitle_label = QtWidgets.QLabel(subtitle)
            subtitle_label.setObjectName("pageSubtitle")
            subtitle_label.setWordWrap(True)
            self.root_layout.addWidget(subtitle_label)

    def add_section_title(self, text: str) -> None:
        label = QtWidgets.QLabel(text)
        label.setObjectName("sectionTitle")
        self.root_layout.addWidget(label)

    def make_table(
        self,
        headers: Iterable[str],
        column_weights: Optional[Sequence[float]] = None,
    ) -> ProportionalTableWidget:
        header_list = list(headers)
        table = ProportionalTableWidget(column_weights)
        table.setColumnCount(len(header_list))
        table.setHorizontalHeaderLabels(header_list)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.Interactive
        )
        table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        return table

    def make_table_item(
        self,
        text: str,
        status: str = "",
        payload: Optional[dict] = None,
    ) -> QtWidgets.QTableWidgetItem:
        item = QtWidgets.QTableWidgetItem(text)
        if payload:
            item.setData(USER_ROLE, payload)
        if status == "fail":
            item.setForeground(QtGui.QColor("#ff3b4f"))
            item.setFont(self._bold_font())
        elif status == "pass":
            item.setForeground(QtGui.QColor("#10b981"))
        return item

    def add_table(self, table: QtWidgets.QTableWidget) -> None:
        self.root_layout.addWidget(table, 1)

    @staticmethod
    def _bold_font() -> QtGui.QFont:
        font = QtGui.QFont()
        font.setBold(True)
        return font


def apply_app_style(app: QtWidgets.QApplication) -> None:
    app.setStyleSheet(
        """
        QMainWindow, QWidget {
            background: #0f172a;
            color: #f8fafc;
            font-family: Arial, Helvetica, sans-serif;
            font-size: 13px;
        }
        QTabWidget::pane, QFrame {
            border: 1px solid #334155;
        }
        QLabel#pageTitle {
            background: transparent;
            border: 0;
            font-size: 30px;
            font-weight: 800;
            color: #f8fafc;
        }
        QLabel#pageSubtitle {
            background: transparent;
            border: 0;
            font-size: 14px;
            color: #cbd5e1;
        }
        QLabel#sectionTitle {
            background: transparent;
            border: 0;
            font-size: 20px;
            font-weight: 700;
            color: #6c63ff;
            padding-top: 8px;
        }
        QLabel#filterLabel {
            background: transparent;
            border: 0;
        }
        QLabel#level3PageMeta,
        QLabel#drvLevel2PageMeta,
        QLabel#level3PageDot,
        QLabel#drvLevel2PageDot,
        QLabel#level3PointText {
            background: transparent;
            border: 0;
        }
        QTableWidget {
            background: #111827;
            alternate-background-color: #172033;
            color: #f8fafc;
            gridline-color: #334155;
            border: 1px solid #334155;
            border-radius: 6px;
        }
        QHeaderView::section {
            background: #334155;
            color: #cbd5e1;
            border: 0;
            border-right: 1px solid #475569;
            padding: 7px;
            font-weight: 700;
        }
        QTableWidget::item {
            padding: 6px;
        }
        QTableWidget::item:selected {
            background: #1d4ed8;
            color: #ffffff;
        }
        QPushButton {
            background: #334155;
            border: 1px solid #475569;
            border-radius: 5px;
            color: #f8fafc;
            padding: 6px 12px;
        }
        QPushButton:hover {
            background: #475569;
        }
        QPushButton:disabled {
            color: #94a3b8;
            background: #1f2937;
        }
        QFrame#mainUiMenuPanel {
            background: #020617;
            border: 1px solid #334155;
            min-height: 28px;
        }
        QToolButton#mainUiOpenButton {
            background: transparent;
            border: 0;
            border-right: 1px solid #334155;
            color: #f8fafc;
            padding: 4px 14px;
            font-weight: 700;
        }
        QToolButton#mainUiOpenButton:hover,
        QToolButton#mainUiOpenButton:pressed {
            background: #334155;
        }
        QToolButton#mainUiOpenButton::menu-indicator {
            image: none;
            width: 0px;
        }
        QMenu#mainUiOpenMenu {
            background: #f8fafc;
            border: 1px solid #334155;
            color: #111827;
            padding: 4px;
        }
        QMenu#mainUiOpenMenu::item {
            padding: 7px 22px;
            min-width: 300px;
        }
        QMenu#mainUiOpenMenu::item:selected {
            background: #808080;
            color: #ffffff;
        }
        QMenu#mainUiOpenMenu::item:disabled {
            color: #94a3b8;
        }
        QLineEdit, QComboBox {
            background: #1f2937;
            border: 1px solid #475569;
            border-radius: 5px;
            color: #f8fafc;
            padding: 5px 8px;
        }
        QLineEdit#mainUiInstanceNameEdit {
            background: #020617;
            border: 1px solid #334155;
            border-radius: 0;
            color: #f8fafc;
            padding: 7px 10px;
            font-family: Menlo, Monaco, Consolas, monospace;
        }
        QTextEdit {
            background: #020617;
            border: 1px solid #334155;
            color: #f8fafc;
            font-family: Menlo, Monaco, Consolas, monospace;
            font-size: 12px;
            selection-background-color: #fef08a;
            selection-color: #020617;
        }
        QScrollBar:vertical, QScrollBar:horizontal {
            background: #0f172a;
        }
        """
    )
