# Session cost backtest

Local snapshot on 2026-12-19. The current Codex median forecast is useful for typical work but undercounts the long-session test total by **10.5%**. Structural means track totals better. Fresh starts frequently reuse cache. The counters cannot establish how much of the restored summary was cached.

## Reproduction and scope

```sh
python3 entry/session-history.py backtest
python3 entry/session-history.py backtest --provider codex --alpha 0.1 --beta 4
python3 entry/session-history.py backtest --provider antigravity
```

The maintenance command emits aggregate JSON on stdout. Redirect under ignored `data/` if desired. It reads the existing index to skip unchanged non-roots and replays eligible files because the bounded index omits individual requests. No refresh is required. Memory grows with predictions. No provider writes, model calls, database, parameter exports or new MCP interfaces. Live histories can advance between runs.

| Provider | Files | Root sessions | Root proxies | Known-model segments | Adjacent pairs | Fresh | Compactions or checkpoints |
|---|---|---|---|---|---|---|---|
| Codex | 805 | 178 | 24,106 | 250 | 23,856 | 169 | 62 in 17 sessions |
| AGY | 16 | 6 | 1,023 | 8 | 1,015 | 6 | 2 in 2 sessions |

[Stage 2 eligibility](session-history-analysis.md) applies. Codex uses counter changes and AGY completed planner steps. AGY thinking coverage remains unknown. Exclude child, forked, copied, resumed and unidentified histories. Split on observed model or window changes, compaction, invalid usage, rollbacks and incompatible counters using the forward reducer. Ignore duplicate counters. Fresh starts require an unambiguous start and exclude accepted handoff targets. These are local convenience samples with related projects and unequal session lengths.

## C1 · Forecasts

At each step append the preceding observed request to the segment history, predict and only then score the next observation. No global fitted priors. Let x, h and y be uncached input, cached input and total reported output tokens. Prompt P = x + h. Occupancy L = P + y of the last request. Equivalent cost C = x + αh + βy with illustrative relative prices α = 0.1 and β = 4 throughout unless specified. All costs are normalized input units. They have no subscription billing interpretation.

For each adjacent pair measure r = min(1, h / previous L), u = max(0, P − previous L), growth = P + y − previous L. Estimate r and u from adjacent pairs inside each window and output o from all requests in it. Structural forecasts use cached rL, uncached (1 − r)L + u, growth u + o and cost Lp + u + βo where p = 1 − r(1 − α). Miss-aware replaces median r with the positive median times the nonzero fraction, zero if all missed. Direct predictors independently extrapolate each target, including cost. EMA initializes each series at its first valid value and puts the indicated weight on each new observation.

Group sessions by the first eight hexadecimal digits of the existing provider/session hash modulo three. Zero is test. No split-specific parameters enter forecasts. Compare the same targets after 64 previous requests for every method. Shorter windows use all available observations up to their cap. Direct cost starts with one prior request, structural and paired metrics with two.

| Cohort | All pairs | With two prior | With 64 prior | Sessions with 64 prior |
|---|---|---|---|---|
| Codex validation | 18,451 | 18,282 | 11,675 | 30 |
| Codex test | 5,405 | 5,330 | 2,703 | 17 |
| AGY validation | 1,015 | 1,007 | 594 | 4 |

All six AGY roots landed in validation. Keep their results exploratory. The Codex split holds out sessions, without guaranteeing project independence or temporal stationarity. Initial runs inspected candidate results before a window alignment correction to match production's N−1 pairs. The corrected replay kept the same split and candidate grid. Treat small differences as descriptive, with no further tuning on test.

For error e = predicted − observed, MAE averages |e|, RMSE is the square root of mean squared error, Signed averages e, WAPE divides summed absolute error by summed absolute observations, and Bias divides summed error by summed observations. Zero denominators return null. MedAE, P90 and P95 use inverse weighted empirical cumulative frequencies. Request weights are one. Session weights give each prediction the reciprocal of its session count in the cohort, so weighted totals sum session means. Weighted RMSE pools squared errors before taking the root. Full metrics by method and target are in JSON under forecasts, including available, common, components and strata.

