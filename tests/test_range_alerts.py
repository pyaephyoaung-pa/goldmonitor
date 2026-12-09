"""Weekly alert lines, the dispatch-token watchdog, and /alert's range context.

The 80% weekly band is about where the week ENDS; on the way gold touched its
edge in about a third of weeks, too often to alert on. The alert lines are
the 95% band's edges, touched in about 1 week in 10, with that rate replayed
nightly from daily highs and lows. These tests pin the replay, the once-per-
side-per-week alert, the save-before-send order, and the two owner helpers.
"""
import datetime as _dt

import pytz

import bot_core
import gold_monitor
import i18n
import longrange
import predictor
import storage
from test_long_range import (_cal, _ranged, _walk, NOW, HISTORY_USD, REAL_FETCH,
                             _Resp, _hourly)
from test_ml_dependencies import _store_with_history, _training_run

BKK = pytz.timezone("Asia/Bangkok")
SUNDAY = BKK.localize(_dt.datetime(2026, 12, 6, 20, 0))


def _cal_alert(**over):
    cal = _cal(**over)
    cal["horizons"]["1w"].update(alert_level=0.95, alert_lo_z=-2.1, alert_hi_z=2.1,
                                 touch_up=5.6, touch_down=4.8, touch_any=10.4)
    return cal


# ── Fetch and replay ────────────────────────────────────────────

def test_the_ranged_fetch_falls_back_to_the_close_for_bad_highs_and_lows(monkeypatch):
    payload = {"chart": {"result": [{
        "timestamp": [1, 2, 3],
        "indicators": {"quote": [{"close": [100.0, 100.0, 100.0],
                                  "high": [101.0, None, 150.0],
                                  "low": [99.0, 98.0, 99.5]}]}}]}}
    monkeypatch.setattr(longrange.requests, "get", lambda *a, **k: _Resp(payload))
    assert REAL_FETCH(with_range=True) == [
        (1, 100.0, 101.0, 99.0),
        (2, 100.0, 100.0, 98.0),     # missing high -> the close
        (3, 100.0, 100.0, 99.5),     # a 50% high is a misprint -> the close
    ]
    assert REAL_FETCH() == [(1, 100.0), (2, 100.0), (3, 100.0)]


def test_the_week_gets_alert_lines_and_touch_rates_from_highs_and_lows():
    cal = longrange.calibrate(_ranged(_walk(2600, seed=7), spread=0.006), now=NOW)
    week = cal["horizons"]["1w"]
    assert week["alert_lo_z"] < week["lo_z"] < 0 < week["hi_z"] < week["alert_hi_z"]
    # The path wanders past the 95% line more often than the week ENDS past
    # it (5%), and well under the 35% the 80% edge is touched.
    assert 5 < week["touch_any"] < 30, week
    assert week["touch_any"] <= week["touch_up"] + week["touch_down"]
    for key in ("1m", "3m", "6m"):
        assert "alert_hi_z" not in cal["horizons"][key]


def test_closes_alone_give_no_alert_lines():
    cal = longrange.calibrate(_walk(2600, seed=7), now=NOW)
    assert "alert_hi_z" not in cal["horizons"]["1w"]
    band = longrange.week_band(cal, HISTORY_USD, NOW)
    assert band and "alert_high" not in band


# ── Sunday: the lines are drawn, shown and stored ───────────────

def test_the_week_band_carries_its_alert_lines():
    band = longrange.week_band(_cal_alert(), HISTORY_USD, NOW)
    assert band["alert_low"] < band["low"] < band["high"] < band["alert_high"]
    assert band["touch_up"] == 5.6 and band["touch_any"] == 10.4


def test_the_sunday_block_names_the_alert_lines():
    band = longrange.week_band(_cal_alert(), HISTORY_USD, NOW)
    text = longrange.week_block(band, None, "en")
    assert (f"🚨 Alert if gold passes ${band['alert_low']:,.0f} or "
            f"${band['alert_high']:,.0f} (reached in ~10.4% of weeks)") in text
    for lang in ("my", "th"):
        assert "🚨" in longrange.week_block(band, None, lang)


