"""
Offline backtest for the prediction models.

    python backtest.py --file goldmonitor-backup-2026-11-01.json
    python backtest.py --yahoo 730 --save history-2y.json
    python backtest.py --synthetic 4000            # a random walk, for a smoke test

Why this exists: the production model is judged by ONE hold-out (the newest
20% of at most 30 days of history), retrained daily. That is the right gate
for what users see, but it is a poor bench for trying ideas. A single 30-day
hold-out holds only a handful of independent 24h outcomes, so almost nothing
can ever pass, and almost nothing can ever be shown to fail either.

This script replays a LONG history through the same pieces the bot uses (the
same feature vector, the same "did it go up" labels, the same gradient-boosting
settings, the same binomial edge test on the effective sample size) and adds
two things the daily gate cannot afford:

  * walk-forward folds: train on everything before a block, test on the block,
    move on. Each block is unseen when it is scored, and the blocks don't
    overlap, so their independent windows can be pooled into one test with
    real power;
  * an embargo: a training row whose outcome lands inside the test block is
    dropped. Without it the last `horizon` training labels describe prices
    the test block is about to be scored on.

Every candidate feature set or target in later work is meant to be run
through `evaluate()` and shown next to the current one, and to ship only if
it passes here AND in the bot's own daily gate.

Needs requirements-ml.txt (numpy, scikit-learn). Never imported by the bot.
"""

from __future__ import annotations

import argparse
import bisect
import contextlib
import io
import json
import math
import random
import sys
from datetime import datetime, timedelta, timezone

import pytz

import events
import goldapi
import predictor
import rangecast

BANGKOK_TZ = pytz.timezone("Asia/Bangkok")

# The bot keeps at most this many hourly points, and computes each feature row
# from the history it has. A row here sees the same trailing window, which
# keeps the replay faithful and the indicator maths O(window) instead of O(n).
FEATURE_WINDOW = 720

HORIZONS = {"4h": 4, "12h": 12, "24h": 24}
DAILY_HORIZONS = {"1d": 24, "5d": 120}

# The same drivers signals.py shows in /macro, hourly. Stored on each row under
# these keys; a candidate that needs them is skipped when they are absent.
MACRO_SYMBOLS = {"dxy": "DX-Y.NYB", "us10y": "^TNX", "vix": "^VIX"}

# One row per trading day for the daily candidates: 03:00 Bangkok is the last
# hour before the New York close (15:00 or 16:00 New York, depending on US
# DST), Tuesday to Saturday in Bangkok being Monday to Friday in New York.
# Not 04:00: in US summer that is 17:00 New York, the daily pause, and a row
# there is a closed-market row that is never graded.
DAILY_HOUR = 3
DAILY_WEEKDAYS = {1, 2, 3, 4, 5}
DEFAULT_FOLDS = 5
# Share of the history, at the start, that is only ever trained on.
DEFAULT_WARMUP = 0.5


# ── Loading history ─────────────────────────────────────────────

