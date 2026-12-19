"""Grouped transition validation and paired counterfactual scenarios."""

from collections import defaultdict
from math import ceil, isclose
from statistics import median

from .analysis import cost, distribution
from .forecasts import scores
from .observations import HORIZONS


def hit(tokens):
    return tokens[1] / sum(tokens[:2])


def describe(events, prices):
    fields = defaultdict(list)
    for e in events:
        first = e["rows"][0]
        for name, value in zip(("uncached", "cached", "output"), first):
            fields[name].append(value)
        prompt = sum(first[:2])
        fields["prompt"].append(prompt)
        fields["has_reads"].append(int(first[1] > 0))
        if "before" in e:
            fields["prompt_minus_after"].append(prompt - e["after"])
            fields["summary_input"].append(e["summary"][0] if e["summary"] else None)
            fields["summary_cached"].append(e["summary"][1] if e["summary"] else None)
            fields["summary_output"].append(e["summary"][2] if e["summary"] else None)
            fields["summary"].append(cost(e["summary"], prices) if e["summary"] else None)
            fields["after"].append(e["after"])
            fields["pre_hit"].append(e["pre"]["hit"])
        for i, row in enumerate(e["rows"], 1):
            fields[f"hit{i}"].append(hit(row))
            fields[f"cost{i}"].append(cost(row, prices))
            fields[f"cached{i}"].append(row[1])
            fields[f"uncached{i}"].append(row[0])
    return {name: distribution(values) for name, values in fields.items()}


def validation(events, prices):
    """Predict ordinary requests separately from the optional marker."""
    results = defaultdict(list)
    for e in events:
        key = e["key"]
        peers = [p for p in events if p["key"] != key and p["model"] == e["model"]]

        def enough(training):
            return len({p["key"] for p in training}) >= 3

        summaries = [p for p in peers if p.get("summary")]
        if e.get("summary") and enough(summaries):
            prediction = cost(map(median, zip(*(p["summary"] for p in summaries))), prices)
            results["summary"].append((key, prediction, cost(e["summary"], prices)))
        for n in HORIZONS:
            train = [p for p in peers if len(p["rows"]) >= n]
            if len(e["rows"]) < n or not enough(train):
                continue
            actual = sum(cost(row, prices) for row in e["rows"][:n])
            estimates = defaultdict(float)
            steady = median([hit(row) for p in train for row in p["rows"][1:n]]) if n > 1 else 0
            for i in range(n):
                rows = [p["rows"][i] for p in train]
                prompt = median(sum(row[:2]) for row in rows)
                output = median(row[2] for row in rows)
                reuse = median(map(hit, rows))
                for method, q in (
                    ("cold", 0 if not i else steady),
                    ("partial", reuse if not i else steady),
                    ("curve", reuse),
                ):
                    estimates[method] += prompt * (1 - q * (1 - prices[1])) + prices[2] * output
                estimates["direct"] += cost(map(median, zip(*rows)), prices)
            for method, value in estimates.items():
                results[f"{method}{n}"].append((key, value, actual))
        if enough(peers):
            first = e["rows"][0]
            for j, name in enumerate(("uncached", "cached", "output")):
                results[name].append((key, median(p["rows"][0][j] for p in peers), first[j]))
            prompt = sum(first[:2])
            q = median(hit(p["rows"][0]) for p in peers)
            results["cold_reads"].append((key, 0, first[1]))
            results["partial_reads"].append((key, q * prompt, first[1]))
    return {name: scores(rows) for name, rows in results.items()}


def compare(events, prices):
    groups = defaultdict(list)
    for event in events:
        groups[event["model"]].append(event)
    return dict(
        sessions=len({e["key"] for e in events}),
        all=describe(events, prices),
        models={k: describe(v, prices) for k, v in groups.items()},
        errors=validation(events, prices),
    )


def decision(length, retained, r, q, alpha, extra, k):
    p = 1 - r * (1 - alpha)
    overhead = extra + retained * (r - q) * (1 - alpha)
    saving = p * (length - retained)
    net = k * saving - overhead
    # Price arithmetic can put an exact tie a few ulps above an integer horizon.
    if isclose(k * saving, overhead, rel_tol=1e-12):
        net = 0
    threshold = None
    if saving > 0:
        ratio = overhead / saving
        nearest = round(ratio)
        threshold = max(0, nearest if isclose(ratio, nearest, rel_tol=1e-12) else ceil(ratio))
    return threshold, (net > 0) - (net < 0)


def classify(signs):
    if signs and all(s > 0 for s in signs):
        return "ROBUST_COMPACT"
    if signs and all(s < 0 for s in signs):
        return "ROBUST_CONTINUE"
    return "UNCERTAIN"


def sensitivity(events, prices):
    paired = [e for e in events if e.get("occupancy") and e["summary"] and e["r"] is not None]
    if len({e["key"] for e in paired}) < 4:
        return {"eligible": len(paired)}

    def scenario(
        e, k, a=prices[1], b=prices[2], scale=1, restore=1, dr=0, summary=1, recovery=0, proxy="hit"
    ):
        first = e["rows"][0]
        retained = e["after"] * restore
        q = {"hit": hit(first), "cold": 0, "upper": min(1, first[1] / retained)}[proxy]
        extra = summary * cost(e["summary"], (1, a, b)) + recovery
        return decision(e["before"] * scale, retained, max(0, min(1, e["r"] + dr)), q, a, extra, k)

    variants = {
        "base": {},
        "cold": dict(proxy="cold"),
        "upper": dict(proxy="upper"),
        "extra10k": dict(recovery=10000),
        "reuse_down": dict(dr=-0.05),
        "reuse_up": dict(dr=0.05),
    }
    for field in ("scale", "restore", "summary"):
        for factor in (0.8, 1.2):
            variants[field + str(factor)] = {field: factor}
    variants.update(
        {f"{a}/{b}": dict(a=a, b=b) for a in (0, 0.05, 0.1, 0.25, 0.5, 1) for b in (1, 4, 8)}
    )
    result: dict = {
        "eligible": len(paired),
        "sessions": len({e["key"] for e in paired}),
        "negative": sum(hit(e["rows"][0]) > e["r"] for e in paired),
    }
    for name, options in variants.items():
        thresholds = [scenario(e, 1, **options)[0] for e in paired]
        result[name] = dict(
            threshold=distribution(thresholds),
            changed=sum(t != scenario(e, 1)[0] for e, t in zip(paired, thresholds)),
        )
    for k in (1, 2, 4, 8, 16):
        signs = [[scenario(e, k, **options)[1] for options in variants.values()] for e in paired]
        for i, name in enumerate(variants):
            result[name][str(k)] = dict(
                compact=sum(row[i] > 0 for row in signs),
                ties=sum(row[i] == 0 for row in signs),
                changed=sum(row[i] != row[0] for row in signs),
            )
        result[str(k)] = {
            label: sum(classify(row) == label for row in signs)
            for label in ("ROBUST_COMPACT", "ROBUST_CONTINUE", "UNCERTAIN")
        }
    return result
