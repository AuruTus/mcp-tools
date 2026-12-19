"""Read a bounded snapshot of provider histories without retaining transcript text."""

import json
import re
from dataclasses import dataclass, replace
from typing import Optional


@dataclass(frozen=True)
class Observation:
    uncached: Optional[int]
    cached: Optional[int]
    output: Optional[int]
    reasoning: Optional[int]
    cache_write: Optional[int]
    context: int
    window: Optional[int]
    model: Optional[str]
    timestamp: Optional[str]


def reverse_records(path):
    """Scan a fixed tail, retaining only the header of oversized records."""
    max_line = 1024 * 1024
    with path.open("rb") as stream:
        end = stream.seek(0, 2)
        limit = max(0, end - 32 * 1024 * 1024)
        suffix = b""
        oversized = False
        while end > limit:
            start = max(limit, end - 65536)
            stream.seek(start)
            parts = stream.read(end - start).split(b"\n")
            end = start
            for index in range(len(parts) - 1, -1, -1):
                line = parts[index] + suffix
                oversized = oversized or len(line) > max_line
                if index == 0 and start:
                    suffix = line[:1024] if oversized else line
                    break
                suffix = b""
                if oversized:
                    oversized = False
                    # Real compacted records can exceed 1 MiB. Never cross
                    # a recognized boundary just because its body was skipped.
                    if re.search(
                        rb'"type"\s*:\s*"(compacted|CHECKPOINT|turn_context|session_meta|event_msg|PLANNER_RESPONSE)"',
                        line[:1024],
                    ):
                        return
                    continue
                try:
                    row = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(row, dict):
                    yield row


def _number(value):
    if type(value) is int and 0 <= value < 2**63:
        return value


def _model(value):
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,100}", value):
        return value


def _timestamp(value):
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT[0-9:.+-]{8,25}Z?", value):
        return value


def _antigravity(records):
    previous = None
    for row in records:
        if row.get("type") == "CHECKPOINT":
            break
        if (row.get("source"), row.get("type"), row.get("status")) != (
            "MODEL",
            "PLANNER_RESPONSE",
            "DONE",
        ):
            continue
        step = _number(row.get("step_index"))
        if step is None or (previous is not None and step > previous):
            break
        if previous == step:
            continue
        previous = step
        x = _number(row.get("input_tokens"))
        h = _number(row.get("cache_read_tokens"))
        y = _number(row.get("output_tokens"))
        if None in (x, h, y):
            break
        yield Observation(
            x,
            h,
            y,
            None,
            None,
            x + h + y,
            None,
            _model(row.get("model")),
            _timestamp(row.get("created_at")),
        )


def _codex_usage(info, timestamp):
    usage = info.get("last_token_usage")
    if not isinstance(usage, dict):
        return None
    total = _number(usage.get("total_tokens"))
    prompt = _number(usage.get("input_tokens"))
    cached = _number(usage.get("cached_input_tokens"))
    output = _number(usage.get("output_tokens"))
    reasoning = _number(usage.get("reasoning_output_tokens"))
    writes = _number(usage.get("cache_write_input_tokens"))
    window = _number(info.get("model_context_window")) or None
    if prompt is None or output is None or (total is not None and prompt + output != total):
        # Compaction can replace the last count with just an occupancy estimate.
        if total:
            return Observation(None, None, None, None, None, total, window, None, timestamp)
        return None
    if cached is not None and cached > prompt:
        cached = None
    if reasoning is not None and reasoning > output:
        reasoning = None
    return Observation(
        prompt - cached if cached is not None else None,
        cached,
        output,
        reasoning,
        writes,
        prompt + output,
        window,
        None,
        timestamp,
    )


def _codex(records, sample_size):
    # In reverse order a turn_context labels all requests since the last one.
    pending = []
    previous = None
    active = None
    declared = False
    held = None
    for row in records:
        kind = row.get("type")
        payload = row.get("payload")
        if kind in ("compacted", "session_meta"):
            break
        if not isinstance(payload, dict):
            continue
        if kind == "turn_context":
            model = _model(payload.get("model"))
            if declared and active != model:
                break
            active, declared = model, True
            # A turn can start with a rate-only duplicate from another
            # model. Confirm its oldest count against the preceding turn.
            if pending:
                held = replace(pending.pop(), model=model)
            for item in pending:
                yield replace(item, model=model)
            pending.clear()
            continue
        if kind != "event_msg":
            continue
        if payload.get("type") == "context_compacted":
            break
        info = payload.get("info")
        if payload.get("type") != "token_count" or not isinstance(info, dict):
            continue
        cumulative = info.get("total_token_usage")
        counter = _number(cumulative.get("total_tokens")) if isinstance(cumulative, dict) else None
        if held is not None:
            if counter != previous:
                yield held
            held = None
        elif counter is not None and counter == previous:
            continue
        if counter is not None and previous is not None and counter > previous:
            break
        previous = counter
        item = _codex_usage(info, _timestamp(row.get("timestamp")))
        if item is None:
            break
        if len(pending) <= sample_size:
            pending.append(item)
        if counter is None or item.output is None:
            break
    if held is not None:
        yield held
    # A boundary can truncate a turn before its declaration is reached.
    # Never attach an unlabelled fragment to a known model.
    if not declared:
        yield from pending


def read_usage(provider, path, sample_size):
    """Return the latest uninterrupted sample, newest first."""
    records = reverse_records(path)
    observations = _codex(records, sample_size) if provider == "codex" else _antigravity(records)
    result = []
    try:
        for item in observations:
            if result and item.model != result[0].model:
                break
            result.append(item)
            if len(result) >= sample_size:
                break
    finally:
        records.close()
    return result
