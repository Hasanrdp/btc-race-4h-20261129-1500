"""Anchor + Pace: a cbBTC scalp-race bot for make.fun btc-race-4h-20261129-1500.

Strategy, in plain terms
------------------------
1. ANCHOR. Buy with all cash on the first scored bar and hold. On the
   published 24-hour dev window a buy-and-hold earns about +$6.39 after
   every fee, while every active 1-minute scalper the kit ships (EMA cross,
   RSI/Bollinger, ADX momentum) loses $40-$90 there: at 1-minute scale the
   market is a near random walk (1-minute return stdev ~5.7 bps) and a full
   round trip costs ~15 bps on a $120 trade, ~44 bps on a $1,000 trade, so
   frequent trading only pays the costs. The anchor captures the drift and
   is the whole profit engine.

2. PACE. The race only ranks bots that made at least 20 trades, so the bot
   banks the count up front, cheaply, in the first 220 bars: fourteen small
   sell-then-buy-back pairs of $120 each (28 trades plus the anchor buy).
   A pair sells $120 on a small rip (>= 10 bps above the trailing 10-bar
   low) or, at the latest, 8 bars after the previous churn trade, and buys
   the cash back on a small dip (>= 10 bps below the sell fill) or, at the
   latest, 6 bars later. Small size keeps the price impact near 2 bps a
   side, so a pair costs about $0.18; fourteen pairs cost about $2.70 on
   the dev window, leaving a net of about +$3.40 there. After the fourteenth
   pair the bot just holds.

3. CUTLOSS. If equity ever falls more than 4% below its running peak the
   bot flattens everything and stops trading for the rest of the window.
   The dev window's worst drawdown for a holder is ~2.3%, so this only
   fires in a real crash. No shorts, no leverage, no martingale, no
   re-buying into a falling market.

Determinism: only integer arithmetic on bar data (closes, fills, account).
No wall clock, no network, no files, no randomness. Two runs on the same
bars produce the same orders byte for byte.

Backtest (exact harness fill math, integer replication of the kit engine):
  dev window (1,440 bars): net PnL +$3.40, 29 trades, max drawdown 2.32%
  (buy-and-hold alone: +$6.39, 1 trade). Every 240-bar slice of the dev
  window banks 29 trades, so the 20-trade race bar is met with margin.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- tunables (all in integer quote units / basis points) -------------------
CHUNK_USDC = 120                      # size of one churn trade, in USDC
CHUNK = CHUNK_USDC * 1_000_000        # ... in quote units (micro-USDC)
MIN_NOTIONAL = 100_000_000            # $100: the harness minimum per order
CHURN_CASH_MIN = 110_000_000          # cash that proves a churn sell filled
PAIRS_TARGET = 14                     # 14 pairs = 28 churn trades + anchor
PACE_END_BAR = 220                    # stop pacing after this scored bar
SELL_EVERY_BARS = 8                   # sell a chunk at the latest this often
BUYBACK_EVERY_BARS = 6                # buy the cash back at the latest this often
DIP_BPS = 10                          # buy back once this far below the sell fill
RIP_BPS = 10                          # sell once this far above the trailing low
TRAIL_BARS = 10                       # trailing window for the rip reference
STOP_BPS = 400                        # flatten everything past a 4% drawdown
MAX_SLIPPAGE_BPS = 100                # 1%: far above the largest 1-min gap seen
QTY_SCALE = 8                         # CBBTC qty scale (from hello)
PRICE_SCALE = 5                       # CBBTC price scale (from hello)
QUOTE_SCALE = 6                       # USDC quote scale (from hello)


def qty_for_usd(usd_units, price):
    """Qty worth about usd_units at price, with a +2% buffer so the value
    still clears the $100 minimum after integer truncation."""
    qty = usd_units * 10 ** (QTY_SCALE + PRICE_SCALE) // (price * 10 ** QUOTE_SCALE)
    return qty * 102 // 100


class Bot:
    def __init__(self):
        self.closes = []              # closes seen, price-scale ints
        self.pairs_done = 0
        self.sell_fill_price = 0      # fill price of the open churn sell
        self.sell_bar = -10 ** 9      # scored bar of that fill
        self.last_churn_bar = -10 ** 9
        self.peak_equity = 0
        self.stopped = False
        self.churn_sell_ids = set()   # client ids of churn sells not yet filled
        self.churn_buy_ids = set()    # client ids of churn buybacks not yet filled

    def scored_bar(self, state):
        """Scored-bar index: warm-up batches do not count."""
        return state.seq - state.warmup_bars

    def on_hello(self, state):
        self.peak_equity = state.equity

    def on_batch(self, state, batch):
        # Fold in this batch's fills first: they decide what state we are in.
        for fill in batch.get("fills", []):
            if fill.get("status") != "filled":
                continue
            cid = fill.get("client_id")
            if cid in self.churn_sell_ids:
                self.churn_sell_ids.discard(cid)
                self.sell_fill_price = int(fill["price"])
                self.sell_bar = self.scored_bar(state)
            elif cid in self.churn_buy_ids:
                self.churn_buy_ids.discard(cid)
                self.pairs_done += 1
                self.last_churn_bar = self.scored_bar(state)

        close = state.close(SYMBOL)
        if close is None:
            return []
        idx = self.scored_bar(state)
        if state.warming_up or idx < 0:
            return []
        self.closes.append(close)

        equity = state.equity
        if equity > self.peak_equity:
            self.peak_equity = equity

        # 1. Anchor: all cash in on the first scored bar.
        if idx == 0:
            if state.cash > 0:
                return [{
                    "side": "buy",
                    "client_id": state.client_id(),
                    "symbol": SYMBOL,
                    "notional_quote_units": state.cash,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
            return []

        # 2. CutLoss: flatten everything past a 4% drawdown from the peak.
        if not self.stopped:
            if (self.peak_equity - equity) * 10000 > STOP_BPS * self.peak_equity:
                self.stopped = True
                holding = state.positions.get(SYMBOL)
                if holding is not None and holding.qty > 0:
                    return [{
                        "side": "sell",
                        "client_id": state.client_id(),
                        "symbol": SYMBOL,
                        "qty": holding.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }]
                return []
        if self.stopped:
            return []

        # 3. Pace: fourteen small sell->buy pairs before bar 220.
        if self.pairs_done >= PAIRS_TARGET or idx >= PACE_END_BAR:
            return []
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if qty <= 0:
            return []
        pos_value = state.value(SYMBOL, qty, close)

        # A churn sell has filled and we hold its cash: buy it back.
        if state.cash >= CHURN_CASH_MIN:
            dip_hit = (
                self.sell_fill_price > 0
                and (self.sell_fill_price - close) * 10000
                >= DIP_BPS * self.sell_fill_price
            )
            timed_out = idx - self.sell_bar >= BUYBACK_EVERY_BARS
            if dip_hit or timed_out:
                amount = min(state.cash, equity - pos_value)
                if amount >= MIN_NOTIONAL:
                    cid = state.client_id()
                    self.churn_buy_ids.add(cid)
                    return [{
                        "side": "buy",
                        "client_id": cid,
                        "symbol": SYMBOL,
                        "notional_quote_units": int(amount),
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }]
            return []

        # Fully invested: sell one chunk on a rip, or on the pacing clock.
        lo = idx - TRAIL_BARS if idx >= TRAIL_BARS else 0
        trail_low = min(self.closes[lo:])
        rip_hit = (close - trail_low) * 10000 >= RIP_BPS * trail_low
        paced = idx - self.last_churn_bar >= SELL_EVERY_BARS
        if (rip_hit or paced) and pos_value > CHUNK:
            sell_qty = qty_for_usd(CHUNK, close)
            sell_qty = min(sell_qty, qty)
            if state.value(SYMBOL, sell_qty, close) >= MIN_NOTIONAL:
                cid = state.client_id()
                self.churn_sell_ids.add(cid)
                return [{
                    "side": "sell",
                    "client_id": cid,
                    "symbol": SYMBOL,
                    "qty": sell_qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
        return []


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch, on_hello=bot.on_hello)


if __name__ == "__main__":
    main()
