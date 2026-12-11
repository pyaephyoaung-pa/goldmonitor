"""The expected-range forecast: calibrated on data that behaves like gold,
honest about closed markets, and graded the way the direction calls are."""
import random
from datetime import datetime, timedelta

import pytest
import pytz

import backtest
import gold_monitor
import goldapi
import i18n
import predictor
import rangecast

BKK = pytz.timezone("Asia/Bangkok")


def _walk(n, seed=0, regimes=True, start=datetime(2025, 1, 1)):
    """Hourly gold that only moves while the market is open, with volatility
    regimes and occasional 3x shocks: what the band has to survive."""
    rnd, t0 = random.Random(seed), BKK.localize(start)
    price, vol, out = 4000.0, 0.0015, []
    for i in range(n):
        t = t0 + timedelta(hours=i)
        if regimes and i % 500 == 0:
            vol = rnd.choice([0.0008, 0.0015, 0.003])
        if goldapi.market_should_be_open(t):
            shock = 3 if rnd.random() < 0.02 else 1
            price *= 1 + rnd.gauss(0, vol) * shock
        out.append({"ts": t.isoformat(), "thb_gram": round(price, 2),
                    "hour": t.hour, "weekday": t.weekday()})
    return out


def test_band_holds_about_as_often_as_it_claims():
    for seed in (0, 1):
        cov = backtest.range_coverage(_walk(24 * 365, seed))
        assert cov["n"] > 250
        assert 0.72 <= cov["rate"] <= 0.88, cov


def test_band_widens_when_the_market_gets_jumpy():
    calm = _walk(720, 0, regimes=False)
    jumpy = calm[:600]
    price = jumpy[-1]["thb_gram"]
    rnd = random.Random(1)
    for row in calm[600:]:
        t = datetime.fromisoformat(row["ts"])
        if goldapi.market_should_be_open(t):
            price *= 1 + rnd.gauss(0, 0.006)
        jumpy.append({**row, "thb_gram": round(price, 2)})
    assert rangecast.forecast(jumpy)["pct"] > 1.5 * rangecast.forecast(calm)["pct"]


def test_band_is_centred_on_the_price():
    rng = rangecast.forecast(_walk(720))
    assert rng["low"] < rng["price"] < rng["high"]
    assert abs(rng["high"] / rng["price"] - rng["price"] / rng["low"]) < 1e-4


def test_friday_evening_counts_only_the_hours_left_before_the_close():
    friday = BKK.localize(datetime(2026, 1, 9, 20))     # 07:00 Friday in New York
    tuesday = BKK.localize(datetime(2026, 1, 6, 20))
    assert rangecast.open_hours(friday) < 12
    assert rangecast.open_hours(tuesday) == 23            # minus the 17:00 pause


def test_a_window_with_the_market_shut_has_no_range():
    history = _walk(720, start=datetime(2025, 12, 1))
    saturday = BKK.localize(datetime(2026, 1, 10, 20))
    assert rangecast.forecast(history, now=saturday) == {"closed": True, "hours": 24}
    assert rangecast.format_block({"closed": True, "hours": 24}, None) == ""


def test_too_little_history_gives_no_range():
    assert rangecast.forecast(_walk(30)) is None
    assert rangecast.forecast([]) is None


def test_k_is_measured_not_assumed_once_there_is_history():
    rng = rangecast.forecast(_walk(720))
    assert rng["calibrated"] is True
    short = rangecast.forecast(_walk(150))
    assert short["calibrated"] is False and short["k"] == round(rangecast.NORMAL_K, 3)


def test_sigma_ignores_weekend_repeats():
    rows = predictor._timeline(_walk(24 * 14, regimes=False))
    sigmas = rangecast.ewma_sigmas(list(zip(*rows)))
    # Across a weekend the price is flat; sigma must not decay towards zero.
    known = [s for s in sigmas if s]
    assert min(known) > 0.5 * max(known)


def _rng(low, high, price=100.0):
    return {"price": price, "low": low, "high": high, "pct": 1.0,
            "hours": 24, "coverage": 0.8}


