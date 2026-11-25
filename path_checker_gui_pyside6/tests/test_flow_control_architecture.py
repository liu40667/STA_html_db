import inspect
import unittest
from unittest.mock import Mock

from sta_report_parser.main.flow_control.BaseFlowControl import BaseFlowControl
from sta_report_parser.main.flow_control.PrimeTimeBaseFlow import PrimeTimeBaseFlow
from sta_report_parser.main.flow_control.TempusBaseFlow import TempusBaseFlow
from sta_report_parser.main.parser_model.PrimeTime.PrimeTime_STAParser import PrimeTime_STAParser
from sta_report_parser.main.parser_model.tempus.Tempus_STAParser import Tempus_STAParser


class FlowControlArchitectureTests(unittest.TestCase):
    def test_tool_flows_inherit_base_directly(self):
        self.assertEqual(PrimeTimeBaseFlow.__bases__, (BaseFlowControl,))
        self.assertEqual(TempusBaseFlow.__bases__, (BaseFlowControl,))

    def test_tempus_has_no_primetime_flow_dependency(self):
        source = inspect.getsource(inspect.getmodule(TempusBaseFlow))
        self.assertNotIn('PrimeTimeBaseFlow', source)

    def test_shared_execution_is_owned_by_base(self):
        for method in ('run_process', '_run_single_version',
                       'run_multi_process_by_view', '_parse_single_view_task'):
            prime = getattr(PrimeTimeBaseFlow, method)
            tempus = getattr(TempusBaseFlow, method)
            base = getattr(BaseFlowControl, method)
            self.assertIs(getattr(prime, '__func__', prime),
                          getattr(base, '__func__', base))
            self.assertIs(getattr(tempus, '__func__', tempus),
                          getattr(base, '__func__', base))

    def test_each_flow_builds_its_own_parser(self):
        self.assertIsInstance(
            PrimeTimeBaseFlow._build_parser_by_type('STA', {}),
            PrimeTime_STAParser,
        )
        self.assertIsInstance(
            TempusBaseFlow._build_parser_by_type('STA', {}),
            Tempus_STAParser,
        )

    def test_zero_record_limits_skip_parser_dispatch(self):
        sta_parser = Mock()
        drv_parser = Mock()

        BaseFlowControl._dispatch_parse_file(
            'STA', sta_parser, '/tmp/setup.rpt', 1, 2, {}, Mock(),
            'setup', timing_path_limit=0,
        )
        BaseFlowControl._dispatch_parse_file(
            'DRV', drv_parser, '/tmp/cap.rpt', 1, 2, {}, Mock(),
            'capacitance', drv_max_violations_limit=0,
        )

        sta_parser.parse_file.assert_not_called()
        drv_parser.parse_file.assert_not_called()

    def test_unlimited_record_limits_reach_parser_dispatch(self):
        sta_parser = Mock()
        drv_parser = Mock()

        BaseFlowControl._dispatch_parse_file(
            'STA', sta_parser, '/tmp/setup.rpt', 1, 2, {}, Mock(),
            'setup', timing_path_limit=None,
        )
        BaseFlowControl._dispatch_parse_file(
            'DRV', drv_parser, '/tmp/cap.rpt', 1, 2, {}, Mock(),
            'capacitance', drv_max_violations_limit=None,
        )

        self.assertIsNone(sta_parser.parse_file.call_args.kwargs['timing_path_limit'])
        self.assertIsNone(
            drv_parser.parse_file.call_args.kwargs['drv_max_violations_limit']
        )


if __name__ == '__main__':
    unittest.main()
