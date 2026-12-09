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

The week is the exception: it matures in seven days, so it also keeps a LIVE
record. Each Sunday evening the band the recap shows is stored, graded a week
later against spot, and the tally sits next to it ("live 3/4 so far").

The weekly alert lines

The 80% band is a statement about where the week ENDS. On the way there gold
wanders further: it touched the 80% band's edge in 35% of weeks (daily highs
and lows, 2003-2026), too often to alert on. The 95% band's edge was touched
in about 9.5% of weeks, roughly five a year, so that is the alert line. The
Sunday recap shows it, the monitor sends one alert per side per week when
spot passes it, and the touch rate quoted is recomputed nightly from daily
highs and lows (futures extremes, so if anything it overstates how often
5-minute spot samples get there).

Baht bar prices (the 🏪 lines)

Gold in baht is gold in dollars times USD/THB, and the two partly cancel:
when the dollar weakens gold tends to rise and the baht to strengthen. A
dollar band applied to the baht price therefore held 84-87% of the time
instead of 80%, too wide. So the baht bands are calibrated on their own
series (GC=F x THB=X, from Dec 2003), with the same sigma kinds and
quantile levels, nothing re-tuned; on 2015-2026 they held 78-80%. They are
applied to the 96.5% bar price per baht-weight computed from spot
(gold_format.gold_breakdown), before any shop's spread.
"""

from __future__ import annotations

import bisect
import math
from datetime import datetime, timedelta, timezone

import requests

import i18n
import predictor
from gold_format import fmt, gold_breakdown

VERSION = 1

SYMBOL = "GC=F"
FX_SYMBOL = "THB=X"              # baht per dollar
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
# Yahoo's THB=X has the odd misprinted day; nothing real sits outside this.
FX_SANE = (20.0, 60.0)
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

# The weekly alert lines: the edge of this band, not the 80% one.
ALERT_LEVEL = 0.95
# A daily high/low further than this from its close is a misprint.
MAX_BAR_SPREAD = 0.2

# The weekly live record: one band a Sunday, graded seven days on.
WEEK_KEY = "1w"
WEEK_HOURS = 7 * 24
WEEK_LOG_CAP = 104               # two years of Sundays


def fetch_daily_closes(symbol: str = SYMBOL, with_range: bool = False) -> list:
    """[(unix_ts, close), ...] oldest first, or [] on any failure.

    with_range: [(unix_ts, close, high, low)] instead. A missing or
    implausible high/low falls back to the close, which can only make a
    touch look rarer, never invent one.
    """
    try:
        r = requests.get(
            YAHOO_URL.format(symbol=symbol),
            params={"interval": "1d", "period1": START_TS,
                    "period2": int(datetime.now(timezone.utc).timestamp())},
            headers=_HEADERS, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        result = r.json()["chart"]["result"][0]
        stamps = result["timestamp"]
        quote = result["indicators"]["quote"][0]
        closes = quote["close"]
        highs = quote.get("high") or [None] * len(closes)
        lows = quote.get("low") or [None] * len(closes)
    except Exception as e:  # noqa: BLE001
        print(f"[longrange] daily fetch failed for {symbol}: {e}")
        return []
    out = []
    for t, c, h, lo in zip(stamps, closes, highs, lows):
        if c is None or c <= 0:
            continue
        if not with_range:
            out.append((int(t), float(c)))
            continue
        h = float(h) if h is not None and c <= h <= c * (1 + MAX_BAR_SPREAD) else float(c)
        lo = float(lo) if lo is not None and c * (1 - MAX_BAR_SPREAD) <= lo <= c else float(c)
        out.append((int(t), float(c), h, lo))
    return out


def _utc_day(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat()


def baht_rows(gold: list, fx: list) -> list:
    """Gold in baht, [(unix_ts, gold * usdthb)], on the days both closed."""
    rate = {_utc_day(t): c for t, c in fx if FX_SANE[0] < c < FX_SANE[1]}
    return [(t, c * rate[_utc_day(t)]) for t, c in gold if _utc_day(t) in rate]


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


def _horizon(prices: list, sigmas: list, days: int, level: float,
             highs: list | None = None, lows: list | None = None) -> dict | None:
    """Today's quantiles for one horizon, and the walk-forward replay.

    With highs and lows (the week only), also the ALERT_LEVEL lines and how
    often the path touched them before the horizon ended, per side.
    """
    n = len(prices)
    z = [None] * n
    for t in range(n - days):
        if sigmas[t]:
            z[t] = math.log(prices[t + days] / prices[t]) / (sigmas[t] * math.sqrt(days))
    a = (1 - level) / 2

    paths = highs is not None and lows is not None
    aa = (1 - ALERT_LEVEL) / 2
    touch = {"up": 0, "down": 0, "any": 0}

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
        if paths:
            scale = sigmas[t] * math.sqrt(days)
            up = max(highs[t + 1:t + days + 1]) > prices[t] * math.exp(_quantile(past, 1 - aa) * scale)
            down = min(lows[t + 1:t + days + 1]) < prices[t] * math.exp(_quantile(past, aa) * scale)
            touch["up"] += up
            touch["down"] += down
            touch["any"] += up or down

    every = sorted(v for v in z if v is not None)
    if len(every) < MIN_PAST or not tested:
        return None
    extra = {}
    if paths:
        extra = {
            "alert_level": ALERT_LEVEL,
            "alert_lo_z": round(_quantile(every, aa), 4),
            "alert_hi_z": round(_quantile(every, 1 - aa), 4),
            "touch_up": round(touch["up"] / tested * 100, 1),
            "touch_down": round(touch["down"] / tested * 100, 1),
            "touch_any": round(touch["any"] / tested * 100, 1),
        }
    return {**extra,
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
    """Everything /predict needs, from [(unix_ts, close[, high, low]), ...].

    None if short. Rows with highs and lows also give the week its alert
    lines and their touch rates.
    """
    if len(rows) < MIN_CLOSES:
        return None
    stamps = [r[0] for r in rows]
    prices = [r[1] for r in rows]
    ranged = all(len(r) >= 4 for r in rows)
    highs = [r[2] for r in rows] if ranged else None
    lows = [r[3] for r in rows] if ranged else None
    sigmas = {"sd": rolling_sigmas(prices), "ewma": ewma_sigmas(prices)}
    if not sigmas["sd"][-1]:
        return None
    horizons = {}
    for key, days, level, kind in HORIZONS:
        week = key == WEEK_KEY
        h = _horizon(prices, sigmas[kind], days, level,
                     highs if week else None, lows if week else None)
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
    """Fetch and calibrate. None when the fetch or the data falls short.

    The baht calibration rides along under "thb" when USD/THB is there too;
    without it the dollar bands still stand, just without the 🏪 lines.
    """
    bars = fetch_daily_closes(SYMBOL, with_range=True)
    cal = calibrate(bars, now)
    if not cal:
        return None
    gold = [(r[0], r[1]) for r in bars]
    thb = calibrate(baht_rows(gold, fetch_daily_closes(FX_SYMBOL)), now)
    if thb:
        cal["thb"] = {"asof": thb["asof"], "closes": thb["closes"],
                      "horizons": thb["horizons"]}
    return cal


def age_hours(cal, now: datetime | None = None) -> float | None:
    """Hours since a usable calibration was computed, or None if there is none."""
    if not isinstance(cal, dict) or cal.get("version") != VERSION:
        return None
    try:
        computed = datetime.fromisoformat(cal["computed"])
    except (KeyError, TypeError, ValueError):
        return None
    if computed.tzinfo is None:
        computed = computed.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return (now - computed).total_seconds() / 3600


def is_current(cal, now: datetime | None = None) -> bool:
    """A calibration this version can use, no older than MAX_AGE_DAYS."""
    age = age_hours(cal, now)
    return age is not None and age <= MAX_AGE_DAYS * 24


def computed_today(cal, today: str) -> bool:
    """True when this version's calibration already ran on `today`."""
    return (isinstance(cal, dict) and cal.get("version") == VERSION
            and str(cal.get("computed") or "")[:10] == today)