def test_ranges_are_recorded_and_graded():
    history = _walk(100, regimes=False)
    md = {}
    t0 = history[10]["ts"]
    price = history[10]["thb_gram"]
    assert rangecast.record(md, _rng(price - 1, price + 1, price), t0)
    assert rangecast.record(md, _rng(price * 2, price * 3, price), t0)
    assert not rangecast.record(md, {"closed": True}, t0)
    assert rangecast.resolve(md, history)
    first, second = md["ranges"]
    assert first["resolved"] and second["resolved"]
    assert second["inside"] is False
    # Nothing matured since: no change, no write.
    assert rangecast.resolve(md, history) is False


def test_pending_ranges_wait_and_gaps_are_voided():
    history = _walk(100, regimes=False)
    md = {"ranges": [
        {**_rng(1, 2), "ts": history[-1]["ts"], "resolved": False},
        {**_rng(1, 2), "ts": "not a time", "resolved": False},
    ]}
    rangecast.resolve(md, history)
    assert md["ranges"][0]["resolved"] is False
    assert md["ranges"][1]["void"] is True


def test_track_needs_enough_graded_ranges():
    graded = [{"resolved": True, "inside": i % 4 != 0} for i in range(8)]
    assert rangecast.track({"ranges": graded[:4]}) is None
    got = rangecast.track({"ranges": graded})
    assert {k: got[k] for k in ("n", "inside", "rate")} == {"n": 8, "inside": 6, "rate": 75}


def test_each_night_records_width_and_which_side_a_miss_fell():
    history = _walk(100, regimes=False)
    md = {}
    t0 = history[10]["ts"]
    price = history[10]["thb_gram"]
    rangecast.record(md, _rng(price * 0.99, price * 1.01, price), t0)   # wide
    rangecast.record(md, _rng(price * 2, price * 3, price), t0)        # band above: missed below
    rangecast.record(md, _rng(price / 3, price / 2, price), t0)        # band below: missed above
    assert md["ranges"][0]["width_pct"] == pytest.approx(2.0, abs=0.01)
    rangecast.resolve(md, history)
    assert [r["miss"] for r in md["ranges"][1:]] == ["below", "above"]
    assert md["ranges"][0]["miss"] in (None, "below", "above")
    assert (md["ranges"][0]["miss"] is None) == md["ranges"][0]["inside"]


def test_track_splits_misses_and_held_share_by_trend():
    def r(inside, trend=None, miss=None, width=2.0):
        out = {"resolved": True, "inside": inside, "low": 100, "high": 110,
               "actual": 105 if inside else (90 if miss == "below" else 120),
               "width_pct": width}
        if trend:
            out["trend"] = trend
        return out
    ranges = [r(True, "up"), r(True, "up"), r(False, "up", "below"),
              r(True, "down", width=4.0), r(False, None, "above"),
              # Graded before "miss" and "width_pct" were stored.
              {"resolved": True, "inside": False, "low": 100, "high": 110, "actual": 99}]
    got = rangecast.track({"ranges": ranges})
    assert (got["n"], got["inside"], got["below"], got["above"]) == (6, 3, 2, 1)
    assert got["mean_width"] == pytest.approx(2.4)
    assert got["by_trend"]["up"] == {"n": 3, "inside": 2, "rate": 67}
    assert got["by_trend"]["down"]["rate"] == 100
    assert got["by_trend"]["centred"] == {"n": 2, "inside": 0, "rate": 0}


def test_log_is_capped():
    md = {}
    for i in range(rangecast.RANGE_LOG_CAP + 10):
        rangecast.record(md, _rng(1, 2), f"2026-01-01T00:00:{i % 60:02d}+07:00")
    assert len(md["ranges"]) == rangecast.RANGE_LOG_CAP


def test_block_renders_in_every_language():
    rng = {**_rng(3050.4, 3120.6), "pct": 1.12}
    record = {"n": 20, "inside": 16, "rate": 80}
    for lang in i18n.LANGUAGES:
        text = rangecast.format_block(rng, record, lang)
        assert "3,050" in text and "3,121" in text and "1.12" in text
        assert "16/20" in text and "80%" in text
    assert "16/20" not in rangecast.format_block(rng, None, "en")


