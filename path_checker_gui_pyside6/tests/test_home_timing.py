import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import threading
import unittest
from PySide6 import QtCore, QtTest, QtWidgets

from path_checker_gui_pyside6.main.models import HomePathGroupMetric
from path_checker_gui_pyside6.main.repository import StaReportRepository
from path_checker_gui_pyside6.main.views.home_view import HomeView
from path_checker_gui_pyside6.main.views.base import apply_app_style
from path_checker_gui_pyside6.tests.test_repository import build_test_db


class HomeTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.old_style = cls.app.styleSheet()
        apply_app_style(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.app.setStyleSheet(cls.old_style)

    def setUp(self):
        self.repo = StaReportRepository(build_test_db())
        self.threads=[]
        def load(version, block):
            self.threads.append(threading.get_ident())
            return [HomePathGroupMetric(i,str(i),'setup' if i<=5 else 'hold',group,
                        -20.1111 if version==1 and group=='reg2reg' else 9.9999,
                        9999.9999 if version==1 and group=='reg2reg' else 9.9999,
                        1000000 if version==1 and group=='reg2reg' else 9)
                    for i in range(1,11) for group in ('in2reg','reg2reg','reg2out','in2out','custom')]
        self.repo.get_home_path_groups=load
        self.view=HomeView(self.repo);self.view.resize(1280,960);self.view.show();self.app.processEvents()
        self.addCleanup(self.cleanup_view)

    def cleanup_view(self):
        QtCore.QThreadPool.globalInstance().waitForDone(3000)
        self.app.processEvents();self.view.close();self.view.deleteLater();self.app.processEvents()

    def open(self, version, block='all'):
        cell=self.view._cells[(version,block)][2]
        cell.button.click()
        for _ in range(150):
            self.app.processEvents()
            if not cell.loading: break
            QtTest.QTest.qWait(10)
        self.assertFalse(cell.loading)
        return cell

    def test_width_sync_collapse_and_content_fit(self):
        table=self.view.timing_table
        base=table.columnWidth(1)
        small=self.open(2);small_width=table.columnWidth(1)
        large=self.open(1)
        self.assertGreater(table.columnWidth(1),small_width)
        self.assertTrue(small.opened)
        self.assertEqual(small.detail.columnWidth(2),large.detail.columnWidth(2))
        self.assertEqual(large.detail.columnWidth(0),60)
        required=large.detail.required_widths()['reg2reg']
        self.assertGreaterEqual(large.detail.columnWidth(2),required)
        self.assertGreaterEqual(large.detail.viewport().width(),sum(large.detail.columnWidth(i) for i in range(5)))
        large.button.click();self.app.processEvents()
        self.assertEqual(table.columnWidth(1),small_width)
        small.button.click();self.app.processEvents()
        self.assertEqual(table.columnWidth(1),base)
        self.assertTrue(all(t != threading.get_ident() for t in self.threads))

    def test_manual_resize_shared_and_fixed_view(self):
        large=self.open(1);small=self.open(2)
        large.detail.setColumnWidth(2,240);self.app.processEvents()
        self.assertEqual(small.detail.columnWidth(2),240)
        large.detail.setColumnWidth(2,20);self.app.processEvents()
        self.assertGreaterEqual(large.detail.columnWidth(2),large.detail.required_widths()['reg2reg'])
        self.assertEqual(large.detail.columnWidth(0),60)
        self.view.timing_table.setColumnWidth(1,800);self.app.processEvents()
        self.assertEqual(self.view.timing_table.columnWidth(1),800)
        large.button.click();small.button.click();self.app.processEvents()
        self.assertLess(self.view.timing_table.columnWidth(1),800)

    def test_error_is_visible_and_retry_is_possible(self):
        self.repo.get_home_path_groups=lambda *args: (_ for _ in ()).throw(RuntimeError('aggregate unavailable'))
        cell=self.open(1)
        self.assertIn('aggregate unavailable',cell.message.text())
        self.assertIsNone(cell.detail)
        cell.button.click();self.repo.get_home_path_groups=lambda *args: []
        self.open(1)
        self.assertEqual(cell.message.text(),'無 timing 資料')

    def test_metric_click_routes_to_matching_level2_scope(self):
        routes = []
        self.view.navigate_requested.connect(
            lambda name, params: routes.append((name, params))
        )
        cell = self.open(1, 'all')
        model = cell.detail.model()
        group_column = model.groups.index('reg2reg') + 1
        index = model.index(0, group_column)

        cell.detail.clicked.emit(index)
        self.app.processEvents()

        self.assertEqual(routes[-1][0], 'level2')
        self.assertEqual(
            routes[-1][1],
            {
                'version_id': 1,
                'block_key': 'all',
                'mode': 'setup',
                'view_id': 1,
                'path_group': 'reg2reg',
            },
        )

    def test_real_repository_background_load(self):
        from path_checker_gui_pyside6.tests.test_mode_aggregation import ModeAggregationTests
        fixture = ModeAggregationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.view.close()
        self.view.deleteLater()
        self.app.processEvents()
        self.repo = fixture.repo
        self.view = HomeView(self.repo)
        self.view.resize(1280,960)
        self.view.show()
        cell = self.open(1)
        self.assertIsNotNone(cell.detail)
        values = list(cell.detail.model().cells.values())
        self.assertEqual(len(values), 2)
        setup = next(value for value in values if value.mode == 'setup')
        hold = next(value for value in values if value.mode == 'hold')
        self.assertEqual((setup.wns, setup.cnt), (.1, 0))
        self.assertEqual((hold.wns, hold.tns, hold.cnt), (-.3, -.5, 2))