def bands(cal: dict, price: float, basis: str = "usd") -> list:
    """[{key, low, high, down_pct, up_pct, held, windows, since}], shortest first.

    basis "thb" uses the baht calibration; [] when there is none.
    """
    out = []
    horizons = cal.get("horizons") if basis == "usd" else (cal.get("thb") or {}).get("horizons")
    for key, *_ in HORIZONS:
        h = (horizons or {}).get(key)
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


def _money(value: float, basis: str) -> str:
    return f"${value:,.0f}" if basis == "usd" else f"฿{value:,.0f}"


def _bar_price(point: dict) -> float:
    """The 96.5% bar price per baht-weight implied by spot at this point."""
    return gold_breakdown(point["thb_gram"])["baht_9650"]


def _bar_line(bar: dict, lang: str | None) -> str:
    return i18n.t("longrange.bar", lang, low=fmt(bar["low"]),
                  high=fmt(bar["high"]), down=bar["down_pct"],
                  up=bar["up_pct"], held=round(bar["held"]))


def _live_text(record_: dict | None, lang: str | None) -> str:
    if not record_:
        return ""
    return i18n.t("longrange.live", lang, inside=record_["inside"], n=record_["n"])


def format_block(cal, history: list, lang: str | None = None,
                 now: datetime | None = None, week_record: dict | None = None) -> str:
    """The long-range lines for /predict. "" if there is nothing current.

    week_record: the weekly live tally (week_track), shown on the 1w line.
    """
    if not is_current(cal, now):
        return ""
    last = predictor.priced_points(history)
    if not last:
        return ""
    point = last[-1]
    # In dollars when the latest point has spot, like the 24h range.
    basis = "usd" if point.get("usd_oz") else "thb"
    rows = bands(cal, point.get("usd_oz") or point["thb_gram"])
    if not rows:
        return ""
    bars = {b["key"]: b for b in bands(cal, _bar_price(point), "thb")}
    lines = [i18n.t("longrange.header", lang, cov=round(TARGET * 100))]
    for b in rows:
        line = i18n.t("longrange.line", lang,
                      label=i18n.t(f"longrange.{b['key']}", lang),
                      low=_money(b["low"], basis), high=_money(b["high"], basis),
                      down=b["down_pct"], up=b["up_pct"], held=round(b["held"]))
        if b["key"] == WEEK_KEY:
            line += _live_text(week_record, lang)
        lines.append(line)
        if b["key"] in bars:
            lines.append(_bar_line(bars[b["key"]], lang))
    lines.append(i18n.t("longrange.footer", lang, since=rows[0]["since"]))
    if bars:
        lines.append(i18n.t("longrange.bar_note", lang))
    return "\n" + "\n".join(lines)


