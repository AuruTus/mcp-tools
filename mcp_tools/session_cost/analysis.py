"""Summarize bounded per-session contributions. No transcript access here."""

import math
from collections import Counter, defaultdict
from statistics import mean, median, stdev

from .observations import HORIZONS
from .storage import session_key

DEFAULT_PRICES = (1, 0.1, 4)
PERCENTILES = (10, 25, 50, 75, 90, 95)


def cost(tokens, prices=DEFAULT_PRICES):
    return sum(t * p for t, p in zip(tokens, prices))


def distribution(values):
    """Exact linear order statistics on retained samples, sample standard deviation."""
    data = sorted(v for v in values if v is not None)
    n = len(data)
    result: dict = dict(n=n, missing=len(values) - n)
    if not n:
        return result

    def quantile(p):
        i, t = divmod((n - 1) * p, 100)
        return data[i] + (data[min(i + 1, n - 1)] - data[i]) * t / 100

    lo, hi = quantile(25), quantile(75)
    margin = 1.5 * (hi - lo)
    result.update(
        mean=mean(data),
        sd=stdev(data) if n > 1 else None,
        min=data[0],
        max=data[-1],
        outliers=sum(x < lo - margin or x > hi + margin for x in data),
    )
    result.update({f"p{p}": quantile(p) for p in PERCENTILES})
    return result