def test_the_stored_week_keeps_the_lines_and_an_empty_sent_list():
    md = {}
    band = longrange.week_band(_cal_alert(), HISTORY_USD, NOW)
    assert longrange.record_week(md, band, SUNDAY.isoformat())
    entry = md["week_ranges"][0]
    assert entry["alert_high"] == band["alert_high"] and entry["alerted"] == []
    assert entry["touch_down"] == 4.8 and entry["since"] == 2003


# ── During the week: one alert per side ─────────────────────────

def _week(**over):
    entry = {"ts": SUNDAY.isoformat(), "basis": "usd", "price_at": 3800.0,
             "low": 3620.0, "high": 3990.0, "alert_low": 3480.0, "alert_high": 4130.0,
             "touch_up": 5.6, "touch_down": 4.8, "since": 2003, "alerted": [],
             "resolved": False}
    entry.update(over)
    return {"week_ranges": [entry]}


TUESDAY = SUNDAY + _dt.timedelta(days=2)


def test_passing_the_upper_line_fires_once():
    md = _week()
    assert longrange.week_breaks(md, 4100.0, None, TUESDAY) == []
    hits = longrange.week_breaks(md, 4140.0, None, TUESDAY)
    assert [(side, price) for side, _, price in hits] == [("above", 4140.0)]
    assert md["week_ranges"][0]["alerted"] == ["above"]
    assert longrange.week_breaks(md, 4200.0, None, TUESDAY) == []


def test_each_side_fires_on_its_own():
    md = _week(alerted=["above"])
    hits = longrange.week_breaks(md, 3470.0, None, TUESDAY)
    assert [side for side, _, _ in hits] == ["below"]
    assert md["week_ranges"][0]["alerted"] == ["above", "below"]


def test_only_this_weeks_open_band_counts():
    assert longrange.week_breaks(_week(), 4200.0, None, SUNDAY + _dt.timedelta(days=8)) == []
    assert longrange.week_breaks(_week(), 4200.0, None, SUNDAY - _dt.timedelta(hours=1)) == []
    assert longrange.week_breaks(_week(resolved=True), 4200.0, None, TUESDAY) == []
    no_lines = _week()
    del no_lines["week_ranges"][0]["alert_high"]
    assert longrange.week_breaks(no_lines, 9999.0, None, TUESDAY) == []
    assert longrange.week_breaks({}, 4200.0, None, TUESDAY) == []
    assert longrange.week_breaks(_week(), None, 4500.0, TUESDAY) == []


def test_a_baht_band_is_checked_against_the_baht_price():
    md = _week(basis="thb", low=4000.0, high=4200.0, alert_low=3900.0, alert_high=4300.0)
    assert [s for s, _, _ in longrange.week_breaks(md, 9999.0, 4310.0, TUESDAY)] == ["above"]


def test_the_alert_text():
    entry = _week()["week_ranges"][0]
    text = longrange.break_text("above", entry, 4140.0, "en")
    assert "upper alert line" in text and "$4,140/oz is above $4,130" in text
    assert "about 5.6% of weeks since 2003" in text and "$3,620 – $3,990" in text
    down = longrange.break_text("below", entry, 3470.0, "en")
    assert "lower alert line" in down and "4.8%" in down and "$3,480" in down
    for lang in ("my", "th"):
        assert "4,130" in longrange.break_text("above", entry, 4140.0, lang)


# ── The monitor run ─────────────────────────────────────────────

AT = BKK.localize(_dt.datetime(2026, 6, 18, 3, 0))   # _training_run's clock


def _store_with_week(**over):
    store = _store_with_history()
    week = _week(ts=(AT - _dt.timedelta(days=2)).isoformat(), **over)
    store[storage.MODEL_DATA_FILE] = dict(week, ml_warned_on="2026-06-18",
                                          ta_track={"computed": AT.isoformat()})
    return store


def test_the_monitor_sends_the_alert_to_everyone_and_saves_the_mark(monkeypatch):
    # _training_run serves spot at $2,400: put the upper line just below it.
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    notified = []
    monkeypatch.setattr(gold_monitor, "notify",
                        lambda msg, category="alerts", owner_msg=None: notified.append(
                            (msg("en") if callable(msg) else msg, category)))
    store = _store_with_week(low=2300.0, high=2380.0, alert_low=2200.0, alert_high=2390.0)

    _, files = _training_run(monkeypatch, store)

    alerts = [m for m, _ in notified if "alert line" in m]
    assert len(alerts) == 1 and "$2,400/oz is above $2,390" in alerts[0]
    assert files[storage.MODEL_DATA_FILE]["week_ranges"][0]["alerted"] == ["above"]

    notified.clear()
    _training_run(monkeypatch, files)
    assert not any("alert line" in m for m, _ in notified), "once per side per week"


