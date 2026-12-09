"""The monthly report must count only the month asked for, split range misses
by side, and flag stale trend sides without crying wolf."""
import contextlib
import io
from datetime import datetime

import pytest

import backtest
import monthly_report as mr
import rangecast

BKK = mr.BANGKOK_TZ


def _ts(y, m, d, h=20):
    return BKK.localize(datetime(y, m, d, h)).isoformat()


def test_default_month_is_the_one_before_in_bangkok():
    # 00:30 on 1 Jan Bangkok is still 31 Dec in UTC; the report is for December.
    now = BKK.localize(datetime(2027, 1, 1, 0, 30))
    start, end = mr.month_bounds(None, now)
    assert (start.year, start.month, end.year, end.month) == (2026, 12, 2027, 1)
    start, end = mr.month_bounds("2026-11")
    assert start.isoformat().startswith("2026-11-01T00:00:00+07")
    assert end.isoformat().startswith("2026-12-01T00:00:00+07")


def test_live_direction_counts_only_graded_calls_in_the_month():
    start, end = mr.month_bounds("2026-11")
    md = {"predictions": [
        {"ts": _ts(2026, 11, 3), "horizon": "24h", "resolved": True, "correct": True},
        {"ts": _ts(2026, 11, 4), "horizon": "24h", "resolved": True, "correct": False},
        {"ts": _ts(2026, 11, 5), "horizon": "24h", "resolved": True, "void": True},
        {"ts": _ts(2026, 11, 30), "horizon": "24h", "resolved": False},
        {"ts": _ts(2026, 10, 31), "horizon": "24h", "resolved": True, "correct": True},
        {"ts": _ts(2026, 12, 1), "horizon": "24h", "resolved": True, "correct": True},
        {"ts": _ts(2026, 11, 3), "horizon": "4h", "resolved": True, "correct": True},
    ]}
    out = mr.live_direction(md, start, end)
    assert list(out) == ["4h", "24h"]
    assert (out["24h"]["n"], out["24h"]["correct"]) == (2, 1)
    assert out["24h"]["rate"] == 0.5


def test_live_ranges_split_misses_by_side_and_trend():
    start, end = mr.month_bounds("2026-11")
    md = {"ranges": [
        {"ts": _ts(2026, 11, 3), "low": 100, "high": 110, "actual": 99, "resolved": True, "trend": "up"},
        {"ts": _ts(2026, 11, 4), "low": 100, "high": 110, "actual": 111, "resolved": True},
        {"ts": _ts(2026, 11, 5), "low": 100, "high": 110, "actual": 105, "resolved": True, "trend": "up"},
        {"ts": _ts(2026, 11, 6), "low": 100, "high": 110, "resolved": True, "void": True},
        {"ts": _ts(2026, 10, 6), "low": 100, "high": 110, "actual": 50, "resolved": True},
    ]}
    s = mr.live_ranges(md, start, end)
    assert (s["n"], s["inside"], s["below"], s["above"]) == (3, 1, 1, 1)
    assert s["by_trend"]["up"] == {"n": 2, "inside": 1, "below": 1, "above": 0}
    assert s["by_trend"]["centred"]["above"] == 1
    assert mr.live_ranges({"ranges": []}, start, end) is None


def test_sides_drift_is_the_largest_move():
    shipped = {"up": (-1.0, 1.0), "side": (-1.0, 1.0)}
    assert mr.sides_drift({"up": (-1.05, 1.2), "side": (-1.0, 1.0)}, shipped) == pytest.approx(0.2)
    assert mr.sides_drift({}, shipped) is None


def test_replay_uses_the_band_the_bot_ships(monkeypatch):
    seen = []
    real = rangecast.forecast

    def spy(history, *a, **kw):
        seen.append(kw.get("trend"))
        return real(history, *a, **kw)

    monkeypatch.setattr(rangecast, "forecast", spy)
    mr.replay_ranges(backtest.synthetic(1500, 0))
    assert seen and all(t is rangecast.BOT_TREND for t in seen)


def test_report_end_to_end_on_synthetic_history():
    history = backtest.synthetic(1500, 0)
    last = max(t for h in history if (t := mr.predictor._entry_time(h)))
    start, end = mr.month_bounds(None, last)
    report = mr.build(history, {"predictions": [], "ranges": []}, start, end)
    text = mr.format_report(report)
    assert text.startswith(f"# Gold Monitor accuracy, {start:%Y-%m}")
    assert "**Direction:**" in text and "**Range:**" in text and "**Balance:**" in text
    assert report["replay_month"]["n"] > 15
    # Pure noise: the bench must not report a direction edge.
    assert not any(p["has_edge"] for p in report["bench_direction"].values())


def test_cli_needs_some_input():
    with pytest.raises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
        mr.main([])


def _range(n, inside):
    return {"n": n, "inside": inside, "below": n - inside, "above": 0,
            "rate": inside / n, "by_trend": {}}


def test_headline_judges_the_range_on_the_replay_until_live_has_enough():
    report = {"live_range": _range(1, 1), "replay_month": _range(26, 21)}
    line = next(x for x in mr.headline(report) if x.startswith("**Range:**"))
    assert "21/26" in line and "replayed" in line
    report["live_range"] = _range(mr.MIN_LIVE_RANGE, 12)
    line = next(x for x in mr.headline(report) if x.startswith("**Range:**"))
    assert f"12/{mr.MIN_LIVE_RANGE}" in line and "live" in line


