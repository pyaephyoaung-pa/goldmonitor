"""
Long / Short trade plans for Gold Monitor: entry, stop-loss and take-profits.

Two halves:

  1. levels(): where a stop and two targets would sit for either side, from
     how far gold normally moves in one trading day.

         unit = price * sigma * sqrt(TRADING_DAY_HOURS)
         SL   = SL_UNITS * unit away from the entry   (this distance is "1R")
         TP1  = 1.5R in the trade's favour, TP2 = 2R

     sigma is rangecast's EWMA of hourly returns, taken on the dollar price.
     A stop closer than the market's ordinary noise is hit by noise, so the
     distance widens in a jumpy week and narrows in a calm one.

  2. Tracked trades: /long and /short store a position, every monitor run
     checks it against spot (check()), and the chat that opened it hears once
     about TP1 and once when TP2 or the SL closes it. Paper records only: the
     bot places no orders and is no substitute for a stop at the broker. It
     sees one price every few minutes, so it can miss a touch and come back.

Which side? backtest.py replays these exact levels over two years of hourly
gold (its "Long / Short plans" table) for six ways of picking one. Five made
nothing. "Follow the move" (long while the TA reading is RISING or OVERBOUGHT,
short while DIPPING or OVERSOLD) did best, by target:

    1:1    won 55.0% of 516, average +0.12R, p = 0.002  passed, but one hour's
           delay cut it to +0.05R and a stop 25% closer to nothing
    1:1.5  won 39.6% of 356, average +0.08R, p = 0.10   not proven
    1:2    won 31.4% of 293, average +0.14R, p = 0.05   not proven

The owner chose 1:1.5 for the signal, so that is TP1 and what it trades. It is
shown to the owner only, marked experimental, and paper-traded live
(update_signal()), one trade at a time as in the replay. Its live record sits
next to it, and is the evidence that will count.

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
# TP1 is also the signal's only target. 1:1.5 is the owner's choice (2026-12-22).
TP_R = (1.5, 2.0)
# The replay closes a trade at the market after this long. A tracked trade
# has no time limit; this only bounds what the quoted rates describe.
MAX_HOLD_HOURS = 7 * 24

OZ_PER_LOT = 100              # XAU/USD standard contract; 0.01 lot = 1 oz
MIN_LOT = 0.01

MAX_OPEN_PER_USER = 5
CLOSED_KEEP = 50              # closed trades kept per chat; "totals" counts them all

# What backtest.py measured (Actions -> Backtest prints the rates line). Percent
# of entries, one per open hour, that reached the target / the stop first; the
# rest did neither within MAX_HOLD_HOURS. "signal" is the rule in signal_side().
BACKTEST = {"from": "2024-08-06", "to": "2026-12-22",
            "rates": {"long": {"tp1": [39, 56], "tp2": [32, 59]},
                      "short": {"tp1": [37, 58], "tp2": [29, 62]}},
            "signal": {"won": 40, "n": 356}}

# The signal's own paper trades live next to the chats' trades, under a key no
# Telegram chat id can be.
SIGNAL_KEY = "signal"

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


def lot_size(balance: float, risk_pct: float, distance: float) -> dict:
    """The position that loses at most risk_pct of balance at a stop
    `distance` dollars per ounce away.

    {"budget", "lots", "loss", "min_loss"}: lots is rounded DOWN to 0.01, so
    the loss never exceeds the budget, and is 0.0 when even 0.01 lot would.
    """
    budget = balance * risk_pct / 100
    min_loss = distance * OZ_PER_LOT * MIN_LOT
    # The epsilon keeps an exact fit (30 / 30) from flooring to one step less.
    steps = math.floor(budget / min_loss + 1e-9)
    return {"budget": budget, "lots": round(steps * MIN_LOT, 2),
            "loss": steps * min_loss, "min_loss": min_loss}


def signal_side(reading: str | None) -> str | None:
    """The side of the experimental signal for a TA reading, or None."""
    if reading in ("RISING", "OVERBOUGHT"):
        return "long"
    if reading in ("DIPPING", "OVERSOLD"):
        return "short"
    return None


# ── Tracked trades ──────────────────────────────────────────────
#
# A book is {"open": [trade], "closed": [trade], "totals": record} for one chat.
# "closed" holds the last CLOSED_KEEP; "totals" covers every trade. A trade is
# {"side", "entry", "sl", "tp1", "tp2", "opened"}; tp2 is None when there is a
# single target, and then tp1 closes it.

def new_trade(lv: dict, now: datetime, single: bool = False) -> dict:
    return {"side": lv["side"], "entry": lv["entry"], "sl": lv["sl"],
            "tp1": lv["tp1"], "tp2": None if single else lv.get("tp2"),
            "opened": now.isoformat()}


def result_r(trade: dict, price: float) -> float:
    """Profit at `price` in units of the trade's own risk."""
    risk = abs(trade["entry"] - trade["sl"])
    return profit(trade, price) / risk if risk else 0.0


