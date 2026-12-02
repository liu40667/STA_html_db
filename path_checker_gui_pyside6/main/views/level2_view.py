from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView, USER_ROLE


class Level2View(BaseReportView):
    HEADERS = [
        "GID",
        "View",
        "Block",
        "Path Group",
        "Launch Clock",
        "Capture Clock",
        "WNS",
        "TNS",
        "CNT",
        "Max Skew",
    ]

    def __init__(
        self,
        repository,
        version_id: int,
        block_key: str = "all",
        mode: str = "setup",
        view_id=None,
        path_group=None,
        parent=None,
    ):
        super().__init__(repository, parent)
        self.version_id = int(version_id)
        self.block_key = (block_key or "all").lower()
        self.mode = mode if mode in {"setup", "hold"} else "setup"
        self.view_id = view_id
        self.path_group = path_group
        self.data = self.repository.get_level2_data(
            self.version_id,
            self.block_key,
            self.mode,
            self.view_id,
            self.path_group,
        )
        self.add_header(
            f"{self.data.version.version_name} Timing Level2",
            "Clock group summary"
            + (f" for path_group {self.path_group}." if self.path_group is not None else ".")
            + " Click a GID to open Level3 paths.",
        )
        self._build_filters()
        self._build_table()

    def _build_filters(self) -> None:
        layout = QtWidgets.QHBoxLayout()
        layout.setSpacing(8)

        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItem("Setup", "setup")
        self.mode_combo.addItem("Hold", "hold")
        self.mode_combo.setCurrentIndex(0 if self.mode == "setup" else 1)
        layout.addWidget(self._build_filter_label("Mode"))
        layout.addWidget(self.mode_combo)

        self.block_combo = QtWidgets.QComboBox()
        for block in self.data.block_options:
            self.block_combo.addItem(block.block_label, block.block_key)
        block_index = self.block_combo.findData(self.block_key)
        if block_index >= 0:
            self.block_combo.setCurrentIndex(block_index)
        layout.addWidget(self._build_filter_label("Block"))
        layout.addWidget(self.block_combo)

        self.view_combo = QtWidgets.QComboBox()
        self.view_combo.addItem("All Views", None)
        for view in self.data.view_options:
            self.view_combo.addItem(view.view_label, view.view_id)
        if self.view_id is not None:
            view_index = self.view_combo.findData(self.view_id)
            if view_index >= 0:
                self.view_combo.setCurrentIndex(view_index)
        layout.addWidget(self._build_filter_label("View"))
        layout.addWidget(self.view_combo)

        self.path_group_combo = QtWidgets.QComboBox()
        self.path_group_combo.addItem("All Path Groups", None)
        for path_group in self.data.path_group_options:
            self.path_group_combo.addItem(path_group or "(未指定)", path_group)
        path_group_index = self.path_group_combo.findData(self.path_group)
        if path_group_index >= 0:
            self.path_group_combo.setCurrentIndex(path_group_index)
        layout.addWidget(self._build_filter_label("Path Group"))
        layout.addWidget(self.path_group_combo)
        layout.addStretch(1)

        self.mode_combo.currentIndexChanged.connect(self._reload_with_filters)
        self.block_combo.currentIndexChanged.connect(self._reload_with_filters)
        self.view_combo.currentIndexChanged.connect(self._reload_with_filters)
        self.path_group_combo.currentIndexChanged.connect(self._reload_with_filters)
        self.root_layout.addLayout(layout)

    def _build_filter_label(self, text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("filterLabel")
        return label

    def _build_table(self) -> None:
        self.table = self.make_table(
            self.HEADERS,
            column_weights=[0.55, 0.65, 0.8, 1.0, 1.5, 1.5, 0.75, 0.75, 0.55, 0.75],
        )
        self.table.setRowCount(len(self.data.rows))
        for row_idx, row in enumerate(self.data.rows):
            payload = {
                "version_id": row.version_id,
                "view_id": row.view_id,
                "block_id": row.block_id,
                "mode": row.mode,
                "gid": row.gid,
            }
            values = [
                row.gid_label,
                row.view_label,
                row.block_key,
                ("需重建聚合" if row.path_group is None else row.path_group or "(未指定)"),
                row.launch_clock,
                row.capture_clock,
                self.repository.format_metric(row.wns, "wns"),
                self.repository.format_metric(row.tns, "tns"),
                self.repository.format_metric(row.cnt, "cnt"),
                self.repository.format_metric(row.max_skew, "wns"),
            ]
            statuses = ["", "", "", "", "", "", "fail" if row.wns < 0 else "pass", "fail" if row.tns < 0 else "pass", "fail" if row.cnt > 0 else "pass", "fail" if row.max_skew < 0 else "pass"]
            for col_idx, value in enumerate(values):
                self.table.setItem(
                    row_idx,
                    col_idx,
                    self.make_table_item(
                        "" if col_idx == 0 else value,
                        status=statuses[col_idx],
                        payload=payload,
                    ),
                )
            self.table.setCellWidget(row_idx, 0, self._build_gid_link(row.gid_label, payload))

        self.table.apply_column_widths()
        self.add_table(self.table)

    def _reload_with_filters(self) -> None:
        self.navigate_requested.emit(
            "level2",
            {
                "version_id": self.version_id,
                "block_key": self.block_combo.currentData(),
                "mode": self.mode_combo.currentData(),
                "view_id": self.view_combo.currentData(),
                "path_group": self.path_group_combo.currentData(),
            },
        )

    def _open_level3(self, item: QtWidgets.QTableWidgetItem) -> None:
        payload = item.data(USER_ROLE)
        if not payload:
            return
        self.navigate_requested.emit("level3", payload)

    def _build_gid_link(self, text: str, payload: dict) -> QtWidgets.QPushButton:
        button = AnimatedButton(text)
        button.setObjectName("level2GidLink")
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
                "level3",
                route_payload,
            )
        )
        return button