def test_live_edge_needs_the_corrected_threshold():
    # 21/30 is p = 0.021: passes 0.05 alone, not 0.05 / 3.
    s = {"n": 30, "correct": 21, "rate": 0.7, "p_value": mr._one_sided(21, 30)}
    assert mr._live_verdict(s, 1) == "✅"
    assert mr._live_verdict(s, 3) == "❔ likely chance"
    assert mr._live_verdict({"rate": 0.4, "p_value": 0.9}, 3) == "–"


def test_a_short_live_range_record_gets_no_verdict():
    s = {**_range(1, 1), "p_value": 1.0, "p_below": 1.0, "p_above": 1.0}
    assert mr._range_row("live, this month", s).endswith("too few evenings |")
    assert "on target" in mr._range_row("replay, this month", s)


# ── The headline reaches the owner ──────────────────────────────

_REPORT = {"month": "2026-11",
           "bench_direction": {"24h": {"has_edge": False}},
           "live_direction": {"24h": {"correct": 19, "n": 30, "rate": 19 / 30}}}


def test_the_telegram_text_is_the_headline_in_html():
    text = mr.telegram_text(_REPORT, "https://github.com/o/r/actions/runs/1?a=1&b=2")
    assert text.startswith("📊 <b>Gold Monitor accuracy, 2026-11</b>")
    assert "• <b>Direction:</b> still a coin flip" in text and "19/30" in text
    assert "**" not in text
    assert '<a href="https://github.com/o/r/actions/runs/1?a=1&amp;b=2">Full report</a>' in text


def test_headline_text_is_escaped(monkeypatch):
    monkeypatch.setattr(mr, "headline", lambda report: ["**Range:** held <80% & more"])
    assert "• <b>Range:</b> held &lt;80% &amp; more" in mr.telegram_text(_REPORT)


def test_cli_sends_it_to_the_owner(monkeypatch, tmp_path):
    import bot_core
    sent = []
    monkeypatch.setattr(bot_core, "TG_BOT_TOKEN", "x")
    monkeypatch.setattr(bot_core, "TG_CHAT_ID", "OWNER")
    monkeypatch.setattr(bot_core, "send_message",
                        lambda text, chat_id="", **kw: sent.append((chat_id, text)) or {"ok": True})
    model = tmp_path / "model.json"
    model.write_text('{"predictions": [], "ranges": []}', encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        assert mr.main(["--model-data", str(model), "--month", "2026-11",
                        "--telegram", "--link", "https://example.test/run"]) == 0
    assert sent and sent[0][0] == "OWNER" and "Full report" in sent[0][1]


def test_no_telegram_credentials_is_not_a_failure(monkeypatch, tmp_path):
    import bot_core
    monkeypatch.setattr(bot_core, "TG_BOT_TOKEN", "")
    model = tmp_path / "model.json"
    model.write_text('{"predictions": [], "ranges": []}', encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mr.main(["--model-data", str(model), "--telegram"]) == 0


# ── The 1-week to 6-month ranges ────────────────────────────────

_WEEKS = {"week_ranges": [
    {"ts": _ts(2026, 10, 25), "low": 100, "high": 110, "actual": 105, "resolved": True},
    {"ts": _ts(2026, 11, 1), "low": 100, "high": 110, "actual": 112, "resolved": True},
    {"ts": _ts(2026, 11, 8), "low": 100, "high": 110, "actual": 101, "resolved": True},
    {"ts": _ts(2026, 11, 15), "low": 100, "high": 110, "resolved": True, "void": True},
    {"ts": _ts(2026, 11, 29), "low": 100, "high": 110, "resolved": False},
]}

_LONG = {"computed": "2026-12-01T03:00:00+07:00", "asof": "2026-11-30",
         "horizons": {"1w": {"windows": 1156, "since": 2003, "held": 80.2},
                      "6m": {"windows": 43, "since": 2004, "held": 82.6}},
         "thb": {"horizons": {"1w": {"held": 80.7}}}}


def test_live_weeks_count_graded_sundays_in_the_month_or_all():
    start, end = mr.month_bounds("2026-11")
    month = mr.live_weeks(_WEEKS, start, end)
    assert (month["n"], month["inside"], month["above"]) == (2, 1, 1)
    every = mr.live_weeks(_WEEKS)
    assert (every["n"], every["inside"]) == (3, 2)
    assert mr.live_weeks({}) is None


def test_the_report_lists_the_longer_ranges_and_the_weekly_record():
    start, end = mr.month_bounds("2026-11")
    report = mr.build(None, {**_WEEKS, "long_range": _LONG}, start, end)
    text = mr.format_report(report)
    assert "## Longer ranges (80% target)" in text
    assert "| 1 week | ~1156 since 2003 | 80.2% | 80.7% | 2/3 so far, 1/2 this month |" in text
    assert "| 6 months | ~43 since 2004 | 82.6% | – | – |" in text
    line = next(x for x in mr.headline(report) if x.startswith("**Weekly range:**"))
    assert "2/3 live weeks so far" in line and "1/2 this month" in line


def test_no_calibration_no_section():
    start, end = mr.month_bounds("2026-11")
    report = mr.build(None, {}, start, end)
    assert "Longer ranges" not in mr.format_report(report)
    assert not any(x.startswith("**Weekly range:**") for x in mr.headline(report))
