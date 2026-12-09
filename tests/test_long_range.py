"""The 1-week and 1/3/6-month ranges in /predict (longrange.py).

They are volatility bands from gold's daily closes since 2000, recalibrated
each night, with the share of past bands that held shown on every line.
These tests pin the arithmetic, the walk-forward replay never seeing an
outcome before its band is drawn, staleness, and where the lines sit.
"""
import datetime as _dt
import math
import random
import statistics

import pytz

import bot_core
import i18n
import longrange
import predictor
import storage
from test_ml_dependencies import _store_with_history, _training_run

# Captured before conftest swaps in the offline stub for each test.
REAL_FETCH = longrange.fetch_daily_closes

BKK = pytz.timezone("Asia/Bangkok")
NOW = _dt.datetime(2026, 12, 9, 3, 0, tzinfo=_dt.timezone.utc)


def _walk(n, seed=1, vol=0.01, start=1000.0):
    """[(ts, close)] daily random walk, a day apart."""
    rnd = random.Random(seed)
    t0 = int(_dt.datetime(2000, 1, 3, tzinfo=_dt.timezone.utc).timestamp())
    price, rows = start, []
    for i in range(n):
        rows.append((t0 + i * 86400, price))
        price *= math.exp(rnd.gauss(0, vol))
    return rows


def _cal(**over):
    cal = {
        "version": longrange.VERSION,
        "computed": NOW.isoformat(),
        "asof": "2026-12-09",
        "closes": 6595,
        "horizons": {
            "1w": {"days": 5, "level": 0.8, "lo_z": -1.2, "hi_z": 1.4, "sigma": 0.012,
                   "held": 80.2, "tested": 5782, "windows": 1156, "since": 2003},
            "1m": {"days": 21, "level": 0.8, "lo_z": -1.0, "hi_z": 1.5, "sigma": 0.01,
                   "held": 80.1, "tested": 5750, "windows": 273, "since": 2003},
            "3m": {"days": 63, "level": 0.85, "lo_z": -1.0, "hi_z": 1.8, "sigma": 0.01,
                   "held": 80.5, "tested": 5666, "windows": 89, "since": 2004},
            "6m": {"days": 126, "level": 0.9, "lo_z": -1.1, "hi_z": 2.2, "sigma": 0.01,
                   "held": 82.6, "tested": 5540, "windows": 43, "since": 2004},
        },
    }
    cal.update(over)
    return cal


# ── The arithmetic ──────────────────────────────────────────────

def test_rolling_sigma_is_the_sample_sd_of_the_window_before_each_day():
    prices = [p for _, p in _walk(40, vol=0.02)]
    rets = [math.log(b / a) for a, b in zip(prices, prices[1:])]
    sig = longrange.rolling_sigmas(prices, n=10)
    assert sig[9] is None
    assert math.isclose(sig[10], statistics.stdev(rets[0:10]), rel_tol=1e-9)
    assert math.isclose(sig[25], statistics.stdev(rets[15:25]), rel_tol=1e-9)


def test_ewma_sigma_follows_the_recursion_and_starts_late():
    prices = [100.0, 101.0, 99.0, 100.5, 102.0]
    sig = longrange.ewma_sigmas(prices, lam=0.9, start=3)
    r = [math.log(b / a) for a, b in zip(prices, prices[1:])]
    var = r[0] ** 2
    for x in r[1:3]:
        var = 0.9 * var + 0.1 * x * x
    assert sig[:3] == [None, None, None]
    assert math.isclose(sig[3], math.sqrt(var), rel_tol=1e-12)


def test_a_band_is_the_quantiles_scaled_by_its_own_sigma_and_horizon():
    rows = longrange.bands(_cal(), 4000.0)
    assert [b["key"] for b in rows] == ["1w", "1m", "3m", "6m"]
    week, month = rows[0], rows[1]
    scale = 0.01 * math.sqrt(21)
    assert month["low"] == round(4000 * math.exp(-1.0 * scale), 2)
    assert month["high"] == round(4000 * math.exp(1.5 * scale), 2)
    assert month["down_pct"] == round((1 - math.exp(-scale)) * 100, 1)
    # The week uses its own (EWMA) sigma, not the months' two-year one.
    assert week["high"] == round(4000 * math.exp(1.4 * 0.012 * math.sqrt(5)), 2)
    assert all(a["high"] < b["high"] for a, b in zip(rows, rows[1:])), "longer is wider"


