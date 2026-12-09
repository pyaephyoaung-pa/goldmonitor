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

def test_the_nightly_run_stores_a_calibration(monkeypatch):
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    monkeypatch.setattr(longrange, "fetch_daily_closes", lambda: _walk(1600))

    _, files = _training_run(monkeypatch, _store_with_history())

    cal = files[storage.MODEL_DATA_FILE]["long_range"]
    assert cal["version"] == longrange.VERSION
    assert cal["computed"].startswith("2026-06-18")
    assert set(cal["horizons"]) == {"1w", "1m", "3m", "6m"}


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
