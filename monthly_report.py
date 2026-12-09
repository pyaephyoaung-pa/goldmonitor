"""
Monthly accuracy report: how the bot's calls did last month, in one page.

    python monthly_report.py --yahoo 730 --out report.md --json report.json
    python monthly_report.py --file history.json --model-data model_data.json --month 2026-11

Three questions, each answered two ways where it can be:

  1. Direction. Did the UP/DOWN calls beat a coin flip? The LIVE record is
     the calls the bot actually made that month (they are only recorded while
     the market is open, so a frozen weekend price never grades one). The
     BENCH is backtest.py's walk-forward test of the current model over about
     two years, which is the only sample big enough to show an edge at all.
  2. Range. Did the 24h band hold about 80% of the time? Live: the evenings
     the bot recorded. Replay: the band the bot ships today (rangecast.BOT_TREND)
     rebuilt on every evening of the month from Yahoo history.
  3. Balance. Were the misses split about evenly below and above the band?
     A trend-aware band that keeps missing on one side is leaning the wrong
     way. And do TREND_SIDES fitted on the newest two years still match the
     ones in rangecast.py, or is it time to refit?

It also lists the 1-week to 6-month ranges (longrange.py): their nightly
replay on daily gold since 2000, and the weekly band's live record, which a
month adds only four or five weeks to.

A month holds about 22 trading evenings, so one month's range rate swings by
about ±17 points (two standard errors) by chance alone. The report says so
instead of raising alarms.

Run monthly by .github/workflows/monthly-report.yml. Needs requirements-ml.txt
for the bench. Never imported by the bot. With --telegram the headline also goes
to the owner's Telegram: a report that only sits on GitHub is a report nobody
opens.
"""

from __future__ import annotations

import argparse
import contextlib
import html
import io
import json
import math
import re
import sys
from datetime import datetime, timedelta

import backtest
import predictor
import rangecast

BANGKOK_TZ = backtest.BANGKOK_TZ
P = predictor.EDGE_P_VALUE
# A refit is suggested when any fitted side moves this far (sigma units).
SIDES_DRIFT = 0.15
# Live evenings needed before the headline judges the range on the live
# record; below this the replayed month speaks for it.
MIN_LIVE_RANGE = 15


# ── The month ───────────────────────────────────────────────────

def month_bounds(month: str | None = None, now: datetime | None = None) -> tuple:
    """(start, end) of a calendar month in Bangkok time, end exclusive.

    month is "YYYY-MM"; None means the month before `now`.
    """
    if month:
        year, mon = (int(x) for x in month.split("-"))
    else:
        now = (now or datetime.now(BANGKOK_TZ)).astimezone(BANGKOK_TZ)
        year, mon = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
    start = BANGKOK_TZ.localize(datetime(year, mon, 1))
    nxt = (year, mon + 1) if mon < 12 else (year + 1, 1)
    end = BANGKOK_TZ.localize(datetime(*nxt, 1))
    return start, end


def _when(ts) -> datetime | None:
    try:
        t = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    return BANGKOK_TZ.localize(t) if t.tzinfo is None else t


def _in(ts, start: datetime, end: datetime) -> bool:
    t = _when(ts)
    return t is not None and start <= t < end


def _one_sided(k: int, n: int, p: float = 0.5) -> float:
    return predictor._binomial_tail(k, n, p) if n else 1.0


# ── Live record (the bot's own logs, from model_data.json) ──────

def live_direction(model_data: dict, start: datetime, end: datetime) -> dict:
    """{horizon: {"n", "correct", "rate", "p_value"}} for calls made in the
    month and graded since. p_value: one-sided, against a coin flip."""
    out = {}
    for p in model_data.get("predictions") or []:
        if not _in(p.get("ts"), start, end):
            continue
        if not p.get("resolved") or p.get("void") or "correct" not in p:
            continue
        s = out.setdefault(p.get("horizon", "?"), {"n": 0, "correct": 0})
        s["n"] += 1
        s["correct"] += bool(p["correct"])
    for s in out.values():
        s["rate"] = s["correct"] / s["n"]
        s["p_value"] = _one_sided(s["correct"], s["n"])
    return dict(sorted(out.items(), key=lambda kv: int(kv[0].rstrip("h") or 0)
                       if kv[0].rstrip("h").isdigit() else 0))


