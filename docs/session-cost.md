[← MCP Tools](../README.md)

# Estimate session cost

`estimate_session_cost` compares continuing, compacting and handing off a coding session. It reads a bounded sample of recent local usage on each call. It never runs a model, changes a session or contacts a quota service.

Start with `{}` in Codex. Check the returned session, timestamp, sample size and assumptions before acting. Without a remaining request count, compare the two break-even thresholds with the amount of work left.

## Setup

Use Python 3.8 or later and keep the [launcher](../entry/session-cost.py) and [session cost implementation](../mcp_tools/session_cost/) in their original checkout directories. The MCP process needs read access to the CLI history on the same machine. The [investigation](session-cost-investigation.md) covers Codex CLI 0.179.0 and Antigravity CLI 1.6.0. Other versions may write different formats.

### Codex

Add the following entry to your Codex TOML configuration, replacing the path. Restart your client.

```toml
[mcp_servers.session_cost]
command = "python3"
args = ["/absolute/path/to/mcp-tools/entry/session-cost.py"]
# Forward only if you use custom locations
# env_vars = ["CODEX_HOME", "MCP_TOOLS_DATA_DIR"]
```

The server checks `params._meta.threadId` when present. The installed App Server passed this field in a direct MCP test. Other clients may omit it. To target a specific session, pass its UUID, available in a Codex command shell as `CODEX_THREAD_ID`. A subagent can share its parent's `CODEX_SESSION_ID`. The MCP server ignores inherited shell IDs.

### Antigravity

Run the registration command with your checkout path and start a new CLI session.

```sh
agy mcp add session_cost python3 /absolute/path/to/mcp-tools/entry/session-cost.py
```

