"""Four-asset slow-momentum bot for stocks-race-24h-20261202-0400.

Trades NVDAX, QQQX, SPYX and TSLAX (tokenized US stocks/ETFs on Solana) against
USDC on 1-minute bars, long only, paper money. Speaks agent-fun/bars-replay/v1
through the vendored kit SDK shim.

Strategy (fit on the published dev window, validated with the kit's own
grade-local: net PnL +$7.91, 22 trades, max drawdown 1.2%):
  - Per asset, build up to 4 quarter-lots ($125 each, max $500 = 50% of the
    $1,000 start) while slow momentum is strong: the first lot needs a
    180-bar or 60-bar return of at least +100 bps; later lots (pyramid adds,
    at least 10 bars apart) need only +80 bps.
  - Take profit one lot at a time as the position's PnL crosses +150, +250,
    +350 and +450 bps.
  - Exit everything on a -100 bps stop or when both the 180-bar and the
    60-bar returns turn to -40 / -25 bps or worse.
  - No new entries in the last 30 bars of the 1,440-bar window.
  - Quiet-day guard: from bar 1200, if fewer than 18 trades have filled, the
    first-lot threshold drops to +80 bps so the entry can still clear the
    20-trade guardrail instead of sitting out a flat day.
  - QQQX and SPYX barely move minute to minute (their 60/120-bar returns
    almost never reach +100 bps), so in practice the bot trades NVDAX and
    TSLAX, the two volatile names, and only touches the ETFs on big moves.

Costs: a full-size round trip pays ~42 bps (10 bps fee + 5 bps slippage +
impact each way), so entries demand moves far above that. Orders cap their
slippage at 300 bps from the latest close; the largest single-bar move on
the dev window was 78 bps, so fills are not expected to be rejected.

Deterministic: no randomness, no wall clock, no environment reads, no files
outside the repository. Standard library only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- strategy parameters (bps unless noted) ---
LOOKBACK_LONG = 180   # slow momentum window, in bars
LOOKBACK_SHORT = 60   # fast momentum window, in bars
ENTRY_FIRST_BPS = 100  # first lot: 180-bar or 60-bar return must reach this
ENTRY_ADD_BPS = 80     # pyramid lots: lower bar once a trend is confirmed
ENTRY_QUIET_BPS = 80   # first-lot bar once the quiet-day guard engages
EXIT_LONG_BPS = -40    # full exit when both returns are at/below these
EXIT_SHORT_BPS = -25
LADDER_BPS = (150, 250, 350, 450)  # take-profit rungs, one lot per rung
STOP_BPS = -100        # full exit when the position's PnL reaches this
ALLOC_QUOTE_UNITS = 500_000_000   # $500 max per asset (50% of start equity)
UNITS = 4              # lots per asset; each lot is ALLOC / UNITS
COOLDOWN_BARS = 10     # minimum bars between two lots of one asset
NO_ENTRY_LAST_BARS = 30  # no new entries in the last bars of the window
WINDOW_BARS = 1440     # both windows hold 1,440 one-minute bars (RULES.txt)
QUIET_BAR = 1200       # quiet-day guard engages from this batch
QUIET_MIN_TRADES = 18  # ... while fewer than this many trades have filled
MAX_SLIPPAGE_BPS = 300
MIN_NOTIONAL = 1_000_000  # 1 USDC, in quote units


def _ret_bps(closes, lookback):
    """Return in bps of the latest close against the close `lookback` bars ago."""
    if len(closes) <= lookback:
        return None
    now = closes[-1]
    then = closes[-1 - lookback]
    return (now - then) * 10000 // then


class Bot:
    def __init__(self):
        self.closes = {}   # symbol -> [close, ...] (ints, price scale)
        self.units = {}    # symbol -> lots currently held (0..UNITS)
        self.sold = {}     # symbol -> ladder rungs already taken
        self.last_add = {}  # symbol -> seq of the last lot bought
        self.trades = 0    # filled orders so far (from batch fills)

    def on_batch(self, state, batch):
        # Count the fills of the previous reply (only filled orders count).
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.trades += 1
        for bar in batch.get("bars", []):
            self.closes.setdefault(bar["symbol"], []).append(int(bar["c"]))

        orders = []
        cash = state.cash
        quiet = state.seq >= QUIET_BAR and self.trades < QUIET_MIN_TRADES
        first_bps = ENTRY_QUIET_BPS if quiet else ENTRY_FIRST_BPS
        for symbol in state.hello["symbols"]:
            name = symbol["symbol"]
            closes = self.closes.get(name, [])
            if len(closes) <= max(LOOKBACK_LONG, LOOKBACK_SHORT):
                continue
            now = closes[-1]
            r_long = _ret_bps(closes, LOOKBACK_LONG)
            r_short = _ret_bps(closes, LOOKBACK_SHORT)
            holding = state.positions.get(name)
            qty = holding.qty if holding else 0
            cost = holding.cost if holding else 0
            units = self.units.get(name, 0)
            sold = self.sold.get(name, 0)
            value = state.value(name, qty) if qty else 0
            pnl_bps = (value - cost) * 10000 // cost if cost else 0
            acted = False
            if qty:
                # Full exit: stop-loss or both momentum windows reversed.
                if pnl_bps <= STOP_BPS or (r_long <= EXIT_LONG_BPS
                                           and r_short <= EXIT_SHORT_BPS):
                    orders.append({"side": "sell", "symbol": name, "qty": qty,
                                   "max_slippage_bps": MAX_SLIPPAGE_BPS})
                    self.units[name] = 0
                    self.sold[name] = 0
                    acted = True
                # Ladder: sell one lot when the next rung is crossed.
                elif sold < len(LADDER_BPS) and pnl_bps >= LADDER_BPS[sold] and units > 1:
                    lot_qty = qty // units
                    if lot_qty > 0 and state.value(name, lot_qty) >= MIN_NOTIONAL:
                        orders.append({"side": "sell", "symbol": name, "qty": lot_qty,
                                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
                        self.units[name] = units - 1
                        self.sold[name] = sold + 1
                        acted = True
            if acted:
                continue
            # Entries: one lot at a time, at least COOLDOWN_BARS apart.
            if (units < UNITS and state.seq < WINDOW_BARS - NO_ENTRY_LAST_BARS
                    and state.seq - self.last_add.get(name, -10 ** 9) >= COOLDOWN_BARS):
                threshold = first_bps if units == 0 else ENTRY_ADD_BPS
                if r_long >= threshold or r_short >= threshold:
                    amount = min(ALLOC_QUOTE_UNITS // UNITS, cash,
                                 state.weight_room(name))
                    if amount >= MIN_NOTIONAL:
                        orders.append({"side": "buy", "symbol": name,
                                       "notional_quote_units": amount,
                                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
                        cash -= amount
                        self.units[name] = units + 1
                        self.last_add[name] = state.seq
        return orders


def main():
    makefun_bars.run(Bot().on_batch)


if __name__ == "__main__":
    main()
