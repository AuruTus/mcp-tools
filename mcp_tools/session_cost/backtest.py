"""Offline replay. Only aggregate numerical reports leave the process."""

from statistics import median

from .forecasts import evaluate
from .handoff import ledger
from .storage import data_root, histories, load, scan, session_key, signature
from .transitions import compare, sensitivity


def root(state):
    return state["kind"] == "root" and not state.get("copied")


def collect(provider):
    try:
        index = load(data_root() / provider / "index.json")
    except (OSError, ValueError, RecursionError):
        index = {}
    targets = {
        e["accept"]["session_id"]
        for e in ledger().values()
        if e.get("accept", {}).get("provider") == provider
    }
    files = histories(provider)
    segments = []
    starts = []
    events = []
    roots = requests = 0
    for uid, path in sorted(files.items()):
        key = session_key(provider, uid)
        old = index.get(key)
        if old and not root(old["state"]) and signature(path.stat()) == old["signature"]:
            continue
        blocks = []
        boundaries = []

        def receive(s):
            last = s["last"]
            if s["streak"] == 1 or blocks[-1][:2] != (s["model"], last["window"]):
                blocks.append((s["model"], last["window"], []))
            rows = blocks[-1][2]
            if len(s["transitions"]) > len(boundaries):
                prior = blocks[-2][2][-16:]
                reuse = [min(1, b[1] / sum(a)) for a, b in zip(prior, prior[1:])]
                boundaries.append((rows, median(reuse) if reuse else None))
            rows.append(last["tokens"])

        entry, _ = scan(provider, uid, path, on_request=receive)
        state = entry["state"]
        if not root(state):
            continue
        roots += 1
        requests += state["valid"]
        fresh = bool(state["start"]) and not state.get("uncertain_start") and uid not in targets
        for i, (model, _, rows) in enumerate(blocks):
            if model:
                segments.append((key, model, rows, fresh and i == 0))
                if fresh and i == 0:
                    starts.append(dict(key=key, model=model, rows=rows[:8]))
        for event, (rows, r) in zip(state["transitions"], boundaries):
            events.append(dict(event, key=key, rows=rows[:8], r=r))
    return (
        dict(
            files=len(files),
            roots=roots,
            requests=requests,
            segments=len(segments),
            pairs=sum(len(rows) - 1 for _, _, rows, _ in segments),
        ),
        segments,
        starts,
        events,
    )


def run(provider, prices):
    inventory, segments, starts, events = collect(provider)
    return dict(
        inventory=inventory,
        prices=prices,
        startup=compare(starts, prices),
        compact=compare(events, prices),
        scenarios=sensitivity(events, prices),
        forecasts=evaluate(segments, prices),
    )
