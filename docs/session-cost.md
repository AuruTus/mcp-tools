[← MCP Tools](../README.md)

# Estimate session cost

`estimate_session_cost` compares continuing, compacting and handing off a coding session. It reads a bounded sample of recent local usage on each call. It never runs a model, changes a session or contacts a quota service.

Start with `{}` in Codex. Check the returned session, timestamp, sample size and assumptions before acting. Without a remaining request count, compare the two break-even thresholds with the amount of work left.

## Setup

Use Python 3.8 or later and keep the [launcher](../entry/session-cost.py) and [session cost implementation](../mcp_tools/session_cost/) in their original checkout directories. The MCP process needs read access to the CLI history on the same machine. The original [investigation](session-cost-investigation.md) covers Codex CLI 0.179.0 and Antigravity CLI 1.6.0. The historical analysis also inspected histories with AGY 1.6.1 installed. Other versions may write different formats.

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

The median forecast represents typical recent work. `mean_request_cost` averages observed costs. `mean_reuse_next_cost` substitutes mean prefix reuse while holding fresh input and output at their medians. This sensitivity to occasional misses does not account for all sources of expected cost.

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

**Missing estimates are conditional.** A null extra cost remains unknown. The calculation excludes it and gives an optimistic threshold for the assumed prefix. Net savings then bound the additional cost that could be absorbed. `break_even_plus_1_3_requests` shows alternative handoff thresholds with extra work priced at one and three typical recent requests. These are sensitivity scenarios, not measured recovery. An explicit zero assumes no extra work.

With a horizon and complete inputs, the recommendation maximizes net savings and favors continuation at zero. `COMPARE_SCENARIOS` defers a choice when uncertain transitions compete with priced work. A `CONDITIONAL_` result depends on unpriced work. Without a horizon, compare finite thresholds to expected remaining requests. Consider information loss and checkpoint readiness separately.

## Local files and privacy

MCP calls remain read-only. The optional local maintenance commands below create derived statistics. Optionally place this JSON in `data/codex/weights.json` or `data/antigravity/weights.json` relative to the checkout, or set `MCP_TOOLS_DATA_DIR` to an absolute replacement for `data/`.

```json
{"version":1,"alpha":0.1,"beta":4}
```

Both weights are required in a file. Arguments override individual values. Invalid, oversized (over 4 KiB) or unreadable files fall back to illustrative weights. Delete these optional files to restore defaults. Leave the provider histories intact. No prompts, responses or credentials are saved. Returned UUIDs, timestamps, model names and statistics may be sensitive. Restrict access to trusted local clients.

## Historical statistics

The estimator works without setup. To calibrate it from existing histories, run these local commands from the checkout on Linux or WSL.

```sh
python3 entry/session-history.py refresh
python3 entry/session-history.py show
python3 entry/session-history.py show --provider codex --detail
python3 entry/session-history.py rebuild --provider antigravity
```

- `refresh` performs the initial scan and later incremental updates. Repeat it after significant new work, compactions or handoffs. No scheduling or background refresh is installed.
- `show` summarizes the index with current handoff exclusions. `--detail` adds all percentiles, model groups, version counts and validation errors. Completed handoffs are summarized by provider pair, keeping gross input, cache and output components on their respective sides. A handoff recorded since the last refresh affects the MCP export on the next refresh.
- `rebuild` ignores old cursors and rereads all eligible files. Run it after parser changes or suspected filesystem inconsistencies. Use `--provider codex` or `--provider antigravity` to restrict any command.
- These commands use the same CLI homes as the estimator. The [local analysis](session-history-analysis.md) gives measured distributions, validation scores and limitations.

### Which estimates are used?

Explicit call arguments have first priority for each size or extra cost. A recent compatible model group takes precedence over a provider group. Calibration is for root histories. The MCP reader checks the first metadata record, reads at most 64 KiB of versioned parameters per call and never opens the history index. Missing, unreadable, corrupt, oversized or older than 30 days means normal fallback. No maintenance lock is taken during estimation.

