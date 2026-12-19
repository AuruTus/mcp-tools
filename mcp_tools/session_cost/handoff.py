"""Explicit, local handoff boundaries. No transcript or document search."""

import os
import re
import time
import uuid

from .discovery import discover, valid_id
from .storage import data_root, load, locked, prefix, scan, write

MARKER = """<!-- mcp-tools-handoff:v1
id: {id}
source_provider: {provider}
source_session: {session_id}
-->"""


def ledger():
    path = data_root() / "handoffs" / "records.json"
    try:
        return load(path)
    except FileNotFoundError:
        if path.is_symlink():
            raise
        return {}


def identifier(value, events):
    if valid_id(value):
        uid = value
    else:
        match = re.fullmatch(
            r"<!-- mcp-tools-handoff:v1\nid: ([a-f0-9-]{36})\nsource_provider: (codex|antigravity)\nsource_session: ([a-f0-9-]{36})\n-->",
            value.strip(),
        )
        if not match:
            raise ValueError("invalid marker")
        uid = match[1]
        if uid in events and value.strip() != MARKER.format(id=uid, **events[uid]["create"]):
            raise ValueError("source mismatch")
    if uid not in events:
        raise ValueError("unknown handoff")
    return uid


def snapshot(provider, uid, previous=None):
    _, _, path, _ = discover(provider, uid, {})
    entry, _ = scan(provider, uid, path)
    s = entry["state"]
    last = s["last"] or {}
    result = dict(
        provider=provider,
        session_id=uid,
        time=int(time.time()),
        model=s["model"],
        kind=s["kind"] if not s.get("copied") else "copied",
        index=s["valid"],
        counter=s["counter"],
        context=last.get("length"),
        window=last.get("window"),
        tokens=last.get("tokens"),
        offset=entry["offset"],
        digest=entry["digest"],
        totals=s["totals"] if s["complete"] else None,
        markers=s["counts"].get("markers", 0),
        switches=s["counts"].get("switches", 0),
    )
    if previous:
        with path.open("rb") as f:
            if (
                result["offset"] < previous["offset"]
                or prefix(f, previous["offset"]).hexdigest() != previous["digest"]
            ):
                raise ValueError("session history changed before boundary")
    return result


def difference(a, b):
    if not a["totals"] or not b["totals"] or b["index"] <= a["index"]:
        return None
    if any(a[k] != b[k] for k in ("provider", "session_id", "model", "markers", "switches")):
        return None
    return [y - x for x, y in zip(a["totals"], b["totals"])]


def record(action, provider, session_id=None, marker=""):
    uid = session_id
    if uid is None and provider == "codex":
        uid = os.getenv("CODEX_THREAD_ID")
    if not valid_id(uid) or provider not in ("codex", "antigravity"):
        raise ValueError("provide the exact session UUID")
    directory = data_root() / "handoffs"
    with locked(directory):
        events = ledger()
        if action == "create":
            for key, event in events.items():
                source = event["create"]
                if (source["provider"], source["session_id"]) == (provider, uid) and event[
                    "status"
                ] in ("create", "seal", "accept"):
                    return MARKER.format(id=key, **source)
            key = str(uuid.uuid4())
            events[key] = {"create": snapshot(provider, uid), "status": "create"}
        else:
            key = identifier(marker, events)
            e = events[key]
            source = e["create"]
            same_source = (provider, uid) == (source["provider"], source["session_id"])
            target = e.get("accept", {})
            same_target = (provider, uid) == (target.get("provider"), target.get("session_id"))
            if action == "accept" and e["status"] in ("create", "seal") and not same_source:
                if any(
                    (t.get("provider"), t.get("session_id")) == (provider, uid)
                    for t in (v.get("accept", {}) for v in events.values())
                ):
                    raise ValueError("target already linked")
                e[action] = snapshot(provider, uid)
            elif action == "seal" and same_source and e["status"] == "create":
                e[action] = snapshot(provider, uid, source)
                e["preparation_gross"] = difference(source, e[action])
            elif action == "ready" and same_target and e["status"] == "accept":
                e[action] = snapshot(provider, uid, target)
                e["recovery_gross"] = difference(target, e[action])
            elif (
                action == "cancel"
                and (same_source or same_target)
                and e["status"] not in ("ready", "cancel")
            ):
                e[action] = int(time.time())
            else:
                raise ValueError("invalid transition or session")
            e["status"] = action
        write(directory / "records.json", events)
        if action == "create":
            return MARKER.format(id=key, **events[key]["create"])
        return dict(
            status=action,
            source_provider=source["provider"],
            target_provider=events[key].get("accept", {}).get("provider"),
            preparation_gross=e.get("preparation_gross"),
            recovery_gross=e.get("recovery_gross"),
        )