### Codex test, common requests

| Method | MAE | MedAE | RMSE | P90 | P95 | Signed | WAPE | Predicted | Observed | Bias | Session-MAE |
|---|---|---|---|---|---|---|---|---|---|---|---|
| last | 3959 | 841 | 21707 | 3989 | 6490 | -154 | 17.7% | 60065893 | 60483110 | -0.69% | 7054 |
| mean16 | 3632 | 699 | 16759 | 6931 | 11510 | -879 | 16.2% | 58106567 | 60483110 | -3.93% | 7826 |
| median16 | 2852 | 629 | 16809 | 3532 | 5612 | -2646 | 12.7% | 53329780 | 60483110 | -11.83% | 5749 |
| ema0.1 | 3462 | 683 | 16618 | 5456 | 10396 | -1058 | 15.5% | 57622965 | 60483110 | -4.73% | 7578 |
| ema0.3 | 3717 | 752 | 17249 | 4374 | 9765 | -373 | 16.6% | 59474270 | 60483110 | -1.67% | 7966 |
| ema0.6 | 3815 | 821 | 18709 | 3836 | 7781 | -211 | 17.0% | 59912501 | 60483110 | -0.94% | 7113 |
| struct_median16 | 2700 | 532 | 16820 | 3089 | 5236 | -2349 | 12.1% | 54134807 | 60483110 | -10.50% | 5379 |
| struct_mean4 | 4019 | 852 | 18683 | 3700 | 7689 | 17 | 18.0% | 60528908 | 60483110 | 0.08% | 8194 |
| struct_mean16 | 3939 | 915 | 16813 | 7814 | 13532 | 5 | 17.6% | 60497881 | 60483110 | 0.02% | 8363 |
| struct_mean64 | 3789 | 1132 | 16568 | 5170 | 10127 | 95 | 16.9% | 60739016 | 60483110 | 0.42% | 7687 |
| miss16 | 2786 | 537 | 16851 | 3335 | 5899 | -2225 | 12.5% | 54470095 | 60483110 | -9.94% | 5449 |

Equal session weights on the same requests give the following results.

| Method | MAE | MedAE | RMSE | P90 | P95 | Signed | WAPE | Predicted | Observed | Bias |
|---|---|---|---|---|---|---|---|---|---|---|
| struct_median16 | 5379 | 777 | 20672 | 5629 | 45212 | -4772 | 24.5% | 292208 | 373330 | -21.73% |
| struct_mean4 | 8194 | 1148 | 22364 | 30584 | 39846 | 403 | 37.3% | 380182 | 373330 | 1.84% |
| struct_mean16 | 8363 | 1157 | 21366 | 33418 | 44670 | 22 | 38.1% | 373711 | 373330 | 0.10% |
| struct_mean64 | 7687 | 1436 | 20308 | 20184 | 41699 | -262 | 35.0% | 368870 | 373330 | -1.19% |
| miss16 | 5449 | 787 | 20692 | 6221 | 45212 | -4671 | 24.8% | 293927 | 373330 | -21.27% |

### Window sensitivity and selection

The table shows request MAE on the common Codex test cohort.

| Window | Mean | Median | Structural-median | Structural-mean | Miss-aware |
|---|---|---|---|---|---|
| 4 | 3877 | 2984 | 2895 | 4019 | 3008 |
| 8 | 3772 | 2845 | 2823 | 3963 | 2917 |
| 16 | 3632 | 2852 | 2700 | 3939 | 2786 |
| 32 | 3499 | 3287 | 2694 | 3761 | 2732 |
| 64 | 4004 | 4466 | 2689 | 3789 | 2709 |

Validation MAE was 1,944 for both structural medians at 16 and 32 to the nearest unit. The 64-request version scored 1,946. Keep **median 16** for typical requests. The lowest test MAE at 64 improves just 11 units. For expected spending the **structural mean 64** minimized validation RMSE (13,365) and also test RMSE. If only aggregate bias matters, mean 32 came closest on validation (under 0.01% absolute bias, −0.45% on test), while mean 16 came closest on test (+0.02%). Cancellation across requests makes a precise best window uncertain. The hybrid mean-reuse sensitivity in MCP still uses median new input and output.