def profit(trade: dict, price: float) -> float:
    """Dollars per ounce at `price`; negative is a loss."""
    return (price - trade["entry"]) * (1 if trade["side"] == "long" else -1)


def close(book: dict, trade: dict, how: str, price: float, now: datetime):
    """Move an open trade to the closed list."""
    book["open"] = [t for t in book.get("open", []) if t is not trade]
    trade.update(how=how, exit=round(price, 2), closed=now.isoformat(),
                 r=round(result_r(trade, price), 2))
    total = record(book) or {"n": 0, "won": 0, "total_r": 0.0}
    book["totals"] = {"n": total["n"] + 1, "won": total["won"] + (trade["r"] > 0),
                      "total_r": round(total["total_r"] + trade["r"], 2)}
    book["closed"] = (book.get("closed", []) + [trade])[-CLOSED_KEEP:]


def check(book: dict, price: float, now: datetime) -> list:
    """[(event, trade)] for levels `price` has reached; updates the book.

    event is "tp1" (the trade runs on to TP2), or "tp" / "sl", which close it.
    A target fills at its own price, a stop at the price seen: over a weekend
    gap that is where a real stop would have filled too.
    """
    out = []
    for trade in list(book.get("open", [])):
        sign = 1 if trade["side"] == "long" else -1
        last = trade["tp2"] if trade.get("tp2") else trade["tp1"]
        if sign * (price - trade["sl"]) <= 0:
            close(book, trade, "sl", price, now)
            out.append(("sl", trade))
        elif sign * (price - last) >= 0:
            close(book, trade, "tp", last, now)
            out.append(("tp", trade))
        elif trade.get("tp2") and not trade.get("tp1_at") \
                and sign * (price - trade["tp1"]) >= 0:
            trade["tp1_at"] = now.isoformat()
            out.append(("tp1", trade))
    return out


def record(book: dict | None) -> dict | None:
    """{"n", "won", "total_r"} over every closed trade, or None before the first.

    A book from before "totals" existed is counted from its closed list.
    """
    if (book or {}).get("totals"):
        return dict(book["totals"])
    closed = (book or {}).get("closed") or []
    if not closed:
        return None
    return {"n": len(closed), "won": sum(t["r"] > 0 for t in closed),
            "total_r": round(sum(t["r"] for t in closed), 2)}


def update_signal(book: dict, history: list, reading: str | None,
                  price: float, now: datetime) -> list:
    """Run the signal's paper trades one step: [(event, trade)].

    The replay's rules: one trade at a time to TP1 or the stop, closed at the
    market after MAX_HOLD_HOURS ("time"), and the next one opened ("open") as
    soon as there is a side. Nothing happens while the market is shut.
    """
    if not goldapi.market_should_be_open(now):
        return []
    out = check(book, price, now)
    for trade in list(book.get("open", [])):
        if now - datetime.fromisoformat(trade["opened"]) >= timedelta(hours=MAX_HOLD_HOURS):
            close(book, trade, "time", price, now)
            out.append(("time", trade))
    side = signal_side(reading)
    if side and not book.get("open"):
        both = plan(history, price)
        if both:
            trade = new_trade(both[side], now, single=True)
            book.setdefault("open", []).append(trade)
            out.append(("open", trade))
    return out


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