def fit(rows):
    xs = [r["before"] for r in rows]
    ys = [r["after"] for r in rows]
    ratio = median(y / x for x, y in zip(xs, ys))
    xm, ym = mean(xs), mean(ys)
    variance = sum((x - xm) ** 2 for x in xs)
    slope = sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / variance if variance else 0
    models = {
        "quarter": [0.25, 0, None],
        "fixed": [0, median(ys), None],
        "ratio": [ratio, 0, None],
        "affine": [slope, ym - slope * xm, None],
    }
    if len(xs) >= 20 and len(set(xs)) >= 5:
        caps = sorted(ys)[len(ys) // 2 :: max(1, len(ys) // 10)] + [max(ys)]
        ratios = sorted(y / x for x, y in zip(xs, ys))[:: max(1, len(xs) // 16)]
        _, a, b = min(
            (sum(abs(min(a * x, b) - y) for x, y in zip(xs, ys)), a, b)
            for a in ratios
            for b in caps
        )
        models["capped"] = [a, 0, b]
    return models


def predict(params, length):
    a, b, cap = params
    return max(0, round(min(a * length + b, cap if cap is not None else math.inf)))


def compare(rows):
    """Deterministic folds by session hash. All comparisons use the same held-out rows."""
    sessions = sorted({r["group"] for r in rows})
    scores = {}
    result: dict = dict(sessions=len(sessions), n=len(rows), scores=scores)
    if len(rows) < 8 or len(sessions) < 4:
        return result
    folds = min(5, len(sessions))
    errors = defaultdict(list)
    for i in range(folds):
        held = set(sessions[i::folds])
        fitted = fit([r for r in rows if r["group"] not in held])
        for r in rows:
            if r["group"] in held:
                for name, params in fitted.items():
                    error = abs(predict(params, r["before"]) - r["after"])
                    errors[name].append((error, error / r["after"]))
    for name, pairs in errors.items():
        if len(pairs) == len(rows):
            absolute, relative = zip(*pairs)
            scores[name] = dict(mae=mean(absolute), medae=median(absolute), mape=mean(relative))
    best = min(scores[x]["mae"] for x in ("fixed", "ratio"))
    chosen = next(k for k in ("fixed", "ratio") if scores[k]["mae"] <= best * 1.05)
    for k in ("affine", "capped"):
        if k in scores and scores[k]["mae"] < 0.9 * scores[chosen]["mae"]:
            chosen = k
    fitted = fit(rows)
    result.update(candidate=chosen, parameters=fitted[chosen], fitted=fitted)
    return result


def compactions(rows):
    def recovery(r, threshold):
        return next(
            (j for j, h in enumerate(r["reuse"], 1) if h >= threshold * r["pre"]["hit"]), None
        )

    fields = {
        "before": lambda r: r["before"],
        "after": lambda r: r["after"],
        "ratio": lambda r: r["after"] / r["before"],
        "window": lambda r: r["pre"]["window"],
        "preceding": lambda r: r["preceding"],
        "prompt": lambda r: r["prompt"],
        "occupancy": lambda r: r.get("occupancy"),
        "pre_hit": lambda r: r["pre"]["hit"],
        "post_hit": lambda r: r["reuse"][0],
        "summary_cost": lambda r: cost(r["summary"]) if r["summary"] else None,
        "cold_proxy": lambda r: max(0, r["pre"]["hit"] - r["reuse"][0]) * r["prompt"] * 0.9,
    }
    result = {k: distribution([fn(r) for r in rows]) for k, fn in fields.items()}
    for j, name in enumerate(("uncached", "cached", "output")):
        result[name] = distribution([r["post"][j] for r in rows])
        result["summary_" + name] = distribution(
            [r["summary"][j] if r["summary"] else None for r in rows]
        )
    for threshold in (80, 90, 95, 100):
        result[f"recover{threshold}"] = distribution([recovery(r, threshold / 100) for r in rows])
    for i in range(8):
        result[f"hit{i + 1}"] = distribution(
            [r["reuse"][i] if i < len(r["reuse"]) else None for r in rows]
        )
    result["comparison"] = compare(rows)
    result["partial_recovery"] = sum(len(r["reuse"]) < 8 and recovery(r, 0.9) is None for r in rows)
    return result


def startup(starts):
    first = [s["start"]["1"] for s in starts]
    result = {
        "prompt": distribution([x + h for x, h, y in first]),
        "context": distribution([sum(v) for v in first]),
        "with_cache": sum(h > 0 for x, h, y in first),
    }
    for j, name in enumerate(("uncached", "cached", "output")):
        result[name] = distribution([v[j] for v in first])
    for n in HORIZONS:
        vectors = [s["start"].get(str(n)) for s in starts]
        result[f"cost{n}"] = distribution([cost(v) if v else None for v in vectors])
        result[f"tokens{n}"] = distribution([sum(v) if v else None for v in vectors])
    for j in range(8):
        result[f"hit{j + 1}"] = distribution(
            [s["early_hits"][j] if j < len(s["early_hits"]) else None for s in starts]
        )
    return result


def lengths(roots):
    turns = []
    for s in roots:
        for k, n in s["turns"].items():
            turns.extend([int(k)] * n)
        if "turn" in s:
            turns.append(min(s["turn"], 1000))
    result = dict(
        requests=distribution([s["valid"] for s in roots]),
        requests_per_turn=distribution(turns),
        turns=distribution([s["counts"].get("turns", 0) for s in roots]),
    )
    for key in ("reuse", "reuse_nonzero", "growth_early", "growth_late"):
        moments = [s["moments"][key] for s in roots if key in s["moments"]]
        n = sum(v[0] for v in moments)
        if n:
            avg = sum(k * m for k, m, _ in moments) / n
            m2 = sum(m2 + k * (m - avg) ** 2 for k, m, m2 in moments)
            result[key] = dict(
                n=n,
                mean=avg,
                sd=math.sqrt(m2 / (n - 1)) if n > 1 else None,
                session_means=distribution([m for k, m, _ in moments]),
            )
    return result


def handoff_report(provider, ledger):
    """Report gross components only on the side where they were observed."""
    groups = defaultdict(list)
    for event in ledger.values():
        if event["status"] != "ready":
            continue
        source, target = event["create"], event["ready"]
        if provider not in (source["provider"], target["provider"]):
            continue
        groups[(source["provider"], target["provider"])].append(event)
    report = {}
    for (source, target), events in groups.items():
        row = {"completed": len(events)}
        if provider == target:
            row["context"] = distribution([e["ready"]["context"] for e in events])
        for side, key in [(source, "preparation_gross"), (target, "recovery_gross")]:
            if side == provider:
                row[key] = {
                    name: distribution([e[key][i] if e.get(key) else None for e in events])
                    for i, name in enumerate(("uncached", "cached", "output"))
                }
        report[source + "->" + target] = row
    return report


def summarize(provider, entries, ledger):
    states = {k: v["state"] for k, v in sorted(entries.items())}
    inventory = Counter(records=0, valid=0, included=0)
    kinds = Counter()
    roots = []
    starts = []
    transitions = []
    versions = defaultdict(Counter)
    handoffs = defaultdict(list)
    targets = set()
    for event in ledger.values():
        target = event.get("accept")
        if target and target["provider"] == provider:
            targets.add(session_key(provider, target["session_id"]))
            ready = event.get("ready")
            if (
                ready
                and ready.get("kind") == event["create"].get("kind") == "root"
                and ready.get("context")
                and ready.get("model")
                and event["create"]["provider"] == provider
                and event["create"]["model"] == ready["model"]
                and event.get("recovery_gross") is not None
            ):
                handoffs[ready["model"]].append(ready["context"])
    for key, s in states.items():
        c = s["counts"]
        inventory.update(c)
        inventory["valid"] += s["valid"]
        inventory["pending"] += int(bool(s["pending"]))
        kind = s["kind"]
        if s.get("copied"):
            inventory["copied"] += 1
            if kind == "root":
                kind = "copied"
        kinds[kind] += 1
        v = versions[s["version"]]
        v["files"] += 1
        for name in (
            "records",
            "duplicates",
            "changes",
            "compacted",
            "inconsistent_delta",
            "component_mismatch",
            "reasoning_flag",
            "write_field",
            "no_info",
        ):
            v[name] += c.get(name, 0)
        if kind != "root":
            continue
        roots.append(s)
        for reason, number in c.items():
            if reason.startswith("excluded_") or reason == "duplicate_markers":
                inventory["root_" + reason] += number
        inventory["included"] += s["valid"]
        inventory["root_markers"] += c.get("markers", 0)
        inventory["root_misses"] += c.get("misses", 0)
        inventory["root_pending"] += int(bool(s["pending"]))
        if key in targets:
            inventory["handoff_targets"] += 1
        elif s["start"] and not s.get("uncertain_start"):
            starts.append(s)
        transitions.extend(dict(t, group=key) for t in s["transitions"])
    projects = Counter(s["project"] for s in starts if "project" in s)
    reuse = {
        label: distribution(
            [
                s["early_hits"][0]
                for s in starts
                if "project" in s and (projects[s["project"]] > 1) == repeated
            ]
        )
        for label, repeated in (("shared", True), ("single", False))
    }
    models = sorted(
        {s["first_model"] for s in starts} | {r["model"] for r in transitions} | set(handoffs)
    )
    groups = {}
    handoffs["all"] = [length for values in handoffs.values() for length in values]
    for name in ["all"] + models:
        selected = [s for s in starts if name == "all" or s["first_model"] == name]
        rows = [r for r in transitions if name == "all" or name == r["model"]]
        groups[name] = dict(
            startup=startup(selected), compact=compactions(rows), ready=distribution(handoffs[name])
        )
    inventory["excluded_records"] = inventory["records"] - inventory["included"]
    return dict(
        handoff_measurements=handoff_report(provider, ledger),
        handoffs=dict(
            Counter(e["status"] for e in ledger.values() if e["create"]["provider"] == provider)
        ),
        files=len(states),
        inventory=dict(inventory),
        kinds=dict(kinds),
        versions=dict(versions),
        lengths=lengths(roots),
        projects=reuse,
        groups=groups,
    )


def interval(stat):
    return [stat["n"], stat["p25"], stat["p50"], stat["p75"]]


def parameters(report):
    """Small read-only export. Require support and improvement over the old scenario."""
    params = {}
    for name, g in report["groups"].items():
        group = {}
        for key, stat in (("baseline", g["startup"]["prompt"]), ("ready", g["ready"])):
            if stat["n"] >= 20 and (key != "ready" or name != "all"):
                group[key] = interval(stat)
        comp = g["compact"]
        cv = comp["comparison"]
        if cv["n"] >= 20 and cv["sessions"] >= 6 and comp["occupancy"]["n"] == cv["n"]:
            winner = cv["candidate"]
            score = cv["scores"][winner]
            if score["mae"] < 0.9 * cv["scores"]["quarter"]["mae"]:
                group["compact"] = dict(
                    n=cv["n"],
                    sessions=cv["sessions"],
                    mae=score["mae"],
                    fit=winner,
                    params=cv["parameters"],
                    low=comp["before"]["min"],
                    high=comp["before"]["max"],
                )
            if comp["summary_cost"]["n"] >= 20 and "compact" in group:
                group["summary"] = [
                    interval(comp["summary_" + k]) for k in ("uncached", "cached", "output")
                ]
        if group:
            params[name] = group
    return params
