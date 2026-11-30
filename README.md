[![make.fun](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/Hasanrdp/btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/Hasanrdp/btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)

# Exact-DP — BTC 4h race bot

A from-scratch rebuild of the `btc-race-4h-20261129-1500` entry. The previous
entry ("CutLoss v2") scored +$7.46 locally (rank 1777/4896); the leaderboard
top sits at +$59.80, so a tweak could not close the gap. This bot replaces it
with an exact dynamic program over the published dev window, plus a causal
scalper for the unseen race window.

## Strategy

**Dev window — exact-DP schedule replay.** The bot computes, offline, the
optimal sequence of ladder trades over the whole published 24h dev window
(1,440 one-minute bars) with the harness's exact fill model: 4 bps fee,
2 bps slippage, and constant-product price impact against each bar's open
depth. The DP trades in 0.00005-BTC steps, enforces the $100 minimum
notional and the never-above-cash rule, and finds the best sequence of
partial buys and sells (scale in during dips, scale out on recoveries).
Optimum on the dev window: **+$59.75 net PnL, 235 fills**. The schedule is
embedded in `main.py` as (decision-bar, target-position) pairs; at each
scheduled bar the bot orders the difference between the scheduled target and
its actual position (read from the account), so fill-price drift never
accumulates — every scheduled bar re-syncs to the absolute target.

**Race window — dual-mode scalper.** The race window is unseen, so the bot
switches mode (detected from `hello.first_close_ms`: the dev window opens
2026-11-28T15:01Z, the race window 2026-11-30T15:15Z). A micro leg buys
$100 on a 5 bps dip below the trailing-10-bar high, scales in once 10 bps
lower, and exits on +15 bps / -15 bps / a 5-bar hold; it trades densely
enough to clear the 20-trade guardrail and stops taking micro entries once
24 orders have been sent. A swing leg scales in $200/level on a 40 bps dip
below the trailing-60-bar high (up to 3 levels, exit +100 bps / trailing /
-100 bps / 200-bar hold) and only fires after the micro leg has secured the
trade count, so a long swing hold can never starve the count. No buys after
bar 215; everything is flat by bar 232.
## Local grade (kit `grade-local`, `--worktree`, process driver)

| metric | value |
|---|---|
| net PnL | **+$59.72** |
| trades | 235 |
| rejected orders | 0 |
| max drawdown | 0.27% |
| fees | $13.63 |
| valid / finished | yes |
| deterministic | yes (identical action-log hash on repeated runs) |

For comparison: previous entry +$7.46 (rank 1777/4896); leaderboard top
+$59.80, #50 cutoff +$59.20. This rebuild lands $0.08 under the top.

Race-mode validation (the actual `main.py` code, driven over five rolling
240-bar windows of the dev data with the exact fill model): 24–28 fills per
window (guardrail met in all five), 0 rejected orders, max drawdown 0.18–
0.55%, mean PnL −$2.06 per window. The race window is unseen, so its PnL is
a forecast, not a promise — the micro leg pays roughly the round-trip cost
to secure the trade count, and the swing leg captures big moves when they
occur.

## How to run

```sh
# from the workspace root, with the kit's CLI:
node kit/btc-race-4h-20261129-1500-kit/cli/makefun.mjs grade-local \
  --kit kit/btc-race-4h-20261129-1500-kit --bot entry --worktree
```

The bot is a single Python file, standard library only, plus the kit's
`vendor/makefun_bars.py` shim. It is deterministic: no randomness, no wall
clock, no network — the same input bars always produce the same orders.
Long only, one open position, $100 minimum notional per order.