def test_too_little_history_gives_no_calibration():
    assert longrange.calibrate(_walk(longrange.MIN_CLOSES - 1)) is None
    assert longrange.calibrate([]) is None


def test_a_calibrated_band_holds_close_to_its_target_on_a_random_walk():
    cal = longrange.calibrate(_walk(2600, seed=7), now=NOW)
    assert set(cal["horizons"]) == {"1w", "1m", "3m", "6m"}
    assert cal["horizons"]["1w"]["sigma"] > 0
    assert 70 <= cal["horizons"]["1w"]["held"] <= 90
    one = cal["horizons"]["1m"]
    assert one["lo_z"] < 0 < one["hi_z"]
    # A random walk has no trends, so the plain 80% quantiles should hold
    # about 80% there; the wider long-horizon ones hold more.
    assert 70 <= one["held"] <= 90, one
    assert cal["horizons"]["6m"]["held"] >= one["held"] - 5
    assert cal["computed"] == NOW.isoformat()
    assert one["windows"] == one["tested"] // 21


def test_the_replay_grades_no_band_before_enough_outcomes_were_known():
    """Origin t may use only moves that ENDED by t: the first graded origin
    is at least VOL_DAYS (first sigma) + MIN_PAST moves + one horizon in."""
    rows = _walk(1600, seed=3)
    prices = [p for _, p in rows]
    sig = longrange.rolling_sigmas(prices)
    h = longrange._horizon(prices, sig, 21, 0.8)
    assert h["first"] >= longrange.VOL_DAYS + longrange.MIN_PAST - 1 + 21
    assert h["tested"] == len(prices) - 21 - h["first"]


def test_the_replay_does_not_change_when_only_the_last_outcome_moves():
    """Changing the final close changes ONE outcome (the last origin's), never
    the bands drawn before it: a leak would shift several grades."""
    rows = _walk(1600, seed=5)
    prices = [p for _, p in rows]
    a = longrange._horizon(prices, longrange.rolling_sigmas(prices), 21, 0.8)
    bumped = prices[:-1] + [prices[-1] * 1.5]
    b = longrange._horizon(bumped, longrange.rolling_sigmas(bumped), 21, 0.8)
    held_a = round(a["held"] * a["tested"] / 100)
    held_b = round(b["held"] * b["tested"] / 100)
    assert a["tested"] == b["tested"]
    assert abs(held_a - held_b) <= 1


# ── Fetching ────────────────────────────────────────────────────

class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_the_fetch_drops_empty_closes(monkeypatch):
    payload = {"chart": {"result": [{
        "timestamp": [1, 2, 3, 4],
        "indicators": {"quote": [{"close": [10.0, None, 0, 11.5]}]}}]}}
    seen = {}

    def get(url, params=None, headers=None, timeout=None):
        seen.update(url=url, params=params)
        return _Resp(payload)

    monkeypatch.setattr(longrange.requests, "get", get)
    assert REAL_FETCH() == [(1, 10.0), (4, 11.5)]
    assert "GC=F" in seen["url"] and seen["params"]["interval"] == "1d"


def test_a_failed_fetch_is_an_empty_list(monkeypatch):
    def boom(*a, **k):
        raise OSError("down")

    monkeypatch.setattr(longrange.requests, "get", boom)
    assert REAL_FETCH() == []


# ── What /predict shows ─────────────────────────────────────────

HISTORY_USD = [{"thb_gram": 4000.0, "usd_oz": 3780.0}]


def test_the_block_shows_four_horizons_in_dollars_with_their_record():
    block = longrange.format_block(_cal(), HISTORY_USD, "en", now=NOW)
    assert "Longer-term likely ranges" in block and "aim 80%" in block
    for label in ("1 week:", "1 month:", "3 months:", "6 months:"):
        assert label in block
    assert "$" in block and "฿" not in block
    assert "held 80% in tests" in block and "held 83% in tests" in block
    assert "not a direction" in block