def load_file(path: str) -> list:
    """History rows from a JSON file: a bare list, a /backup file, or a
    {"history": [...]} wrapper."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        files = data.get("files")
        if isinstance(files, dict) and isinstance(files.get("price_history.json"), list):
            return files["price_history.json"]
        if isinstance(data.get("history"), list):
            return data["history"]
    raise ValueError(f"{path}: no price history found "
                     "(expected a list, a /backup file, or {'history': [...]})")


def _row(t: datetime, usd_oz: float, thb_rate: float) -> dict:
    """A history row shaped exactly like storage.append_price writes one."""
    local = t.astimezone(BANGKOK_TZ)
    return {
        "ts": local.isoformat(),
        "thb_gram": goldapi.thb_per_gram(usd_oz, thb_rate),
        "usd_oz": round(usd_oz, 2),
        "thb_rate": round(thb_rate, 4),
        "hour": local.hour,
        "weekday": local.weekday(),
    }


def hourly_grid(gold: dict, fx: dict, macro: dict | None = None) -> list:
    """Rows on a gap-free hourly grid from {utc_hour: price} maps.

    The bot stores a point every hour, weekends included, repeating the last
    price while the market is shut. Feeds only have trading hours, so the
    gaps are filled forward the same way; otherwise a "10-point momentum"
    here would span a weekend that the bot's own would not.
    """
    if not gold or not fx:
        return []
    start, end = min(gold), max(gold)
    macro = macro or {}
    rows, usd, rate = [], None, None
    last = {key: None for key in macro}
    t = start
    while t <= end:
        usd = gold.get(t, usd)
        rate = fx.get(t, rate)
        for key, series in macro.items():
            last[key] = series.get(t, last[key])
        if usd is not None and rate is not None:
            row = _row(t, usd, rate)
            for key, value in last.items():
                if value is not None:
                    row[key] = round(value, 4)
            rows.append(row)
        t += timedelta(hours=1)
    return rows


def _yahoo_hourly(symbol: str, days: int) -> dict:
    import requests

    r = requests.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={"interval": "1h", "range": f"{days}d"},
        headers={"User-Agent": "Mozilla/5.0 (goldmonitor backtest)"},
        timeout=30,
    )
    r.raise_for_status()
    result = r.json()["chart"]["result"][0]
    out = {}
    for ts, close in zip(result["timestamp"], result["indicators"]["quote"][0]["close"]):
        if close is None:
            continue
        t = datetime.fromtimestamp(ts, tz=timezone.utc).replace(minute=0, second=0)
        out[t] = float(close)
    return out


def fetch_yahoo(days: int = 730) -> list:
    """About `days` of hourly history from Yahoo Finance.

    Gold is COMEX front-month futures (GC=F): Yahoo has no hourly spot series.
    It tracks spot closely hour to hour, which is what direction labels need,
    but levels differ by the futures basis, so don't compare prices with the
    bot's own. Yahoo serves hourly bars for the last 730 days at most.
    """
    days = min(days, 730)
    macro = {}
    for key, symbol in MACRO_SYMBOLS.items():
        try:
            macro[key] = _yahoo_hourly(symbol, days)
        except Exception as e:  # noqa: BLE001 — a missing driver skips its candidates
            print(f"[backtest] {symbol} unavailable ({e}); macro candidates will be skipped",
                  file=sys.stderr)
            return hourly_grid(_yahoo_hourly("GC=F", days), _yahoo_hourly("THB=X", days))
    return hourly_grid(_yahoo_hourly("GC=F", days), _yahoo_hourly("THB=X", days), macro)


def synthetic(n: int, seed: int = 0, seasonal: float = 0.0,
              macro: bool = False, macro_signal: float = 0.0) -> list:
    """An hourly random walk. `seasonal` adds a real, learnable daily cycle,
    so the bench can be checked to find an edge where one exists.

    `macro` adds random-walk drivers. `macro_signal` makes gold's next hours
    lean against the dollar's last four, an edge only the macro features see.
    """
    rnd = random.Random(seed)
    t0 = BANGKOK_TZ.localize(datetime(2025, 1, 1))
    price, rows = 4000.0, []
    dxy, yld, vix = [100.0], 4.0, 16.0
    for i in range(n):
        t = t0 + timedelta(hours=i)
        drift = 0.0
        if macro:
            dxy.append(dxy[-1] * (1 + rnd.gauss(0, 0.0008)))
            yld += rnd.gauss(0, 0.01)
            vix = max(9.0, vix * (1 + rnd.gauss(0, 0.01)))
            if macro_signal and len(dxy) > 5:
                drift = -macro_signal * (dxy[-1] - dxy[-5]) / dxy[-5]
        price *= 1 + rnd.gauss(0, 0.0015) + drift
        shown = price * (1 + seasonal * math.sin(2 * math.pi * t.hour / 24))
        row = {"ts": t.isoformat(), "thb_gram": round(shown, 2),
               "hour": t.hour, "weekday": t.weekday()}
        if macro:
            row.update(dxy=round(dxy[-1], 4), us10y=round(yld, 4), vix=round(vix, 4))
        rows.append(row)
    return rows


# ── The bench ───────────────────────────────────────────────────

def feature_rows(history: list, extract=predictor._extract_features,
                 window: int = FEATURE_WINDOW) -> dict:
    """{index: features} for every row with a full feature vector.

    Each row is computed from at most `window` rows ending at itself — what the
    bot would have held at that moment.
    """
    out = {}
    for i in range(len(history)):
        lo = max(0, i - window + 1)
        f = extract(history[lo:i + 1], i - lo)
        if f is not None:
            out[i] = f
    return out


def _samples(history: list, features: dict, horizon: int, timeline: tuple) -> list:
    """[(t0, features, label)] in time order, for rows with a fair outcome."""
    out = []
    for i, f in sorted(features.items()):
        label = predictor._build_labels(history, i, horizon, timeline)
        if label is not None:
            out.append((predictor._entry_time(history[i]), f, label))
    return out


def _score_block(train: list, test: list, horizon: int,
                 step_hours: int = 1) -> dict | None:
    """Fit on `train`, score on `test`, and grade with the bot's edge test."""
    import numpy as np

    y_tr = [s[2] for s in train]
    if len(test) < 20 or len(train) < 60 or len(set(y_tr)) < 2:
        return None
    model = predictor._make_model()
    model.fit(np.array([s[1] for s in train]), np.array(y_tr))
    y_te = np.array([s[2] for s in test])
    acc = float(model.score(np.array([s[1] for s in test]), y_te))
    ones, n = int(y_te.sum()), len(y_te)
    baseline = max(ones, n - ones) / n
    # edge_significance counts a horizon in ROWS; daily rows are 24h apart.
    p_value, n_eff = predictor.edge_significance(
        acc, baseline, n, max(1, round(horizon / step_hours)))
    return {
        "start": test[0][0].isoformat(),
        "end": test[-1][0].isoformat(),
        "n_test": n,
        "n_eff": n_eff,
        "accuracy": acc,
        "baseline": baseline,
        "up_rate": ones / n,
        "p_value": p_value,
        "has_edge": acc > baseline and p_value < predictor.EDGE_P_VALUE,
    }


