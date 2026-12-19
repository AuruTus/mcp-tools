# Session cost investigation

Local snapshots taken during development include historical CLI versions. Counts can change as sessions append records. Only metadata, aggregate checks and numerical examples are reported. No model request was needed for the probes.

| Evidence | Codex CLI 0.179.0 | Antigravity CLI 1.6.0 |
| --- | --- | --- |
| Caller | App Server supplied MCP `_meta.threadId` in a local probe | Explicit conversation UUID, status line documented |
| Request proxy | Changed cumulative counter and last usage | Completed model planner step |
| Prompt arithmetic inferred | Input includes cache reads | Add cache reads to input |
| Context proxy | Last input plus output, window observed | Last input plus reads plus output, window unknown |
| Boundary | Compaction marker, model switch | Checkpoint, model switch |
| Account quota | Rate-limit snapshots | Quota buckets |

## Caller identification

**Verified locally.** The parent command shell had equal `CODEX_SESSION_ID` and `CODEX_THREAD_ID`. Neither variable nor `CODEX_HOME` was present in two running Codex usage MCP subprocesses. One shared the checkout directory. An isolated temporary Codex App Server with an ephemeral thread and a diagnostic stdio tool received a direct `mcpServer/tool/call`. The tool saw `params._meta.threadId` equal to the caller's thread UUID and a progress token, no session or thread environment variables, and the test working directory. No real configuration was changed. The installed App Server schema exposes thread token usage updates and requires an existing thread ID for `thread/read`. Starting another server would not resolve caller identity.

**Unverified.** Metadata forwarding across all clients, model-generated calls, resumes and forks. Prefer an explicit UUID, then verified request metadata. Avoid guessing from process ancestry, shell variables inherited from another session or the newest file. A unique workspace match is only a heuristic and should be labeled as such. Treat missing or ambiguous matches as unavailable. CLI help mentions paginated history migration. Only readable local JSONL is in scope.

