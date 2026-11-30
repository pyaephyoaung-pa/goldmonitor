"""The offline bench must not invent an edge, must find a real one, and must
never let a training label see the block it is scored on."""
import contextlib
import io
import json
from datetime import datetime, timedelta, timezone

import pytest

import backtest
import predictor


def _evaluate(history, **kw):
    with contextlib.redirect_stdout(io.StringIO()):
        return backtest.evaluate(history, **kw)


def test_pure_noise_shows_no_edge():
    for seed in (0, 1, 2):
        result = _evaluate(backtest.synthetic(1500, seed), folds=3)
        for name, r in result.items():
            assert r["pooled"] is not None, f"{name}: no folds scored"
            assert r["pooled"]["has_edge"] is False, f"seed {seed} {name}: false edge"


def test_a_real_daily_cycle_is_found():
    result = _evaluate(backtest.synthetic(1500, 0, seasonal=0.004), folds=3)
    assert result["4h"]["pooled"]["has_edge"] is True
    # Back where it started a day later: nothing to predict at 24h.
    assert result["24h"]["pooled"]["has_edge"] is False


def test_folds_do_not_overlap_and_move_forward():
    result = _evaluate(backtest.synthetic(1500, 0), folds=3)
    folds = result["4h"]["folds"]
    assert len(folds) == 3
    for a, b in zip(folds, folds[1:]):
        assert a["end"] < b["start"]


def test_embargo_drops_labels_that_reach_into_the_test_block(monkeypatch):
    seen = []
    real = backtest._score_block

    def spy(train, test, horizon, step_hours=1):
        seen.append((max(s[0] for s in train), test[0][0], horizon))
        return real(train, test, horizon, step_hours)

    monkeypatch.setattr(backtest, "_score_block", spy)
    _evaluate(backtest.synthetic(1200, 0), folds=2)
    assert seen
    for last_train, block_start, horizon in seen:
        assert last_train + timedelta(hours=horizon) <= block_start


def test_bench_trains_the_same_model_the_bot_deploys():
    params = predictor._make_model().get_params()
    assert (params["n_estimators"], params["max_depth"],
            params["learning_rate"], params["random_state"]) == (50, 3, 0.1, 42)


def test_feature_rows_use_a_bounded_window():
    history = backtest.synthetic(900, 0)
    rows = backtest.feature_rows(history, window=720)
    # Row 800's window starts at row 81, exactly what the bot would hold.
    assert rows[800] == predictor._extract_features(history[81:801], 719)


@pytest.mark.parametrize("wrap", [
    lambda h: h,
    lambda h: {"format": "goldmonitor-backup-1", "files": {"price_history.json": h}},
    lambda h: {"history": h},
])
def test_load_file_accepts_list_backup_and_wrapper(tmp_path, wrap):
    history = backtest.synthetic(5, 0)
    path = tmp_path / "h.json"
    path.write_text(json.dumps(wrap(history)))
    assert backtest.load_file(str(path)) == history


def test_load_file_rejects_something_else(tmp_path):
    path = tmp_path / "h.json"
    path.write_text(json.dumps({"files": {}}))
    with pytest.raises(ValueError):
        backtest.load_file(str(path))


def test_hourly_grid_fills_closed_hours_forward():
    t0 = datetime(2026, 1, 2, 20, tzinfo=timezone.utc)  # a Friday evening
    gold = {t0: 4000.0, t0 + timedelta(hours=3): 4010.0}
    fx = {t0: 35.0}
    rows = backtest.hourly_grid(gold, fx)
    assert len(rows) == 4
    assert [r["usd_oz"] for r in rows] == [4000.0, 4000.0, 4000.0, 4010.0]
    assert rows[0]["thb_gram"] == round(4000.0 * 35.0 / 31.1035, 2)
    assert rows[0]["ts"].endswith("+07:00") and rows[0]["hour"] == 3


def test_report_renders_every_horizon():
    history = backtest.synthetic(1200, 0)
    text = backtest.format_report(backtest.describe(history),
                                  _evaluate(history, folds=2))
    for name in ("4h", "12h", "24h"):
        assert f"| {name} |" in text


# ── Candidates: macro drivers and a daily view ──────────────────