def _pooled(folds: list) -> dict | None:
    """One test over every fold's independent windows.

    The folds' test blocks don't overlap, so their effective samples add up.
    The baseline is the n_eff-weighted mean of each fold's own hindsight
    baseline, which is still generous to the null: a model with no skill
    cannot beat a per-block best constant guess on average.
    """
    if not folds:
        return None
    n = sum(f["n_eff"] for f in folds)
    hits = sum(f["accuracy"] * f["n_eff"] for f in folds)
    baseline = sum(f["baseline"] * f["n_eff"] for f in folds) / n
    k = int(round(hits))
    p_value = 1.0 if baseline >= 1.0 else predictor._binomial_tail(k, n, baseline)
    accuracy = hits / n
    return {"n_eff": n, "accuracy": accuracy, "baseline": baseline,
            "p_value": p_value,
            "has_edge": accuracy > baseline and p_value < predictor.EDGE_P_VALUE}


def evaluate(history: list, extract=predictor._extract_features,
             horizons: dict | None = None, folds: int = DEFAULT_FOLDS,
             warmup: float = DEFAULT_WARMUP, step_hours: int = 1) -> dict:
    """Walk-forward results for one feature set, per horizon.

    The newest (1 - warmup) of the samples is cut into `folds` equal blocks.
    Each block is scored by a model trained on every earlier sample whose
    outcome was known before the block began.
    """
    horizons = horizons or HORIZONS
    rows = [h for h in predictor.priced_points(history)
            if (t := predictor._entry_time(h)) is not None and t.tzinfo is not None]
    rows.sort(key=lambda h: predictor._entry_time(h))
    timeline = predictor._timeline(rows)
    features = feature_rows(rows, extract)

    result = {}
    for name, horizon in horizons.items():
        samples = _samples(rows, features, horizon, timeline)
        start = int(len(samples) * warmup)
        size = (len(samples) - start) // max(1, folds)
        fold_results = []
        for k in range(folds if size else 0):
            lo = start + k * size
            hi = len(samples) if k == folds - 1 else lo + size
            test = samples[lo:hi]
            cutoff = test[0][0]
            # Embargo: only labels already settled when the block opens.
            train = [s for s in samples[:lo]
                     if s[0] + timedelta(hours=horizon) <= cutoff]
            scored = _score_block(train, test, horizon, step_hours)
            if scored:
                fold_results.append(scored)
        result[name] = {"samples": len(samples), "folds": fold_results,
                        "pooled": _pooled(fold_results)}
    return result


def describe(history: list) -> dict:
    rows = predictor.priced_points(history)
    times = [t for h in rows if (t := predictor._entry_time(h)) is not None]
    if not times:
        return {"rows": 0}
    first_event = min(d for d, _ in events.CALENDAR)
    return {
        "rows": len(rows),
        "start": min(times).isoformat(),
        "end": max(times).isoformat(),
        "days": round((max(times) - min(times)).total_seconds() / 86400),
        # The event calendar only goes back so far. Rows before it see the
        # "no event this week" value for both event features, so those two
        # features are uninformative there, not wrong.
        "calendar_starts": first_event,
    }


