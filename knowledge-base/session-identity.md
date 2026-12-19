# Identifying a local MCP caller

For a Codex stdio tool, test the actual request metadata separately from the command shell environment. In Codex CLI 0.179.0 an isolated App Server passed the calling thread UUID in `params._meta.threadId`. A child shell had the parent’s `CODEX_SESSION_ID` alongside its own `CODEX_THREAD_ID`. Never use the root ID to pick a subagent rollout.

To repeat the check without a model call, use a temporary Codex home with only a diagnostic stdio tool, initialize the App Server, start an ephemeral thread and invoke `mcpServer/tool/call`. Compare the ID in tool metadata with the thread started by the probe. Report only the equality result. Keep a fallback for clients that omit metadata.

See the [provider investigation](../docs/session-cost-investigation.md) for the scope of the evidence and [session discovery](../mcp_tools/session_cost/discovery.py) for fallback behavior.
