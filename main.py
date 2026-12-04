"""BTC Ledger bot (btc-ledger/v1): trend-following dip-leg trader.

Pure Python stdlib, integer math only (no floats, no randomness, no time,
no network): two runs on the same candles give byte-identical decisions.

Idea (following the dev leaderboard's winning pattern: "DP leg schedule" +
"trailing guard" + regime-aware, drawdown-controlled):
  * Regime filter: only buy when the fast MA is above the slow MA (uptrend
    of the asset quoted in BTC). In a downtrend the bot stays in BTC, whose
    score is 1.0 -- better than losing money in alts.
  * Legs: buy in legs of `entry_pct` of total holdings. Leg 1 on the trend
    signal (or on a dip from the trailing high, by `entry_mode`); extra legs
    when the price dips a further `dip_bps` below the last buy.
  * Trailing guard: sell everything when the close falls `trail_bps` below
    the peak close since entry; optional take-profit at `target_bps`.
  * Portfolio drawdown guard: if the bot's own simulated equity falls
    `dd_guard_bps` below its peak, sell everything (flat in BTC).
  * Flatten before the end (`flat_step`): no new buys, all positions sold,
    so the final forced sale cannot eat the score.
  * The bot simulates its own ledger exactly like the house engine
    (fills at the next candle's open, 0.3% fee, pending orders), so it
    always knows its BTC balance, positions and total holdings E.

Wire protocol (agent-fun/btc-ledger/v1): one JSON candle line in, one JSON
decision line out, lockstep, until stdin ends.

Backtest (practice window 1-4 Dec 2026, exact integer replay of the house
engine, verified against `makefun grade-local`): score 1,061,978,443,994
pBTC (final 1,098,800,141,743 pBTC, worst drawdown 33,510 ppm, 4 trades). Hold-BTC baseline is 1,000,000,000,000 pBTC; the kit momentum
baseline is 620,892,344,722 pBTC. On time-reversed and sign-flipped mirrors
of the practice window the bot makes no trades (score exactly 1.0).
"""
import json
import sys

PBTC_PER_BTC = 10 ** 12
START_PBTC = PBTC_PER_BTC
QTY_PER_UNIT = 10 ** 12
FEE_BPS = 30
BPS = 10_000
STEP_MS = 15 * 60_000
UNIVERSE = ("ETH", "SOL", "RAY")

DEFAULT_PARAMS = {
    "fast": 8,            # fast MA length (closes)
    "slow": 32,           # slow MA length (closes)
    "high_lookback": 24,  # trailing-high window for dip entries
    "dip_bps": 150,       # extra-leg dip below last buy (basis points)
    "trail_bps": 500,     # trailing stop below peak since entry (bps)
    "target_bps": 0,      # take-profit above entry (bps); 0 = disabled
    "entry_pct": 33,      # % of total holdings per buy leg (20..100)
    "max_legs": 3,        # max buy legs per asset per campaign
    "trend": True,        # require fast MA > slow MA to buy
    "entry_mode": "trend",  # "trend": leg 1 on MA uptrend; "dip": leg 1 on dip
    "dd_guard_bps": 10000,  # portfolio drawdown guard (bps); 10000 = off
    "flat_step": 285,     # from this step on: no buys, sell everything
    # (285, not 284: sweep2 5 Des — sell fills at step 286's open, still 2
    # steps of buffer before the forced sale; dev 1.061978 vs 1.055588 at
    # 284, same 4 trades, same 3.35% DD, identical halves/mirrors)
    "cooldown": 4,        # steps after a sell before rebuying the asset
    "exit_cross_mode": "never",  # "always" | "losers" (only when below entry) | "never"
    "margin_bps": 150,    # entry needs fast MA above slow MA by this margin
}


def _after_fee(x):
    return (x * (BPS - FEE_BPS)) // BPS


def _value(qty, price):
    return (qty * price) // QTY_PER_UNIT