| Component | Empirical source | Fallback |
|---|---|---|
| Compact size | Validated occupancy fit within its training range | Hypothetical 25% retained |
| Compact extra work | Separately linked Codex summary token components priced at the current weights | Unknown |
| Fresh prompt | Combined median prompt from at least 20 eligible independent starts | No baseline |
| Handoff size | Median READY context from at least 20 same-provider, same-model eligible restorations | Hypothetical startup-only size if a baseline exists, otherwise hypothetical 25% |
| Incremental handoff preparation and restoration | No counterfactual available | Unknown unless supplied explicitly |

The fit needs at least 20 pairs, six distinct sessions, occupancy evidence and a grouped validation MAE improvement of at least 10% over the quarter scenario. A summary estimate additionally needs at least 20 linked vectors. `size_source` and `extra_source` identify the evidence. Sample counts, fit MAE or interquartile ranges indicate uncertainty. First prompts are a conditional lower reference only if the target needs comparable setup plus restoration. Task content may be smaller or larger. Gross marker deltas are never automatically charged as extra work.

### Storage, corrections and cleanup

`MCP_TOOLS_DATA_DIR` overrides the checkout's `data/` directory for maintenance, weights and inference. Use the same absolute location for both processes. The default directory is Git-ignored. Protect any custom location as local account data.

- `data/<provider>/index.json` stores session hashes, a hash of the Codex workspace for cohort comparisons, file signatures, offsets, prefix digests, parser state and numerical contributions. No paths, prompts, messages, reasoning text, arguments or credentials are copied. Unsalted hashes permit local correlation and are not anonymization.
- `data/<provider>/statistics.json` is a disposable read cache of fitted parameters, support and uncertainty. An interrupted refresh can leave an older complete cache. It cannot advance a cursor separately from its contribution. Repeating refresh recreates the cache.
- `data/handoffs/records.json` is a separate ledger with explicit UUIDs and numerical boundaries. It survives rebuilds and retains pending, canceled and completed links. Back it up privately if needed. A corrupt ledger blocks maintenance until restored. Never delete it as part of a statistics reset.
- To reset derived statistics, run `rebuild`. To disable calibration, remove only the provider's `statistics.json` while maintenance is idle. Its `index.json` can also be deleted to force a fresh scan. Leave `weights.json`, the handoff ledger and all provider histories intact.

The scanner checks device, inode, length, nanosecond modification and change times. A changed file must match the SHA-256 of the committed prefix before parsing only the appended suffix. This rereads old bytes for integrity on a growing file. A mismatch, truncation below the cursor or replacement rebuilds that session. Only complete newline-terminated records up to a fixed end offset are consumed. The next refresh picks up later arrivals and partial lines. Malformed and oversized records (over 8 MiB) interrupt continuity. Disappearing or archived files leave the derived population on refresh of an accessible home. Missing provider homes are skipped or reported as unavailable. A corrupt or incompatible index triggers a full scan. Use rebuild if the underlying filesystem can change content without changing any signature field.

Per-provider and ledger writers use separate advisory locks, private temporary files, fsync and atomic replacement. Data files are mode 0600 and new provider and ledger directories are 0700. A per-session contribution and its cursor share one checksummed JSON snapshot. Each refresh recomputes global summaries from those contributions in deterministic order. Storage scales with sessions and explicit links. The index stores the first eight reuse fractions, cumulative startup vectors at horizons 1/2/4/8, up to 64 transitions per session with eight recovery observations each, a turn histogram capped at 1,000 requests per turn, and online count, mean and squared deviations for growth and reuse. Additional transitions are counted as excluded. These caps can bias the tail in unusually long sessions.

Percentiles use linear interpolation over pooled retained values. There is no quantile sketch error for those values. Turn lengths above the cap are lower bounds. The analysis reports missing observations, sample SD and 1.5-IQR outliers. Rebuild tests require exact counts and quantiles and exact same-runtime floating-point results. Across platforms allow relative and absolute floating-point tolerance of 1e-9.

## Explicit handoffs

