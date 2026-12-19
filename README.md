# MCP Tools

A collection of tools for Model Context Protocol (MCP) clients. Each server has its own setup guide, so you can configure just the tools you need.

## Tool catalog

| Tool | What it does | Setup | Source |
| --- | --- | --- | --- |
| `get_codex_usage` | Reads the signed-in Codex account’s rate limits and usage windows. | [Codex usage guide](docs/codex-usage.md) | [codex_usage](mcp_tools/codex_usage/) |

## Getting started

The Codex usage launcher moved to [entry/codex-usage.py](entry/codex-usage.py). Update its path in your client configuration.

1. Choose a tool from the catalog and check its guide for dependencies and authentication requirements.
2. Add the server to your MCP client using the guide’s configuration example. Replace any placeholder paths with absolute paths on the machine running the server.
3. Restart your client and try the example call in the guide.

## Adding a tool

Add a row to the catalog with the tool’s public name, purpose, setup guide, and source. Keep server-specific requirements, configuration, example calls, and troubleshooting in `docs/`. If a server exposes several tools, link them to the same guide.

Add tests under [tests/](tests/) and run the Python suite from the repository root.

```sh
python3 -m unittest discover -s tests
```

For development, run `ruff check`, `ruff format --check` and `ty check` from the repository root. [pyproject.toml](pyproject.toml) targets Python 3.8 and preserves `Optional` and `Union` annotations.
