"""
Long / Short trade plans for Gold Monitor: entry, stop-loss and take-profits.

Two halves:

  1. levels(): where a stop and two targets would sit for either side, from
     how far gold normally moves in one trading day.

         unit = price * sigma * sqrt(TRADING_DAY_HOURS)
         SL   = SL_UNITS * unit away from the entry   (this distance is "1R")
         TP1  = 1R in the trade's favour, TP2 = 2R

     sigma is rangecast's EWMA of hourly returns, taken on the dollar price.
     A stop closer than the market's ordinary noise is hit by noise, so the
     distance widens in a jumpy week and narrows in a calm one.

  2. Tracked trades: /long and /short store a position, every monitor run
     checks it against spot (check()), and the chat that opened it hears once
     about TP1 and once when TP2 or the SL closes it. Paper records only: the
     bot places no orders and is no substitute for a stop at the broker. It
     sees one price every few minutes, so it can miss a touch and come back.

What this does NOT do is predict the side. backtest.py replays these exact
levels over two years of hourly gold (its "Long / Short plans" table) for
several ways of picking a side. BACKTEST below holds what it measured, and
/signal quotes it.

All stdlib: this is on the webhook's import path.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

import goldapi
import predictor
import rangecast

SIDES = ("long", "short")

# Gold trades 23 hours a day. Fixed, not "the next 24h", so a plan drawn on a
# Saturday is not sized for the two market hours left before Monday.
TRADING_DAY_HOURS = 23
SL_UNITS = 1.0
TP_R = (1.0, 2.0)
# The replay closes a trade at the market after this long. A tracked trade
# has no time limit; this only bounds what the quoted rates describe.
MAX_HOLD_HOURS = 7 * 24

OZ_PER_LOT = 100              # XAU/USD standard contract; 0.01 lot = 1 oz

MAX_OPEN_PER_USER = 5
CLOSED_KEEP = 50              # closed trades kept per chat for the record

# A typed entry, stop or target further than this from spot is a typo.
MAX_DISTANCE = 0.25


def usd_rows(history: list) -> list:
    """(time, usd_oz) of the points that carry a spot price, in time order."""
    rows = []
    for h in predictor.priced_points(history):
        t = predictor._entry_time(h)
        if h.get("usd_oz") and t is not None and t.tzinfo is not None:
            rows.append((t, h["usd_oz"]))
    rows.sort(key=lambda r: r[0])
    return rows


def risk_unit(price: float, sigma: float) -> float:
    """One ordinary trading day's move, in dollars per ounce."""
    return price * sigma * math.sqrt(TRADING_DAY_HOURS)


def levels(side: str, entry: float, unit: float) -> dict:
    """{"side", "entry", "sl", "tp1", "tp2", "risk"} for one side."""
    sign = 1 if side == "long" else -1
    risk = SL_UNITS * unit
    return {"side": side, "entry": round(entry, 2), "risk": round(risk, 2),
            "sl": round(entry - sign * risk, 2),
            "tp1": round(entry + sign * TP_R[0] * risk, 2),
            "tp2": round(entry + sign * TP_R[1] * risk, 2)}


def plan(history: list, price: float | None = None) -> dict | None:
    """Both sides' levels at `price` (default: the newest stored spot).

    {"price", "unit", "trend", "long", "short"}, or None without enough
    history. trend is the 7-day one the range forecast uses: "up", "side",
    "down" or None.
    """
    rows = usd_rows(history)
    if not rows:
        return None
    sigmas = rangecast.ewma_sigmas(rows)
    if not sigmas[-1]:
        return None
    price = price or rows[-1][1]
    unit = risk_unit(price, sigmas[-1])
    return {"price": price, "unit": unit,
            "trend": rangecast.trends(rows, sigmas)[-1],
            **{side: levels(side, price, unit) for side in SIDES}}


# ── Replaying a trade (backtest.py) ─────────────────────────────

def replay(bars: list, i: int, lv: dict, target: str,
           max_hold: int = MAX_HOLD_HOURS) -> tuple | None:
    """(outcome, R, exit index) of entering at bar i's close.

    bars: (time, close, high, low). outcome is "tp", "sl" or "time" (closed
    at the market after max_hold hours). A bar that touches both levels
    counts as the stop: which came first is unknown, and guessing the good
    one is how backtests flatter themselves. A bar that OPENS beyond the stop
    (approximated by its better extreme) fills there, not at the stop. None
    if the history ends first.
    """
    t0 = bars[i][0]
    sign = 1 if lv["side"] == "long" else -1
    entry, sl, tp, risk = lv["entry"], lv["sl"], lv[target], lv["risk"]
    for j in range(i + 1, len(bars)):
        t, close, high, low = bars[j]
        if goldapi.market_should_be_open(t):
            worst, best = (low, high) if sign > 0 else (high, low)
            if sign * (worst - sl) <= 0:
                fill = best if sign * (best - sl) < 0 else sl
                return "sl", sign * (fill - entry) / risk, j
            if sign * (best - tp) >= 0:
                return "tp", sign * (tp - entry) / risk, j
        if t - t0 >= timedelta(hours=max_hold):
            return "time", sign * (close - entry) / risk, j
    return None
