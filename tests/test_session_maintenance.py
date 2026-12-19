"""Synthetic histories exercise mutation, calibration and explicit handoff boundaries."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from mcp_tools.session_cost.analysis import compare, distribution, summarize
from mcp_tools.session_cost.backtest import collect
from mcp_tools.session_cost.estimate import estimate
from mcp_tools.session_cost.handoff import ledger, record
from mcp_tools.session_cost.history import Observation
from mcp_tools.session_cost.maintenance import refresh
from mcp_tools.session_cost.server import calibration, call
from mcp_tools.session_cost.storage import load, session_key, write

A, B, C = [f"00000000-0000-0000-0000-{i:012d}" for i in range(3)]
CODEX = "codex"
AGY = "antigravity"


def event(name, **fields):
    return dict(type="event_msg", payload=dict(type=name, **fields))


def usage(total, prompt=90, cached=60, output=10):
    return event(
        "token_count",
        info=dict(
            total_token_usage=dict(total_tokens=total),
            last_token_usage=dict(
                input_tokens=prompt,
                output_tokens=output,
                cached_input_tokens=cached,
                total_tokens=prompt + output,
            ),
            model_context_window=1000,
        ),
    )


def planner(i, prompt=90):
    return dict(
        type="PLANNER_RESPONSE",
        status="DONE",
        source="MODEL",
        step_index=i,
        model="agy-model",
        input_tokens=prompt,
        cache_read_tokens=5,
        output_tokens=5,
    )


def append(path, *rows):
    with path.open("a") as stream:
        for r in rows:
            stream.write(json.dumps(r) + "\n")


class LocalData(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.index = self.data / CODEX / "index.json"
        env = patch.dict(
            os.environ, CODEX_HOME=tmp.name, AGY_HOME=tmp.name, MCP_TOOLS_DATA_DIR=str(self.data)
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CODEX_THREAD_ID", None)

    def rollout(self, uid=A, **meta):
        path = self.root / "sessions" / ("rollout-test-" + uid + ".jsonl")
        path.parent.mkdir(exist_ok=True)
        path.write_text("")
        payload = dict(id=uid, cwd=str(self.root), source="cli", cli_version="0.1.0", **meta)
        append(
            path,
            dict(type="session_meta", payload=payload),
            event("task_started"),
            dict(type="turn_context", payload=dict(model="codex-model")),
        )
        return path

    def agy(self, uid=B):
        path = self.root / "brain" / uid / ".system_generated/logs/transcript.jsonl"
        path.parent.mkdir(parents=True)
        append(path, dict(type="USER_INPUT", source="USER_EXPLICIT", step_index=0), planner(1))
        return path

    def check_rebuild(self):
        before = load(self.index)
        stats = calibration(CODEX)
        refresh(CODEX, True)
        self.assertEqual(before, load(self.index))
        self.assertEqual(stats, calibration(CODEX))
        return before[session_key(CODEX, A)]["state"]


class RefreshTests(LocalData):
    def test_backtest_segments_and_read_only_index(self):
        f = self.rollout()
        append(
            f,
            usage(100),
            usage(200),
            dict(type="turn_context", payload=dict(model="new")),
            usage(300),
            usage(100),
        )
        append(self.rollout(B, parent_thread_id=A), usage(100))
        refresh(CODEX)
        original = self.index.read_bytes()
        append(f, dict(type="compacted", payload={}), usage(150, prompt=40, cached=20))
        inventory, segments, starts, events = collect(CODEX)
        self.assertEqual(inventory["pairs"], 1)
        self.assertEqual([len(s[2]) for s in segments], [2, 1, 1, 1])
        self.assertEqual(len(starts), 1)
        self.assertEqual(events[0]["rows"], [[20, 20, 10]])
        self.assertIsNone(events[0]["summary"])
        self.assertEqual(self.index.read_bytes(), original)

    def test_partial_duplicate_and_split_compaction(self):
        f = self.rollout()
        append(
            f, usage(100), usage(100), dict(type="compacted", payload={"message": "private text"})
        )
        self.assertEqual(refresh(CODEX)["inventory"]["pending"], 1)
        self.assertEqual(refresh(CODEX)["skipped"], 1)
        occ = usage(100, 0, 0, 0)
        occ["payload"]["info"]["last_token_usage"]["total_tokens"] = 23
        append(f, occ, event("context_compacted"))
        with f.open("a") as stream:
            stream.write(json.dumps(usage(135, 25, 0))[:-1])
        self.assertEqual(refresh(CODEX)["appended"], 1)
        self.assertEqual(self.check_rebuild()["valid"], 1)
        with f.open("a") as stream:
            stream.write("}\n")
        append(f, usage(235))
        refresh(CODEX)
        s = self.check_rebuild()
        self.assertEqual(len(s["transitions"]), 1)
        t = s["transitions"][0]
        self.assertEqual((t["before"], t["after"], t["prompt"]), (100, 23, 25))
        self.assertEqual(t["reuse"], [0, 2 / 3])
        self.assertIsNone(t["summary"])
        text = self.index.read_text()
        for secret in ("private text", A, str(self.root)):
            self.assertNotIn(secret, text)
        self.assertEqual(self.index.stat().st_mode & 0o777, 0o600)

    def test_reset_rewrite_replace_truncate_and_delete(self):
        f = self.rollout()
        append(f, usage(100), usage(200), usage(100))
        refresh(CODEX)
        self.assertEqual(self.check_rebuild()["counts"]["resets"], 1)
        old = f.stat()
        f.write_text(
            f.read_text().replace('"cached_input_tokens": 60', '"cached_input_tokens": 50')
        )
        os.utime(f, ns=(old.st_atime_ns, old.st_mtime_ns))
        refresh(CODEX)
        self.assertEqual(self.check_rebuild()["totals"][1], 150)
        f.rename(f.with_suffix(".old"))
        append(self.rollout(), usage(100))
        self.assertEqual(refresh(CODEX)["scanned"], 1)
        self.assertEqual(self.check_rebuild()["valid"], 1)
        self.rollout()
        refresh(CODEX)
        self.assertEqual(self.check_rebuild()["valid"], 0)
        f.unlink()
        self.assertEqual(refresh(CODEX)["files"], 0)
        self.assertEqual(load(self.index), {})

    def test_model_change_missing_usage_and_recovery(self):
        f = self.rollout()
        append(
            f,
            dict(type="compacted", payload={}),
            usage(100),
            event("context_compacted"),
            dict(type="turn_context", payload=dict(model="next")),
            usage(200),
            usage(300),
        )
        refresh(CODEX)
        s = self.check_rebuild()
        self.assertFalse(s["transitions"])
        self.assertEqual(s["counts"]["excluded_missing_pre"], 1)
        self.assertEqual(s["counts"]["excluded_model_change"], 1)

    def test_fresh_short_resumed_child_and_copy(self):
        f = self.rollout()
        append(f, usage(100))
        append(self.rollout(B, resumed_from=A), usage(300))
        append(self.rollout(C, parent_thread_id=A), usage(100))
        refresh(CODEX)
        report = summarize(CODEX, load(self.index), {})
        self.assertEqual(report["kinds"], {"root": 1, "resumed": 1, "subagent": 1})
        startup = report["groups"]["all"]["startup"]
        self.assertEqual(startup["cost1"]["p50"], 76)
        self.assertEqual(startup["cost2"]["missing"], 1)
        append(f, dict(type="session_meta", payload=dict(id=B)))
        self.assertEqual(refresh(CODEX)["inventory"]["included"], 0)

    def test_checkpoint_and_unrelated_markers(self):
        f = self.agy()
        append(
            f,
            dict(type="CHECKPOINT", source="MODEL", status="DONE"),
            planner(2),
            dict(
                type="CHECKPOINT",
                source="SYSTEM",
                status="DONE",
                input_tokens=10,
                cache_read_tokens=90,
                output_tokens=3,
            ),
        )
        refresh(AGY)
        append(f, planner(4, 25), planner(5, 50))
        self.assertEqual(refresh(AGY)["appended"], 1)
        p = self.data / AGY / "index.json"
        before = load(p)
        refresh(AGY, True)
        self.assertEqual(before, load(p))
        t = next(iter(before.values()))["state"]["transitions"][0]
        self.assertEqual(t["after"], 30)
        self.assertEqual(t["summary"], [10, 90, 3])

    def test_concurrent_crash_and_corruption(self):
        f = self.rollout()
        append(f, usage(100))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(refresh, [CODEX, CODEX]))
        self.assertEqual(sum(r["skipped"] for r in results), 1)
        append(f, usage(200))
        with patch("os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                refresh(CODEX)
        self.assertEqual(next(iter(load(self.index).values()))["state"]["valid"], 1)
        real = os.replace

        def interrupt(src, dst):
            if dst.name == "statistics.json":
                raise OSError
            real(src, dst)

        with patch("os.replace", side_effect=interrupt):
            with self.assertRaises(OSError):
                refresh(CODEX)
        refresh(CODEX)
        self.assertEqual(self.check_rebuild()["valid"], 2)
        self.index.write_text("{")
        self.assertTrue(refresh(CODEX)["rebuild"])
        self.assertEqual(self.check_rebuild()["valid"], 2)

    def test_export_applies_to_roots_and_respects_overrides(self):
        for uid, extra in [(A, {}), (B, {"parent_thread_id": A})]:
            append(self.rollout(uid, **extra), usage(100), usage(200))
        self.index.parent.mkdir(parents=True)
        fit = dict(n=30, mae=2, low=50, high=200, params=[0, 18, None])
        groups = {
            "all": dict(compact=fit, summary=[[25, 0, 10, 20], [25, 0, 40, 50], [25, 0, 8, 10]])
        }
        write(
            self.index.with_name("statistics.json"),
            dict(provider=CODEX, updated=int(time.time()), groups=groups),
        )
        result = call({"session_id": A}, {})
        self.assertEqual(result["compact"]["extra_cost"], 46)
        self.assertEqual(result["compact"]["retained_tokens"], 18)
        self.assertEqual(
            call({"session_id": A, "compact_extra_cost": 0}, {})["compact"]["extra_cost"], 0
        )
        self.assertTrue(call({"session_id": B}, {})["compact"]["hypothetical_size"])

    def test_weak_checkpoint_and_mismatched_counter(self):
        f = self.agy()
        append(
            f,
            dict(
                type="CHECKPOINT",
                source="SYSTEM",
                status="DONE",
                input_tokens=10,
                cache_read_tokens=4,
                output_tokens=3,
            ),
            planner(4, 88),
        )
        self.assertEqual(refresh(AGY)["inventory"]["excluded_weak_checkpoint"], 1)
        append(self.rollout(), usage(100), usage(301))
        self.assertEqual(refresh(CODEX)["inventory"]["inconsistent_delta"], 1)

    def test_stale_corrupt_or_missing_export(self):
        self.index.parent.mkdir(parents=True)
        path = self.index.with_name("statistics.json")
        path.write_text("bad")
        self.assertEqual(calibration(CODEX), {})
        write(path, dict(provider=CODEX, updated=0, groups={"test": 1}))
        self.assertEqual(calibration(CODEX), {})
        write(path, dict(provider=CODEX, updated=int(time.time()), groups={"test": 1}))
        self.assertEqual(calibration(CODEX), {"test": 1})


class HandoffTests(LocalData):
    def test_marker_cross_provider_and_gross(self):
        a = self.rollout()
        append(a, usage(100))
        b = self.agy()
        marker = record("create", CODEX, A)
        self.assertEqual(record("create", CODEX, A), marker)
        key = next(iter(ledger()))
        append(a, usage(200))
        self.assertEqual(record("seal", CODEX, A, key)["preparation_gross"], [30, 60, 10])
        for text in (marker.replace(A, B), marker + "\nextra", C, "../x"):
            with self.assertRaises(ValueError):
                record("accept", AGY, B, text)
        record("accept", AGY, B, marker)
        with self.assertRaises(ValueError):
            record("accept", AGY, B, key)
        append(b, planner(2, 20))
        with patch("os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                record("ready", AGY, B, key)
        self.assertEqual(ledger()[key]["status"], "accept")
        self.assertEqual(record("ready", AGY, B, key)["recovery_gross"], [20, 5, 5])
        with self.assertRaises(ValueError):
            record("ready", AGY, B, key)
        refresh(AGY)
        report = summarize(AGY, load(self.data / AGY / "index.json"), ledger())
        self.assertEqual(report["groups"]["all"]["startup"]["prompt"]["n"], 0)
        self.assertEqual(report["groups"]["all"]["ready"]["n"], 0)

    def test_requires_identity_and_explicit_cancel(self):
        self.rollout()
        self.rollout(B)
        for bad in (None, "*", "../"):
            with self.assertRaises(ValueError):
                record("create", CODEX, bad)
        with patch.dict(os.environ, CODEX_THREAD_ID=A):
            m = record("create", CODEX)
        with self.assertRaises(ValueError):
            record("accept", CODEX, A, m)
        record("cancel", CODEX, A, m)
        with self.assertRaises(ValueError):
            record("accept", CODEX, B, m)
        p = self.data / "handoffs/records.json"
        p.write_text("corrupt")
        with self.assertRaises(ValueError):
            record("create", CODEX, B)
        self.assertEqual(p.read_text(), "corrupt")

    def test_cli_accepts_only_a_standalone_marker(self):
        script = Path(__file__).resolve().parents[1] / "entry/session-history.py"

        def cli(*args, text=""):
            return subprocess.run(
                [sys.executable, str(script), *args],
                input=text,
                text=True,
                cwd=self.root,
                capture_output=True,
                timeout=5,
            )

        self.agy()
        f = self.rollout()
        append(f, usage(100))
        marker = cli("create", "--provider", AGY, "--session-id", B).stdout
        args = ["accept", "-", "--provider", CODEX, "--session-id", A]
        self.assertNotEqual(cli(*args, text=marker + "other").returncode, 0)
        self.assertEqual(cli(*args, text=marker).returncode, 0)
        append(f, usage(200))
        key = next(iter(ledger()))
        self.assertEqual(cli("ready", key, "--provider", CODEX, "--session-id", A).returncode, 0)
        self.assertEqual(cli("refresh").returncode, 0)
        report = json.loads(cli("show", "--detail").stdout)
        pair = report[CODEX]["handoff_measurements"]["antigravity->codex"]
        self.assertEqual(pair["recovery_gross"]["output"]["p50"], 10)
        self.assertNotIn("preparation_gross", pair)

    def test_same_model_ready_and_history_replacement(self):
        self.agy(A)
        f = self.agy(B)
        marker = record("create", AGY, A)
        record("accept", AGY, B, marker)
        before = f.read_bytes()
        f.write_bytes(before.replace(b"PLANNER_RESPONSE", b"REPLACED"))
        with self.assertRaisesRegex(ValueError, "history changed"):
            record("ready", AGY, B, marker)
        f.write_bytes(before)
        append(f, planner(2, 20))
        record("ready", AGY, B, marker)
        report = summarize(AGY, {}, ledger())
        self.assertEqual(report["groups"]["agy-model"]["ready"]["p50"], 30)
        self.assertEqual(report["groups"]["all"]["ready"]["n"], 1)

    def test_unchanged_target_has_unknown_recovery(self):
        append(self.rollout(), usage(100))
        append(self.rollout(B), usage(100))
        marker = record("create", CODEX, A)
        record("accept", CODEX, B, marker)
        self.assertIsNone(record("ready", CODEX, B, marker)["recovery_gross"])


class AnalysisTests(unittest.TestCase):
    def test_quantiles_and_group_validation(self):
        d = distribution([0, 1, 2, 3, 100, None])
        self.assertEqual((d["n"], d["missing"], d["outliers"], d["p90"]), (5, 1, 1, 61.2))
        self.assertEqual(distribution([10, 20])["p25"], 12.5)
        rows = [dict(group=i // 5, before=100 + i, after=10) for i in range(40)]
        cv = compare(rows)
        self.assertEqual(cv["candidate"], "fixed")
        self.assertEqual(cv["scores"]["fixed"]["mae"], 0)
        self.assertEqual(compare(rows[:15])["scores"], {})

    def test_fallback_uncertainty_and_mean(self):
        rows = [
            Observation(90 - c, c, 10, None, None, 100, 1000, "test", None) for c in (90, 90, 0, 90)
        ]
        fit = dict(n=30, mae=3, low=50, high=200, params=[0, 20, None])
        groups = {
            "all": dict(compact=fit, baseline=[20, 5, 10, 12]),
            "test": dict(baseline=[22, 6, 11, 14]),
        }
        result = estimate(rows, dict(remaining_requests=100, compact_extra_cost=10), 0.1, 4, groups)
        self.assertEqual(result["compact"]["retained_tokens"], 20)
        self.assertEqual(result["handoff"]["retained_tokens"], 11)
        self.assertGreater(result["mean_reuse_next_cost"], result["estimated_next_cost"])
        self.assertEqual(result["recommendation"], "COMPARE_SCENARIOS")
        self.assertEqual(
            estimate(rows, {"compact_tokens": 12}, 0.1, 4, groups)["compact"]["retained_tokens"], 12
        )
