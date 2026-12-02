from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from path_checker_gui_pyside6.main.bootstrap import configure_vendor_lib

configure_vendor_lib()

try:
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets
except ImportError:
    QtCore = None
    QtGui = None
    QtTest = None
    QtWidgets = None

from path_checker_gui_pyside6.main.config import UiSettings, load_app_config
from path_checker_gui_pyside6.main.main_window import MainWindow
from path_checker_gui_pyside6.main.repository import StaReportRepository
from path_checker_gui_pyside6.tests.test_repository import build_test_db
from path_checker_gui_pyside6.main.views.base import AnimatedButton, ChartHeaderView
from path_checker_gui_pyside6.main.views.chart_dialog import SummaryChartDialog
from path_checker_gui_pyside6.main.views.drv_level2_view import DrvLevel2View
from path_checker_gui_pyside6.main.views.MainUI import (
    FPShapeGraphicsView,
    SelectionHaloItem,
    TimingArrowHeadItem,
    TimingNetDelayLabelItem,
    TimingNetLabelItem,
)
from path_checker_gui_pyside6.main.views.home_view import HomeView
from path_checker_gui_pyside6.main.views.level3_view import ExpandableTextCell
from path_checker_gui_pyside6.main.views.level4_view import AutoFitRawTimingTextEdit, Level4View


