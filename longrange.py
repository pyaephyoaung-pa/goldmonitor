"""
Longer-horizon ranges for Gold Monitor: 1 week, 1, 3 and 6 months.

rangecast.py answers "how far might gold move in the next 24 hours". This
module answers the same question for a week and for 1, 3 and 6 months. The
Gist holds only about 30 days of 5-minute prices, far too little for that,
so it works from gold's daily closes since 2000 (Yahoo GC=F), fetched once
a night.

Like rangecast it is a WIDTH, not a direction: "in 8 of 10 past cases the
price ended up inside this band". It never says which side gold will take,
and it feeds no signal, alert or model.

How a band is built (stdlib only):

  1. sigma: for the months, the standard deviation of the last VOL_DAYS
     daily log returns. Two years, not a short EWMA: over months,
     volatility drifts back toward its average, and a short window
     over-reacts to a calm or a wild fortnight. A week is the other way
     round: it is mostly made of the volatility of the moment, so it uses
     an EWMA (lambda EWMA_LAMBDA) of daily returns. With the two-year sd a
     weekly band held 82.8% on 2004-2014 and 78.0% on 2015-2026; with the
     EWMA it held 80.8% and 79.6%.
  2. z: every past h-day move, divided by the sigma known on its first day
     times sqrt(h). The band's two sides are quantiles of these, so gold's
     fat tails and its long upward drift are measured, not assumed.

    band = price * exp(quantile(z, a) * sigma_now * sqrt(h)),
           price * exp(quantile(z, 1 - a) * sigma_now * sqrt(h))

Why the three horizons use different quantiles (NOMINAL below)

A plain 80% band held 79% of the time at 1 month, but only about 72% at 3
months and 66% at 6. Over months gold trends for long stretches, so the past
spread of moves understates the next one. Wider quantiles were picked on
2004-2014 only and then checked on 2015-2026, which they had not seen:

    1 week    80% quantiles -> held 79.6% (2015-2026, EWMA sigma)
    1 month   80% quantiles -> held 78.6%
    3 months  85% quantiles -> held 79.9%
    6 months  90% quantiles -> held 83.5% (about 23 independent windows)

The bot does not just repeat those numbers. Every night it replays the whole
history walk-forward, each band built only from moves that had finished by
its own start, and shows the share that held next to each band. A 6-month
band takes six months to grade once, so that replay is the only record it
can have for a long time.
"""

from __future__ import annotations

import bisect
import math
from datetime import datetime, timezone

import requests

import i18n
import predictor

VERSION = 1

SYMBOL = "GC=F"
YAHOO_URL = f"https://query1.finance.yahoo.com/v8/finance/chart/{SYMBOL}"
START_TS = 946684800             # 2000-01-01; Yahoo's GC=F starts in Aug 2000
REQUEST_TIMEOUT = 20
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; GoldMonitor/1.0)"}

TARGET = 0.80                    # the share each band aims to hold
VOL_DAYS = 504                   # two years of daily returns
EWMA_LAMBDA = 0.94               # the weekly band's sigma (RiskMetrics)
MIN_CLOSES = VOL_DAYS + 200      # below this there is nothing honest to say
MIN_PAST = 300                   # past outcomes before a replayed band counts

# (key, trading days, two-sided quantile level, sigma). See the module
# docstring for why the longer horizons need wider quantiles to hold TARGET
# and why the week uses the EWMA sigma.
HORIZONS = (
    ("1w", 5, 0.80, "ewma"),
    ("1m", 21, 0.80, "sd"),
    ("3m", 63, 0.85, "sd"),
    ("6m", 126, 0.90, "sd"),
)

# Older than this and the band is not shown: sigma moves slowly, but a week
# without a refresh means the nightly fetch is broken.
MAX_AGE_DAYS = 7


