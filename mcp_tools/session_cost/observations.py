"""Reduce a forward history stream to resumable, numerical session statistics."""

import hashlib
import re

from .history import _antigravity, _codex_usage, _model, _number

HORIZONS = (1, 2, 4, 8)
RECOVERY = 8
MAX_TRANSITIONS = 64


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def initial():
    return dict(
        kind="unknown",
        version="unknown",
        counts={},
        totals=[0, 0, 0],
        turns={},
        start={},
        transitions=[],
        model=None,
        streak=0,
        last=None,
        pending=None,
        moments={},
        counter=None,
        valid=0,
        complete=True,
        recovering=False,
    )


def count(s, name):
    c = s["counts"]
    c[name] = c.get(name, 0) + 1


def moment(s, name, x):
    n, mean, m2 = s["moments"].get(name, [0, 0, 0])
    delta = x - mean
    mean += delta / (n + 1)
    s["moments"][name] = [n + 1, mean, m2 + delta * (x - mean)]


def turn(s):
    if "turn" in s:
        key = str(min(s["turn"], 1000))
        s["turns"][key] = s["turns"].get(key, 0) + 1
    s["turn"] = 0
    count(s, "turns")


def stop(s, reason):
    if s["pending"]:
        count(s, "excluded_" + reason)
    s.update(pending=None, recovering=False, last=None, streak=0)
    s["ended"] = True


def gap(s, reason):
    count(s, reason)
    s["complete"] = False
    if not s["valid"]:
        s["uncertain_start"] = True
    stop(s, reason)


def model(s, name):
    if s["model"] and name != s["model"]:
        count(s, "switches")
        stop(s, "model_change")
    s["model"] = name if name and not name.startswith("/") and name != "all" else None


def vector(obs):
    if obs and None not in (obs.uncached, obs.cached, obs.output):
        return [obs.uncached, obs.cached, obs.output]


def marker(s, summary):
    count(s, "markers")
    if s["pending"] is not None:
        count(s, "duplicate_markers")
        if summary and summary != s["pending"]["summary"]:
            s["pending"]["ambiguous"] = True
        return
    last = s["last"]
    pending = dict(summary=summary, pre=last, preceding=s["streak"], model=s["model"])
    stop(s, "boundary")
    s["pending"] = pending


def after_marker(s, prompt, tokens, window):
    p = s["pending"]
    s["pending"] = None
    pre = p["pre"]
    if not pre or not pre["length"]:
        count(s, "excluded_missing_pre")
    elif not p["model"] or p["model"] != s["model"] or p.get("ambiguous"):
        count(s, "excluded_ambiguous")
    elif pre["window"] and window and pre["window"] != window:
        count(s, "excluded_window_change")
    elif "checkpoints" in s["counts"] and (not p["summary"] or prompt > pre["length"] * 0.5):
        count(s, "excluded_weak_checkpoint")
    elif p.get("occupancy", prompt) >= pre["length"]:
        count(s, "excluded_unconfirmed_drop")
    elif len(s["transitions"]) >= MAX_TRANSITIONS:
        count(s, "excluded_capacity")
    else:
        p.update(
            prompt=prompt,
            post=tokens,
            reuse=[],
            before=pre["length"],
            after=p.get("occupancy", prompt),
        )
        s["transitions"].append(p)
        s["recovering"] = True
    count(s, "post_requests")


def observe(s, obs):
    tokens = vector(obs)
    if tokens is None or not sum(tokens[:2]):
        gap(s, "invalid_usage")
        return
    x, h, y = tokens
    prompt = x + h
    hit = h / prompt
    if s["pending"]:
        after_marker(s, prompt, tokens, obs.window)
    if s["recovering"]:
        recovery = s["transitions"][-1]["reuse"]
        recovery.append(hit)
        s["recovering"] = len(recovery) < RECOVERY
    if "turn" in s:
        s["turn"] += 1
    s["valid"] += 1
    s["streak"] += 1
    s["totals"] = [a + b for a, b in zip(s["totals"], tokens)]
    n = s["valid"]
    if n == 1:
        s["first_model"] = s["model"]
        if not s["counts"].get("turns") or not s["model"]:
            s["uncertain_start"] = True
    if n <= 8 and not s.get("ended"):
        s.setdefault("early_hits", []).append(hit)
        if n in HORIZONS:
            s["start"][str(n)] = s["totals"][:]
    prev = s["last"]
    if prev and prev["length"]:
        moment(s, "growth_early" if n <= 8 else "growth_late", obs.context - prev["length"])
        moment(s, "reuse", min(1, h / prev["length"]))
        if h == 0:
            count(s, "misses")
        else:
            moment(s, "reuse_nonzero", min(1, h / prev["length"]))
    s["last"] = dict(length=obs.context, window=obs.window, hit=hit, tokens=tokens)