# ── Candidates ──────────────────────────────────────────────────
#
# Every feature in the bot's vector but two is derived from gold's own price.
# These add the outside drivers /macro already shows, as CHANGES over a
# lookback (levels drift for years and a tree would learn the calendar), and
# a daily view in which an hour of noise counts for less.

def daily(history: list, hour: int = DAILY_HOUR,
          weekdays: set = frozenset(DAILY_WEEKDAYS)) -> list:
    """One row per New York trading day: the hourly row at `hour` Bangkok time."""
    out = []
    for row in predictor.priced_points(history):
        t = predictor._entry_time(row)
        if t is None:
            continue
        local = t.astimezone(BANGKOK_TZ)
        if local.hour == hour and local.weekday() in weekdays:
            out.append(row)
    return out


def has_macro(history: list) -> bool:
    """True if most rows carry every macro driver."""
    rows = predictor.priced_points(history)
    if not rows:
        return False
    full = sum(all(row.get(k) is not None for k in MACRO_SYMBOLS) for row in rows)
    return full >= 0.9 * len(rows)


def _pct_change(now, before):
    return (now - before) / before * 100 if now is not None and before else None


def macro_features(row: dict, past: dict, gold_change: float | None) -> list | None:
    """Driver changes from `past` to `row`, plus gold against the dollar.

    `gold_vs_dxy` is gold's change plus the dollar's: gold usually moves
    against the dollar, so this is near zero when it does and large when the
    two move together, which is the divergence regime.py reports.
    """
    dxy = _pct_change(row.get("dxy"), past.get("dxy"))
    vix = _pct_change(row.get("vix"), past.get("vix"))
    yld = (row["us10y"] - past["us10y"]
           if row.get("us10y") is not None and past.get("us10y") is not None else None)
    if None in (dxy, vix, yld, gold_change):
        return None
    return [dxy, yld, vix, gold_change + dxy]


def with_macro(lags: tuple):
    """An extractor: the bot's features plus macro_features over each lag
    (in rows). The bot's own 1-row and 3-row gold changes come first."""
    def extract(history: list, idx: int) -> list | None:
        base = predictor._extract_features(history, idx)
        if base is None or idx < max(lags):
            return None
        row = history[idx]
        extra = []
        for lag in lags:
            past = history[idx - lag]
            gold = _pct_change(row.get("thb_gram"), past.get("thb_gram"))
            f = macro_features(row, past, gold)
            if f is None:
                return None
            extra += f
        return base + extra
    return extract


# (name, rows, extract, horizons, step_hours, needs_macro)
def candidates(history: list) -> list:
    days = daily(history)
    return [
        ("hourly, current features", history, predictor._extract_features,
         HORIZONS, 1, False),
        ("hourly, + macro", history, with_macro((4, 24)), HORIZONS, 1, True),
        ("daily, current features", days, predictor._extract_features,
         DAILY_HORIZONS, 24, False),
        ("daily, + macro", days, with_macro((1, 5)), DAILY_HORIZONS, 24, True),
    ]


def compare(history: list, folds: int = DEFAULT_FOLDS,
            warmup: float = DEFAULT_WARMUP, only: str | None = None) -> dict:
    """{candidate name: evaluate() result}, skipping any that cannot run."""
    macro = has_macro(history)
    out = {}
    for name, rows, extract, horizons, step, needs_macro in candidates(history):
        if only and only not in name:
            continue
        if needs_macro and not macro:
            out[name] = None
            continue
        out[name] = evaluate(rows, extract, horizons, folds, warmup, step)
    return out


# ── The range forecast ──────────────────────────────────────────

RANGE_HOUR = 20  # the evening summary, when the bot records its range


def range_coverage(history: list, hour: int = RANGE_HOUR,
                   window: int = FEATURE_WINDOW) -> dict | None:
    """Replay the evening range forecast and count how often it held.

    Each evening the forecast sees only the trailing `window` rows, like the
    bot. Returns {"n", "inside", "rate", "target", "mean_pct", "p_value"},
    where p_value is two-sided: a band that holds far MORE often than it
    claims is too wide to be useful, and is as wrong as one that holds less.
    """
    rows = [h for h in predictor.priced_points(history)
            if (t := predictor._entry_time(h)) is not None and t.tzinfo is not None]
    rows.sort(key=lambda h: predictor._entry_time(h))
    timeline = predictor._timeline(rows)
    n = inside = 0
    widths = []
    for i, row in enumerate(rows):
        t = predictor._entry_time(row)
        if t.astimezone(BANGKOK_TZ).hour != hour:
            continue
        rng = rangecast.forecast(rows[max(0, i - window + 1):i + 1])
        if not rng or rng.get("closed"):
            continue
        after, status = predictor._outcome_price(timeline, t, rng["hours"])
        if status != "ok":
            continue
        n += 1
        inside += rng["low"] <= after <= rng["high"]
        widths.append(rng["pct"])
    if not n:
        return None
    target = rangecast.COVERAGE
    lo = predictor._binomial_head(inside, n, target)
    hi = predictor._binomial_tail(inside, n, target)
    return {"n": n, "inside": inside, "rate": inside / n, "target": target,
            "mean_pct": sum(widths) / n, "p_value": min(1.0, 2 * min(lo, hi))}


