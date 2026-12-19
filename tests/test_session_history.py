"""Synthetic local histories for both CLI providers."""

import json
import tempfile
import unittest
from pathlib import Path

from mcp_tools.session_cost.history import read_usage, reverse_records


def turn(model):
    return {"type": "turn_context", "payload": {"model": model}}


def usage(counter, **fields):
    last = dict(
        input_tokens=100,
        cached_input_tokens=80,
        output_tokens=10,
        reasoning_output_tokens=4,
        total_tokens=110,
    )
    last.update(fields)
    info = {
        "total_token_usage": {"total_tokens": counter},
        "last_token_usage": last,
        "model_context_window": 1000,
    }
    return {"type": "event_msg", "payload": {"type": "token_count", "info": info}}


def planner(step, **fields):
    row = dict(
        type="PLANNER_RESPONSE",
        source="MODEL",
        status="DONE",
        step_index=step,
        model="gemini",
        input_tokens=20,
        cache_read_tokens=80,
        output_tokens=10,
    )
    row.update(fields)
    return row


class HistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "history.jsonl"

    def sample(self, *rows, provider="codex", size=16):
        self.path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        return read_usage(provider, self.path, size)

    def test_resume_and_rate_only_duplicates(self):
        duplicate = usage(330)
        duplicate["payload"]["rate_limits"] = {}
        rows = self.sample(turn("gpt"), usage(220), turn("gpt"), usage(330), duplicate)
        self.assertEqual(len(rows), 2)
        row = rows[0]
        self.assertEqual((row.uncached, row.cached, row.output, row.reasoning), (20, 80, 10, 4))
        self.assertEqual((row.context, row.model, row.window), (110, "gpt", 1000))
        self.assertIsNone(row.cache_write)

    def test_copied_parent_and_repeated_rate_on_model_switch(self):
        rows = self.sample(turn("old"), usage(110), turn("new"), usage(110))
        self.assertEqual(rows, [])
        rows = self.sample(turn("old"), usage(110), turn("new"), usage(110), usage(220))
        self.assertEqual([r.model for r in rows], ["new"])
        rows = self.sample(
            turn("same"), usage(110), {"type": "session_meta"}, turn("same"), usage(220)
        )
        self.assertEqual(len(rows), 1)

    def test_counter_reset(self):
        rows = self.sample(turn("gpt"), usage(330), usage(110), usage(220))
        self.assertEqual(len(rows), 2)

    def test_model_change_and_compaction(self):
        for boundary in (
            turn("new"),
            {"type": "compacted"},
            {"type": "event_msg", "payload": {"type": "context_compacted"}},
        ):
            rows = self.sample(turn("old"), usage(110), boundary, turn("new"), usage(220))
            self.assertEqual([r.model for r in rows], ["new"])
        rows = self.sample(turn("old"), usage(110), {"type": "compacted"})
        self.assertEqual(rows, [])

    def test_post_compaction_occupancy_only(self):
        rows = self.sample(
            usage(110),
            {"type": "compacted"},
            usage(110, input_tokens=0, output_tokens=0, total_tokens=23),
        )
        self.assertEqual(rows[0].context, 23)
        self.assertIsNone(rows[0].output)

    def test_missing_counters(self):
        self.assertEqual(self.sample(turn("gpt")), [])
        row = self.sample(usage(110, cached_input_tokens=None))[0]
        self.assertIsNone(row.uncached)
        self.assertIsNone(row.cached)
        self.assertIsNone(row.timestamp)
        self.assertEqual(len(self.sample(usage(110), usage(None), usage(None))), 1)

    def test_antigravity_step_identity(self):
        rows = self.sample(
            planner(1),
            planner(3),
            planner(3),
            planner(4, status="CANCELED"),
            provider="antigravity",
        )
        self.assertEqual(len(rows), 2)
        row = rows[0]
        self.assertEqual((row.uncached, row.cached, row.output, row.context), (20, 80, 10, 110))
        self.assertIsNone(row.reasoning)
        self.assertIsNone(row.window)

    def test_antigravity_boundaries(self):
        for older in (planner(3), planner(1, model="other"), {"type": "CHECKPOINT"}):
            rows = self.sample(planner(0), older, planner(2), provider="antigravity")
            self.assertEqual(len(rows), 1)
        self.assertEqual(
            self.sample(planner(0, cache_read_tokens=None), provider="antigravity"), []
        )

    def test_bounded_lines_and_append(self):
        self.path.write_bytes(
            b'{"a":1}\n'
            + b'{"large":"'
            + b"a" * (2**21)
            + b'"}\n\xff\nnull\n[]\n{"b":2}\n{"partial":'
        )
        records = reverse_records(self.path)
        self.assertEqual(next(records), {"b": 2})
        with self.path.open("ab") as stream:
            stream.write(b"3}\n")
        self.assertEqual(list(records), [{"a": 1}])
        self.assertEqual(next(reverse_records(self.path)), {"partial": 3})

    def test_oversized_boundary(self):
        body = "x" * (2**21)
        for marker in ("compacted", "CHECKPOINT"):
            boundary = dict(type=marker, payload=body)
            self.assertEqual(self.sample(usage(110), boundary), [])
            self.assertEqual(self.sample(planner(1), boundary, provider="antigravity"), [])

    def test_newest_first_limit(self):
        rows = self.sample(turn("gpt"), usage(110), usage(220, cached_input_tokens=42), size=1)
        self.assertEqual([r.cached for r in rows], [42])


if __name__ == "__main__":
    unittest.main()
