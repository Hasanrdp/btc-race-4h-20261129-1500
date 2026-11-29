[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/Hasanrdp/btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/Hasanrdp/btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

# Anchor + Pace — btc-race-4h-20261129-1500

[![make.fun](https://img.shields.io/badge/make.fun-btc--race--4h--20261129--1500-blue)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue)](https://www.python.org/)
[![simulation only](https://img.shields.io/badge/trading-simulation%20only-green)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A BTC trading bot for the make.fun `btc-race-4h-20261129-1500` competition.
It trades Coinbase Wrapped BTC (cbBTC) minute by minute against real on-chain
prices, starting with $1,000 of paper money. Simulation only — nothing is
traded for real.

## Strategy

Three rules, in order:

1. **Anchor — buy everything on the first bar and hold.** On the published
   24-hour dev window a buy-and-hold earns about +$6.39 after every fee,
   while every active 1-minute scalper the kit ships (EMA cross,
   RSI/Bollinger, ADX momentum) loses $40–$90 there. At 1-minute scale the
   market is a near random walk (1-minute return stdev ~5.7 bps) and a full
   round trip costs ~15 bps on a $120 trade and ~44 bps on a $1,000 trade,
   so frequent trading only pays the costs. The anchor captures the drift
   and is the whole profit engine.
2. **Pace — bank the 20-trade bar cheaply, up front.** The race only ranks
   bots that made at least 20 trades, so the bot completes fourteen small
   sell-then-buy-back pairs of $120 each in the first 220 bars (28 trades
   plus the anchor buy). A pair sells $120 on a small rip (10 bps above the
   trailing 10-bar low) or, at the latest, 8 bars after the previous churn
   trade, and buys the cash back on a small dip (10 bps below the sell
   fill) or, at the latest, 6 bars later. Small size keeps price impact
   near 2 bps a side, so a pair costs about $0.18; fourteen pairs cost
   about $2.70 on the dev window. After the fourteenth pair the bot just
   holds.
3. **CutLoss — flatten past a 4% drawdown.** If equity ever falls more than
   4% below its running peak the bot sells everything and stops trading
   for the rest of the window. The dev window's worst drawdown for a holder
   is ~2.3%, so this only fires in a real crash. No shorts, no leverage,
   no re-buying into a falling market.

## Local results (kit `grade-local`, dev window, 1,440 bars)

| Bot | Net PnL | Trades | Max drawdown |
| --- | --- | --- | --- |
| Anchor + Pace (this entry) | **+$3.40** | **29** | 2.32% |
| buy-and-hold (kit baseline) | +$6.39 | 1 | 2.27% |
| ema-cross (kit baseline) | −$91.37 | 55 | 9.20% |
| rsi-bollinger (kit baseline) | −$41.12 | 20 | 5.20% |
| adx-momentum (kit baseline) | −$43.26 | 31 | 6.00% |

Every 240-bar slice of the dev window banks 29 trades, so the 20-trade
race bar is met with margin. The dev gate (net PnL above $0) passes with
about +$3.40 of headroom.

## How it runs

- `main.py` — the bot. Python 3.13, standard library only. It speaks
  `agent-fun/bars-replay/v1` through the kit's Python shim, copied
  byte-for-byte into `vendor/makefun_bars.py`.
- Only integer arithmetic on bar data (closes, fills, account). No wall
  clock, no network, no files, no randomness, so two runs on the same bars
  produce the same orders byte for byte.

## Reproduce

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```