### Short segments and error sources

The following compares structural median 16 and structural mean 64 on 5,330 Codex test predictions across 58 sessions, including warm-up. Reuse is a fraction. Cost bias was −16.8% and +2.34% respectively.

| Target | Median-MAE | Mean64-MAE | Median-signed | Mean64-signed |
|---|---|---|---|---|
| uncached | 3817.0 | 5426.0 | -2687.0 | 528.0 |
| cached | 3137.0 | 4897.0 | 2381.0 | -248.0 |
| output | 217.0 | 259.0 | -143.0 | -21.0 |
| cost | 4093.0 | 5401.0 | -3020.0 | 421.0 |
| reuse | 0.0296 | 0.0455 | 0.0217 | -0.0024 |
| growth | 1083.0 | 1238.0 | -449.0 | 260.0 |

The next tables use structural median 16. Context bins use prior L with decimal thousands. Startup covers fresh requests 3–8. Later includes other segments. Miss means zero reads, partial means 0 < r < 0.95 and high covers the rest. Shrink denotes P below prior L, burst means u ≥ 4,096, ordinary covers the rest. A burst can include tool output or user text. Counters cannot identify the source. Only model rows with at least 100 predictions appear. Dimensions overlap. Realized regimes diagnose errors after prediction.

| Group | N | MAE | Signed | RMSE | Session-MAE |
|---|---|---|---|---|---|
| 128k+ | 2374 | 4829 | -3741 | 24193 | 5434 |
| 32-128k | 2537 | 3648 | -2620 | 12194 | 3689 |
| <32k | 419 | 2613 | -1353 | 4591 | 2975 |
| burst | 285 | 13561 | -10883 | 32685 | 8779 |
| high | 4949 | 1721 | -629 | 6102 | 2361 |
| later | 4996 | 4138 | -3142 | 18789 | 3462 |
| miss | 2 | 159152 | -159152 | 163110 | 159152 |
| model=gpt-5.4 | 798 | 15909 | -11918 | 39173 | 11188 |
| model=gpt-6.1-terra | 891 | 2142 | -1777 | 16853 | 2143 |
| model=gpt-6.2-astra | 2071 | 1698 | -1276 | 8598 | 1852 |
| model=gpt-6.3-astra | 1336 | 2151 | -1497 | 9980 | 1742 |
| ordinary | 4934 | 2748 | -1816 | 14463 | 2996 |
| partial | 379 | 34247 | -33421 | 63706 | 34459 |
| shrink | 111 | 39558 | -36362 | 62894 | 20369 |
| startup | 334 | 3410 | -1191 | 5963 | 3315 |

Two Codex complete misses contributed 1.46% of absolute error and 3.00% of squared error. Partial reuse accounted for **59.5% and 86.6%** respectively. Modeling zero reads alone missed the main risk. Shrink breaks the structural assumption that the prior occupancy remains present. Atypical fresh inputs also exceed the rolling baseline.

### AGY common requests and broader strata