# ── The weekly live record ──────────────────────────────────────

def week_band(cal, history: list, now: datetime | None = None) -> dict | None:
    """This week's band on the latest price, with its 🏪 bar band if any.

    {key, low, high, down_pct, up_pct, held, ..., basis, price[, bar]}.
    """
    if not is_current(cal, now):
        return None
    last = predictor.priced_points(history)
    if not last:
        return None
    point = last[-1]
    basis = "usd" if point.get("usd_oz") else "thb"
    price = point.get("usd_oz") or point["thb_gram"]
    row = next((b for b in bands(cal, price) if b["key"] == WEEK_KEY), None)
    if not row:
        return None
    out = dict(row, basis=basis, price=price)
    h = cal["horizons"][WEEK_KEY]
    if "alert_hi_z" in h:
        scale = h["sigma"] * math.sqrt(h["days"])
        out.update(alert_low=round(price * math.exp(h["alert_lo_z"] * scale), 2),
                   alert_high=round(price * math.exp(h["alert_hi_z"] * scale), 2),
                   touch_up=h.get("touch_up"), touch_down=h.get("touch_down"),
                   touch_any=h.get("touch_any"))
    bar = next((b for b in bands(cal, _bar_price(point), "thb")
                if b["key"] == WEEK_KEY), None)
    if bar:
        out["bar"] = bar
    return out


