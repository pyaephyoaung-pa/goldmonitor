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

Trend-aware variant (research, off in the bot until the backtest says so):
the same sigma and open hours, but the band's two sides are measured apart,
from past origins that were in the same 7-day trend as now. In an uptrend
that can read "+2.0% / -1.1%" instead of "±1.4%". Whether it beats the
centred band is backtest.py's job (trend_comparison), not an assumption.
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

# The trend a moment is in: the 7-day change in units of the sigma the
# market should have produced over the open hours in between.
TREND_LOOKBACK = 168
TREND_Z = 0.5
TRENDS = ("up", "side", "down")
# Past origins in the same trend needed before its own sides are used.
MIN_TREND = 100
# Each trend's (lower, upper) sides in sigma units, fitted on two years of
# hourly gold by backtest.py (it prints this line). The bot's 30 days are too
# few to measure them itself: that variant failed the backtest. Fitted
# 2026-11-30 on 2024-07-10 to 2026-11-30; on those 743 evenings the band held
# 81.2% (9.0% below, 9.8% above) and beat the centred one at p = 0.002.
# Re-run Actions -> Backtest now and then and paste its new line here.
TREND_SIDES = {"up": (-1.268, 1.62), "side": (-1.08, 1.093), "down": (-1.455, 1.498)}
# The last day of the history TREND_SIDES was fitted on (Bangkok). Evenings
# after it are out of sample for the sides; monthly_report.py replays them on
# a row of their own. Change it together with TREND_SIDES on every refit.
TREND_SIDES_FITTED_TO = "2026-11-30"
# What the bot shows: None for the centred band, or the sides above.
BOT_TREND = TREND_SIDES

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


def outcomes(rows: list, sigmas: list, hours: int = HORIZON_HOURS) -> list:
    """(index, signed standardised outcome) for every past origin with a fair
    outcome: log(after / price) / (sigma * sqrt(open hours))."""
    timeline = ([t for t, _ in rows], [p for _, p in rows])
    out = []
    for i, ((t, p), sigma) in enumerate(zip(rows, sigmas)):
        if sigma is None:
            continue
        after, status = predictor._outcome_price(timeline, t, hours)
        if status != "ok":
            continue
        m = open_hours(t, hours)
        if m == 0:
            continue
        out.append((i, math.log(after / p) / (sigma * math.sqrt(m))))
    return out


def calibrate(rows: list, sigmas: list, hours: int = HORIZON_HOURS,
              coverage: float = COVERAGE, signed: list | None = None) -> tuple:
    """(k, n): the `coverage` quantile of |standardised outcome| over every
    past origin with a fair outcome, and how many there were. (NORMAL_K, n)
    when n is below MIN_CALIBRATION."""
    if signed is None:
        signed = outcomes(rows, sigmas, hours)
    z = [abs(v) for _, v in signed]
    if len(z) < MIN_CALIBRATION:
        return NORMAL_K, len(z)
    return _quantile(z, coverage), len(z)


def trends(rows: list, sigmas: list, lookback: int = TREND_LOOKBACK) -> list:
    """"up", "side" or "down" for each row, or None where it can't be told.

    The change since the point nearest `lookback` hours earlier, divided by
    sigma * sqrt(open hours in between): beyond +-TREND_Z it is a trend.
    Scaling by sigma keeps a 1% week from counting as a trend in a jumpy
    market and as nothing in a calm one.
    """
    times = [t for t, _ in rows]
    window = timedelta(hours=lookback)
    tolerance = max(predictor.TREND_MIN_TOLERANCE, window * predictor.TREND_TOLERANCE)
    out = []
    for i, ((t, p), sigma) in enumerate(zip(rows, sigmas)):
        j = predictor._point_near(times, t - window, tolerance)
        if sigma is None or j is None or j >= i:
            out.append(None)
            continue
        span = round((t - times[j]).total_seconds() / 3600)
        m = open_hours(times[j], span)
        if m == 0:
            out.append("side")
            continue
        z = math.log(p / rows[j][1]) / (sigma * math.sqrt(m))
        out.append("up" if z >= TREND_Z else "down" if z <= -TREND_Z else "side")
    return out


def sides(values: list, coverage: float = COVERAGE) -> tuple:
    """(lower, upper) quantiles of signed outcomes leaving (1 - coverage) / 2
    out on each side, widened if need be so the band contains today's price."""
    tail = (1 - coverage) / 2
    return min(0.0, _quantile(values, tail)), max(0.0, _quantile(values, 1 - tail))