| Method | MAE | MedAE | RMSE | P90 | P95 | Signed | WAPE | Predicted | Observed | Bias | Session-MAE |
|---|---|---|---|---|---|---|---|---|---|---|---|
| last | 48193 | 4285 | 121993 | 280108 | 358772 | -604 | 77.6% | 36516262 | 36875267 | -0.97% | 38211 |
| mean16 | 41487 | 16060 | 87686 | 92166 | 268453 | -3020 | 66.8% | 35081437 | 36875267 | -4.86% | 32867 |
| median16 | 26584 | 2183 | 88941 | 14397 | 286124 | -25679 | 42.8% | 21621706 | 36875267 | -41.37% | 21191 |
| ema0.1 | 40351 | 13917 | 86319 | 81601 | 268903 | -3679 | 65.0% | 34690188 | 36875267 | -5.93% | 31892 |
| ema0.3 | 42409 | 7426 | 90733 | 134374 | 247105 | -1530 | 68.3% | 35966632 | 36875267 | -2.46% | 33501 |
| ema0.6 | 44428 | 5553 | 100746 | 203691 | 268923 | -991 | 71.6% | 36286420 | 36875267 | -1.60% | 35109 |
| struct_median16 | 26347 | 1977 | 88850 | 13939 | 286585 | -25092 | 42.4% | 21970862 | 36875267 | -40.42% | 20967 |
| struct_mean4 | 43225 | 4058 | 94944 | 143150 | 241539 | -572 | 69.6% | 36535629 | 36875267 | -0.92% | 34213 |
| struct_mean16 | 43142 | 18302 | 87877 | 101462 | 264923 | -279 | 69.5% | 36709341 | 36875267 | -0.45% | 34394 |
| struct_mean64 | 41940 | 16269 | 85585 | 59635 | 273287 | -1150 | 67.6% | 36192008 | 36875267 | -1.85% | 33715 |
| miss16 | 41852 | 15819 | 87884 | 99059 | 268034 | -2781 | 67.4% | 35223354 | 36875267 | -4.48% | 33100 |

| Group | N | MAE | Signed | RMSE | Session-MAE |
|---|---|---|---|---|---|
| 128k+ | 678 | 24593 | -23379 | 84125 | 19645 |
| 32-128k | 296 | 6328 | -4981 | 17096 | 6562 |
| <32k | 33 | 5017 | -4284 | 7478 | 4958 |
| burst | 56 | 9386 | -9258 | 20893 | 10739 |
| high | 864 | 2944 | -1587 | 4699 | 3071 |
| later | 972 | 19114 | -17854 | 70895 | 14937 |
| miss | 66 | 234535 | -234535 | 271028 | 150931 |
| model=gemini-4-neon-medium | 1002 | 18630 | -17386 | 69830 | 14576 |
| ordinary | 945 | 18101 | -16790 | 69494 | 12828 |
| partial | 77 | 8960 | -8005 | 15874 | 7646 |
| shrink | 6 | 180312 | -180312 | 223013 | 160585 |
| startup | 35 | 3833 | -3218 | 6070 | 3981 |

On the broader 1,007 predictions, 66 zero-read requests contributed **82.7% of absolute error and 99.2% of squared error**. The miss adjustment helped aggregate bias but hurt typical accuracy. One model dominates. No general AGY calibration follows.

## C2 · Observable transition components

For each event hold out every event from its session. Require at least three other same-model sessions with complete coverage through the specified horizon. Calibration may use other sessions recorded later. This tests transfer across sessions, separately from chronological C1. At each position use training median prompt and output. Cold assumes zero reads initially. Partial uses the training median first hit fraction. Both use the pooled training median hit fraction over positions 2 through the horizon thereafter. Curve uses a distinct median at each position. Direct prices separate medians of x, h and y at each position. Score cumulative ordinary request cost against the same held-out sequences. Marker usage is scored separately and never added to these targets. This isolates the cold assumption on transmitted prompts without substituting occupancy for prompt size.

| Event | Horizon | N | Cold | Partial | Direct | Curve |
|---|---|---|---|---|---|---|
| compact | 1 | 34 | 15839 | 14936 | 14967 | 14936 |
| compact | 2 | 34 | 16887 | 17071 | 16970 | 17071 |
| compact | 4 | 34 | 19096 | 21812 | 22176 | 22319 |
| compact | 8 | 34 | 24831 | 30321 | 30883 | 30842 |
| startup | 1 | 168 | 9373 | 2282 | 2265 | 2282 |
| startup | 2 | 160 | 9088 | 4077 | 4100 | 4077 |
| startup | 4 | 156 | 11084 | 9062 | 8950 | 9080 |
| startup | 8 | 144 | 18705 | 21472 | 21875 | 21369 |

