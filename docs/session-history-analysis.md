[← Session cost guide](session-cost.md)

# Historical session analysis

This local snapshot covers the histories available on 2026-12-19. No model calls were made for analysis. The most useful finding is that Codex's immediate post-compaction occupancy estimate clustered around **34,158 tokens**. The first subsequent prompt was smaller in 47 of 62 cases. Using either that prompt or a fixed 25% of prior occupancy as the exact retained length would be misleading.

All costs below are illustrative equivalent uncached input tokens at alpha 0.1 and beta 4. The AGY and Codex columns describe separate workloads. No common subscription price or quota conversion is established.

## 1. Inventory and eligibility

| Measure | Codex | AGY |
|---|---:|---:|
| Files | 804 | 16 |
| Root candidates | 177 | 6 |
| Root starts with usable first observation | 169 | 6 |
| Identified subagent files | 622 | Unknown |
| Other forks | 5 | Unknown |
| Unclassified system-first files | 0 | 10 |
| Token events or completed planner responses | 47,754 | 1,186 |
| Changes after initial cumulative observation | 45,770 | No cumulative field |
| Valid request proxies across all files | 46,462 | 1,186 |
| Included root request proxies | 24,072 | 1,023 |
| Excluded records | 23,682 | 163 |
| Included turn starts | 2,110 | 152 |
| Compaction records or completed system checkpoints | 175 | 2 |

**Codex CLI 0.179.0 installed.** First metadata identifies the file, parent, source and fork status. Of 622 subagent histories, 153 contained metadata from another thread. Subagents contributed 22,319 request proxies and other forks 71, all excluded from root estimates. Among all histories 692 first counters plus 45,770 changes gave 46,462 proxies. There were 1,259 repeated totals including 137 occupancy-only observations, 33 missing info records and eight first counters with inherited usage. No decreases or inconsistent adjacent deltas were detected for available components. Cached input is inside input and reasoning is inside output. We subtract reads once and never add reasoning.

File headers spanned 31 version strings from 0.130.0-alpha.5 to 0.179.0. Version 0.130.0 had 23 missing info records. Its nonduplicate usage observations had no write field or reasoning flag. In 0.163.0 there were 257 write fields and no reasoning flags. In 0.164.0 there were 313 and 13 respectively. In 0.177.4 both appeared 2,792 times. A header identifies the creating version, which can differ from a later writer. The parser checks counters and fields per event. The [initial investigation](session-cost-investigation.md) counted 179 child files beginning with matched counters. A wider source and parent check here identifies 520 subagents with usage, including five with inherited totals. The earlier subset is insufficient for startup classification.

**AGY 1.6.1 installed.** The previous investigation used 1.6.0. No reliable per-transcript version was found. The main transcript alone supplied 1,186 completed planner steps. Reads are separate from input. Output is counted once and thinking inclusion remains unverified. Ten conversations began with system messages and had no explicit user input. Their 163 responses are excluded without assuming a particular agent role.

A fresh Codex proxy requires recognized root metadata, a task start, model, matching first counter and usable breakdown. Eight roots had no valid observation. AGY requires an explicit user step at index zero and a usable model response. Forks, copied histories, identified resumes, inherited counters and accepted handoff targets cannot supply independent startup examples. A later resume in the same file continues the original session. A time gap alone proves neither resume nor completion. Undeclared imports or earlier manual handoffs cannot be ruled out.

## 2. Compaction evidence

| Stage | Codex | AGY |
|---|---:|---:|
| Raw primary markers | 175 | 2 |
| Additional duplicate notifications | 9 | 0 |
| Excluded outside root cohort | 112 | 0 |
| Root transitions excluded on model switch | 1 | 0 |
| Eligible transitions | 62 | 2 |
| Distinct contributing sessions | 17 | 2 |
| Immediate occupancy proxies | 62 | 0 |
| Separately linked usage or checkpoint vectors | 53 | 2 |

Of 111 child markers, 47 had no pre-observation and 64 had a usable transition. One more transition belonged to a fork. No root transitions were pending. Consecutive markers before another valid request form one transition. A reset, inconsistent usage, model switch, missing pre-context or incompatible window prevents a precise pair. AGY requires a completed system checkpoint with a usage breakdown and a subsequent prompt at most half the prior occupancy. This conservative screen can miss smaller reductions. Disk maintenance commands and generic events play no role.