def fetch_daily_closes() -> list:
    """[(unix_ts, close), ...] oldest first, or [] on any failure."""
    try:
        r = requests.get(
            YAHOO_URL,
            params={"interval": "1d", "period1": START_TS,
                    "period2": int(datetime.now(timezone.utc).timestamp())},
            headers=_HEADERS, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        result = r.json()["chart"]["result"][0]
        stamps = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
    except Exception as e:  # noqa: BLE001
        print(f"[longrange] daily fetch failed: {e}")
        return []
    return [(int(t), float(c)) for t, c in zip(stamps, closes)
            if c is not None and c > 0]


def rolling_sigmas(prices: list, n: int = VOL_DAYS) -> list:
    """Sample sd of the n daily log returns before each day, or None."""
    rets = [math.log(b / a) for a, b in zip(prices, prices[1:])]
    out = [None] * len(prices)
    s = s2 = 0.0
    for i in range(1, len(prices)):
        x = rets[i - 1]
        s += x
        s2 += x * x
        if i > n:
            y = rets[i - 1 - n]
            s -= y
            s2 -= y * y
        if i >= n:
            mean = s / n
            out[i] = math.sqrt(max(s2 / n - mean * mean, 0.0) * n / (n - 1))
    return out


def ewma_sigmas(prices: list, lam: float = EWMA_LAMBDA,
                 start: int = VOL_DAYS) -> list:
    """EWMA of squared daily log returns up to each day, as a sd, or None.

    Run from the first return, reported from `start` on, so the weekly
    replay begins where the monthly ones do.
    """
    out = [None] * len(prices)
    var = None
    for i in range(1, len(prices)):
        x = math.log(prices[i] / prices[i - 1])
        var = x * x if var is None else lam * var + (1 - lam) * x * x
        if i >= start:
            out[i] = math.sqrt(var)
    return out


def _quantile(sorted_xs: list, p: float) -> float:
    """Linear-interpolated quantile of an already sorted list."""
    i = p * (len(sorted_xs) - 1)
    lo = int(i)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (i - lo)


def _horizon(prices: list, sigmas: list, days: int, level: float) -> dict | None:
    """Today's quantiles for one horizon, and the walk-forward replay."""
    n = len(prices)
    z = [None] * n
    for t in range(n - days):
        if sigmas[t]:
            z[t] = math.log(prices[t + days] / prices[t]) / (sigmas[t] * math.sqrt(days))
    a = (1 - level) / 2

    # Replay: the band at origin t knows only the moves that ended by t.
    past, held, tested, first = [], 0, 0, None
    for t in range(n - days):
        s = t - days                       # the move from s ended at t
        if s >= 0 and z[s] is not None:
            bisect.insort(past, z[s])
        if z[t] is None or len(past) < MIN_PAST:
            continue
        tested += 1
        held += _quantile(past, a) <= z[t] <= _quantile(past, 1 - a)
        first = t if first is None else first

    every = sorted(v for v in z if v is not None)
    if len(every) < MIN_PAST or not tested:
        return None
    return {
        "days": days,
        "level": level,
        "lo_z": round(_quantile(every, a), 4),
        "hi_z": round(_quantile(every, 1 - a), 4),
        "held": round(held / tested * 100, 1),
        "tested": tested,
        # Origins one horizon apart share no days: the honest sample size.
        "windows": tested // days,
        "first": first,
    }


def calibrate(rows: list, now: datetime | None = None) -> dict | None:
    """Everything /predict needs, from [(unix_ts, close), ...]. None if short."""
    if len(rows) < MIN_CLOSES:
        return None
    stamps = [t for t, _ in rows]
    prices = [c for _, c in rows]
    sigmas = {"sd": rolling_sigmas(prices), "ewma": ewma_sigmas(prices)}
    if not sigmas["sd"][-1]:
        return None
    horizons = {}
    for key, days, level, kind in HORIZONS:
        h = _horizon(prices, sigmas[kind], days, level)
        if h:
            first = h.pop("first")
            h["since"] = datetime.fromtimestamp(stamps[first], timezone.utc).year
            # Each horizon carries the sigma it was calibrated with.
            h["sigma"] = round(sigmas[kind][-1], 6)
            horizons[key] = h
    if not horizons:
        return None
    return {
        "version": VERSION,
        "computed": (now or datetime.now(timezone.utc)).isoformat(),
        "asof": datetime.fromtimestamp(stamps[-1], timezone.utc).date().isoformat(),
        "closes": len(prices),
        "horizons": horizons,
    }


def refresh(now: datetime | None = None) -> dict | None:
    """Fetch and calibrate. None when the fetch or the data falls short."""
    return calibrate(fetch_daily_closes(), now)


def is_current(cal, now: datetime | None = None) -> bool:
    """A calibration this version can use, no older than MAX_AGE_DAYS."""
    if not isinstance(cal, dict) or cal.get("version") != VERSION:
        return False
    try:
        computed = datetime.fromisoformat(cal["computed"])
    except (KeyError, TypeError, ValueError):
        return False
    if computed.tzinfo is None:
        computed = computed.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return (now - computed).total_seconds() <= MAX_AGE_DAYS * 86400


def computed_today(cal, today: str) -> bool:
    """True when this version's calibration already ran on `today`."""
    return (isinstance(cal, dict) and cal.get("version") == VERSION
            and str(cal.get("computed") or "")[:10] == today)


def bands(cal: dict, price: float) -> list:
    """[{key, low, high, down_pct, up_pct, held, windows, since}], shortest first."""
    out = []
    for key, *_ in HORIZONS:
        h = cal["horizons"].get(key)
        if not h:
            continue
        scale = h["sigma"] * math.sqrt(h["days"])
        lo, hi = math.exp(h["lo_z"] * scale), math.exp(h["hi_z"] * scale)
        out.append({
            "key": key,
            "low": round(price * lo, 2),
            "high": round(price * hi, 2),
            "down_pct": round((1 - lo) * 100, 1),
            "up_pct": round((hi - 1) * 100, 1),
            "held": h["held"],
            "windows": h["windows"],
            "since": h["since"],
        })
    return out


def format_block(cal, history: list, lang: str | None = None,
                 now: datetime | None = None) -> str:
    """The long-range lines for /predict. "" if there is nothing current."""
    if not is_current(cal, now):
        return ""
    last = predictor.priced_points(history)
    if not last:
        return ""
    point = last[-1]
    usd = point.get("usd_oz")
    # In dollars when the latest point has spot, like the 24h range.
    price = usd or point["thb_gram"]
    rows = bands(cal, price)
    if not rows:
        return ""
    lines = [i18n.t("longrange.header", lang, cov=round(TARGET * 100))]
    for b in rows:
        if usd:
            low, high = f"${b['low']:,.0f}", f"${b['high']:,.0f}"
        else:
            low, high = f"฿{b['low']:,.0f}", f"฿{b['high']:,.0f}"
        lines.append(i18n.t("longrange.line", lang,
                            label=i18n.t(f"longrange.{b['key']}", lang),
                            low=low, high=high, down=b["down_pct"],
                            up=b["up_pct"], held=round(b["held"])))
    lines.append(i18n.t("longrange.footer", lang, since=rows[0]["since"]))
    return "\n" + "\n".join(lines)


if __name__ == "__main__":
    cal = refresh()
    if not cal:
        raise SystemExit("no calibration (fetch failed or too little data)")
    print(f"{cal['closes']} closes to {cal['asof']}")
    for key, h in cal["horizons"].items():
        print(f"  {key}: sigma {h['sigma'] * 100:.2f}%/day, "
              f"z {h['lo_z']:+.2f} .. {h['hi_z']:+.2f}  held {h['held']}% "
              f"of {h['tested']} origins (~{h['windows']} windows, since {h['since']})")
    print(format_block(cal, [{"thb_gram": 4000.0, "usd_oz": 3780.0}], "en"))