Entries are MAE. First-request signed errors for cold, partial and direct were −1,416, −13,788 and −13,820 after compaction and +8,968, −397 and −120 for startup. The compaction validation sample covers only four sessions with one model (gpt-6.2-astra). Conditional on actual first prompt size, predicting reads with the training hit fraction reduced read MAE from 13,719 to 9,893 after compaction and from 10,216 to 1,808 at startup. This conditional diagnostic is unavailable before transmission. Direct component MAEs for x, h and y were 15,075, 248 and 35 after compaction and 2,307, 1,181 and 47 at startup.

### Codex compaction

Descriptive percentiles use linear interpolation. Suffixes refer to individual ordinary request positions. Hit means h/P. After is the immediate occupancy proxy. Summary input excludes reads.

| Measure | N | P10 | P50 | P90 |
|---|---|---|---|---|
| uncached | 62 | 6842.0 | 11546.0 | 36324.0 |
| cached | 62 | 9600.0 | 13504.0 | 13696.0 |
| output | 62 | 38.0 | 86.0 | 264.0 |
| prompt | 62 | 17607.0 | 24719.0 | 49296.0 |
| has_reads | 62 | 1.0 | 1.0 | 1.0 |
| prompt_minus_after | 62 | -16728.0 | -9236.0 | 5995.0 |
| summary_input | 53 | 115.0 | 203.0 | 1184.0 |
| summary_cached | 53 | 222003.0 | 244352.0 | 408883.0 |
| summary_output | 53 | 1796.0 | 3080.0 | 4675.0 |
| summary | 53 | 30523.0 | 37817.0 | 53439.0 |
| after | 62 | 15828.0 | 34158.0 | 65243.0 |
| pre_hit | 62 | 0.943 | 0.996 | 0.999 |
| hit1 | 62 | 0.206 | 0.537 | 0.654 |
| cost1 | 62 | 8645.0 | 13097.0 | 37915.0 |
| hit2 | 62 | 0.799 | 0.974 | 0.99 |
| cost2 | 62 | 2839.0 | 4478.0 | 9184.0 |
| hit4 | 62 | 0.854 | 0.948 | 0.997 |
| cost4 | 62 | 3234.0 | 5121.0 | 13600.0 |
| hit8 | 61 | 0.931 | 0.982 | 0.997 |
| cost8 | 61 | 3579.0 | 5510.0 | 11331.0 |

All 62 first prompts had reads. Occupancy exceeded the first prompt by a paired median of 9,236 tokens. Nine events lacked matched marker usage. For the 34 eligible held-out summaries, pricing training component medians gave MAE 4,685 and signed error −2,633. Summary volume, first prompt variation and subsequent workload all matter. The fast median hit rebound supports testing a single first-request adjustment. The curve failed to consistently improve cumulative MAE. Cold can compensate for underpredicting large prompts, so its longer-horizon advantage does not demonstrate an empty cache.

### Fresh Codex startup

| Measure | N | P10 | P50 | P90 |
|---|---|---|---|---|
| uncached | 169 | 2337.0 | 6697.0 | 11499.0 |
| cached | 169 | 7526.0 | 9600.0 | 13440.0 |
| output | 169 | 84.0 | 137.0 | 248.0 |
| prompt | 169 | 11944.0 | 17285.0 | 20796.0 |
| has_reads | 169 | 1.0 | 1.0 | 1.0 |
| hit1 | 169 | 0.493 | 0.629 | 0.823 |
| cost1 | 169 | 4155.0 | 8486.0 | 12965.0 |
| hit2 | 164 | 0.623 | 0.834 | 0.981 |
| cost2 | 164 | 2516.0 | 5386.0 | 10955.0 |
| hit4 | 160 | 0.736 | 0.872 | 0.992 |
| cost4 | 160 | 2729.0 | 6442.0 | 13094.0 |
| hit8 | 152 | 0.842 | 0.961 | 0.994 |
| cost8 | 152 | 3391.0 | 6484.0 | 13117.0 |

