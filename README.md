# MCP Tools

A collection of tools for Model Context Protocol (MCP) clients. Each server has its own setup guide, so you can configure just the tools you need.

## Tool catalog

| Tool | What it does | Setup | Source |
| --- | --- | --- | --- |
| `get_codex_usage` | Reads the signed-in Codex account’s rate limits and usage windows. | [Codex usage guide](docs/codex-usage.md) | [codex_usage](mcp_tools/codex_usage/) |
| `estimate_session_cost` | Compares continuing, compacting and handing off a Codex or Antigravity CLI session. | [Session cost guide](docs/session-cost.md) | [session_cost](mcp_tools/session_cost/) |

## Getting started

Both launchers live in [entry/](entry/). If you previously configured a root script, update its path to [entry/codex-usage.py](entry/codex-usage.py) or [entry/session-cost.py](entry/session-cost.py). Keep the checkout together so the launchers can import [mcp_tools](mcp_tools/) from any working directory.

1. Choose a tool from the catalog and check its guide for dependencies and authentication requirements.
2. Add the server to your MCP client using the guide’s configuration example. Replace any placeholder paths with absolute paths on the machine running the server.
3. Restart your client and try the example call in the guide.

### Enable both tools in Codex

Each server advertises one tool. To use both, register both launchers in your Codex configuration and restart the client. Add only missing entries and keep any existing environment settings.

```toml
[mcp_servers.codex_usage]
command = "python3"
args = ["/absolute/path/to/mcp-tools/entry/codex-usage.py"]

[mcp_servers.session_cost]
command = "python3"
args = ["/absolute/path/to/mcp-tools/entry/session-cost.py"]
```

## Optional local history analysis

Run these commands from the checkout to update the estimator’s local statistics and inspect the results.

```sh
python3 entry/session-history.py refresh
python3 entry/session-history.py show
```

The [maintenance CLI](entry/session-history.py) reads local Codex and Antigravity histories and stores derived statistics under `data/`. It also supports explicit handoff markers. MCP calls stay read-only and work without this step. See the [analysis report](docs/session-history-analysis.md), [storage and rebuild instructions](docs/session-cost.md#historical-statistics) and [handoff workflow](docs/session-cost.md#explicit-handoffs).

Run `python3 entry/session-history.py backtest` for offline forecast and transition validation. See the [backtest report](docs/session-cost-backtest.md) for provider selection, weights and measured errors.

## Adding a tool

Place each server in its own directory under `mcp_tools/`. Keep the MCP interface in `server.py` and any tool-specific helpers beside it. Both servers reuse the [stdio handler](mcp_tools/stdio.py). Put a thin launcher in `entry/`.

Add a row to the catalog with the tool’s public name, purpose, setup guide, and source. Keep server-specific requirements, configuration, example calls, and troubleshooting in `docs/`. If a server exposes several tools, link them to the same guide.

Add tests under [tests/](tests/) and run the Python suite from the repository root.

```sh
python3 -m unittest discover -s tests
```

For development, run `ruff check`, `ruff format --check` and `ty check` from the repository root. [pyproject.toml](pyproject.toml) targets Python 3.8 and preserves `Optional` and `Union` annotations.
