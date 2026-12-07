"""A copy read while the Gist was unreadable must never be written back.

2026-11-24 22:55:28Z, run 45505330263: the monitor's first Gist read — the bot
state, at import — got a 401. load_bot_state() handed back its defaults. The
next read (append_price, fresh) worked, which cleared the "Gist unreadable"
flag, so the end-of-run save went through and replaced the real bot state with
the defaults: the Telegram offset (514051477 -> 0), the rise threshold, the
weekly-backup stamp (a second backup went out two days later) and the list of
announced releases were erased.
"""
import datetime as _dt
import json

import pytz

import bot_core
import gold_monitor
import goldapi
import storage
from test_storage_outage import _GitHub

BKK = pytz.timezone("Asia/Bangkok")

REAL = {"update_offset": 514051477, "drop_threshold": 0.7, "rise_threshold": 0.9,
        "backup_sent_at": "2026-11-23T21:00:35+07:00",
        "events_announced": ["cpi@2026-11-10T13:30:00+00:00"]}
DEFAULTS = {"update_offset": 0, "drop_threshold": 0.5}


def _saved(gh):
    return json.loads(gh.patched[storage.BOT_STATE_FILE])


# ── Storage ─────────────────────────────────────────────────────

def test_a_stand_in_is_not_saved_after_the_gist_recovers(monkeypatch):
    gh = _GitHub(monkeypatch, {storage.BOT_STATE_FILE: REAL,
                               storage.PRICE_HISTORY_FILE: []})
    state = storage.load_bot_state()                       # the 401
    assert state == DEFAULTS and storage.is_stand_in(storage.BOT_STATE_FILE)

    gh.get_fails = False
    storage._read_file(storage.PRICE_HISTORY_FILE, fresh=True)   # the good read
    assert storage.save_bot_state(state) is False
    assert storage.BOT_STATE_FILE not in gh.patched, "the real state was overwritten"


def test_a_real_copy_taken_afterwards_can_be_saved(monkeypatch):
    gh = _GitHub(monkeypatch, {storage.BOT_STATE_FILE: REAL})
    storage.load_bot_state()
    gh.get_fails = False
    fresh = storage.reload_bot_state()
    assert fresh == REAL and not storage.is_stand_in(storage.BOT_STATE_FILE)
    assert storage.save_bot_state(dict(fresh, cost_side="below")) is True
    assert _saved(gh)["update_offset"] == 514051477


def test_reload_while_still_failing_gives_nothing(monkeypatch):
    _GitHub(monkeypatch, {storage.BOT_STATE_FILE: REAL})
    storage.load_bot_state()
    assert storage.reload_bot_state() is None


def test_files_first_read_after_recovery_are_writable(monkeypatch):
    gh = _GitHub(monkeypatch, {storage.BOT_STATE_FILE: REAL, storage.DAY_STATE_FILE: {}})
    storage.load_bot_state()
    gh.get_fails = False
    storage._read_file(storage.BOT_STATE_FILE, fresh=True)
    day = storage._read_file(storage.DAY_STATE_FILE)
    assert storage.save_day_state(dict(day, date="2026-11-25")) is True


# ── The incident, replayed through the monitor ──────────────────

def test_the_monitor_keeps_the_real_state(monkeypatch):
    at = BKK.localize(_dt.datetime(2026, 11, 25, 5, 55))

    class _Clock(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return at if tz is None else at.astimezone(tz)

    gh = _GitHub(monkeypatch, {
        storage.BOT_STATE_FILE: REAL,
        storage.PRICE_HISTORY_FILE: [],
        storage.DAY_STATE_FILE: {"date": "2026-11-25", "open_price": 4600.0,
                                 "day_low": 4600.0, "day_high": 4600.0,
                                 "prev_close": 4600.0, "last_price": 4600.0,
                                 "morning_sent": True, "evening_sent": True,
                                 "notified_gap": True},
        storage.BUY_LOG_FILE: [{"type": "buy", "ts": "2026-09-01T10:00:00+07:00",
                                "amount_thb": 45000, "price_per_gram": 4500.0,
                                "grams": 10.0}],
        storage.SUBSCRIBERS_FILE: {"chat_ids": [], "prefs": {}},
    })
    for name in ("DROP_THRESHOLD", "RISE_THRESHOLD", "GAP_THRESHOLD"):
        monkeypatch.setattr(gold_monitor, name, getattr(gold_monitor, name))  # restored after
    # Import time: the 401, and the defaults that come back from it.
    monkeypatch.setattr(gold_monitor, "_bot_state", storage.load_bot_state())
    gh.get_fails = False

    monkeypatch.setattr(goldapi, "get_gold_price", lambda retries=2: (4600.0, 2400.0, 34.0))
    monkeypatch.setattr(storage, "datetime", _Clock)
    monkeypatch.setattr(gold_monitor, "datetime", _Clock)
    monkeypatch.setattr(gold_monitor, "TG_BOT_TOKEN", "x")
    monkeypatch.setattr(gold_monitor, "TG_CHAT_ID", "owner")
    monkeypatch.setattr(gold_monitor.signals, "format_macro_block", lambda *a, **k: "")
    monkeypatch.setattr(bot_core, "warn_owner_if_webhook_broken", lambda st: False)
    monkeypatch.setattr(bot_core, "send_message", lambda text, chat_id="", **kw: {"ok": True})

    gold_monitor.main()

    saved = _saved(gh)                      # the cost baseline made it save
    for key, value in REAL.items():
        assert saved[key] == value, (key, saved.get(key))
    assert saved["cost_side"] == "above"
    assert gold_monitor.RISE_THRESHOLD == 0.9, "thresholds come from the real state"
