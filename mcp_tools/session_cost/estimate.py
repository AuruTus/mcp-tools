"""Compare equal future workloads in equivalent uncached input tokens."""

from fractions import Fraction
from math import ceil
from statistics import median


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


def estimate(records, options, alpha, beta):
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
    reuse = median(Fraction(min(samples[i].cached, old), old) for i, old in pairs)
    fresh = median(max(0, prompts[i] - old) for i, old in pairs)
    growth = median(samples[i].context - old for i, old in pairs)
    price = 1 - reuse * (1 - alpha)
    result.update(
        status="ok",
        prefix_reuse=round(float(reuse), 4),
        median_new_input_tokens=fresh,
        median_context_growth=growth,
        estimated_next_cost=rounded(length * price + fresh + beta * output),
    )
    horizon = options.get("remaining_requests")
    if horizon is not None:
        result["remaining_requests"] = horizon
    best, best_net = "CONTINUE", 0
    conditional = False
    for action in ("compact", "handoff"):
        retained = options.get(action + "_tokens")
        extra = options.get(action + "_extra_cost")
        # Illustrate both actions on equal terms when no checkpoint estimate is supplied.
        scenario = retained is None
        comparison, net = transition(
            length, length // 4 if scenario else retained, extra, price, horizon
        )
        if scenario:
            comparison["hypothetical_size"] = True
        result[action] = comparison
        if horizon is None and comparison["break_even_requests"] is not None:
            best = "CONTINUE_BELOW_BREAK_EVEN"
        if scenario or extra is None:
            conditional = True
        if net is not None and net > best_net:
            best, best_net = action.upper(), net
        elif net is not None and net == best_net and net > 0:
            best = "COMPACT_OR_HANDOFF"

    if conditional:
        result["conditional"] = (
            "Unspecified sizes assume 25% retained. "
            "Null extra costs give optimistic thresholds and savings."
        )
        if horizon is not None and best != "CONTINUE":
            best = "CONDITIONAL_" + best
    result["recommendation"] = best
    if current.window and length + fresh + output >= current.window:
        result["context_warning"] = "Next request may exceed window."
    return result