**Official documentation.** The [AGY status line](https://antigravity.google/docs/cli/statusline/) receives `conversation_id`, the alias `session_id`, `transcript_path`, model and context fields including current usage, cumulative totals and used percentage. These are separate from MCP parameters. Neither their cache accounting nor their treatment of resumed sessions was verified locally.

## Codex rollout evidence

**Verified locally.** The installed CLI reported 0.179.0. A streaming scan of 804 files under
`~/.codex/sessions/YYYY/MM/DD/rollout-…-<uuid>.jsonl` included older histories. All first
`session_meta.payload.id` values matched their filename suffix. Later metadata can be copied
from another thread (153 different-ID repeats). The first metadata supplied 61 distinct
working directories, with 12 files for this checkout alone. Both live subagents and the
parent were in this checkout. In a subagent shell, `CODEX_THREAD_ID` matched the child,
while `CODEX_SESSION_ID` matched the parent. A shared directory or root ID cannot
distinguish these callers.

**Verified locally.** For `event_msg` with `payload.type=token_count`, 33 samples had no
`info`. In all 45,618 changes of `info.total_token_usage` within files, the difference
matched `last_token_usage` component by component. No decreases were seen. Initial
totals differed from last usage in eight files. Of 1,259 unchanged totals, 393 had
unchanged last usage but different rate limits. Another 137 had a positive last
`total_tokens` with all component fields zero, 135 following compaction. These are
unsuitable as request samples. Rate limits are snapshots and cannot establish session cost.

**Inferred from arithmetic.** One sample had 28,603 input, 27,661 cached input, 180 output
and 28,783 total tokens. Cached input never exceeded input. All 26,060 records with
positive reasoning had reasoning ≤ output and total = input + output. Treat cache
reads and reasoning as subsets for pricing. Never add reasoning a second time.
`last_usage_includes_reasoning` was sometimes absent or false, so exact reasoning
visibility is uncertain. No positive cache writes were observed. More than one
counter advance occurred in 2,307 task intervals, consistent with request-level
observations. A strict one-to-one mapping to backend calls is unverified.

**Boundaries.** Locally, `turn_context.payload.model` changed within 19 files.
There were 175 top-level `compacted` records and nine `context_compacted` events.
A follow-up size check found two compaction records larger than 1 MiB, both
with the type field near the beginning. The reader checks oversized headers
before discarding their bodies.
For 128 observed first changes after compaction, cumulative counters continued
and last totals fell in 127 cases. Last request input plus output approximates
occupied context at that observation, excluding later additions. Capacity comes
from `info.model_context_window` (e.g. 258,400). Of 37 counter advances following
task gaps over a day, all continued cumulatively. This is consistent with resume,
but no controlled resume was performed. All 179 subagent files with usage began
with equal cumulative and last counts. In a live pair, parent and child totals
each equalled their respective local last-count sums (451,742 and 245,563).
This suggests separate accounting. Universal exclusion of child usage remains
unverified, so do not combine histories.

## Antigravity CLI

**Verified locally.** `agy --version` returned 1.6.0. Installed help offers
`--conversation` (alias `--resume`), `--continue`, structured print modes,
`agy conversations list` and `agy mcp add`. The conversations subcommand's
disk compaction is distinct from observing model context changes.

- Under `~/.gemini/antigravity-cli/`, 16 UUID directories had
  `brain/<id>/.system_generated/logs/transcript.jsonl`. Full and chunked
  variants also exist. Use one stream only. The global `history.jsonl`
  linked absolute `workspace` paths to seven of those conversations by
  `conversationId`, six in one workspace and one in another. Some entries
  lacked IDs. These are historical matches, with no proof of current activity.
- The sample had 1,186 completed `MODEL` / `PLANNER_RESPONSE` records,
  one canceled response, 152 user inputs and two system `CHECKPOINT` records.
  Usage-bearing step indices increased strictly within each file.
  Planner records had `model`, `created_at`, `step_index`, `input_tokens`,
  `cache_read_tokens` and `output_tokens`. Cache reads exceeded input in
  1,088 completed responses, ruling out input as an inclusive count.
  In successive steps, (input, read) changed from (9,205, 16,975) to
  (11,171, 26,178). Some records had thinking text but no numeric
  `thinking_tokens`, context capacity, write count or cumulative total.
- Around two checkpoints, combined input fell from 509,377 to 26,499
  and from 510,670 to 28,768. Both following steps reported zero cache
  reads. Checkpoints themselves contained usage without a planner model.
- `agy usage --json` returned account quota buckets with `remaining_fraction`
  and `reset_time`, plus a command envelope with a conversation ID and
  usage fields including thinking and total tokens. This command provides
  no verified link to the invoking agent's conversation or its token costs.

**Inferred.** Treat each completed planner step as one request proxy,
with uncached input plus cache reads as the prompt size. Use reported
output once. A checkpoint likely summarizes context and separates samples.

**Unverified.** No AGY session identifier appeared in the inspected Codex
shell and no live AGY MCP environment was available to inspect. Use an
explicit conversation UUID when identity is uncertain. Local settings had
no configured hook or status line to corroborate usage. Thinking inclusion,
structured print and status line accounting, resume continuity, subagent
attribution, and concurrent active sessions were not established. No AGY
model turn was launched or user settings changed.

## End-to-end measurements

**Verified locally after implementation.** An isolated Codex App Server loaded the new stdio server from a temporary configuration. Direct tool calls with explicit IDs read real local histories. A separate stdio check supplied the active Codex thread as request metadata. A call with neither an ID nor metadata returned `ambiguous_session` in this checkout.

| History | Observations | Approximate context | Cache hit ratio | Predicted next cost |
| --- | ---: | ---: | ---: | ---: |
| Active Codex thread | 16 | 61,923 | 97.54% | 7,553.94 |
| Saved AGY conversation | 16 | 286,968 | 91.99% | 32,723.40 |

These are snapshots. Next costs are model outputs using illustrative weights of 0.1 for cache reads and 4 for output, in equivalent input tokens. No billing or forecast accuracy was verified. The AGY check exercised the local data reader through MCP without launching an AGY model turn.