def format_range(cov: dict | None) -> str:
    if not cov:
        return "\n## Range forecast\n\nNot enough history to replay it."
    verdict = ("✅ calibrated" if cov["p_value"] >= predictor.EDGE_P_VALUE
               else "⚠️ off target")
    return "\n".join([
        "", "## Range forecast (24h, evening)", "",
        "| Evenings | Held | Rate | Target | Mean half-width | p-value | Verdict |",
        "|---|---|---|---|---|---|---|",
        f"| {cov['n']} | {cov['inside']} | {_pct(cov['rate'])} | {_pct(cov['target'])} | "
        f"±{cov['mean_pct']:.2f}% | {cov['p_value']:.3f} | {verdict} |",
        "",
        "Each evening's band sees only the trailing 720 hours, like the bot. "
        "The p-value is two-sided: a band that holds far more often than it "
        "claims is too wide, which is wrong too.",
    ])


# ── Trend-aware range ───────────────────────────────────────────
#
# Does knowing the 7-day trend tell us which way the next 24h band should
# lean? Three bands are replayed on the same evenings:
#
#   centred    what the bot shows today: ±k sigma around the price.
#   trend/30d  each side measured from the trailing 720 hours' own origins
#              in the current trend: what the bot could switch to as is.
#   trend/all  each side measured from every earlier origin in the same
#              trend (an expanding window): what longer memory would buy.
#
# A trend band ships only if it is calibrated (80% overall, about 10% missed
# on each side) AND beats the centred band on the interval score, a proper
# scoring rule that charges for width and, ten times over, for each percent
# a miss lands outside. Two candidates, so the bar is p < 0.05 / 2.

TREND_VARIANTS = ("centred", "trend/30d", "trend/all")


def _interval_score(low: float, high: float, after: float, price: float,
                    coverage: float) -> float:
    """Width plus 2/alpha times the miss, in percent of the price."""
    alpha = 1 - coverage
    score = (high - low) / price * 100
    if after < low:
        score += 2 / alpha * (low - after) / price * 100
    elif after > high:
        score += 2 / alpha * (after - high) / price * 100
    return score


def _two_sided(k: int, n: int, p: float) -> float:
    return min(1.0, 2 * min(predictor._binomial_head(k, n, p),
                            predictor._binomial_tail(k, n, p)))


def trend_moves(history: list, hours: int = rangecast.HORIZON_HOURS) -> dict:
    """How far gold actually went over the next `hours` from every hour in
    each 7-day trend: {trend: {"n", "p10", "p50", "p90"}} in percent.
    Hourly origins overlap, so n overstates the independent evidence."""
    rows = rangecast._rows(history)
    sigmas = rangecast.ewma_sigmas(rows)
    labels = rangecast.trends(rows, sigmas)
    timeline = ([t for t, _ in rows], [p for _, p in rows])
    moves = {tr: [] for tr in rangecast.TRENDS}
    for (t, p), label in zip(rows, labels):
        if label is None or not goldapi.market_should_be_open(t):
            continue
        after, status = predictor._outcome_price(timeline, t, hours)
        if status == "ok":
            moves[label].append((after / p - 1) * 100)
    q = rangecast._quantile
    return {tr: {"n": len(v), "p10": q(v, 0.1), "p50": q(v, 0.5), "p90": q(v, 0.9)}
            for tr, v in moves.items() if v}


