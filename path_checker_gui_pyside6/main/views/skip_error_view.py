from PySide6 import QtCore, QtGui, QtWidgets

from .base import AnimatedButton, BaseReportView, USER_ROLE
from .level4_view import AutoFitRawTimingTextEdit


class SkipErrorView(BaseReportView):
    HEADERS = ["Path Number", "Version", "View", "Block", "Mode", "Path Group", "Start Point", "End Point", "Source File"]

    def __init__(self, repository, skip_error_id=None, parent=None):
        super().__init__(repository, parent)
        self.add_header("Skipped Timing Paths", "Paths rejected during STA parsing. Error details remain in the parser log.")
        if skip_error_id is not None:
            self._build_detail(repository.get_skip_error(skip_error_id))
        else:
            self._build_list()

    def _build_list(self):
        rows, total = self.repository.get_skip_errors()
        table = self.make_table(self.HEADERS, column_weights=[.7, 1.5, .7, 1, .6, 1.4, 2, 2, 3])
        table.setRowCount(len(rows)); table.itemClicked.connect(self._open_detail)
        for i, row in enumerate(rows):
            payload = {"skip_error_id": row.skip_error_id}
            values = [str(row.path_number), row.version.version_name, row.view_name, row.block_key,
                      row.mode, row.path_group, row.start_point, row.end_point, row.source_file]
            for col, value in enumerate(values):
                table.setItem(i, col, self.make_table_item(value, payload=payload))
            table.setCellWidget(i, 0, self._link(str(row.path_number), payload))
        self.add_table(table)
        self.root_layout.addWidget(QtWidgets.QLabel(f"共 {total} 筆 skipped path"))

    def _link(self, text, payload):
        button = AnimatedButton(text); button.setFlat(True); button.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        button.setStyleSheet("QPushButton { color:#38bdf8; font-weight:700; background:transparent; border:0; text-align:left; }")
        button.clicked.connect(lambda: self.navigate_requested.emit("skip_error", payload))
        return button

    def _open_detail(self, item):
        payload = item.data(USER_ROLE)
        if payload: self.navigate_requested.emit("skip_error", payload)

    def _build_detail(self, row):
        # Keep Level4's page geometry and interaction model.  A skipped path
        # has no GID/PID or critical-path metadata, so its detail page contains
        # only the raw timing path.
        self.add_header("Timing Path Level4", f"Skipped path number {row.path_number}")
        raw_header = QtWidgets.QHBoxLayout()
        raw_header.addWidget(QtWidgets.QLabel("Raw Timing Path"))
        raw_header.addStretch(1)
        raw_header.addWidget(QtWidgets.QLabel("Font Size"))
        font_size = QtWidgets.QDoubleSpinBox(self)
        font_size.setObjectName("skipPathFontSize")
        font_size.setRange(10.0, 33.0)
        font_size.setSingleStep(0.5)
        font_size.setDecimals(1)
        font_size.setValue(11.0)
        font_size.setSuffix(" pt")
        raw_header.addWidget(font_size)
        self.root_layout.addLayout(raw_header)
        raw = AutoFitRawTimingTextEdit(self)
        raw.setObjectName("level4RawTimingPath")
        raw.setPlainText(row.raw_timing_path)
        font_size.valueChanged.connect(raw.set_font_size)
        self.root_layout.addWidget(raw, 1)