def metadata(s, p, uid):
    if s.get("identified"):
        count(s, "repeat_meta")
        if p.get("id") != uid:
            s["copied"] = True
            stop(s, "copied")
        return
    s["identified"] = True
    if p.get("id") != uid:
        return
    source = p.get("source")
    if p.get("parent_thread_id") or (isinstance(source, dict) and "subagent" in source):
        s["kind"] = "subagent"
    elif p.get("forked_from_id") or p.get("history_base"):
        s["kind"] = "fork"
    elif p.get("resumed_from") or p.get("resume_from"):
        s["kind"] = "resumed"
    elif source in ("cli", "exec", "vscode"):
        s["kind"] = "root"
    v = p.get("cli_version")
    if isinstance(v, str) and re.fullmatch(r"\d+\.\d+\.\d+[.a-z0-9-]{0,20}", v):
        s["version"] = v
    if isinstance(p.get("cwd"), str):
        s["project"] = fingerprint(p["cwd"])


def codex(s, row, uid):
    k = row.get("type")
    p = row.get("payload")
    if not isinstance(p, dict):
        return
    if k == "session_meta":
        if s["valid"] and not s.get("identified"):
            s["uncertain_start"] = True
        metadata(s, p, uid)
    elif k == "turn_context":
        model(s, _model(p.get("model")))
    elif k == "compacted":
        count(s, "compacted")
        record = p.get("latest_token_usage_record")
        summary = None
        if (
            isinstance(record, dict)
            and p.get("compaction_response_id")
            and (
                record.get("response_id") == p["compaction_response_id"]
                and record.get("thread_id", uid) == uid
            )
        ):
            summary = vector(_codex_usage({"last_token_usage": record.get("usage")}, None))
        marker(s, summary)
    elif k == "event_msg":
        e = p.get("type")
        if e == "task_started":
            turn(s)
        elif e == "context_compacted":
            marker(s, None)
        elif e == "thread_rolled_back":
            gap(s, "rollback")
        elif e == "token_count":
            codex_counter(s, p.get("info"))


def codex_counter(s, info):
    count(s, "records")
    if not isinstance(info, dict):
        count(s, "no_info")
        return
    total = info.get("total_token_usage")
    current = _number(total.get("total_tokens")) if isinstance(total, dict) else None
    if current is None:
        gap(s, "missing_counter")
        return
    components = (
        "input_tokens",
        "cached_input_tokens",
        "output_tokens",
        "reasoning_output_tokens",
        "cache_write_input_tokens",
    )
    counters = [_number(total.get(k)) for k in components]
    previous = s.get("components")
    prev = s["counter"]
    s["components"] = counters
    s["counter"] = current
    obs = _codex_usage(info, None)
    if current == prev:
        count(s, "duplicates")
        last = info.get("last_token_usage")
        if (
            isinstance(last, dict)
            and last.get("input_tokens") == last.get("output_tokens") == 0
            and obs
            and obs.context
        ):
            count(s, "occupancy")
            if s["pending"]:
                s["pending"]["occupancy"] = obs.context
        return
    last = info.get("last_token_usage")
    if isinstance(last, dict):
        if "cache_write_input_tokens" in last:
            count(s, "write_field")
        if "last_usage_includes_reasoning" in info:
            count(s, "reasoning_flag")
    if prev is not None:
        count(s, "changes")
        if prev > current:
            gap(s, "resets")
        elif not obs or current - prev != obs.context:
            gap(s, "inconsistent_delta")
            return
        elif (
            previous
            and isinstance(last, dict)
            and any(
                a - b != last[k]
                for a, b, k in zip(counters, previous, components)
                if a is not None and b is not None and _number(last.get(k)) is not None
            )
        ):
            gap(s, "component_mismatch")
            return
    elif not obs or current != obs.context:
        s["uncertain_start"] = True
        count(s, "inherited_counter")
    observe(s, obs)


def antigravity(s, row, uid):
    k = row.get("type")
    if not s.get("identified"):
        s["identified"] = True
        if row.get("parent_conversation_id") or row.get("source") == "SUBAGENT":
            s["kind"] = "subagent"
        elif row.get("forked_from_id"):
            s["kind"] = "fork"
        elif row.get("step_index") != 0 or row.get("resumed_from"):
            s["kind"] = "resumed"
        elif k == "USER_INPUT" and row.get("source") == "USER_EXPLICIT":
            s["kind"] = "root"
    if k == "USER_INPUT" and row.get("source") == "USER_EXPLICIT":
        turn(s)
    if k == "CHECKPOINT" and row.get("source") == "SYSTEM" and row.get("status") == "DONE":
        count(s, "checkpoints")
        values = [
            _number(row.get(f)) for f in ("input_tokens", "cache_read_tokens", "output_tokens")
        ]
        marker(s, values if None not in values else None)
    if k != "PLANNER_RESPONSE" or row.get("source") != "MODEL" or row.get("status") != "DONE":
        return
    count(s, "records")
    item = next(_antigravity([row]), None)
    if not item:
        gap(s, "invalid_usage")
        return
    step = row["step_index"]
    if s["counter"] == step:
        count(s, "duplicates")
        return
    if s["counter"] is not None and step < s["counter"]:
        gap(s, "resets")
    s["counter"] = step
    model(s, item.model)
    observe(s, item)
