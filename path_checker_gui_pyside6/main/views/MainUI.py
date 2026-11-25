from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets

from ..models import FPShapeDataset, FPShapeRect, TimingPathCell
from .base import AnimatedButton, BaseReportView


FP_CANVAS_WIDTH = 1100.0
FP_CANVAS_HEIGHT = 680.0
FP_CANVAS_MARGIN = 44.0
TIMING_CELL_BASE_RADIUS = 0.02
TIMING_CELL_MIN_RADIUS = 0.0005
TIMING_CELL_DISTANCE_RATIO = 0.35
TIMING_ARROW_LINE_WIDTH_PX = 1.8
TIMING_LINE_PICK_DISTANCE_PX = 5.0
TIMING_ARROW_HEAD_LENGTH_PX = 7.0
TIMING_ARROW_HEAD_BOUNDING_MARGIN = 256.0
TIMING_DATA_TYPES_ROLE = 1


def _timing_arrow_pen(color: QtGui.QColor) -> QtGui.QPen:
    pen = QtGui.QPen(color)
    pen.setWidthF(TIMING_ARROW_LINE_WIDTH_PX)
    pen.setCosmetic(True)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    return pen


class TimingArrowHeadItem(QtWidgets.QGraphicsItem):
    def __init__(
        self,
        line_start: QtCore.QPointF,
        line_end: QtCore.QPointF,
        color: QtGui.QColor,
        parent=None,
    ):
        super().__init__(parent)
        self._angle = math.atan2(
            line_end.y() - line_start.y(),
            line_end.x() - line_start.x(),
        )
        self._color = QtGui.QColor(color)
        self.setPos(line_end)

    def set_color(self, color: QtGui.QColor) -> None:
        self._color = QtGui.QColor(color)
        self.update()

    def boundingRect(self) -> QtCore.QRectF:
        margin = TIMING_ARROW_HEAD_BOUNDING_MARGIN
        return QtCore.QRectF(-margin, -margin, margin * 2, margin * 2)

    def paint(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionGraphicsItem,
        widget=None,
    ) -> None:
        transform = painter.worldTransform()
        scale_x = math.hypot(transform.m11(), transform.m12())
        scale_y = math.hypot(transform.m21(), transform.m22())
        scale = max((scale_x + scale_y) / 2, 0.001)
        arrow_size = TIMING_ARROW_HEAD_LENGTH_PX / scale

        painter.setPen(_timing_arrow_pen(self._color))
        painter.drawLine(
            QtCore.QPointF(0, 0),
            QtCore.QPointF(
                -arrow_size * math.cos(self._angle - math.pi / 6),
                -arrow_size * math.sin(self._angle - math.pi / 6),
            ),
        )
        painter.drawLine(
            QtCore.QPointF(0, 0),
            QtCore.QPointF(
                -arrow_size * math.cos(self._angle + math.pi / 6),
                -arrow_size * math.sin(self._angle + math.pi / 6),
            ),
        )


class SelectionHaloItem(QtWidgets.QGraphicsItem):
    _RADIUS_PX = 13.0
    _PADDING_PX = 3.0

    def __init__(self, center: QtCore.QPointF, parent=None):
        super().__init__(parent)
        self.setPos(center)
        self.setFlag(
            QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,
            True,
        )
        self.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)

    def boundingRect(self) -> QtCore.QRectF:
        radius = self._RADIUS_PX + self._PADDING_PX
        return QtCore.QRectF(-radius, -radius, radius * 2, radius * 2)

    def paint(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionGraphicsItem,
        widget=None,
    ) -> None:
        _ = option, widget
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(QtGui.QColor("#facc15"), 2.4))
        painter.setBrush(QtGui.QColor(250, 204, 21, 58))
        radius = self._RADIUS_PX
        painter.drawEllipse(QtCore.QPointF(0, 0), radius, radius)

    @classmethod
    def label_offset_px(cls) -> float:
        return cls._RADIUS_PX + cls._PADDING_PX + 8.0


class TimingNetLabelItem(QtWidgets.QGraphicsItem):
    _PADDING_X = 5.0
    _PADDING_Y = 2.0

    def __init__(
        self,
        net_name: str,
        center: QtCore.QPointF,
        color: QtGui.QColor,
        parent=None,
    ):
        super().__init__(parent)
        self.net_name = str(net_name or "")
        self._color = QtGui.QColor(color)
        self._font = QtGui.QFont("Menlo")
        self._font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        self._font.setPointSize(8)
        self._font.setBold(True)
        metrics = QtGui.QFontMetricsF(self._font)
        text_rect = metrics.boundingRect(self.net_name or "net")
        self._width = max(24.0, text_rect.width() + (self._PADDING_X * 2))
        self._height = max(14.0, text_rect.height() + (self._PADDING_Y * 2))
        self.setPos(center)
        self.setFlag(
            QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,
            True,
        )
        self.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setData(0, self.net_name)
        self.setAcceptedMouseButtons(QtCore.Qt.MouseButton.LeftButton)

    def set_color(self, color: QtGui.QColor) -> None:
        self._color = QtGui.QColor(color)
        self.update()

    def boundingRect(self) -> QtCore.QRectF:
        return QtCore.QRectF(
            -self._width / 2,
            -self._height / 2,
            self._width,
            self._height,
        )

    def paint(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionGraphicsItem,
        widget=None,
    ) -> None:
        _ = option, widget
        rect = self.boundingRect()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        background = QtGui.QColor(15, 23, 42, 214)
        border = QtGui.QColor(self._color)
        if self.isSelected():
            background = QtGui.QColor(250, 204, 21, 78)
            border = QtGui.QColor("#facc15")
        painter.setPen(QtGui.QPen(border, 1.2))
        painter.setBrush(background)
        painter.drawRoundedRect(rect, 3, 3)
        painter.setFont(self._font)
        painter.setPen(self._color)
        painter.drawText(
            rect.adjusted(self._PADDING_X, 0, -self._PADDING_X, 0),
            QtCore.Qt.AlignmentFlag.AlignCenter,
            self.net_name,
        )


