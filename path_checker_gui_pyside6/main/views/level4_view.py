from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView


class AutoFitRawTimingTextEdit(QtWidgets.QTextEdit):
    line_clicked = QtCore.Signal(int)

    _RAW_MAX_POINT_SIZE = 11.0
    _RAW_MIN_POINT_SIZE = 10.0
    _RAW_STEP_POINT_SIZE = 0.5
    _HORIZONTAL_SCROLL_FACTOR = 0.35

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        base_font = QtGui.QFont("Menlo")
        base_font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        base_font.setPointSizeF(self._RAW_MAX_POINT_SIZE)
        self._raw_base_font = QtGui.QFont(base_font)
        self._raw_max_point_size = self._RAW_MAX_POINT_SIZE
        self._raw_min_point_size = self._RAW_MIN_POINT_SIZE
        self._manual_point_size = None
        self._horizontal_scroll_remainder = 0.0
        self.setFont(self._raw_base_font)

    def setPlainText(self, text: str) -> None:
        super().setPlainText(text)
        QtCore.QTimer.singleShot(0, self.fit_text_to_width)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        QtCore.QTimer.singleShot(0, self.fit_text_to_width)

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            cursor = self.cursorForPosition(event.position().toPoint())
            self.line_clicked.emit(cursor.block().blockNumber())
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        pixel_delta = event.pixelDelta()
        angle_delta = event.angleDelta()
        horizontal_delta = pixel_delta.x() if pixel_delta.x() else angle_delta.x()
        vertical_delta = pixel_delta.y() if pixel_delta.y() else angle_delta.y()
        if horizontal_delta and abs(horizontal_delta) > abs(vertical_delta):
            self._scroll_horizontally(horizontal_delta, bool(pixel_delta.x()))
            event.accept()
            return
        super().wheelEvent(event)

    def _scroll_horizontally(self, delta: int, is_pixel_delta: bool) -> None:
        scroll_bar = self.horizontalScrollBar()
        if scroll_bar.maximum() <= scroll_bar.minimum():
            return

        if is_pixel_delta:
            scroll_amount = float(delta) * self._HORIZONTAL_SCROLL_FACTOR
        else:
            notch_count = float(delta) / 120.0
            scroll_amount = (
                notch_count
                * max(float(scroll_bar.singleStep()), 1.0)
                * self._HORIZONTAL_SCROLL_FACTOR
            )

        self._horizontal_scroll_remainder += scroll_amount
        whole_step = int(self._horizontal_scroll_remainder)
        if whole_step == 0 and self._horizontal_scroll_remainder:
            whole_step = 1 if self._horizontal_scroll_remainder > 0 else -1
        self._horizontal_scroll_remainder -= whole_step
        scroll_bar.setValue(scroll_bar.value() - whole_step)

    def fit_text_to_width(self) -> None:
        text = self.toPlainText()
        if not text:
            return

        if self._manual_point_size is not None:
            fitted_font = QtGui.QFont(self._raw_base_font)
            fitted_font.setPointSizeF(float(self._manual_point_size))
            self.setFont(fitted_font)
            return

        available_width = max(20, self.viewport().width() - 8)
        point_size = self._raw_max_point_size
        while point_size > self._raw_min_point_size:
            if self._widest_line_width(text, point_size) <= available_width:
                break
            point_size = max(
                self._raw_min_point_size,
                point_size - self._RAW_STEP_POINT_SIZE,
            )

        fitted_font = QtGui.QFont(self._raw_base_font)
        fitted_font.setPointSizeF(point_size)
        if abs(self.font().pointSizeF() - fitted_font.pointSizeF()) > 0.01:
            self.setFont(fitted_font)

    def set_font_size(self, point_size: float) -> None:
        """Set an explicit raw-path font size, bypassing width auto-fit."""
        size = max(self._raw_min_point_size, min(self._RAW_MAX_POINT_SIZE * 3, float(point_size)))
        self._manual_point_size = size
        fitted_font = QtGui.QFont(self._raw_base_font)
        fitted_font.setPointSizeF(size)
        self.setFont(fitted_font)

    def _widest_line_width(self, text: str, point_size: float) -> float:
        test_font = QtGui.QFont(self._raw_base_font)
        test_font.setPointSizeF(point_size)
        metrics = QtGui.QFontMetricsF(test_font)
        return max(metrics.horizontalAdvance(line) for line in text.split("\n"))