def _range_summary(graded: list, coverage: float = rangecast.COVERAGE) -> dict | None:
    """graded: [(low, high, after, trend)]."""
    n = len(graded)
    if not n:
        return None
    below = sum(after < low for low, high, after, _ in graded)
    above = sum(after > high for low, high, after, _ in graded)
    inside = n - below - above
    tail = (1 - coverage) / 2
    by_trend = {}
    for low, high, after, tr in graded:
        s = by_trend.setdefault(tr or "centred", {"n": 0, "inside": 0, "below": 0, "above": 0})
        s["n"] += 1
        if after < low:
            s["below"] += 1
        elif after > high:
            s["above"] += 1
        else:
            s["inside"] += 1
    return {"n": n, "inside": inside, "below": below, "above": above,
            "rate": inside / n, "target": coverage,
            "p_value": backtest._two_sided(inside, n, coverage),
            "p_below": backtest._two_sided(below, n, tail),
            "p_above": backtest._two_sided(above, n, tail),
            "by_trend": by_trend}


def live_weeks(model_data: dict, start: datetime | None = None,
               end: datetime | None = None) -> dict | None:
    """The weekly band's graded Sundays, in [start, end) or all of them."""
    graded = [(r["low"], r["high"], r["actual"], None)
              for r in model_data.get("week_ranges") or []
              if (start is None or _in(r.get("ts"), start, end))
              and r.get("resolved") and not r.get("void") and "actual" in r]
    return _range_summary(graded)


def live_ranges(model_data: dict, start: datetime, end: datetime) -> dict | None:
    graded = [(r["low"], r["high"], r["actual"], r.get("trend"))
              for r in model_data.get("ranges") or []
              if _in(r.get("ts"), start, end) and r.get("resolved")
              and not r.get("void") and "actual" in r]
    return _range_summary(graded)


# ── Replay on Yahoo history ─────────────────────────────────────

def _sorted_rows(history: list) -> list:
    rows = [h for h in predictor.priced_points(history)
            if (t := predictor._entry_time(h)) is not None and t.tzinfo is not None]
    rows.sort(key=lambda h: predictor._entry_time(h))
    return rows


def replay_ranges(history: list, start: datetime | None = None,
                  end: datetime | None = None, trend=rangecast.BOT_TREND,
                  hour: int = backtest.RANGE_HOUR,
                  window: int = backtest.FEATURE_WINDOW) -> dict | None:
    """The band the bot ships, rebuilt on each evening in [start, end)."""
    rows = _sorted_rows(history)
    timeline = predictor._timeline(rows)
    graded = []
    for i, row in enumerate(rows):
        t = predictor._entry_time(row)
        if t.astimezone(BANGKOK_TZ).hour != hour:
            continue
        if (start and t < start) or (end and t >= end):
            continue
        rng = rangecast.forecast(rows[max(0, i - window + 1):i + 1], trend=trend)
        if not rng or rng.get("closed"):
            continue
        after, status = predictor._outcome_price(timeline, t, rng["hours"])
        if status == "ok":
            graded.append((rng["low"], rng["high"], after, rng.get("trend")))
    return _range_summary(graded)


def fit_sides(history: list, hours: int = rangecast.HORIZON_HOURS) -> dict:
    """TREND_SIDES fitted on the whole history, as backtest.py prints them."""
    full = rangecast._rows(_sorted_rows(history))
    sigmas = rangecast.ewma_sigmas(full)
    labels = rangecast.trends(full, sigmas)
    signed = rangecast.outcomes(full, sigmas, hours)
    fitted = {}
    for tr in rangecast.TRENDS:
        same = [z for j, z in signed if labels[j] == tr]
        if len(same) >= rangecast.MIN_TREND:
            lo, hi = rangecast.sides(same, rangecast.COVERAGE)
            fitted[tr] = (round(lo, 3), round(hi, 3))
    return fitted


def sides_drift(fitted: dict, shipped: dict = rangecast.TREND_SIDES) -> float | None:
    """Largest move of any side between the shipped and the refitted table."""
    moves = [abs(a - b) for tr in shipped if tr in fitted
             for a, b in zip(shipped[tr], fitted[tr])]
    return max(moves) if moves else None