Before is the last ordinary prompt plus output. Codex after is the positive occupancy-only total following the marker with unchanged cumulative usage. It is a provider estimate, not a count of the exact retained text. AGY after is only the next prompt, which can contain new input. It excludes that response's output. Fallback prompts are described separately from occupancy evidence and cannot train an occupancy fit.

## 3. Pre/post distributions

Quantiles use linear interpolation at (N − 1) p. SD is the sample standard deviation. Outliers lie beyond 1.5 interquartile ranges from either quartile. They remain in the results. Missing counts refer to the eligible cohort. Statistics are rounded for display.

| Sample | N | Missing | Mean | SD | Min | P10 | P25 | P50 | P75 | P90 | P95 | Max | Outliers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Codex before | 62 | 0 | 255,451.5 | 69,707.2 | 103,379.0 | 226,015.1 | 240,325.8 | 244,562.5 | 245,004.0 | 245,376.7 | 450,401.0 | 455,590.0 | 16 |
| Codex after | 62 | 0 | 37,744.9 | 22,677.8 | 10,310.0 | 15,827.5 | 22,942.2 | 34,158.0 | 39,463.0 | 65,243.2 | 97,096.9 | 100,433.0 | 7 |
| Codex next prompt | 62 | 0 | 30,898.3 | 17,105.4 | 16,422.0 | 17,606.6 | 20,897.5 | 24,719.0 | 32,071.0 | 49,296.2 | 77,465.4 | 79,462.0 | 7 |
| Codex prior streak | 62 | 0 | 238.7 | 153.9 | 1.0 | 69.1 | 126.2 | 215.5 | 311.5 | 476.9 | 552.1 | 698.0 | 2 |
| AGY before | 2 | 0 | 510,902.5 | 1,615.7 | 509,760.0 | 509,988.5 | 510,331.2 | 510,902.5 | 511,473.8 | 511,816.5 | 511,930.8 | 512,045.0 | 0 |
| AGY after | 2 | 0 | 27,633.5 | 1,604.4 | 26,499.0 | 26,725.9 | 27,066.2 | 27,633.5 | 28,200.8 | 28,541.1 | 28,654.5 | 28,768.0 | 0 |
| AGY next prompt | 2 | 0 | 27,633.5 | 1,604.4 | 26,499.0 | 26,725.9 | 27,066.2 | 27,633.5 | 28,200.8 | 28,541.1 | 28,654.5 | 28,768.0 | 0 |
| AGY prior streak | 2 | 0 | 220.0 | 17.0 | 208.0 | 210.4 | 214.0 | 220.0 | 226.0 | 229.6 | 230.8 | 232.0 | 0 |

| Sample | N | Missing | Mean | SD | Min | P10 | P25 | P50 | P75 | P90 | P95 | Max | Outliers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Codex retained % | 62 | 0 | 15.3 | 9.2 | 4.2 | 5.9 | 9.5 | 14.2 | 16.2 | 26.6 | 39.7 | 41.1 | 7 |
| AGY retained % | 2 | 0 | 5.4 | 0.3 | 5.2 | 5.2 | 5.3 | 5.4 | 5.5 | 5.6 | 5.6 | 5.6 | 0 |

| Group | Sessions | N | Median before | Median after | Median ratio |
|---|---:|---:|---:|---:|---:|
| gpt-5.4 | 3 | 8 | 237,447 | 18,234 | 7.8% |
| gpt-5.5 | 1 | 1 | 238,037 | 13,249 | 5.6% |
| gpt-6-astra | 2 | 5 | 223,938 | 18,310 | 8.1% |
| gpt-6-sol | 2 | 5 | 211,006 | 27,096 | 16.1% |
| gpt-6.1-sol | 1 | 1 | 455,590 | 51,412 | 11.3% |
| gpt-6.1-terra | 3 | 3 | 450,415 | 22,760 | 5.1% |
| gpt-6.2-astra | 4 | 34 | 244,657 | 37,515 | 15.3% |
| gpt-6.2-sol | 2 | 2 | 450,338 | 49,374 | 11.0% |
| gpt-6.3-astra | 2 | 3 | 245,175 | 24,869 | 10.1% |
| gemini-4-neon-medium | 2 | 2 | 510,902 | 27,634 | 5.4% |

## 4. Retention model comparison