class TimingNetDelayLabelItem(QtWidgets.QGraphicsItem):
    _PADDING_X = 4.0
    _PADDING_Y = 1.5

    def __init__(
        self,
        delay_text: str,
        center: QtCore.QPointF,
        color: QtGui.QColor,
        net_name: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.delay_text = str(delay_text or "").strip()
        self.net_name = str(net_name or "").strip()
        self._color = QtGui.QColor(color)
        self._font = QtGui.QFont("Menlo")
        self._font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        self._font.setPointSize(7)
        self._font.setBold(True)
        metrics = QtGui.QFontMetricsF(self._font)
        text_rect = metrics.boundingRect(self.delay_text or "0")
        self._width = max(22.0, text_rect.width() + (self._PADDING_X * 2))
        self._height = max(12.0, text_rect.height() + (self._PADDING_Y * 2))
        self.setPos(center)
        self.setFlag(
            QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,
            True,
        )
        self.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)

    def set_color(self, color: QtGui.QColor) -> None:
        self._color = QtGui.QColor(color)
        self.update()

    def boundingRect(self) -> QtCore.QRectF:
        return QtCore.QRectF(
            -self._width / 2,
            -self._height / 2,
            self._width,
            self._height,
        )

    def paint(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionGraphicsItem,
        widget=None,
    ) -> None:
        _ = option, widget
        rect = self.boundingRect()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(self._color, 1.0))
        painter.setBrush(QtGui.QColor(2, 6, 23, 196))
        painter.drawRoundedRect(rect, 3, 3)
        painter.setFont(self._font)
        painter.setPen(self._color)
        painter.drawText(
            rect.adjusted(self._PADDING_X, 0, -self._PADDING_X, 0),
            QtCore.Qt.AlignmentFlag.AlignCenter,
            self.delay_text,
        )


class FPShapeGraphicsView(QtWidgets.QGraphicsView):
    zoom_requested = QtCore.Signal(float)
    fit_requested = QtCore.Signal()
    object_clicked = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._panning = False
        self._pan_moved = False
        self._pan_press = QtCore.QPoint()
        self._pan_start = QtCore.QPoint()
        self._last_object_click_scene_pos: QtCore.QPointF | None = None
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        delta_y = event.angleDelta().y()
        if delta_y == 0:
            super().wheelEvent(event)
            return

        self.setFocus(QtCore.Qt.FocusReason.MouseFocusReason)
        self.zoom_requested.emit(1.2 if delta_y > 0 else 1 / 1.2)
        event.accept()

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if event.key() == QtCore.Qt.Key.Key_F or event.text().lower() == "f":
            self.fit_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        self.setFocus(QtCore.Qt.FocusReason.MouseFocusReason)
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._panning = True
            self._pan_moved = False
            self._pan_press = self._event_pos(event)
            self._pan_start = self._pan_press
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._panning and event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            pos = self._event_pos(event)
            delta = pos - self._pan_start
            if (pos - self._pan_press).manhattanLength() > 3:
                self._pan_moved = True
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta.x()
            )
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - delta.y()
            )
            self._pan_start = pos
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self._panning:
            self._panning = False
            self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
            if not self._pan_moved:
                instance_name, scene_pos = self._item_selection_at(
                    self._event_pos(event)
                )
                self._last_object_click_scene_pos = scene_pos
                if instance_name:
                    self.object_clicked.emit(instance_name)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        if not self._panning:
            self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)

    @staticmethod
    def _event_pos(event: QtGui.QMouseEvent) -> QtCore.QPoint:
        if hasattr(event, "position"):
            return event.position().toPoint()
        return event.pos()

    def last_object_click_scene_pos(self) -> QtCore.QPointF | None:
        if self._last_object_click_scene_pos is None:
            return None
        return QtCore.QPointF(self._last_object_click_scene_pos)

    def _item_instance_name_at(self, pos: QtCore.QPoint) -> str:
        return self._item_selection_at(pos)[0]

    def _item_selection_at(
        self,
        pos: QtCore.QPoint,
    ) -> tuple[str, QtCore.QPointF | None]:
        items = self.items(pos)
        direct_name, direct_pos = self._direct_item_selection(
            items,
            foreground_only=True,
        )
        if direct_name:
            return direct_name, direct_pos

        line_name, line_pos = self._nearest_line_selection(pos, items)
        if line_name:
            return line_name, line_pos

        direct_name, direct_pos = self._direct_item_selection(
            items,
            foreground_only=False,
        )
        if direct_name:
            return direct_name, direct_pos

        for item in items:
            if isinstance(item, QtWidgets.QGraphicsLineItem):
                continue
            if isinstance(item, TimingArrowHeadItem):
                continue
            instance_name = self._item_instance_name(item)
            if instance_name and not self._is_background_click_name(instance_name):
                return instance_name, item.sceneBoundingRect().center()
        return "", None

    @classmethod
    def _direct_item_selection(
        cls,
        items: list[QtWidgets.QGraphicsItem],
        foreground_only: bool,
    ) -> tuple[str, QtCore.QPointF | None]:
        for item in items:
            if isinstance(item, QtWidgets.QGraphicsLineItem):
                continue
            if isinstance(item, TimingArrowHeadItem):
                continue
            if foreground_only and item.zValue() < 5:
                continue
            instance_name = cls._item_instance_name(item)
            if instance_name and not cls._is_background_click_name(instance_name):
                return instance_name, item.sceneBoundingRect().center()
        return "", None

    @staticmethod
    def _is_background_click_name(instance_name: str) -> bool:
        return str(instance_name or "").strip().lower() == "fplan_box"

    def _nearest_line_selection(
        self,
        pos: QtCore.QPoint,
        items: list[QtWidgets.QGraphicsItem],
    ) -> tuple[str, QtCore.QPointF | None]:
        best_name = ""
        best_distance = math.inf
        best_pos: QtCore.QPointF | None = None
        for item in items:
            if not isinstance(item, QtWidgets.QGraphicsLineItem):
                continue
            instance_name = self._item_instance_name(item)
            if not instance_name:
                continue
            distance, scene_pos = self._line_distance_and_scene_pos(item, pos)
            if distance < best_distance:
                best_distance = distance
                best_name = instance_name
                best_pos = scene_pos
        if best_distance > TIMING_LINE_PICK_DISTANCE_PX:
            return "", None
        return best_name, best_pos

    def _line_distance_and_scene_pos(
        self,
        item: QtWidgets.QGraphicsLineItem,
        pos: QtCore.QPoint,
    ) -> tuple[float, QtCore.QPointF]:
        line = item.line()
        start_scene = item.mapToScene(line.p1())
        end_scene = item.mapToScene(line.p2())
        start_view_point = self.mapFromScene(start_scene)
        end_view_point = self.mapFromScene(end_scene)
        start_view = QtCore.QPointF(
            float(start_view_point.x()),
            float(start_view_point.y()),
        )
        end_view = QtCore.QPointF(
            float(end_view_point.x()),
            float(end_view_point.y()),
        )
        distance, t = self._point_to_segment_distance_and_t_px(
            QtCore.QPointF(float(pos.x()), float(pos.y())),
            start_view,
            end_view,
        )
        anchor = QtCore.QPointF(
            start_scene.x() + ((end_scene.x() - start_scene.x()) * t),
            start_scene.y() + ((end_scene.y() - start_scene.y()) * t),
        )
        return distance, anchor

    def _line_distance_to_view_pos(
        self,
        item: QtWidgets.QGraphicsLineItem,
        pos: QtCore.QPoint,
    ) -> float:
        return self._line_distance_and_scene_pos(item, pos)[0]

    @staticmethod
    def _point_to_segment_distance_px(
        point: QtCore.QPointF,
        start: QtCore.QPointF,
        end: QtCore.QPointF,
    ) -> float:
        return FPShapeGraphicsView._point_to_segment_distance_and_t_px(
            point,
            start,
            end,
        )[0]

    @staticmethod
    def _point_to_segment_distance_and_t_px(
        point: QtCore.QPointF,
        start: QtCore.QPointF,
        end: QtCore.QPointF,
    ) -> tuple[float, float]:
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length_sq = (dx * dx) + (dy * dy)
        if length_sq <= 0:
            return math.hypot(point.x() - start.x(), point.y() - start.y()), 0.0
        t = (
            ((point.x() - start.x()) * dx)
            + ((point.y() - start.y()) * dy)
        ) / length_sq
        t = max(0.0, min(1.0, t))
        projection = QtCore.QPointF(start.x() + (t * dx), start.y() + (t * dy))
        return math.hypot(point.x() - projection.x(), point.y() - projection.y()), t

    @staticmethod
    def _item_instance_name(item: QtWidgets.QGraphicsItem | None) -> str:
        while item is not None:
            value = item.data(0)
            if value:
                return str(value)
            item = item.parentItem()
        return ""