def record_week(model_data: dict, band: dict | None, now_iso: str) -> bool:
    """Store this Sunday's band to be graded a week on. True if stored."""
    if not band:
        return False
    log = model_data.setdefault("week_ranges", [])
    if any(str(e.get("ts") or "")[:10] == now_iso[:10] for e in log):
        return False
    entry = {"ts": now_iso, "basis": band["basis"], "price_at": band["price"],
             "low": band["low"], "high": band["high"], "resolved": False}
    if band.get("alert_high"):
        entry.update({k: band[k] for k in ("alert_low", "alert_high", "touch_up",
                                           "touch_down", "since")},
                     alerted=[])
    log.append(entry)
    model_data["week_ranges"] = log[-WEEK_LOG_CAP:]
    return True


def week_breaks(model_data: dict, usd_oz, thb_gram, now: datetime) -> list:
    """[(side, entry, price)] for alert lines passed for the first time.

    Only this week's band counts (drawn within the last 7 days, not yet
    graded), and each side fires once: the side is added to the entry's
    "alerted" list here, so the caller must save model_data after sending.
    """
    log = model_data.get("week_ranges") or []
    if not log:
        return []
    entry = log[-1]
    if entry.get("resolved") or "alert_high" not in entry:
        return []
    try:
        t0 = datetime.fromisoformat(entry["ts"])
        if not (t0 <= now < t0 + timedelta(hours=WEEK_HOURS)):
            return []
    except (KeyError, TypeError, ValueError):
        return []
    price = usd_oz if entry.get("basis", "usd") == "usd" else thb_gram
    if price is None:
        return []
    alerted = entry.setdefault("alerted", [])
    out = []
    if price > entry["alert_high"] and "above" not in alerted:
        alerted.append("above")
        out.append(("above", entry, price))
    if price < entry["alert_low"] and "below" not in alerted:
        alerted.append("below")
        out.append(("below", entry, price))
    return out


def break_text(side: str, entry: dict, price: float, lang: str | None = None) -> str:
    """The alert for a passed weekly alert line."""
    basis = entry.get("basis", "usd")
    up = side == "above"
    rate = entry.get("touch_up" if up else "touch_down")
    return i18n.t("longrange.break_up" if up else "longrange.break_down", lang,
                  price=_money(price, basis),
                  line=_money(entry["alert_high" if up else "alert_low"], basis),
                  low=_money(entry["low"], basis), high=_money(entry["high"], basis),
                  rate=rate if rate is not None else "?",
                  since=entry.get("since", "?"))


def _timeline(history: list, basis: str) -> tuple:
    """(times, prices) in the band's own unit: usd_oz, or thb_gram."""
    field = "usd_oz" if basis == "usd" else "thb_gram"
    rows = []
    for h in predictor.priced_points(history):
        t = predictor._entry_time(h)
        if h.get(field) is not None and t is not None and t.tzinfo is not None:
            rows.append((t, h[field]))
    rows.sort(key=lambda r: r[0])
    return [t for t, _ in rows], [v for _, v in rows]


def resolve_weeks(model_data: dict, history: list) -> bool:
    """Grade weekly bands a week old against the price then. True if changed.

    Graded like the 24h range (predictor._outcome_price): a data gap past
    the target voids the week rather than scoring it against a later price.
    """
    log = model_data.get("week_ranges") or []
    if not log or not history:
        return False
    timelines, changed = {}, False
    for r in log:
        if r.get("resolved"):
            continue
        try:
            t0 = datetime.fromisoformat(r["ts"])
            if t0.tzinfo is None:
                raise ValueError("naive timestamp")
        except (KeyError, ValueError, TypeError):
            r.update(resolved=True, void=True)
            changed = True
            continue
        basis = r.get("basis", "usd")
        if basis not in timelines:
            timelines[basis] = _timeline(history, basis)
        if not timelines[basis][0]:
            continue
        after, status = predictor._outcome_price(timelines[basis], t0, WEEK_HOURS)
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


