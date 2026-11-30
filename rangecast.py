"""
Expected-range forecast for Gold Monitor.

The direction of gold over the next day is close to a coin flip, and the
models say so (predictor.edge_significance). How FAR it is likely to move is
a different question with a better answer: volatility clusters, so a calm
week tends to stay calm and a jumpy one stays jumpy. This module turns that
into a plain statement:

    "Next 24h likely range (80%): ฿3,050 – ฿3,120 (±1.1%)"

and then keeps score of it. Every evening's range is recorded, graded once
it matures, and the share that held is shown next to the next one, so the
80% is a claim the bot checks in public, the way /predict shows its hit-rate.

How the band is built (all stdlib, from the stored history alone):

  1. sigma: an EWMA (RiskMetrics, lambda 0.94) of hourly returns, counting
     only hours the market was open. Weekend repeats aren't zero-volatility
     hours, they're no hours at all.
  2. open hours: how many market hours the next `hours` contain. A Friday
     evening's 24h holds about 5, a Tuesday's 23, and the band says so.
  3. k: how many sigma * sqrt(open hours) the price actually travelled. It is
     taken from the history itself, as the COVERAGE quantile of past
     standardised outcomes, not assumed from a normal curve: gold's tails are
     fatter than that. Until there are enough past outcomes it falls back to
     the normal value.

    band = price * exp(± k * sigma * sqrt(open hours))

It says nothing about direction and is centred on today's price.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import goldapi
import i18n
import predictor

HORIZON_HOURS = 24
COVERAGE = 0.80
# 80% two-sided under a normal curve: the fallback until k can be measured.
NORMAL_K = 1.2816

EWMA_LAMBDA = 0.94
# Hourly returns needed before sigma is trusted.
MIN_RETURNS = 48
# Past outcomes needed before k is measured instead of assumed.
MIN_CALIBRATION = 100

RANGE_LOG_CAP = 120   # about four months of evenings
# Ranges graded before the stored record is shown next to a new one.
MIN_TRACK = 5


def _rows(history: list) -> list:
    """(time, price) of the priced, timezone-aware points, in time order."""
    times, prices = predictor._timeline(history)
    return list(zip(times, prices))


def ewma_sigmas(rows: list) -> list:
    """EWMA sigma (log-return per open hour) known at each row, or None.

    The value at row i uses only returns up to and including row i.
    """
    out, var, n = [], 0.0, 0
    for i, (t, p) in enumerate(rows):
        if i and goldapi.market_should_be_open(t):
            prev = rows[i - 1][1]
            if prev and p:
                r = math.log(p / prev)
                var = r * r if n == 0 else EWMA_LAMBDA * var + (1 - EWMA_LAMBDA) * r * r
                n += 1
        out.append(math.sqrt(var) if n >= MIN_RETURNS and var > 0 else None)
    return out


@lru_cache(maxsize=4096)
def _open_at(epoch_hour: int, minute: int) -> bool:
    t = datetime.fromtimestamp(epoch_hour * 3600 + minute * 60, tz=timezone.utc)
    return goldapi.market_should_be_open(t)


def open_hours(t0: datetime, hours: int = HORIZON_HOURS) -> int:
    """Market hours in (t0, t0 + hours], counted hour by hour.

    Calibration asks this for every stored hour, 24 times over, so the open
    check is cached by hour.
    """
    ts = int(t0.timestamp())
    base, minute = divmod(ts // 60, 60)
    return sum(_open_at(base + h, minute) for h in range(1, hours + 1))


def _quantile(values: list, q: float) -> float:
    s = sorted(values)
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def calibrate(rows: list, sigmas: list, hours: int = HORIZON_HOURS,
              coverage: float = COVERAGE) -> tuple:
    """(k, n): the `coverage` quantile of |standardised outcome| over every
    past origin with a fair outcome, and how many there were. (NORMAL_K, n)
    when n is below MIN_CALIBRATION."""
    timeline = ([t for t, _ in rows], [p for _, p in rows])
    z = []
    for (t, p), sigma in zip(rows, sigmas):
        if sigma is None:
            continue
        after, status = predictor._outcome_price(timeline, t, hours)
        if status != "ok":
            continue
        m = open_hours(t, hours)
        if m == 0:
            continue
        z.append(abs(math.log(after / p)) / (sigma * math.sqrt(m)))
    if len(z) < MIN_CALIBRATION:
        return NORMAL_K, len(z)
    return _quantile(z, coverage), len(z)


def forecast(history: list, hours: int = HORIZON_HOURS,
             coverage: float = COVERAGE, now: datetime | None = None) -> dict | None:
    """The range for the next `hours`, or None if there isn't enough data.

    {"low", "high", "price", "pct", "hours", "coverage", "k", "calibrated",
     "open_hours"}. pct is the half-width in percent. With the market shut
    for the whole window there is nothing to forecast: {"closed": True}.
    """
    rows = _rows(history)
    if not rows:
        return None
    sigmas = ewma_sigmas(rows)
    sigma = sigmas[-1]
    if sigma is None:
        return None
    t0, price = rows[-1]
    m = open_hours(now or t0, hours)
    if m == 0:
        return {"closed": True, "hours": hours}
    k, n = calibrate(rows, sigmas, hours, coverage)
    half = k * sigma * math.sqrt(m)
    return {
        "price": price,
        "low": round(price * math.exp(-half), 2),
        "high": round(price * math.exp(half), 2),
        "pct": round((math.exp(half) - 1) * 100, 2),
        "hours": hours,
        "coverage": coverage,
        "k": round(k, 3),
        "calibrated": n >= MIN_CALIBRATION,
        "open_hours": m,
    }


# ── Keeping score ───────────────────────────────────────────────

def record(model_data: dict, rng: dict | None, now_iso: str) -> bool:
    """Store tonight's range to be graded later. True if stored."""
    if not rng or rng.get("closed"):
        return False
    log = model_data.setdefault("ranges", [])
    log.append({"ts": now_iso, "hours": rng["hours"], "price_at": rng["price"],
                "low": rng["low"], "high": rng["high"],
                "coverage": rng["coverage"], "resolved": False})
    model_data["ranges"] = log[-RANGE_LOG_CAP:]
    return True