Codex used five deterministic folds of whole sessions ordered by hashed identity. We refit on the other sessions for each held-out fold. Each transition has equal weight. Errors are mean and median absolute token errors and mean absolute percentage error relative to the observed proxy. Parameters below use all 62 transitions after comparison. No AGY validation was possible with two observations.

| Model | Full sample fit | MAE | Median AE | MAPE |
|---|---:|---:|---:|---:|
| quarter | 0.25 L | 33,145 | 29,094 | 127.4% |
| fixed | 34,158 | 19,143 | 13,390 | 55.4% |
| ratio | 0.14189 L | 20,536 | 14,160 | 60.6% |
| affine | 0.02736 L + 30,755 | 19,533 | 12,970 | 60.8% |
| capped | min(0.14422 L, 36,940) | 18,352 | 12,786 | 53.3% |

The fitted slope is shallow. The 25% scenario exceeded or equaled the observed fraction in 54/62 Codex cases and both AGY cases. Codex fixed length reduced MAE by about 42% relative to that scenario. The capped model improved on fixed length by only 4%. The gpt-6.2-astra subset has 34 events but only four sessions. Its fixed and quarter MAEs were 18,715 and 25,578 tokens respectively. No model subgroup met the deployment threshold. Overlapping projects and heavy contributors can still bias session-grouped estimates. These are exploratory validation scores, without a separate final test cohort.

The constant is the training median, the ratio the median training fraction, the affine model ordinary least squares and the capped model a training-only grid search over sampled ratios and upper-half caps minimizing MAE. A capped fit needs at least 20 training events and five distinct input lengths in every fold. Validation needs eight events and four sessions. Prefer fixed within 5% of the better simple MAE and require a 10% improvement to adopt a more complex fit. Export requires at least 20 observations, six sessions, occupancy evidence throughout and a 10% improvement over the quarter model. Use only within the observed 103,379–455,590 range. These gates are engineering choices. A 19,143-token MAE warrants caution even there.

## 5. Transition and cache recovery

The following rows summarize the first ordinary response after a transition and separate marker costs. Cold proxy is the positive decline in cache hit fraction times next prompt length times 0.9. It illustrates exposure to cache loss. Changes in workload make causal attribution impossible.

| Sample | N | Missing | Mean | SD | Min | P10 | P25 | P50 | P75 | P90 | P95 | Max | Outliers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Codex uncached | 62 | 0 | 17,945.5 | 16,748.5 | 128.0 | 6,841.8 | 8,933.2 | 11,546.0 | 17,527.0 | 36,323.5 | 64,025.4 | 66,022.0 | 10 |
| Codex reads | 62 | 0 | 12,952.8 | 3,575.5 | 1,920.0 | 9,600.0 | 11,552.0 | 13,504.0 | 13,696.0 | 13,696.0 | 18,073.6 | 31,104.0 | 6 |
| Codex output | 62 | 0 | 118.3 | 88.3 | 21.0 | 37.7 | 58.5 | 85.5 | 136.2 | 264.2 | 296.4 | 367.0 | 8 |
| Codex marker cost | 53 | 9 | 39,557.7 | 9,340.4 | 23,089.0 | 30,522.8 | 34,959.1 | 37,817.4 | 42,040.8 | 53,439.3 | 57,584.9 | 69,981.4 | 7 |
| Codex cold proxy | 62 | 0 | 15,378.7 | 15,320.4 | 0.0 | 5,662.6 | 6,997.2 | 9,629.2 | 14,816.5 | 32,413.1 | 56,881.8 | 59,343.5 | 10 |
| AGY uncached | 2 | 0 | 27,633.5 | 1,604.4 | 26,499.0 | 26,725.9 | 27,066.2 | 27,633.5 | 28,200.8 | 28,541.1 | 28,654.5 | 28,768.0 | 0 |
| AGY reads | 2 | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0 |
| AGY output | 2 | 0 | 168.0 | 128.7 | 77.0 | 95.2 | 122.5 | 168.0 | 213.5 | 240.8 | 249.9 | 259.0 | 0 |
| AGY marker cost | 2 | 0 | 86,979.7 | 14,992.9 | 76,378.1 | 78,498.4 | 81,678.9 | 86,979.7 | 92,280.5 | 95,461.0 | 96,521.1 | 97,581.3 | 0 |
| AGY cold proxy | 2 | 0 | 24,679.8 | 1,437.1 | 23,663.6 | 23,866.9 | 24,171.7 | 24,679.8 | 25,188.0 | 25,492.8 | 25,594.4 | 25,696.1 | 0 |