def test_macro_features_see_a_planted_dollar_signal():
    # Weekend hours are not graded, so this needs more rows than 24/7 data.
    history = backtest.synthetic(4500, 3, macro=True, macro_signal=1.5)
    result = _evaluate(history, extract=backtest.with_macro((4, 24)), folds=3)
    assert result["4h"]["pooled"]["has_edge"] is True
    assert result["4h"]["pooled"]["p_value"] < 0.001


def test_macro_features_find_nothing_in_noise():
    for seed in (0, 1):
        history = backtest.synthetic(1500, seed, macro=True)
        result = _evaluate(history, extract=backtest.with_macro((4, 24)), folds=3)
        for name, r in result.items():
            assert r["pooled"]["has_edge"] is False, f"seed {seed} {name}: false edge"


def test_macro_features_are_changes_not_levels():
    history = backtest.synthetic(60, 0, macro=True)
    f = backtest.with_macro((4,))(history, 40)
    base = predictor._extract_features(history, 40)
    assert f[:len(base)] == base
    now, past = history[40], history[36]
    dxy = (now["dxy"] - past["dxy"]) / past["dxy"] * 100
    gold = (now["thb_gram"] - past["thb_gram"]) / past["thb_gram"] * 100
    assert f[len(base):] == pytest.approx([
        dxy, now["us10y"] - past["us10y"],
        (now["vix"] - past["vix"]) / past["vix"] * 100, gold + dxy])


def test_macro_candidates_are_skipped_without_macro_data():
    with contextlib.redirect_stdout(io.StringIO()):
        compared = backtest.compare(backtest.synthetic(1200, 0), folds=2, only="macro")
    assert compared and all(v is None for v in compared.values())
    text = backtest.format_comparison(backtest.describe([]), compared)
    assert "skipped: no macro data" in text


def test_daily_rows_are_new_york_trading_day_closes():
    rows = backtest.daily(backtest.synthetic(24 * 14, 0))
    assert len(rows) == 10  # two weeks, five trading days each
    for row in rows:
        assert row["hour"] == backtest.DAILY_HOUR and row["weekday"] in {1, 2, 3, 4, 5}


def test_daily_edge_test_counts_days_not_hours(monkeypatch):
    calls = []
    real = predictor.edge_significance

    def spy(acc, base, n, horizon):
        calls.append(horizon)
        return real(acc, base, n, horizon)

    monkeypatch.setattr(predictor, "edge_significance", spy)
    rows = backtest.daily(backtest.synthetic(24 * 400, 0))
    _evaluate(rows, horizons={"5d": 120}, folds=2, step_hours=24)
    assert calls and set(calls) == {5}


def test_hourly_grid_carries_macro_forward():
    t0 = datetime(2026, 1, 2, 20, tzinfo=timezone.utc)
    gold = {t0: 4000.0, t0 + timedelta(hours=2): 4010.0}
    rows = backtest.hourly_grid(gold, {t0: 35.0},
                                {"dxy": {t0: 99.0, t0 + timedelta(hours=2): 99.5}})
    assert [r["dxy"] for r in rows] == [99.0, 99.0, 99.5]


def test_comparison_corrects_for_the_number_of_tests():
    fake = {"pooled": {"n_eff": 100, "accuracy": 0.6, "baseline": 0.5,
                       "p_value": 0.03, "has_edge": True}, "folds": []}
    text = backtest.format_comparison({}, {"a": {"4h": fake, "12h": fake}})
    assert "p < 0.0250" in text
    assert "only before correction" in text and "✅ yes" not in text


def test_binomial_tail_survives_a_two_year_pooled_test():
    """Two years of 4h windows pool to thousands of trials. The exact integer
    binomial coefficient overflowed a float there and crashed the bench."""
    assert 0.0 <= predictor._binomial_tail(2200, 4300, 0.52) <= 1.0
    assert predictor._binomial_tail(2300, 4300, 0.5) < 1e-4
    assert predictor._binomial_tail(2000, 4300, 0.5) > 0.99
    # Small n still matches the exact sum.
    import math
    exact = sum(math.comb(20, i) * 0.3 ** i * 0.7 ** (20 - i) for i in range(9, 21))
    assert abs(predictor._binomial_tail(9, 20, 0.3) - exact) < 1e-12