def bench_direction(history: list) -> dict:
    """Walk-forward pooled result of the current model, per horizon."""
    with contextlib.redirect_stdout(io.StringIO()):
        result = backtest.evaluate(history)
    return {h: r["pooled"] for h, r in result.items() if r["pooled"]}


def build(history: list | None, model_data: dict | None,
          start: datetime, end: datetime) -> dict:
    report = {"month": start.strftime("%Y-%m"), "start": start.isoformat(),
              "end": end.isoformat()}
    if model_data is not None:
        report["live_direction"] = live_direction(model_data, start, end)
        report["live_range"] = live_ranges(model_data, start, end)
        report["live_week"] = live_weeks(model_data, start, end)
        report["live_week_all"] = live_weeks(model_data)
        if isinstance(model_data.get("long_range"), dict):
            report["long_range"] = model_data["long_range"]
    if history:
        report["history"] = backtest.describe(history)
        report["bench_direction"] = bench_direction(history)
        report["replay_month"] = replay_ranges(history, start, end)
        report["replay_all"] = replay_ranges(history)
        fitted = fit_sides(history)
        report["fitted_sides"] = fitted
        report["shipped_sides"] = rangecast.TREND_SIDES
        report["sides_drift"] = sides_drift(fitted)
    return report


# ── Output ──────────────────────────────────────────────────────

def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _noise(n: int, p: float = rangecast.COVERAGE) -> float:
    """Two standard errors of a rate over n trials, in points."""
    return 2 * math.sqrt(p * (1 - p) / n) * 100 if n else 0.0


def _range_row(label: str, s: dict | None) -> str:
    if not s:
        return f"| {label} | – | – | – | – | no graded evenings |"
    if label.startswith("live") and s["n"] < MIN_LIVE_RANGE:
        return (f"| {label} | {s['n']} | {_pct(s['rate'])} | {_pct(s['below'] / s['n'])} | "
                f"{_pct(s['above'] / s['n'])} | too few evenings |")
    ok = min(s["p_value"], s["p_below"], s["p_above"]) >= P
    return (f"| {label} | {s['n']} | {_pct(s['rate'])} | {_pct(s['below'] / s['n'])} | "
            f"{_pct(s['above'] / s['n'])} | {'✅ on target' if ok else '⚠️ off target'} |")


def _range_source(report: dict) -> tuple:
    """(summary, label) the headline and trend table judge the range on: the
    live record once it has MIN_LIVE_RANGE evenings, else the replayed month."""
    live = report.get("live_range")
    if live and live["n"] >= MIN_LIVE_RANGE:
        return live, "live"
    rep = report.get("replay_month")
    if rep:
        return rep, "replayed"
    return live, "live"


def _live_verdict(s: dict, tests: int) -> str:
    """A live hit-rate counts only after a Bonferroni correction over the
    horizons shown: three tests at p < 0.05 pass by chance one time in seven."""
    if s["rate"] <= 0.5 or s["p_value"] >= P:
        return "–"
    return "✅" if s["p_value"] < P / max(1, tests) else "❔ likely chance"