def test_without_spot_the_block_is_in_baht():
    block = longrange.format_block(_cal(), [{"thb_gram": 4000.0}], "en", now=NOW)
    assert "฿" in block and "$" not in block


def test_every_language_renders():
    for lang in ("en", "my", "th"):
        block = longrange.format_block(_cal(), HISTORY_USD, lang, now=NOW)
        assert block.count("\n") == 6, (lang, block)


def test_a_stale_or_foreign_calibration_is_not_shown():
    old = _cal(computed=(NOW - _dt.timedelta(days=8)).isoformat())
    assert longrange.format_block(old, HISTORY_USD, "en", now=NOW) == ""
    assert longrange.format_block(_cal(version=0), HISTORY_USD, "en", now=NOW) == ""
    assert longrange.format_block(None, HISTORY_USD, "en", now=NOW) == ""
    assert longrange.format_block(_cal(), [], "en", now=NOW) == ""


def test_predict_puts_long_ranges_under_the_24h_one_and_headlines_last():
    prediction = {
        "technical_analysis": {"current_price": 4000.0, "overall_signal": "NEUTRAL",
                               "buy_score": 0.0},
        "ta_outlook": "➡️ NEUTRAL",
        "range_text": "\n📏 Next 24h likely range (80%): $3,700 – $3,850",
        "long_range_text": longrange.format_block(_cal(), HISTORY_USD, "en", now=NOW),
        "news_text": "\n📰 <b>Recent headlines</b>\n  • Gold steady",
    }
    msg = predictor.format_prediction_message(prediction, "en")
    assert msg.index("Next 24h") < msg.index("Longer-term") < msg.index("Recent headlines")
    assert msg.rstrip().endswith("Gold steady")


def test_cmd_predict_reads_the_stored_calibration_and_headlines(monkeypatch):
    sent = {}
    t0 = BKK.localize(_dt.datetime(2026, 12, 8, 0, 0))
    history = [{"ts": (t0 + _dt.timedelta(hours=i)).isoformat(),
                "thb_gram": 4000.0 + i, "usd_oz": 3780.0 + i} for i in range(20)]
    cal = _cal(computed=_dt.datetime.now(_dt.timezone.utc).isoformat())
    monkeypatch.setattr(storage, "get_price_history", lambda: history)
    monkeypatch.setattr(storage, "load_model_data", lambda: {"long_range": cal})
    monkeypatch.setattr(bot_core.news, "fetch_headlines",
                        lambda *a, **k: [{"title": "Gold holds near record", "url": "",
                                          "domain": "example.com", "seen": None}])
    monkeypatch.setattr(bot_core, "send_message",
                        lambda text, chat_id="": sent.__setitem__("msg", text))

    bot_core.cmd_predict("SOMEONE", "en")

    msg = sent["msg"]
    assert "1 week:" in msg and "6 months:" in msg and "held 83% in tests" in msg
    assert "Gold holds near record" in msg


# ── The nightly job ─────────────────────────────────────────────

def _ranged(rows, spread=0.004):
    """(ts, close) -> (ts, close, high, low), a fixed spread either side."""
    return [(t, c, c * (1 + spread), c * (1 - spread)) for t, c in rows]


def _fetch_by_symbol(symbol=longrange.SYMBOL, with_range=False):
    """Gold for GC=F, a baht rate around 33 for THB=X, on the same days."""
    if symbol == longrange.FX_SYMBOL:
        rows = _walk(1600, seed=11, vol=0.003, start=33.0)
    else:
        rows = _walk(1600)
    return _ranged(rows) if with_range else rows


def test_the_nightly_run_stores_a_calibration(monkeypatch):
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    monkeypatch.setattr(longrange, "fetch_daily_closes", _fetch_by_symbol)
    store = _store_with_history()
    store[storage.MODEL_DATA_FILE] = {"long_range_tried": "2026-06-17T05:00:00+07:00"}

    _, files = _training_run(monkeypatch, store)

    stored = files[storage.MODEL_DATA_FILE]
    cal = stored["long_range"]
    assert cal["version"] == longrange.VERSION
    assert cal["computed"].startswith("2026-06-18")
    assert set(cal["horizons"]) == {"1w", "1m", "3m", "6m"}
    assert set(cal["thb"]["horizons"]) == {"1w", "1m", "3m", "6m"}
    assert "long_range_tried" not in stored, "a success clears the failure mark"