def forecast(history: list, hours: int = HORIZON_HOURS,
             coverage: float = COVERAGE, now: datetime | None = None,
             trend=None) -> dict | None:
    """The range for the next `hours`, or None if there isn't enough data.

    {"low", "high", "price", "pct", "hours", "coverage", "k", "calibrated",
     "open_hours"}. pct is the half-width in percent. With the market shut
    for the whole window there is nothing to forecast: {"closed": True}.

    trend: None for the centred band. "window" measures each side from the
    history's own origins in the current trend. A dict {trend: (lower,
    upper)} supplies the sides (backtest.py builds one from longer history).
    Either way the result gains "trend", "up_pct" and "down_pct"; it falls
    back to the centred band when the trend can't be told or has fewer than
    MIN_TREND past origins.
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
    signed = outcomes(rows, sigmas, hours)
    k, n = calibrate(rows, sigmas, hours, coverage, signed)
    scale = sigma * math.sqrt(m)
    lo_z, hi_z, regime = -k, k, None
    if trend is not None:
        labels = trends(rows, sigmas)
        regime = labels[-1]
        found = None
        if regime is not None and isinstance(trend, dict):
            found = trend.get(regime)
        elif regime is not None and trend == "window":
            same = [v for i, v in signed if labels[i] == regime]
            if len(same) >= MIN_TREND:
                found = sides(same, coverage)
        if found:
            lo_z, hi_z = found
        else:
            regime = None
    out = {
        "price": price,
        "low": round(price * math.exp(lo_z * scale), 2),
        "high": round(price * math.exp(hi_z * scale), 2),
        "pct": round((math.exp(k * scale) - 1) * 100, 2),
        "hours": hours,
        "coverage": coverage,
        "k": round(k, 3),
        "calibrated": n >= MIN_CALIBRATION,
        "open_hours": m,
    }
    # The same band in dollars per ounce, from spot at the same moment. The
    # band is a move in percent, so it scales across; it is graded in baht.
    last = predictor.priced_points(history)
    usd = last[-1].get("usd_oz") if last and last[-1].get("thb_gram") == price else None
    if usd:
        out.update(usd_oz=usd, usd_low=round(usd * out["low"] / price, 2),
                   usd_high=round(usd * out["high"] / price, 2))
    if regime is not None:
        out.update(trend=regime,
                   up_pct=round((math.exp(hi_z * scale) - 1) * 100, 2),
                   down_pct=round((1 - math.exp(lo_z * scale)) * 100, 2))
    return out


# ── Keeping score ───────────────────────────────────────────────

def record(model_data: dict, rng: dict | None, now_iso: str) -> bool:
    """Store tonight's range to be graded later. True if stored."""
    if not rng or rng.get("closed"):
        return False
    log = model_data.setdefault("ranges", [])
    # width_pct: the whole band in percent of the price, so the record shows
    # how wide a band was needed to hold, not only whether it held.
    width = (rng["high"] - rng["low"]) / rng["price"] * 100 if rng["price"] else None
    log.append({"ts": now_iso, "hours": rng["hours"], "price_at": rng["price"],
                "low": rng["low"], "high": rng["high"],
                "width_pct": None if width is None else round(width, 3),
                "coverage": rng["coverage"], "resolved": False})
    if rng.get("trend"):
        log[-1]["trend"] = rng["trend"]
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
        # Which side a miss fell on: a trend band that keeps missing on one
        # side is leaning the wrong way, and "held" alone cannot show that.
        r["miss"] = "below" if after < r["low"] else "above" if after > r["high"] else None
    return changed


def miss_side(r: dict) -> str | None:
    """"below", "above" or None for a graded range, also one graded before
    the record kept "miss"."""
    if r.get("miss") in ("below", "above"):
        return r["miss"]
    after = r.get("actual")
    if after is None:
        return None
    return "below" if after < r["low"] else "above" if after > r["high"] else None


def track(model_data: dict) -> dict | None:
    """The graded record, or None below MIN_TRACK.

    {"n", "inside", "rate", "below", "above", "mean_width", "by_trend"}: rate
    in whole percent, mean_width the average whole band in percent (None if
    no graded range stored it), by_trend {trend: {"n", "inside", "rate"}} with
    "centred" for evenings the band could not tell the trend.
    """
    graded = [r for r in model_data.get("ranges") or []
              if r.get("resolved") and not r.get("void") and "inside" in r]
    if len(graded) < MIN_TRACK:
        return None
    inside = sum(1 for r in graded if r["inside"])
    sides = [miss_side(r) for r in graded]
    widths = [r["width_pct"] for r in graded if isinstance(r.get("width_pct"), (int, float))]
    by_trend = {}
    for r in graded:
        s = by_trend.setdefault(r.get("trend") or "centred", {"n": 0, "inside": 0})
        s["n"] += 1
        s["inside"] += bool(r["inside"])
    for s in by_trend.values():
        s["rate"] = round(s["inside"] / s["n"] * 100)
    return {"n": len(graded), "inside": inside,
            "rate": round(inside / len(graded) * 100),
            "below": sides.count("below"), "above": sides.count("above"),
            "mean_width": round(sum(widths) / len(widths), 2) if widths else None,
            "by_trend": by_trend}


def format_block(rng: dict | None, record_: dict | None, lang: str | None = None) -> str:
    """The range line, plus its record once there is one. "" if no range."""
    if not rng or rng.get("closed"):
        return ""
    cov = round(rng["coverage"] * 100)
    if rng.get("usd_low") and rng.get("usd_high"):
        low, high = f"${rng['usd_low']:,.0f}", f"${rng['usd_high']:,.0f}/oz"
    else:
        low, high = f"฿{rng['low']:,.0f}", f"฿{rng['high']:,.0f}"
    if rng.get("trend"):
        text = i18n.t("range.line_trend", lang, h=rng["hours"], cov=cov,
                      low=low, high=high, up=rng["up_pct"],
                      down=rng["down_pct"],
                      trend=i18n.t(f"range.trend_{rng['trend']}", lang))
    else:
        text = i18n.t("range.line", lang, h=rng["hours"], cov=cov,
                      low=low, high=high, pct=rng["pct"])
    if record_:
        text += i18n.t("range.track", lang, inside=record_["inside"],
                       n=record_["n"], rate=record_["rate"], cov=cov)
    return text
