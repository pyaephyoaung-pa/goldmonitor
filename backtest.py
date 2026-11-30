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

BANGKOK_TZ = pytz.timezone("Asia/Bangkok")

# The bot keeps at most this many hourly points, and computes each feature row
# from the history it has. A row here sees the same trailing window, which
# keeps the replay faithful and the indicator maths O(window) instead of O(n).
FEATURE_WINDOW = 720

HORIZONS = {"4h": 4, "12h": 12, "24h": 24}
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


def hourly_grid(gold: dict, fx: dict) -> list:
    """Rows on a gap-free hourly grid from {utc_hour: price} maps.

    The bot stores a point every hour, weekends included, repeating the last
    price while the market is shut. Feeds only have trading hours, so the
    gaps are filled forward the same way; otherwise a "10-point momentum"
    here would span a weekend that the bot's own would not.
    """
    if not gold or not fx:
        return []
    start, end = min(gold), max(gold)
    rows, usd, rate = [], None, None
    t = start
    while t <= end:
        usd = gold.get(t, usd)
        rate = fx.get(t, rate)
        if usd is not None and rate is not None:
            rows.append(_row(t, usd, rate))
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
    return hourly_grid(_yahoo_hourly("GC=F", days), _yahoo_hourly("THB=X", days))


def synthetic(n: int, seed: int = 0, seasonal: float = 0.0) -> list:
    """An hourly random walk. `seasonal` adds a real, learnable daily cycle,
    so the bench can be checked to find an edge where one exists."""
    rnd = random.Random(seed)
    t0 = BANGKOK_TZ.localize(datetime(2025, 1, 1))
    price, rows = 4000.0, []
    for i in range(n):
        t = t0 + timedelta(hours=i)
        price *= 1 + rnd.gauss(0, 0.0015)
        shown = price * (1 + seasonal * math.sin(2 * math.pi * t.hour / 24))
        rows.append({"ts": t.isoformat(), "thb_gram": round(shown, 2),
                     "hour": t.hour, "weekday": t.weekday()})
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


def _score_block(train: list, test: list, horizon: int) -> dict | None:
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
    p_value, n_eff = predictor.edge_significance(acc, baseline, n, horizon)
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
             warmup: float = DEFAULT_WARMUP) -> dict:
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
            scored = _score_block(train, test, horizon)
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


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", help="JSON history: a list, a /backup file, or {'history': [...]}")
    src.add_argument("--yahoo", type=int, metavar="DAYS",
                     help="fetch DAYS (max 730) of hourly GC=F and THB=X from Yahoo")
    src.add_argument("--synthetic", type=int, metavar="N",
                     help="an N-hour random walk (smoke test)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--folds", type=int, default=DEFAULT_FOLDS)
    parser.add_argument("--warmup", type=float, default=DEFAULT_WARMUP)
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
        history = synthetic(args.synthetic, args.seed)
    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump(history, f)

    info = describe(history)
    with contextlib.redirect_stdout(io.StringIO()):
        results = evaluate(history, folds=args.folds, warmup=args.warmup)
    print(format_report(info, results))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"info": info, "results": results}, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