Pass the conversation UUID, for example the one used with `agy --conversation`. No AGY MCP identity field was verified. If you already use a [custom status line](https://antigravity.google/docs/cli/statusline/), you can display `conversation_id` from its JSON input. This standalone example reads stdin and prints just the ID. Integrate the field into an existing script if desired. No hook or status line is required.

```python
import json
import sys

print(json.load(sys.stdin).get("conversation_id", ""))
```

## Example tool arguments

For an AGY conversation, replace the example UUID.

```json
{"provider":"antigravity","session_id":"00000000-0000-0000-0000-000000000001"}
```

For a Codex comparison with estimated transition costs and a known horizon, try the following scenario.

```json
{
  "provider": "codex",
  "remaining_requests": 8,
  "compact_tokens": 30000,
  "compact_extra_cost": 12000,
  "handoff_tokens": 12000,
  "handoff_extra_cost": 18000,
  "sample_size": 16,
  "alpha": 0.1,
  "beta": 4
}
```

All arguments are optional. `provider` defaults to `auto`. A request is one model invocation or observed proxy. A single instruction can lead to many requests. Use positive whole numbers for `remaining_requests` and `sample_size` (1–128, default 16). Context sizes and one-time costs are nonnegative integers.

## Which session is measured?

1. An explicit `session_id` takes priority. Supply a lowercase hyphenated UUID. With `auto`, the server checks both providers.
2. Otherwise, `auto` and `codex` accept a Codex request `threadId`. A missing file for that ID stops the search.
3. Otherwise, the server checks the MCP working directory against session metadata. A unique match with complete workspace mappings yields `matched_by: cwd`. This is a historical match. Check that the MCP client started in the right directory and that the timestamp makes sense.

Multiple matches return `ambiguous_session`. Missing histories, incomplete mappings or discovery limits can return `unavailable_session`. Retry with an explicit provider and ID. File modification times never determine the choice.

- Codex reads `$CODEX_HOME/sessions/**/rollout-…-<id>.jsonl`, defaulting to `~/.codex` for its home. The first metadata record must match the filename. Archived or database-only threads are outside the search.
- AGY reads `brain/<id>/.system_generated/logs/transcript.jsonl` under `~/.gemini/antigravity-cli`. Set the estimator's `AGY_HOME` to override this directory. Workspace lookup depends on `history.jsonl`, which may omit conversations.
- Discovery checks up to 4,096 matching files per provider, 128 KiB per metadata line and 4 MiB of AGY workspace history. Usage reads scan backward up to 32 MiB from a fixed end position. Malformed and incomplete rows are skipped. For rows over 1 MiB only the leading 1 KiB is checked for recognized boundaries. Missing markers, later appends or changed schemas can leave a stale sample.

## Reading the result

`context_tokens` estimates occupancy at the latest observation from prompt plus reported output. Later tool results and prompts may change it. Capacity, utilization and headroom are reported where known. A window warning takes priority over a favorable economic estimate.

Codex input already contains cache reads. The estimator subtracts them to obtain uncached input and counts output once, including reported reasoning. It uses changes in cumulative totals to discard repeats. AGY completed planner steps report separate input and cache reads. Thinking inclusion is uncertain, so only reported output is priced. Distinct cache writes have no verified extra price here. The estimator stops at recognized model changes, counter resets and compaction boundaries. It never combines parent and child histories.

`insufficient_data` means fewer than two usable observations or no usable prior context. Available measurements can still be returned. Confidence is a sample-size heuristic, low below five observations or without a known model and medium otherwise. It does not quantify forecast error.

### Prices and prediction

One equivalent input token has the assumed cost of one uncached input token. These units do not predict dollars, credits, rate-limit windows or subscription quota. Account quota may include other sessions. Gemini API prices do not establish AGY subscription usage.

```text
request cost = uncached input + alpha × cached input + beta × output
```

The illustrative defaults for both providers are `alpha=0.1` and `beta=4`. Override them per call or use an optional provider file below. Alpha ranges from 0 to 1 and beta from 0 to 1000. Try alternative weights to check whether a decision depends on pricing.

`cache_hit_ratio` measures total cache reads divided by total prompt tokens. For each adjacent pair, prefix reuse is cache reads divided by prior occupancy, capped at one. New input is prompt size above prior occupancy, floored at zero. The estimator takes medians of reuse, new input, output, observed cost and context growth to reduce the impact of unusually large tool responses.

```text
p = 1 − median prefix reuse × (1 − alpha)
next cost = current context × p + median new input + beta × median output
```

### Break-even and recommendations

Continuing has zero transition cost and zero relative savings. Both alternatives assume the same future workload and model, a cold first request and normal prefix reuse thereafter. For each alternative, supply the retained or restored context size B in `compact_tokens` or `handoff_tokens`. Supply additional one-time work such as generating a summary or rediscovering files in equivalent input units via `compact_extra_cost` or `handoff_extra_cost`. Exclude the restored prefix itself.

```text
saving per request = p × (current context − B)
cold premium = (1 − p) × B
overhead = cold premium + extra cost
break-even requests = ceil(overhead / saving per request)
net savings = remaining requests × saving per request − overhead
```

With full prefix reuse, p equals alpha. Charging just the cold premium avoids paying twice for the first prefix. For example, with 1,000 current tokens, 100 restored, full reuse, alpha 0.1 and 270 extra units, the cold premium is 90 and each request saves 90. Four requests recover the 360 units of overhead. Five save 90 units. A null threshold means no positive recurring savings.

**Missing estimates are conditional.** An omitted size uses a hypothetical quarter of current context for comparison. An omitted extra cost stays null and is excluded from the calculation. The resulting threshold is optimistic for that size. Net savings then give the maximum additional cost the transition could absorb before losing its advantage. Supply both sizes and extra costs for a direct comparison. A zero extra cost explicitly assumes no additional work.

With a horizon the recommendation maximizes modeled net savings, favoring continuation at zero. Without one, continue below both finite thresholds and compare the alternatives once a threshold is reached. Consider lost context, checkpoint quality and task proximity separately.

## Local files and privacy

The estimator is stateless. It creates no data files. Optionally place this JSON in `data/codex/weights.json` or `data/antigravity/weights.json` relative to the checkout, or set `MCP_TOOLS_DATA_DIR` to an absolute replacement for `data/`.

```json
{"version":1,"alpha":0.1,"beta":4}
```

Both weights are required in a file. Arguments override individual values. Invalid, oversized (over 4 KiB) or unreadable files fall back to illustrative weights. Delete these optional files to restore defaults. Leave the provider histories intact. No prompts, responses or credentials are saved. Returned UUIDs, timestamps, model names and statistics may be sensitive. Restrict access to trusted local clients.

## Suggested project instructions

> Before starting a substantial new phase or when context usage becomes large, call `estimate_session_cost`. Compare the remaining expected model requests against the reported break-even horizon. Prefer handoff at a natural checkpoint when expected savings justify the recovery cost. Do not interrupt critical operations solely to reduce token usage.