def test_no_alert_when_the_mark_cannot_be_saved(monkeypatch):
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    notified = []
    monkeypatch.setattr(gold_monitor, "notify",
                        lambda msg, category="alerts", owner_msg=None: notified.append(msg))
    monkeypatch.setattr(storage, "save_model_data", lambda d: False)
    _training_run(monkeypatch, _store_with_week(alert_high=2390.0, high=2380.0))
    assert notified == [], "an unsaved mark would resend every five minutes"


def test_no_alert_from_a_stand_in_copy(monkeypatch):
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    notified = []
    monkeypatch.setattr(gold_monitor, "notify",
                        lambda msg, category="alerts", owner_msg=None: notified.append(msg))
    monkeypatch.setattr(storage, "is_stand_in", lambda f: f == storage.MODEL_DATA_FILE)
    _training_run(monkeypatch, _store_with_week(alert_high=2390.0, high=2380.0))
    assert notified == []


# ── The dispatch token ──────────────────────────────────────────

def _token(monkeypatch, expires, state=None, now=NOW):
    sent = []
    monkeypatch.setattr(bot_core, "TG_BOT_TOKEN", "x")
    monkeypatch.setattr(bot_core, "TG_CHAT_ID", "OWNER")
    monkeypatch.setattr(storage, "get_user_lang", lambda cid: "en")
    monkeypatch.setattr(bot_core, "send_message", lambda text, chat_id="": sent.append(text))
    state = {} if state is None else state
    changed = bot_core.warn_owner_if_token_expiring(state, expires, now)
    return changed, sent, state


def _in_days(n, now=NOW):
    return (now.astimezone(BKK).date() + _dt.timedelta(days=n)).isoformat()


def test_unset_means_nothing_to_say(monkeypatch):
    changed, sent, state = _token(monkeypatch, None)
    assert not changed and sent == [] and state == {}


def test_a_far_date_is_only_remembered_for_status(monkeypatch):
    changed, sent, state = _token(monkeypatch, _in_days(60))
    assert changed and sent == [] and state["dispatch_token_expires"] == _in_days(60)
    assert _token(monkeypatch, _in_days(60), state)[0] is False, "unchanged: no save"


def test_one_heads_up_at_fourteen_days_and_one_at_three(monkeypatch):
    expires = _in_days(10)
    changed, sent, state = _token(monkeypatch, expires)
    assert changed and "expires in 10 days" in sent[0] and "DISPATCH_TOKEN_EXPIRES" in sent[0]

    later = NOW + _dt.timedelta(days=1)
    assert _token(monkeypatch, expires, state, now=later)[1] == []

    close = NOW + _dt.timedelta(days=8)          # 2 days left
    changed, sent, state = _token(monkeypatch, expires, state, now=close)
    assert changed and "expires in 2 days" in sent[0]
    assert _token(monkeypatch, expires, state, now=close + _dt.timedelta(hours=6))[1] == []


def test_an_expired_token_is_repeated_daily(monkeypatch):
    expires = _in_days(0)
    changed, sent, state = _token(monkeypatch, expires)
    assert changed and "has expired" in sent[0]
    assert _token(monkeypatch, expires, state, now=NOW + _dt.timedelta(hours=5))[1] == []
    assert _token(monkeypatch, expires, state, now=NOW + _dt.timedelta(hours=25))[1]


def test_a_new_date_re_arms_the_warnings(monkeypatch):
    _, _, state = _token(monkeypatch, _in_days(10))
    changed, sent, state = _token(monkeypatch, _in_days(90), state)
    assert changed and sent == [] and "token_warned" not in state


def test_a_bad_date_warns_no_one(monkeypatch):
    changed, sent, state = _token(monkeypatch, "next March")
    assert changed and sent == [] and state["dispatch_token_expires"] == "next March"


