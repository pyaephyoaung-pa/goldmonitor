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

    def spy(train, test, horizon):
        seen.append((max(s[0] for s in train), test[0][0], horizon))
        return real(train, test, horizon)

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
