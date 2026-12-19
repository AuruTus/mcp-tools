"""Walk-forward forecasts within a single uninterrupted model segment."""

from array import array
from collections import Counter, defaultdict
from math import sqrt
from statistics import fmean, median

from .analysis import cost

WINDOWS = (4, 8, 16, 32, 64)
SMOOTHING = (0.1, 0.3, 0.6)
TARGETS = ("uncached", "cached", "output", "cost", "reuse", "growth")


def metrics(rows, equal=False):
    """Rows contain session key, prediction and observation."""
    counts = Counter(k for k, _, _ in rows)
    if not counts:
        return {"n": 0}
    errors = []
    predicted = observed = absolute = squared = denominator = 0.0
    total = len(counts) if equal else len(rows)
    for k, a, b in rows:
        w = 1 / counts[k] if equal else 1
        predicted += w * a
        observed += w * b
        denominator += w * abs(b)
        absolute += w * abs(a - b)
        squared += w * (a - b) ** 2
        errors.append((abs(a - b), w))
    errors.sort()
    result = dict(
        n=len(rows),
        sessions=len(counts),
        predicted=predicted,
        observed=observed,
        mae=absolute / total,
        rmse=sqrt(squared / total),
        signed=(predicted - observed) / total,
        bias=(predicted - observed) / observed if observed else None,
        wape=absolute / denominator if denominator else None,
    )
    cumulative = 0
    for error, w in errors:
        cumulative += w
        for p in (50, 90, 95):
            if cumulative + 1e-9 >= total * p / 100:
                result.setdefault("p" + str(p), error)
    return result


def scores(rows):
    return dict(request=metrics(rows), session=metrics(rows, True))


def targets(tokens, previous, prices):
    x, h, y = tokens
    base = (*tokens, cost(tokens, prices))
    if not previous:
        return base
    return (*base, min(1, h / previous), sum(tokens) - previous, max(0, x + h - previous))


def update(old, new, a):
    return tuple(a * v + (1 - a) * old[i] if i < len(old) else v for i, v in enumerate(new))


def forecast(history, emas, length, prices):
    result = {"last": history[-1]}
    result.update({f"ema{a}": v for a, v in emas.items()})
    for size in WINDOWS:
        window = history[-size:]
        columns = list(zip(*window))
        pairs = list(zip(*window[1:]))
        for name, fn in (("mean", fmean), ("median", median)):
            base = tuple(fn(c) for c in columns[:4])
            result[f"{name}{size}"] = base
            if not pairs:
                continue
            r, g, u = map(fn, pairs[4:])
            result[f"{name}{size}"] = (*base, r, g)
            y = base[2]

            def structural(reuse):
                h = length * reuse
                x = length - h + u
                return (x, h, y, cost((x, h, y), prices), reuse, u + y)

            result[f"struct_{name}{size}"] = structural(r)
            if name == "median":
                positive = [v for v in pairs[4] if v]
                adjusted = median(positive) * len(positive) / len(pairs[4]) if positive else 0
                result[f"miss{size}"] = structural(adjusted)
    return result


def replay(segment, prices):
    history = []
    emas = {a: () for a in SMOOTHING}
    length = 0
    for tokens in segment:
        if history:
            predictions = forecast(history, emas, length, prices)
            yield len(history), length, predictions, targets(tokens, length, prices)
        row = targets(tokens, length, prices)
        history.append(row)
        length = sum(tokens)
        emas = {a: update(v, row, a) for a, v in emas.items()}


def evaluate(segments, prices):
    costs = defaultdict(list)
    details = defaultdict(lambda: array("d"))
    observations = defaultdict(list)
    for key, model, segment, fresh in segments:
        split = "test" if int(key[:8], 16) % 3 == 0 else "validation"
        for n, length, predictions, actual in replay(segment, prices):
            if n >= 2:
                observations[split].append((key, actual))
            for method, values in predictions.items():
                for cohort in ["available", "common"] if n >= 64 else ["available"]:
                    costs[split, cohort, method].append((key, values[3], actual[3]))
                if n >= 2:
                    details[split, method].extend(values[: len(TARGETS)])
            if n < 2:
                continue
            reuse, growth, new = actual[4:]
            labels = [
                "model=" + model,
                "<32k" if length < 32000 else "32-128k" if length < 128000 else "128k+",
                "miss" if not reuse else "partial" if reuse < 0.95 else "high",
                "startup" if fresh and n < 8 else "later",
                "shrink" if growth < actual[2] else "burst" if new >= 4096 else "ordinary",
            ]
            for method in ("struct_median16", "struct_mean16", "miss16"):
                for label in labels:
                    costs[split, "strata", method + "/" + label].append(
                        (key, predictions[method][3], actual[3])
                    )
    report = {}
    for (split, cohort, name), rows in costs.items():
        report.setdefault(split, {}).setdefault(cohort, {})[name] = scores(rows)
    for (split, name), values in details.items():
        components = report[split].setdefault("components", {}).setdefault(name, {})
        for i, target in enumerate(TARGETS):
            components[target] = scores(
                [
                    (key, prediction, actual[i])
                    for (key, actual), prediction in zip(
                        observations[split], values[i :: len(TARGETS)]
                    )
                ]
            )
    return report
