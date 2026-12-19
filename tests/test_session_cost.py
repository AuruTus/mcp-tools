"""Analytical examples and end-to-end stdio calls without provider CLIs."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mcp_tools.session_cost.estimate import estimate
from mcp_tools.session_cost.history import Observation

ROOT = Path(__file__).resolve().parents[1]
UID = "11111111-2222-3333-4444-555555555555"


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


class ServerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        path = self.root / "brain" / UID / ".system_generated/logs/transcript.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(
            "".join(
                json.dumps(
                    dict(
                        type="PLANNER_RESPONSE",
                        source="MODEL",
                        status="DONE",
                        model="test",
                        step_index=i,
                        input_tokens=100,
                        cache_read_tokens=200,
                        output_tokens=50,
                        text="private marker",
                    )
                )
                + "\n"
                for i in range(3)
            )
        )
        self.env = dict(
            os.environ,
            AGY_HOME=directory.name,
            CODEX_HOME=directory.name,
            MCP_TOOLS_DATA_DIR=str(self.root / "data"),
        )

    def exchange(self, *messages):
        data = "".join(
            json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)) + "\n"
            for i, (m, p) in enumerate(messages)
        )
        output = subprocess.check_output(
            [sys.executable, str(ROOT / "entry" / "session-cost.py")],
            input=data,
            text=True,
            env=self.env,
            cwd=self.root,
            timeout=5,
        )
        self.assertNotIn("private marker", output)
        return [json.loads(line) for line in output.splitlines()]

    def call(self, **args):
        (reply,) = self.exchange(("tools/call", dict(name="estimate_session_cost", arguments=args)))
        return json.loads(reply["result"]["content"][0]["text"])

    def test_protocol(self):
        init, listing = self.exchange(("initialize", {}), ("tools/list", {}))
        self.assertEqual(init["result"]["serverInfo"]["name"], "session-cost")
        self.assertEqual([t["name"] for t in listing["result"]["tools"]], ["estimate_session_cost"])
        self.assertEqual(self.call(session_id=UID)["sample_size"], 3)
        self.assertEqual(self.call()["status"], "unavailable_session")
        self.assertFalse((self.root / "data").exists())

    def test_thread_metadata_routes_codex(self):
        path = self.root / "sessions" / ("rollout-date-" + UID + ".jsonl")
        path.parent.mkdir()
        rows = [
            dict(type="session_meta", payload=dict(id=UID)),
            dict(type="turn_context", payload=dict(model="test")),
        ]
        for total in (300, 600):
            info = dict(
                total_token_usage=dict(total_tokens=total),
                last_token_usage=dict(input_tokens=250, cached_input_tokens=200, output_tokens=50),
            )
            rows.append(dict(type="event_msg", payload=dict(type="token_count", info=info)))
        path.write_text("\n".join(map(json.dumps, rows)))
        params = dict(name="estimate_session_cost", _meta={"threadId": UID})
        (reply,) = self.exchange(("tools/call", params))
        result = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(result["matched_by"], "threadId")
        self.assertEqual(result["provider"], "codex")
        self.assertEqual(result["median_request_cost"], 270)

    def test_invalid_params(self):
        bad = [
            *({"sample_size": x} for x in (True, 0, 129, 1.5, None)),
            {"remaining_requests": -1},
            {"provider": "agy"},
            {"session_id": "../"},
            {"alpha": 1.1},
            {"beta": False},
            {"other": 1},
            [],
            {"compact_tokens": -1},
        ]
        replies = self.exchange(
            *[("tools/call", dict(name="estimate_session_cost", arguments=a)) for a in bad]
        )
        self.assertEqual([r["error"]["code"] for r in replies], [-32602] * len(bad))

    def test_user_weights_and_fallback(self):
        path = self.root / "data/antigravity/weights.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"version":1,"alpha":0.25,"beta":3}')
        result = self.call(session_id=UID, beta=2)
        self.assertEqual(result["median_request_cost"], 250)
        for invalid in ("{", '{"version":2,"alpha":0.25,"beta":3}', "[]" * 3000):
            path.write_text(invalid)
            result = self.call(session_id=UID)
            self.assertIn("invalid", result["weights"])
            self.assertEqual(result["alpha"], 0.1)
            self.assertEqual(path.read_text(), invalid)
        self.env["MCP_TOOLS_DATA_DIR"] = str(path)
        self.assertEqual(self.call(session_id=UID)["status"], "ok")

    def test_relative_to_server_even_in_read_only_checkout(self):
        # Stand in for an installed checkout without using the user's data.
        del self.env["MCP_TOOLS_DATA_DIR"]
        checkout = self.root / "checkout"
        data = checkout / "data/antigravity"
        data.mkdir(parents=True)
        shutil.copytree(
            ROOT / "entry", checkout / "entry", ignore=shutil.ignore_patterns("__pycache__")
        )
        shutil.copytree(
            ROOT / "mcp_tools", checkout / "mcp_tools", ignore=shutil.ignore_patterns("__pycache__")
        )
        (data / "weights.json").write_text('{"version":1,"alpha":0.3,"beta":3}')
        data.chmod(0o555)
        self.addCleanup(data.chmod, 0o755)
        message = dict(
            jsonrpc="2.0",
            id=1,
            method="tools/call",
            params=dict(name="estimate_session_cost", arguments=dict(session_id=UID)),
        )
        output = subprocess.check_output(
            [sys.executable, "-B", str(checkout / "entry" / "session-cost.py")],
            input=json.dumps(message),
            text=True,
            env=self.env,
            cwd=self.root,
        )
        self.assertEqual(
            json.loads(json.loads(output)["result"]["content"][0]["text"])["alpha"], 0.3
        )


if __name__ == "__main__":
    unittest.main()