def headline(report: dict) -> list:
    """Three one-line verdicts, the part worth reading if nothing else is."""
    lines = []
    bench = report.get("bench_direction") or {}
    live = report.get("live_direction") or {}
    edge = [h for h, p in bench.items() if p["has_edge"]]
    live24 = live.get("24h")
    live_txt = (f" Live 24h calls last month: {live24['correct']}/{live24['n']} "
                f"({_pct(live24['rate'])})." if live24 else "")
    if bench:
        lines.append("**Direction:** " + (
            f"the bench shows an edge at {', '.join(edge)}." if edge
            else "still a coin flip, no horizon beats the baseline in the walk-forward bench.")
            + live_txt)
    elif live24:
        lines.append("**Direction:**" + live_txt)
    rng, src = _range_source(report)
    if rng:
        lines.append(
            f"**Range:** held {rng['inside']}/{rng['n']} evenings ({_pct(rng['rate'])}, "
            f"{src}) against an 80% target; ±{_noise(rng['n']):.0f} pts is normal "
            f"for one month.")
        miss = rng["below"] + rng["above"]
        lean = ("evenly" if abs(rng["below"] - rng["above"]) <= max(2, miss // 3)
                else "mostly below" if rng["below"] > rng["above"] else "mostly above")
        lines.append(f"**Balance:** {miss} miss{'' if miss == 1 else 'es'}, {rng['below']} below and "
                     f"{rng['above']} above ({lean}).")
    weeks = report.get("live_week_all")
    if weeks:
        month = report.get("live_week")
        lines.append(
            f"**Weekly range:** held {weeks['inside']}/{weeks['n']} live weeks so far "
            f"({_pct(weeks['rate'])}" + (f"; {month['inside']}/{month['n']} this month"
                                         if month else "") + ") against an 80% target.")
    drift = report.get("sides_drift")
    if drift is not None:
        lines.append("**Trend sides:** " + (
            f"refit suggested, a side moved {drift:.2f} sigma." if drift >= SIDES_DRIFT
            else f"still match the shipped ones (largest move {drift:.2f} sigma)."))
    return lines


LONG_LABELS = {"1w": "1 week", "1m": "1 month", "3m": "3 months", "6m": "6 months"}


def _long_range_section(report: dict) -> list:
    """The 1-week to 6-month ranges: nightly replay, plus the week's live record."""
    cal = report.get("long_range")
    if not cal:
        return []
    thb = (cal.get("thb") or {}).get("horizons") or {}
    out = ["", "## Longer ranges (80% target)", "",
           f"Replayed walk-forward on daily gold every night; this is the "
           f"{str(cal.get('computed', '?'))[:10]} run, data to {cal.get('asof', '?')}.", "",
           "| Horizon | Replay windows (USD) | Held (USD) | Held (baht bar) | Live |",
           "|---|---|---|---|---|"]
    for key, label in LONG_LABELS.items():
        h = (cal.get("horizons") or {}).get(key)
        if not h:
            continue
        b = thb.get(key)
        live = "–"
        if key == "1w":
            month, every = report.get("live_week"), report.get("live_week_all")
            if every:
                live = (f"{every['inside']}/{every['n']} so far"
                        + (f", {month['inside']}/{month['n']} this month" if month else ""))
            else:
                live = "no graded weeks yet"
        bar = f"{b['held']}%" if b else "–"
        out.append(f"| {label} | ~{h['windows']} since {h['since']} | {h['held']}% | "
                   f"{bar} | {live} |")
    return out


def format_report(report: dict) -> str:
    out = [f"# Gold Monitor accuracy, {report['month']}", ""]
    out += [f"- {line}" for line in headline(report)]

    out += ["", "## Direction (UP/DOWN calls)", "",
            "| Source | Horizon | Calls (bench: windows) | Hit rate | Baseline | p-value | Edge |",
            "|---|---|---|---|---|---|---|"]
    live = report.get("live_direction") or {}
    for h, s in live.items():
        out.append(f"| live, this month | {h} | {s['n']} | {_pct(s['rate'])} | 50.0% | "
                   f"{s['p_value']:.3f} | {_live_verdict(s, len(live))} |")
    for h, p in (report.get("bench_direction") or {}).items():
        out.append(f"| bench, walk-forward | {h} | {p['n_eff']} | {_pct(p['accuracy'])} | "
                   f"{_pct(p['baseline'])} | {p['p_value']:.3f} | "
                   f"{'✅ yes' if p['has_edge'] else '⚠️ no'} |")
    if report.get("live_direction") is None:
        out.append("| live | – | – | – | – | – | no access to the bot's logs |")

    out += ["", "## 24h range (80% target)", "",
            "| Source | Evenings | Held | Missed below | Missed above | Verdict |",
            "|---|---|---|---|---|---|"]
    if "live_range" in report:
        out.append(_range_row("live, this month", report["live_range"]))
    if "replay_month" in report:
        out.append(_range_row("replay, this month", report["replay_month"]))
        out.append(_range_row("replay, whole history", report["replay_all"]))

    src_range, src_label = _range_source(report)
    by = (src_range or {}).get("by_trend")
    if by:
        out += ["", f"By 7-day trend ({src_label}):", "",
                "| 7-day trend | Evenings | Held | Below | Above |", "|---|---|---|---|---|"]
        for tr, s in by.items():
            out.append(f"| {tr} | {s['n']} | {s['inside']} | {s['below']} | {s['above']} |")

    out += _long_range_section(report)

    if report.get("fitted_sides"):
        out += ["", "## Trend sides", "",
                "| Trend | Shipped | Refit on newest history |", "|---|---|---|"]
        for tr, fit in report["fitted_sides"].items():
            ship = report["shipped_sides"].get(tr)
            out.append(f"| {tr} | {ship} | {fit} |")
        if (report.get("sides_drift") or 0) >= SIDES_DRIFT:
            out += ["", "To refit, paste into `rangecast.py`:", "",
                    f"```python\nTREND_SIDES = {report['fitted_sides']!r}\n```"]

    info = report.get("history") or {}
    out += ["", "---", "",
            f"Month {report['start'][:10]} to {report['end'][:10]} (Bangkok). "
            "Live rows are the bot's own graded calls; a call made on the last "
            "evening may not have matured yet. Replay rows rebuild today's band "
            "from Yahoo hourly gold (COMEX futures in baht)"
            + (f", {info.get('start', '?')[:10]} to {info.get('end', '?')[:10]}" if info else "")
            + ". The whole-history replay is partly in-sample: the shipped trend sides "
            "were fitted on that data. Calibrated means held, below and above "
            f"all pass two-sided tests at p ≥ {P}."]
    return "\n".join(out)


def _load_model_data(args) -> dict | None:
    if args.model_data:
        with open(args.model_data, encoding="utf-8") as f:
            return json.load(f)
    if args.gist:
        import storage
        if not (storage.GIST_ID and storage.GITHUB_TOKEN):
            print("[report] GIST_ID / GIST_GITHUB_TOKEN not set; skipping the live record",
                  file=sys.stderr)
            return None
        data = storage.load_model_data()
        return data if isinstance(data, dict) and data else None
    return None


def telegram_text(report: dict, link: str | None = None) -> str:
    """The headline as a Telegram message (HTML) for the owner."""
    lines = [f"📊 <b>Gold Monitor accuracy, {html.escape(report['month'])}</b>"]
    for line in headline(report):
        lines.append("• " + re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(line)))
    if link:
        lines.append(f'<a href="{html.escape(link, quote=True)}">Full report</a>')
    return "\n".join(lines)


