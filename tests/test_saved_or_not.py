"""What the bot says happened is what the Gist holds.

Each of these was reproduced against the old code: a "recorded" reply for a
purchase that was never stored, one purchase logged twice, a new threshold
undone by a monitor run already in progress, alerts repeated on every run
after a crash, a trade record that stopped at 50, and private figures in the
public Actions logs.
"""
import copy
import datetime as _dt
import json

import pytest
import pytz

import bot_core
import gold_monitor
import goldapi
import i18n
import storage
import tradeplan

BKK = pytz.timezone("Asia/Bangkok")
OWNER, USER = "111", "222333444"


class _Gist:
    def __init__(self):
        self.files, self.write_fails = {}, False

    def get(self, *a, **k):
        return _Response({"files": {n: {"content": c} for n, c in self.files.items()}})

    def patch(self, *a, json=None, **k):
        if self.write_fails:
            raise TimeoutError("PATCH timed out")
        self.files.update({n: f["content"] for n, f in json["files"].items()})
        return _Response({})

    def put(self, name, data):
        self.files[name] = json.dumps(data)

    def data(self, name):
        return json.loads(self.files[name])


class _Response:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


@pytest.fixture
def gist(monkeypatch):
    g = _Gist()
    g.put(storage.BUY_LOG_FILE, [{"type": "buy", "ts": "2026-09-01T10:00:00+07:00",
                                  "amount_thb": 50000, "price_per_gram": 4000.0,
                                  "grams": 12.5}])
    g.put(storage.BOT_STATE_FILE, {"update_offset": 0, "drop_threshold": 0.5})
    g.put(storage.SUBSCRIBERS_FILE, {"chat_ids": [], "prefs": {}})
    g.put(storage.LEVEL_ALERTS_FILE, {OWNER: [{"dir": "above", "price": 9000, "unit": "usd"}]})
    monkeypatch.setattr(storage, "GITHUB_TOKEN", "t")
    monkeypatch.setattr(storage, "GIST_ID", "g")
    monkeypatch.setattr(storage.requests, "get", g.get)
    monkeypatch.setattr(storage.requests, "patch", g.patch)
    monkeypatch.setattr(goldapi, "get_gold_price", lambda *a, **k: (4700.0, 4400.0, 33.0))
    monkeypatch.setattr(bot_core, "TG_CHAT_ID", OWNER)
    storage.reset_cache()
    yield g
    storage.reset_cache()


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(bot_core, "send_message",
                        lambda text, cid="", **k: out.append((str(cid), text)) or {"ok": True})
    return out


def _send(text, update_id=None, chat=OWNER):
    update = {"message": {"text": text, "chat": {"id": chat}}}
    if update_id is not None:
        update["update_id"] = update_id
    return bot_core.dispatch_update(update)


# ── "Saved" only when it was ────────────────────────────────────

@pytest.mark.parametrize("command", [
    "/bought 5000", "/sold 5000", "/edit 1 60000", "/delete 1", "/setthreshold 1",
    "/setrisethreshold 1", "/alert above 4500", "/delalert 1", "/mute alerts",
    "/quiet 22-7", "/lang en"])
@pytest.mark.parametrize("update_id", [None, 7])
def test_a_failed_write_is_never_reported_as_done(gist, sent, command, update_id):
    before = copy.deepcopy(gist.files)
    gist.write_fails = True
    _send(command, update_id)
    assert [text for _, text in sent] == [i18n.t("err.not_saved", i18n.DEFAULT_LANG)]
    assert gist.files == before


def test_subscribing_says_so_too(gist, sent):
    gist.write_fails = True
    _send("/subscribe", chat=USER)
    assert sent == [(USER, i18n.t("err.not_saved", i18n.DEFAULT_LANG))]


# ── One update, one purchase ────────────────────────────────────

def test_a_redelivered_update_is_not_run_twice(gist, sent):
    assert _send("/bought 5000", 7) is True
    assert _send("/bought 5000", 7) is False
    assert len(gist.data(storage.BUY_LOG_FILE)) == 2 and len(sent) == 1
    _send("/bought 5000", 8)                     # the owner bought again
    assert len(gist.data(storage.BUY_LOG_FILE)) == 3


def test_the_list_of_seen_updates_stays_bounded(gist):
    gist.put(storage.SEEN_UPDATES_FILE, {"ids": list(range(storage.SEEN_UPDATES_KEEP))})
    assert storage.claim_update(9999) is True
    ids = gist.data(storage.SEEN_UPDATES_FILE)["ids"]
    assert len(ids) == storage.SEEN_UPDATES_KEEP and ids[-1] == 9999


# ── A monitor run does not undo a command ───────────────────────

def test_a_threshold_set_during_a_run_survives_it(gist, sent, monkeypatch):
    monkeypatch.setattr(gold_monitor, "_bot_state", {})
    monkeypatch.setattr(gold_monitor, "_bot_state_read", {})
    gist.put(storage.BOT_STATE_FILE, {"drop_threshold": 0.5, "feed_stuck_warned_at": "x"})
    gold_monitor._adopt_bot_state(storage.load_bot_state())

    _send("/setthreshold 2")
    gold_monitor._bot_state["cost_side"] = "above"
    del gold_monitor._bot_state["feed_stuck_warned_at"]
    assert gold_monitor._save_bot_state() is True
    assert gist.data(storage.BOT_STATE_FILE) == {"drop_threshold": 2.0, "cost_side": "above"}


