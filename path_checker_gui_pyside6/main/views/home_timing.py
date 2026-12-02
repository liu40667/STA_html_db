"""Home-only expandable timing cells; no Level2 routing or raw-path reads."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

BASIC_GROUPS = ('in2reg', 'reg2reg', 'reg2out', 'in2out')


def color(value):
    return '#ff3b4f' if value < 0 else '#34d399'


def metric_text(value):
    return f'{value.wns:.4f}/{value.tns:.4f}/{value.cnt}'


class LoadSignals(QtCore.QObject):
    finished = QtCore.Signal(object, object, str)


class LoadDetails(QtCore.QRunnable):
    def __init__(self, repository, key):
        super().__init__()
        self.repository, self.key = repository, key
        self.signals = LoadSignals()

    def run(self):
        try:
            data = self.repository.get_home_path_groups(*self.key)
            self.signals.finished.emit(self.key, data, '')
        except Exception as exc:
            self.signals.finished.emit(self.key, None, str(exc))


class DetailModel(QtCore.QAbstractTableModel):
    def __init__(self, records, parent=None):
        super().__init__(parent)
        self.groups = list(BASIC_GROUPS) + sorted({r.path_group for r in records} - set(BASIC_GROUPS))
        self.rows = list(dict.fromkeys((r.view_id, r.view_name, r.mode) for r in records))
        self.cells = {(r.view_id, r.mode, r.path_group): r for r in records}

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.groups) + 1

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        view, name, mode = self.rows[index.row()]
        if index.column() == 0:
            label = (name.zfill(3) if name.isdigit() else name) + f'({mode})'
            if role in (QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole):
                return label
            return None
        value = self.cells.get((view, mode, self.groups[index.column()-1]))
        if role == QtCore.Qt.ItemDataRole.UserRole:
            return value
        if role in (QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole):
            return metric_text(value) if value else '—'
        return None

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if orientation == QtCore.Qt.Orientation.Horizontal and role == QtCore.Qt.ItemDataRole.DisplayRole:
            return 'View(type)' if section == 0 else (self.groups[section-1] or '(未指定)')
        return None


class DetailDelegate(QtWidgets.QStyledItemDelegate):
    def paint(self, painter, option, index):
        painter.save()
        painter.fillRect(option.rect, QtGui.QColor('#202a40' if index.row() % 2 else '#171f34'))
        painter.setPen(QtGui.QColor('#36425a'))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.drawLine(option.rect.topRight(), option.rect.bottomRight())
        font = QtGui.QFont(option.font)
        font.setPixelSize(8 if index.column() == 0 else 10)
        painter.setFont(font)
        value = index.data(QtCore.Qt.ItemDataRole.UserRole)
        if index.column() == 0 or value is None:
            painter.setPen(QtGui.QColor('#e7edf8'))
            painter.drawText(option.rect.adjusted(4,0,-3,0), QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, index.data() or '')
        else:
            parts = [(f'{value.wns:.4f}', color(value.wns)), ('/', '#b8c3d6'),
                     (f'{value.tns:.4f}', color(value.tns)), ('/', '#b8c3d6'), (str(value.cnt), color(value.cnt))]
            metrics = QtGui.QFontMetrics(font)
            total = sum(metrics.horizontalAdvance(text) for text, _ in parts)
            x = option.rect.x() + max(4, (option.rect.width()-total)//2)
            y = option.rect.y() + (option.rect.height()-metrics.height())//2 + metrics.ascent()
            for text, ink in parts:
                painter.setPen(QtGui.QColor(ink)); painter.drawText(x, y, text)
                x += metrics.horizontalAdvance(text)
        painter.restore()


class DetailHeader(QtWidgets.QHeaderView):
    def paintSection(self, painter, rect, section):
        painter.save()
        painter.fillRect(rect, QtGui.QColor('#354055'))
        painter.setPen(QtGui.QColor('#455066'))
        painter.drawLine(rect.topRight(), rect.bottomRight())
        font = QtGui.QFont(self.font()); font.setPixelSize(8 if section == 0 else 11)
        painter.setFont(font); painter.setPen(QtGui.QColor('#dae1ee'))
        text = self.model().headerData(section, self.orientation()) or ''
        if section == 0:
            painter.drawText(rect.adjusted(4,0,-2,0), QtCore.Qt.AlignmentFlag.AlignVCenter, text)
        else:
            top = QtCore.QRect(rect.x(), rect.y()+3, rect.width(), 17)
            painter.drawText(top, QtCore.Qt.AlignmentFlag.AlignCenter, text)
            font.setPixelSize(9); painter.setFont(font); painter.setPen(QtGui.QColor('#b9c3d6'))
            painter.drawText(rect.adjusted(0,20,0,-3), QtCore.Qt.AlignmentFlag.AlignCenter, 'WNS/TNS/CNT')
        painter.restore()


class DetailTable(QtWidgets.QTableView):
    group_resized = QtCore.Signal(str, int)
    metric_activated = QtCore.Signal(object)

    def __init__(self, records, parent=None):
        super().__init__(parent)
        self.setModel(DetailModel(records, self))
        self.setItemDelegate(DetailDelegate(self))
        self.setHorizontalHeader(DetailHeader(QtCore.Qt.Orientation.Horizontal, self))
        self.horizontalHeader().setFixedHeight(42)
        self.horizontalHeader().setMinimumSectionSize(20)
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().hide(); self.verticalHeader().setMinimumSectionSize(24); self.verticalHeader().setDefaultSectionSize(24)
        self.setColumnWidth(0, 60)
        self.setShowGrid(False)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setMinimumWidth(0)
        self.setStyleSheet('QTableView {border:0;background:#171f34;}')
        self.setFixedHeight(min(320, 42 + 24*self.model().rowCount() + self.style().pixelMetric(QtWidgets.QStyle.PixelMetric.PM_ScrollBarExtent) + 2))
        self.frozen = QtWidgets.QTableView(self)
        self.frozen.setModel(self.model()); self.frozen.setItemDelegate(DetailDelegate(self.frozen))
        self.frozen.setHorizontalHeader(DetailHeader(QtCore.Qt.Orientation.Horizontal, self.frozen))
        self.frozen.horizontalHeader().setFixedHeight(42)
        self.frozen.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Fixed)
        self.frozen.verticalHeader().hide(); self.frozen.verticalHeader().setMinimumSectionSize(24); self.frozen.verticalHeader().setDefaultSectionSize(24)
        self.frozen.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.frozen.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.frozen.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.frozen.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.frozen.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.frozen.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.frozen.setStyleSheet('QTableView {border:0;background:#171f34;}')
        self.frozen.setShowGrid(False); self.frozen.setColumnWidth(0,60)
        for column in range(1, self.model().columnCount()):
            self.frozen.hideColumn(column)
        self.verticalScrollBar().valueChanged.connect(self.frozen.verticalScrollBar().setValue)
        self.frozen.verticalScrollBar().valueChanged.connect(self.verticalScrollBar().setValue)
        self.horizontalHeader().sectionResized.connect(self._resized)
        self.clicked.connect(self._activate_metric)

    def _activate_metric(self, index):
        if index.column() == 0:
            return
        record = index.data(QtCore.Qt.ItemDataRole.UserRole)
        if record is not None:
            self.metric_activated.emit(record)

    def _resized(self, section, old, width):
        if section:
            self.group_resized.emit(self.model().groups[section-1], width)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.frozen.setGeometry(0,0,60,self.viewport().height()+42)
        self.frozen.raise_()

    def required_widths(self):
        if hasattr(self, "_measured_widths"):
            return self._measured_widths
        font = QtGui.QFont(self.font()); font.setPixelSize(10)
        metrics = QtGui.QFontMetrics(font)
        widths = {group:104 for group in self.model().groups}
        font.setPixelSize(11); headings = QtGui.QFontMetrics(font)
        for group in widths:
            widths[group] = max(widths[group], headings.horizontalAdvance(group or '(未指定)')+12)
        for record in self.model().cells.values():
            widths[record.path_group] = max(widths[record.path_group], metrics.horizontalAdvance(metric_text(record))+12)
        self._measured_widths = widths
        return widths

    def apply_widths(self, widths):
        blocker = QtCore.QSignalBlocker(self.horizontalHeader())
        for column, group in enumerate(self.model().groups, 1):
            self.setColumnWidth(column, widths[group])
        del blocker


class TimingCell(QtWidgets.QWidget):
    toggled = QtCore.Signal(object)

    def __init__(self, key, metrics, parent=None):
        super().__init__(parent)
        self.key = key; self.opened = False; self.detail = None; self.loading = False
        self.layout = QtWidgets.QVBoxLayout(self); self.layout.setContentsMargins(0,0,0,0); self.layout.setSpacing(0)
        self.button = QtWidgets.QPushButton(self); self.button.setFixedHeight(36)
        self.button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.label = QtWidgets.QLabel(self.button)
        self.label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.label.setTextFormat(QtCore.Qt.TextFormat.RichText)
        self.label.setStyleSheet("background:transparent;border:0;padding:0;font-size:12px;font-weight:bold;")
        font = QtGui.QFont(self.font()); font.setPixelSize(12); font.setBold(True); self.label.setFont(font)
        parts=[]
        for mode in ('setup','hold'):
            value = metrics.get(f'{mode}_wns',0)
            parts.append(f'<span style="color:white">{mode}:</span><span style="color:{color(value)}">{value:.4f}</span>')
        self.label.setText(' '.join(parts))
        layout=QtWidgets.QHBoxLayout(self.button); layout.setContentsMargins(8,0,6,0); layout.addWidget(self.label)
        self.arrow = QtWidgets.QLabel("▸",self.button)
        self.arrow.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.arrow.setStyleSheet("background:transparent;border:0;padding:0;color:white;font-size:11px;")
        layout.addWidget(self.arrow,0,QtCore.Qt.AlignmentFlag.AlignRight)
        self.button.setAccessibleName(self.label.text())
        self.layout.addWidget(self.button)
        self.message = QtWidgets.QLabel(self); self.message.setWordWrap(True); self.message.setStyleSheet('color:#cbd5e1;font-size:11px;padding:6px;')
        self.message.hide(); self.layout.addWidget(self.message)
        self.layout.addStretch()
        self.button.clicked.connect(self.toggle)
        self.update_style()

    def toggle(self):
        self.opened = not self.opened
        self.update_style()
        if self.detail: self.detail.setVisible(self.opened)
        self.message.setVisible(self.opened and self.detail is None)
        self.toggled.emit(self)

    def update_style(self):
        background = '#4846d8' if self.opened else '#202a40'
        self.arrow.setText('▾' if self.opened else '▸')
        self.button.setStyleSheet(f'QPushButton {{background:{background};border:0;border-radius:0;padding:0;text-align:left;}}')

    def set_records(self, records):
        self.loading = False
        if not records:
            self.message.setText('無 timing 資料'); self.message.setVisible(self.opened)
            return
        self.detail = DetailTable(records, self)
        self.layout.insertWidget(1,self.detail); self.detail.setVisible(self.opened); self.message.hide()

    def preferred_height(self):
        if not self.opened: return 36
        return 36 + (self.detail.height() if self.detail else 60)