def resolve(model_data: dict, history: list) -> bool:
    """Grade matured ranges against the price `hours` later. True if changed.

    Graded like the direction calls (predictor._outcome_price): a data gap
    past the target voids the range rather than scoring it against a much
    later price.
    """
    log = model_data.get("ranges") or []
    if not log or not history:
        return False
    timeline = predictor._timeline(history)
    if not timeline[0]:
        return False
    changed = False
    for r in log:
        if r.get("resolved"):
            continue
        try:
            t0 = datetime.fromisoformat(r["ts"])
        except (KeyError, ValueError, TypeError):
            r.update(resolved=True, void=True)
            changed = True
            continue
        after, status = predictor._outcome_price(timeline, t0, r.get("hours", HORIZON_HOURS))
        if status == "pending":
            continue
        r["resolved"] = True
        changed = True
        if status == "void":
            r["void"] = True
            continue
        r["actual"] = after
        r["inside"] = r["low"] <= after <= r["high"]
    return changed


def track(model_data: dict) -> dict | None:
    """{"n", "inside", "rate"} over graded ranges, or None below MIN_TRACK."""
    graded = [r for r in model_data.get("ranges") or []
              if r.get("resolved") and not r.get("void") and "inside" in r]
    if len(graded) < MIN_TRACK:
        return None
    inside = sum(1 for r in graded if r["inside"])
    return {"n": len(graded), "inside": inside,
            "rate": round(inside / len(graded) * 100)}


def format_block(rng: dict | None, record_: dict | None, lang: str | None = None) -> str:
    """The range line, plus its record once there is one. "" if no range."""
    if not rng or rng.get("closed"):
        return ""
    cov = round(rng["coverage"] * 100)
    text = i18n.t("range.line", lang, h=rng["hours"], cov=cov,
                  low=rng["low"], high=rng["high"], pct=rng["pct"])
    if record_:
        text += i18n.t("range.track", lang, inside=record_["inside"],
                       n=record_["n"], rate=record_["rate"], cov=cov)
    return text