In 53 Codex transitions the compaction response ID matched the usage record and thread. The marker vector differed from the preceding ordinary request. Ordinary counter advances still reflected ordinary requests. Nine transitions lacked independent summary evidence. The MCP summary-only scenario prices component medians of 203 uncached input, 244,352 cache reads and 3,080 output at the caller's weights. That gives 36,958 units at default weights. The median of individually priced observations differs. Two AGY system checkpoints carried their own counters. It is unverified how much of these counters was dedicated to summarization, so they remain descriptive.

Recovery is the first of up to eight subsequent ordinary prompts with a cache hit fraction at least the specified share of the last pre-marker hit fraction. The post-marker request is number one. Events without a crossing are censored. This measures first recovery, not sustained recovery.

| Provider | Before hit | Next hit | Second hit | Third hit | Eighth hit |
|---|---:|---:|---:|---:|---:|
| Codex | 99.6% | 53.7% | 97.4% | 95.3% | 98.2% |
| AGY | 99.2% | 0.0% | 90.0% | 91.3% | 88.5% |

| Provider | Threshold | Recovered | Eligible | Median request | Mean request |
|---|---:|---:|---:|---:|---:|
| Codex | 80% | 62 | 62 | 2.0 | 2.08 |
| Codex | 90% | 62 | 62 | 2.0 | 2.26 |
| Codex | 95% | 62 | 62 | 2.0 | 2.44 |
| Codex | 100% | 26 | 62 | 4.0 | 3.92 |
| AGY | 80% | 2 | 2 | 2.0 | 2 |
| AGY | 90% | 2 | 2 | 2.0 | 2 |
| AGY | 95% | 1 | 2 | 6.0 | 6 |
| AGY | 100% | 0 | 2 | – | – |

One Codex sequence ended before the eighth observation. No observed loss is added on top of the estimator's cold first-prefix assumption. That assumption can overstate loss when cached material survives. Subsequent misses and normal exploration remain unpriced as separate transition work.

## 6. Fresh startup distributions

These are combined first prompts. Fixed instructions, tool declarations, project settings and task text cannot be separated from the counters. Cache reuse also makes prompt length a poor substitute for first-request cost.

| Sample | N | Missing | Mean | SD | Min | P10 | P25 | P50 | P75 | P90 | P95 | Max | Outliers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Codex prompt | 169 | 0 | 16,866.5 | 4,613.4 | 10,254.0 | 11,943.8 | 14,196.0 | 17,285.0 | 18,457.0 | 20,795.8 | 23,970.2 | 55,430.0 | 7 |
| Codex uncached | 169 | 0 | 6,711.3 | 5,213.2 | 162.0 | 2,336.8 | 2,901.0 | 6,697.0 | 8,666.0 | 11,498.6 | 12,887.0 | 51,590.0 | 4 |
| Codex cached | 169 | 0 | 10,155.2 | 2,982.6 | 0.0 | 7,526.4 | 9,472.0 | 9,600.0 | 11,904.0 | 13,440.0 | 13,696.0 | 17,280.0 | 13 |
| Codex output | 169 | 0 | 157.3 | 71.6 | 14.0 | 84.4 | 105.0 | 137.0 | 212.0 | 248.0 | 279.6 | 403.0 | 1 |
| Codex context | 169 | 0 | 17,023.8 | 4,586.4 | 10,456.0 | 12,191.6 | 14,429.0 | 17,535.0 | 18,631.0 | 20,909.0 | 24,093.6 | 55,502.0 | 7 |
| Codex cost1 | 169 | 0 | 8,356.1 | 5,020.6 | 2,072.4 | 4,155.3 | 4,664.8 | 8,485.6 | 10,256.2 | 12,965.1 | 14,443.3 | 52,262.0 | 4 |
| AGY prompt | 6 | 0 | 14,022.0 | 3,709.5 | 10,017.0 | 10,295.5 | 11,483.8 | 14,274.5 | 14,545.2 | 17,496.0 | 18,936.5 | 20,377.0 | 1 |
| AGY uncached | 6 | 0 | 14,022.0 | 3,709.5 | 10,017.0 | 10,295.5 | 11,483.8 | 14,274.5 | 14,545.2 | 17,496.0 | 18,936.5 | 20,377.0 | 1 |
| AGY cached | 6 | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0 |
| AGY output | 6 | 0 | 245.8 | 51.2 | 158.0 | 186.0 | 225.5 | 261.5 | 282.5 | 290.0 | 290.5 | 291.0 | 0 |
| AGY context | 6 | 0 | 14,267.8 | 3,732.7 | 10,306.0 | 10,519.0 | 11,655.8 | 14,511.5 | 14,807.5 | 17,773.0 | 19,220.5 | 20,668.0 | 1 |
| AGY cost1 | 6 | 0 | 15,005.3 | 3,805.7 | 11,173.0 | 11,189.5 | 12,171.8 | 15,222.5 | 15,594.2 | 18,604.0 | 20,072.5 | 21,541.0 | 1 |