class MainUIView(BaseReportView):
    def __init__(
        self,
        repository,
        startpoint: str = "",
        endpoint: str = "",
        lastcommonpoint: str = "",
        context: str = "",
        timing_path_id=None,
        selected_instance: str = "",
        parent=None,
    ):
        super().__init__(repository, parent)
        self.startpoint = str(startpoint or "")
        self.endpoint = str(endpoint or "")
        self.lastcommonpoint = str(lastcommonpoint or "")
        self.context = str(context or "")
        self.timing_path_id = self._safe_int(timing_path_id)
        self.selected_instance = str(selected_instance or "").strip()
        self._current_fp_shape_dataset: FPShapeDataset | None = None
        self._auto_fit_scene = True
        self._scene_items_by_instance: dict[str, list[QtWidgets.QGraphicsItem]] = {}
        self._timing_visibility_items: list[QtWidgets.QGraphicsItem] = []
        self._selection_highlight_items: list[QtWidgets.QGraphicsItem] = []
        self._selection_anchor_item: QtWidgets.QGraphicsItem | None = None
        self._selection_anchor_scene_pos: QtCore.QPointF | None = None
        self._selection_label_item: TimingNetLabelItem | None = None
        self._build_ui()
        if self.selected_instance:
            QtCore.QTimer.singleShot(0, self._load_default_dataset_and_select_instance)

    def _build_ui(self) -> None:
        self.add_header(
            "Path Checker Main UI",
            self.context or "Timing path context from Level4.",
        )

        form_panel = QtWidgets.QFrame()
        form_panel.setObjectName("mainUiFormPanel")
        form_layout = QtWidgets.QGridLayout(form_panel)
        form_layout.setContentsMargins(10, 10, 10, 10)
        form_layout.setHorizontalSpacing(10)
        form_layout.setVerticalSpacing(8)

        self.Startpoint = QtWidgets.QLabel("Startpoint:")
        self.Startpoint.setObjectName("Startpoint")
        self.Endpoint = QtWidgets.QLabel("Endpoint:")
        self.Endpoint.setObjectName("Endpoint")
        self.LastCommonPoint = QtWidgets.QLabel("LastCommonPoint:")
        self.LastCommonPoint.setObjectName("LastCommonPoint")

        self.lineEdit_SP = QtWidgets.QLineEdit()
        self.lineEdit_SP.setObjectName("lineEdit_SP")
        self.lineEdit_SP.setText(self.startpoint)
        self.lineEdit_EP = QtWidgets.QLineEdit()
        self.lineEdit_EP.setObjectName("lineEdit_EP")
        self.lineEdit_EP.setText(self.endpoint)
        self.lineEdit_LC = QtWidgets.QLineEdit()
        self.lineEdit_LC.setObjectName("lineEdit_LC")
        self.lineEdit_LC.setText(self.lastcommonpoint)

        form_layout.addWidget(self.Startpoint, 0, 0)
        form_layout.addWidget(self.lineEdit_SP, 0, 1)
        form_layout.addWidget(self.Endpoint, 1, 0)
        form_layout.addWidget(self.lineEdit_EP, 1, 1)
        form_layout.addWidget(self.LastCommonPoint, 2, 0)
        form_layout.addWidget(self.lineEdit_LC, 2, 1)
        self.root_layout.addWidget(form_panel)

        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(8)

        self.pushButton_zoomin = AnimatedButton("ZoomIn")
        self.pushButton_zoomin.setObjectName("pushButton_zoomin")
        self.pushButton_zoomout = AnimatedButton("ZoomOut")
        self.pushButton_zoomout.setObjectName("pushButton_zoomout")
        self.pushButton_fit = AnimatedButton("Fit")
        self.pushButton_fit.setObjectName("pushButton_fit")
        self.checkBox_LC = QtWidgets.QCheckBox("Launch Clock")
        self.checkBox_LC.setObjectName("checkBox_LC")
        self.checkBox_LC.setChecked(True)
        self.checkBox_CC = QtWidgets.QCheckBox("Capture Clock")
        self.checkBox_CC.setObjectName("checkBox_CC")
        self.checkBox_CC.setChecked(True)
        self.checkBox_DP = QtWidgets.QCheckBox("Data Path")
        self.checkBox_DP.setObjectName("checkBox_DP")
        self.checkBox_DP.setChecked(True)

        controls.addWidget(self.pushButton_zoomin)
        controls.addWidget(self.pushButton_zoomout)
        controls.addWidget(self.pushButton_fit)
        controls.addSpacing(12)
        controls.addWidget(self.checkBox_LC)
        controls.addWidget(self.checkBox_CC)
        controls.addWidget(self.checkBox_DP)
        controls.addStretch(1)
        self.root_layout.addLayout(controls)

        self._build_menu_strip()

        self.graphicsView = FPShapeGraphicsView()
        self.graphicsView.setObjectName("graphicsView")
        self.graphicsView.setMinimumSize(QtCore.QSize(600, 420))
        self.graphicsView.setMouseTracking(True)
        self.graphicsView.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.graphicsView.setDragMode(QtWidgets.QGraphicsView.DragMode.NoDrag)
        self.graphicsView.setTransformationAnchor(
            QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )
        self.graphicsView.setResizeAnchor(
            QtWidgets.QGraphicsView.ViewportAnchor.AnchorViewCenter
        )
        self.graphicsView.setScene(self._build_placeholder_scene())
        self.root_layout.addWidget(self.graphicsView, 1)

        self.instance_name_edit = QtWidgets.QLineEdit()
        self.instance_name_edit.setObjectName("mainUiInstanceNameEdit")
        self.instance_name_edit.setPlaceholderText("Instance name")
        self.instance_name_edit.returnPressed.connect(self._select_instance_from_edit)
        self.root_layout.addWidget(self.instance_name_edit)

        self.pushButton_zoomin.clicked.connect(lambda _checked=False: self._zoom_canvas(1.2))
        self.pushButton_zoomout.clicked.connect(lambda _checked=False: self._zoom_canvas(1 / 1.2))
        self.pushButton_fit.clicked.connect(self._fit_scene_to_view)
        self.graphicsView.zoom_requested.connect(self._zoom_canvas)
        self.graphicsView.fit_requested.connect(self._fit_scene_to_view)
        self.graphicsView.object_clicked.connect(self._handle_canvas_object_clicked)
        self.checkBox_LC.toggled.connect(self._update_timing_visibility)
        self.checkBox_CC.toggled.connect(self._update_timing_visibility)
        self.checkBox_DP.toggled.connect(self._update_timing_visibility)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._auto_fit_scene and hasattr(self, "graphicsView"):
            QtCore.QTimer.singleShot(0, self._fit_scene_to_view)

    @staticmethod
    def _safe_int(value) -> int | None:
        if value in (None, ""):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _build_menu_strip(self) -> None:
        menu_panel = QtWidgets.QFrame()
        menu_panel.setObjectName("mainUiMenuPanel")
        menu_layout = QtWidgets.QHBoxLayout(menu_panel)
        menu_layout.setContentsMargins(0, 0, 0, 0)
        menu_layout.setSpacing(0)

        self.open_menu = QtWidgets.QMenu(self)
        self.open_menu.setObjectName("mainUiOpenMenu")
        self.open_menu.aboutToShow.connect(self._populate_open_menu)
        self.open_menu.triggered.connect(self._handle_open_menu_action)

        self.open_button = QtWidgets.QToolButton()
        self.open_button.setObjectName("mainUiOpenButton")
        self.open_button.setText("Open")
        self.open_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.open_button.setMenu(self.open_menu)
        self.open_button.setAutoRaise(True)
        self.open_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)

        menu_layout.addWidget(self.open_button)
        menu_layout.addStretch(1)
        self.root_layout.addWidget(menu_panel)

    def _populate_open_menu(self) -> None:
        self.open_menu.clear()
        datasets = self.repository.get_fp_shape_datasets()
        if not datasets:
            empty_action = self.open_menu.addAction("No fp_shape data in DB")
            empty_action.setEnabled(False)
            return

        for dataset in datasets:
            action = self.open_menu.addAction(dataset.label)
            action.setData((dataset.design_name, dataset.version_name))
            action.setToolTip(f"{dataset.shape_count} shapes")

    def _handle_open_menu_action(self, action: QtGui.QAction) -> None:
        payload = action.data()
        if not payload:
            return
        design_name, version_name = payload
        dataset = FPShapeDataset(
            str(design_name or ""),
            str(version_name or ""),
            shape_count=0,
        )
        rects = self.repository.get_fp_shape_rects(
            dataset.design_name,
            dataset.version_name,
        )
        self._render_fp_shape_dataset(dataset, rects)

    def _build_placeholder_scene(self) -> QtWidgets.QGraphicsScene:
        scene = QtWidgets.QGraphicsScene(self)
        scene.setSceneRect(0, 0, 800, 800)
        scene.setBackgroundBrush(QtGui.QColor("#020617"))

        border_pen = QtGui.QPen(QtGui.QColor("#334155"))
        border_pen.setWidth(2)
        scene.addRect(20, 20, 760, 760, border_pen)

        title = scene.addText("Path Checker Canvas")
        title.setDefaultTextColor(QtGui.QColor("#cbd5e1"))
        title_font = QtGui.QFont()
        title_font.setPointSize(18)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setPos(280, 360)

        hint = scene.addText("FP shape rendering will be connected here.")
        hint.setDefaultTextColor(QtGui.QColor("#64748b"))
        hint_font = QtGui.QFont()
        hint_font.setPointSize(11)
        hint.setFont(hint_font)
        hint.setPos(286, 398)
        return scene

    def _render_fp_shape_dataset(
        self,
        dataset: FPShapeDataset,
        rects: list[FPShapeRect],
    ) -> None:
        self._scene_items_by_instance = {}
        self._timing_visibility_items = []
        self._selection_highlight_items = []
        self._selection_anchor_item = None
        self._selection_anchor_scene_pos = None
        self._selection_label_item = None
        self._current_fp_shape_dataset = dataset
        if not rects:
            self.graphicsView.setScene(
                self._build_message_scene(f"No fp_shape rows: {dataset.label}")
            )
            self._auto_fit_scene = True
            QtCore.QTimer.singleShot(0, self._fit_scene_to_view)
            return

        bounds = self._fp_shape_bounds(rects)
        if bounds is None:
            self.graphicsView.setScene(
                self._build_message_scene(f"Invalid fp_shape bounds: {dataset.label}")
            )
            self._auto_fit_scene = True
            QtCore.QTimer.singleShot(0, self._fit_scene_to_view)
            return

        min_x, min_y, max_x, max_y = bounds
        source_width = max(1.0, max_x - min_x)
        source_height = max(1.0, max_y - min_y)
        drawable_width = FP_CANVAS_WIDTH - (FP_CANVAS_MARGIN * 2)
        drawable_height = FP_CANVAS_HEIGHT - (FP_CANVAS_MARGIN * 2)
        scale = min(drawable_width / source_width, drawable_height / source_height)
        rendered_width = source_width * scale
        rendered_height = source_height * scale
        origin_x = (FP_CANVAS_WIDTH - rendered_width) / 2
        origin_y = (FP_CANVAS_HEIGHT - rendered_height) / 2

        scene = QtWidgets.QGraphicsScene(self)
        scene.setSceneRect(0, 0, FP_CANVAS_WIDTH, FP_CANVAS_HEIGHT)
        scene.setBackgroundBrush(QtGui.QColor("#020617"))
        self._draw_fp_grid(scene, origin_x, origin_y, rendered_width, rendered_height)

        fplan_rects = [
            shape for shape in rects if shape.item.strip().lower() == "fplan_box"
        ]
        for fplan in fplan_rects:
            self._add_fp_shape_rect_item(
                scene,
                fplan,
                min_x,
                max_y,
                origin_x,
                origin_y,
                scale,
                is_fplan=True,
            )

        for shape in rects:
            if shape.item.strip().lower() == "fplan_box":
                continue
            self._add_fp_shape_rect_item(
                scene,
                shape,
                min_x,
                max_y,
                origin_x,
                origin_y,
                scale,
                is_fplan=False,
            )

        timing_cells = (
            self.repository.get_timing_path_cells(self.timing_path_id)
            if self.timing_path_id is not None
            else []
        )
        timing_cell_count, timing_net_count = self._add_timing_path_cells(
            scene,
            timing_cells,
            bounds,
            origin_x,
            origin_y,
            scale,
        )
        self._add_fp_scene_title(
            scene,
            dataset,
            len(rects),
            timing_cell_count,
            timing_net_count,
        )
        self._update_timing_visibility()
        self.graphicsView.setScene(scene)
        self.graphicsView.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
        self._auto_fit_scene = True
        QtCore.QTimer.singleShot(0, self._fit_scene_to_view)

    def _load_default_dataset_and_select_instance(self) -> None:
        instance_name = str(self.selected_instance or "").strip()
        if not instance_name:
            return
        self.instance_name_edit.setText(instance_name)
        if self._current_fp_shape_dataset is None:
            if not self._open_default_fp_shape_dataset():
                return
        QtCore.QTimer.singleShot(0, lambda: self._select_instance_by_name(instance_name))

    def load_timing_path_context(self, params: dict) -> None:
        params = dict(params or {})
        self.startpoint = str(params.get("startpoint", self.startpoint) or "")
        self.endpoint = str(params.get("endpoint", self.endpoint) or "")
        self.lastcommonpoint = str(params.get("lastcommonpoint", self.lastcommonpoint) or "")
        context = str(params.get("context", "") or "")
        if not context and {"version_name", "view", "gid", "pid"} & set(params):
            context = (
                f"{params.get('version_name', '')} | "
                f"View: {params.get('view', '')} | "
                f"GID: {params.get('gid', '')} | PID: {params.get('pid', '')}"
            ).strip(" |")
        if context:
            self.context = context
        self.timing_path_id = self._safe_int(params.get("timing_path_id"))
        self.selected_instance = str(params.get("selected_instance", "") or "").strip()

        self.lineEdit_SP.setText(self.startpoint)
        self.lineEdit_EP.setText(self.endpoint)
        self.lineEdit_LC.setText(self.lastcommonpoint)
        if self.selected_instance:
            self.instance_name_edit.setText(self.selected_instance)
        else:
            self.instance_name_edit.clear()

        if self._current_fp_shape_dataset is not None:
            dataset = self._current_fp_shape_dataset
            rects = self.repository.get_fp_shape_rects(
                dataset.design_name,
                dataset.version_name,
            )
            self._render_fp_shape_dataset(dataset, rects)
            if self.selected_instance:
                QtCore.QTimer.singleShot(
                    0,
                    lambda: self._select_instance_by_name(self.selected_instance),
                )
            return

        if self.selected_instance:
            self._load_default_dataset_and_select_instance()

    def _open_default_fp_shape_dataset(self) -> bool:
        datasets = self.repository.get_fp_shape_datasets()
        if not datasets:
            return False
        dataset = datasets[0]
        rects = self.repository.get_fp_shape_rects(
            dataset.design_name,
            dataset.version_name,
        )
        self._render_fp_shape_dataset(dataset, rects)
        return True

    def _build_message_scene(self, message: str) -> QtWidgets.QGraphicsScene:
        scene = QtWidgets.QGraphicsScene(self)
        scene.setSceneRect(0, 0, 800, 480)
        scene.setBackgroundBrush(QtGui.QColor("#020617"))
        text_item = scene.addText(message)
        text_item.setDefaultTextColor(QtGui.QColor("#cbd5e1"))
        font = QtGui.QFont()
        font.setPointSize(14)
        font.setBold(True)
        text_item.setFont(font)
        text_rect = text_item.boundingRect()
        text_item.setPos(
            (scene.sceneRect().width() - text_rect.width()) / 2,
            (scene.sceneRect().height() - text_rect.height()) / 2,
        )
        return scene

    def _fp_shape_bounds(
        self,
        rects: list[FPShapeRect],
    ) -> tuple[float, float, float, float] | None:
        fplan_rects = [
            shape for shape in rects if shape.item.strip().lower() == "fplan_box"
        ]
        bounds_source = fplan_rects or rects
        valid_rects = [
            shape for shape in bounds_source if shape.urx > shape.llx and shape.ury > shape.lly
        ]
        if not valid_rects:
            return None
        return (
            min(shape.llx for shape in valid_rects),
            min(shape.lly for shape in valid_rects),
            max(shape.urx for shape in valid_rects),
            max(shape.ury for shape in valid_rects),
        )

    def _add_fp_shape_rect_item(
        self,
        scene: QtWidgets.QGraphicsScene,
        shape: FPShapeRect,
        min_x: float,
        max_y: float,
        origin_x: float,
        origin_y: float,
        scale: float,
        is_fplan: bool,
    ) -> None:
        x = origin_x + ((shape.llx - min_x) * scale)
        y = origin_y + ((max_y - shape.ury) * scale)
        width = max(0.1, shape.width * scale)
        height = max(0.1, shape.height * scale)

        pen_color, brush_color = self._fp_shape_colors(shape, is_fplan)
        pen = QtGui.QPen(pen_color)
        pen.setWidth(2 if is_fplan else 1)
        pen.setCosmetic(True)
        brush = QtGui.QBrush(brush_color)

        item = scene.addRect(QtCore.QRectF(x, y, width, height), pen, brush)
        item.setZValue(1 if not is_fplan else 0)
        item.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        item.setData(0, shape.item)
        self._register_scene_item(shape.item, item)

    def _fp_shape_colors(
        self,
        shape: FPShapeRect,
        is_fplan: bool,
    ) -> tuple[QtGui.QColor, QtGui.QColor]:
        if is_fplan:
            return QtGui.QColor("#38bdf8"), QtGui.QColor(2, 6, 23, 0)

        item_lower = shape.item.lower()
        if "sram" in item_lower or "mem" in item_lower:
            return QtGui.QColor("#86efac"), QtGui.QColor(34, 197, 94, 118)
        return QtGui.QColor("#fbbf24"), QtGui.QColor(245, 158, 11, 118)

    def _draw_fp_grid(
        self,
        scene: QtWidgets.QGraphicsScene,
        origin_x: float,
        origin_y: float,
        width: float,
        height: float,
    ) -> None:
        grid_pen = QtGui.QPen(QtGui.QColor(30, 41, 59, 120))
        grid_pen.setWidth(1)
        grid_pen.setCosmetic(True)
        for idx in range(1, 10):
            x = origin_x + (width * idx / 10)
            scene.addLine(
                x,
                origin_y,
                x,
                origin_y + height,
                grid_pen,
            )
            y = origin_y + (height * idx / 10)
            scene.addLine(
                origin_x,
                y,
                origin_x + width,
                y,
                grid_pen,
            )

    def _add_fp_scene_title(
        self,
        scene: QtWidgets.QGraphicsScene,
        dataset: FPShapeDataset,
        rect_count: int,
        timing_cell_count: int,
        timing_net_count: int,
    ) -> None:
        title = scene.addText(
            f"{dataset.label} | shapes: {rect_count} | "
            f"timing cells: {timing_cell_count} | nets: {timing_net_count}"
        )
        title.setDefaultTextColor(QtGui.QColor("#cbd5e1"))
        font = QtGui.QFont()
        font.setPointSize(10)
        font.setBold(True)
        title.setFont(font)
        title.setPos(FP_CANVAS_MARGIN, 12)

    def _add_timing_path_cells(
        self,
        scene: QtWidgets.QGraphicsScene,
        cells: list[TimingPathCell],
        bounds: tuple[float, float, float, float],
        origin_x: float,
        origin_y: float,
        scale: float,
    ) -> tuple[int, int]:
        if not cells:
            return 0, 0

        located_cells = [cell for cell in cells if cell.has_location and not cell.is_net]
        if not located_cells:
            return 0, 0

        location_divisor = self._timing_location_divisor(located_cells, bounds)
        grouped_cells: dict[str, dict] = {}
        cell_sequence_by_type: dict[str, list[str]] = {}
        row_sequence_by_type: dict[str, list[dict]] = {}

        for cell in cells:
            data_type = cell.data_type.strip().lower() or "path"
            if cell.is_net:
                net_key = self._instance_lookup_key(cell.instance_name)
                if net_key:
                    row_sequence_by_type.setdefault(data_type, []).append(
                        {
                            "kind": "net",
                            "key": net_key,
                            "cell": cell,
                        }
                    )
                continue
            if not cell.has_location:
                continue

            point = self._timing_cell_scene_point(
                cell,
                bounds,
                origin_x,
                origin_y,
                scale,
                location_divisor,
            )
            if point is None:
                continue
            instance_key = self._instance_lookup_key(cell.instance_name)
            if not instance_key:
                continue

            group = grouped_cells.setdefault(
                instance_key,
                {
                    "cell": cell,
                    "points": [],
                    "data_types": [],
                },
            )
            group["points"].append(point)
            group["data_types"].append(data_type)

            sequence = cell_sequence_by_type.setdefault(data_type, [])
            if not sequence or sequence[-1] != instance_key:
                sequence.append(instance_key)

            row_sequence = row_sequence_by_type.setdefault(data_type, [])
            if (
                not row_sequence
                or row_sequence[-1]["kind"] != "cell"
                or row_sequence[-1]["key"] != instance_key
            ):
                row_sequence.append(
                    {
                        "kind": "cell",
                        "key": instance_key,
                        "cell": cell,
                    }
                )

        self._bridge_arrival_to_data_path_startpoint(
            grouped_cells,
            cell_sequence_by_type,
            row_sequence_by_type,
        )

        averaged_points: dict[str, QtCore.QPointF] = {}
        for instance_key, group in grouped_cells.items():
            points = group["points"]
            if not points:
                continue
            averaged_points[instance_key] = QtCore.QPointF(
                sum(point.x() for point in points) / len(points),
                sum(point.y() for point in points) / len(points),
            )

        timing_cell_radius = self._timing_cell_radius(averaged_points)
        timing_net_count, edge_net_infos = self._add_timing_net_labels(
            scene,
            row_sequence_by_type,
            averaged_points,
        )
        edge_data_types: dict[tuple[str, str], set[str]] = {}
        for data_type, sequence in cell_sequence_by_type.items():
            for idx in range(len(sequence) - 1):
                start_key = sequence[idx]
                end_key = sequence[idx + 1]
                if start_key == end_key:
                    continue
                if start_key not in averaged_points or end_key not in averaged_points:
                    continue
                edge_key = (start_key, end_key)
                edge_data_types.setdefault(edge_key, set()).add(data_type)

        for (start_key, end_key), data_types in edge_data_types.items():
            data_type = self._preferred_timing_cell_type(list(data_types))
            net_info = edge_net_infos.get((start_key, end_key), {})
            self._add_arrow_line(
                scene,
                averaged_points[start_key],
                averaged_points[end_key],
                self._timing_path_color(data_type),
                timing_cell_radius,
                data_types,
                net_info.get("name", ""),
                net_info.get("delay", ""),
            )

        for instance_key, group in grouped_cells.items():
            point = averaged_points.get(instance_key)
            if point is None:
                continue
            data_type = self._preferred_timing_cell_type(group["data_types"])
            self._add_timing_cell_item(
                scene,
                group["cell"],
                point,
                self._timing_path_color(data_type),
                timing_cell_radius,
                group["data_types"],
            )

        return len(averaged_points), timing_net_count

    def _add_timing_net_labels(
        self,
        scene: QtWidgets.QGraphicsScene,
        row_sequence_by_type: dict[str, list[dict]],
        averaged_points: dict[str, QtCore.QPointF],
    ) -> tuple[int, dict[tuple[str, str], dict[str, str]]]:
        rendered_count = 0
        rendered_keys = set()
        edge_net_infos: dict[tuple[str, str], dict[str, str]] = {}
        for data_type, rows in row_sequence_by_type.items():
            for idx, row in enumerate(rows):
                if row.get("kind") != "net":
                    continue
                net_cell = row.get("cell")
                if net_cell is None:
                    continue
                start_row = self._nearest_cell_row(rows, idx, -1)
                end_row = self._nearest_cell_row(rows, idx, 1)
                start_key = str((start_row or {}).get("key") or "")
                end_key = str((end_row or {}).get("key") or "")
                if not start_key or not end_key or start_key == end_key:
                    continue
                if start_key not in averaged_points or end_key not in averaged_points:
                    continue

                render_key = (data_type, start_key, end_key, row.get("key"))
                if render_key in rendered_keys:
                    continue
                rendered_keys.add(render_key)
                end_cell = (end_row or {}).get("cell")
                edge_net_infos.setdefault(
                    (start_key, end_key),
                    {
                        "name": net_cell.instance_name,
                        "delay": str(getattr(end_cell, "incr", "") or "").strip(),
                    },
                )
                rendered_count += 1
        return rendered_count, edge_net_infos

    @staticmethod
    def _nearest_cell_key(rows: list[dict], start_idx: int, step: int) -> str:
        row = MainUIView._nearest_cell_row(rows, start_idx, step)
        return str((row or {}).get("key") or "")

    @staticmethod
    def _nearest_cell_row(rows: list[dict], start_idx: int, step: int) -> dict | None:
        idx = start_idx + step
        while 0 <= idx < len(rows):
            row = rows[idx]
            if row.get("kind") == "cell":
                return row
            idx += step
        return None

    def _bridge_arrival_to_data_path_startpoint(
        self,
        grouped_cells: dict[str, dict],
        sequence_by_type: dict[str, list[str]],
        row_sequence_by_type: dict[str, list[dict]],
    ) -> None:
        arrival_sequence = sequence_by_type.get("arrival") or []
        data_path_sequence = sequence_by_type.get("data_path") or []
        if not arrival_sequence or not data_path_sequence:
            return

        startpoint_key = data_path_sequence[0]
        if startpoint_key not in grouped_cells:
            return

        if arrival_sequence[-1] != startpoint_key:
            arrival_sequence.append(startpoint_key)

        data_types = grouped_cells[startpoint_key].setdefault("data_types", [])
        if "arrival" not in self._normalize_timing_data_types(data_types):
            data_types.append("arrival")

        arrival_rows = row_sequence_by_type.get("arrival") or []
        if not arrival_rows:
            return
        last_row = arrival_rows[-1]
        if last_row.get("kind") == "cell" and last_row.get("key") == startpoint_key:
            return
        arrival_rows.append(
            {
                "kind": "cell",
                "key": startpoint_key,
                "cell": grouped_cells[startpoint_key]["cell"],
            }
        )

    def _timing_cell_scene_point(
        self,
        cell: TimingPathCell,
        bounds: tuple[float, float, float, float],
        origin_x: float,
        origin_y: float,
        scale: float,
        location_divisor: float,
    ) -> QtCore.QPointF | None:
        min_x, _min_y, _max_x, max_y = bounds
        x_value = cell.x / location_divisor
        y_value = cell.y / location_divisor
        x = origin_x + ((x_value - min_x) * scale)
        y = origin_y + ((max_y - y_value) * scale)
        if not math.isfinite(x) or not math.isfinite(y):
            return None
        return QtCore.QPointF(x, y)

    def _timing_location_divisor(
        self,
        cells: list[TimingPathCell],
        bounds: tuple[float, float, float, float],
    ) -> float:
        min_x, min_y, max_x, max_y = bounds
        candidates = [1.0, 10.0, 100.0, 1000.0, 10000.0]
        best_divisor = 1.0
        best_score = -1
        for divisor in candidates:
            score = 0
            for cell in cells:
                x_value = cell.x / divisor
                y_value = cell.y / divisor
                if min_x <= x_value <= max_x and min_y <= y_value <= max_y:
                    score += 1
            if score > best_score:
                best_score = score
                best_divisor = divisor
        return best_divisor

    def _add_timing_cell_item(
        self,
        scene: QtWidgets.QGraphicsScene,
        cell: TimingPathCell,
        point: QtCore.QPointF,
        color: QtGui.QColor,
        radius: float,
        data_types: list[str],
    ) -> None:
        pen = QtGui.QPen(QtCore.Qt.PenStyle.NoPen)
        brush = QtGui.QBrush(color)
        item = scene.addEllipse(
            QtCore.QRectF(
                point.x() - radius,
                point.y() - radius,
                radius * 2,
                radius * 2,
            ),
            pen,
            brush,
        )
        item.setZValue(5)
        item.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        item.setData(0, cell.instance_name)
        self._register_scene_item(cell.instance_name, item)
        self._register_timing_visibility_item(item, data_types)

    def _add_timing_net_item(
        self,
        scene: QtWidgets.QGraphicsScene,
        cell: TimingPathCell,
        center: QtCore.QPointF,
        color: QtGui.QColor,
        data_types: set[str],
    ) -> None:
        item = TimingNetLabelItem(cell.instance_name, center, color)
        item.setZValue(6)
        scene.addItem(item)
        self._register_scene_item(cell.instance_name, item)
        self._register_timing_visibility_item(item, data_types)

    def _add_arrow_line(
        self,
        scene: QtWidgets.QGraphicsScene,
        start: QtCore.QPointF,
        end: QtCore.QPointF,
        color: QtGui.QColor,
        cell_radius: float,
        data_types: set[str],
        selectable_name: str = "",
        net_delay: str = "",
    ) -> None:
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length = math.hypot(dx, dy)
        if length <= cell_radius * 2:
            return

        unit_x = dx / length
        unit_y = dy / length
        line_start = QtCore.QPointF(
            start.x() + unit_x * cell_radius,
            start.y() + unit_y * cell_radius,
        )
        line_end = QtCore.QPointF(
            end.x() - unit_x * cell_radius,
            end.y() - unit_y * cell_radius,
        )
        line_length = math.hypot(
            line_end.x() - line_start.x(),
            line_end.y() - line_start.y(),
        )
        if line_length <= 0:
            return

        line_item = scene.addLine(
            QtCore.QLineF(line_start, line_end),
            _timing_arrow_pen(color),
        )
        line_item.setZValue(3)
        if selectable_name:
            line_item.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
            line_item.setData(0, selectable_name)
            self._register_scene_item(selectable_name, line_item)
        self._register_timing_visibility_item(line_item, data_types)

        if selectable_name:
            hit_pen = QtGui.QPen(QtGui.QColor(255, 255, 255, 1))
            hit_pen.setWidthF(12.0)
            hit_pen.setCosmetic(True)
            hit_pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
            hit_item = scene.addLine(QtCore.QLineF(line_start, line_end), hit_pen)
            hit_item.setZValue(4)
            hit_item.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
            hit_item.setData(0, selectable_name)
            self._register_scene_item(selectable_name, hit_item)
            self._register_timing_visibility_item(hit_item, data_types)

        arrow_head = TimingArrowHeadItem(line_start, line_end, color)
        arrow_head.setZValue(3)
        if selectable_name:
            arrow_head.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
            arrow_head.setData(0, selectable_name)
            self._register_scene_item(selectable_name, arrow_head)
        scene.addItem(arrow_head)
        self._register_timing_visibility_item(arrow_head, data_types)

        delay_text = str(net_delay or "").strip()
        if selectable_name and delay_text:
            delay_center = QtCore.QPointF(
                (line_start.x() + line_end.x()) / 2,
                (line_start.y() + line_end.y()) / 2,
            )
            delay_item = TimingNetDelayLabelItem(
                delay_text,
                delay_center,
                color,
                selectable_name,
            )
            delay_item.setZValue(7)
            scene.addItem(delay_item)
            self._register_timing_visibility_item(delay_item, data_types)

    @staticmethod
    def _timing_cell_radius(points: dict[str, QtCore.QPointF]) -> float:
        cell_points = list(points.values())
        if len(cell_points) < 2:
            return TIMING_CELL_BASE_RADIUS

        min_distance = math.inf
        for idx, start in enumerate(cell_points[:-1]):
            for end in cell_points[idx + 1 :]:
                distance = math.hypot(end.x() - start.x(), end.y() - start.y())
                if distance < min_distance:
                    min_distance = distance

        if not math.isfinite(min_distance):
            return TIMING_CELL_BASE_RADIUS
        if min_distance <= 0:
            return TIMING_CELL_MIN_RADIUS
        return max(
            TIMING_CELL_MIN_RADIUS,
            min(TIMING_CELL_BASE_RADIUS, min_distance * TIMING_CELL_DISTANCE_RATIO),
        )

    @staticmethod
    def _preferred_timing_cell_type(data_types: list[str]) -> str:
        normalized = [str(data_type or "").strip().lower() for data_type in data_types]
        if "arrival" in normalized:
            return "arrival"
        if "data_path" in normalized:
            return "data_path"
        if "required" in normalized:
            return "required"
        return normalized[0] if normalized else "path"

    @staticmethod
    def _timing_path_color(data_type: str) -> QtGui.QColor:
        if data_type == "required":
            return QtGui.QColor("#f472b6")
        if data_type == "arrival":
            return QtGui.QColor("#60a5fa")
        return QtGui.QColor("#f8fafc")

    @staticmethod
    def _normalize_timing_data_types(data_types) -> tuple[str, ...]:
        if isinstance(data_types, str):
            raw_values = data_types.split(",")
        else:
            raw_values = list(data_types or [])
        normalized = []
        seen = set()
        for value in raw_values:
            data_type = str(value or "").strip().lower()
            if not data_type or data_type in seen:
                continue
            seen.add(data_type)
            normalized.append(data_type)
        return tuple(normalized)

    def _register_timing_visibility_item(
        self,
        item: QtWidgets.QGraphicsItem,
        data_types,
    ) -> None:
        normalized = self._normalize_timing_data_types(data_types)
        item.setData(TIMING_DATA_TYPES_ROLE, ",".join(normalized))
        self._timing_visibility_items.append(item)

    def _enabled_timing_data_types(self) -> set[str]:
        enabled = set()
        if self.checkBox_LC.isChecked():
            enabled.add("arrival")
        if self.checkBox_DP.isChecked():
            enabled.add("data_path")
        if self.checkBox_CC.isChecked():
            enabled.add("required")
        return enabled

    def _update_timing_visibility(self) -> None:
        if not hasattr(self, "_timing_visibility_items"):
            return
        enabled = self._enabled_timing_data_types()
        for item in self._timing_visibility_items:
            data_types = set(self._normalize_timing_data_types(item.data(TIMING_DATA_TYPES_ROLE)))
            visible_data_types = data_types & enabled
            item.setVisible(bool(visible_data_types))
            if not visible_data_types:
                continue
            color = self._timing_path_color(
                self._preferred_timing_cell_type(list(visible_data_types))
            )
            if isinstance(item, QtWidgets.QGraphicsEllipseItem):
                item.setBrush(QtGui.QBrush(color))
            elif isinstance(item, QtWidgets.QGraphicsLineItem):
                item.setPen(_timing_arrow_pen(color))
            elif isinstance(item, TimingArrowHeadItem):
                item.set_color(color)
            elif isinstance(item, TimingNetDelayLabelItem):
                item.set_color(color)
            elif isinstance(item, TimingNetLabelItem):
                item.set_color(color)

    def _register_scene_item(
        self,
        instance_name: str,
        item: QtWidgets.QGraphicsItem,
    ) -> None:
        key = self._instance_lookup_key(instance_name)
        if not key:
            return
        self._scene_items_by_instance.setdefault(key, []).append(item)

    def _handle_canvas_object_clicked(self, instance_name: str) -> None:
        self.instance_name_edit.setText(str(instance_name or ""))
        self._select_instance_by_name(
            instance_name,
            self.graphicsView.last_object_click_scene_pos(),
        )

    def _select_instance_from_edit(self) -> None:
        self._select_instance_by_name(self.instance_name_edit.text())

    def _select_instance_by_name(
        self,
        instance_name: str,
        anchor_scene_pos: QtCore.QPointF | None = None,
    ) -> bool:
        selected_instance = str(instance_name or "").strip()
        key = self._instance_lookup_key(selected_instance)
        scene = self.graphicsView.scene()
        if scene is None:
            return False

        scene.clearSelection()
        self._clear_selection_highlights()
        items = self._scene_items_by_instance.get(key, [])
        if not items:
            return False

        for item in items:
            item.setSelected(True)
        self._add_selection_highlight(items[0], anchor_scene_pos)
        self.selected_instance = selected_instance
        self.instance_name_edit.setText(selected_instance)
        if anchor_scene_pos is not None:
            self.graphicsView.centerOn(anchor_scene_pos)
        else:
            self.graphicsView.centerOn(items[0])
        self.instance_selected.emit(selected_instance)
        return True

    def _clear_selection_highlights(self) -> None:
        self._timing_visibility_items = [
            item
            for item in self._timing_visibility_items
            if item not in self._selection_highlight_items
        ]
        for item in self._selection_highlight_items:
            scene = item.scene()
            if scene is not None:
                scene.removeItem(item)
        self._selection_highlight_items = []
        self._selection_anchor_item = None
        self._selection_anchor_scene_pos = None
        self._selection_label_item = None

    def _add_selection_highlight(
        self,
        item: QtWidgets.QGraphicsItem,
        anchor_scene_pos: QtCore.QPointF | None = None,
    ) -> None:
        scene = item.scene()
        if scene is None:
            return
        self._selection_anchor_item = item
        center = (
            QtCore.QPointF(anchor_scene_pos)
            if anchor_scene_pos is not None
            else item.sceneBoundingRect().center()
        )
        self._selection_anchor_scene_pos = QtCore.QPointF(center)
        halo = SelectionHaloItem(center)
        halo.setZValue(30)
        data_types = item.data(TIMING_DATA_TYPES_ROLE)
        if data_types:
            self._register_timing_visibility_item(halo, data_types)
        scene.addItem(halo)
        self._selection_highlight_items.append(halo)
        if data_types:
            name = str(item.data(0) or "").strip()
            if name:
                color = self._timing_path_color(
                    self._preferred_timing_cell_type(
                        list(self._normalize_timing_data_types(
                            data_types
                        ))
                    )
                )
                label = TimingNetLabelItem(
                    name,
                    self._selection_label_center(center),
                    color,
                )
                label.setZValue(31)
                self._register_timing_visibility_item(label, data_types)
                scene.addItem(label)
                self._selection_highlight_items.append(label)
                self._selection_label_item = label

    def _selection_label_center(self, halo_center: QtCore.QPointF) -> QtCore.QPointF:
        transform = self.graphicsView.transform()
        scale_y = math.hypot(transform.m21(), transform.m22())
        scene_offset = SelectionHaloItem.label_offset_px() / max(scale_y, 0.001)
        return QtCore.QPointF(halo_center.x(), halo_center.y() - scene_offset)

    def _reposition_selection_label(self) -> None:
        if self._selection_anchor_scene_pos is None or self._selection_label_item is None:
            return
        if self._selection_label_item.scene() is None:
            return
        center = self._selection_anchor_scene_pos
        self._selection_label_item.setPos(self._selection_label_center(center))

    @staticmethod
    def _instance_lookup_key(instance_name: str) -> str:
        return str(instance_name or "").strip().lower()

    def _zoom_canvas(self, factor: float) -> None:
        self._auto_fit_scene = False
        self.graphicsView.scale(float(factor), float(factor))
        self._reposition_selection_label()

    def _fit_scene_to_view(self) -> None:
        scene = self.graphicsView.scene()
        if scene is None:
            return
        target_rect = scene.itemsBoundingRect()
        if target_rect.isNull() or not target_rect.isValid():
            target_rect = scene.sceneRect()
        target_rect = target_rect.adjusted(-24, -24, 24, 24)
        self.graphicsView.fitInView(
            target_rect,
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
        )
        self._auto_fit_scene = True
        self._reposition_selection_label()
