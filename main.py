"""CutLoss v2 BTC scalp bot for make.fun btc-race-4h-20261129-1500.

A two-tier dip-buying bot trading Coinbase Wrapped BTC (cbBTC) against USDC
on 1-minute bars, speaking the agent-fun/bars-replay/v1 protocol: the harness
sends one hello, then one batch per closed bar, and this bot answers every
batch with its orders. Each order fills at the next bar's open, one bar later.

Strategy (CutLoss v2, backtested on the kit's 1,440-bar dev window):

* Swing leg -- the profit engine. Buy the full cash balance when the close
  dips at least 1.0% below the trailing-180-bar high and bounces (close above
  the close five bars ago). Exit on take-profit +1.5%, a wide stop-loss -2.0%
  (a tight stop is fatal here: it stops the dip-buy out in the drop just
  before the rally), or a trailing stop 0.4% below the peak once the trade
  is +0.8%. A 1% dip is rare, so this leg fires only a few times per window,
  but it rides the recovery that follows a real dip.
* Scalp leg -- the trade-count engine. Buy $100 (the minimum notional) when
  the close dips at least 0.02% below the trailing-30-bar high and bounces.
  This market's 1-minute moves are tiny (mean |bar move| ~0.02%), so the
  threshold is small on purpose. Exit on take-profit +0.5%, stop-loss -0.3%,
  a trailing stop 0.15% below the peak once +0.3%, or a 15-bar max hold.
  The scalp leg trades often enough to clear the race's 20-trade bar; each
  scalp is small, so its losses stay small while the swing leg carries PnL.

Shared rules: at most 3 attempts per dip event (an event ends when the price
recovers above the scalp dip threshold); no new buys after bar 1200; if still
holding at bar 1380 and underwater, flatten. A swing signal overrides a scalp
position (sell the scalp, buy the swing on the next bar). Deterministic: no
randomness, no wall clock, no files, no network -- same bars, same orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
QUOTE_PER_USDC = 1_000_000
PRICE_SCALE = 100_000  # raw close / 1e5 = price in USDC

# --- scalp leg (trade count): small size, tight exits, fast turnover ---
SCALP_WINDOW = 30
SCALP_DIP = 0.0002      # 0.02% below the trailing-30-bar high
SCALP_SIZE = 100 * QUOTE_PER_USDC
SCALP_TP = 0.005        # +0.5%
SCALP_SL = 0.003        # -0.3%
SCALP_ARM = 0.003       # trailing stop arms at +0.3%
SCALP_TRAIL = 0.0015    # ... then trails 0.15% below the peak
SCALP_MAX_HOLD = 15     # bars

# --- swing leg (profit): full size, wide stop, rides the recovery ---
SWING_WINDOW = 180
SWING_DIP = 0.01         # 1.0% below the trailing-180-bar high
SWING_TP = 0.015         # +1.5%
SWING_SL = 0.02          # -2.0% (wide disaster stop only)
SWING_ARM = 0.008        # trailing stop arms at +0.8%
SWING_TRAIL = 0.004      # ... then trails 0.4% below the peak

MAX_ATTEMPTS = 3         # per dip event
NO_BUY_AFTER = 1200      # bar index; no new buys from here on
FLATTEN_BAR = 1380       # flatten an underwater position from here on
MAX_SLIPPAGE_BPS = 500   # 5%: generous, the market moves ~0.02%/bar


class CutLossBot:
    """Two-tier CutLoss v2 dip buyer. One instance lives for the whole run."""

    def __init__(self):
        self.closes = []        # close in USDC, one per batch, oldest first
        self.in_position = False
        self.tier = None        # "scalp" or "swing" for the open position
        self.entry = None       # effective price paid (USDC), fees included
        self.peak = None        # highest close seen while holding
        self.bars_held = 0
        self.pending_tier = None  # tier of the buy order just sent
        self.event_active = False
        self.attempts = 0

    def _trailing_high(self, window):
        """Highest close of the `window` bars before the current one."""
        if len(self.closes) <= window:
            return None
        return max(self.closes[-window - 1:-1])

    def _bounce(self):
        """True when the current close is above the close five bars ago."""
        if len(self.closes) < 6:
            return False
        return self.closes[-1] > self.closes[-6]

    def _scalp_signal(self):
        """Small dip below the trailing-30-bar high plus a bounce."""
        high = self._trailing_high(SCALP_WINDOW)
        if high is None:
            return False
        return self.closes[-1] <= high * (1 - SCALP_DIP) and self._bounce()

    def _swing_signal(self):
        """Large dip below the trailing-180-bar high plus a bounce."""
        high = self._trailing_high(SWING_WINDOW)
        if high is None:
            return False
        return self.closes[-1] <= high * (1 - SWING_DIP) and self._bounce()

    def _in_dip(self):
        """True while the price sits below the scalp dip threshold.

        A dip event lasts from the first bar the price dips below the
        trailing-30-bar high until it recovers above that threshold; the
        attempt count lives and dies with the event.
        """
        high = self._trailing_high(SCALP_WINDOW)
        if high is None:
            return False
        return self.closes[-1] <= high * (1 - SCALP_DIP)

    def _exit_reason(self, close):
        """Name the exit that fires at this close, or None to hold.

        Both legs share the same exit shape -- stop-loss, take-profit,
        trailing stop -- with the swing leg's bands wider, and the scalp
        leg additionally capped by a max hold so it turns over fast.
        """
        if self.entry is None:
            return None
        if self.tier == "swing":
            stop, take, arm, trail = SWING_SL, SWING_TP, SWING_ARM, SWING_TRAIL
        else:
            stop, take, arm, trail = SCALP_SL, SCALP_TP, SCALP_ARM, SCALP_TRAIL
        if close <= self.entry * (1 - stop):
            return "stop-loss"
        if close >= self.entry * (1 + take):
            return "take-profit"
        if (
            self.peak is not None
            and self.peak >= self.entry * (1 + arm)
            and close <= self.peak * (1 - trail)
        ):
            return "trailing-stop"
        if self.tier == "scalp" and self.bars_held >= SCALP_MAX_HOLD:
            return "max-hold"
        return None

    def on_batch(self, state, batch):
        """Answer one batch: record the bar, then buy, sell, or hold."""
        close_raw = state.close(SYMBOL)
        if close_raw is None:
            return []
        close = close_raw / PRICE_SCALE
        self.closes.append(close)
        if state.warming_up:
            return []

        # Dip-event bookkeeping runs every bar, holding or flat.
        in_dip = self._in_dip()
        if not in_dip:
            self.event_active = False
            self.attempts = 0
        elif not self.event_active:
            self.event_active = True
            self.attempts = 0

        holding = state.positions.get(SYMBOL)
        if holding is not None and holding.qty > 0:
            if not self.in_position:
                # Just filled: the effective price paid, fees included,
                # is cost / qty (cost in quote units, qty in qty units).
                self.entry = holding.cost * 100.0 / holding.qty
                self.peak = self.entry
                self.tier = self.pending_tier or "scalp"
                self.bars_held = 0
                self.in_position = True
            self.bars_held += 1
            if close > self.peak:
                self.peak = close
            # A swing signal overrides a scalp position: sell the scalp
            # now; the swing buy is decided on the next bar, if the
            # signal is still true there.
            if (
                self.tier == "scalp"
                and self._swing_signal()
                and state.seq < NO_BUY_AFTER
            ):
                return self._sell(holding.qty)
            reason = self._exit_reason(close)
            if reason is None and state.seq >= FLATTEN_BAR and close < self.entry:
                reason = "late-flatten"
            if reason is not None:
                return self._sell(holding.qty)
            return []

        # Flat: clear position state, then look for an entry.
        self.in_position = False
        self.tier = None
        self.entry = None
        self.peak = None
        self.bars_held = 0
        self.pending_tier = None
        if state.seq >= NO_BUY_AFTER or self.attempts >= MAX_ATTEMPTS:
            return []
        if self._swing_signal():
            self.pending_tier = "swing"
            self.attempts += 1
            return [
                {
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": int(state.cash),
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            ]
        if self._scalp_signal():
            amount = min(SCALP_SIZE, int(state.cash))
            if amount >= 100 * QUOTE_PER_USDC:
                self.pending_tier = "scalp"
                self.attempts += 1
                return [
                    {
                        "side": "buy",
                        "symbol": SYMBOL,
                        "notional_quote_units": amount,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }
                ]
        return []

    def _sell(self, qty):
        """Sell the whole position in one order."""
        return [
            {
                "side": "sell",
                "symbol": SYMBOL,
                "qty": int(qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            }
        ]


def main():
    bot = CutLossBot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