162 of 169 starts had reads. Median first hit fractions ranged from 0.53 for gpt-6.3-astra (50 starts) to 0.82 for gpt-6-sol (10) among examples with at least ten starts. Direct components narrowly beat partial reuse for first-request MAE. Fully cold generic Codex startup is inconsistent with observed usage. The six AGY starts had zero reads initially, median first cost 15,222 and median second hit 0.775. Five passed grouped first-request validation with MAE 3,982 under all methods. Neither AGY checkpoint had enough peers for validation.

## C3 · Paired counterfactual sensitivity

Let B be restored occupancy, q the unknown share of B read from cache on the first request, and r the median pre-event reuse over up to 16 requests. First price p₀ = 1 − q(1 − α). Overhead R = R_extra + B(p₀ − p) = R_extra + B(r − q)(1 − α). At q = 0 this gives the current cold premium. A negative premium when q > r is a relative discount under this accounting convention. Keep it signed. None occurred under the default proxy. R_extra prices the matched summary once plus separately hypothesized recovery work. Ordinary response costs from C2 are excluded.

Only P and h are observed for the transmitted prompt. If D tokens of B survive in P, cached surviving tokens lie between max(0, h − (P − D)) and min(D, h). With unknown D between 0 and min(B,P), the compatible range of q is 0 through min(1,h/B) under token alignment. Reconstructed system text, summaries and new material prevent identifying D. The base case substitutes h/P as a scenario for a representative prefix. It can even exceed the aligned upper bound when P < B. Cold and upper explicitly test the endpoints. None measures retained-prefix identity.

For k future ordinary requests use saving s = p(L − B) and net = ks − R. Positive net favors compaction, negative favors continuing, zero ties. For s > 0 the first nonnegative horizon is max(0, ceil(R/s)). Zero overhead starts at zero with a tie. For s ≤ 0 there is no increasing-savings threshold. Evaluate net directly, including possible initial discounts.

Replay 53 Codex events across 14 sessions with occupancy, matched summary and prior reuse. Use actual paired L, B, summary and initial hit, so these are retrospective scenarios. Event-weighted P10, P50 and P90 of thresholds give an optimistic, typical and conservative range of **2, 3 and 6.6** (round up to 7 for planning). This describes different events, not a confidence interval or an individual forecast. Repeated sessions contribute repeatedly.

Scale varies L, restore varies B and summary scales marker cost. Reuse shifts r by five percentage points within [0,1]. Extra10k adds 10,000 units. Slash rows give hypothetical α/β. Each row varies only the named factor or price pair. Changes count events out of 53 relative to base. Sign changes also change the preferred action, counting ties separately in JSON.