def test_it_is_calibrated_once_a_day(monkeypatch):
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    calls = []
    monkeypatch.setattr(longrange, "refresh", lambda now=None: calls.append(now))
    store = _store_with_history()
    store[storage.MODEL_DATA_FILE] = {
        "ml_warned_on": "2026-06-18",
        "long_range": _cal(computed="2026-06-18T03:00:00+07:00")}

    _training_run(monkeypatch, store)

    assert calls == []


def test_a_failed_fetch_waits_an_hour_before_trying_again(monkeypatch):
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    calls = []
    monkeypatch.setattr(longrange, "refresh", lambda now=None: calls.append(now))
    store = _store_with_history()

    _, files = _training_run(monkeypatch, store)
    assert len(calls) == 1
    assert files[storage.MODEL_DATA_FILE]["long_range_tried"].startswith("2026-06-18T03")

    # Same hour, next five-minute run: no second fetch.
    later = BKK.localize(_dt.datetime(2026, 6, 18, 3, 5))
    _training_run(monkeypatch, files, at=later)
    assert len(calls) == 1


def test_a_failing_calibration_does_not_cost_the_retrain(monkeypatch):
    monkeypatch.setattr(longrange, "refresh", lambda now=None: 1 / 0)
    monkeypatch.setattr(predictor, "train_model", lambda h: {
        "models": {}, "last_trained": "2026-06-18T03:00:00+07:00"})

    _, files = _training_run(monkeypatch, _store_with_history())

    assert files[storage.MODEL_DATA_FILE]["last_trained"].startswith("2026-06-18")


# ── Baht bar prices ─────────────────────────────────────────────

def _cal_thb(**over):
    cal = _cal(**over)
    cal["thb"] = {"asof": "2026-12-09", "closes": 5082, "horizons": {
        k: dict(v, held=v["held"] + 1, sigma=v["sigma"] * 0.95)
        for k, v in cal["horizons"].items()}}
    return cal


def test_baht_rows_pair_gold_and_the_rate_by_day_and_drop_misprints():
    day = 86400
    gold = [(0, 3000.0), (day, 3010.0), (2 * day, 3020.0), (3 * day, 3030.0)]
    fx = [(3600, 33.0), (day + 3600, 1.0), (3 * day + 7200, 32.5)]
    assert longrange.baht_rows(gold, fx) == [(0, 3000.0 * 33.0), (3 * day, 3030.0 * 32.5)]


def test_refresh_keeps_the_dollar_bands_when_the_baht_rate_fails(monkeypatch):
    monkeypatch.setattr(longrange, "fetch_daily_closes",
                        lambda symbol=longrange.SYMBOL, with_range=False:
                        [] if symbol == longrange.FX_SYMBOL else _ranged(_walk(1600)))
    cal = longrange.refresh(NOW)
    assert cal and "thb" not in cal
    assert longrange.bands(cal, 60000.0, "thb") == []


def test_bar_lines_use_the_baht_calibration_on_the_bar_price():
    block = longrange.format_block(_cal_thb(), HISTORY_USD, "en", now=NOW)
    assert block.count("🏪 Bar") == 4
    assert "before the shop's buy/sell spread" in block
    bar = longrange.gold_breakdown(4000.0)["baht_9650"]
    week = longrange.bands(_cal_thb(), bar, "thb")[0]
    assert longrange.fmt(week["low"]) in block and longrange.fmt(week["high"]) in block
    assert "held 81%" in block, "the baht record, not the dollar one"


def test_without_a_baht_calibration_there_are_no_bar_lines():
    block = longrange.format_block(_cal(), HISTORY_USD, "en", now=NOW)
    assert "🏪" not in block


def test_bar_lines_render_in_every_language():
    for lang in ("en", "my", "th"):
        block = longrange.format_block(_cal_thb(), HISTORY_USD, lang, now=NOW)
        assert block.count("🏪") == 5, (lang, block)


# ── The weekly live record ──────────────────────────────────────

SUNDAY = BKK.localize(_dt.datetime(2026, 12, 6, 20, 0))


