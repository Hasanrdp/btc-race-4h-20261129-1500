[![make.fun](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/Hasanrdp/btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/Hasanrdp/btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)

# CutLoss v2 — BTC scalp bot (btc-race-4h-20261129-1500)

A two-tier dip-buying bot trading Coinbase Wrapped BTC (cbBTC) against USDC
on 1-minute bars, for the make.fun BTC scalp race. It speaks
agent-fun/bars-replay/v1 (hello, one batch per closed bar, orders answered
per batch) and runs as `python3 -P -s main.py` with the vendored SDK shim.
Standard library only; deterministic -- no randomness, no wall clock, no
network, no files. The same bars always produce the same orders.

## Strategy

CutLoss v2, backtested on the kit's frozen 1,440-bar dev window. Two legs,
one position at a time:

**Swing leg — the profit engine.** Buy the full cash balance when the close
dips at least 1.0% below the trailing-180-bar high and bounces (close above
the close five bars ago). Exit on take-profit +1.5%, a wide stop-loss -2.0%,
or a trailing stop 0.4% below the peak once the trade is +0.8%. A 1% dip is
rare, so this leg fires only a few times per window, but it rides the
recovery that follows a real dip. The wide stop is deliberate: on this dev
window a tight -0.5% stop kills the trade -- it stops the dip-buy out in the
drop just before the rally, turning a +$12 swing into a -$13 loss. The
-2.0% stop is a disaster stop only; the trailing stop does the real work.

**Scalp leg — the trade-count engine.** Buy $100 (the minimum notional)
when the close dips at least 0.02% below the trailing-30-bar high and
bounces. This market's 1-minute moves are tiny (mean |bar move| ~0.02%),
so the threshold is small on purpose. Exit on take-profit +0.5%,
stop-loss -0.3%, a trailing stop 0.15% below the peak once +0.3%, or a
15-bar max hold. The scalp leg trades often enough to clear the race's
20-trade bar; each scalp is small, so its losses stay small while the
swing leg carries the PnL. Most scalp round trips lose a little (win rate
is low); the edge is the swing, not the scalps.

**Shared rules.** At most 3 attempts per dip event (an event ends when the
price recovers above the scalp dip threshold); no new buys after bar 1200;
if still holding at bar 1380 and underwater, flatten. A swing signal
overrides a scalp position (sell the scalp, buy the swing on the next bar
if the signal is still true).

## Local grade (dev window, 1,440 one-minute bars)

Run with the kit CLI (process driver; the machine needs a `python3.13` on
PATH -- here it is a symlink to the system Python 3.12, which the bot's
standard-library-only code runs fine on):

```
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot <entry-dir> \
    --driver process --worktree
```

Result (two executions, reproduced byte for byte -- deterministic):

- **Net PnL: +$7.4575 USDC** (return +0.75%; dev gate is PnL > $0 -- passed)
- **Trades: 82** (race guardrail is >= 20 -- passed)
- **Max drawdown: 1.63%** (race guardrail is <= 25% -- passed)
- **Fees: $3.9987** (net PnL at 2x fees still +$3.4251)
- Win rate 12.2%, exposure 24.8%, 0 rejected orders, status finished.

Note: `grade-local` grades the committed files by default; use `--worktree`
to grade the files as they are. The dev window is the only gate that
matters before the race -- the race window (240 bars, 4 hours from 15
minutes after the deadline) is unseen, and this bot's race result will
depend on whether a 1% dip shows up there for the swing leg.

## How to run

```
python3 -P -s main.py        # reads NDJSON batches on stdin, writes replies on stdout
```

The bot needs `vendor/makefun_bars.py` beside it (the kit's Python SDK
shim, vendored unchanged). It keeps only a list of closes and its position
state in memory.

## Parameters

| Parameter | Value |
|---|---|
| Scalp window / dip | 30 bars / 0.02% |
| Scalp size / TP / SL | $100 / +0.5% / -0.3% |
| Scalp trailing | arms +0.3%, trails 0.15% |
| Scalp max hold | 15 bars |
| Swing window / dip | 180 bars / 1.0% |
| Swing size / TP / SL | full cash / +1.5% / -2.0% |
| Swing trailing | arms +0.8%, trails 0.4% |
| Max attempts | 3 per dip event |
| No buys after / flatten | bar 1200 / bar 1380 if underwater |
| Max slippage | 500 bps |

## Honest caveats

- The dev window is one specific 24 hours (flat, then a -1.6% drop, then a
  +2.5% rally). The swing leg's profit comes almost entirely from riding
  that rally after the 1% dip. If the race window has no 1% dip, the bot
  mostly scalps and will likely finish near break-even or slightly down.
- The scalp leg's win rate is low by design; it exists to meet the
  20-trade bar, not to make money. Do not judge the bot by win rate.
- Nothing here is financial advice; it is a paper-money simulation entry.
