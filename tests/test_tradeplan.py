"""Long / Short plans: the levels, tracked trades, the paper signal, the replay."""
import datetime as _dt

import pytest
import pytz

import backtest
import bot_core
import gold_monitor
import i18n
import storage
import tradeplan

BKK = pytz.timezone("Asia/Bangkok")
NOW = BKK.localize(_dt.datetime(2026, 12, 16, 15, 0))        # a Wednesday, open
SATURDAY = BKK.localize(_dt.datetime(2026, 12, 19, 15, 0))


def _history(n=200, step=0.0, now=NOW):
    """Hourly points zig-zagging around $4,000, drifting by `step` an hour."""
    out = []
    for i in range(n):
        usd = 4000 + (i - n) * step + (6 if i % 2 else -6)
        out.append({"ts": (now - _dt.timedelta(hours=n - 1 - i)).isoformat(),
                    "thb_gram": round(usd * 1.1, 2), "usd_oz": usd})
    return out


@pytest.fixture
def store(monkeypatch):
    files = {storage.PRICE_HISTORY_FILE: _history()}
    monkeypatch.setattr(storage, "_read_file", lambda f, fresh=False: files.get(f, {}))
    monkeypatch.setattr(storage, "_write_file",
                        lambda f, d: files.__setitem__(f, d) or True)
    return files


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(bot_core, "send_message",
                        lambda text, cid="", **k: out.append((str(cid), text)))
    return out


def _spot(monkeypatch, usd):
    monkeypatch.setattr(bot_core.goldapi, "get_gold_price",
                        lambda *a, **k: (4400.0, usd, 34.0))


def _trade(side="long", **over):
    lv = {"long": {"entry": 4000.0, "sl": 3960.0, "tp1": 4040.0, "tp2": 4080.0},
          "short": {"entry": 4000.0, "sl": 4040.0, "tp1": 3960.0, "tp2": 3920.0}}[side]
    return {"side": side, **lv, "opened": NOW.isoformat(), **over}


# ── Levels ──────────────────────────────────────────────────────

def test_the_two_sides_mirror_each_other_around_the_entry():
    both = tradeplan.plan(_history(), 4000.0)
    lg, sh = both["long"], both["short"]
    assert lg["sl"] < 4000 < lg["tp1"] < lg["tp2"]
    assert sh["sl"] > 4000 > sh["tp1"] > sh["tp2"]
    risk = 4000 - lg["sl"]
    assert sh["sl"] - 4000 == pytest.approx(risk, abs=0.03)
    assert lg["tp1"] - 4000 == pytest.approx(1.5 * risk, abs=0.03)
    assert 4000 - sh["tp1"] == pytest.approx(1.5 * risk, abs=0.03)
    assert lg["tp2"] - 4000 == pytest.approx(2 * (4000 - lg["sl"]), abs=0.03)


def test_no_plan_without_enough_dollar_history():
    assert tradeplan.plan([]) is None
    assert tradeplan.plan(_history(10)) is None
    assert tradeplan.plan([{k: v for k, v in h.items() if k != "usd_oz"}
                           for h in _history()]) is None


# ── Watching a trade ────────────────────────────────────────────

@pytest.mark.parametrize("side,tp1,tp2,stop", [
    ("long", 4041.0, 4090.0, 3950.0), ("short", 3959.0, 3910.0, 4050.0)])
def test_tp1_is_told_once_then_tp2_or_the_stop_closes(side, tp1, tp2, stop):
    book = {"open": [_trade(side)]}
    assert tradeplan.check(book, 4000.0, NOW) == []
    assert [e for e, _ in tradeplan.check(book, tp1, NOW)] == ["tp1"]
    assert tradeplan.check(book, tp1, NOW) == []
    [(event, trade)] = tradeplan.check(book, tp2, NOW)
    assert event == "tp" and trade["r"] == 2.0 and book["open"] == []

    book = {"open": [_trade(side)]}
    [(event, trade)] = tradeplan.check(book, stop, NOW)
    # Filled at the price seen, past the stop: worse than -1R.
    assert event == "sl" and trade["r"] == -1.25