| Model | Starts | P25 prompt | P50 prompt | P75 prompt | P50 cost |
|---|---:|---:|---:|---:|---:|
| gpt-5.4 | 29 | 11,914 | 11,938 | 11,980 | 4,230 |
| gpt-5.5 | 4 | 13,252 | 13,351 | 14,372 | 4,320 |
| gpt-5.6-luna | 1 | 17,152 | 17,152 | 17,152 | 18,024 |
| gpt-5.6-sol | 4 | 14,105 | 14,140 | 15,274 | 4,848 |
| gpt-6-astra | 4 | 14,292 | 14,780 | 14,916 | 11,363 |
| gpt-6-sol | 10 | 14,162 | 14,210 | 14,398 | 4,773 |
| gpt-6.1-sol | 17 | 14,928 | 17,807 | 18,290 | 9,031 |
| gpt-6.1-terra | 8 | 14,834 | 14,877 | 15,140 | 4,640 |
| gpt-6.2-astra | 24 | 19,458 | 20,942 | 24,206 | 12,120 |
| gpt-6.2-sol | 18 | 17,269 | 18,044 | 19,437 | 8,042 |
| gpt-6.3-astra | 50 | 17,176 | 17,782 | 18,445 | 10,040 |
| gemini-4-neon-low | 1 | 14,615 | 14,615 | 14,615 | 15,667 |
| gemini-4-neon-medium | 5 | 10,574 | 14,213 | 14,336 | 15,069 |

Codex had nonzero first-request cache reads in 162/169 starts versus 0/6 in AGY. Among Codex starts in repeated working directories, mean initial hit fraction was 62.82% (129 starts) versus 62.41% in single-start directories (40 starts). Directory matching is only exploratory. This is weak evidence for a project effect. Model groups differ, but project, date, version and model are confounded. The startup reference uses a model median when at least 20 starts exist, otherwise a supported provider median. The six AGY starts remain descriptive.

## 7. Early consumption

Cumulative prompt plus output and equivalent costs are measured only for starts reaching each horizon before a boundary. Hit fraction is for that individual request. Short sessions and transitions change the denominator.

| Provider | Requests | N | Reached | Median tokens | Mean cost | Median cost | P90 cost | Median hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Codex | 1 | 169 | 100.0% | 17,535 | 8,356 | 8,486 | 12,965 | 62.9% |
| Codex | 2 | 164 | 97.0% | 37,587 | 14,589 | 14,097 | 21,778 | 83.4% |
| Codex | 4 | 160 | 94.7% | 88,330 | 29,402 | 27,151 | 44,305 | 87.2% |
| Codex | 8 | 152 | 89.9% | 221,506 | 64,917 | 58,428 | 100,212 | 96.1% |
| AGY | 1 | 6 | 100.0% | 14,512 | 15,005 | 15,222 | 18,604 | 0.0% |
| AGY | 2 | 6 | 100.0% | 30,252 | 20,237 | 20,269 | 25,220 | 77.5% |
| AGY | 4 | 6 | 100.0% | 69,186 | 34,450 | 33,121 | 44,556 | 76.8% |
| AGY | 8 | 5 | 83.3% | 195,900 | 79,248 | 76,637 | 91,207 | 90.1% |

## 8. Sessions, turns and request variability

Counts include short and still-open root histories. Codex task starts and AGY explicit user inputs are proxies for turn boundaries. Request counts are valid usage observations. A file ending does not establish task completion.