| Variant | P10 | P50 | P90 | Undefined | Δthreshold | Δsign(2) | Δsign(4) | Δsign(8) |
|---|---|---|---|---|---|---|---|---|
| base | 2.0 | 3.0 | 6.6 | 0 | 0 | 0 | 0 | 0 |
| cold | 3.0 | 4.0 | 7.6 | 0 | 40 | 7 | 4 | 3 |
| upper | 2.2 | 3.0 | 6.6 | 0 | 11 | 6 | 0 | 1 |
| extra10k | 3.0 | 3.0 | 6.8 | 0 | 23 | 6 | 2 | 2 |
| reuse_down | 2.0 | 2.0 | 4.6 | 0 | 44 | 29 | 2 | 2 |
| reuse_up | 2.0 | 3.0 | 6.6 | 0 | 2 | 1 | 0 | 1 |
| scale0.8 | 3.0 | 4.0 | 9.4 | 0 | 45 | 9 | 5 | 4 |
| scale1.2 | 2.0 | 3.0 | 4.8 | 0 | 29 | 15 | 2 | 2 |
| restore0.8 | 2.0 | 3.0 | 4.8 | 0 | 15 | 2 | 2 | 2 |
| restore1.2 | 2.2 | 3.0 | 7.6 | 0 | 17 | 4 | 1 | 3 |
| summary0.8 | 2.0 | 3.0 | 5.8 | 0 | 18 | 8 | 1 | 2 |
| summary1.2 | 3.0 | 3.0 | 6.6 | 0 | 15 | 6 | 1 | 2 |
| 0/1 | 45.6 | 121.0 | 778.0 | 0 | 53 | 10 | 45 | 51 |
| 0/4 | 94.4 | 185.0 | 910.6 | 0 | 53 | 10 | 45 | 51 |
| 0/8 | 150.6 | 252.0 | 1125.4 | 0 | 53 | 10 | 45 | 51 |
| 0.05/1 | 3.0 | 4.0 | 10.2 | 0 | 28 | 5 | 3 | 4 |
| 0.05/4 | 3.0 | 4.0 | 11.2 | 0 | 51 | 9 | 18 | 4 |
| 0.05/8 | 4.0 | 6.0 | 12.4 | 0 | 53 | 10 | 32 | 7 |
| 0.1/1 | 2.0 | 3.0 | 5.6 | 0 | 25 | 12 | 2 | 2 |
| 0.1/4 | 2.0 | 3.0 | 6.6 | 0 | 0 | 0 | 0 | 0 |
| 0.1/8 | 3.0 | 4.0 | 7.6 | 0 | 35 | 6 | 3 | 2 |
| 0.25/1 | 2.0 | 2.0 | 3.0 | 0 | 43 | 35 | 8 | 2 |
| 0.25/4 | 2.0 | 2.0 | 3.8 | 0 | 43 | 34 | 8 | 2 |
| 0.25/8 | 2.0 | 2.0 | 3.8 | 0 | 39 | 25 | 4 | 2 |
| 0.5/1 | 2.0 | 2.0 | 2.8 | 0 | 43 | 37 | 8 | 2 |
| 0.5/4 | 2.0 | 2.0 | 2.8 | 0 | 43 | 37 | 8 | 2 |
| 0.5/8 | 2.0 | 2.0 | 3.0 | 0 | 43 | 36 | 8 | 2 |
| 1/1 | 2.0 | 2.0 | 2.0 | 0 | 43 | 43 | 8 | 2 |
| 1/4 | 2.0 | 2.0 | 2.0 | 0 | 43 | 43 | 8 | 2 |
| 1/8 | 2.0 | 2.0 | 2.0 | 0 | 43 | 43 | 8 | 2 |

Base favors compaction for 0, 10, 45, 51 and 53 events at horizons 1, 2, 4, 8 and 16 respectively, with no ties. Cold changes 40 thresholds but only four choices at k = 4. The price grid matters more. With free cache reads and nearly complete reuse, recurring savings can be tiny. Require strict dominance for each event over every listed scenario, restricted to continue versus compact. At k = 1, 52 robustly favor continuing and one is uncertain. At all four longer horizons every event is uncertain. These labels describe the specified finite set only. Unknown horizons, unsupported handoff alternatives and information loss preclude an unconditional recommendation.

## Delivery and limits

Keep production estimates and overrides unchanged. Evidence supports median forecasts for typical work and structural means for expected volume. Reject fully cold as a literal description of Codex transmitted prompts. Evidence for replacing the retained-prefix premium remains insufficient. A multi-request recovery curve has no consistent advantage. No prices, thresholds or action labels were exported.

One explicit Codex handoff reached READY. Gross preparation measured 124 uncached, 199,168 cached and 162 output tokens. Gross recovery measured 12,277 uncached, 63,226 cached and 376 output tokens. These boundaries cannot separate productive work from incremental restoration or establish a handoff distribution. More linked CREATE, SEAL, ACCEPT and READY observations are needed to estimate restored occupancy, cache identity and extra preparation or recovery work. Generic startup cannot substitute for these. Historical actions reveal neither unexecuted alternatives nor causal savings, optimal policy accuracy or remaining task length.

Both providers ran locally. All 55 unit tests passed. Ruff lint, Ruff formatting, ty and Git whitespace checks passed. A second scan reproduced the paired scenarios exactly while the active Codex history grew by seven proxies. See [maintenance instructions](session-cost.md) for storage and handoff boundaries.