def test_predict_message_shows_the_range_to_everyone():
    msg = predictor.format_prediction_message(
        {"technical_analysis": {}, "range_text": "\n📏 RANGE"}, "en", show_ml=False)
    assert "📏 RANGE" in msg


def test_evening_summary_shows_and_records_the_range(monkeypatch):
    """End to end through the monitor: 30 days of history at 20:00 on a
    Friday, the range reaches every subscriber and is stored for grading.

    Every module is reached through gold_monitor's own references: another
    test re-imports storage and bot_core, and patching a fresh copy would
    miss the one the monitor calls.
    """
    gm = gold_monitor
    storage, bot_core = gm.storage, gm.bot_core
    at = BKK.localize(datetime(2026, 9, 25, 20, 0))

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at if tz is None else at.astimezone(tz)

    model = {"predictions": []}
    files = {
        storage.DAY_STATE_FILE: {
            "date": "2026-09-25", "open_price": 4500.0, "day_low": 4480.0,
            "day_high": 4520.0, "prev_close": 4500.0, "last_price": 4500.0,
            "morning_sent": True, "evening_sent": False, "notified_gap": True},
        storage.PRICE_HISTORY_FILE: _walk(720, start=datetime(2026, 8, 26, 20)),
        storage.MODEL_DATA_FILE: model,
    }
    monkeypatch.setattr(storage, "_read_file", lambda f, fresh=False: files.get(
        f, [] if f in (storage.PRICE_HISTORY_FILE, storage.BUY_LOG_FILE) else {}))
    monkeypatch.setattr(storage, "_write_file", lambda f, d: files.__setitem__(f, d) or True)
    monkeypatch.setattr(storage, "get_subscribers_and_prefs", lambda: (["alice"], {}))
    monkeypatch.setattr(storage, "pop_triggered_alerts", lambda *p: [])
    monkeypatch.setattr(storage, "datetime", _Clock)
    monkeypatch.setattr(gm.goldapi, "get_gold_price", lambda retries=2: (4600.0, 2450.0, 34.0))
    monkeypatch.setattr(gm, "datetime", _Clock)
    monkeypatch.setattr(gm, "TG_BOT_TOKEN", "x")
    monkeypatch.setattr(gm, "TG_CHAT_ID", "owner")
    monkeypatch.setattr(gm.time, "sleep", lambda s: None)
    monkeypatch.setattr(gm.signals, "fetch_macro", lambda: {})
    monkeypatch.setattr(gm.signals, "format_macro_block", lambda *a, **k: "")
    monkeypatch.setattr(bot_core, "warn_owner_if_webhook_broken", lambda st: False)
    received = {}
    monkeypatch.setattr(bot_core, "send_message",
                        lambda text, chat_id="": (received.setdefault(chat_id, []).append(text),
                                                  {"ok": True})[1])
    gm.main()

    for chat in ("owner", "alice"):
        assert any("📏" in m for m in received.get(chat, [])), f"{chat} did not get the range"
    assert len(model["ranges"]) == 1 and model["ranges"][0]["resolved"] is False


# ── Trend-aware range ───────────────────────────────────────────

