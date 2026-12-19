"""Session lookup against temporary provider homes."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp_tools.session_cost.discovery import DiscoveryError, discover

A, B, C = (f"00000000-0000-0000-0000-{i:012d}" for i in range(3))


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        homes = patch.dict(
            os.environ,
            CODEX_HOME=directory.name,
            AGY_HOME=directory.name,
            CODEX_THREAD_ID=A,
            CODEX_SESSION_ID=B,
        )
        homes.start()
        self.addCleanup(homes.stop)

    def rollout(self, uid, cwd="."):
        path = self.root / "sessions/2026/01/01" / ("rollout-date-" + uid + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {"type": "session_meta", "payload": {"id": uid, "cwd": str(Path(cwd).resolve())}}
            )
            + "\n"
        )
        return path

    def transcript(self, uid, cwd="."):
        path = self.root / "brain" / uid / ".system_generated/logs/transcript.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        if cwd:
            with (self.root / "history.jsonl").open("a") as stream:
                stream.write(
                    json.dumps({"conversationId": uid, "workspace": str(Path(cwd).resolve())})
                    + "\n"
                )
        return path

    def test_missing_and_invalid(self):
        with self.assertRaisesRegex(DiscoveryError, "unavailable_session"):
            discover("auto", None, {})
        self.rollout(A)
        for bad in ("*", "../" + A, "", 1, "bad"):
            with self.assertRaises(DiscoveryError):
                discover("codex", bad, {})
            with self.assertRaises(DiscoveryError):
                discover("auto", None, {"threadId": bad})
        with self.assertRaises(DiscoveryError):
            discover("auto", None, {"threadId": B})

    def test_codex_precedence_and_projects(self):
        self.rollout(A, self.root)
        path = self.rollout(B)
        self.assertEqual(discover("auto", None, {}), ("codex", B, path, "cwd"))
        self.rollout(C)
        with self.assertRaisesRegex(DiscoveryError, "ambiguous_session"):
            discover("auto", None, {})
        meta = {"threadId": B}
        self.assertEqual(discover("auto", None, meta), ("codex", B, path, "threadId"))
        self.assertEqual(discover("auto", A, meta)[1], A)

    def test_ambiguous_across_providers(self):
        self.rollout(A)
        self.transcript(A)
        for uid in (None, A):
            with self.assertRaisesRegex(DiscoveryError, "ambiguous_session"):
                discover("auto", uid, {})
        self.assertEqual(discover("antigravity", A, {})[0], "antigravity")

    def test_agy_workspace_coverage(self):
        path = self.transcript(A)
        self.transcript(B, self.root)
        self.assertEqual(discover("auto", None, {}), ("antigravity", A, path, "cwd"))
        self.transcript(C, None)
        with self.assertRaisesRegex(DiscoveryError, "unavailable_session"):
            discover("antigravity", None, {})
        (self.root / "history.jsonl").write_bytes(b"{" + b" " * 4200000)
        with self.assertRaises(DiscoveryError):
            discover("auto", None, {})
        self.assertEqual(discover("auto", C, {})[-1], "session_id")

    def test_mismatched_first_metadata(self):
        path = self.rollout(A)
        path.write_text(path.read_text().replace(A, B) + path.read_text())
        with self.assertRaises(DiscoveryError):
            discover("codex", A, {})
