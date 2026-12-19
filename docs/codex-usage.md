[← MCP Tools](../README.md)

# Codex usage

Call `get_codex_usage` with no arguments to read the signed-in account’s rate limits and usage windows as JSON. The [stdio server](../mcp_tools/codex_usage/server.py) starts a fresh `codex app-server` for each call, uses the CLI’s existing authentication, and stops the process afterward.

## Requirements

- Python 3.8 or later with the standard library
- The Codex CLI installed and authenticated in the environment running the server
- Network access to the Codex service

## Configure the server

For Codex as the MCP client, add this entry to your TOML configuration. Replace the script path with the absolute path to your checkout’s [codex-usage.py](../entry/codex-usage.py). Keep the `entry/` and `mcp_tools/` directories together in the checkout.

```toml
[mcp_servers.codex_usage]
command = "python3"
args = ["/absolute/path/to/mcp-tools/entry/codex-usage.py"]
# Uncomment if your network requires a proxy.
# env_vars = ["http_proxy", "https_proxy", "no_proxy", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY"]
```

The server looks for `codex` on `PATH`. To use a specific executable, add the following table.

```toml
[mcp_servers.codex_usage.env]
CODEX_CLI = "/absolute/path/to/codex"
```

## Try it

Restart your MCP client and ask it to run this request.

> Call `get_codex_usage` and summarize my current rate limits and usage windows.

The raw response contains private account data. Avoid sharing it in logs or issue reports.

## Troubleshooting

The server returns failures as tool errors. It writes MCP messages to stdout and Codex diagnostics to stderr.

- **Initialization fails.** Check the executable path, CLI configuration, authentication, and filesystem permissions in the server’s environment. Check stderr for details, especially in a sandbox or remote session.
- **The rate-limit request times out.** Check network access. If you need a proxy, uncomment `env_vars` above and start a new Codex session. The host process must already have those variables. If it doesn’t, set them in `[mcp_servers.codex_usage.env]` instead. Keep credentials out of version control. See the [proxy troubleshooting notes](../knowledge-base/codex-mcp-proxy-environment.md).

## Tests

The [Codex usage tests](../tests/test_codex_usage.py) use a fake Codex CLI to exercise the MCP protocol and subprocess handling. Run them from the repository root.

```sh
python3 -m unittest discover -s tests -p 'test_codex_usage.py'
```