def test_the_monitor_reads_the_repo_variable(monkeypatch):
    monkeypatch.setenv("DISPATCH_TOKEN_EXPIRES", "2027-03-08")
    monkeypatch.setattr(predictor, "ml_available", lambda: False)
    _, files = _training_run(monkeypatch, _store_with_history())
    assert files[storage.BOT_STATE_FILE]["dispatch_token_expires"] == "2027-03-08"


def test_status_shows_the_token(monkeypatch):
    from test_status import FULL, _history, NOW as STATUS_NOW

    class _Clock(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return STATUS_NOW if tz is None else STATUS_NOW.astimezone(tz)

    def status(bot_state):
        files = {**FULL, storage.PRICE_HISTORY_FILE: _history(),
                 storage.BOT_STATE_FILE: bot_state}
        storage.reset_cache()
        monkeypatch.setattr(storage, "_read_file", lambda f, fresh=False: files.get(
            f, [] if f in (storage.PRICE_HISTORY_FILE, storage.BUY_LOG_FILE) else {}))
        monkeypatch.setattr(storage, "datetime", _Clock)
        monkeypatch.setattr(bot_core, "datetime", _Clock)
        sent = []
        monkeypatch.setattr(bot_core, "send_message",
                            lambda text, chat_id="", **k: sent.append(text))
        bot_core.cmd_status("OWNER", "en")
        return sent[-1]

    assert "🔑 Dispatch token: 145 days left (2027-03-08)\n" in status(
        {"dispatch_token_expires": "2027-03-08"})
    assert "🔑 Dispatch token: 10 days left (2026-10-24) ⚠️" in status(
        {"dispatch_token_expires": "2026-10-24"})
    assert "🔑 Dispatch token: expired 2026-10-01 ⚠️" in status(
        {"dispatch_token_expires": "2026-10-01"})
    assert "expiry: not set" in status({})


# ── /alert: the target against the ranges ───────────────────────

def test_a_near_target_sits_inside_the_week():
    text = longrange.alert_context(_cal(), 4000.0, 4050.0, "above", "en", now=NOW)
    assert "inside the 1 week 80% range" in text


def test_a_further_target_names_the_first_range_that_reaches_it():
    month = longrange.bands(_cal(), 4000.0)[1]
    text = longrange.alert_context(_cal(), 4000.0, month["low"] + 1, "below", "en", now=NOW)
    assert "inside the 1 month 80% range" in text


def test_a_target_past_six_months_says_so():
    text = longrange.alert_context(_cal(), 4000.0, 9000.0, "above", "en", now=NOW)
    assert "beyond even the 6 months 80% range" in text and "unusually big move" in text


def test_no_context_without_a_current_calibration():
    assert longrange.alert_context(_cal(version=0), 4000.0, 4050.0, "above", "en", now=NOW) == ""
    assert longrange.alert_context(None, 4000.0, 4050.0, "above", "en", now=NOW) == ""


def test_cmd_alert_adds_the_context(monkeypatch):
    sent = []
    monkeypatch.setattr(bot_core.goldapi, "get_gold_price", lambda *a, **k: (4300.0, 4000.0, 34.0))
    monkeypatch.setattr(storage, "add_level_alert", lambda cid, d, p: True)
    cal = _cal(computed=_dt.datetime.now(_dt.timezone.utc).isoformat())
    monkeypatch.setattr(storage, "load_model_data", lambda: {"long_range": cal})
    monkeypatch.setattr(bot_core, "send_message", lambda text, chat_id="": sent.append(text))

    bot_core.cmd_alert("U1", "above 4050", "en")
    assert "4,050" in sent[-1] and "inside the 1 week 80% range" in sent[-1]


def test_cmd_alert_still_answers_when_the_context_fails(monkeypatch):
    sent = []
    monkeypatch.setattr(bot_core.goldapi, "get_gold_price", lambda *a, **k: (4300.0, 4000.0, 34.0))
    monkeypatch.setattr(storage, "add_level_alert", lambda cid, d, p: True)
    monkeypatch.setattr(storage, "load_model_data", lambda: 1 / 0)
    monkeypatch.setattr(bot_core, "send_message", lambda text, chat_id="": sent.append(text))

    bot_core.cmd_alert("U1", "below 3900", "en")
    assert len(sent) == 1 and "3,900" in sent[0] and "📐" not in sent[0]