def test_a_single_target_closes_at_tp1():
    book = {"open": [_trade(tp2=None)]}
    assert [e for e, _ in tradeplan.check(book, 4045.0, NOW)] == ["tp"]
    assert tradeplan.record(book) == {"n": 1, "won": 1, "total_r": 1.0}


def test_the_closed_list_is_capped():
    book = {"open": []}
    for _ in range(tradeplan.CLOSED_KEEP + 5):
        trade = _trade()
        book["open"] = [trade]
        tradeplan.close(book, trade, "manual", 4010.0, NOW)
    assert len(book["closed"]) == tradeplan.CLOSED_KEEP


# ── The paper signal ────────────────────────────────────────────

def test_the_signal_holds_one_trade_at_a_time_and_times_out():
    book, hist = {}, _history()
    assert tradeplan.update_signal(book, hist, "NEUTRAL", 4000.0, NOW) == []
    [(event, trade)] = tradeplan.update_signal(book, hist, "RISING", 4000.0, NOW)
    assert event == "open" and trade["side"] == "long" and trade["tp2"] is None
    assert trade["tp1"] - 4000 == pytest.approx(1.5 * (4000 - trade["sl"]), abs=0.03)
    assert tradeplan.update_signal(book, hist, "DIPPING", 4000.0, NOW) == []
    later = NOW + _dt.timedelta(hours=tradeplan.MAX_HOLD_HOURS)
    events = tradeplan.update_signal(book, hist, "DIPPING", 4001.0, later)
    assert [(e, t["side"]) for e, t in events] == [("time", "long"), ("open", "short")]


def test_the_signal_does_nothing_while_the_market_is_shut():
    assert tradeplan.update_signal({}, _history(), "RISING", 4000.0, SATURDAY) == []


# ── The monitor ─────────────────────────────────────────────────

def test_a_hit_is_reported_once_to_the_chat_that_opened_it(monkeypatch, store, sent):
    monkeypatch.setattr(gold_monitor, "TG_CHAT_ID", "")
    store[storage.TRADES_FILE] = {"111": {"open": [_trade()]}, "222": {"open": [_trade("short")]}}
    for _ in range(3):
        gold_monitor.watch_trades([], None, 4041.0, NOW)
    # 4041 is 111's TP1 and 222's stop.
    assert [c for c, _ in sent] == ["111", "222"]
    assert "TP1" in sent[0][1] and "SL" in sent[1][1]


def test_nothing_is_sent_when_the_hit_could_not_be_saved(monkeypatch, store, sent):
    store[storage.TRADES_FILE] = {"111": {"open": [_trade()]}}
    monkeypatch.setattr(storage, "save_trades", lambda books: False)
    gold_monitor.watch_trades([], None, 4041.0, NOW)
    assert sent == []


def test_a_trade_opened_during_the_run_survives_it(monkeypatch, sent):
    """The cached copy predates 222's /long; the fresh one has it."""
    old = {"111": {"open": [_trade()]}}
    new = {"111": {"open": [_trade()]}, "222": {"open": [_trade(entry=4039.0)]}}
    saved = []
    monkeypatch.setattr(gold_monitor, "TG_CHAT_ID", "")
    monkeypatch.setattr(storage, "load_trades", lambda fresh=False: new if fresh else old)
    monkeypatch.setattr(storage, "save_trades", lambda b: saved.append(b) or True)
    monkeypatch.setattr(storage, "get_user_lang", lambda c: "en")
    gold_monitor.watch_trades([], None, 4040.0, NOW)
    assert len(saved) == 1 and saved[0]["222"]["open"]


