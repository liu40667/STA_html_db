import unittest

from sta_report_parser.main.parser_model.PrimeTime import PrimeTime_DRVParser


class PrimeTimeDRVContractTest(unittest.TestCase):
    def setUp(self):
        self.parser = PrimeTime_DRVParser()

    def test_transition_model(self):
        raw = (
            "0 NID: 877 WORST_TR: 0.211 MAX_TR: 0.125 tran_slk: -0.086 "
            "DRV_REF: DRIVE REF: LOAD DRV_N: u_drive/ZN PIN: u_load/CP"
        )
        result = list(self.parser.parse_transition(raw, "clock_transition"))[0]
        self.assertEqual(result.transition_type, "clock_transition")
        self.assertEqual(result.nid, 0)
        self.assertEqual(result.drive_pin, "u_drive/ZN")
        self.assertAlmostEqual(result.slack, -0.086)

    def test_capacitance_model(self):
        result = list(self.parser.parse_capacitance("u1/A 0.10 0.15 -0.05 (VIOLATED)"))[0]
        self.assertEqual(result.cid, 0)
        self.assertEqual(result.pin, "u1/A")
        self.assertAlmostEqual(result.actual_cap, 0.15)

    def test_min_pulse_model(self):
        raw = "u1/CP (low) 0.2391 -0.0470 -0.2861 (VIOLATED) clk"
        result = list(self.parser.parse_min_pulse(raw))[0]
        self.assertEqual(result.row_id, 0)
        self.assertEqual(result.pin, "u1/CP (low)")
        self.assertEqual(result.clock, "clk")

    def test_noise_and_aggressor_models(self):
        raw = "\n".join([
            "noise_region: above_low",
            "u1/I (victim_net)",
            "Aggressors:",
            "agg_net",
            "0.1653 0.1166",
            "Total: 0.3589 0.4988 -29.97%",
        ])
        result = list(self.parser.parse_noise(raw, "noise_at_source"))[0]
        self.assertEqual(result.noise_region, "above_low")
        self.assertEqual(result.pin, "u1/I")
        self.assertAlmostEqual(result.width, 0.3589)
        self.assertAlmostEqual(result.height, 0.4988)
        self.assertAlmostEqual(result.slack, -29.97)
        self.assertEqual(result.aggressors[0].agg_net, "agg_net")
        self.assertAlmostEqual(result.aggressors[0].height, 0.1166)

    def test_double_switch_record(self):
        raw = "victim_net rise 0.20 0.10 -0.10"
        result = list(self.parser.parse_double_switch(raw))[0]
        self.assertNotIn("version_id", result)
        self.assertEqual(result["victim_net"], "victim_net")
        self.assertAlmostEqual(result["double_switch_slack"], -0.10)


if __name__ == "__main__":
    unittest.main()
