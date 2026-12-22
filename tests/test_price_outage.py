"""Every price source failing is the owner's news, once, not everyone's every run."""
import datetime as _dt

import pytest
import pytz

import bot_core
import gold_monitor
import goldapi
import storage

BKK = pytz.timezone("Asia/Bangkok")
NOW = BKK.localize(_dt.datetime(2026, 12, 16, 15, 0))


@pytest.fixture
def world(monkeypatch):
    sent, state = [], {}
    monkeypatch.setattr(gold_monitor, "TG_CHAT_ID", "999")
    monkeypatch.setattr(gold_monitor, "TG_BOT_TOKEN", "x")
    monkeypatch.setattr(gold_monitor, "_bot_state", state)
    monkeypatch.setattr(storage, "_read_file", lambda f, fresh=False: (
        {"chat_ids": ["111"], "prefs": {}} if f == storage.SUBSCRIBERS_FILE else {}))
    monkeypatch.setattr(storage, "save_bot_state", lambda s: True)
    monkeypatch.setattr(bot_core, "send_message",
                        lambda text, cid="", **k: sent.append((cid, text)))
    return sent, state


def _at(hours):
    return NOW + _dt.timedelta(hours=hours)


def test_a_failing_monitor_run_tells_only_the_owner_and_only_once(monkeypatch, world):
    sent, _ = world
    monkeypatch.setattr(goldapi, "get_gold_price", lambda *a, **k: (None, None, None))
    for _ in range(4):
        gold_monitor.main()
    assert [c for c, _ in sent] == ["999"]


def test_recovery_is_told_once(world):
    sent, _ = world
    gold_monitor.note_price_outage(NOW)
    gold_monitor.note_price_back(_at(2))
    gold_monitor.note_price_back(_at(2.1))
    assert len(sent) == 2 and "✅" in sent[1][1]


def test_a_flapping_feed_stays_quiet_until_the_reminder_is_due(world):
    sent, _ = world
    gold_monitor.note_price_outage(NOW)
    gold_monitor.note_price_back(_at(1))
    sent.clear()
    gold_monitor.note_price_outage(_at(2))
    gold_monitor.note_price_back(_at(3))
    assert sent == []
    gold_monitor.note_price_outage(_at(gold_monitor.PRICE_OUTAGE_REMIND_H + 1))
    assert len(sent) == 1


def test_nothing_is_sent_when_it_cannot_be_remembered(monkeypatch, world):
    sent, _ = world
    monkeypatch.setattr(storage, "save_bot_state", lambda s: False)
    gold_monitor.note_price_outage(NOW)
    assert sent == []


def test_a_stand_in_state_is_replaced_before_it_is_saved(monkeypatch, world):
    sent, state = world
    state.update(update_offset=0)
    monkeypatch.setattr(storage, "is_stand_in", lambda f: True)
    monkeypatch.setattr(storage, "reload_bot_state", lambda: {"update_offset": 77})
    gold_monitor.note_price_outage(NOW)
    assert state["update_offset"] == 77 and len(sent) == 1
