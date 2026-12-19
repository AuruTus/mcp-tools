# Replaying session costs

Use the offline [backtest](../docs/session-cost-backtest.md) for accuracy questions. The incremental index lacks full chronological requests. Replay root files with the forward scanner and reset forecasts at each new streak or context window change. A rolling window of N requests supplies at most N − 1 within-window reuse observations.

Keep marker vectors separate from ordinary response sequences. Prompt cache reads cannot identify which retained tokens were reused. Score transmitted components independently of hypothetical overhead and exclude the entire session from transition calibration.