def _drift(n, drift, seed=0, start=datetime(2025, 1, 1), block=None):
    """A walk with a steady drift per open hour. With `block`, the drift
    flips sign every `block` hours: trends that persist, so the 7-day trend
    really does say which way the next day leans."""
    rnd, t0 = random.Random(seed), BKK.localize(start)
    price, out = 4000.0, []
    for i in range(n):
        t = t0 + timedelta(hours=i)
        d = drift if not block or (i // block) % 2 == 0 else -drift
        if goldapi.market_should_be_open(t):
            price *= 1 + d + rnd.gauss(0, 0.0015)
        out.append({"ts": t.isoformat(), "thb_gram": round(price, 2),
                    "hour": t.hour, "weekday": t.weekday()})
    return out


def _labels(history):
    rows = rangecast._rows(history)
    return rangecast.trends(rows, rangecast.ewma_sigmas(rows))


def test_trend_is_read_from_the_week_in_sigma_units():
    assert _labels(_drift(720, 0.0008))[-1] == "up"
    assert _labels(_drift(720, -0.0008))[-1] == "down"
    # Less than a week of history: no trend to tell.
    assert _labels(_drift(150, 0.0008))[-1] is None


def test_trend_band_leans_with_the_trend():
    up = rangecast.forecast(_drift(720, 0.0008), trend="window")
    assert up["trend"] == "up" and up["up_pct"] > up["down_pct"]
    assert up["low"] <= up["price"] < up["high"]
    down = rangecast.forecast(_drift(720, -0.0008), trend="window")
    assert down["trend"] == "down" and down["down_pct"] > down["up_pct"]


def test_trend_band_falls_back_to_centred_without_enough_of_that_trend():
    history = _drift(720, 0.0008)
    rng = rangecast.forecast(history, trend={"down": (-2.0, 1.0)})
    assert "trend" not in rng
    assert rng == rangecast.forecast(history)
    rng = rangecast.forecast(history, trend={"up": (-0.5, 2.0)})
    assert rng["trend"] == "up" and rng["up_pct"] > rng["down_pct"]


def test_sides_always_contain_todays_price():
    assert rangecast.sides([0.5 + i / 100 for i in range(200)]) == (0.0, rangecast._quantile(
        [0.5 + i / 100 for i in range(200)], 0.9))


def test_bot_uses_the_sides_fitted_on_two_years():
    assert rangecast.BOT_TREND is rangecast.TREND_SIDES
    assert set(rangecast.TREND_SIDES) == set(rangecast.TRENDS)
    for lo, hi in rangecast.TREND_SIDES.values():
        assert lo < 0 < hi
    rng = rangecast.forecast(_drift(720, 0.0008), trend=rangecast.BOT_TREND)
    assert rng["trend"] == "up" and rng["up_pct"] > rng["down_pct"]


def test_trend_block_renders_in_every_language():
    rng = {**_rng(3050.4, 3120.6), "trend": "up", "up_pct": 2.0, "down_pct": 1.1}
    for lang in i18n.LANGUAGES:
        text = rangecast.format_block(rng, None, lang)
        assert "+2.0%" in text and "1.1%" in text and "3,050" in text
        assert i18n.t("range.trend_up", lang) in text
    md = {}
    rangecast.record(md, rng, "2026-01-01T20:00:00+07:00")
    assert md["ranges"][0]["trend"] == "up"


def test_comparison_finds_no_lean_in_a_trendless_walk():
    cmp = backtest.trend_comparison(_walk(24 * 300, 4))
    assert cmp["n"] > 150
    assert not any(v.get("ships") for v in cmp["variants"].values())
    assert set(cmp["by_trend"]) <= set(rangecast.TRENDS)
    assert "Trend-aware range" in backtest.format_trend(cmp)
    for lo, hi in cmp["fitted"].values():
        assert lo <= 0 <= hi
    assert "TREND_SIDES = {" in backtest.format_trend(cmp)


def test_comparison_rewards_a_lean_when_trends_persist():
    cmp = backtest.trend_comparison(_drift(24 * 300, 0.0006, block=24 * 30))
    assert cmp["variants"]["trend/all"]["gain"] > 0
    moves = cmp["moves"]
    assert moves["up"]["p50"] > 0 > moves["down"]["p50"]


def test_range_is_shown_in_dollars_per_ounce_when_spot_is_known():
    history = _walk(720)
    history[-1]["usd_oz"] = 4200.0
    rng = rangecast.forecast(history)
    assert rng["usd_low"] < 4200.0 < rng["usd_high"]
    assert abs(rng["usd_high"] / 4200.0 - rng["high"] / rng["price"]) < 1e-4
    for lang in i18n.LANGUAGES:
        text = rangecast.format_block(rng, None, lang)
        assert f"${rng['usd_low']:,.0f}" in text and "/oz" in text and "฿" not in text
    # Older rows without spot keep the baht band.
    del history[-1]["usd_oz"]
    assert "฿" in rangecast.format_block(rangecast.forecast(history), None, "en")