def send_to_owner(text: str) -> bool:
    """Send `text` to the owner's Telegram. False, with a note, if it did not go.

    Never fails the run: the report itself is built and published either way.
    """
    import bot_core  # the bot's sender (HTML fallback, 429 retry); only needed here
    if not (bot_core.TG_BOT_TOKEN and bot_core.TG_CHAT_ID):
        print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set: report not sent",
              file=sys.stderr)
        return False
    resp = bot_core.send_message(text, bot_core.TG_CHAT_ID)
    if not (resp and resp.get("ok")):
        print("Telegram did not accept the report", file=sys.stderr)
        return False
    return True


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--file", help="JSON history, as backtest.py --save writes it")
    src.add_argument("--yahoo", type=int, metavar="DAYS", help="fetch DAYS of hourly history")
    live = parser.add_mutually_exclusive_group()
    live.add_argument("--model-data", help="the bot's model_data.json")
    live.add_argument("--gist", action="store_true",
                      help="read model_data.json from the bot's Gist (GIST_ID, GIST_GITHUB_TOKEN)")
    parser.add_argument("--month", help="YYYY-MM; default: last month in Bangkok time")
    parser.add_argument("--out", help="write the Markdown report here too")
    parser.add_argument("--json", help="write the raw numbers here")
    parser.add_argument("--telegram", action="store_true",
                        help="send the headline to the owner (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)")
    parser.add_argument("--link", help="with --telegram: where the full report is")
    args = parser.parse_args(argv)

    start, end = month_bounds(args.month)
    history = None
    if args.file:
        history = backtest.load_file(args.file)
    elif args.yahoo:
        history = backtest.fetch_yahoo(args.yahoo)
    if history and not predictor.ml_available():
        print("the bench needs the training extras: pip install -r requirements-ml.txt",
              file=sys.stderr)
        return 2
    model_data = _load_model_data(args)
    if history is None and model_data is None:
        parser.error("give history (--file/--yahoo), the bot's logs (--model-data/--gist), or both")

    report = build(history, model_data, start, end)
    text = format_report(report)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, default=str)
    if args.telegram:
        send_to_owner(telegram_text(report, args.link))
    return 0


if __name__ == "__main__":
    sys.exit(main())