def test_signal_trades_go_to_the_owner_only_and_respect_mute(monkeypatch, store, sent):
    monkeypatch.setattr(gold_monitor, "TG_CHAT_ID", "999")
    store[storage.SUBSCRIBERS_FILE] = {"chat_ids": ["111"], "prefs": {}}
    gold_monitor.watch_trades(_history(), "RISING", 4000.0, NOW)
    assert [c for c, _ in sent] == ["999"] and "LONG" in sent[0][1]
    assert "SL:TP 1:1.5" in sent[0][1]

    sent.clear()
    store[storage.TRADES_FILE] = {}
    store[storage.SUBSCRIBERS_FILE] = {"chat_ids": [], "prefs": {"999": {"alerts": False}}}
    gold_monitor.watch_trades(_history(), "RISING", 4000.0, NOW)
    assert sent == []
    assert store[storage.TRADES_FILE][tradeplan.SIGNAL_KEY]["open"], "still recorded"


# ── Commands ────────────────────────────────────────────────────

def test_only_the_owner_sees_which_side_the_signal_is_on(monkeypatch, store, sent):
    _spot(monkeypatch, 4000.0)
    monkeypatch.setattr(bot_core, "TG_CHAT_ID", "999")
    for lang in i18n.LANGUAGES:
        sent.clear()
        bot_core.cmd_signal("111", lang)
        bot_core.cmd_signal("999", lang)
        public, owner = sent[0][1], sent[1][1]
        assert "🧪" not in public and "🧪" in owner
        for text in (public, owner):
            assert "LONG" in text and "SHORT" in text and "TP2" in text and "{" not in text
            assert len(text) < 4096


def test_long_with_no_numbers_uses_spot_and_the_plan(monkeypatch, store, sent):
    _spot(monkeypatch, 4000.0)
    bot_core.cmd_long("111", "", "en")
    [trade] = store[storage.TRADES_FILE]["111"]["open"]
    assert trade["entry"] == 4000.0 and trade["sl"] < 4000 < trade["tp1"] < trade["tp2"]


@pytest.mark.parametrize("args", ["4010 3980 4070", "4,010 sl 3,980 tp 4,070"])
def test_long_with_own_levels(monkeypatch, store, sent, args):
    _spot(monkeypatch, 4005.0)
    bot_core.cmd_long("111", args, "en")
    [trade] = store[storage.TRADES_FILE]["111"]["open"]
    assert (trade["entry"], trade["sl"], trade["tp1"], trade["tp2"]) == (4010, 3980, 4070, None)


@pytest.mark.parametrize("cmd,args", [
    ("long", "4010 3980"),            # SL without TP
    ("long", "abc"), ("long", "nan"), ("long", "-5"),
    ("long", "4000 4040 4080"),       # stop above a long's entry
    ("short", "4000 3960 3920"),      # stop below a short's entry
    ("long", "4100 4050 4200"),       # spot is already under the stop
    ("long", "400"),                  # a typo
])
def test_bad_trades_are_refused(monkeypatch, store, sent, cmd, args):
    _spot(monkeypatch, 4000.0)
    getattr(bot_core, f"cmd_{cmd}")("111", args, "en")
    assert storage.TRADES_FILE not in store
    assert len(sent) == 1


def test_the_open_trade_limit(monkeypatch, store, sent):
    _spot(monkeypatch, 4000.0)
    for _ in range(tradeplan.MAX_OPEN_PER_USER + 1):
        bot_core.cmd_short("111", "", "en")
    assert len(store[storage.TRADES_FILE]["111"]["open"]) == tradeplan.MAX_OPEN_PER_USER
    assert "at most" in sent[-1][1]


def test_a_trade_that_was_not_saved_is_not_confirmed(monkeypatch, store, sent):
    _spot(monkeypatch, 4000.0)
    monkeypatch.setattr(storage, "save_trades", lambda books: False)
    bot_core.cmd_long("111", "", "en")
    assert "✅" not in sent[-1][1]


def test_list_then_close(monkeypatch, store, sent):
    store[storage.TRADES_FILE] = {"111": {"open": [_trade(), _trade("short")]}}
    _spot(monkeypatch, 4020.0)
    bot_core.cmd_trades("111", "en")
    assert "+$20.00/oz (+0.50R)" in sent[-1][1] and "−$20.00/oz (-0.50R)" in sent[-1][1]
    bot_core.cmd_close("111", "3", "en")
    assert "not found" in sent[-1][1]
    bot_core.cmd_close("111", "#2", "en")
    book = store[storage.TRADES_FILE]["111"]
    assert [t["side"] for t in book["open"]] == ["long"] and book["closed"][0]["r"] == -0.5
    bot_core.cmd_close("222", "1", "en")
    assert "not found" in sent[-1][1], "another chat's trades are out of reach"


