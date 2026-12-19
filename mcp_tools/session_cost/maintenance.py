"""Explicit history maintenance and handoff commands, separate from MCP."""

import argparse
import json
import sys
import time
from collections import Counter

from .analysis import parameters, summarize
from .discovery import PROVIDERS, DiscoveryError, history_root
from .handoff import ledger, record
from .storage import data_root, histories, load, locked, scan, session_key, write


def refresh(provider, rebuild=False):
    start = time.monotonic()
    directory = data_root() / provider
    with locked(directory):
        path = directory / "index.json"
        old = {}
        if not rebuild:
            try:
                old = load(path)
            except FileNotFoundError:
                pass
            except (ValueError, RecursionError):
                rebuild = True
        entries = {}
        counts = Counter(scanned=0, skipped=0, appended=0)
        for uid, source in sorted(histories(provider).items()):
            key = session_key(provider, uid)
            entries[key], mode = scan(provider, uid, source, old.get(key))
            counts[mode] += 1
        report = summarize(provider, entries, ledger())
        # Cursor and contribution form a single commit. The small read cache is disposable.
        if (
            rebuild
            or not path.exists()
            or counts["skipped"] != len(entries)
            or len(old) != len(entries)
        ):
            write(path, entries)
        stats = directory / "statistics.json"
        params = parameters(report)
        write(stats, dict(provider=provider, updated=int(time.time()), groups=params))
        return dict(
            provider=provider,
            seconds=round(time.monotonic() - start, 3),
            files=len(entries),
            **counts,
            rebuild=rebuild,
            index_bytes=path.stat().st_size,
            statistics_bytes=stats.stat().st_size,
            inventory=report["inventory"],
        )


def inspect(provider, detailed):
    report = summarize(provider, load(data_root() / provider / "index.json"), ledger())
    if detailed:
        return report
    group = report["groups"]["all"]
    return dict(
        files=report["files"],
        kinds=report["kinds"],
        requests=report["inventory"]["included"],
        handoffs=report["handoffs"],
        startup_prompt=group["startup"]["prompt"],
        retention=group["compact"]["ratio"],
        comparison=group["compact"]["comparison"],
        estimates=parameters(report),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("refresh", "rebuild", "show", "backtest"):
        cmd = commands.add_parser(action)
        cmd.add_argument("--provider", choices=PROVIDERS[1:])
        if action == "backtest":
            cmd.add_argument("--alpha", type=float, default=0.1)
            cmd.add_argument("--beta", type=float, default=4)
        if action == "show":
            cmd.add_argument(
                "--detail", action="store_true", help="include full model and version distributions"
            )
    for action in ("create", "seal", "accept", "ready", "cancel"):
        cmd = commands.add_parser(action)
        cmd.add_argument("--provider", required=True, choices=PROVIDERS[1:])
        cmd.add_argument("--session-id")
        if action != "create":
            cmd.add_argument("marker", help="handoff UUID or - for a marker on stdin")
    args = parser.parse_args()
    try:
        if args.action in ("refresh", "rebuild", "show", "backtest"):
            output = {}
            for provider in [args.provider] if args.provider else PROVIDERS[1:]:
                index = data_root() / provider / "index.json"
                if not args.provider and not (
                    index.is_file() if args.action == "show" else history_root(provider).is_dir()
                ):
                    output[provider] = {"status": "unavailable"}
                    continue
                if args.action == "backtest":
                    from .backtest import run

                    if not (0 <= args.alpha <= 1 and 0 <= args.beta <= 1000):
                        raise ValueError("expected alpha in [0,1] and beta in [0,1000]")
                    output[provider] = run(provider, (1, args.alpha, args.beta))
                elif args.action == "show":
                    output[provider] = inspect(provider, args.detail)
                else:
                    output[provider] = refresh(provider, args.action == "rebuild")
            print(json.dumps(output, indent=2))
        else:
            marker = getattr(args, "marker", "")
            if marker == "-":
                marker = sys.stdin.read(513)
                if len(marker) > 512:
                    raise ValueError("marker too long")
            result = record(args.action, args.provider, args.session_id, marker)
            print(result if isinstance(result, str) else json.dumps(result))
    except (OSError, ValueError, DiscoveryError, RecursionError) as exc:
        parser.exit(
            1,
            "History operation failed: "
            + (str(exc) if type(exc) in (ValueError, DiscoveryError) else type(exc).__name__)
            + "\n",
        )
