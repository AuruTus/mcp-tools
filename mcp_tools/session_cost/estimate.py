"""Compare equal future workloads in equivalent uncached input tokens."""

from fractions import Fraction
from math import ceil
from statistics import mean, median

from .analysis import cost, predict


def rounded(value):
    return round(float(value), 2)


def transition(length, retained, extra, prefix_price, horizon):
    """A cold first request pays only the premium over normal prefix pricing."""
    saving = (length - retained) * prefix_price
    cold = retained * (1 - prefix_price)
    overhead = cold + (extra or 0)
    result = {
        "retained_tokens": retained,
        "cold_premium": rounded(cold),
        "extra_cost": extra,
        "saving_per_request": rounded(saving),
        "break_even_requests": ceil(overhead / saving) if saving > 0 else None,
    }
    net = None
    if horizon is not None:
        net = horizon * saving - overhead
        result["net_savings"] = rounded(net)
    return result, net


def scenario(action, options, groups, model, length, alpha, beta):
    """Select sizes and costs independently. Never extrapolate a historical fit."""
    size = options.get(action + "_tokens")
    extra = options.get(action + "_extra_cost")
    source: dict = {"size_source": "explicit" if size is not None else "hypothetical"}
    for level, group in (("model", groups.get(model, {})), ("provider", groups.get("all", {}))):
        fit = group.get("compact")
        if action == "compact" and fit and fit["low"] <= length <= fit["high"]:
            if size is None:
                size = predict(fit["params"], length)
                source.update(size_source="empirical_" + level, n=fit["n"], mae=round(fit["mae"]))
            if extra is None and group.get("summary"):
                components = group["summary"]
                extra = round(cost([v[2] for v in components], (1, float(alpha), float(beta))))
                source.update(
                    extra_source="empirical_summary_only_" + level, summary_n=components[0][0]
                )
        if action == "handoff" and size is None:
            if group.get("ready"):
                n, lo, mid, hi = group["ready"]
                size = round(mid)
                source.update(size_source="empirical_ready_" + level, n=n, iqr=[lo, hi])
            elif group.get("baseline") and "startup_reference" not in source:
                n, lo, mid, hi = group["baseline"]
                source["startup_reference"] = dict(
                    level=level, n=n, median=round(mid), iqr=[lo, hi]
                )
    if size is None:
        source["hypothetical_size"] = True
        if "startup_reference" in source:
            size = source["startup_reference"]["median"]
            source["size_source"] = "hypothetical_startup_only"
        else:
            size = length // 4
            source["size_source"] = "hypothetical_25pct"
    if extra is None:
        source["extra_source"] = "unknown"
    return size, extra, source


def estimate(records, options, alpha, beta, groups=None):
    """Use newest-first observations from one model and context segment."""
    result = {"status": "insufficient_data", "sample_size": 0}
    if not records:
        return result
    current = records[0]
    length = current.context
    result.update(
        model=current.model,
        timestamp=current.timestamp,
        context_tokens=length,
        context_window=current.window,
    )
    if current.window:
        result.update(
            context_utilization=round(length / current.window, 4),
            headroom_tokens=max(0, current.window - length),
        )

    # Never bridge a missing observation when measuring prefix reuse or growth.
    samples = []
    for record in records:
        if None in (record.uncached, record.cached, record.output):
            break
        samples.append(record)
    if not samples:
        return result

    alpha, beta = Fraction(str(alpha)), Fraction(str(beta))
    prompts = [s.uncached + s.cached for s in samples]
    hits = sum(s.cached for s in samples)
    ratio = Fraction(hits, sum(prompts)) if sum(prompts) else None
    costs = [s.uncached + alpha * s.cached + beta * s.output for s in samples]
    output = median(s.output for s in samples)
    result.update(
        sample_size=len(samples),
        cost_unit="equivalent_input_tokens",
        alpha=float(alpha),
        beta=float(beta),
        cache_hit_ratio=None if ratio is None else round(float(ratio), 4),
        median_output_tokens=output,
        median_request_cost=rounded(median(costs)),
        confidence="low" if len(samples) < 5 or not current.model else "medium",
    )
    pairs = [(i, previous.context) for i, previous in enumerate(samples[1:]) if previous.context]
    if not pairs or not length:
        return result

    # A cache hit on newly supplied material cannot increase historical reuse above 1.
    reuse_samples = [Fraction(min(samples[i].cached, old), old) for i, old in pairs]
    reuse = median(reuse_samples)
    average = mean(reuse_samples)
    fresh = median(max(0, prompts[i] - old) for i, old in pairs)
    growth = median(samples[i].context - old for i, old in pairs)
    price = 1 - reuse * (1 - alpha)
    result.update(
        status="ok",
        prefix_reuse=round(float(reuse), 4),
        mean_prefix_reuse=round(float(average), 4),
        mean_request_cost=rounded(mean(costs)),
        mean_reuse_next_cost=rounded(length * (1 - average * (1 - alpha)) + fresh + beta * output),
        median_new_input_tokens=fresh,
        median_context_growth=growth,
        estimated_next_cost=rounded(length * price + fresh + beta * output),
    )
    horizon = options.get("remaining_requests")
    if horizon is not None:
        result["remaining_requests"] = horizon
    best, best_net = "CONTINUE", 0
    conditional = False
    priced_extra = False
    for action in ("compact", "handoff"):
        retained, extra, provenance = scenario(
            action, options, groups or {}, current.model, length, alpha, beta
        )
        priced_extra = priced_extra or extra is not None
        comparison, net = transition(length, retained, extra, price, horizon)
        comparison.update(provenance)
        uncertain = bool(provenance.get("hypothetical_size") or provenance.get("extra_source"))
        if action == "handoff" and extra is None:
            comparison["break_even_plus_1_3_requests"] = [
                transition(length, retained, median(costs) * k, price, None)[0][
                    "break_even_requests"
                ]
                for k in (1, 3)
            ]
        result[action] = comparison
        if horizon is None and comparison["break_even_requests"] is not None:
            best = "CONTINUE_BELOW_BREAK_EVEN"
        if uncertain:
            conditional = True
        if net is not None and net > best_net:
            best, best_net = action.upper(), net
        elif net is not None and net == best_net and net > 0:
            best = "COMPACT_OR_HANDOFF"

    if conditional:
        result["conditional"] = "Cold first prefix assumed. Unknown extra work excluded."
        if horizon is not None and best != "CONTINUE":
            if priced_extra:
                best = "COMPARE_SCENARIOS"
            else:
                best = "CONDITIONAL_" + best
    result["recommendation"] = best
    if current.window and length + fresh + output >= current.window:
        result["context_warning"] = "Next request may exceed window."
    return result