| Sample | N | Missing | Mean | SD | Min | P10 | P25 | P50 | P75 | P90 | P95 | Max | Outliers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Codex requests | 177 | 0 | 136.0 | 676.7 | 0.0 | 5.0 | 12.0 | 26.0 | 70.0 | 205.6 | 358.2 | 8,722.0 | 24 |
| Codex requests per turn | 2110 | 0 | 11.4 | 34.8 | 0.0 | 1.0 | 1.0 | 2.0 | 7.0 | 25.1 | 49.0 | 845.0 | 293 |
| Codex turns | 177 | 0 | 11.9 | 45.9 | 0.0 | 1.0 | 1.0 | 2.0 | 7.0 | 21.4 | 47.2 | 565.0 | 28 |
| AGY requests | 6 | 0 | 170.5 | 145.9 | 7.0 | 22.5 | 48.8 | 163.0 | 296.8 | 326.0 | 332.0 | 338.0 | 0 |
| AGY requests per turn | 152 | 0 | 6.7 | 11.5 | 0.0 | 1.0 | 1.0 | 3.0 | 6.2 | 15.9 | 22.8 | 83.0 | 19 |
| AGY turns | 6 | 0 | 25.3 | 23.6 | 2.0 | 3.5 | 6.2 | 21.0 | 39.5 | 51.5 | 56.2 | 61.0 | 0 |

Within uninterrupted segments, mean growth across requests 2–8 was 2,924 tokens for Codex and 3,089 for AGY. Later growth averaged 972 and 1,975 respectively. Longer sessions contribute more pairs. Prefix reuse is cache reads divided by previous occupancy, capped at one. It differs from current-prompt hit fraction.

| Provider | Pairs | Zero reads | Mean reuse | Mean excluding zeros | Prefix price | Mean price without zeros |
|---|---:|---:|---:|---:|---:|---:|
| Codex | 23825 | 9 | 98.137% | 98.174% | 0.11677 | 0.11644 |
| AGY | 1015 | 66 | 91.487% | 97.850% | 0.17661 | 0.11935 |

At the illustrative weights, including full misses raised modeled prefix price by about 0.3% for Codex and 48% for AGY relative to excluding them. This sensitivity calculation holds other terms fixed. Typical recent reuse can conceal expensive misses. The estimator reports a mean-reuse scenario alongside the median forecast. Neither predicts account quota.

## 9. Explicit handoffs

| Source → target | Accepted | READY | Calibrated recovery |
|---|---:|---:|---|
| Codex → Codex | 0 | 0 | Unknown |
| Codex → AGY | 0 | 0 | Unknown |
| AGY → Codex | 0 | 0 | Unknown |
| AGY → AGY | 0 | 0 | Unknown |

No explicit records existed. No handoffs were inferred. The fresh median is only a minimal-restoration scenario if the next session resembles these starts. It is neither a guaranteed lower bound nor an estimate of the work required to restore a task. See the [marker workflow](session-cost.md#explicit-handoffs) for future measurements.

## 10. Validation and storage

| Provider | Full seconds | Unchanged seconds | Files read / skipped on refresh | Independent rebuild seconds | Index bytes | Parameter bytes |
|---|---:|---:|---:|---:|---:|---:|
| Codex | 5.999 | 0.145 | 0 / 804 | 6.118 | 926,331 | 586 |
| AGY | 0.060 | 0.016 | 0 / 16 | 0.058 | 19,106 | 158 |

The full run scanned 820 files and skipped none. An immediate refresh skipped all 820. An independent rebuild in an empty temporary data directory reread all 820 provider files. All file signatures, digests, cursor states, counts, floating-point summaries and exported groups matched exactly. Export wall-clock timestamps were excluded. No history copies were made. These are single-machine wall times, not performance guarantees. In an earlier live run the Codex file being used for this task grew during testing. One file was revisited with no new counter advance. Between two stable validation runs the active Codex history gained 14 real counter advances. The tables use the later run. No extra counts appeared within either unchanged refresh.

Run `python3 entry/session-history.py refresh` to update and `python3 entry/session-history.py show --detail` to inspect all distributions, model groups, missing counts and version checks. [Maintenance and storage](session-cost.md#historical-statistics) describes thresholds, retention and rebuilds.