def trend_comparison(history: list, hour: int = RANGE_HOUR,
                     window: int = FEATURE_WINDOW) -> dict | None:
    """Replay the centred and both trend-aware bands on the same evenings."""
    hours, coverage = rangecast.HORIZON_HOURS, rangecast.COVERAGE
    rows = [h for h in predictor.priced_points(history)
            if (t := predictor._entry_time(h)) is not None and t.tzinfo is not None]
    rows.sort(key=lambda h: predictor._entry_time(h))
    full = rangecast._rows(rows)
    if len(full) != len(rows):
        return None
    times = [t for t, _ in full]
    timeline = (times, [p for _, p in full])
    sigmas = rangecast.ewma_sigmas(full)
    labels = rangecast.trends(full, sigmas)
    signed = rangecast.outcomes(full, sigmas, hours)
    pools = {tr: [] for tr in rangecast.TRENDS}
    ptr = 0
    known = timedelta(hours=hours + 1)
    evenings = []
    for i, (t, price) in enumerate(full):
        if t.astimezone(BANGKOK_TZ).hour != hour:
            continue
        while ptr < len(signed) and times[signed[ptr][0]] + known <= t:
            j, z = signed[ptr]
            if labels[j] is not None:
                bisect.insort(pools[labels[j]], z)
            ptr += 1
        win = rows[max(0, i - window + 1):i + 1]
        centred = rangecast.forecast(win)
        if not centred or centred.get("closed"):
            continue
        after, status = predictor._outcome_price(timeline, t, hours)
        if status != "ok":
            continue
        table = {tr: rangecast.sides(v, coverage) for tr, v in pools.items()
                 if len(v) >= rangecast.MIN_TREND}
        bands = {"centred": centred,
                 "trend/30d": rangecast.forecast(win, trend="window"),
                 "trend/all": rangecast.forecast(win, trend=table)}
        evenings.append({"trend": labels[i], "price": price, "after": after,
                         **{name: (b["low"], b["high"]) for name, b in bands.items()},
                         "leaned": {name: bool(b.get("trend")) for name, b in bands.items()}})
    if not evenings:
        return None

    def summary(name: str, subset: list) -> dict:
        n = len(subset)
        below = sum(e["after"] < e[name][0] for e in subset)
        above = sum(e["after"] > e[name][1] for e in subset)
        return {"n": n, "inside": n - below - above, "below": below, "above": above,
                "mean_width": sum((e[name][1] - e[name][0]) / e["price"] * 100
                                  for e in subset) / n,
                "score": sum(_interval_score(*e[name], e["after"], e["price"], coverage)
                             for e in subset) / n}

    fitted = {}
    for tr in rangecast.TRENDS:
        same = [z for j, z in signed if labels[j] == tr]
        if len(same) >= rangecast.MIN_TREND:
            lo, hi = rangecast.sides(same, coverage)
            fitted[tr] = (round(lo, 3), round(hi, 3))
    out = {"n": len(evenings), "target": coverage, "variants": {}, "by_trend": {},
           "moves": trend_moves(rows, hours), "fitted": fitted,
           # The last day of the data the sides were fitted on, for
           # rangecast.TREND_SIDES_FITTED_TO (the monthly report's
           # out-of-sample row starts the day after it).
           "fitted_to": times[-1].astimezone(BANGKOK_TZ).strftime("%Y-%m-%d")}
    tail = (1 - coverage) / 2
    for name in TREND_VARIANTS:
        s = summary(name, evenings)
        s["p_value"] = _two_sided(s["inside"], s["n"], coverage)
        s["p_below"] = _two_sided(s["below"], s["n"], tail)
        s["p_above"] = _two_sided(s["above"], s["n"], tail)
        s["leaned"] = sum(e["leaned"][name] for e in evenings)
        s["calibrated"] = min(s["p_value"], s["p_below"], s["p_above"]) >= predictor.EDGE_P_VALUE
        if name != "centred":
            d = [_interval_score(*e["centred"], e["after"], e["price"], coverage)
                 - _interval_score(*e[name], e["after"], e["price"], coverage)
                 for e in evenings]
            mean = sum(d) / len(d)
            var = sum((x - mean) ** 2 for x in d) / max(1, len(d) - 1)
            se = math.sqrt(var / len(d)) if var > 0 else 0.0
            s["gain"] = mean
            s["p_better"] = (0.5 * math.erfc(mean / se / math.sqrt(2)) if se
                             else (0.0 if mean > 0 else 1.0))
            strict = predictor.EDGE_P_VALUE / (len(TREND_VARIANTS) - 1)
            s["ships"] = s["calibrated"] and s["p_better"] < strict
        out["variants"][name] = s
    for tr in rangecast.TRENDS:
        subset = [e for e in evenings if e["trend"] == tr]
        if subset:
            out["by_trend"][tr] = {name: summary(name, subset) for name in TREND_VARIANTS}
    return out


