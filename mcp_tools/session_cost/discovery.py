"""Resolve local session histories without guessing by file age."""

import json
import os
import re
from pathlib import Path

PROVIDERS = ("auto", "codex", "antigravity")


class DiscoveryError(Exception):
    """A provider-neutral result suitable for returning to the MCP caller."""


def valid_id(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value) is not None
    )


def _local_file(path, root):
    try:
        path.resolve().relative_to(root.resolve())
    except (ValueError, RuntimeError):
        return False
    return path.is_file() and not path.is_symlink()


def history_root(provider):
    if provider == "codex":
        return Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser() / "sessions"
    return Path(os.environ.get("AGY_HOME", "~/.gemini/antigravity-cli")).expanduser()


def _rollouts(session_id):
    root = history_root("codex")
    for index, path in enumerate(root.rglob("rollout-*" + (session_id or "") + ".jsonl")):
        if index >= 4096:
            raise DiscoveryError("unavailable_session")
        uid = path.stem[-36:]
        if not valid_id(uid) or not _local_file(path, root):
            yield None
            continue
        # Later session_meta entries can belong to a fork's original thread.
        try:
            with path.open("rb") as stream:
                record = json.loads(stream.readline(128 * 1024))
        except (ValueError, OSError, RecursionError):
            yield None
            continue
        if not isinstance(record, dict) or not isinstance(record.get("payload"), dict):
            yield None
            continue
        payload = record["payload"]
        if record.get("type") != "session_meta" or payload.get("id") != uid:
            yield None
            continue
        yield uid, path, payload.get("cwd")


def _conversations(session_id):
    root = history_root("antigravity")
    workspaces = {}
    history = root / "history.jsonl"
    if not session_id and _local_file(history, root):
        with history.open("rb") as stream:
            remaining = 4 * 1024 * 1024
            while True:
                line = stream.readline(min(remaining, 128 * 1024) + 1)
                if not line:
                    break
                remaining -= len(line)
                if remaining < 0 or len(line) > 128 * 1024:
                    raise DiscoveryError("unavailable_session")
                record = json.loads(line)
                uid = record.get("conversationId")
                if valid_id(uid):
                    workspaces.setdefault(uid, set()).add(record.get("workspace"))

    pattern = (session_id or "*") + "/.system_generated/logs/transcript.jsonl"
    for index, path in enumerate((root / "brain").glob(pattern)):
        if index >= 4096:
            raise DiscoveryError("unavailable_session")
        uid = path.parents[2].name
        if not valid_id(uid) or not _local_file(path, root):
            yield None
            continue
        paths = workspaces.get(uid, set())
        yield uid, path, next(iter(paths)) if len(paths) == 1 else None


def discover(provider, session_id, meta):
    """Prefer an explicit ID, then Codex request metadata, then unique cwd."""
    if provider not in PROVIDERS:
        raise DiscoveryError("unavailable_session")
    matched_by = "session_id" if session_id is not None else "cwd"
    if session_id is None and provider != "antigravity" and meta is not None:
        if not isinstance(meta, dict):
            raise DiscoveryError("unavailable_session")
        if "threadId" in meta:
            provider, session_id, matched_by = "codex", meta["threadId"], "threadId"
    if matched_by != "cwd" and not valid_id(session_id):
        raise DiscoveryError("unavailable_session")

    match = None
    incomplete = False
    try:
        for name, reader in (("codex", _rollouts), ("antigravity", _conversations)):
            if provider not in ("auto", name):
                continue
            for item in reader(session_id):
                if item is None:
                    incomplete = True
                    continue
                uid, path, cwd = item
                if session_id is None:
                    if not isinstance(cwd, str) or not os.path.isabs(cwd):
                        incomplete = True
                        continue
                    if Path(cwd) != Path.cwd():
                        continue
                if match:
                    raise DiscoveryError("ambiguous_session")
                match = name, uid, path, matched_by
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
        raise DiscoveryError("unavailable_session") from None
    if not match or incomplete:
        raise DiscoveryError("unavailable_session")
    return match