def week_track(model_data: dict) -> dict | None:
    """{"n", "inside", "rate"} over graded weeks, or None before the first."""
    graded = [r for r in model_data.get("week_ranges") or []
              if r.get("resolved") and not r.get("void") and "inside" in r]
    if not graded:
        return None
    inside = sum(1 for r in graded if r["inside"])
    return {"n": len(graded), "inside": inside,
            "rate": round(inside / len(graded) * 100)}


def week_block(band: dict | None, record_: dict | None, lang: str | None = None) -> str:
    """The Sunday recap's "next week" lines. "" without a band."""
    if not band:
        return ""
    lines = ["", "━━━━━━━━━━━━━━━",
             i18n.t("longrange.week_header", lang, cov=round(TARGET * 100)),
             i18n.t("longrange.week_line", lang,
                    low=_money(band["low"], band["basis"]),
                    high=_money(band["high"], band["basis"]),
                    down=band["down_pct"], up=band["up_pct"])]
    if band.get("bar"):
        lines.append(_bar_line(band["bar"], lang))
    lines.append(i18n.t("longrange.tested", lang, held=round(band["held"]))
                 + _live_text(record_, lang))
    if band.get("alert_high"):
        lines.append(i18n.t("longrange.alert_lines", lang,
                            low=_money(band["alert_low"], band["basis"]),
                            high=_money(band["alert_high"], band["basis"]),
                            rate=band.get("touch_any", "?")))
    return "\n".join(lines)


# ── Context for a price alert ───────────────────────────────────

def alert_context(cal, usd_oz: float, target: float, direction: str,
                  lang: str | None = None, now: datetime | None = None) -> str:
    """Where a /alert target sits against the ranges, or "".

    Names the shortest horizon whose 80% band reaches the target on its side.
    It reads where gold ENDED in past cases, not whether it touched the price
    on the way, so it understates how reachable a target is, never overstates.
    """
    if not is_current(cal, now) or not usd_oz:
        return ""
    rows = bands(cal, usd_oz)
    if not rows:
        return ""
    above = direction == "above"
    for b in rows:
        if (b["high"] >= target) if above else (b["low"] <= target):
            return i18n.t("longrange.alert_inside", lang, price=_money(target, "usd"),
                          label=i18n.t(f"longrange.{b['key']}", lang),
                          low=_money(b["low"], "usd"), high=_money(b["high"], "usd"))
    last = rows[-1]
    return i18n.t("longrange.alert_beyond", lang, price=_money(target, "usd"),
                  label=i18n.t(f"longrange.{last['key']}", lang),
                  low=_money(last["low"], "usd"), high=_money(last["high"], "usd"))


if __name__ == "__main__":
    cal = refresh()
    if not cal:
        raise SystemExit("no calibration (fetch failed or too little data)")
    print(f"{cal['closes']} closes to {cal['asof']}")
    for key, h in cal["horizons"].items():
        print(f"  {key}: sigma {h['sigma'] * 100:.2f}%/day, "
              f"z {h['lo_z']:+.2f} .. {h['hi_z']:+.2f}  held {h['held']}% "
              f"of {h['tested']} origins (~{h['windows']} windows, since {h['since']})")
    if cal.get("thb"):
        for key, h in cal["thb"]["horizons"].items():
            print(f"  baht {key}: sigma {h['sigma'] * 100:.2f}%/day, held {h['held']}% "
                  f"(~{h['windows']} windows, since {h['since']})")
    print(format_block(cal, [{"thb_gram": 4000.0, "usd_oz": 3780.0}], "en"))