class Bot:
    def __init__(self, params=None):
        self.p = dict(DEFAULT_PARAMS)
        if params:
            self.p.update(params)
        self.reset()

    def reset(self):
        self.btc = START_PBTC
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {}
        self.pending = {}   # asset -> (side, amount, t): buy amount=spend, sell amount=qty
        self.hist = {a: [] for a in UNIVERSE}
        self.peak_entry = {a: 0 for a in UNIVERSE}   # peak close since entry
        self.entry_close = {a: 0 for a in UNIVERSE}  # first fill price of campaign
        self.last_buy = {a: 0 for a in UNIVERSE}     # last buy fill price
        self.legs = {a: 0 for a in UNIVERSE}
        self.last_sell_step = {a: -10 ** 9 for a in UNIVERSE}
        self.peak_equity = START_PBTC

    # -- own-ledger simulation (mirrors the house engine) -----------------
    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += _value(q, self.latest[a])
        return e

    def _waiting_buys(self):
        return sum(amt for (side, amt, _t) in self.pending.values() if side == "buy")

    def _process_fill(self, asset, cd):
        """A pending order for this asset fills at this candle's open when
        this is the very next step; otherwise it was rejected (no candle)."""
        pend = self.pending.pop(asset, None)
        if pend is None:
            return
        side, amount, t = pend
        if cd["t"] != t + STEP_MS:
            return  # rejected: no candle at the next step; nothing changes
        if side == "buy":
            q = (_after_fee(amount) * QTY_PER_UNIT) // cd["o"]
            if q == 0:
                return  # rejected: zero qty
            self.btc -= amount
            self.qty[asset] += q
            if self.legs[asset] == 0:
                self.entry_close[asset] = cd["o"]
                self.peak_entry[asset] = cd["o"]
            self.peak_entry[asset] = max(self.peak_entry[asset], cd["o"])
            self.last_buy[asset] = cd["o"]
            self.legs[asset] += 1
        else:
            gross = _value(amount, cd["o"])
            self.btc += _after_fee(gross)
            self.qty[asset] -= amount
            if self.qty[asset] == 0:
                self.legs[asset] = 0
                self.peak_entry[asset] = 0
                self.entry_close[asset] = 0

    # -- indicators (integer math) -----------------------------------------
    def _ma(self, asset, n):
        h = self.hist[asset]
        if len(h) < n:
            return None
        return sum(h[-n:])

    def _trend_up(self, asset, margin_bps=0):
        """fast MA > slow MA (by margin_bps), compared as integer sums."""
        p = self.p
        f = self._ma(asset, p["fast"])
        s = self._ma(asset, p["slow"])
        if f is None or s is None:
            return False
        # f/fast_len > s/slow_len * (1 + margin/10000)
        return f * p["slow"] * BPS > s * p["fast"] * (BPS + margin_bps)

    def _trend_down(self, asset):
        """fast MA < slow MA (the trend-break exit)."""
        p = self.p
        f = self._ma(asset, p["fast"])
        s = self._ma(asset, p["slow"])
        if f is None or s is None:
            return False
        return f * p["slow"] < s * p["fast"]

    def _trailing_high(self, asset):
        h = self.hist[asset][-self.p["high_lookback"]:]
        return max(h) if h else 0

    # -- decisions ----------------------------------------------------------
    def decide(self, step, cd):
        p = self.p
        asset = cd["asset"]
        self._current_t = cd["t"]
        self._process_fill(asset, cd)
        self.latest[asset] = cd["c"]
        self.hist[asset].append(cd["c"])
        if self.qty[asset] > 0:
            self.peak_entry[asset] = max(self.peak_entry[asset], cd["c"])
        eq = self.equity()
        if eq > self.peak_equity:
            self.peak_equity = eq

        pending = self.pending.get(asset)
        holding = self.qty[asset] > 0

        # End of window: flatten, never buy.
        if step >= p["flat_step"]:
            if holding and pending is None:
                return self._sell(asset, step, 100)
            return {"action": "hold"}

        # Portfolio drawdown guard: sell everything.
        if holding and pending is None:
            if eq * BPS <= self.peak_equity * (BPS - p["dd_guard_bps"]):
                return self._sell(asset, step, 100)

        if holding and pending is None:
            # Trend-break exit: the uptrend that justified the buy is gone.
            # "losers": cut losing positions fast, let winners ride the
            # trailing stop (avoids whipsaw exits on uptrend pullbacks).
            if p["exit_cross_mode"] != "never" and self._trend_down(asset):
                if (p["exit_cross_mode"] == "always"
                        or cd["c"] < self.entry_close[asset]):
                    return self._sell(asset, step, 100)
            # Trailing stop.
            if cd["c"] * BPS <= self.peak_entry[asset] * (BPS - p["trail_bps"]):
                return self._sell(asset, step, 100)
            # Take-profit.
            if p["target_bps"] and cd["c"] * BPS >= self.entry_close[asset] * (BPS + p["target_bps"]):
                return self._sell(asset, step, 100)
            # Extra leg on a further dip below the last buy.
            if (self.legs[asset] < p["max_legs"]
                    and cd["c"] * BPS <= self.last_buy[asset] * (BPS - p["dip_bps"])):
                return self._buy(asset, step, p["entry_pct"])
            return {"action": "hold"}

        if not holding and pending is None:
            if step - self.last_sell_step[asset] < p["cooldown"]:
                return {"action": "hold"}
            if len(self.hist[asset]) < p["slow"]:
                return {"action": "hold"}
            if p["trend"] and not self._trend_up(asset, p["margin_bps"]):
                return {"action": "hold"}
            if p["entry_mode"] == "dip":
                hi = self._trailing_high(asset)
                if cd["c"] * BPS > hi * (BPS - p["dip_bps"]):
                    return {"action": "hold"}
            return self._buy(asset, step, p["entry_pct"])

        return {"action": "hold"}

    def _buy(self, asset, step, pct):
        want = (self.equity() * pct) // 100
        if want <= 0 or want > self.btc - self._waiting_buys():
            return {"action": "hold"}
        self.pending[asset] = ("buy", want, self.hist_t(asset))
        return {"action": "buy", "pct": pct}

    def _sell(self, asset, step, pct):
        want = (self.equity() * pct) // 100
        left = self.qty[asset]
        if left <= 0:
            return {"action": "hold"}
        q = (want * QTY_PER_UNIT) // self.latest[asset]
        if q == 0:
            return {"action": "hold"}
        self.pending[asset] = ("sell", left if q >= left else q, self.hist_t(asset))
        self.last_sell_step[asset] = step
        return {"action": "sell", "pct": pct}

    def hist_t(self, asset):
        # The t of the line being answered: kept by the caller in _current_t.
        return self._current_t


def parse_line(line):
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(c, dict):
        return None
    asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return None
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return None
    if len(open_) > 20 or len(close) > 20:
        return None
    return {"asset": asset, "t": t, "o": int(open_), "c": int(close)}


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    step = -1
    last_t = None
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        cd = parse_line(line)
        if cd is None:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        # Steps advance when t advances; lines of one step share the same t.
        if cd["t"] != last_t:
            step += 1
            last_t = cd["t"]
        bot._current_t = cd["t"]
        out.write(json.dumps(bot.decide(step, cd), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
