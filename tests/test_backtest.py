"""Offline prediction and decision checks with no host history access."""

import unittest

from mcp_tools.session_cost.analysis import DEFAULT_PRICES
from mcp_tools.session_cost.forecasts import metrics, replay
from mcp_tools.session_cost.transitions import classify, decision, sensitivity, validation


class ForecastTests(unittest.TestCase):
    def test_walk_forward(self):
        rows = [[2, 0, 1], [3, 2, 1], [100, 1, 1], [5, 6, 2]]
        a, b, c = list(replay(rows, DEFAULT_PRICES))
        self.assertEqual(a[2]["ema0.3"], (2, 0, 1, 6))
        self.assertAlmostEqual(b[2]["ema0.3"][0], 2.3)
        self.assertEqual(b[2]["mean4"][0], 2.5)
        self.assertEqual(c[2]["median4"][0], 3)
        self.assertEqual(c[2]["mean4"][0], 35)
        self.assertEqual(b[2]["struct_median4"][1], 4)
        self.assertEqual(b[2]["struct_median4"][3], 8.4)
        self.assertEqual(b[2], list(replay(rows[:2] + [[1, 0, 1]], DEFAULT_PRICES))[1][2])
        self.assertEqual(list(replay(rows[:1], DEFAULT_PRICES)), [])

    def test_weights_and_errors(self):
        rows = [("x", 0, 2), ("x", 2, 2), ("y", 6, 2)]
        m = metrics(rows)
        self.assertAlmostEqual(m["rmse"], (20 / 3) ** 0.5)
        self.assertEqual(m["mae"], 2)
        self.assertEqual(m["p50"], 2)
        self.assertEqual(m["p95"], 4)
        self.assertEqual(m["wape"], 1)
        self.assertAlmostEqual(m["bias"], 1 / 3)
        self.assertEqual(metrics(rows, True)["mae"], 2.5)
        self.assertIsNone(metrics([("a", 1, 0)])["wape"])

    def test_group_exclusion_and_marker(self):
        events: list = [
            dict(key=i, model="m", rows=[[4, 6, 1], [1, 9, 1]], summary=None) for i in range(4)
        ]
        self.assertFalse(validation(events[:3], DEFAULT_PRICES))
        scores = validation(events, DEFAULT_PRICES)
        self.assertNotIn("summary", scores)
        self.assertEqual(scores["partial2"]["request"]["mae"], 0)
        self.assertAlmostEqual(scores["cold1"]["request"]["signed"], 5.4)
        events[0]["summary"] = [12, 0, 0]
        events[0]["rows"][0] = [100, 0, 0]
        self.assertFalse(validation(events[:3] + [events[0]], DEFAULT_PRICES))
        scores = validation(events, DEFAULT_PRICES)
        self.assertEqual(scores["direct1"]["request"]["predicted"], 4 * 8.6)
        self.assertNotIn("summary", scores)
        self.assertEqual(sensitivity(events, DEFAULT_PRICES), {"eligible": 0})

    def test_paired_replay(self):
        events = [
            dict(
                key=i,
                occupancy=100,
                before=120,
                after=100,
                r=1,
                summary=[10, 0, 0],
                rows=[[50, 50, 1]],
            )
            for i in range(4)
        ]
        report = sensitivity(events, (1, 0.5, 4))
        self.assertEqual(report["base"]["threshold"]["p50"], 4)
        self.assertEqual(report["cold"]["threshold"]["p50"], 6)
        self.assertEqual(report["cold"]["4"]["changed"], 4)
        self.assertEqual(report["4"]["UNCERTAIN"], 4)

    def test_roll_off_and_custom_prices(self):
        rows = [[100, 0, 1]] + [[1, 9, 1]] * 5
        predictions = list(replay(rows, (1, 0, 1)))[-1][2]
        self.assertEqual(predictions["mean4"][3], 2)
        self.assertAlmostEqual(predictions["struct_mean4"][4], 9 / 11)
        self.assertEqual(predictions["median4"][0], 1)

    def test_premium_and_boundary(self):
        self.assertEqual(decision(110, 100, 1, 1, 0.1, 3, 3), (3, 0))
        self.assertEqual(decision(120, 100, 1, 0, 0.5, 10, 6), (6, 0))
        self.assertEqual(decision(120, 100, 1, 0.5, 0.5, 10, 4), (4, 1))
        self.assertEqual(decision(120, 100, 1, 1, 0.5, 10, 1), (1, 0))
        self.assertEqual(decision(120, 100, 1, 1, 0, 0, 8), (None, 0))
        self.assertEqual(decision(120, 100, 1, 0, 1, 0, 1), (0, 1))
        self.assertEqual(decision(100, 120, 0.5, 1, 0, 0, 1), (None, 1))
        self.assertEqual(classify([1, 0]), "UNCERTAIN")
        self.assertEqual(classify([-1, 1]), "UNCERTAIN")
        self.assertEqual(classify([]), "UNCERTAIN")
        self.assertEqual(classify([1, 1]), "ROBUST_COMPACT")
        self.assertEqual(classify([-1]), "ROBUST_CONTINUE")