Use the local helper during existing work. Both sessions must share the same trusted ledger. No new model turn is needed for bookkeeping. The helper never searches documents, resolves a handoff from workspace proximity or writes to the handoff document.

**Identify the caller.** Specify `--provider codex` or `--provider antigravity` on every lifecycle command. In a Codex agent shell the helper defaults to `CODEX_THREAD_ID`. In an ordinary shell pass `--session-id <uuid>` explicitly. Verify it if your shell could have inherited a stale variable. AGY always requires `--session-id` with its conversation UUID from the session selector or status line. The MCP request metadata is unavailable to a standalone command. No cwd fallback is allowed. Native AGY shell identity remains unverified.

**Source agent.** Run CREATE before writing the summary if you want to measure preparation. Copy the printed comment into your existing handoff Markdown. Repeating CREATE for an open source returns the existing marker.

```sh
python3 entry/session-history.py create --provider codex
```

The printed marker has this shape. Use the real UUIDs returned by the helper.

```markdown
<!-- mcp-tools-handoff:v1
id: <handoff-uuid>
source_provider: codex
source_session: <source-uuid>
-->
```

After preparing the summary and before ACCEPT, optionally capture the source end boundary. In the examples below set `HANDOFF_ID` to the random handoff UUID and `AGY_ID` to the target's conversation UUID.

```sh
python3 entry/session-history.py seal "$HANDOFF_ID" --provider codex
```

**Target agent.** Deliberately accept the link before restoration. Read the handoff, verify the state of work, then mark READY when ordinary productive work can resume. These examples transfer to AGY. The same operations work within a provider or in the opposite direction.

```sh
python3 entry/session-history.py accept "$HANDOFF_ID" --provider antigravity --session-id "$AGY_ID"
python3 entry/session-history.py ready "$HANDOFF_ID" --provider antigravity --session-id "$AGY_ID"
```

You can pass `-` in place of the ID and pipe **only the marker** on stdin (up to 512 characters). The parser validates the exact version, ID and source against the local ledger. It never interprets shell commands or paths from the marker. Treat the comment as private. Do not commit it to a shared repository.

Either participant can cancel an incomplete transfer. For example, the source can run the following command.

```sh
python3 entry/session-history.py cancel "$HANDOFF_ID" --provider codex
```

One source can have one pending handoff. Each target can be linked only once, including canceled acceptances. Duplicate ACCEPT, READY and terminal transitions fail without adding samples. Reuse the same ID after an interrupted command. A changed historical prefix invalidates an interval. If the transfer cannot be completed, cancel it.

### Interpreting the boundaries

Each event reads the identified session without invoking a provider CLI. The ledger records time, model, last context and capacity when known, ordinary observation index, provider counter, latest token vector and summed ordinary usage. READY context estimates restored occupancy. CREATE to SEAL measures source preparation. ACCEPT to READY measures gross recovery. Vectors are ordered as uncached input, cached input and reported output within each provider. Missing usage, an unchanged observation index, a counter discontinuity, a model switch or compaction can leave costs unknown. Logging delays and actions within one model request limit time resolution.

Work before CREATE, work before ACCEPT including startup, and unlogged work are outside these deltas. Neither interval isolates work that would have happened anyway. Cache misses already affect gross uncached input. Never add another cold premium to that consumption. No separate causal cold cost is identifiable. Cross-provider links keep their boundaries in native units and do not enter same-model READY calibration. A target with no additional observable work can be marked READY but contributes no calibrated recovery sample.

## Suggested project instructions

> Before starting a substantial new phase or when context usage becomes large, call `estimate_session_cost`. Compare the remaining expected model requests against the reported break-even horizon. Prefer handoff at a natural checkpoint when expected savings justify the recovery cost. Do not interrupt critical operations solely to reduce token usage.

> When handing off, create a marker before writing your checkpoint and seal it when the summary is ready. In the target session, explicitly accept the marker before restoring state. Mark READY only after verifying the checkpoint and workspace. Skip bookkeeping if it would require a model turn of its own.