def _hourly(start, hours, usd=3800.0, step=0.0, thb_per_usd=1.07):
    return [{"ts": (start + _dt.timedelta(hours=i)).isoformat(),
             "thb_gram": (usd + step * i) * thb_per_usd, "usd_oz": usd + step * i}
            for i in range(hours)]


def _evening_store(at, model_data, hours=150):
    """A quiet evening at `at`, ending at the price _training_run serves
    (฿4,500/g, $2,400/oz), so no rise or drop alert crowds the summary. It
    creeps rather than sits flat: a flat feed trips the frozen-source
    failover, which would go looking for another price online."""
    step = 0.05
    return {
        storage.PRICE_HISTORY_FILE: _hourly(at - _dt.timedelta(hours=hours), hours,
                                            usd=2400.0 - step * hours, step=step,
                                            thb_per_usd=4500.0 / 2400.0),
        storage.DAY_STATE_FILE: {
            "date": at.strftime("%Y-%m-%d"), "open_price": 4500.0, "day_low": 4500.0,
            "day_high": 4500.0, "prev_close": 4500.0, "last_price": 4500.0,
            "morning_sent": True, "evening_sent": False, "notified_gap": True},
        storage.MODEL_DATA_FILE: model_data,
    }


def _evening_run(monkeypatch, store, at):
    import gold_monitor
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    monkeypatch.setattr(gold_monitor.news, "fetch_headlines", lambda *a, **k: [])
    # The evening flushes model data with the day state in one multi-file
    # write; send it through the single-file stub _training_run installs.
    monkeypatch.setattr(storage, "_write_files",
                        lambda d: all(storage._write_file(f, v) for f, v in d.items()))
    return _training_run(monkeypatch, store, at=at)


def test_the_week_band_is_the_1w_band_on_the_latest_price():
    history = _hourly(SUNDAY - _dt.timedelta(hours=5), 6)
    band = longrange.week_band(_cal_thb(), history, NOW)
    assert band["key"] == "1w" and band["basis"] == "usd" and band["price"] == 3800.0
    assert band["low"] < 3800.0 < band["high"]
    assert band["bar"]["low"] < band["bar"]["high"]
    assert longrange.week_band(_cal(version=0), history, NOW) is None


def test_a_sunday_band_is_stored_once():
    md = {}
    band = {"basis": "usd", "price": 3800.0, "low": 3600.0, "high": 4000.0}
    assert longrange.record_week(md, band, SUNDAY.isoformat())
    assert not longrange.record_week(md, band, (SUNDAY + _dt.timedelta(hours=1)).isoformat())
    assert not longrange.record_week(md, None, SUNDAY.isoformat())
    assert md["week_ranges"] == [{"ts": SUNDAY.isoformat(), "basis": "usd", "price_at": 3800.0,
                                  "low": 3600.0, "high": 4000.0, "resolved": False}]


def test_the_log_keeps_two_years_of_sundays():
    md = {"week_ranges": [{"ts": f"2020-01-{i % 28 + 1:02d}x{i}", "resolved": True}
                          for i in range(longrange.WEEK_LOG_CAP)]}
    longrange.record_week(md, {"basis": "usd", "price": 1.0, "low": 0.9, "high": 1.1},
                          SUNDAY.isoformat())
    assert len(md["week_ranges"]) == longrange.WEEK_LOG_CAP
    assert md["week_ranges"][-1]["ts"] == SUNDAY.isoformat()


def _logged(low=3600.0, high=4000.0, ts=None, basis="usd"):
    return {"week_ranges": [{"ts": ts or SUNDAY.isoformat(), "basis": basis,
                             "price_at": 3800.0, "low": low, "high": high, "resolved": False}]}


def test_a_week_is_graded_on_the_price_seven_days_later():
    md = _logged()
    early = _hourly(SUNDAY, 7 * 24)                       # ends an hour short
    assert not longrange.resolve_weeks(md, early)
    assert md["week_ranges"][0]["resolved"] is False

    full = _hourly(SUNDAY, 7 * 24 + 2, usd=3800.0, step=1.5)
    assert longrange.resolve_weeks(md, full)
    r = md["week_ranges"][0]
    assert r["actual"] == 3800.0 + 1.5 * 7 * 24 and r["inside"] is False
    assert longrange.week_track(md) == {"n": 1, "inside": 0, "rate": 0}