class Level4View(BaseReportView):
    _CRITICAL_TAG_HOVER_SCALE = 1.08
    _CRITICAL_TAG_HORIZONTAL_PADDING = 42
    _CRITICAL_TAG_MIN_HEIGHT = 34

    STYLE_PALETTE = {
        "cyan": ("#06b6d4", "#032b3a", "#cffafe", "#22d3ee", "#0c4a6e", "#ecfeff"),
        "amber": ("#f59e0b", "#3b2403", "#fffbeb", "#fbbf24", "#92400e", "#ffffff"),
        "rose": ("#f43f5e", "#3f0a24", "#ffe4e6", "#fb7185", "#9f1239", "#fff1f2"),
        "violet": ("#8b5cf6", "#2e1065", "#f3e8ff", "#a78bfa", "#5b21b6", "#faf5ff"),
        "emerald": ("#10b981", "#022c22", "#d1fae5", "#34d399", "#047857", "#ecfdf5"),
        "indigo": ("#6366f1", "#1e1b4b", "#e0e7ff", "#818cf8", "#4338ca", "#eef2ff"),
        "magenta": ("#ec4899", "#4a044e", "#fce7f3", "#f472b6", "#be185d", "#fff1f2"),
        "olive": ("#65a30d", "#1f2f06", "#f7fee7", "#84cc16", "#4d7c0f", "#fefce8"),
        "crimson": ("#ef4444", "#450a0a", "#fee2e2", "#f87171", "#b91c1c", "#fef2f2"),
        "azure": ("#3b82f6", "#0b1736", "#dbeafe", "#60a5fa", "#1d4ed8", "#eff6ff"),
        "yellow": ("#f59e0b", "#3b2a05", "#fef3c7", "#facc15", "#a16207", "#fffbeb"),
        "fuchsia": ("#d946ef", "#4a044e", "#fae8ff", "#e879f9", "#a21caf", "#fdf4ff"),
        "lime": ("#84cc16", "#1a2e05", "#ecfccb", "#a3e635", "#4d7c0f", "#f7fee7"),
        "gold": ("#fbbf24", "#3a2a03", "#fef3c7", "#fcd34d", "#a16207", "#fffbeb"),
        "copper": ("#c47a3a", "#3a210d", "#fde7d7", "#dd9f67", "#8c4f20", "#fff2e8"),
        "teal": ("#14b8a6", "#042f2e", "#ccfbf1", "#2dd4bf", "#0f766e", "#f0fdfa"),
        "brown": ("#92400e", "#451a03", "#fef3c7", "#d97706", "#78350f", "#fffbeb"),
        "slate": ("#64748b", "#1e293b", "#f8fafc", "#94a3b8", "#273449", "#ffffff"),
    }

    def __init__(
        self,
        repository,
        version_id: int,
        view_id: int,
        block_id: int,
        mode: str,
        gid: int,
        pid: int,
        parent=None,
    ):
        super().__init__(repository, parent)
        self.data = self.repository.get_level4_data(
            int(version_id),
            int(view_id),
            int(block_id),
            mode,
            int(gid),
            int(pid),
        )
        self._critical_buttons: dict[str, QtWidgets.QPushButton] = {}
        self._raw_text_line_starts: list[int] = []
        self._timing_instance_by_line_idx = self._timing_instance_lookup_by_line_idx()
        self._selected_instance_name = ""
        self._build_ui()

    def _build_ui(self) -> None:
        group = self.data.group
        path = self.data.path
        self.add_header(
            "Timing Path Level4",
            (
                f"{group.mode.capitalize()} | Block: {group.block_key} | "
                f"View: {group.view_label} | GID: {group.gid_label} | PID: {path.pid_label}"
            ),
        )
        action_layout = QtWidgets.QHBoxLayout()
        action_layout.setSpacing(8)
        action_layout.addWidget(self._build_mainui_button())
        action_layout.addStretch(1)
        self.root_layout.addLayout(action_layout)

        self.add_section_title("Critical Path Finder")
        tag_layout = QtWidgets.QHBoxLayout()
        tag_layout.setSpacing(8)
        if self.data.critical_actions:
            for action in self.data.critical_actions:
                tag = self._build_critical_tag(action)
                tag_layout.addWidget(tag)
        else:
            empty = QtWidgets.QLabel("No active critical flags.")
            empty.setObjectName("pageSubtitle")
            tag_layout.addWidget(empty)
        tag_layout.addStretch(1)
        self.root_layout.addLayout(tag_layout)

        self.add_section_title("Raw Timing Path")
        raw = AutoFitRawTimingTextEdit()
        raw.setPlainText(self.data.raw_timing_path)
        raw.setObjectName("level4RawTimingPath")
        raw.line_clicked.connect(self._open_mainui_for_raw_line)
        self.raw_text = raw
        self.root_layout.addWidget(raw, 1)
        self._raw_text_line_starts = self._line_start_positions(raw.toPlainText())
        self._apply_critical_highlights()

    def _build_critical_tag(self, action) -> QtWidgets.QPushButton:
        tag = AnimatedButton(action.label, hover_scale=self._CRITICAL_TAG_HOVER_SCALE)
        tag.setObjectName("level4CriticalTag")
        tag.setCheckable(True)
        tag.setChecked(True)
        tag.setToolTip(f"{len(action.targets)} target(s)")
        tag.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        tag.setStyleSheet(self._critical_tag_stylesheet(action.style))
        tag.setMinimumWidth(self._critical_tag_min_width(action.label, tag.font()))
        tag.setMinimumHeight(self._CRITICAL_TAG_MIN_HEIGHT)
        tag.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Minimum,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        tag.toggled.connect(lambda _checked=False: self._apply_critical_highlights())
        self._critical_buttons[action.action_id] = tag
        return tag

    def _apply_critical_highlights(self) -> None:
        if not hasattr(self, "raw_text"):
            return

        selections = []
        for action in self.data.critical_actions:
            button = self._critical_buttons.get(action.action_id)
            if button is not None and not button.isChecked():
                continue
            color = self._style_highlight_color(action.style)
            background = self._style_highlight_background_color(action.style)
            for target in action.targets:
                selection = self._target_extra_selection(target, color, background)
                if selection is not None:
                    selections.append(selection)
        selections.extend(self._selected_instance_extra_selections())
        self.raw_text.setExtraSelections(selections)

    def highlight_instance(self, instance_name: str) -> bool:
        self._selected_instance_name = str(instance_name or "").strip()
        matched = bool(self._selected_instance_targets(self._selected_instance_name))
        self._apply_critical_highlights()
        if matched:
            self._scroll_raw_text_to_instance(self._selected_instance_name)
        return matched

    def _selected_instance_extra_selections(
        self,
    ) -> list[QtWidgets.QTextEdit.ExtraSelection]:
        selections = []
        for target in self._selected_instance_targets(self._selected_instance_name):
            selection = self._target_extra_selection(
                target,
                QtGui.QColor("#020617"),
                QtGui.QColor("#facc15"),
            )
            if selection is None:
                continue
            selection.format.setFontWeight(QtGui.QFont.Weight.Bold)
            selections.append(selection)
        return selections

    def _selected_instance_targets(self, instance_name: str) -> list[dict]:
        key = self._instance_lookup_key(instance_name)
        if not key or not hasattr(self, "raw_text"):
            return []

        lines = self.raw_text.toPlainText().split("\n")
        targets = []
        for line_idx, current_instance in self._timing_instance_by_line_idx.items():
            if self._instance_lookup_key(current_instance) != key:
                continue
            if line_idx < 0 or line_idx >= len(lines):
                continue
            start_idx, end_idx = self._instance_span_in_line(
                lines[line_idx],
                current_instance,
            )
            targets.append(
                {
                    "line_idx": int(line_idx),
                    "start_idx": start_idx,
                    "end_idx": end_idx,
                }
            )
        return targets

    def _scroll_raw_text_to_instance(self, instance_name: str) -> None:
        targets = self._selected_instance_targets(instance_name)
        if not targets:
            return
        first_target = targets[0]
        line_idx = int(first_target["line_idx"])
        if line_idx < 0 or line_idx >= len(self._raw_text_line_starts):
            return
        cursor = QtGui.QTextCursor(self.raw_text.document())
        cursor.setPosition(
            self._raw_text_line_starts[line_idx] + int(first_target["start_idx"])
        )
        self.raw_text.setTextCursor(cursor)
        self.raw_text.ensureCursorVisible()

    @staticmethod
    def _instance_span_in_line(line_text: str, instance_name: str) -> tuple[int, int]:
        text = str(line_text or "")
        instance = str(instance_name or "").strip()
        if not text:
            return 0, 0
        if instance:
            start_idx = text.find(instance)
            if start_idx < 0:
                start_idx = text.lower().find(instance.lower())
            if start_idx >= 0:
                return start_idx, start_idx + len(instance)
        return 0, len(text)

    def _target_extra_selection(
        self,
        target: dict,
        color: QtGui.QColor,
        background: QtGui.QColor,
    ) -> QtWidgets.QTextEdit.ExtraSelection | None:
        try:
            line_idx = int(target.get("line_idx"))
        except (TypeError, ValueError):
            return None

        lines = self.raw_text.toPlainText().split("\n")
        if line_idx < 0 or line_idx >= len(lines) or line_idx >= len(self._raw_text_line_starts):
            return None

        line_text = lines[line_idx]
        start_pos = self._raw_text_line_starts[line_idx]
        end_pos = start_pos + len(line_text)
        try:
            start_idx = int(target.get("start_idx"))
            end_idx = int(target.get("end_idx"))
        except (TypeError, ValueError):
            start_idx = 0
            end_idx = len(line_text)

        if start_idx < 0 or end_idx <= start_idx or end_idx > len(line_text):
            start_idx = 0
            end_idx = len(line_text)

        cursor = QtGui.QTextCursor(self.raw_text.document())
        cursor.setPosition(start_pos + start_idx)
        cursor.setPosition(
            min(end_pos, start_pos + end_idx),
            QtGui.QTextCursor.MoveMode.KeepAnchor,
        )

        selection = QtWidgets.QTextEdit.ExtraSelection()
        selection.cursor = cursor
        selection.format.setForeground(color)
        selection.format.setBackground(background)
        return selection

    @classmethod
    def _critical_tag_stylesheet(cls, style: str) -> str:
        border, bg, text, active_border, active_bg, active_text = cls._style_colors(style)
        return f"""
            QPushButton#level4CriticalTag {{
                border: 1px solid {border};
                background: {bg};
                color: {text};
                border-radius: 5px;
                padding: 6px 18px;
            }}
            QPushButton#level4CriticalTag:hover {{
                background: {active_bg};
            }}
            QPushButton#level4CriticalTag:checked {{
                border-color: {active_border};
                background: {active_bg};
                color: {active_text};
                font-weight: 700;
            }}
        """

    @classmethod
    def _critical_tag_min_width(cls, label: str, font: QtGui.QFont) -> int:
        tag_font = QtGui.QFont(font)
        tag_font.setBold(True)
        if tag_font.pointSizeF() > 0:
            tag_font.setPointSizeF(tag_font.pointSizeF() * cls._CRITICAL_TAG_HOVER_SCALE)
        metrics = QtGui.QFontMetricsF(tag_font)
        return int(metrics.horizontalAdvance(str(label or "")) + cls._CRITICAL_TAG_HORIZONTAL_PADDING)

    @classmethod
    def _style_highlight_color(cls, style: str) -> QtGui.QColor:
        return QtGui.QColor(cls._style_colors(style)[3])

    @classmethod
    def _style_highlight_background_color(cls, style: str) -> QtGui.QColor:
        color = QtGui.QColor(cls._style_colors(style)[3])
        color.setAlpha(84)
        return color

    @classmethod
    def _style_colors(cls, style: str) -> tuple[str, str, str, str, str, str]:
        return cls.STYLE_PALETTE.get(str(style or "").lower(), cls.STYLE_PALETTE["slate"])

    @staticmethod
    def _line_start_positions(text: str) -> list[int]:
        starts = []
        position = 0
        for line in str(text or "").split("\n"):
            starts.append(position)
            position += len(line) + 1
        return starts

    @staticmethod
    def _instance_lookup_key(instance_name: str) -> str:
        return str(instance_name or "").strip().lower()

    def _build_mainui_button(self) -> QtWidgets.QPushButton:
        button = AnimatedButton("Main UI")
        button.setObjectName("level4MainUiButton")
        button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        button.setIcon(self._mainui_icon())
        button.setIconSize(QtCore.QSize(30, 30))
        button.setToolTip("Open Main UI with this timing path context")
        button.clicked.connect(lambda _checked=False: self._open_mainui())
        return button

    def _timing_instance_lookup_by_line_idx(self) -> dict[int, str]:
        timing_path_id = self.data.timing_path_id
        if timing_path_id is None:
            return {}
        lookup = {}
        for cell in self.repository.get_timing_path_cells(int(timing_path_id)):
            lookup[int(cell.line_idx)] = cell.instance_name
        return lookup

    def _open_mainui_for_raw_line(self, line_idx: int) -> None:
        instance_name = self._timing_instance_by_line_idx.get(int(line_idx), "")
        if not instance_name:
            return
        self.highlight_instance(instance_name)
        self._open_mainui(selected_instance=instance_name)

    def mainui_context_params(self, selected_instance: str = "") -> dict:
        group = self.data.group
        path = self.data.path
        params = {
            "version_id": self.data.version.version_id,
            "version_name": self.data.version.version_name,
            "view": group.view_label,
            "block": group.block_key,
            "mode": group.mode,
            "gid": group.gid_label,
            "pid": path.pid_label,
            "timing_path_id": self.data.timing_path_id,
            "startpoint": self.data.start_point_pin,
            "endpoint": self.data.end_point_pin,
            "lastcommonpoint": self.data.last_common_point,
        }
        if selected_instance:
            params["selected_instance"] = str(selected_instance)
        return params

    def _open_mainui(self, selected_instance: str = "") -> None:
        self.mainui_window_requested.emit(
            self.mainui_context_params(selected_instance)
        )

    @staticmethod
    def _mainui_icon() -> QtGui.QIcon:
        pixmap = QtGui.QPixmap(48, 48)
        pixmap.fill(QtCore.Qt.GlobalColor.transparent)

        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(QtGui.QColor("#64748b"), 2))
        painter.setBrush(QtGui.QColor("#1e293b"))
        painter.drawRoundedRect(QtCore.QRectF(3, 3, 42, 42), 5, 5)

        painter.setPen(QtGui.QPen(QtGui.QColor("#cbd5e1"), 2))
        painter.setBrush(QtGui.QColor("#f8fafc"))
        painter.drawRect(10, 26, 7, 12)
        painter.drawRect(20, 12, 7, 26)
        painter.drawRect(30, 20, 7, 18)

        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor("#10b981"))
        painter.drawRect(8, 38, 32, 5)
        painter.end()
        return QtGui.QIcon(pixmap)
