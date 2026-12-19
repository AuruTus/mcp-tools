"""Read local CLI usage and compare session strategies on demand."""

import json
import os
from pathlib import Path

from ..stdio import dispatch, serve
from .discovery import PROVIDERS, DiscoveryError, discover, valid_id
from .estimate import estimate
from .history import read_usage

SERVER_INFO = {"name": "session-cost", "version": "1.0.0"}
DEFAULT_WEIGHTS = {"alpha": 0.1, "beta": 4}


def integer(description, minimum=0, maximum=10**12):
    return {"type": "integer", "minimum": minimum, "maximum": maximum, "description": description}


PROPERTIES = {
    "provider": {"type": "string", "enum": list(PROVIDERS), "default": "auto"},
    "session_id": {"type": "string", "description": "Thread or conversation UUID."},
    "sample_size": dict(integer("Recent observations.", 1, 128), default=16),
    "remaining_requests": integer("Future model requests.", 1),
    "compact_tokens": integer("Context retained after compaction."),
    "handoff_tokens": integer("Context restored after handoff."),
    "compact_extra_cost": integer("One-time equivalent input cost excluding retained prefix."),
    "handoff_extra_cost": integer("One-time equivalent input cost excluding restored prefix."),
    "alpha": {"type": "number", "minimum": 0, "maximum": 1, "description": "Cache read weight."},
    "beta": {"type": "number", "minimum": 0, "maximum": 1000, "description": "Output weight."},
}
TOOL = {
    "name": "estimate_session_cost",
    "description": "Compare continue, compact and handoff in equivalent input tokens using local session history. No actions taken.",
    "inputSchema": {"type": "object", "properties": PROPERTIES, "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def validate(args):
    for key, value in args.items():
        rule = PROPERTIES.get(key)
        if rule is None:
            raise ValueError
        if key == "provider":
            if value not in PROVIDERS:
                raise ValueError
        elif key == "session_id":
            if not valid_id(value):
                raise ValueError
        else:
            types = (int,) if rule["type"] == "integer" else (int, float)
            if type(value) not in types or not rule["minimum"] <= value <= rule["maximum"]:
                raise ValueError


def weights(provider, args):
    """Optionally read a small user-supplied file. Never write local state."""
    root = os.environ.get("MCP_TOOLS_DATA_DIR") or Path(__file__).resolve().parents[2] / "data"
    values = DEFAULT_WEIGHTS.copy()
    source = "illustrative"
    try:
        path = Path(root).expanduser() / provider / "weights.json"
        with path.open("rb") as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            raise ValueError
        config = json.loads(raw)
        if not isinstance(config, dict) or type(config.get("version")) is not int:
            raise ValueError
        if config.pop("version") != 1 or config.keys() != values.keys():
            raise ValueError
        validate(config)
        values.update(config)
        source = "file"
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError, RuntimeError):
        source = "illustrative (invalid or unreadable weights)"
    overrides = values.keys() & args.keys()
    if overrides:
        source = "arguments" if len(overrides) == 2 else source + " + arguments"
        values.update({key: args[key] for key in overrides})
    return values, source


def call(args, meta):
    validate(args)
    try:
        provider, uid, path, match = discover(
            args.get("provider", "auto"), args.get("session_id"), meta
        )
        records = read_usage(provider, path, args.get("sample_size", 16))
    except DiscoveryError as exc:
        return {"status": str(exc), "hint": "Supply provider and session_id."}
    except OSError:
        return {"status": "unavailable_session"}
    prices, source = weights(provider, args)
    result = estimate(records, args, **prices)
    result.update(
        provider=provider,
        session_id=uid,
        matched_by=match,
        granularity="planner_step" if provider == "antigravity" else "counter_change",
    )
    if provider == "antigravity" and records:
        result["usage_warning"] = "Reported output only. Thinking inclusion unknown."
    if "cost_unit" in result:
        result["weights"] = source
    return result


def handle(request):
    return dispatch(request, SERVER_INFO, TOOL, call)


def main():
    serve(handle)


if __name__ == "__main__":
    main()