@unittest.skipIf(QtWidgets is None, "PySide6 is not installed")
class TestViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.repo = StaReportRepository(build_test_db())

    @staticmethod
    def _raw_extra_selection_texts(level4) -> list[str]:
        return [
            selection.cursor.selectedText().replace("\u2029", "\n")
            for selection in level4.raw_text.extraSelections()
        ]

    def _add_level3_paths(self, count: int) -> None:
        if count <= 1:
            return
        rows = []
        for pid in range(2, count + 1):
            rows.append(
                (
                    pid,
                    100 + pid,
                    1,
                    1,
                    2,
                    "setup",
                    1,
                    pid,
                    f"very/long/start/point/{pid}/with/more/text/than/the/cell/can/show",
                    f"very/long/end/point/{pid}/with/more/text/than/the/cell/can/show",
                    0.1,
                    0.2,
                    0.3,
                    0.4,
                    -0.6,
                    -0.5,
                )
            )
        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO level3_paths(
                    level3_id, timing_path_id, version_id, view_id, block_id, mode, gid, pid,
                    start_point_pin, end_point_pin, launch_latency, capture_latency,
                    data_latency, clock_skew, slack_no_derate, slack
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def test_main_window_starts_at_home(self):
        window = MainWindow(self.repo)
        self.assertEqual(window.location.text(), "sta://home")
        self.assertFalse(window.back_button.isEnabled())

    def test_ctrl_f_opens_global_search_bar(self):
        window = MainWindow(self.repo)

        self.assertTrue(window.find_bar.isHidden())
        window.find_shortcut.activated.emit()

        self.assertFalse(window.find_bar.isHidden())

    def test_global_search_finds_current_home_page_table_text(self):
        window = MainWindow(self.repo)
        window.show_find_bar()

        window.find_input.setText("sta_A")
        self.app.processEvents()

        self.assertNotEqual(window.find_result_label.text(), "0 / 0")
        self.assertEqual(window._search_matches[0]["kind"], "table")

    def test_global_search_keeps_focus_in_search_input_for_backspace(self):
        window = MainWindow(self.repo)
        window.show()
        window.show_find_bar()

        window.find_input.setText("sta_A")
        self.app.processEvents()

        self.assertTrue(window.find_input.hasFocus())

        QtTest.QTest.keyClick(window.find_input, QtCore.Qt.Key.Key_Backspace)
        self.app.processEvents()

        self.assertEqual(window.find_input.text(), "sta_")

    def test_global_search_finds_level4_raw_timing_text(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        window.show_find_bar()

        window.find_input.setText("line1")
        self.app.processEvents()

        level4 = window.stack.currentWidget()
        raw_text = level4.findChild(QtWidgets.QTextEdit)

        self.assertIsNotNone(raw_text)
        self.assertEqual(raw_text.textCursor().selectedText(), "line1")

    def test_global_search_finds_full_level3_point_text(self):
        self._add_level3_paths(2)
        window = MainWindow(self.repo)
        window.navigate(
            "level3",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
            },
        )
        level3 = window.stack.currentWidget()
        table = level3.findChildren(QtWidgets.QTableWidget)[0]
        QtTest.QTest.qWait(20)
        self.app.processEvents()
        point_cells = level3.findChildren(ExpandableTextCell)

        self.assertTrue(all(cell.is_expanded() for cell in point_cells))

        window.show_find_bar()
        window.find_input.setText("cell/can/show")
        self.app.processEvents()

        highlighted = [
            cell for cell in point_cells if "background-color: #fef08a" in cell.label.text()
        ]

        self.assertGreaterEqual(len(highlighted), 1)
        self.assertTrue(highlighted[0].is_expanded())
        self.assertEqual(window._search_matches[0]["kind"], "expandable_cell")
        self.assertFalse(table.selectionModel().hasSelection())

    def test_global_search_matches_level3_soft_broken_text(self):
        self._add_level3_paths(2)
        window = MainWindow(self.repo)
        window.navigate(
            "level3",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
            },
        )
        level3 = window.stack.currentWidget()
        QtTest.QTest.qWait(20)
        self.app.processEvents()
        point_cells = level3.findChildren(ExpandableTextCell)
        long_cell = next(cell for cell in point_cells if "very/long/start" in cell.full_text)
        long_cell.set_expanded(True)

        self.assertIn("\u200b", long_cell.label.text())

        window.show_find_bar()
        window.find_input.setText("more/text/than/the/cell")
        self.app.processEvents()

        self.assertIn("background-color: #fef08a", long_cell.label.text())

    def test_level3_point_search_clear_restores_full_text_state(self):
        self._add_level3_paths(2)
        window = MainWindow(self.repo)
        window.navigate(
            "level3",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
            },
        )
        level3 = window.stack.currentWidget()
        QtTest.QTest.qWait(20)
        self.app.processEvents()
        point_cells = level3.findChildren(ExpandableTextCell)
        long_cell = next(cell for cell in point_cells if "very/long/start" in cell.full_text)

        window.show_find_bar()
        window.find_input.setText("cell/can/show")
        self.app.processEvents()
        window.find_input.clear()
        self.app.processEvents()

        self.assertTrue(long_cell.is_expanded())
        self.assertNotIn("background-color: #fef08a", long_cell.label.text())

    def test_pyside_init_has_ui_pagination_settings(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            init_path = Path(tmp_dir) / "init.ini"
            init_path.write_text(
                "\n".join(
                    [
                        "[basic_info]",
                        f"db_output_path = {self.repo.db_path}",
                        "",
                        "[ui]",
                        "drv_level2_rows_per_page = 2000",
                        "level3_rows_per_page = 1000",
                    ]
                ),
                encoding="utf-8",
            )
            config = load_app_config(init_ini_path=str(init_path))

        self.assertEqual(config.ui.drv_level2_rows_per_page, 2000)
        self.assertEqual(config.ui.level3_rows_per_page, 1000)

    def test_main_window_navigates_to_level4(self):
        window = MainWindow(self.repo)
        window.navigate("level1", {"version_id": 1})
        self.assertEqual(window.location.text(), "sta://level1?version_id=1")
        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        self.assertIn("sta://level4", window.location.text())
        self.assertTrue(window.back_button.isEnabled())

    def test_main_window_can_show_mainui_with_path_context(self):
        window = MainWindow(self.repo)
        window.navigate(
            "mainui",
            {
                "startpoint": "start/A",
                "endpoint": "end/Z",
                "lastcommonpoint": "common/U0",
            },
        )
        mainui = window.stack.currentWidget()

        self.assertIn("sta://mainui", window.location.text())
        self.assertEqual(mainui.lineEdit_SP.text(), "start/A")
        self.assertEqual(mainui.lineEdit_EP.text(), "end/Z")
        self.assertEqual(mainui.lineEdit_LC.text(), "common/U0")
        self.assertIsNotNone(mainui.findChild(QtWidgets.QGraphicsView, "graphicsView"))
        self.assertIsNotNone(mainui.findChild(QtWidgets.QToolButton, "mainUiOpenButton"))
        self.assertIsNotNone(mainui.findChild(QtWidgets.QLineEdit, "mainUiInstanceNameEdit"))

    def test_mainui_open_menu_loads_fp_shape_dataset_into_canvas(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, location
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                [
                    (100, "arrival", 5, "top/u_mid/I", "BUF", "(35.0,65.0)"),
                    (100, "required", 6, "top/u_mid/A", "BUF", "(31.0,61.0)"),
                ],
            )

        window.navigate("mainui", {"timing_path_id": 100})
        mainui = window.stack.currentWidget()

        mainui._populate_open_menu()
        actions = [action for action in mainui.open_menu.actions() if action.isEnabled()]

        self.assertEqual(
            [action.text() for action in actions],
            [
                "design_name: design_alpha version: v1",
                "design_name: design_beta version: v2",
            ],
        )

        mainui._handle_open_menu_action(actions[0])
        self.app.processEvents()

        scene = mainui.graphicsView.scene()
        self.assertIsNotNone(scene)
        self.assertIsInstance(mainui.graphicsView, FPShapeGraphicsView)
        rendered_items = [item.data(0) for item in scene.items() if item.data(0)]
        self.assertIn("fplan_box", rendered_items)
        self.assertIn("u_sram_0_MSRAM", rendered_items)
        self.assertIn("top/u_launch", rendered_items)
        self.assertIn("top/u_mid", rendered_items)
        self.assertIn("top/u_capture", rendered_items)
        self.assertEqual(rendered_items.count("top/u_mid"), 1)
        self.assertEqual(mainui._current_fp_shape_dataset.design_name, "design_alpha")

        fplan_item = next(item for item in scene.items() if item.data(0) == "fplan_box")
        rendered_rect = fplan_item.rect()
        self.assertAlmostEqual(
            rendered_rect.width() / rendered_rect.height(),
            100.0 / 200.0,
            places=3,
        )

        timing_cell_items = [
            item
            for item in scene.items()
            if isinstance(item, QtWidgets.QGraphicsEllipseItem)
        ]
        self.assertEqual(len(timing_cell_items), 3)
        for idx, first_item in enumerate(timing_cell_items[:-1]):
            first_rect = first_item.sceneBoundingRect()
            first_radius = first_rect.width() / 2
            for second_item in timing_cell_items[idx + 1 :]:
                second_rect = second_item.sceneBoundingRect()
                second_radius = second_rect.width() / 2
                distance = (
                    QtCore.QLineF(first_rect.center(), second_rect.center()).length()
                )
                self.assertGreater(distance, first_radius + second_radius)
        self.assertFalse(
            any(isinstance(item, QtWidgets.QGraphicsPolygonItem) for item in scene.items())
        )
        timing_line_items = [
            item
            for item in scene.items()
            if isinstance(item, QtWidgets.QGraphicsLineItem) and item.zValue() == 3
        ]
        self.assertGreaterEqual(
            len(timing_line_items),
            2,
        )
        self.assertTrue(all(item.pen().isCosmetic() for item in timing_line_items))
        self.assertGreaterEqual(
            len([item for item in scene.items() if isinstance(item, TimingArrowHeadItem)]),
            2,
        )

    def test_mainui_instance_name_box_selects_scene_object(self):
        window = MainWindow(self.repo)
        window.navigate("mainui", {"timing_path_id": 100})
        mainui = window.stack.currentWidget()
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        scene = mainui.graphicsView.scene()

        self.assertFalse(
            any(isinstance(item, TimingNetLabelItem) for item in scene.items())
        )

        mainui._handle_canvas_object_clicked("top/u_launch")
        self.assertEqual(mainui.instance_name_edit.text(), "top/u_launch")
        self.assertTrue(
            any(item.isSelected() for item in mainui._scene_items_by_instance["top/u_launch"])
        )
        self.assertTrue(
            any(isinstance(item, SelectionHaloItem) for item in mainui._selection_highlight_items)
        )
        selected_labels = [
            item
            for item in scene.items()
            if isinstance(item, TimingNetLabelItem)
            and item.data(0) == "top/u_launch"
        ]
        self.assertEqual(len(selected_labels), 1)
        halo = next(
            item
            for item in mainui._selection_highlight_items
            if isinstance(item, SelectionHaloItem)
        )
        self.assertLess(
            selected_labels[0].sceneBoundingRect().center().y(),
            halo.sceneBoundingRect().center().y(),
        )
        initial_halo_pos = mainui.graphicsView.mapFromScene(halo.scenePos())
        initial_label_pos = mainui.graphicsView.mapFromScene(selected_labels[0].scenePos())
        initial_gap = initial_halo_pos.y() - initial_label_pos.y()

        mainui._zoom_canvas(2.0)
        self.app.processEvents()

        zoomed_halo_pos = mainui.graphicsView.mapFromScene(halo.scenePos())
        zoomed_label_pos = mainui.graphicsView.mapFromScene(selected_labels[0].scenePos())
        zoomed_gap = zoomed_halo_pos.y() - zoomed_label_pos.y()
        self.assertAlmostEqual(zoomed_gap, initial_gap, delta=2)

        mainui.instance_name_edit.setText("u_sram_0_MSRAM")
        mainui.instance_name_edit.returnPressed.emit()
        self.assertTrue(
            any(item.isSelected() for item in mainui._scene_items_by_instance["u_sram_0_msram"])
        )
        self.assertTrue(
            any(isinstance(item, SelectionHaloItem) for item in mainui._selection_highlight_items)
        )

    def test_mainui_shows_timing_net_label_only_when_selected(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, incr, location
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (100, "arrival", 5, "top/u_net_src/Z", "BUF", "0.0100", "(20.0,40.0)"),
                    (100, "arrival", 6, "top/u_net_src/clk_net", "net", "", ""),
                    (100, "arrival", 7, "top/u_net_dst/A", "BUF", "0.0026", "(50.0,100.0)"),
                ],
            )

        window.navigate("mainui", {"timing_path_id": 100})
        mainui = window.stack.currentWidget()
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        scene = mainui.graphicsView.scene()

        self.assertFalse(
            any(isinstance(item, TimingNetLabelItem) for item in scene.items())
        )
        net_route_items = [
            item
            for item in scene.items()
            if item.data(0) == "top/u_net_src/clk_net"
        ]
        self.assertTrue(net_route_items)
        self.assertIn("top/u_net_src/clk_net", mainui._scene_items_by_instance)
        self.assertTrue(
            any("arrival" in str(item.data(1) or "") for item in net_route_items)
        )
        delay_labels = [
            item
            for item in scene.items()
            if isinstance(item, TimingNetDelayLabelItem)
            and item.delay_text == "0.0026"
        ]
        self.assertEqual(len(delay_labels), 1)
        self.assertIn("arrival", str(delay_labels[0].data(1) or ""))

        mainui._handle_canvas_object_clicked("top/u_net_src/clk_net")
        self.assertEqual(mainui.instance_name_edit.text(), "top/u_net_src/clk_net")
        self.assertTrue(
            any(
                item.isSelected()
                for item in mainui._scene_items_by_instance["top/u_net_src/clk_net"]
            )
        )
        self.assertTrue(
            any(isinstance(item, SelectionHaloItem) for item in mainui._selection_highlight_items)
        )
        selected_labels = [
            item
            for item in scene.items()
            if isinstance(item, TimingNetLabelItem)
            and item.data(0) == "top/u_net_src/clk_net"
        ]
        self.assertEqual(len(selected_labels), 1)

        anchor = QtCore.QPointF(320.0, 240.0)
        self.assertTrue(mainui._select_instance_by_name("top/u_net_src/clk_net", anchor))
        halo = next(
            item
            for item in mainui._selection_highlight_items
            if isinstance(item, SelectionHaloItem)
        )
        selected_labels = [
            item
            for item in scene.items()
            if isinstance(item, TimingNetLabelItem)
            and item.data(0) == "top/u_net_src/clk_net"
        ]
        self.assertEqual(len(selected_labels), 1)
        self.assertAlmostEqual(halo.scenePos().x(), anchor.x(), delta=0.01)
        self.assertAlmostEqual(halo.scenePos().y(), anchor.y(), delta=0.01)
        self.assertLess(
            selected_labels[0].sceneBoundingRect().center().y(),
            halo.sceneBoundingRect().center().y(),
        )

        mainui.checkBox_LC.setChecked(False)
        self.assertFalse(any(item.isVisible() for item in net_route_items))
        self.assertFalse(any(item.isVisible() for item in selected_labels))
        self.assertFalse(any(item.isVisible() for item in delay_labels))

    def test_mainui_selects_arrival_boundary_net_to_data_path_startpoint(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, incr, location
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (101, "arrival", 5, "top/u_launch/Z", "BUF", "0.0100", "(20.0,40.0)"),
                    (101, "arrival", 6, "CTS_249", "net", "", ""),
                    (101, "data_path", 7, "top/u_start/CP", "DFF", "0.0089", "(50.0,100.0)"),
                    (101, "data_path", 8, "top/u_data/Z", "BUF", "0.0200", "(70.0,120.0)"),
                    (101, "required", 9, "top/u_capture/CP", "DFF", "0.0300", "(80.0,140.0)"),
                ],
            )

        window.navigate("mainui", {"timing_path_id": 101})
        mainui = window.stack.currentWidget()
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        scene = mainui.graphicsView.scene()

        self.assertIn("cts_249", mainui._scene_items_by_instance)
        net_route_items = [
            item
            for item in scene.items()
            if item.data(0) == "CTS_249"
        ]
        self.assertTrue(net_route_items)
        self.assertTrue(
            any("arrival" in str(item.data(1) or "") for item in net_route_items)
        )
        self.assertTrue(mainui._select_instance_by_name("CTS_249"))
        self.assertTrue(
            any(item.isSelected() for item in mainui._scene_items_by_instance["cts_249"])
        )

    def test_mainui_canvas_items_do_not_show_hover_tooltips(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, incr, location
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (100, "arrival", 5, "top/u_net_src/Z", "BUF", "0.0100", "(20.0,40.0)"),
                    (100, "arrival", 6, "top/u_net_src/clk_net", "net", "", ""),
                    (100, "arrival", 7, "top/u_net_dst/A", "BUF", "0.0026", "(50.0,100.0)"),
                ],
            )

        window.navigate("mainui", {"timing_path_id": 100})
        mainui = window.stack.currentWidget()
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        scene = mainui.graphicsView.scene()

        hoverable_scene_items = [
            item
            for item in scene.items()
            if item.data(0) or isinstance(item, TimingNetDelayLabelItem)
        ]
        self.assertTrue(hoverable_scene_items)
        self.assertTrue(all(item.toolTip() == "" for item in hoverable_scene_items))

    def test_mainui_timing_checkboxes_toggle_route_visibility(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, location
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                [
                    (100, "data_path", 5, "top/u_data0/A", "BUF", "(45.0,85.0)"),
                    (100, "data_path", 6, "top/u_data1/Z", "BUF", "(55.0,95.0)"),
                ],
            )

        window.navigate("mainui", {"timing_path_id": 100})
        mainui = window.stack.currentWidget()
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        scene = mainui.graphicsView.scene()

        def timing_items(data_type, exclusive=False):
            return [
                item
                for item in scene.items()
                if (
                    [value for value in str(item.data(1) or "").split(",") if value]
                    == [data_type]
                    if exclusive
                    else data_type in str(item.data(1) or "").split(",")
                )
            ]

        arrival_items = timing_items("arrival")
        data_path_items = timing_items("data_path")
        data_path_exclusive_items = timing_items("data_path", exclusive=True)
        required_items = timing_items("required")
        startpoint_items = [
            item
            for item in scene.items()
            if item.data(0) == "top/u_data0"
            and set(str(item.data(1) or "").split(",")) == {"arrival", "data_path"}
        ]
        self.assertTrue(arrival_items)
        self.assertTrue(data_path_items)
        self.assertTrue(data_path_exclusive_items)
        self.assertTrue(required_items)
        self.assertTrue(startpoint_items)

        mainui.checkBox_DP.setChecked(False)
        self.assertFalse(any(item.isVisible() for item in data_path_exclusive_items))
        self.assertTrue(any(item.isVisible() for item in startpoint_items))
        self.assertTrue(any(item.isVisible() for item in arrival_items))
        self.assertTrue(any(item.isVisible() for item in required_items))

        mainui.checkBox_LC.setChecked(False)
        self.assertFalse(any(item.isVisible() for item in arrival_items))
        self.assertFalse(any(item.isVisible() for item in startpoint_items))
        self.assertTrue(any(item.isVisible() for item in required_items))

        mainui.checkBox_CC.setChecked(False)
        self.assertFalse(any(item.isVisible() for item in required_items))

        mainui.checkBox_DP.setChecked(True)
        self.assertTrue(any(item.isVisible() for item in data_path_items))

    def test_mainui_canvas_supports_wheel_zoom_and_f_fit(self):
        window = MainWindow(self.repo)
        window.navigate("mainui", {})
        mainui = window.stack.currentWidget()
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        self.app.processEvents()

        initial_scale = mainui.graphicsView.transform().m11()
        wheel_up = QtGui.QWheelEvent(
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.QPoint(0, 0),
            QtCore.QPoint(0, 120),
            QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
            QtCore.Qt.ScrollPhase.ScrollUpdate,
            False,
        )
        mainui.graphicsView.wheelEvent(wheel_up)

        self.assertGreater(mainui.graphicsView.transform().m11(), initial_scale)
        self.assertFalse(mainui._auto_fit_scene)

        zoomed_scale = mainui.graphicsView.transform().m11()
        wheel_down = QtGui.QWheelEvent(
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.QPoint(0, 0),
            QtCore.QPoint(0, -120),
            QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
            QtCore.Qt.ScrollPhase.ScrollUpdate,
            False,
        )
        mainui.graphicsView.wheelEvent(wheel_down)
        self.assertLess(mainui.graphicsView.transform().m11(), zoomed_scale)

        mainui.graphicsView.keyPressEvent(
            QtGui.QKeyEvent(
                QtCore.QEvent.Type.KeyPress,
                QtCore.Qt.Key.Key_F,
                QtCore.Qt.KeyboardModifier.ShiftModifier,
                "F",
            )
        )
        self.assertTrue(mainui._auto_fit_scene)

        mainui._zoom_canvas(1.2)
        self.assertFalse(mainui._auto_fit_scene)
        mainui.graphicsView.keyPressEvent(
            QtGui.QKeyEvent(
                QtCore.QEvent.Type.KeyPress,
                QtCore.Qt.Key.Key_F,
                QtCore.Qt.KeyboardModifier.NoModifier,
                "f",
            )
        )
        self.assertTrue(mainui._auto_fit_scene)

    def test_mainui_canvas_can_pan_when_dragging_on_shape(self):
        window = MainWindow(self.repo)
        window.resize(900, 700)
        window.navigate("mainui", {})
        mainui = window.stack.currentWidget()
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        window.show()
        self.app.processEvents()

        mainui._zoom_canvas(4.0)
        self.app.processEvents()
        hbar = mainui.graphicsView.horizontalScrollBar()
        vbar = mainui.graphicsView.verticalScrollBar()
        hbar.setValue(hbar.maximum() // 2)
        vbar.setValue(vbar.maximum() // 2)
        start_h = hbar.value()
        start_v = vbar.value()

        self.assertEqual(
            mainui.graphicsView.cursor().shape(),
            QtCore.Qt.CursorShape.ArrowCursor,
        )
        mainui.graphicsView.mousePressEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonPress,
                QtCore.QPointF(120, 120),
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(
            mainui.graphicsView.cursor().shape(),
            QtCore.Qt.CursorShape.ClosedHandCursor,
        )
        mainui.graphicsView.mouseMoveEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseMove,
                QtCore.QPointF(80, 90),
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        mainui.graphicsView.mouseReleaseEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonRelease,
                QtCore.QPointF(80, 90),
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(
            mainui.graphicsView.cursor().shape(),
            QtCore.Qt.CursorShape.ArrowCursor,
        )

        self.assertGreaterEqual(hbar.maximum(), 1)
        self.assertGreaterEqual(vbar.maximum(), 1)
        self.assertGreater(hbar.value(), start_h)
        self.assertGreater(vbar.value(), start_v)

    def test_mainui_canvas_picks_nearest_overlapping_net_line(self):
        view = FPShapeGraphicsView()
        scene = QtWidgets.QGraphicsScene()
        scene.setSceneRect(0, 0, 120, 120)
        view.resize(160, 160)
        view.setScene(scene)
        view.show()
        self.app.processEvents()

        pen = QtGui.QPen(QtGui.QColor(255, 255, 255, 1))
        pen.setWidthF(18.0)
        pen.setCosmetic(True)

        background = scene.addRect(0, 0, 120, 120)
        background.setZValue(1)
        background.setData(0, "fplan_box")

        farther = scene.addLine(QtCore.QLineF(40, 10, 40, 110), pen)
        farther.setZValue(10)
        farther.setData(0, "net_farther")

        nearer = scene.addLine(QtCore.QLineF(48, 10, 48, 110), pen)
        nearer.setZValue(5)
        nearer.setData(0, "net_nearer")

        click_pos = view.mapFromScene(QtCore.QPointF(47, 60))
        self.assertEqual(view._item_instance_name_at(click_pos), "net_nearer")

        emitted = []
        view.object_clicked.connect(emitted.append)
        click_qpointf = QtCore.QPointF(click_pos)
        view.mousePressEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonPress,
                click_qpointf,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        view.mouseReleaseEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonRelease,
                click_qpointf,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(emitted, ["net_nearer"])
        anchor = view.last_object_click_scene_pos()
        self.assertIsNotNone(anchor)
        self.assertAlmostEqual(anchor.x(), 48.0, delta=1.0)
        self.assertAlmostEqual(anchor.y(), 60.0, delta=1.0)

        emitted.clear()
        blankish_pos = view.mapFromScene(QtCore.QPointF(55, 60))
        self.assertEqual(view._item_instance_name_at(blankish_pos), "")
        blankish_qpointf = QtCore.QPointF(blankish_pos)
        view.mousePressEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonPress,
                blankish_qpointf,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        view.mouseReleaseEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonRelease,
                blankish_qpointf,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(emitted, [])

        arrow_head = TimingArrowHeadItem(
            QtCore.QPointF(20, 20),
            QtCore.QPointF(80, 20),
            QtGui.QColor("#60a5fa"),
        )
        arrow_head.setZValue(3)
        arrow_head.setData(0, "net_arrow")
        scene.addItem(arrow_head)
        arrow_blank_pos = view.mapFromScene(QtCore.QPointF(80, 120))
        self.assertEqual(view._item_instance_name_at(arrow_blank_pos), "")

    def test_home_tables_use_compact_fixed_baselines(self):
        view = HomeView(self.repo)
        view.resize(1000, 600)
        view.show()
        self.app.processEvents()

        tables = view.findChildren(QtWidgets.QTableWidget)
        self.assertGreaterEqual(len(tables), 2)
        timing_table = tables[0]
        view._sync_home_widths()
        widths = [timing_table.columnWidth(col) for col in range(timing_table.columnCount())]

        self.assertEqual(widths[0], 190)
        self.assertTrue(all(width >= 190 for width in widths[1:]))
        self.assertLess(max(widths), min(widths) * 2)

    def test_home_version_link_single_click_opens_level1(self):
        window = MainWindow(self.repo)
        home = window.stack.currentWidget()
        timing_table = home.findChildren(QtWidgets.QTableWidget)[0]
        version_link = timing_table.cellWidget(0, 0)

        self.assertIsNotNone(version_link)
        version_link.click()
        self.app.processEvents()

        self.assertEqual(window.location.text(), "sta://level1?version_id=2")

    def test_clickable_buttons_use_hover_animation(self):
        window = MainWindow(self.repo)
        home = window.stack.currentWidget()
        timing_table = home.findChildren(QtWidgets.QTableWidget)[0]
        version_link = timing_table.cellWidget(0, 0)

        self.assertIsInstance(version_link, AnimatedButton)
        self.assertTrue(hasattr(version_link, "_hover_animation"))

    def test_home_chart_data_can_build_timing_dialog(self):
        view = HomeView(self.repo)
        rows = view._timing_chart_rows("ALL")
        dialog = SummaryChartDialog("ALL - Historical Trend")
        dialog.set_timing_data("ALL", rows)

        self.assertEqual(len(rows), 2)
        self.assertGreater(len(dialog.chart._bars), 0)
        header = view.findChildren(QtWidgets.QTableWidget)[0].horizontalHeader()
        self.assertIsInstance(header, ChartHeaderView)

    def test_home_chart_header_uses_hover_animation(self):
        view = HomeView(self.repo)
        header = view.findChildren(QtWidgets.QTableWidget)[0].horizontalHeader()

        self.assertIsInstance(header, ChartHeaderView)
        self.assertTrue(hasattr(header, "_hover_animation"))
        self.assertIn(1, header._chart_sections)

    def test_home_chart_data_can_build_drv_dialog(self):
        view = HomeView(self.repo)
        rows = view._drv_chart_rows("Capacitance")
        dialog = SummaryChartDialog("Capacitance - Historical Trend")
        dialog.set_drv_data("Capacitance", rows)

        self.assertEqual(len(rows), 2)
        self.assertEqual(len(dialog.chart._bars), 2)

    def test_home_drv_count_opens_paginated_drv_level2(self):
        window = MainWindow(self.repo, UiSettings(drv_level2_rows_per_page=1))
        home = window.stack.currentWidget()
        drv_table = home.findChildren(QtWidgets.QTableWidget)[1]
        count_link = drv_table.cellWidget(1, 1)

        self.assertIsNotNone(count_link)
        count_link.click()
        self.app.processEvents()

        self.assertIn("sta://drv_level2", window.location.text())
        self.assertIn("metric_key=capacitance", window.location.text())
        drv_level2 = window.stack.currentWidget()
        table = drv_level2.findChildren(QtWidgets.QTableWidget)[0]
        page_meta = drv_level2.findChildren(QtWidgets.QLabel, "drvLevel2PageMeta")[0]
        next_button = drv_level2.findChildren(QtWidgets.QPushButton, "drvLevel2NextPage")[0]

        self.assertEqual(table.rowCount(), 1)
        self.assertEqual(table.item(0, 0).text(), "1")
        self.assertIn("第 1/3 頁", page_meta.text())

        next_button.click()
        self.app.processEvents()

        drv_level2 = window.stack.currentWidget()
        table = drv_level2.findChildren(QtWidgets.QTableWidget)[0]
        page_meta = drv_level2.findChildren(QtWidgets.QLabel, "drvLevel2PageMeta")[0]
        self.assertIn("page=2", window.location.text())
        self.assertEqual(table.item(0, 0).text(), "2")
        self.assertIn("第 2/3 頁", page_meta.text())

    def test_drv_level2_columns_fill_viewport_with_level3_style_weights(self):
        with self.repo.connect() as conn:
            conn.execute(
                """
                UPDATE capacitance
                   SET pin = ?
                 WHERE version_id = 1 AND cid = 1
                """,
                ("top/" + "/".join(["very_long_instance_name"] * 30) + "/A",),
            )

        view = DrvLevel2View(self.repo, 1, "capacitance", view_id=1)
        table = view.findChildren(QtWidgets.QTableWidget)[0]
        headers = [table.horizontalHeaderItem(idx).text() for idx in range(table.columnCount())]
        view.show()
        self.app.processEvents()

        ratios = []
        pin_widths = []
        for width in (820, 1180, 1560):
            view.resize(width, 420)
            self.app.processEvents()
            table.apply_column_widths()
            self.app.processEvents()

            widths = {header: table.columnWidth(idx) for idx, header in enumerate(headers)}
            viewport_width = table.viewport().width()
            ratios.append(widths["Pin"] / viewport_width)
            pin_widths.append(widths["Pin"])

            self.assertEqual(sum(widths.values()), viewport_width)
            self.assertGreater(widths["Pin"], widths["CID"] * 8)
            self.assertGreater(widths["Pin"], widths["Require Cap"] * 5)
            self.assertGreater(widths["Pin"], widths["Actual Cap"] * 5)
            self.assertGreater(widths["Pin"], widths["Slack"] * 6)

        self.assertLess(pin_widths[0], pin_widths[1])
        self.assertLess(pin_widths[1], pin_widths[2])
        self.assertLess(max(ratios) - min(ratios), 0.02)

    def test_drv_level2_uses_expandable_cells_like_html(self):
        with self.repo.connect() as conn:
            conn.execute(
                """
                UPDATE capacitance
                   SET pin = ?
                 WHERE version_id = 1 AND cid = 1
                """,
                ("top/" + "/".join(["very_long_instance_name"] * 10) + "/A",),
            )

        view = DrvLevel2View(self.repo, 1, "capacitance", view_id=1)
        view.resize(1180, 420)
        view.show()
        QtTest.QTest.qWait(20)
        self.app.processEvents()
        table = view.findChildren(QtWidgets.QTableWidget)[0]
        table.apply_column_widths()
        self.app.processEvents()
        headers = [table.horizontalHeaderItem(idx).text() for idx in range(table.columnCount())]
        pin_col = headers.index("Pin")
        pin_cell = table.cellWidget(0, pin_col)
        toggle_all = view.findChild(QtWidgets.QPushButton, "drvLevel2ToggleAll")

        self.assertIsInstance(pin_cell, ExpandableTextCell)
        self.assertTrue(pin_cell.is_expanded())
        self.assertIsNone(toggle_all)
        self.assertFalse(pin_cell.findChildren(QtWidgets.QPushButton))
        self.assertIn(
            "very_long_instance_name", pin_cell.label.text().replace("\u200b", "")
        )

    def test_drv_level2_min_pulse_uses_compact_wrapped_text_items(self):
        with self.repo.connect() as conn:
            conn.execute(
                """
                CREATE TABLE min_pulse (
                    version_id INTEGER NOT NULL,
                    view_id INTEGER NOT NULL,
                    id INTEGER NOT NULL,
                    block_id INTEGER,
                    pin TEXT NOT NULL DEFAULT '',
                    require_pulse_width REAL NOT NULL DEFAULT 0.0,
                    actual_pulse_width REAL NOT NULL DEFAULT 0.0,
                    slack REAL NOT NULL DEFAULT 0.0,
                    clock TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                INSERT INTO min_pulse(
                    version_id, view_id, id, block_id, pin,
                    require_pulse_width, actual_pulse_width, slack, clock
                ) VALUES(1, 1, 1, 2, ?, 0.1000, 0.2000, -0.1000, ?)
                """,
                (
                    "top/" + "/".join(["very_long_pin_name"] * 10) + "/A",
                    "clk/" + "/".join(["very_long_clock_name"] * 8),
                ),
            )

        view = DrvLevel2View(self.repo, 1, "min_pulse", view_id=1)
        view.resize(1180, 420)
        view.show()
        QtTest.QTest.qWait(20)
        self.app.processEvents()
        table = view.findChildren(QtWidgets.QTableWidget)[0]
        table.apply_column_widths()
        self.app.processEvents()
        headers = [table.horizontalHeaderItem(idx).text() for idx in range(table.columnCount())]
        pin_col = headers.index("Pin")
        clock_col = headers.index("Clock")
        pin_cell = table.cellWidget(0, pin_col)
        clock_cell = table.cellWidget(0, clock_col)
        toggle_all = view.findChild(QtWidgets.QPushButton, "drvLevel2ToggleAll")

        self.assertTrue(table.wordWrap())
        self.assertEqual(table.font().pointSize(), 10)
        self.assertIsInstance(pin_cell, ExpandableTextCell)
        self.assertTrue(pin_cell.is_expanded())
        self.assertFalse(pin_cell.findChildren(QtWidgets.QPushButton))
        self.assertIsNone(clock_cell)
        self.assertIsNone(toggle_all)
        self.assertIn("very_long_pin_name", pin_cell.label.text().replace("\u200b", ""))
        self.assertIn("very_long_clock_name", table.item(0, clock_col).text())

    def test_home_drv_version_link_opens_drv_level1(self):
        window = MainWindow(self.repo)
        home = window.stack.currentWidget()
        drv_table = home.findChildren(QtWidgets.QTableWidget)[1]
        version_link = drv_table.cellWidget(1, 0)

        self.assertIsNotNone(version_link)
        version_link.click()
        self.app.processEvents()

        self.assertEqual(window.location.text(), "sta://drv_level1?version_id=1")
        drv_level1 = window.stack.currentWidget()
        table = drv_level1.findChildren(QtWidgets.QTableWidget)[0]
        self.assertEqual(table.horizontalHeaderItem(0).text(), "Type")
        self.assertEqual(table.horizontalHeaderItem(2).text(), "CDPHY")

    def test_drv_level1_view_value_opens_drv_level2(self):
        window = MainWindow(self.repo)
        window.navigate("drv_level1", {"version_id": 1})
        drv_level1 = window.stack.currentWidget()
        table = drv_level1.findChildren(QtWidgets.QTableWidget)[0]
        cap_cdphy_cell = table.cellWidget(0, 2)
        main_button = cap_cdphy_cell.findChild(QtWidgets.QPushButton, "drvLevel1MetricMain")
        detail_button = cap_cdphy_cell.findChild(QtWidgets.QPushButton, "drvLevel1MetricView")

        self.assertIsNotNone(main_button)
        self.assertIsNotNone(detail_button)
        main_button.click()
        self.app.processEvents()
        self.assertEqual(detail_button.text(), "002: 3")

        detail_button.click()
        self.app.processEvents()

        self.assertIn("sta://drv_level2", window.location.text())
        self.assertIn("metric_key=capacitance", window.location.text())
        self.assertIn("block_key=cdphy", window.location.text())
        self.assertIn("view_id=1", window.location.text())

    def test_level1_cell_toggles_view_values_in_same_cell(self):
        window = MainWindow(self.repo)
        window.navigate("level1", {"version_id": 1})
        level1 = window.stack.currentWidget()
        tables = level1.findChildren(QtWidgets.QTableWidget)
        self.assertGreaterEqual(len(tables), 1)

        metric_table = tables[0]
        cell = metric_table.cellWidget(0, 1)
        self.assertIsNotNone(cell)

        main_button = cell.findChild(QtWidgets.QPushButton, "level1MetricMain")
        detail_container = cell.findChild(QtWidgets.QWidget, "level1MetricDetail")
        detail_buttons = cell.findChildren(QtWidgets.QPushButton, "level1MetricView")

        self.assertIsNotNone(main_button)
        self.assertIsNotNone(detail_container)
        self.assertEqual(len(detail_buttons), 1)
        self.assertTrue(detail_container.isHidden())

        main_button.click()
        self.app.processEvents()
        self.assertFalse(detail_container.isHidden())
        self.assertEqual(detail_buttons[0].text(), "002: -1.0000")

        main_button.click()
        self.app.processEvents()
        self.assertTrue(detail_container.isHidden())

    def test_level1_view_value_button_navigates_to_level2_view(self):
        window = MainWindow(self.repo)
        window.navigate("level1", {"version_id": 1})
        level1 = window.stack.currentWidget()
        metric_table = level1.findChildren(QtWidgets.QTableWidget)[0]
        cell = metric_table.cellWidget(0, 1)
        main_button = cell.findChild(QtWidgets.QPushButton, "level1MetricMain")
        detail_button = cell.findChildren(QtWidgets.QPushButton, "level1MetricView")[0]

        main_button.click()
        self.app.processEvents()
        detail_button.click()
        self.app.processEvents()

        self.assertIn("sta://level2", window.location.text())
        self.assertIn("view_id=1", window.location.text())

    def test_level2_gid_link_single_click_opens_level3(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level2",
            {
                "version_id": 1,
                "block_key": "cdphy",
                "mode": "setup",
            },
        )
        level2 = window.stack.currentWidget()
        table = level2.findChildren(QtWidgets.QTableWidget)[0]
        gid_link = table.cellWidget(0, 0)

        self.assertIsNotNone(gid_link)
        gid_link.click()
        self.app.processEvents()

        self.assertIn("sta://level3", window.location.text())
        self.assertIn("gid=1", window.location.text())

    def test_level2_path_group_filter_follows_home_scope(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level2",
            {
                "version_id": 1,
                "block_key": "cdphy",
                "mode": "setup",
                "view_id": 1,
                "path_group": "in2reg",
            },
        )
        level2 = window.stack.currentWidget()
        combos = level2.findChildren(QtWidgets.QComboBox)

        self.assertEqual(level2.HEADERS[3], "Path Group")
        self.assertEqual(level2.path_group_combo.currentData(), "in2reg")
        self.assertIn("All Path Groups", [level2.path_group_combo.itemText(i) for i in range(level2.path_group_combo.count())])

        level2.path_group_combo.setCurrentIndex(0)
        self.app.processEvents()
        self.assertIn("sta://level2", window.location.text())
        self.assertNotIn("path_group=", window.location.text())

    def test_level3_pid_link_single_click_opens_level4(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level3",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
            },
        )
        level3 = window.stack.currentWidget()
        table = level3.findChildren(QtWidgets.QTableWidget)[0]
        pid_link = table.cellWidget(0, 0)

        self.assertIsInstance(pid_link, QtWidgets.QPushButton)
        self.assertEqual(pid_link.objectName(), "level3PidLink")
        self.assertEqual(pid_link.text(), "0001")
        self.assertTrue(pid_link.isFlat())
        pid_link.click()
        self.app.processEvents()

        self.assertIn("sta://level4", window.location.text())
        self.assertIn("pid=1", window.location.text())

    def test_level3_uses_rows_per_page_and_next_page(self):
        self._add_level3_paths(3)
        window = MainWindow(self.repo, UiSettings(level3_rows_per_page=1))
        window.navigate(
            "level3",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
            },
        )
        level3 = window.stack.currentWidget()
        table = level3.findChildren(QtWidgets.QTableWidget)[0]
        page_meta = level3.findChildren(QtWidgets.QLabel, "level3PageMeta")[0]
        next_button = level3.findChildren(QtWidgets.QPushButton, "level3NextPage")[0]

        self.assertEqual(table.rowCount(), 1)
        self.assertIn("第 1/3 頁", page_meta.text())

        next_button.click()
        self.app.processEvents()

        level3 = window.stack.currentWidget()
        table = level3.findChildren(QtWidgets.QTableWidget)[0]
        pid_link = table.cellWidget(0, 0)
        page_meta = level3.findChildren(QtWidgets.QLabel, "level3PageMeta")[0]

        self.assertIn("page=2", window.location.text())
        self.assertIsInstance(pid_link, QtWidgets.QPushButton)
        self.assertEqual(pid_link.text(), "0002")
        self.assertIn("第 2/3 頁", page_meta.text())

    def test_level3_point_cells_load_in_batches_as_full_text_without_buttons(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level3",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
            },
        )
        level3 = window.stack.currentWidget()
        table = level3.findChildren(QtWidgets.QTableWidget)[0]
        self.assertEqual(len(level3.pending_rows), 1)
        self.assertIsNone(table.cellWidget(0, 1))
        self.assertIsNone(table.cellWidget(0, 2))

        QtTest.QTest.qWait(20)
        self.app.processEvents()
        start_cell = table.cellWidget(0, 1)
        end_cell = table.cellWidget(0, 2)
        self.assertIsInstance(start_cell, ExpandableTextCell)
        self.assertIsInstance(end_cell, ExpandableTextCell)
        self.assertTrue(start_cell.is_expanded())
        self.assertTrue(end_cell.is_expanded())
        self.assertTrue(start_cell.label.wordWrap())
        self.assertTrue(end_cell.label.wordWrap())
        self.assertFalse(start_cell.findChildren(QtWidgets.QPushButton))
        self.assertFalse(end_cell.findChildren(QtWidgets.QPushButton))
        self.assertIn("start/A", start_cell.label.text().replace("\u200b", ""))
        self.assertIn("end/Z", end_cell.label.text().replace("\u200b", ""))

    def test_level3_expanded_point_text_wraps_inside_long_tokens(self):
        full_text = "Xf942YzIZ5oelc3YxC/B751R8c4i0c2UR_i_mem_stage_1/dft_insert_0_lookup_cell_latchn_clkc1154_intno68503_i/EN"
        cell = ExpandableTextCell(full_text)

        cell.set_expanded(True)

        self.assertEqual(cell.full_text, full_text)
        self.assertIn("\u200b", cell.label.text())

    def test_level4_mainui_button_opens_mainui_with_path_context(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        level4 = window.stack.currentWidget()
        labels = [label.text() for label in level4.findChildren(QtWidgets.QLabel)]

        self.assertFalse(any(text.startswith("Start:") for text in labels))

        button = level4.findChild(QtWidgets.QPushButton, "level4MainUiButton")
        self.assertIsNotNone(button)
        button.click()
        self.app.processEvents()

        self.assertIs(window.stack.currentWidget(), level4)
        self.assertIn("sta://level4", window.location.text())
        self.assertIsNotNone(window._mainui_window)
        mainui = window._mainui_view
        self.assertIsNotNone(mainui)
        self.assertEqual(mainui.lineEdit_SP.text(), "start/A")
        self.assertEqual(mainui.lineEdit_EP.text(), "end/Z")
        self.assertEqual(mainui.lineEdit_LC.text(), "common/U0")
        self.assertEqual(mainui.timing_path_id, 100)

    def test_level4_raw_timing_cell_click_opens_mainui_and_highlights_instance(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.execute(
                """
                UPDATE timing_path
                   SET raw_timing_path = ?
                 WHERE id = 100
                """,
                (
                    "\n".join(
                        [
                            "line0",
                            "line1",
                            "top/u_launch/A 0.0100",
                            "top/u_mid/Z 0.0200",
                            "top/u_capture/D 0.0300",
                        ]
                    ),
                ),
            )

        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        level4 = window.stack.currentWidget()

        level4.raw_text.line_clicked.emit(2)
        for _ in range(4):
            self.app.processEvents()

        self.assertIs(window.stack.currentWidget(), level4)
        self.assertIn("sta://level4", window.location.text())
        mainui = window._mainui_view
        self.assertIsNotNone(mainui)
        self.assertEqual(mainui.instance_name_edit.text(), "top/u_launch")
        self.assertIsNotNone(mainui._current_fp_shape_dataset)
        self.assertTrue(
            any(item.isSelected() for item in mainui._scene_items_by_instance["top/u_launch"])
        )
        self.assertTrue(
            any(isinstance(item, SelectionHaloItem) for item in mainui._selection_highlight_items)
        )
        self.assertIn("top/u_launch", self._raw_extra_selection_texts(level4))

    def test_mainui_cell_selection_highlights_current_level4_raw_cell(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.execute(
                """
                UPDATE timing_path
                   SET raw_timing_path = ?
                 WHERE id = 100
                """,
                (
                    "\n".join(
                        [
                            "line0",
                            "line1",
                            "top/u_launch/A 0.0100",
                            "top/u_mid/Z 0.0200",
                            "top/u_capture/D 0.0300",
                        ]
                    ),
                ),
            )

        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        level4 = window.stack.currentWidget()
        button = level4.findChild(QtWidgets.QPushButton, "level4MainUiButton")
        self.assertIsNotNone(button)
        button.click()
        self.app.processEvents()

        mainui = window._mainui_view
        self.assertIsNotNone(mainui)
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        self.assertTrue(mainui._select_instance_by_name("top/u_mid"))
        for _ in range(4):
            self.app.processEvents()

        self.assertIn("top/u_mid", self._raw_extra_selection_texts(level4))
        self.assertTrue(
            any(item.isSelected() for item in mainui._scene_items_by_instance["top/u_mid"])
        )

    def test_mainui_net_selection_highlights_current_level4_raw_net(self):
        window = MainWindow(self.repo)
        with self.repo.connect() as conn:
            conn.execute(
                """
                UPDATE timing_path
                   SET raw_timing_path = ?
                 WHERE id = 100
                """,
                (
                    "\n".join(
                        [
                            "line0",
                            "line1",
                            "top/u_net_src/Z 0.0100",
                            "top/u_net_src/clk_net (net) 0.0200",
                            "top/u_net_dst/A 0.0300",
                        ]
                    ),
                ),
            )
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, location
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                [
                    (100, "arrival", 2, "top/u_net_src/Z", "BUF", "(20.0,40.0)"),
                    (100, "arrival", 3, "top/u_net_src/clk_net", "net", ""),
                    (100, "arrival", 4, "top/u_net_dst/A", "BUF", "(50.0,100.0)"),
                ],
            )

        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        level4 = window.stack.currentWidget()
        button = level4.findChild(QtWidgets.QPushButton, "level4MainUiButton")
        self.assertIsNotNone(button)
        button.click()
        self.app.processEvents()

        mainui = window._mainui_view
        self.assertIsNotNone(mainui)
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        self.assertTrue(mainui._select_instance_by_name("top/u_net_src/clk_net"))
        for _ in range(4):
            self.app.processEvents()

        self.assertIn("top/u_net_src/clk_net", self._raw_extra_selection_texts(level4))
        self.assertTrue(
            any(
                isinstance(item, TimingNetLabelItem)
                and item.data(0) == "top/u_net_src/clk_net"
                for item in mainui.graphicsView.scene().items()
            )
        )

    def test_mainui_floating_window_reuses_open_shape_for_new_timing_path(self):
        window = MainWindow(self.repo)
        window.show_mainui_window(
            {
                "timing_path_id": 100,
                "startpoint": "start/A",
                "endpoint": "end/Z",
                "lastcommonpoint": "common/U0",
            }
        )
        mainui = window._mainui_view
        self.assertIsNotNone(mainui)
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        current_dataset = mainui._current_fp_shape_dataset
        self.assertIsNotNone(current_dataset)

        with self.repo.connect() as conn:
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, location
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                [
                    (101, "arrival", 1, "top/u_new_launch/A", "BUF", "(20.0,30.0)"),
                    (101, "data_path", 2, "top/u_new_data/Z", "BUF", "(50.0,90.0)"),
                ],
            )

        window.show_mainui_window(
            {
                "timing_path_id": 101,
                "startpoint": "new_start/A",
                "endpoint": "new_end/Z",
                "selected_instance": "top/u_new_data",
            }
        )
        for _ in range(4):
            self.app.processEvents()

        self.assertIs(window._mainui_view, mainui)
        self.assertEqual(mainui.timing_path_id, 101)
        self.assertEqual(mainui.lineEdit_SP.text(), "new_start/A")
        self.assertEqual(mainui.lineEdit_EP.text(), "new_end/Z")
        self.assertEqual(mainui._current_fp_shape_dataset, current_dataset)
        self.assertIn("top/u_new_data", mainui._scene_items_by_instance)
        self.assertTrue(
            any(item.isSelected() for item in mainui._scene_items_by_instance["top/u_new_data"])
        )
        self.assertTrue(
            any(isinstance(item, SelectionHaloItem) for item in mainui._selection_highlight_items)
        )

    def test_existing_mainui_window_auto_syncs_when_level4_path_changes(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        level4 = window.stack.currentWidget()
        button = level4.findChild(QtWidgets.QPushButton, "level4MainUiButton")
        self.assertIsNotNone(button)
        button.click()
        self.app.processEvents()

        mainui = window._mainui_view
        self.assertIsNotNone(mainui)
        mainui._populate_open_menu()
        action = next(action for action in mainui.open_menu.actions() if action.isEnabled())
        mainui._handle_open_menu_action(action)
        current_dataset = mainui._current_fp_shape_dataset
        self.assertIsNotNone(current_dataset)

        with self.repo.connect() as conn:
            conn.execute(
                """
                INSERT INTO level3_paths(
                    level3_id, timing_path_id, version_id, view_id, block_id, mode, gid, pid,
                    start_point_pin, end_point_pin, launch_latency, capture_latency,
                    data_latency, clock_skew, slack_no_derate, slack
                ) VALUES(2, 101, 1, 1, 2, 'setup', 1, 2, 'next_start/A', 'next_end/Z', 0.1, 0.2, 0.3, 0.4, -0.7, -0.6)
                """
            )
            conn.execute(
                """
                INSERT INTO timing_path(
                    id, version_id, view_id, block_id, mode, gid, pid,
                    start_point_pin, end_point_pin, raw_timing_path
                ) VALUES(101, 1, 1, 2, 'setup', 1, 2, 'next_start/A', 'next_end/Z', ?)
                """,
                ("new line0\nnew line1",),
            )
            conn.execute(
                """
                INSERT INTO gid_pid_mapping(
                    version_id, view_id, block_id, mode, gid, pid, level3_id, timing_path_id
                ) VALUES(1, 1, 2, 'setup', 1, 2, 2, 101)
                """
            )
            conn.executemany(
                """
                INSERT INTO timing_path_detail(
                    timing_path_id, data_type, line_idx, point, cell_type, location
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                [
                    (101, "arrival", 1, "top/u_next_launch/A", "BUF", "(15.0,25.0)"),
                    (101, "data_path", 2, "top/u_next_data/Z", "BUF", "(45.0,85.0)"),
                ],
            )

        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 2,
            },
        )
        for _ in range(4):
            self.app.processEvents()

        self.assertIs(window._mainui_view, mainui)
        self.assertIn("sta://level4", window.location.text())
        self.assertEqual(mainui.timing_path_id, 101)
        self.assertEqual(mainui.lineEdit_SP.text(), "next_start/A")
        self.assertEqual(mainui.lineEdit_EP.text(), "next_end/Z")
        self.assertEqual(mainui._current_fp_shape_dataset, current_dataset)
        self.assertIn("top/u_next_data", mainui._scene_items_by_instance)
        self.assertEqual(mainui.instance_name_edit.text(), "")
        self.assertFalse(mainui._selection_highlight_items)

    def test_level4_critical_tag_toggles_raw_text_highlight_like_html(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        level4 = window.stack.currentWidget()
        raw_text = level4.findChild(QtWidgets.QTextEdit, "level4RawTimingPath")
        critical_tag = level4.findChild(QtWidgets.QPushButton, "level4CriticalTag")

        self.assertIsNotNone(raw_text)
        self.assertIsNotNone(critical_tag)
        self.assertTrue(critical_tag.isChecked())
        self.assertGreaterEqual(
            critical_tag.minimumWidth(),
            Level4View._critical_tag_min_width(
                critical_tag.text(),
                critical_tag.font(),
            ),
        )
        self.assertEqual(len(raw_text.extraSelections()), 1)
        selection = raw_text.extraSelections()[0]
        selection_format = selection.format
        self.assertNotEqual(
            selection_format.background().style(),
            QtCore.Qt.BrushStyle.NoBrush,
        )
        self.assertGreater(selection_format.background().color().alpha(), 0)

        critical_tag.click()
        self.app.processEvents()

        self.assertFalse(critical_tag.isChecked())
        self.assertEqual(raw_text.extraSelections(), [])

        critical_tag.click()
        self.app.processEvents()

        self.assertTrue(critical_tag.isChecked())
        self.assertEqual(len(raw_text.extraSelections()), 1)
        selection = raw_text.extraSelections()[0]
        selection_format = selection.format
        self.assertNotEqual(
            selection_format.background().style(),
            QtCore.Qt.BrushStyle.NoBrush,
        )
        self.assertGreater(selection_format.background().color().alpha(), 0)

    def test_level4_raw_timing_path_uses_no_wrap_autofit_text(self):
        raw_text = AutoFitRawTimingTextEdit()
        raw_text.resize(240, 180)
        base_size = raw_text._raw_max_point_size

        raw_text.setPlainText("Startpoint: " + ("X" * 180))
        raw_text.fit_text_to_width()

        self.assertEqual(raw_text.lineWrapMode(), QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        self.assertLess(raw_text.font().pointSizeF(), base_size)
        self.assertGreaterEqual(raw_text.font().pointSizeF(), raw_text._raw_min_point_size)

    def test_level4_raw_timing_path_keeps_readable_min_with_horizontal_scroll(self):
        raw_text = AutoFitRawTimingTextEdit()
        raw_text.resize(240, 180)
        raw_text.show()

        raw_text.setPlainText("Startpoint: " + ("X" * 600))
        raw_text.fit_text_to_width()
        self.app.processEvents()

        self.assertEqual(raw_text.lineWrapMode(), QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        self.assertEqual(raw_text.font().pointSizeF(), raw_text._raw_min_point_size)
        self.assertGreater(raw_text.horizontalScrollBar().maximum(), 0)

    def test_level4_raw_timing_path_slows_horizontal_wheel_scroll(self):
        raw_text = AutoFitRawTimingTextEdit()
        raw_text.resize(240, 180)
        raw_text.show()
        raw_text.setPlainText("Startpoint: " + ("X" * 1200))
        raw_text.fit_text_to_width()
        self.app.processEvents()

        hbar = raw_text.horizontalScrollBar()
        self.assertGreater(hbar.maximum(), 200)
        hbar.setValue(100)
        initial_value = hbar.value()

        raw_text.wheelEvent(
            QtGui.QWheelEvent(
                QtCore.QPointF(10, 10),
                QtCore.QPointF(10, 10),
                QtCore.QPoint(-120, 0),
                QtCore.QPoint(0, 0),
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
                QtCore.Qt.ScrollPhase.ScrollUpdate,
                False,
            )
        )

        moved = hbar.value() - initial_value
        self.assertGreater(moved, 0)
        self.assertLessEqual(moved, 45)

    def test_level4_raw_timing_path_emits_line_only_on_double_click(self):
        raw_text = AutoFitRawTimingTextEdit()
        raw_text.resize(320, 180)
        raw_text.show()
        raw_text.setPlainText("line0\nline1")
        self.app.processEvents()

        emitted_lines = []
        raw_text.line_clicked.connect(emitted_lines.append)
        click_pos = QtCore.QPointF(8, 8)

        raw_text.mousePressEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonPress,
                click_pos,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(emitted_lines, [])

        raw_text.mouseDoubleClickEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonDblClick,
                click_pos,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(emitted_lines, [0])

    def test_level4_view_uses_raw_timing_autofit_widget(self):
        window = MainWindow(self.repo)
        window.navigate(
            "level4",
            {
                "version_id": 1,
                "view_id": 1,
                "block_id": 2,
                "mode": "setup",
                "gid": 1,
                "pid": 1,
            },
        )
        level4 = window.stack.currentWidget()
        raw_text = level4.findChild(QtWidgets.QTextEdit, "level4RawTimingPath")

        self.assertIsInstance(raw_text, AutoFitRawTimingTextEdit)
        self.assertEqual(raw_text.lineWrapMode(), QtWidgets.QTextEdit.LineWrapMode.NoWrap)


if __name__ == "__main__":
    unittest.main()
