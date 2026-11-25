from __future__ import annotations

from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView
from .level3_view import ExpandableTextCell


class DrvLevel2View(BaseReportView):
    _EXPANDABLE_HEADERS = {
        "capacitance": {"Pin"},
        "min_pulse": {"Pin"},
        "noise_src": {"Pin", "Net"},
        "noise_ep": {"Pin", "Net"},
        "clock_trans": {"Drive Pin", "Violation Pin"},
        "data_trans": {"Drive Pin", "Violation Pin"},
        "double_switch_si": {"Victim Net"},
    }

    _COLUMN_WEIGHT_OVERRIDES = {
        "capacitance": {
            "CID": 0.45,
            "View": 0.55,
            "Block": 0.65,
            "Pin": 5.2,
            "Require Cap": 0.8,
            "Actual Cap": 0.8,
            "Slack": 0.7,
        },
        "min_pulse": {
            "ID": 0.45,
            "View": 0.55,
            "Block": 0.65,
            "Pin": 4.2,
            "Required Pulse Width": 1.0,
            "Actual Pulse Width": 1.0,
            "Slack": 0.75,
            "Clock": 1.2,
        },
        "noise_src": {
            "NID": 0.45,
            "View": 0.55,
            "Block": 0.65,
            "Noise Region": 1.0,
            "Pin": 2.8,
            "Net": 2.8,
            "Width": 0.7,
            "Height": 0.7,
            "Slack": 0.7,
        },
        "noise_ep": {
            "NID": 0.45,
            "View": 0.55,
            "Block": 0.65,
            "Noise Region": 1.0,
            "Pin": 2.8,
            "Net": 2.8,
            "Width": 0.7,
            "Height": 0.7,
            "Slack": 0.7,
        },
        "clock_trans": {
            "NID": 0.45,
            "View": 0.55,
            "Block": 0.65,
            "Drive Pin": 2.8,
            "Drive Cell": 1.1,
            "Violation Pin": 2.8,
            "Violation Cell": 1.1,
            "Max TR": 0.65,
            "Worst TR": 0.65,
            "Slack": 0.65,
        },
        "data_trans": {
            "NID": 0.45,
            "View": 0.55,
            "Block": 0.65,
            "Drive Pin": 2.8,
            "Drive Cell": 1.1,
            "Violation Pin": 2.8,
            "Violation Cell": 1.1,
            "Max TR": 0.65,
            "Worst TR": 0.65,
            "Slack": 0.65,
        },
        "double_switch_si": {
            "ID": 0.45,
            "View": 0.55,
            "Block": 0.65,
            "Victim Net": 4.0,
            "Switch Direction": 1.1,
            "Actual Bump Height": 1.0,
            "Required Bump Height": 1.1,
            "Slack": 0.75,
        },
    }

    def __init__(
        self,
        repository,
        version_id: int,
        metric_key: str,
        block_key: str = "all",
        view_id: Optional[int] = None,
        page: int = 1,
        rows_per_page: int = 2000,
        parent=None,
    ):
        super().__init__(repository, parent)
        self.version_id = int(version_id)
        self.metric_key = str(metric_key or "")
        self.block_key = (block_key or "all").lower()
        self.view_id = int(view_id) if view_id not in (None, "") else None
        self.current_page = max(1, int(page or 1))
        self.rows_per_page = max(1, int(rows_per_page or 2000))
        self._point_cells: list[ExpandableTextCell] = []
        self.data = self.repository.get_drv_level2_data(
            self.version_id,
            self.metric_key,
            self.block_key,
            self.view_id,
            page=self.current_page,
            rows_per_page=self.rows_per_page,
        )
        self.current_page = max(1, int(self.data.page or self.current_page))
        self.rows_per_page = max(1, int(self.data.rows_per_page or self.rows_per_page))
        self.total_rows = max(0, int(self.data.total_rows or 0))
        self.total_pages = max(1, (self.total_rows + self.rows_per_page - 1) // self.rows_per_page)

        self.add_header(
            f"{self.data.version.version_name} DRV Level2 - {self.data.metric_label}",
            self._subtitle_text(),
        )
        self._build_filters()
        self._build_table()
        self._build_pagination()

    def _subtitle_text(self) -> str:
        view_text = "All Views"
        if self.data.selected_view_id is not None:
            for view in self.data.view_options:
                if view.view_id == self.data.selected_view_id:
                    view_text = view.view_label
                    break
        return (
            f"Block: {self.data.selected_block_key.upper()} | "
            f"View: {view_text} | Rows: {self.total_rows}"
        )

    def _build_filters(self) -> None:
        layout = QtWidgets.QHBoxLayout()
        layout.setSpacing(8)

        self.block_combo = QtWidgets.QComboBox()
        for block in self.data.block_options:
            self.block_combo.addItem(block.block_label, block.block_key)
        block_index = self.block_combo.findData(self.data.selected_block_key)
        if block_index >= 0:
            self.block_combo.setCurrentIndex(block_index)
        layout.addWidget(self._build_filter_label("Block"))
        layout.addWidget(self.block_combo)

        self.view_combo = QtWidgets.QComboBox()
        self.view_combo.addItem("All Views", None)
        for view in self.data.view_options:
            self.view_combo.addItem(view.view_label, view.view_id)
        if self.data.selected_view_id is not None:
            view_index = self.view_combo.findData(self.data.selected_view_id)
            if view_index >= 0:
                self.view_combo.setCurrentIndex(view_index)
        layout.addWidget(self._build_filter_label("View"))
        layout.addWidget(self.view_combo)
        layout.addStretch(1)

        self.block_combo.currentIndexChanged.connect(self._reload_with_filters)
        self.view_combo.currentIndexChanged.connect(self._reload_with_filters)
        self.root_layout.addLayout(layout)

    def _build_filter_label(self, text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("filterLabel")
        return label

    def _build_table(self) -> None:
        self.table = self.make_table(
            self.data.headers,
            column_weights=self._column_weights(),
        )
        self.table.setObjectName("drvLevel2Table")
        self.table.setWordWrap(self._uses_wrapped_text_items())
        self.table.setTextElideMode(QtCore.Qt.TextElideMode.ElideMiddle)
        if self._uses_wrapped_text_items():
            self._apply_compact_table_font(self.table)
        self.table.setRowCount(len(self.data.rows))

        for row_idx, row in enumerate(self.data.rows):
            for col_idx, header in enumerate(self.data.headers):
                value = row.get(header, "")
                status = "fail" if header == "Slack" and self._is_negative(value) else ""
                
                # 初始渲染直接填值，並套用折行
                if self._is_expandable_header(header):
                    item_text = ExpandableTextCell._add_anywhere_breaks(value)
                else:
                    item_text = value
                
                item = self.make_table_item(item_text, status=status)
                item.setToolTip(value)
                if self._uses_wrapped_text_items():
                    item.setTextAlignment(
                        QtCore.Qt.AlignmentFlag.AlignLeft
                        | QtCore.Qt.AlignmentFlag.AlignTop
                    )
                self.table.setItem(row_idx, col_idx, item)
            # 初始先不 setCellWidget，交給背景非同步定時器

        self.table.apply_column_widths()
        self.add_table(self.table)
        self.table.resizeRowsToContents()

        # 啟動非同步加載定時器
        self.pending_rows = list(enumerate(self.data.rows))
        self.render_timer = QtCore.QTimer(self)
        self.render_timer.timeout.connect(self._render_next_batch)
        self.render_timer.start(5)

    def _render_next_batch(self) -> None:
        if not self.pending_rows:
            if self.render_timer:
                self.render_timer.stop()
            return

        batch = []
        for _ in range(50):
            if not self.pending_rows:
                break
            batch.append(self.pending_rows.pop(0))

        for row_idx, row in batch:
            for col_idx, header in enumerate(self.data.headers):
                if self._is_expandable_header(header):
                    value = row.get(header, "")
                    # 清空底層文字，防重影
                    item = self.table.item(row_idx, col_idx)
                    if item:
                        item.setText("")
                    # 注入 Selectable QLabel (ExpandableTextCell)
                    self.table.setCellWidget(
                        row_idx,
                        col_idx,
                        self._build_expandable_cell(value, self.table, row_idx),
                    )

        # 針對這批 50 行做行高自適應
        for row_idx, _ in batch:
            self.table.resizeRowToContents(row_idx)

        if not self.pending_rows:
            if self.render_timer:
                self.render_timer.stop()

    def _build_expand_controls(self) -> None:
        layout = QtWidgets.QHBoxLayout()
        layout.setSpacing(8)

        self.toggle_all_button = AnimatedButton("全部展開全文")
        self.toggle_all_button.setObjectName("drvLevel2ToggleAll")
        self.toggle_all_button.setCheckable(True)
        self.toggle_all_button.clicked.connect(self._toggle_all_points)
        layout.addWidget(self.toggle_all_button)
        layout.addStretch(1)
        self.root_layout.addLayout(layout)

    def _build_expandable_cell(
        self,
        text: str,
        table: QtWidgets.QTableWidget,
        row_idx: int,
    ) -> ExpandableTextCell:
        cell = ExpandableTextCell(text)
        cell.expanded_changed.connect(
            lambda _expanded=False, target_row=row_idx: table.resizeRowToContents(target_row)
        )
        self._point_cells.append(cell)
        return cell

    def _toggle_all_points(self, checked: bool) -> None:
        for cell in self._point_cells:
            cell.set_expanded(bool(checked))
        self.toggle_all_button.setText("全部收合" if checked else "全部展開全文")

    def _expandable_headers(self) -> set[str]:
        return self._EXPANDABLE_HEADERS.get(self.data.metric_key, set())

    def _is_expandable_header(self, header: str) -> bool:
        return header in self._expandable_headers()

    def _uses_wrapped_text_items(self) -> bool:
        return self.data.metric_key == "min_pulse"

    @staticmethod
    def _apply_compact_table_font(table: QtWidgets.QTableWidget) -> None:
        font = QtGui.QFont(table.font())
        font.setPointSize(10)
        table.setFont(font)
        table.horizontalHeader().setFont(font)

    def _column_weights(self) -> list[float]:
        overrides = self._COLUMN_WEIGHT_OVERRIDES.get(self.data.metric_key, {})
        return [
            float(overrides.get(header, self._default_column_weight(header)))
            for header in self.data.headers
        ]

    @staticmethod
    def _default_column_weight(header: str) -> float:
        if header in {"ID", "CID", "NID"}:
            return 0.45
        if header == "View":
            return 0.55
        if header == "Block":
            return 0.65
        if header in {"Pin", "Net", "Drive Pin", "Violation Pin", "Victim Net"}:
            return 2.8
        if header in {"Drive Cell", "Violation Cell", "Clock", "Noise Region"}:
            return 1.1
        return 0.75

    def _build_pagination(self) -> None:
        layout = QtWidgets.QHBoxLayout()
        layout.setSpacing(6)

        meta = QtWidgets.QLabel(self._page_meta_text())
        meta.setObjectName("drvLevel2PageMeta")
        layout.addWidget(meta)

        prev_button = AnimatedButton("上一頁")
        prev_button.setObjectName("drvLevel2PrevPage")
        prev_button.setEnabled(self.current_page > 1)
        prev_button.clicked.connect(lambda _checked=False: self._go_to_page(self.current_page - 1))
        layout.addWidget(prev_button)

        for token in self._compact_page_tokens(self.current_page, self.total_pages):
            if token == "..":
                dot = QtWidgets.QLabel("..")
                dot.setObjectName("drvLevel2PageDot")
                layout.addWidget(dot)
                continue
            page_num = int(token)
            button = AnimatedButton(str(page_num))
            button.setObjectName("drvLevel2PageNumber")
            button.setEnabled(page_num != self.current_page)
            button.clicked.connect(lambda _checked=False, target=page_num: self._go_to_page(target))
            layout.addWidget(button)

        next_button = AnimatedButton("下一頁")
        next_button.setObjectName("drvLevel2NextPage")
        next_button.setEnabled(self.current_page < self.total_pages)
        next_button.clicked.connect(lambda _checked=False: self._go_to_page(self.current_page + 1))
        layout.addWidget(next_button)
        layout.addStretch(1)
        self.root_layout.addLayout(layout)

    def _page_meta_text(self) -> str:
        if self.total_rows <= 0:
            return "第 1/1 頁 (Rows 0-0 / 0)"
        start = ((self.current_page - 1) * self.rows_per_page) + 1
        end = min(self.total_rows, self.current_page * self.rows_per_page)
        return f"第 {self.current_page}/{self.total_pages} 頁 (Rows {start}-{end} / {self.total_rows})"

    def _reload_with_filters(self) -> None:
        self.navigate_requested.emit(
            "drv_level2",
            {
                "version_id": self.version_id,
                "metric_key": self.data.metric_key,
                "block_key": self.block_combo.currentData(),
                "view_id": self.view_combo.currentData(),
            },
        )

    def _go_to_page(self, page: int) -> None:
        target_page = min(max(1, int(page)), self.total_pages)
        if target_page == self.current_page:
            return
        self.navigate_requested.emit(
            "drv_level2",
            {
                "version_id": self.version_id,
                "metric_key": self.data.metric_key,
                "block_key": self.data.selected_block_key,
                "view_id": self.data.selected_view_id,
                "page": target_page,
            },
        )

    @staticmethod
    def _is_negative(value: str) -> bool:
        try:
            return float(value) < 0
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _compact_page_tokens(current: int, total: int) -> list[int | str]:
        if total <= 0:
            return []
        keep = {1, total, current - 1, current, current + 1}
        keep.update(range(10, total + 1, 10))
        pages = sorted(page for page in keep if 1 <= page <= total)
        tokens: list[int | str] = []
        previous = None
        for page in pages:
            if previous is not None and page - previous > 1:
                tokens.append("..")
            tokens.append(page)
            previous = page
        return tokens
