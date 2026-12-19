"""Analytical examples for session cost estimates."""

import unittest

from mcp_tools.session_cost.estimate import estimate
from mcp_tools.session_cost.history import Observation


def sample(length, cached, output=10):
    return Observation(
        length - cached - output, cached, output, 5, None, length, 10000, "test", None
    )


class EstimateTests(unittest.TestCase):
    def setUp(self):
        self.rows = [sample(1000, 900), sample(900, 800), sample(800, 700)]
        self.options = dict(
            handoff_tokens=100, handoff_extra_cost=270, compact_tokens=500, compact_extra_cost=0
        )

    def test_full_prefix_and_cold_transition(self):
        result = estimate(self.rows, self.options, 0.1, 4)
        self.assertEqual(result["cost_unit"], "equivalent_input_tokens")
        self.assertEqual(result["median_request_cost"], 210)
        self.assertEqual(result["estimated_next_cost"], 230)
        self.assertEqual(result["cache_hit_ratio"], round(2400 / 2670, 4))
        self.assertEqual(result["prefix_reuse"], 1)
        self.assertEqual(result["median_context_growth"], 100)
        self.assertEqual(result["headroom_tokens"], 9000)
        self.assertEqual(result["handoff"]["cold_premium"], 90)
        self.assertEqual(result["handoff"]["saving_per_request"], 90)
        self.assertEqual(result["handoff"]["break_even_requests"], 4)
        self.assertEqual(result["compact"]["break_even_requests"], 9)
        self.assertNotIn("net_savings", result["compact"])
        self.assertNotIn("remaining_requests", result)
        self.assertEqual(result["recommendation"], "CONTINUE_BELOW_BREAK_EVEN")

    def test_horizon(self):
        for n, best in [(3, "CONTINUE"), (4, "CONTINUE"), (5, "HANDOFF")]:
            result = estimate(self.rows, dict(self.options, remaining_requests=n), 0.1, 4)
            self.assertEqual(result["recommendation"], best)
            self.assertEqual(result["handoff"]["net_savings"], 90 * n - 360)

    def test_uncached_and_partial(self):
        for cached, price in [(0, 1), (450, 0.55)]:
            result = estimate([sample(1000, cached), sample(900, 0)], self.options, 0.1, 4)
            self.assertEqual(result["handoff"]["saving_per_request"], round(price * 900))
            self.assertEqual(result["estimated_next_cost"], round(price * 1000) + 130)

    def test_no_recurring_savings(self):
        for alpha, size in [(0, 0), (0.1, 1000), (1, 2000)]:
            result = estimate(self.rows, {"handoff_tokens": size}, alpha, 4)
            self.assertIsNone(result["handoff"]["break_even_requests"])

    def test_small_samples_and_conditional(self):
        for rows in ([], self.rows[:1]):
            result = estimate(rows, {}, 0.1, 4)
            self.assertEqual(result["status"], "insufficient_data")
            self.assertNotIn("recommendation", result)
        result = estimate(self.rows, {}, 0.1, 4)
        self.assertEqual(result["confidence"], "low")
        self.assertIn("conditional", result)
        self.assertIsNone(result["compact"]["extra_cost"])
        self.assertTrue(result["handoff"]["hypothetical_size"])

    def test_conditional_horizon(self):
        result = estimate(self.rows, {"remaining_requests": 12}, 0.1, 4)
        self.assertEqual(result["recommendation"], "CONDITIONAL_COMPACT_OR_HANDOFF")

    def test_outlier(self):
        rows = [sample(n, 0) for n in (8500, 8400, 8300, 200, 100)]
        self.assertEqual(estimate(rows, {}, 0.1, 4)["median_context_growth"], 100)


if __name__ == "__main__":
    unittest.main()