# ── The replay ──────────────────────────────────────────────────

LV = {"side": "long", "entry": 100.0, "sl": 99.0, "tp1": 101.0, "tp2": 102.0, "risk": 1.0}


def _bars(*hlc):
    return [(NOW, 100.0, 100.0, 100.0)] + [
        (NOW + _dt.timedelta(hours=i), c, h, lo) for i, (h, lo, c) in enumerate(hlc, 1)]


@pytest.mark.parametrize("bars,expected", [
    (_bars((100.5, 99.5, 100), (101.2, 100, 101)), ("tp", 1.0, 2)),
    (_bars((101.5, 98.5, 100)), ("sl", -1.0, 1)),       # both touched: the stop
    (_bars((98.0, 97.0, 97.5)), ("sl", -2.0, 1)),       # opened past the stop
    (_bars((100.5, 99.5, 100)), None),                  # history ends first
])
def test_replay_outcomes(bars, expected):
    assert tradeplan.replay(bars, 0, LV, "tp1") == expected


def test_replay_closes_at_the_market_after_the_hold():
    assert tradeplan.replay(_bars((100.5, 99.5, 100.4), (100.5, 99.5, 100.4)), 0, LV,
                            "tp1", max_hold=2) == ("time", pytest.approx(0.4), 2)


def test_a_random_walk_has_no_edge_and_the_report_renders():
    hist = backtest.synthetic(1500, seed=2)
    for h in hist:
        h["usd_oz"] = h["thb_gram"]
    res = backtest.plan_replay(hist)
    assert not any(s["edge"] for by in res["rules"].values() for s in by.values())
    assert list(res["robust"]) == ["follow the move (TA), TP1"], "the signal, always"
    assert "TP1 (1.5R)" in backtest.format_plans(res)


def test_the_report_says_so_when_there_is_no_dollar_history():
    assert "Not enough history" in backtest.format_plans(backtest.plan_replay(
        backtest.synthetic(300)))


# ── Lot size ────────────────────────────────────────────────────

@pytest.mark.parametrize("balance,pct,distance,lots,loss", [
    (1000, 1, 10, 0.01, 10), (3000, 1, 30, 0.01, 30), (10000, 2, 30, 0.06, 180),
    (1000, 1, 30, 0.0, 0), (100000, 1, 36.56, 0.27, 987.12)])
def test_lot_size_never_risks_more_than_asked(balance, pct, distance, lots, loss):
    size = tradeplan.lot_size(balance, pct, distance)
    assert size["lots"] == lots and size["loss"] == pytest.approx(loss)
    assert size["loss"] <= size["budget"] + 1e-6


def test_lot_command(monkeypatch, store, sent):
    _spot(monkeypatch, 4000.0)
    bot_core.cmd_lot("111", "$10,000 2% 4010 3980", "en")
    assert "0.06 lot" in sent[-1][1] and "$180.00" in sent[-1][1] and "2.4×" in sent[-1][1]
    bot_core.cmd_lot("111", "100 1 4010 3980", "en")
    assert "Even 0.01 lot" in sent[-1][1] and "30.0%" in sent[-1][1]
    for lang in i18n.LANGUAGES:
        bot_core.cmd_lot("111", "10000 1", lang)
        assert "/signal" in sent[-1][1] and "{" not in sent[-1][1]


@pytest.mark.parametrize("args", ["", "1000", "1000 1 4010", "1000 0", "1000 101",
                                  "nan 1", "1000 1 4010 4010", "1000 1 4010 39"])
def test_lot_refuses_bad_input(monkeypatch, store, sent, args):
    _spot(monkeypatch, 4000.0)
    bot_core.cmd_lot("111", args, "en")
    assert len(sent) == 1 and "✅" not in sent[0][1]
