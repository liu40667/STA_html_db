from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from PySide6 import QtCore, QtGui, QtWidgets

from .config import UiSettings
from .repository import StaReportRepository
from .views.home_view import HomeView
from .views.drv_level1_view import DrvLevel1View
from .views.drv_level2_view import DrvLevel2View
from .views.level1_view import Level1View
from .views.level2_view import Level2View
from .views.level3_view import ANYWHERE_BREAK, ExpandableTextCell, Level3View
from .views.level4_view import Level4View
from .views.skip_error_view import SkipErrorView
from .views.MainUI import MainUIView
from .views.base import AnimatedButton


@dataclass(frozen=True)
class Route:
    name: str
    params: Dict


class MainWindow(QtWidgets.QMainWindow):
    def __init__(
        self,
        repository: StaReportRepository,
        ui_settings: UiSettings | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.repository = repository
        self.ui_settings = ui_settings or UiSettings()
        self.setWindowTitle("STA Visual Analysis PySide")
        self.resize(1300, 850)
        self._history: List[Route] = []
        self._history_index = -1
        self._search_matches: List[dict] = []
        self._search_index = -1
        self._highlighted_widgets: List[QtWidgets.QWidget] = []
        self._highlighted_table_items: List[
            tuple[QtWidgets.QTableWidgetItem, QtGui.QBrush, QtGui.QBrush]
        ] = []
        self._mainui_window: QtWidgets.QMainWindow | None = None
        self._mainui_view: MainUIView | None = None

        root = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        toolbar = QtWidgets.QHBoxLayout()
        self.back_button = AnimatedButton("◀")
        self.back_button.setFixedWidth(44)
        self.forward_button = AnimatedButton("▶")
        self.forward_button.setFixedWidth(44)
        self.home_button = AnimatedButton("Home")
        self.location = QtWidgets.QLineEdit()
        self.location.setReadOnly(True)
        toolbar.addWidget(self.back_button)
        toolbar.addWidget(self.forward_button)
        toolbar.addWidget(self.home_button)
        toolbar.addWidget(self.location, 1)
        layout.addLayout(toolbar)

        self.find_bar = QtWidgets.QWidget()
        self.find_bar.setObjectName("globalFindBar")
        self.find_bar.setVisible(False)
        find_layout = QtWidgets.QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(0, 0, 0, 0)
        find_layout.setSpacing(6)

        find_label = QtWidgets.QLabel("搜尋")
        self.find_input = QtWidgets.QLineEdit()
        self.find_input.setObjectName("globalFindInput")
        self.find_input.setPlaceholderText("搜尋目前頁面")
        self.find_prev_button = AnimatedButton("上一個")
        self.find_prev_button.setObjectName("globalFindPrev")
        self.find_next_button = AnimatedButton("下一個")
        self.find_next_button.setObjectName("globalFindNext")
        self.find_result_label = QtWidgets.QLabel("0 / 0")
        self.find_result_label.setObjectName("globalFindResult")
        self.find_close_button = AnimatedButton("×")
        self.find_close_button.setObjectName("globalFindClose")
        self.find_close_button.setFixedWidth(34)

        find_layout.addWidget(find_label)
        find_layout.addWidget(self.find_input, 1)
        find_layout.addWidget(self.find_result_label)
        find_layout.addWidget(self.find_prev_button)
        find_layout.addWidget(self.find_next_button)
        find_layout.addWidget(self.find_close_button)
        layout.addWidget(self.find_bar)

        self.stack = QtWidgets.QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.back_button.clicked.connect(self.go_back)
        self.forward_button.clicked.connect(self.go_forward)
        self.home_button.clicked.connect(lambda: self.navigate("home", {}))
        self.find_input.textChanged.connect(self._refresh_search_matches)
        self.find_input.returnPressed.connect(lambda: self._go_to_search_match(1))
        self.find_prev_button.clicked.connect(lambda _checked=False: self._go_to_search_match(-1))
        self.find_next_button.clicked.connect(lambda _checked=False: self._go_to_search_match(1))
        self.find_close_button.clicked.connect(self.hide_find_bar)

        self.find_shortcut = QtGui.QShortcut(
            QtGui.QKeySequence.StandardKey.Find,
            self,
        )
        self.find_shortcut.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        self.find_shortcut.activated.connect(self.show_find_bar)
        self.navigate("home", {})

    def navigate(self, name: str, params: Dict) -> None:
        route = Route(name, dict(params))
        if self._history_index >= 0:
            current = self._history[self._history_index]
            if current == route:
                self._show_route(route)
                return
        if self._history_index < len(self._history) - 1:
            self._history = self._history[: self._history_index + 1]
        self._history.append(route)
        self._history_index = len(self._history) - 1
        self._show_route(route)

    def go_back(self) -> None:
        if self._history_index <= 0:
            return
        self._history_index -= 1
        self._show_route(self._history[self._history_index])

    def go_forward(self) -> None:
        if self._history_index >= len(self._history) - 1:
            return
        self._history_index += 1
        self._show_route(self._history[self._history_index])

    def _show_route(self, route: Route) -> None:
        self._clear_search_highlights()
        widget = self._create_view(route)
        widget.navigate_requested.connect(self.navigate)
        widget.mainui_window_requested.connect(self.show_mainui_window)
        widget.instance_selected.connect(self._sync_level4_selected_instance)
        old = self.stack.currentWidget()
        self.stack.addWidget(widget)
        self.stack.setCurrentWidget(widget)
        if old is not None:
            self.stack.removeWidget(old)
            old.deleteLater()
        self.location.setText(self._route_url(route))
        self._refresh_buttons()
        self._sync_open_mainui_window(widget)
        if self.find_bar.isVisible() and self.find_input.text().strip():
            QtCore.QTimer.singleShot(0, self._refresh_search_matches)

    def _create_view(self, route: Route) -> QtWidgets.QWidget:
        name = route.name
        params = route.params
        if name == "home":
            return HomeView(self.repository)
        if name == "level1":
            return Level1View(self.repository, int(params["version_id"]))
        if name == "drv_level1":
            return DrvLevel1View(self.repository, int(params["version_id"]))
        if name == "level2":
            return Level2View(
                self.repository,
                int(params["version_id"]),
                params.get("block_key", "all"),
                params.get("mode", "setup"),
                params.get("view_id"),
                params.get("path_group"),
            )
        if name == "drv_level2":
            return DrvLevel2View(
                self.repository,
                int(params["version_id"]),
                params["metric_key"],
                params.get("block_key", "all"),
                params.get("view_id"),
                int(params.get("page", 1) or 1),
                self.ui_settings.drv_level2_rows_per_page,
            )
        if name == "level3":
            return Level3View(
                self.repository,
                int(params["version_id"]),
                int(params["view_id"]),
                int(params["block_id"]),
                params["mode"],
                int(params["gid"]),
                int(params.get("page", 1) or 1),
                self.ui_settings.level3_rows_per_page,
            )
        if name == "level4":
            return Level4View(
                self.repository,
                int(params["version_id"]),
                int(params["view_id"]),
                int(params["block_id"]),
                params["mode"],
                int(params["gid"]),
                int(params["pid"]),
            )
        if name == "skip_error":
            return SkipErrorView(self.repository, params.get("skip_error_id"))
        if name == "mainui":
            return self._create_mainui_view(params)
        raise ValueError(f"Unknown route: {name}")

    def _create_mainui_view(self, params: Dict) -> MainUIView:
        context = params.get("context", "")
        if not context and {"version_name", "view", "gid", "pid"} & set(params):
            context = (
                f"{params.get('version_name', '')} | "
                f"View: {params.get('view', '')} | "
                f"GID: {params.get('gid', '')} | PID: {params.get('pid', '')}"
            ).strip(" |")
        return MainUIView(
            self.repository,
            params.get("startpoint", ""),
            params.get("endpoint", ""),
            params.get("lastcommonpoint", ""),
            context,
            params.get("timing_path_id"),
            params.get("selected_instance", ""),
        )

    def show_mainui_window(self, params: Dict) -> None:
        if self._mainui_window is None or self._mainui_view is None:
            view = self._create_mainui_view(dict(params or {}))
            view.instance_selected.connect(self._sync_level4_selected_instance)
            window = QtWidgets.QMainWindow(self)
            window.setObjectName("mainUiFloatingWindow")
            window.setWindowTitle("Path Checker Main UI")
            window.resize(1180, 760)
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
            window.setCentralWidget(view)
            window.destroyed.connect(
                lambda _obj=None: self._clear_mainui_window_reference()
            )
            self._mainui_window = window
            self._mainui_view = view
        else:
            self._mainui_view.load_timing_path_context(dict(params or {}))

        self._mainui_window.show()
        self._mainui_window.raise_()
        self._mainui_window.activateWindow()

    def _clear_mainui_window_reference(self) -> None:
        self._mainui_window = None
        self._mainui_view = None

    def _sync_open_mainui_window(self, widget: QtWidgets.QWidget) -> None:
        if self._mainui_window is None or self._mainui_view is None:
            return
        if not isinstance(widget, Level4View):
            return
        self._mainui_view.load_timing_path_context(widget.mainui_context_params())

    def _sync_level4_selected_instance(self, instance_name: str) -> None:
        current = self.stack.currentWidget()
        if not isinstance(current, Level4View):
            return
        current.highlight_instance(instance_name)

    def _route_url(self, route: Route) -> str:
        if not route.params:
            return f"sta://{route.name}"
        param_text = "&".join(
            f"{key}={value}" for key, value in sorted(route.params.items()) if value is not None
        )
        return f"sta://{route.name}?{param_text}"

    def _refresh_buttons(self) -> None:
        self.back_button.setEnabled(self._history_index > 0)
        self.forward_button.setEnabled(self._history_index < len(self._history) - 1)

    def show_find_bar(self) -> None:
        self.find_bar.setVisible(True)
        self.find_input.setFocus()
        self.find_input.selectAll()
        self._refresh_search_matches()

    def hide_find_bar(self) -> None:
        self.find_bar.setVisible(False)
        self._clear_search_state()
        current = self.stack.currentWidget()
        if current is not None:
            current.setFocus()

    def _clear_search_state(self) -> None:
        self._clear_search_highlights()
        self._search_matches = []
        self._search_index = -1
        self.find_result_label.setText("0 / 0")
        self.find_prev_button.setEnabled(False)
        self.find_next_button.setEnabled(False)

    def _refresh_search_matches(self) -> None:
        query = self.find_input.text().strip()
        if not query or not self._compact_search_text(query):
            self._clear_search_state()
            return

        self._clear_search_highlights()
        self._search_matches = self._collect_search_matches(query)
        self._search_index = 0 if self._search_matches else -1
        self._update_search_status()
        if self._search_index >= 0:
            self._activate_search_match(self._search_matches[self._search_index])
        self._restore_find_focus()

    def _go_to_search_match(self, step: int) -> None:
        if not self._search_matches:
            self._update_search_status()
            return
        self._search_index = (self._search_index + step) % len(self._search_matches)
        self._update_search_status()
        self._activate_search_match(self._search_matches[self._search_index])
        self._restore_find_focus()

    def _update_search_status(self) -> None:
        total = len(self._search_matches)
        current = self._search_index + 1 if self._search_index >= 0 else 0
        self.find_result_label.setText(f"{current} / {total}")
        self.find_prev_button.setEnabled(total > 1)
        self.find_next_button.setEnabled(total > 0)

    def _collect_search_matches(self, query: str) -> List[dict]:
        root = self.stack.currentWidget()
        if root is None:
            return []

        matches: List[dict] = []
        query_plain = self._plain_search_text(query).lower()
        query_compact = self._compact_search_text(query).lower()

        for text_edit in root.findChildren(QtWidgets.QTextEdit):
            text = text_edit.toPlainText()
            start = 0
            while True:
                index = text.lower().find(query_plain, start)
                if index < 0:
                    break
                cursor = QtGui.QTextCursor(text_edit.document())
                cursor.setPosition(index)
                cursor.setPosition(index + len(query_plain), QtGui.QTextCursor.MoveMode.KeepAnchor)
                matches.append({"kind": "text_edit", "widget": text_edit, "cursor": cursor})
                start = index + max(1, len(query_plain))

        for table in root.findChildren(QtWidgets.QTableWidget):
            for row in range(table.rowCount()):
                for col in range(table.columnCount()):
                    texts = []
                    item = table.item(row, col)
                    if item is not None:
                        texts.extend([item.text(), item.toolTip()])
                    cell_widget = table.cellWidget(row, col)
                    if isinstance(cell_widget, ExpandableTextCell):
                        if self._texts_contain_query(
                            [cell_widget.full_text],
                            query_plain,
                            query_compact,
                        ):
                            matches.append(
                                {
                                    "kind": "expandable_cell",
                                    "table": table,
                                    "row": row,
                                    "col": col,
                                    "cell": cell_widget,
                                    "query": query,
                                }
                            )
                        continue
                    if cell_widget is not None:
                        texts.extend(self._widget_texts(cell_widget))
                    if self._texts_contain_query(texts, query_plain, query_compact):
                        matches.append(
                            {
                                "kind": "table",
                                "table": table,
                                "row": row,
                                "col": col,
                            }
                        )

        for widget in root.findChildren(QtWidgets.QWidget):
            if isinstance(widget, (QtWidgets.QTableWidget, QtWidgets.QTextEdit)):
                continue
            if self._has_parent_of_type(widget, (QtWidgets.QTableWidget, QtWidgets.QTextEdit)):
                continue
            texts = self._direct_widget_texts(widget)
            if self._texts_contain_query(texts, query_plain, query_compact):
                matches.append({"kind": "widget", "widget": widget})
        return matches

    def _activate_search_match(self, match: dict) -> None:
        self._clear_search_highlights()
        kind = match.get("kind")
        if kind == "text_edit":
            text_edit = match["widget"]
            text_edit.setTextCursor(QtGui.QTextCursor(match["cursor"]))
            text_edit.ensureCursorVisible()
            return

        if kind == "table":
            table = match["table"]
            row = int(match["row"])
            col = int(match["col"])
            table.clearSelection()
            table.scrollTo(
                table.model().index(row, col),
                QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter,
            )
            item = table.item(row, col)
            if item is not None:
                self._highlight_table_item(item)
            return

        if kind == "expandable_cell":
            table = match["table"]
            row = int(match["row"])
            col = int(match["col"])
            cell = match["cell"]
            table.clearSelection()
            table.scrollTo(
                table.model().index(row, col),
                QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter,
            )
            if cell.apply_search_highlight(str(match.get("query", ""))):
                self._highlighted_widgets.append(cell)
                table.resizeRowToContents(row)
            return

    def _restore_find_focus(self) -> None:
        if self.find_bar.isVisible():
            self.find_input.setFocus()

    def _clear_search_highlights(self) -> None:
        for widget in self._highlighted_widgets:
            try:
                if hasattr(widget, "clear_search_highlight"):
                    widget.clear_search_highlight()
            except RuntimeError:
                pass
        self._highlighted_widgets = []

        for item, background, foreground in self._highlighted_table_items:
            try:
                item.setBackground(background)
                item.setForeground(foreground)
            except RuntimeError:
                pass
        self._highlighted_table_items = []

    def _highlight_table_item(self, item: QtWidgets.QTableWidgetItem) -> None:
        self._highlighted_table_items.append(
            (item, QtGui.QBrush(item.background()), QtGui.QBrush(item.foreground()))
        )
        item.setBackground(QtGui.QColor("#fef08a"))
        item.setForeground(QtGui.QColor("#020617"))

    @classmethod
    def _texts_contain_query(
        cls,
        texts: List[str],
        query_plain: str,
        query_compact: str,
    ) -> bool:
        if not query_plain and not query_compact:
            return False
        for text in texts:
            plain_text = cls._plain_search_text(str(text or "")).lower()
            if query_plain and query_plain in plain_text:
                return True
            compact_text = cls._compact_search_text(str(text or "")).lower()
            if query_compact and query_compact in compact_text:
                return True
        return False

    @staticmethod
    def _plain_search_text(text: str) -> str:
        return str(text or "").replace(ANYWHERE_BREAK, "")

    @staticmethod
    def _compact_search_text(text: str) -> str:
        return "".join(
            char for char in str(text or "") if char != ANYWHERE_BREAK and not char.isspace()
        )

    @classmethod
    def _widget_texts(cls, widget: QtWidgets.QWidget) -> List[str]:
        texts = cls._direct_widget_texts(widget)
        for child in widget.findChildren(QtWidgets.QWidget):
            texts.extend(cls._direct_widget_texts(child))
        return texts

    @staticmethod
    def _direct_widget_texts(widget: QtWidgets.QWidget) -> List[str]:
        texts: List[str] = []
        if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QPushButton, QtWidgets.QCheckBox)):
            texts.append(widget.text())
        elif isinstance(widget, QtWidgets.QLineEdit):
            texts.append(widget.text())
        elif isinstance(widget, QtWidgets.QComboBox):
            texts.append(widget.currentText())
        if widget.toolTip():
            texts.append(widget.toolTip())
        return texts

    @staticmethod
    def _has_parent_of_type(
        widget: QtWidgets.QWidget,
        parent_types: tuple[type, ...],
    ) -> bool:
        parent = widget.parentWidget()
        while parent is not None:
            if isinstance(parent, parent_types):
                return True
            parent = parent.parentWidget()
        return False