def test_a_week_inside_its_band_counts_as_held():
    md = _logged()
    longrange.resolve_weeks(md, _hourly(SUNDAY, 7 * 24 + 2))
    assert md["week_ranges"][0]["inside"] is True
    assert longrange.week_track(md)["inside"] == 1


def test_a_gap_past_the_week_voids_it():
    md = _logged()
    history = _hourly(SUNDAY, 24) + _hourly(SUNDAY + _dt.timedelta(days=8), 3)
    assert longrange.resolve_weeks(md, history)
    assert md["week_ranges"][0].get("void") is True
    assert longrange.week_track(md) is None


def test_a_naive_or_broken_stamp_is_voided_not_raised():
    for ts in ("2026-12-06T20:00:00", "not a date"):
        md = _logged(ts=ts)
        assert longrange.resolve_weeks(md, _hourly(SUNDAY, 200))
        assert md["week_ranges"][0]["void"] is True


def test_the_1w_line_carries_the_live_tally():
    block = longrange.format_block(_cal(), HISTORY_USD, "en", now=NOW,
                                   week_record={"n": 4, "inside": 3, "rate": 75})
    week_line = next(l for l in block.splitlines() if "1 week:" in l)
    assert week_line.endswith("held 80% in tests · live 3/4")
    assert "live" not in next(l for l in block.splitlines() if "1 month:" in l)


def test_the_sunday_block():
    band = {"key": "1w", "basis": "usd", "price": 3800.0, "low": 3615.0, "high": 4012.0,
            "down_pct": 4.9, "up_pct": 5.6, "held": 80.2,
            "bar": {"low": 56306.0, "high": 61955.0, "down_pct": 4.3, "up_pct": 5.3,
                    "held": 80.7}}
    text = longrange.week_block(band, {"n": 4, "inside": 3, "rate": 75}, "en")
    assert "Next week's likely range" in text and "$3,615 – $4,012 (−4.9% / +5.6%)" in text
    assert "🏪 Bar ฿56,306 – ฿61,955" in text
    assert text.rstrip().endswith("Held 80% in tests · live 3/4")
    assert longrange.week_block(None, None, "en") == ""
    for lang in ("my", "th"):
        assert "🏪" in longrange.week_block(band, None, lang)


WEEK_HEADER = i18n.t("longrange.week_header", "my", cov=80)   # the owner's default


def test_sunday_evening_shows_and_records_next_weeks_band(monkeypatch):
    cal = _cal_thb(computed=(SUNDAY - _dt.timedelta(hours=17)).isoformat())
    md = {"long_range": cal, "ml_warned_on": "2026-12-06",
          "ta_track": {"computed": SUNDAY.isoformat()}}

    sent, files = _evening_run(monkeypatch, _evening_store(SUNDAY, md), SUNDAY)

    evening = next(m for m in sent if WEEK_HEADER in m)
    assert "🏪" in evening
    log = files[storage.MODEL_DATA_FILE]["week_ranges"]
    assert len(log) == 1 and log[0]["ts"].startswith("2026-12-06T20:00")
    assert log[0]["basis"] == "usd" and log[0]["price_at"] == 2400.0
    assert f"${log[0]['low']:,.0f}" in evening, "the band shown is the band stored"


def test_a_weekday_evening_grades_but_draws_nothing(monkeypatch):
    friday = SUNDAY + _dt.timedelta(days=5)
    md = _logged(low=2300.0, high=2500.0,
                 ts=(friday - _dt.timedelta(days=7)).isoformat())
    md.update(long_range=_cal(computed=friday.isoformat()), ml_warned_on="2026-12-11",
              ta_track={"computed": friday.isoformat()})

    sent, files = _evening_run(monkeypatch, _evening_store(friday, md, hours=171), friday)

    log = files[storage.MODEL_DATA_FILE]["week_ranges"]
    assert len(log) == 1 and log[0]["resolved"] is True and log[0]["inside"] is True
    assert not any(WEEK_HEADER in m for m in sent)


# ── Owner checks: the watchdog and /status ─────────────────────

