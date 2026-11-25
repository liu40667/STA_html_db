from __future__ import annotations

import html

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView, USER_ROLE


ANYWHERE_BREAK = "\u200b"
ANYWHERE_BREAK_THRESHOLD = 24


class Level3View(BaseReportView):
    HEADERS = [
        "PID",
        "Start Point",
        "End Point",
        "Launch Latency",
        "Capture Latency",
        "Data Latency",
        "Clock Skew",
        "Slack (No Derate)",
        "Slack",
    ]

    def __init__(
        self,
        repository,
        version_id: int,
        view_id: int,
        block_id: int,
        mode: str,
        gid: int,
        page: int = 1,
        rows_per_page: int = 1000,
        parent=None,
    ):
        super().__init__(repository, parent)
        self.current_page = max(1, int(page or 1))
        self.rows_per_page = max(1, int(rows_per_page or 1000))
        self._point_cells: list[ExpandableTextCell] = []
        self.data = self.repository.get_level3_data(
            int(version_id),
            int(view_id),
            int(block_id),
            mode,
            int(gid),
            page=self.current_page,
            rows_per_page=self.rows_per_page,
        )
        group = self.data.group
        self.add_header(
            "Timing Path Level3",
            (
                f"{group.mode.capitalize()} | Block: {group.block_key} | "
                f"View: {group.view_label} | GID: {group.gid_label} | "
                f"{group.launch_clock} -> {group.capture_clock}"
            ),
        )
        self.current_page = max(1, int(self.data.page or self.current_page))
        self.rows_per_page = max(1, int(self.data.rows_per_page or self.rows_per_page))
        self.total_rows = int(self.data.total_rows)
        self.total_pages = max(1, (self.total_rows + self.rows_per_page - 1) // self.rows_per_page)
        self.current_page = min(self.current_page, self.total_pages)
        self._build_table()

    def _build_table(self) -> None:
        self._build_controls()
        table = self.make_table(
            self.HEADERS,
            column_weights=[0.45, 2.8, 2.8, 0.7, 0.7, 0.7, 0.65, 0.85, 0.65],
        )
        table.setWordWrap(True)
        table.itemClicked.connect(self._open_level4)
        page_rows = self._current_page_rows()
        table.setRowCount(len(page_rows))
        
        for row_idx, row in enumerate(page_rows):
            payload = {
                "version_id": row.version_id,
                "view_id": row.view_id,
                "block_id": row.block_id,
                "mode": row.mode,
                "gid": row.gid,
                "pid": row.pid,
            }
            values = [
                row.pid_label,
                row.start_point_pin,
                row.end_point_pin,
                f"{row.launch_latency:.4f}",
                f"{row.capture_latency:.4f}",
                f"{row.data_latency:.4f}",
                f"{row.clock_skew:.4f}",
                self.repository.format_metric(row.slack_no_derate, "wns"),
                self.repository.format_metric(row.slack, "wns"),
            ]
            for col_idx, value in enumerate(values):
                status = ""
                if col_idx in (7, 8):
                    numeric = row.slack_no_derate if col_idx == 7 else row.slack
                    status = "" if numeric is None else ("fail" if numeric < 0 else "pass")
                # 初始渲染直接填值，並套用原版 Anywhere Breaks 折行
                display_val = (
                    ExpandableTextCell._add_anywhere_breaks(value)
                    if col_idx in (1, 2)
                    else ("" if col_idx == 0 else value)
                )
                item = self.make_table_item(
                    display_val,
                    status=status,
                    payload=payload,
                )
                item.setToolTip(value)
                table.setItem(row_idx, col_idx, item)
            table.setCellWidget(
                row_idx,
                0,
                self._build_pid_link(row.pid_label, payload),
            )
            # Start/End Point 先保留 item 文字，再由背景定時器分批換成可搜尋元件。

        table.apply_column_widths()
        self.add_table(table)
        table.resizeRowsToContents()
        
        self.table = table
        self.pending_rows = list(enumerate(page_rows))
        self.render_timer = QtCore.QTimer(self)
        self.render_timer.timeout.connect(self._render_next_batch)
        self.render_timer.start(5)  # 每 5 毫秒在背景加載 50 行

        self._build_pagination_controls()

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
            # 清空底層文字，避免跟覆蓋上去的 QLabel 產生重影
            item_start = self.table.item(row_idx, 1)
            if item_start:
                item_start.setText("")
            item_end = self.table.item(row_idx, 2)
            if item_end:
                item_end.setText("")

            # 注入 Selectable QLabel
            self.table.setCellWidget(row_idx, 1, self._build_point_cell(row.start_point_pin, self.table, row_idx))
            self.table.setCellWidget(row_idx, 2, self._build_point_cell(row.end_point_pin, self.table, row_idx))

        # 針對這批 50 行單獨觸發行高自適應
        for row_idx, _ in batch:
            self.table.resizeRowToContents(row_idx)

        if not self.pending_rows:
            if self.render_timer:
                self.render_timer.stop()

    def _build_controls(self) -> None:
        layout = QtWidgets.QHBoxLayout()
        layout.setSpacing(8)

        self.toggle_all_button = AnimatedButton("全部展開全文")
        self.toggle_all_button.setObjectName("level3ToggleAll")
        self.toggle_all_button.setCheckable(True)
        self.toggle_all_button.clicked.connect(self._toggle_all_points)
        layout.addWidget(self.toggle_all_button)
        layout.addStretch(1)
        self.root_layout.addLayout(layout)

    def _build_pagination_controls(self) -> None:
        layout = QtWidgets.QHBoxLayout()
        layout.setSpacing(6)

        meta = QtWidgets.QLabel(self._page_meta_text())
        meta.setObjectName("level3PageMeta")
        layout.addWidget(meta)

        prev_button = AnimatedButton("上一頁")
        prev_button.setObjectName("level3PrevPage")
        prev_button.setEnabled(self.current_page > 1)
        prev_button.clicked.connect(lambda _checked=False: self._go_to_page(self.current_page - 1))
        layout.addWidget(prev_button)

        for token in self._compact_page_tokens(self.current_page, self.total_pages):
            if token == "..":
                dot = QtWidgets.QLabel("..")
                dot.setObjectName("level3PageDot")
                layout.addWidget(dot)
                continue
            page_num = int(token)
            button = AnimatedButton(str(page_num))
            button.setObjectName("level3PageNumber")
            button.setEnabled(page_num != self.current_page)
            button.clicked.connect(lambda _checked=False, target=page_num: self._go_to_page(target))
            if page_num == self.current_page:
                button.setStyleSheet(
                    "QPushButton { background: #475569; font-weight: 700; }"
                )
            layout.addWidget(button)

        next_button = AnimatedButton("下一頁")
        next_button.setObjectName("level3NextPage")
        next_button.setEnabled(self.current_page < self.total_pages)
        next_button.clicked.connect(lambda _checked=False: self._go_to_page(self.current_page + 1))
        layout.addWidget(next_button)
        layout.addStretch(1)
        self.root_layout.addLayout(layout)

    def _page_meta_text(self) -> str:
        if self.total_rows == 0:
            return "第 1/1 頁 (Rows 0-0 / 0)"
        start = ((self.current_page - 1) * self.rows_per_page) + 1
        end = min(self.total_rows, self.current_page * self.rows_per_page)
        return f"第 {self.current_page}/{self.total_pages} 頁 (Rows {start}-{end} / {self.total_rows})"

    def _current_page_rows(self):
        return self.data.rows

    def _go_to_page(self, page: int) -> None:
        group = self.data.group
        target_page = min(max(1, int(page)), self.total_pages)
        self.navigate_requested.emit(
            "level3",
            {
                "version_id": group.version_id,
                "view_id": group.view_id,
                "block_id": group.block_id,
                "mode": group.mode,
                "gid": group.gid,
                "page": target_page,
            },
        )

    def _build_point_cell(
        self,
        text: str,
        table: QtWidgets.QTableWidget,
        row_idx: int,
    ) -> ExpandableTextCell:
        cell = ExpandableTextCell(text)
        cell.expanded_changed.connect(
            lambda _expanded=False, target_row=row_idx: table.resizeRowToContents(
                target_row
            )
        )
        self._point_cells.append(cell)
        return cell

    def _toggle_all_points(self, checked: bool) -> None:
        for cell in self._point_cells:
            cell.set_expanded(bool(checked))
        self.toggle_all_button.setText("全部收合" if checked else "全部展開全文")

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

    def _open_level4(self, item: QtWidgets.QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        payload = item.data(USER_ROLE)
        if not payload:
            return
        self.navigate_requested.emit("level4", payload)

    def _build_pid_link(self, text: str, payload: dict) -> QtWidgets.QPushButton:
        button = AnimatedButton(text)
        button.setObjectName("level3PidLink")
        button.setFlat(True)
        button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        button.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: 0;
                border-radius: 3px;
                color: #38bdf8;
                font-weight: 700;
                padding: 1px 3px;
                text-align: left;
            }
            QPushButton:hover {
                text-decoration: underline;
                background: rgba(56, 189, 248, 0.16);
            }
            """
        )
        button.clicked.connect(
            lambda _checked=False, route_payload=dict(payload): self.navigate_requested.emit(
                "level4",
                route_payload,
            )
        )
        return button


class ExpandableTextCell(QtWidgets.QWidget):
    expanded_changed = QtCore.Signal(bool)

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.full_text = str(text or "")
        self._expanded = True
        self._search_query = ""
        self._search_was_expanded: bool | None = None

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(0)

        self.label = QtWidgets.QLabel()
        self.label.setObjectName("level3PointText")
        self.label.setToolTip(self.full_text)
        self.label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.label)
        self._refresh_text()

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        if not self._expanded and not self._search_query:
            self._refresh_text()

    def set_expanded(self, expanded: bool) -> None:
        if self._search_query:
            self._search_query = ""
            self._search_was_expanded = None
        if self._expanded == bool(expanded):
            return
        self._expanded = bool(expanded)
        self._refresh_text()
        self.expanded_changed.emit(self._expanded)

    def is_expanded(self) -> bool:
        return self._expanded

    def apply_search_highlight(self, query: str) -> bool:
        query = str(query or "")
        spans = self._match_spans(self.full_text, query)
        if not spans:
            self.clear_search_highlight()
            return False

        if not self._search_query:
            self._search_was_expanded = self._expanded
        was_expanded = self._expanded
        self._search_query = query
        self._expanded = True
        self.label.setWordWrap(True)
        self.label.setTextFormat(QtCore.Qt.TextFormat.RichText)
        self.label.setText(self._highlight_html(self.full_text, spans))
        if not was_expanded:
            self.expanded_changed.emit(True)
        return True

    def clear_search_highlight(self) -> None:
        if not self._search_query:
            return
        restore_expanded = self._search_was_expanded
        self._search_query = ""
        self._search_was_expanded = None
        changed = restore_expanded is not None and self._expanded != restore_expanded
        if restore_expanded is not None:
            self._expanded = restore_expanded
        self._refresh_text()
        if changed:
            self.expanded_changed.emit(self._expanded)

    def _refresh_text(self) -> None:
        self.label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setText(self._add_anywhere_breaks(self.full_text))

    @staticmethod
    def _add_anywhere_breaks(text: str) -> str:
        chunks = []
        token = []

        def flush_token() -> None:
            if not token:
                return
            token_text = "".join(token)
            if len(token_text) > ANYWHERE_BREAK_THRESHOLD:
                chunks.append(ANYWHERE_BREAK.join(token_text))
            else:
                chunks.append(token_text)
            token.clear()

        for char in str(text or ""):
            if char.isspace():
                flush_token()
                chunks.append(char)
            else:
                token.append(char)
        flush_token()
        return "".join(chunks)

    @classmethod
    def _highlight_html(cls, text: str, spans: list[tuple[int, int]]) -> str:
        pieces = []
        cursor = 0
        for start, end in spans:
            if cursor < start:
                pieces.append(cls._escaped_wrappable_text(text[cursor:start]))
            pieces.append(
                (
                    '<span style="background-color: #fef08a; color: #020617;">'
                    f"{cls._escaped_wrappable_text(text[start:end])}</span>"
                )
            )
            cursor = end
        if cursor < len(text):
            pieces.append(cls._escaped_wrappable_text(text[cursor:]))
        return "".join(pieces)

    @classmethod
    def _escaped_wrappable_text(cls, text: str) -> str:
        return html.escape(cls._add_anywhere_breaks(text), quote=False)

    @classmethod
    def _match_spans(cls, text: str, query: str) -> list[tuple[int, int]]:
        text = str(text or "")
        query = str(query or "")
        query_plain = query.replace(ANYWHERE_BREAK, "")
        if not text or not query_plain:
            return []

        spans = cls._direct_match_spans(text, query_plain)
        if spans:
            return spans

        query_compact = cls._compact_search_text(query_plain)
        if not query_compact:
            return []

        compact_chars = []
        compact_to_original = []
        for idx, char in enumerate(text):
            if char == ANYWHERE_BREAK or char.isspace():
                continue
            compact_chars.append(char)
            compact_to_original.append(idx)

        compact_text = "".join(compact_chars).lower()
        query_lower = query_compact.lower()
        spans = []
        start = 0
        step = max(1, len(query_lower))
        while True:
            match_idx = compact_text.find(query_lower, start)
            if match_idx < 0:
                break
            original_start = compact_to_original[match_idx]
            original_end = compact_to_original[match_idx + len(query_lower) - 1] + 1
            spans.append((original_start, original_end))
            start = match_idx + step
        return spans

    @staticmethod
    def _direct_match_spans(text: str, query: str) -> list[tuple[int, int]]:
        spans = []
        text_lower = text.lower()
        query_lower = query.lower()
        start = 0
        step = max(1, len(query_lower))
        while True:
            match_idx = text_lower.find(query_lower, start)
            if match_idx < 0:
                break
            spans.append((match_idx, match_idx + len(query)))
            start = match_idx + step
        return spans

    @staticmethod
    def _compact_search_text(text: str) -> str:
        return "".join(
            char for char in str(text or "") if char != ANYWHERE_BREAK and not char.isspace()
        )