def test_a_failed_state_save_is_tried_again_in_full(gist, monkeypatch):
    monkeypatch.setattr(gold_monitor, "_bot_state", {})
    monkeypatch.setattr(gold_monitor, "_bot_state_read", {})
    gold_monitor._adopt_bot_state(storage.load_bot_state())
    gold_monitor._bot_state["cost_side"] = "above"
    gist.write_fails = True
    assert gold_monitor._save_bot_state() is False
    gist.write_fails = False
    assert gold_monitor._save_bot_state() is True
    assert gist.data(storage.BOT_STATE_FILE)["cost_side"] == "above"


# ── Alerts go out once ──────────────────────────────────────────

@pytest.mark.parametrize("opened, flag", [(4800.0, "notified_drop_1"),
                                          (4600.0, "notified_rise_1")])
def test_a_crash_after_the_alerts_does_not_repeat_them(gist, sent, monkeypatch, opened, flag):
    now = BKK.localize(_dt.datetime(2026, 12, 16, 20, 10))

    class _Clock(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(gold_monitor, "datetime", _Clock)
    monkeypatch.setattr(storage, "datetime", _Clock)
    monkeypatch.setattr(gold_monitor, "TG_CHAT_ID", OWNER)
    monkeypatch.setattr(gold_monitor, "TG_BOT_TOKEN", "x")
    monkeypatch.setattr(gold_monitor.time, "sleep", lambda s: None)
    monkeypatch.setattr(gold_monitor.signals, "fetch_macro", lambda: {})
    monkeypatch.setattr(gold_monitor.news, "fetch_headlines", lambda *a, **k: [])
    monkeypatch.setattr(goldapi, "fetch_spot_usd", lambda exclude=(): None)

    def broken(price):
        raise RuntimeError("a bug in the evening summary")
    monkeypatch.setattr(storage, "get_portfolio_pnl", broken)
    gist.put(storage.DAY_STATE_FILE, {
        "date": "2026-12-16", "open_price": opened, "day_low": 4600.0, "day_high": 4800.0,
        "prev_close": 4900.0, "morning_sent": True, "last_run_at": now.isoformat()})

    counts = []
    for _ in range(2):
        storage.reset_cache()
        sent.clear()
        with pytest.raises(RuntimeError):
            gold_monitor.main()
        counts.append(len(sent))
    assert counts[0] >= 2 and counts[1] == 0
    state = gist.data(storage.DAY_STATE_FILE)
    assert state[flag] and state["notified_gap"]


def test_a_level_alert_waits_until_its_removal_is_saved(gist):
    gist.put(storage.LEVEL_ALERTS_FILE, {USER: [{"dir": "above", "price": 4300, "unit": "usd"}]})
    gist.write_fails = True
    assert storage.pop_triggered_alerts(4700.0, 4400.0) == []
    gist.write_fails = False
    storage.reset_cache()
    assert [c for c, _ in storage.pop_triggered_alerts(4700.0, 4400.0)] == [USER]
    assert storage.pop_triggered_alerts(4700.0, 4400.0) == []


def test_an_alert_added_during_the_run_is_kept(gist):
    fires = {"dir": "above", "price": 4300, "unit": "usd"}
    waits = {"dir": "above", "price": 5000, "unit": "usd"}
    gist.put(storage.LEVEL_ALERTS_FILE, {USER: [fires]})
    storage.get_level_alerts()                                    # cached by the run
    gist.put(storage.LEVEL_ALERTS_FILE, {USER: [fires, waits]})   # /alert from the webhook
    assert storage.pop_triggered_alerts(4700.0, 4400.0) == [(USER, fires)]
    assert gist.data(storage.LEVEL_ALERTS_FILE) == {USER: [waits]}


# ── The trade record counts every trade ─────────────────────────

def test_the_record_does_not_stop_at_the_trades_kept():
    now = BKK.localize(_dt.datetime(2026, 12, 16, 15, 0))
    book = {}

    def trade(win):
        t = tradeplan.new_trade(tradeplan.levels("long", 4000, 40), now, single=True)
        book.setdefault("open", []).append(t)
        tradeplan.close(book, t, "tp" if win else "sl", 4060 if win else 3960, now)

    for i in range(3):
        trade(True)
    del book["totals"]            # a book from before the totals existed
    for i in range(117):
        trade(i % 2 == 0)
    assert len(book["closed"]) == tradeplan.CLOSED_KEEP
    assert tradeplan.record(book) == {"n": 120, "won": 62, "total_r": 62 * 1.5 - 58}


# ── Nothing private in a public log ─────────────────────────────

def test_the_logs_carry_no_chat_id_or_money(gist, sent, monkeypatch, capsys):
    monkeypatch.setattr(gold_monitor, "TG_CHAT_ID", OWNER)
    monkeypatch.setattr(gold_monitor, "_bot_state", {"cost_side": "below", "cost_basis": 4000.0})
    assert gold_monitor.alert_owner_on_cost_cross(4700.0) is True
    _send("/bought 51234", 7)
    _send("/portfolio", chat=USER)
    _send("/alert above 4567", chat=USER)
    for _ in range(storage.RATE_MAX_COMMANDS + 2):
        _send("/settings", chat=USER)
    bot_core._refused_until.clear()
    log = capsys.readouterr().out
    assert "/bought" in log and "Rate limited" in log and "Dropped" in log
    for private in (USER, OWNER, "51234", "4567", "4000"):
        assert private not in log