def _watch(monkeypatch, model_data, bot_state=None, now=NOW):
    sent = []
    monkeypatch.setattr(bot_core, "TG_BOT_TOKEN", "x")
    monkeypatch.setattr(bot_core, "TG_CHAT_ID", "OWNER")
    monkeypatch.setattr(storage, "get_user_lang", lambda cid: "en")
    monkeypatch.setattr(bot_core, "send_message",
                        lambda text, chat_id="": sent.append(text))
    state = {} if bot_state is None else bot_state
    changed = bot_core.warn_owner_if_long_range_stale(state, model_data, now)
    return changed, sent, state


def test_a_fresh_calibration_raises_no_warning(monkeypatch):
    changed, sent, _ = _watch(monkeypatch, {"long_range": _cal()})
    assert not changed and sent == []


def test_two_missed_nights_warn_the_owner_once_a_day(monkeypatch):
    old = _cal(computed=(NOW - _dt.timedelta(hours=49)).isoformat())
    changed, sent, state = _watch(monkeypatch, {"long_range": old})
    assert changed and "Long ranges not refreshed" in sent[0]
    assert "12-07 09:00" in sent[0] and "7 days old" in sent[0]

    changed, sent, _ = _watch(monkeypatch, {"long_range": old}, state,
                              now=NOW + _dt.timedelta(hours=5))
    assert not changed and sent == []


def test_a_recovered_calibration_re_arms_the_warning(monkeypatch):
    changed, sent, state = _watch(monkeypatch, {"long_range": _cal()},
                                  {"long_range_warned_at": NOW.isoformat()})
    assert changed and sent == [] and "long_range_warned_at" not in state


def test_never_calibrated_warns_only_after_a_failed_try(monkeypatch):
    assert _watch(monkeypatch, {})[1] == []
    changed, sent, _ = _watch(monkeypatch, {"long_range_tried": NOW.isoformat()})
    assert changed and "Last calibration: never" in sent[0]


def test_status_shows_the_calibration(monkeypatch):
    from test_status import FULL, _history, NOW as STATUS_NOW
    md = dict(FULL[storage.MODEL_DATA_FILE],
              long_range=_cal_thb(computed="2026-10-14T03:00:30+07:00", asof="2026-10-13"))
    files = {**FULL, storage.MODEL_DATA_FILE: md, storage.PRICE_HISTORY_FILE: _history()}

    class _Clock(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return STATUS_NOW if tz is None else STATUS_NOW.astimezone(tz)

    monkeypatch.setattr(storage, "_read_file", lambda f, fresh=False: files.get(
        f, [] if f in (storage.PRICE_HISTORY_FILE, storage.BUY_LOG_FILE) else {}))
    monkeypatch.setattr(storage, "datetime", _Clock)
    monkeypatch.setattr(bot_core, "datetime", _Clock)
    sent = []
    monkeypatch.setattr(bot_core, "send_message", lambda text, chat_id="", **k: sent.append(text))

    bot_core.cmd_status("OWNER", "en")
    assert "📐 Ranges calibrated 10-14 03:00 (daily data to 2026-10-13) · baht ✓" in sent[-1]
    assert "⚠️" not in sent[-1].split("Ranges calibrated")[1].splitlines()[0]

    files[storage.MODEL_DATA_FILE] = dict(md, long_range=None)
    storage.reset_cache()
    bot_core.cmd_status("OWNER", "en")
    assert "📐 Ranges: not calibrated yet" in sent[-1]


def test_the_monitor_skips_the_check_on_a_stand_in_copy(monkeypatch):
    """A run that could not read the Gist sees an empty model file; that must
    not count as "calibration fine" and re-arm a real warning."""
    import gold_monitor
    calls = []
    monkeypatch.setattr(bot_core, "warn_owner_if_long_range_stale",
                        lambda *a: calls.append(a) or False)
    monkeypatch.setattr(storage, "is_stand_in", lambda f: f == storage.MODEL_DATA_FILE)
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    _training_run(monkeypatch, _store_with_history())
    assert calls == []

    monkeypatch.setattr(storage, "is_stand_in", lambda f: False)
    _training_run(monkeypatch, _store_with_history())
    assert len(calls) == 1