def format_trend(cmp: dict | None) -> str:
    if not cmp:
        return "\n## Trend-aware range\n\nNot enough history to replay it."
    lines = ["", "## Trend-aware range (24h, evening)", "",
             f"{cmp['n']} evenings, the same ones for every band.", "",
             "| Band | Held | Missed below | Missed above | Mean width | Interval score | "
             "Calibrated | Better than centred | Verdict |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, s in cmp["variants"].items():
        n = s["n"]
        cal = (f"{'✅' if s['calibrated'] else '⚠️'} p={s['p_value']:.2f} / "
               f"{s['p_below']:.2f} / {s['p_above']:.2f}")
        if name == "centred":
            better, verdict = "–", "today's band"
        else:
            better = f"{s['gain']:+.3f} pts, p={s['p_better']:.3f}"
            verdict = "✅ ships" if s["ships"] else "⚠️ keep centred"
        lines.append(
            f"| {name} | {_pct(s['inside'] / n)} | {_pct(s['below'] / n)} | "
            f"{_pct(s['above'] / n)} | {s['mean_width']:.2f}% | {s['score']:.3f} | "
            f"{cal} | {better} | {verdict} |")
    lines += ["", "<details><summary>By 7-day trend</summary>", "",
              "| Trend | Band | Evenings | Held | Missed below | Missed above | Mean width |",
              "|---|---|---|---|---|---|---|"]
    for tr, by in cmp["by_trend"].items():
        for name, s in by.items():
            n = s["n"]
            lines.append(f"| {tr} | {name} | {n} | {_pct(s['inside'] / n)} | "
                         f"{_pct(s['below'] / n)} | {_pct(s['above'] / n)} | "
                         f"{s['mean_width']:.2f}% |")
    lines += ["", "</details>", "",
              "### How far gold went in the next 24h, by 7-day trend", "",
              "| Trend | Hours | 10th pct | Median | 90th pct |", "|---|---|---|---|---|"]
    for tr, m in cmp["moves"].items():
        lines.append(f"| {tr} | {m['n']} | {m['p10']:+.2f}% | {m['p50']:+.2f}% | "
                     f"{m['p90']:+.2f}% |")
    lines += ["",
              "Calibrated means all three two-sided tests pass at p ≥ 0.05: 80% "
              "held, about 10% missed below, about 10% above. The interval score "
              "is width plus ten times any miss, in percent (lower is better); "
              "'better' is the centred band's score minus this one's, tested over "
              "the evenings, and a band ships only at p < 0.025 (two candidates). "
              "Trend is the 7-day change in sigma units: up ≥ +0.5, down ≤ −0.5.",
              "", "Sides fitted on the whole history, for `rangecast.TREND_SIDES`:", "",
              f"```python\nTREND_SIDES = {cmp.get('fitted')!r}\n"
              f"TREND_SIDES_FITTED_TO = {cmp.get('fitted_to')!r}\n```"]
    return "\n".join(lines)


# ── Output ──────────────────────────────────────────────────────

def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def format_report(info: dict, results: dict, title: str = "current features") -> str:
    lines = [
        f"## Backtest: {title}",
        "",
        f"History: {info.get('rows', 0)} hourly rows, {info.get('start', '?')[:10]} "
        f"to {info.get('end', '?')[:10]} ({info.get('days', 0)} days). "
        f"Event calendar starts {info.get('calendar_starts', '?')}.",
        "",
        "| Horizon | Folds | Independent windows | Accuracy | Baseline | p-value | Edge |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, r in results.items():
        p = r["pooled"]
        if not p:
            lines.append(f"| {name} | 0 | – | – | – | – | not enough data |")
            continue
        lines.append(
            f"| {name} | {len(r['folds'])} | {p['n_eff']} | {_pct(p['accuracy'])} | "
            f"{_pct(p['baseline'])} | {p['p_value']:.3f} | "
            f"{'✅ yes' if p['has_edge'] else '⚠️ no'} |")
    lines += ["", "<details><summary>Per fold</summary>", "",
              "| Horizon | Test block | Windows | Accuracy | Baseline | Up rate | p-value |",
              "|---|---|---|---|---|---|---|"]
    for name, r in results.items():
        for f in r["folds"]:
            lines.append(
                f"| {name} | {f['start'][:10]} to {f['end'][:10]} | {f['n_eff']} | "
                f"{_pct(f['accuracy'])} | {_pct(f['baseline'])} | "
                f"{_pct(f['up_rate'])} | {f['p_value']:.3f} |")
    lines += ["", "</details>", "",
              "Accuracy and baseline are pooled over the folds' independent "
              "windows. Baseline is the best constant guess (always up or "
              "always down) in hindsight for each block. Edge means the "
              f"one-sided binomial test passes at p < {predictor.EDGE_P_VALUE}."]
    return "\n".join(lines)


def format_comparison(info: dict, compared: dict) -> str:
    """One row per candidate and horizon.

    Trying several candidates is several tests, and one of eleven passing at
    p < 0.05 is what chance alone produces almost half the time. So a result
    only counts as an edge if it also clears the Bonferroni threshold:
    0.05 divided by the number of tests in the table.
    """
    tests = sum(1 for r in compared.values() if r
                for h in r.values() if h["pooled"])
    strict = predictor.EDGE_P_VALUE / max(1, tests)
    lines = [
        "## Backtest: candidates compared",
        "",
        f"History: {info.get('rows', 0)} hourly rows, {info.get('start', '?')[:10]} "
        f"to {info.get('end', '?')[:10]} ({info.get('days', 0)} days). "
        f"Event calendar starts {info.get('calendar_starts', '?')}.",
        "",
        "| Candidate | Horizon | Independent windows | Accuracy | Baseline | p-value | Edge |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, result in compared.items():
        if result is None:
            lines.append(f"| {name} | – | – | – | – | – | skipped: no macro data |")
            continue
        for horizon, r in result.items():
            p = r["pooled"]
            if not p:
                lines.append(f"| {name} | {horizon} | – | – | – | – | not enough data |")
                continue
            if p["has_edge"] and p["p_value"] < strict:
                verdict = "✅ yes"
            elif p["has_edge"]:
                verdict = "❔ only before correction"
            else:
                verdict = "⚠️ no"
            lines.append(
                f"| {name} | {horizon} | {p['n_eff']} | {_pct(p['accuracy'])} | "
                f"{_pct(p['baseline'])} | {p['p_value']:.3f} | {verdict} |")
    lines += ["",
              f"{tests} tests in this table, so an edge must reach p < {strict:.4f} "
              f"(the usual {predictor.EDGE_P_VALUE} divided by {tests}). "
              "Accuracy and baseline are pooled over walk-forward folds; baseline "
              "is the best constant guess in hindsight for each block."]
    return "\n".join(lines)


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", help="JSON history: a list, a /backup file, or {'history': [...]}")
    src.add_argument("--yahoo", type=int, metavar="DAYS",
                     help="fetch DAYS (max 730) of hourly GC=F and THB=X from Yahoo")
    src.add_argument("--synthetic", type=int, metavar="N",
                     help="an N-hour random walk (smoke test)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--synthetic-macro", action="store_true",
                        help="with --synthetic, add random-walk macro drivers")
    parser.add_argument("--folds", type=int, default=DEFAULT_FOLDS)
    parser.add_argument("--warmup", type=float, default=DEFAULT_WARMUP)
    parser.add_argument("--compare", action="store_true",
                        help="run every candidate (macro, daily) next to the current model")
    parser.add_argument("--only", help="with --compare, run candidates whose name contains this")
    parser.add_argument("--save", help="write the loaded history to this JSON file")
    parser.add_argument("--json", help="write raw results to this JSON file")
    args = parser.parse_args(argv)

    if not predictor.ml_available():
        print("backtest needs the training extras: pip install -r requirements-ml.txt",
              file=sys.stderr)
        return 2

    if args.file:
        history = load_file(args.file)
    elif args.yahoo:
        history = fetch_yahoo(args.yahoo)
    else:
        history = synthetic(args.synthetic, args.seed, macro=args.synthetic_macro)
    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump(history, f)

    info = describe(history)
    coverage = trend = None
    with contextlib.redirect_stdout(io.StringIO()):
        if args.compare:
            results = compare(history, args.folds, args.warmup, args.only)
            coverage = range_coverage(history)
            trend = trend_comparison(history)
        else:
            results = evaluate(history, folds=args.folds, warmup=args.warmup)
    if args.compare:
        print(format_comparison(info, results) + "\n" + format_range(coverage)
              + "\n" + format_trend(trend))
    else:
        print(format_report(info, results))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"info": info, "results": results, "range": coverage,
                       "trend_range": trend}, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
