"""
Gold Price Prediction Engine
- Technical indicators: RSI, SMA, EMA, MACD, Bollinger Bands, Momentum
- ML model: GradientBoosting classifier for 4h/12h/24h direction
"""

from __future__ import annotations

import bisect
from datetime import datetime, timedelta
import math

import pytz

import events
import goldapi
import i18n
from gold_format import usd_oz_suffix

# Training is scheduled against Bangkok wall-clock time, so `last_trained` must
# be stamped in the same zone as the date the caller compares it to.
BANGKOK_TZ = pytz.timezone("Asia/Bangkok")

# ── History hygiene ─────────────────────────────────────────────

def priced_points(history: list) -> list:
    """The history entries that actually carry a price.

    Everything downstream indexes h["thb_gram"] directly, so a single
    malformed or partially written row raises KeyError — inside the monitor's
    five-minute loop, that is a red run and a crash alert every five minutes
    until someone hand-edits the Gist. chart_points() and regime.vol_regime()
    already filtered for exactly this; analyze(), get_trend_summary() and
    /history did not. Filter once, here, and let every caller share it.
    """
    return [h for h in history
            if isinstance(h, dict) and h.get("thb_gram") is not None]


def trading_prices(prices: list) -> list:
    """The price series with the hours the market was closed taken out.

    The monitor stores a point every hour, weekends included, and spot does
    not move while the market is shut, so the history carries runs of one
    repeated price — two days of them every weekend. The indicators are
    defined over trading periods. Fed the repeats, SMA20 on a Monday morning
    is mostly Friday's close, the Bollinger width collapses to zero so the
    first real move lands outside the bands, and the reading changes all
    weekend on a market that is not trading. A repeat carries no information,
    so each run is kept as one point.
    """
    out = []
    for p in prices:
        if not out or p != out[-1]:
            out.append(p)
    return out


# ── Technical Indicators ────────────────────────────────────────

def calc_rsi(prices: list, period: int = 14) -> float | None:
    """RSI with Wilder's smoothing, measured over the moves the price made.

    The old version read about 20x more extreme than any chart, for two reasons:

      * It averaged only the last `period` deltas — Cutler's variant, with no
        memory. On 14 hourly points one bad morning pinned it near 0: it said
        0.98 on a day a standard 1h RSI(14) read about 20.
      * A window in which nothing moved scored 0, "oversold". The history has
        a point every hour, weekends included, when spot does not move — so
        every weekend read "RSI 0.0, oversold" on a market that was shut.

    Hours with no move are left out, the way a chart has no weekend bars:
    counting them as zero-change periods would also decay both averages, so
    the first move after a weekend would count for far more than it should.
    None until there are `period` moves to measure.
    """
    moves = [b - a for a, b in zip(prices, prices[1:]) if b != a]
    if len(moves) < period:
        return None
    gains = [max(m, 0.0) for m in moves]
    losses = [max(-m, 0.0) for m in moves]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    return round(100 - 100 / (1 + avg_gain / avg_loss), 2)


def calc_sma(prices: list, period: int) -> float | None:
    """Simple Moving Average."""
    if len(prices) < period:
        return None
    return round(sum(prices[-period:]) / period, 2)


def calc_ema(prices: list, period: int) -> float | None:
    """Exponential Moving Average."""
    if len(prices) < period:
        return None
    multiplier = 2 / (period + 1)
    ema = sum(prices[:period]) / period
    for price in prices[period:]:
        ema = (price - ema) * multiplier + ema
    return round(ema, 2)


def _ema_series(prices: list, period: int) -> list:
    """EMA of every prefix of `prices`, from the first full window onward.

    `_ema_series(prices, p)[k]` equals `calc_ema(prices[:p + k], p)` — same
    rounding, one pass instead of one full re-scan per prefix.
    """
    if len(prices) < period:
        return []
    multiplier = 2 / (period + 1)
    ema = sum(prices[:period]) / period
    out = [round(ema, 2)]
    for price in prices[period:]:
        ema = (price - ema) * multiplier + ema
        out.append(round(ema, 2))
    return out


def calc_macd(prices: list) -> dict | None:
    """MACD (12, 26, 9).

    The signal line needs the MACD value at every prefix. Recomputing both EMAs
    from scratch for each of those made this quadratic in len(prices), and it
    sits inside the per-sample feature extraction — so it dominated training
    cost. The prefix EMAs now come from a single incremental pass.
    """
    if len(prices) < 26:
        return None
    s12 = _ema_series(prices, 12)
    s26 = _ema_series(prices, 26)
    if not s12 or not s26:
        return None
    ema12, ema26 = s12[-1], s26[-1]
    macd_line = round(ema12 - ema26, 2)
    # Signal line (9-period EMA of MACD) — approximate
    macd_values = []
    for i in range(26, len(prices) + 1):
        e12, e26 = s12[i - 12], s26[i - 26]
        if e12 and e26:
            macd_values.append(e12 - e26)
    signal = calc_ema(macd_values, 9) if len(macd_values) >= 9 else macd_line
    histogram = round(macd_line - (signal or 0), 2)
    return {"macd": macd_line, "signal": round(signal or 0, 2), "histogram": histogram}


def calc_bollinger(prices: list, period: int = 20, std_dev: float = 2.0) -> dict | None:
    """Bollinger Bands."""
    if len(prices) < period:
        return None
    recent = prices[-period:]
    sma = sum(recent) / period
    variance = sum((p - sma) ** 2 for p in recent) / period
    std = variance ** 0.5
    return {
        "upper": round(sma + std_dev * std, 2),
        "middle": round(sma, 2),
        "lower": round(sma - std_dev * std, 2),
        "position": round((prices[-1] - (sma - std_dev * std)) / (2 * std_dev * std) * 100, 1) if std > 0 else 50,
    }


def calc_momentum(prices: list, period: int = 10) -> float | None:
    """Rate of change (%)."""
    if len(prices) < period + 1:
        return None
    return round(((prices[-1] - prices[-period - 1]) / prices[-period - 1]) * 100, 3)


def calc_volatility(prices: list, period: int = 20) -> float | None:
    """Standard deviation as % of mean (coefficient of variation)."""
    if len(prices) < period:
        return None
    recent = prices[-period:]
    mean = sum(recent) / len(recent)
    if mean == 0:
        return None
    variance = sum((p - mean) ** 2 for p in recent) / len(recent)
    return round((variance ** 0.5 / mean) * 100, 4)


def calc_support_resistance(prices: list, lookback: int = 48) -> dict:
    """Find approximate support and resistance levels."""
    if len(prices) < lookback:
        lookback = len(prices)
    recent = prices[-lookback:]
    sorted_prices = sorted(recent)
    n = len(sorted_prices)
    return {
        "support_1": round(sorted_prices[int(n * 0.10)], 2),
        "support_2": round(sorted_prices[int(n * 0.05)], 2),
        "resistance_1": round(sorted_prices[int(n * 0.90)], 2),
        "resistance_2": round(sorted_prices[int(n * 0.95)], 2),
    }


# ── The overall reading ─────────────────────────────────────────

# From the strongest fall to the strongest rise. The names describe what the
# 1h indicators show. They used to be orders — STRONG BUY, BUY, HOLD, WAIT —
# and the strongest read "the best time to buy", but replayed over two years
# of hourly gold the price was no likelier to be higher 24h after it than
# after any other hour (55% vs 54%, p=0.43). /predict now shows how each
# reading has played out — see ta_track_record.
READINGS = ("OVERSOLD", "DIPPING", "NEUTRAL", "RISING", "OVERBOUGHT")

# The i18n text for each reading. predict() looks the text up by the label
# analyze() chose instead of re-deriving it from the score, so the two can
# never disagree.
_READING_TEXT = {
    "OVERSOLD": "ta.oversold", "DIPPING": "ta.dipping", "NEUTRAL": "ta.neutral",
    "RISING": "ta.rising", "OVERBOUGHT": "ta.overbought",
}


def reading_for(score: float) -> str:
    """The label for a composite score. The thresholds mirror each other
    around zero, so +x and -x sit the same distance from NEUTRAL."""
    if score > 1:
        return "OVERSOLD"
    if score > 0.3:
        return "DIPPING"
    if score >= -0.3:
        return "NEUTRAL"
    if score >= -1:
        return "RISING"
    return "OVERBOUGHT"


# ── Full Technical Analysis ─────────────────────────────────────

def analyze(history: list) -> dict:
    """Run all technical indicators on price history.

    Args:
        history: list of dicts with at least 'thb_gram' field
    Returns:
        dict of all indicator values + interpretation

    Every indicator runs over trading hours only — see trading_prices.
    """
    prices = trading_prices([h["thb_gram"] for h in priced_points(history)])
    if len(prices) < 5:
        return {"error": "Not enough data (need at least 5 data points)"}

    current = prices[-1]

    result = {"current_price": current, "data_points": len(prices)}

    # RSI
    rsi = calc_rsi(prices)
    result["rsi"] = rsi
    if rsi is not None:
        if rsi < 30:
            result["rsi_signal"] = "OVERSOLD"
        elif rsi > 70:
            result["rsi_signal"] = "OVERBOUGHT"
        else:
            result["rsi_signal"] = "NEUTRAL"

    # Moving Averages
    sma5 = calc_sma(prices, 5)
    sma20 = calc_sma(prices, 20)
    ema12 = calc_ema(prices, 12)
    result["sma5"] = sma5
    result["sma20"] = sma20
    result["ema12"] = ema12

    if sma5 and sma20:
        if sma5 > sma20:
            result["ma_signal"] = "BULLISH — short-term above long-term"
        else:
            result["ma_signal"] = "BEARISH — short-term below long-term"
        result["ma_crossover_pct"] = round(((sma5 - sma20) / sma20) * 100, 3)

    # Price vs SMA
    if sma20:
        result["price_vs_sma20"] = round(((current - sma20) / sma20) * 100, 3)

    # MACD
    macd = calc_macd(prices)
    result["macd"] = macd
    if macd:
        if macd["histogram"] > 0:
            result["macd_signal"] = "BULLISH momentum"
        else:
            result["macd_signal"] = "BEARISH momentum"

    # Bollinger Bands
    bb = calc_bollinger(prices)
    result["bollinger"] = bb
    if bb:
        if bb["position"] < 10:
            result["bb_signal"] = "NEAR LOWER BAND"
        elif bb["position"] > 90:
            result["bb_signal"] = "NEAR UPPER BAND"
        else:
            result["bb_signal"] = "WITHIN BANDS"

    # Momentum
    mom = calc_momentum(prices)
    result["momentum"] = mom
    if mom is not None:
        if mom < -0.5:
            result["momentum_signal"] = "DECLINING"
        elif mom > 0.5:
            result["momentum_signal"] = "RISING"
        else:
            result["momentum_signal"] = "FLAT"

    # Volatility
    vol = calc_volatility(prices)
    result["volatility"] = vol

    # Support / Resistance
    sr = calc_support_resistance(prices)
    result["support_resistance"] = sr

    # ── Overall reading (weighted composite) ────────────────────
    # Positive = the price has FALLEN on these measures, negative = it has
    # RISEN. Every weight is mirrored, so the score runs -1.2..+1.2 and both
    # ends can be reached. It used to be lopsided — an unchanged SMA pair
    # counted as "dipping", and the rising side topped out at -0.9 — so in two
    # years of replayed hourly gold OVERBOUGHT never fired once, while the two
    # falling-side readings covered 45% of all hours.
    score = 0.0
    factors = 0

    if rsi is not None:
        if rsi < 30: score += 2
        elif rsi < 40: score += 1
        elif rsi > 70: score -= 2
        elif rsi > 60: score -= 1
        factors += 1

    if sma5 and sma20:
        if sma5 < sma20: score += 1
        elif sma5 > sma20: score -= 1
        factors += 1

    if macd:
        if macd["histogram"] < 0: score += 0.5
        elif macd["histogram"] > 0: score -= 0.5
        factors += 1

    if bb:
        if bb["position"] < 20: score += 1.5
        elif bb["position"] > 80: score -= 1.5
        factors += 1

    if mom is not None:
        if mom < -1: score += 1
        elif mom > 1: score -= 1
        factors += 1

    if factors > 0:
        normalized = round(score / factors, 2)
        result["buy_score"] = normalized
        result["overall_signal"] = reading_for(normalized)

    return result


# ── ML Prediction Engine ────────────────────────────────────────

# Feature-vector order is fixed; see `feature_names` in train_model(). Adding or
# reordering a feature invalidates any model already stored in the Gist, so the
# training metadata records the names alongside the exported models.

# Stamped on every model, like EDGE_TEST. Change it whenever a feature's
# DEFINITION changes but the vector keeps its length — n_features cannot see
# that, and a model fed values from a different formula does not fail, it just
# scores nonsense with full confidence. "rsi-wilder-v1": RSI switched from a
# 14-point simple average to Wilder's smoothing over actual moves.
FEATURE_SET = "rsi-wilder-v1"

EVENT_HOURS_CAP = 168.0  # a week out is "far away" as far as the model cares


def _entry_time(entry: dict):
    """The point's own timestamp, or None if it is unusable."""
    try:
        return datetime.fromisoformat(entry["ts"])
    except (KeyError, ValueError, TypeError):
        return None


def _hours_to_event(entry: dict) -> float:
    t = _entry_time(entry)
    if t is None:
        return EVENT_HOURS_CAP
    return events.hours_to_next(t, cap=EVENT_HOURS_CAP)


def _in_event_window(entry: dict) -> bool:
    t = _entry_time(entry)
    return False if t is None else events.in_event_window(t)


def _extract_features(history: list, idx: int) -> list | None:
    """Extract feature vector for a single data point.
    Requires at least 26 prior points for MACD.

    Every other feature here is derived from the price series itself, which is
    why the models honestly report no edge on what is close to a random walk.
    The two event-timing features are the only EXOGENOUS information in the
    vector — they are computed from the point's own timestamp, so a historical
    row sees exactly what was knowable at that moment.
    """
    if idx < 26:
        return None

    prices = [h["thb_gram"] for h in history[:idx + 1]]
    entry = history[idx]

    rsi = calc_rsi(prices, 14)
    sma5 = calc_sma(prices, 5)
    sma20 = calc_sma(prices, 20)
    ema12 = calc_ema(prices, 12)
    macd = calc_macd(prices)
    bb = calc_bollinger(prices, 20)
    mom = calc_momentum(prices, 10)
    vol = calc_volatility(prices, 20)

    if any(v is None for v in [rsi, sma5, sma20, ema12, macd, bb, mom, vol]):
        return None

    current = prices[-1]
    features = [
        rsi,
        (current - sma5) / sma5 * 100,      # price vs SMA5
        (current - sma20) / sma20 * 100,     # price vs SMA20
        (sma5 - sma20) / sma20 * 100,        # SMA crossover
        macd["macd"],
        macd["histogram"],
        bb["position"],
        mom,
        vol,
        entry.get("hour", 12),
        entry.get("weekday", 0),
        _hours_to_event(entry),
        1.0 if _in_event_window(entry) else 0.0,
        # Price change features
        (prices[-1] - prices[-2]) / prices[-2] * 100 if len(prices) >= 2 else 0,
        (prices[-1] - prices[-4]) / prices[-4] * 100 if len(prices) >= 4 else 0,
    ]
    return features


# ── Outcomes: ONE definition of "did it go up" ──────────────────
#
# Training labels and live grading used to answer DIFFERENT questions.
# _build_labels asked "was the biggest upward swing bigger than the biggest
# downward one?"; resolve_predictions asked "did it close higher?". On a random
# walk those disagree on 13-15% of samples, so the accuracy the model was
# trained for and the hit-rate users were shown measured different things.
#
# Both now go through _outcome_price and _went_up, so they cannot drift apart
# again. Horizons are measured in wall-clock HOURS, not list positions — a
# skipped cron run no longer quietly turns a "24h" label into a 30h one.

# How far past its target an outcome may land and still count. Beyond this the
# data has a gap, and grading against a much later price would score a
# different horizon from the one asked about.
MAX_OUTCOME_GAP = timedelta(hours=6)


def _timeline(history: list) -> tuple:
    """(times, prices) of the priced, timezone-aware points, in time order.

    Naive timestamps are dropped rather than compared: mixing them with aware
    ones raises TypeError, and nothing in this codebase writes a naive one.
    """
    rows = []
    for h in priced_points(history):
        t = _entry_time(h)
        if t is not None and t.tzinfo is not None:
            rows.append((t, h["thb_gram"]))
    rows.sort(key=lambda r: r[0])
    return [t for t, _ in rows], [price for _, price in rows]


def _outcome_price(timeline: tuple, t0: datetime, hours: float) -> tuple:
    """The price that decides an `hours`-ahead call made at t0.

    (price, "ok"), or (None, "pending") if the horizon has not been reached
    yet, or (None, "void") if the first point past it landed more than
    MAX_OUTCOME_GAP late.
    """
    times, prices = timeline
    target = t0 + timedelta(hours=hours)
    i = bisect.bisect_left(times, target)
    if i >= len(times):
        return None, "pending"
    if times[i] - target > MAX_OUTCOME_GAP:
        return None, "void"
    return prices[i], "ok"


def _went_up(price_at: float, price_after: float) -> int:
    """THE definition of UP: closed at or above where the call was made."""
    return 1 if price_after >= price_at else 0


def _build_labels(history: list, idx: int, horizon: int,
                  timeline: tuple | None = None) -> int | None:
    """1 if the price `horizon` hours after row `idx` closed at or above it.

    Exactly how resolve_predictions grades a live forecast, so the model is
    trained on the question it is later scored on. None when there is no fair
    outcome — not matured, a data gap, or an unusable row. Pass `timeline`
    when labelling many rows; building it is the expensive part.
    """
    entry = history[idx] if 0 <= idx < len(history) else None
    if not isinstance(entry, dict) or entry.get("thb_gram") is None:
        return None
    t0 = _entry_time(entry)
    if t0 is None or t0.tzinfo is None:
        return None
    if not goldapi.market_should_be_open(t0):
        # The bot stores a point every hour, weekends included, and spot does
        # not move while the market is shut. A call made then is graded
        # against the same frozen price, and _went_up counts "at or above"
        # as UP, so every closed hour became a free UP label. On two years of
        # real gold that lifted the 4h baseline to 65%, and every accuracy
        # figure the bot showed was inflated with it. Only hours the market
        # is open are something a forecast could be right or wrong about.
        return None
    price_after, status = _outcome_price(
        timeline if timeline is not None else _timeline(history), t0, horizon)
    if status != "ok":
        return None
    return _went_up(entry["thb_gram"], price_after)


# ── Model serialization (no pickle) ─────────────────────────────
#
# Models used to be stored as base64 pickles in the Gist and loaded with
# pickle.loads(). Unpickling EXECUTES CODE, so anything that could write to
# that Gist could run arbitrary code inside the Actions runner — which holds
# the Telegram bot token and every other secret. The trust boundary was a
# single GitHub token guarding what is only ever a data store.
#
# A GradientBoostingClassifier for binary log-loss is a small amount of
# arithmetic, so we export the trees as plain numbers and score them here:
#
#     raw   = intercept + learning_rate * sum(leaf value of each tree)
#     P(up) = 1 / (1 + exp(-raw))
#
# The export is VERIFIED against sklearn's own predict_proba before it is
# stored (see _export_model), so a future sklearn changing its internals
# fails loudly at training time instead of silently scoring differently in
# production. Inference is now pure stdlib arithmetic — no pickle, no
# scikit-learn, no numpy — so only the training job needs those installed.

MODEL_FORMAT = "gbdt-json-1"

# Match sklearn's exactly: leaves are marked by children_left == TREE_LEAF.
_TREE_LEAF = -1

# Agreement required between our scorer and sklearn's, in probability.
_EXPORT_TOLERANCE = 1e-9


def _export_tree(estimator) -> dict:
    """One fitted DecisionTreeRegressor as JSON-safe arrays."""
    t = estimator.tree_
    return {
        "left": t.children_left.tolist(),
        "right": t.children_right.tolist(),
        "feature": t.feature.tolist(),
        "threshold": t.threshold.tolist(),
        # Gradient boosting overwrites leaf values with its line-search step,
        # so tree_.value IS what estimator.predict() returns.
        "value": t.value.reshape(-1).tolist(),
    }


def _tree_value(tree: dict, features: list) -> float:
    """Walk one exported tree to its leaf. sklearn's rule: <= goes left.

    The node budget is not defensive theatre — this walks data read back from
    a shared store, and a corrupted `left` array would otherwise spin forever
    inside the monitor's five-minute loop.
    """
    left, right = tree["left"], tree["right"]
    node = 0
    for _ in range(len(left)):
        if left[node] == _TREE_LEAF:
            return tree["value"][node]
        node = (left[node] if features[tree["feature"][node]] <= tree["threshold"][node]
                else right[node])
    raise ValueError("exported tree has no reachable leaf")


def _score_bundle(bundle: dict, features: list) -> float:
    """P(price goes UP) from an exported bundle. Pure arithmetic, no imports."""
    raw = bundle["intercept"] + bundle["learning_rate"] * sum(
        _tree_value(t, features) for t in bundle["trees"])
    # exp overflows to inf for |raw| far from zero; the limits are 0 and 1.
    if raw < -700:
        return 0.0
    if raw > 700:
        return 1.0
    return 1.0 / (1.0 + math.exp(-raw))


def _export_model(model, X) -> dict | None:
    """Export `model` as arithmetic, or None if it does not reproduce exactly.

    The intercept is recovered from sklearn's own decision_function rather
    than rebuilt from the class prior, so it stays correct whatever sklearn
    does internally — and the whole export is then replayed against
    predict_proba on the training set before it is trusted.
    """
    trees = [_export_tree(est) for est in model.estimators_[:, 0]]
    lr = float(model.learning_rate)

    first = list(X[0])
    intercept = float(model.decision_function(X[:1])[0]
                      - lr * sum(_tree_value(t, first) for t in trees))
    bundle = {"format": MODEL_FORMAT, "intercept": intercept,
              "learning_rate": lr, "trees": trees}

    expected = model.predict_proba(X)[:, 1]
    worst = max(abs(_score_bundle(bundle, list(row)) - p)
                for row, p in zip(X, expected))
    if worst > _EXPORT_TOLERANCE:
        print(f"[predictor] tree export disagrees with sklearn by {worst:.3g} "
              f"— refusing to store it (sklearn internals may have changed)")
        return None
    return bundle


def ml_available() -> bool:
    """True if the training extras (requirements-ml.txt) can be imported.

    Inference has been pure stdlib since models became plain numbers, so numpy
    and scikit-learn are installed only for the job that TRAINS. This lets a
    caller tell "nothing to train yet" apart from "the training job is missing
    its dependencies" — train_model returns None for both, so without it a
    broken install would just stop updating the models with no error anywhere.
    """
    try:
        import numpy  # noqa: F401
        from sklearn.ensemble import GradientBoostingClassifier  # noqa: F401
    except ImportError:
        return False
    return True


# ── Is there an edge? ───────────────────────────────────────────
#
# The old rule — out-of-sample accuracy at least 2 points over the baseline —
# called an "edge" on PURE NOISE in about 20% of retrains per horizon, and 38%
# of retrains showed "✅edge" on at least one. Measured on 60 independent random
# walks, where nothing is predictable. Two things made it that unreliable:
#
#   * the hold-out is small (~55 rows), and
#   * those rows are not independent. Labels OVERLAP: a 24h label shares 23 of
#     its 24 hours with its neighbour's, so 55 rows hold only ~2 independent
#     24h outcomes, and a flat 2-point margin cannot tell skill from luck.
#
# So the rule is now a one-sided binomial test at EDGE_P_VALUE, run on the
# EFFECTIVE sample size — the number of non-overlapping windows the hold-out
# spans. With 30 days of hourly history that makes a 24h edge close to
# impossible to show. That is the honest answer, not a defect: 30 days do not
# hold enough independent 24h outcomes to separate skill from chance.

EDGE_P_VALUE = 0.05

# Stamped on every model. A has_edge computed by an older rule is not trusted —
# otherwise models trained under the flat 2-point margin would keep showing
# "✅edge" until the next 3am retrain replaced them.
EDGE_TEST = "binomial-neff-v1"


def _binomial_tail(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p). Exact.

    Each term is computed in log space. math.comb(n, i) is an exact integer,
    and past n of about 1,000 it no longer fits in a float: the backtest's
    pooled walk-forward test reaches thousands of windows and crashed here.
    """
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    log_p, log_q = math.log(p), math.log1p(-p)
    log_n = math.lgamma(n + 1)
    total = sum(math.exp(log_n - math.lgamma(i + 1) - math.lgamma(n - i + 1)
                         + i * log_p + (n - i) * log_q)
                for i in range(k, n + 1))
    return min(1.0, total)


def edge_significance(accuracy: float, baseline: float, n_test: int,
                      horizon: int) -> tuple:
    """(p_value, n_effective) for "the model beats the baseline".

    `accuracy` and `baseline` are fractions. Accuracy is measured on every
    hold-out row, which gives the steadiest estimate; only its WEIGHT is cut to
    the effective sample size, the way a survey discounts clustered responses.

    The baseline is the better of always-UP and always-DOWN on the hold-out
    itself — the best constant guess in hindsight. That is deliberately
    generous to the null: a model with no skill cannot beat it on average, so
    testing against it keeps false positives at or under EDGE_P_VALUE.
    """
    n_eff = max(1, n_test // max(1, horizon))
    if baseline >= 1.0:
        return 1.0, n_eff
    k = int(round(accuracy * n_eff))
    return _binomial_tail(k, n_eff, baseline), n_eff


# ── Does the TA reading mean anything? ──────────────────────────
#
# A model has to pass edge_significance before its forecast is shown as having
# an edge. The TA reading never faced any test, and it used to tell every
# subscriber "STRONG BUY — the best time to buy". So it gets the same kind of
# test: once a day, replay analyze() over the stored history and record, for
# each reading, how often the price was higher TA_TRACK_HORIZON hours later,
# against how often it was higher after ANY hour of the same stretch.
#
# Readings come in runs — one sharp fall is several OVERSOLD hours in a row,
# sharing most of one outcome — so, as for the models, only independent
# windows count: a case is counted only if it starts at least one horizon
# after the last counted case of the same reading.
#
# Only hours in which the price moved are graded. While the market is shut
# the reading stays frozen at Friday's close and the price sits still, so a
# weekend would count one stale reading again every `horizon` hours — and
# score each of its flat outcomes as UP, since _went_up counts "at or above".

TA_TRACK_HORIZON = 24
# Rows skipped at the start of the history while the indicators settle.
TA_TRACK_WARMUP = 50
# Stamped on the stored record; one computed for other readings or by another
# test is ignored rather than shown next to today's reading.
TA_TRACK_VERSION = "readings-v1"
# Which way the price would lean after each reading IF the reading carried
# information. NEUTRAL implies nothing, so there is nothing to test.
_IMPLIED_MOVE = {"OVERSOLD": "up", "DIPPING": "up",
                 "RISING": "down", "OVERBOUGHT": "down"}


def _binomial_head(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p)."""
    return 1.0 - _binomial_tail(k + 1, n, p)


def ta_track_record(history: list, horizon: int = TA_TRACK_HORIZON) -> dict | None:
    """How the price moved after each TA reading in `history`.

    For every directional reading: `n` independent cases, `ups` of them
    followed by a higher price `horizon` hours later, and whether that beats
    the stretch's own base rate (`base_up`) in the direction the reading
    implies, by the one-sided binomial test at EDGE_P_VALUE. None if no row
    has a matured outcome yet.
    """
    timeline = _timeline(history)
    graded = []  # (time, reading, went_up)
    last_price = None
    for idx, row in enumerate(history):
        price = row.get("thb_gram") if isinstance(row, dict) else None
        moved = price is not None and last_price is not None and price != last_price
        if price is not None:
            last_price = price
        if idx < TA_TRACK_WARMUP or not moved:
            continue
        went_up = _build_labels(history, idx, horizon, timeline)
        if went_up is None:
            continue
        reading = analyze(history[:idx + 1]).get("overall_signal")
        if reading:
            graded.append((_entry_time(history[idx]), reading, went_up))
    if not graded:
        return None

    base_up = sum(up for _, _, up in graded) / len(graded)
    readings = {}
    for name, move in _IMPLIED_MOVE.items():
        cases, last = [], None
        for t, reading, up in graded:
            if reading == name and (last is None
                                    or t - last >= timedelta(hours=horizon)):
                cases.append(up)
                last = t
        n, ups = len(cases), sum(cases)
        if not n:
            readings[name] = {"n": 0, "ups": 0, "has_edge": False}
            continue
        if move == "up":
            p_value = _binomial_tail(ups, n, base_up)
            beats = ups / n > base_up
        else:
            p_value = _binomial_head(ups, n, base_up)
            beats = ups / n < base_up
        readings[name] = {"n": n, "ups": ups, "p_value": round(p_value, 4),
                          "has_edge": beats and p_value < EDGE_P_VALUE}

    times = timeline[0]
    return {
        "version": TA_TRACK_VERSION,
        "horizon": horizon,
        "base_up": round(base_up, 4),
        "days": max(1, round((times[-1] - times[0]).total_seconds() / 86400)),
        "readings": readings,
    }


def _stored_track(model_data: dict, reading: str | None) -> dict | None:
    """The nightly record for `reading`, if one is stored and usable.

    It comes back from a shared store, so every field is checked rather than
    trusted — /predict must not crash on a hand-edited Gist.
    """
    track = model_data.get("ta_track")
    if (reading not in _IMPLIED_MOVE or not isinstance(track, dict)
            or track.get("version") != TA_TRACK_VERSION):
        return None
    readings = track.get("readings")
    rec = readings.get(reading) if isinstance(readings, dict) else None
    if not isinstance(rec, dict):
        return None
    n, ups = rec.get("n"), rec.get("ups")
    base, days, horizon = track.get("base_up"), track.get("days"), track.get("horizon")
    if not (isinstance(n, int) and isinstance(ups, int) and 0 <= ups <= n
            and isinstance(base, (int, float)) and 0 <= base <= 1
            and isinstance(days, int) and isinstance(horizon, int)):
        return None
    return {"reading": reading, "move": _IMPLIED_MOVE[reading], "n": n,
            "ups": ups, "base_up": base, "days": days, "horizon": horizon,
            "has_edge": rec.get("has_edge") is True}


def _make_model():
    """The classifier every horizon is trained with. backtest.py uses the same
    one, so what the bench measures is what the bot deploys."""
    from sklearn.ensemble import GradientBoostingClassifier
    return GradientBoostingClassifier(
        n_estimators=50,
        max_depth=3,
        learning_rate=0.1,
        random_state=42,
    )


def train_model(history: list) -> dict | None:
    """Train gradient boosting models for 4h, 12h, 24h prediction.

    Returns the models exported as plain numbers (see _export_model), or None
    if there is not enough data — or if an export could not be verified.
    """
    try:
        import numpy as np
        from sklearn.ensemble import GradientBoostingClassifier  # noqa: F401
    except ImportError:
        print("[predictor] scikit-learn not available — skipping ML training")
        return None

    if len(history) < 100:
        print(f"[predictor] Need 100+ data points for training, have {len(history)}")
        return None

    models = {}
    horizons = {"4h": 4, "12h": 12, "24h": 24}

    # Feature rows do not depend on the horizon — only the LABELS do. Extract
    # each row once here instead of three times inside the horizon loop.
    feature_rows = {i: _extract_features(history, i) for i in range(26, len(history))}
    timeline = _timeline(history)

    for name, horizon in horizons.items():
        # Build samples in chronological order (do NOT shuffle — time series).
        X, y = [], []
        for i in range(26, len(history)):
            features = feature_rows.get(i)
            label = _build_labels(history, i, horizon, timeline)
            if features is not None and label is not None:
                X.append(features)
                y.append(label)

        if len(X) < 60:
            print(f"[predictor] Not enough labeled data for {name}: {len(X)} samples")
            continue

        X_arr = np.array(X)
        y_arr = np.array(y)

        # ── Honest evaluation: chronological hold-out ────────────────
        # The previous version reported *training* accuracy, which on a
        # near-random-walk price series just measures overfitting. We instead
        # train on the first 80% and score on the most recent 20% the model has
        # never seen, then compare against a majority-class baseline so we can
        # tell whether the model has any real edge over a coin flip.
        split = int(len(X_arr) * 0.8)
        X_tr, X_te = X_arr[:split], X_arr[split:]
        y_tr, y_te = y_arr[:split], y_arr[split:]

        if len(X_te) < 20:
            print(f"[predictor] {name}: too few hold-out samples ({len(X_te)}) — skipping")
            continue

        # A one-sided stretch of history gives every sample the same label, and
        # sklearn refuses to fit a single class. That is a plain ValueError out
        # of train_model, which in the monitor means a crash alert and a red run
        # at 3am every day until the price series changes shape. Skip the
        # horizon instead — the others may still be trainable.
        if len(set(y_tr.tolist())) < 2:
            print(f"[predictor] {name}: training window is all one class "
                  f"— skipping this horizon")
            continue

        try:
            eval_model = _make_model()
            eval_model.fit(X_tr, y_tr)
            oos_frac = eval_model.score(X_te, y_te)
            oos_acc = round(oos_frac * 100, 1)
            train_acc = round(eval_model.score(X_tr, y_tr) * 100, 1)
        except ValueError as e:
            print(f"[predictor] {name}: hold-out fit failed ({e}) — skipping")
            continue

        # Majority-class baseline measured on the same hold-out window.
        ones = int(y_te.sum())
        n_te = len(y_te)
        baseline_frac = max(ones, n_te - ones) / n_te
        baseline_acc = round(baseline_frac * 100, 1)

        # "Edge" = beats that baseline by more than chance would, counting the
        # hold-out as the few independent windows it really is.
        p_value, n_eff = edge_significance(oos_frac, baseline_frac, n_te, horizon)
        has_edge = oos_frac > baseline_frac and p_value < EDGE_P_VALUE

        print(
            f"[predictor] {name}: OOS={oos_acc}% baseline={baseline_acc}% "
            f"train={train_acc}% edge={has_edge} p={p_value:.3f} "
            f"({len(X)} samples, {n_te} test = {n_eff} independent)"
        )

        # Deploy a model trained on ALL data; the metrics above describe its
        # expected real-world skill.
        try:
            model = _make_model()
            model.fit(X_arr, y_arr)
        except ValueError as e:
            print(f"[predictor] {name}: final fit failed ({e}) — skipping")
            continue

        bundle = _export_model(model, X_arr)
        if bundle is None:
            continue  # verification failed; better no model than a wrong one

        models[name] = {
            "trees": bundle,
            # Stamped so predict() can refuse a model trained on a different
            # feature vector — adding a feature silently invalidates a stored
            # model, and the resulting error is otherwise opaque.
            "n_features": X_arr.shape[1],
            "feature_set": FEATURE_SET,
            "accuracy": oos_acc,          # back-compat: now the honest OOS number
            "oos_accuracy": oos_acc,
            "baseline_accuracy": baseline_acc,
            "train_accuracy": train_acc,
            "has_edge": has_edge,
            "edge_test": EDGE_TEST,
            "edge_p_value": round(p_value, 4),
            "effective_test_samples": n_eff,
            "samples": len(X),
            "test_samples": n_te,
        }

    if not models:
        return None

    return {
        "models": models,
        # Bangkok time: the caller's "already trained today?" guard compares
        # this against a BKK date. A naive UTC stamp (what GitHub Actions
        # produces) is a calendar day behind at the 3am BKK training hour, so
        # the guard never matched and every 5-minute tick retrained.
        "last_trained": datetime.now(BANGKOK_TZ).isoformat(),
        "total_history": len(history),
        "feature_names": [
            "rsi", "price_vs_sma5", "price_vs_sma20", "sma_crossover",
            "macd", "macd_histogram", "bb_position", "momentum",
            "volatility", "hour", "weekday",
            "hours_to_event", "in_event_window",
            "change_1h", "change_4h",
        ],
    }


def predict(history: list, model_data: dict, lang: str | None = None) -> dict:
    """Make predictions using trained models + technical analysis.

    Returns prediction for each horizon with confidence.
    """
    result = {}
    ta = analyze(history)
    result["technical_analysis"] = ta

    # Include USD price from latest history entry
    if history:
        result["usd_oz"] = history[-1].get("usd_oz")

    # Technical reading (always available once there is enough data). With
    # too little data there is no reading, and no text — this used to default
    # the score to 0 and describe a price it had not measured as "stable".
    reading_key = _READING_TEXT.get(ta.get("overall_signal"))
    if reading_key:
        result["ta_outlook"] = i18n.t(reading_key, lang)
    track = _stored_track(model_data, ta.get("overall_signal"))
    if track:
        result["ta_track"] = track

    # ML predictions (if models exist)
    models_dict = model_data.get("models", {})
    if not models_dict or len(history) < 27:
        result["ml_available"] = False
        if len(history) >= 100:
            result["ml_note"] = i18n.t("predict.ml_ready", lang, n=len(history))
        else:
            result["ml_note"] = i18n.t("predict.ml_collecting", lang,
                                       n=len(history), need=100 - len(history))
        return result

    features = _extract_features(history, len(history) - 1)
    if features is None:
        result["ml_available"] = False
        return result

    features = list(features)
    result["ml_available"] = True
    result["predictions"] = {}

    for horizon_name, minfo in models_dict.items():
        try:
            trained_n = minfo.get("n_features")
            if trained_n is not None and trained_n != len(features):
                result["predictions"][horizon_name] = {
                    "stale": True,
                    "error": (f"trained on {trained_n} features, now "
                              f"{len(features)} — retrains at 3am BKK"),
                }
                continue

            bundle = minfo.get("trees")
            if not bundle:
                # A pre-switchover pickle. Deliberately NOT loaded: unpickling
                # is the code-execution path this format exists to remove.
                # Tonight's 3am retrain replaces it; until then, TA only.
                result["predictions"][horizon_name] = {
                    "stale": True,
                    "error": "stored in the old pickle format — retrains at 3am BKK",
                }
                continue

            if minfo.get("feature_set") != FEATURE_SET:
                # Same length, different formulas: the trees' thresholds were
                # learned on values this vector no longer produces.
                result["predictions"][horizon_name] = {
                    "stale": True,
                    "error": "trained on older feature formulas — retrains at 3am BKK",
                }
                continue

            proba_up = _score_bundle(bundle, features)
            direction = "UP" if proba_up >= 0.5 else "DOWN"
            result["predictions"][horizon_name] = {
                "direction": direction,
                "confidence": round(max(proba_up, 1.0 - proba_up) * 100, 1),
                "model_accuracy": minfo.get("accuracy"),
                "oos_accuracy": minfo.get("oos_accuracy", minfo.get("accuracy")),
                "baseline_accuracy": minfo.get("baseline_accuracy"),
                # Only a verdict from the current test counts. One stamped by the
                # old flat 2-point rule is ignored until the next retrain.
                "has_edge": (bool(minfo.get("has_edge"))
                             and minfo.get("edge_test") == EDGE_TEST),
                "training_samples": minfo.get("samples"),
            }
        except Exception as e:
            result["predictions"][horizon_name] = {"error": str(e)}

    # ── Combined Signal ─────────────────────────────────────────
    if result.get("predictions"):
        directional = [
            p for p in result["predictions"].values()
            if isinstance(p, dict) and "direction" in p
        ]
        # Only trust horizons that actually beat the baseline out-of-sample.
        edged = [p for p in directional if p.get("has_edge")]
        result["ml_has_edge"] = bool(edged)

        if not edged:
            # Honesty: none of the models show real predictive skill. Don't
            # dress up coin-flips as a forecast.
            key = "ta.no_edge"
        else:
            up_votes = sum(1 for p in edged if p.get("direction") == "UP")
            total = len(edged)
            if up_votes > total / 2:
                key = "ta.bullish"
            elif up_votes < total / 2:
                key = "ta.bearish"
            else:
                key = "ta.mixed"
        # The key too, so a caller rendering several languages from one
        # prediction (the evening summary) can render it in each.
        result["combined_outlook_key"] = key
        result["combined_outlook"] = i18n.t(key, lang)

    return result


# ── Prediction Accuracy Tracker ─────────────────────────────────
# Every recorded ML prediction is later scored against what the price actually
# did, giving a LIVE hit-rate — far more meaningful than backtest numbers.

PREDICTION_LOG_CAP = 300  # keep the Gist file bounded


def record_predictions(model_data: dict, prediction: dict, current_price: float,
                       now_iso: str | None = None) -> dict:
    """Append the current ML predictions to model_data["predictions"]."""
    preds = model_data.setdefault("predictions", [])
    if now_iso is None:
        now_iso = datetime.now().astimezone().isoformat()
    for horizon, p in (prediction.get("predictions") or {}).items():
        if "direction" not in p:
            continue
        try:
            hours = int(horizon.rstrip("h"))
        except ValueError:
            continue
        preds.append({
            "ts": now_iso,
            "horizon": horizon,
            "hours": hours,
            "direction": p["direction"],
            "price_at": current_price,
            "confidence": p.get("confidence"),
            "resolved": False,
        })
    model_data["predictions"] = preds[-PREDICTION_LOG_CAP:]
    return model_data


def resolve_predictions(model_data: dict, history: list) -> bool:
    """Score matured predictions against actual prices. Returns True if changed.

    A prediction matures `hours` after it was made; the first history point at
    or after that target decides UP/DOWN. If the nearest data point is too far
    past the target (data gap > 6h), the prediction is voided, not scored.
    """
    preds = model_data.get("predictions", [])
    if not preds or not history:
        return False

    timeline = _timeline(history)
    if not timeline[0]:
        return False

    changed = False
    for p in preds:
        if p.get("resolved"):
            continue
        try:
            t0 = datetime.fromisoformat(p["ts"])
        except (KeyError, ValueError, TypeError):
            p["resolved"] = True
            p["void"] = True
            changed = True
            continue
        price_after, status = _outcome_price(timeline, t0, p.get("hours", 24))
        if status == "pending":
            continue
        p["resolved"] = True
        changed = True
        if status == "void":
            p["void"] = True  # data gap too large to score fairly
            continue
        actual_dir = "UP" if _went_up(p["price_at"], price_after) else "DOWN"
        p["actual"] = actual_dir
        p["actual_price"] = price_after
        p["correct"] = (actual_dir == p["direction"])
    return changed


def prediction_hit_rates(model_data: dict) -> dict:
    """Live accuracy per horizon: {horizon: {"n", "correct", "hit_pct"}}."""
    out = {}
    for p in model_data.get("predictions", []):
        if not p.get("resolved") or p.get("void") or "correct" not in p:
            continue
        s = out.setdefault(p.get("horizon", "?"), {"n": 0, "correct": 0})
        s["n"] += 1
        s["correct"] += 1 if p["correct"] else 0
    for s in out.values():
        s["hit_pct"] = round(s["correct"] / s["n"] * 100, 1) if s["n"] else None
    return out


# ── Trend Analysis ──────────────────────────────────────────────

# "24h change" used to be prices[-24]: 24 POINTS back. That is 23 hours on a
# perfect hourly series — every window was off by one — and anything at all on
# a real one. While GitHub ran the monitor 4–8 times a day, points sat ~4 hours
# apart, so "24h" spanned about four days and "30d" about three months, and a
# 720-point history kept those old points for weeks after the schedule was
# fixed. Windows are now wall-clock hours, like the ML labels: the change since
# the point nearest `latest - window`, reported only when a point lies close
# enough to that moment to measure the window it is named for.

TREND_WINDOWS = {"1h": 1, "4h": 4, "24h": 24, "7d": 168, "30d": 720}
# How far the reference point may sit from the window's start: a tenth of the
# window, but at least half an hour (points are ~an hour apart). A "24h"
# change measured over 31 hours is not reported as a 24h change.
TREND_TOLERANCE = 0.1
TREND_MIN_TOLERANCE = timedelta(minutes=30)
# Windows that also get a high/low.
TREND_RANGES = ("24h", "7d")
# A streak counts consecutive hourly moves. Points further apart than this
# end it: one step across a five-hour gap is not a "5h consecutive rise".
STREAK_MAX_STEP = timedelta(minutes=90)


def _point_near(times: list, target: datetime, tolerance: timedelta) -> int | None:
    """Index of the point nearest `target`, or None if none is within tolerance."""
    i = bisect.bisect_left(times, target)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(times) and abs(times[j] - target) <= tolerance:
            if best is None or abs(times[j] - target) < abs(times[best] - target):
                best = j
    return best


def get_trend_summary(history: list) -> dict:
    """Changes, highs/lows and the current streak over wall-clock windows.

    A window with no point near its start is left out rather than measured
    over the wrong span; every caller already treats a missing key as "not
    available".
    """
    priced = priced_points(history)
    if len(priced) < 2:
        return {"error": "Not enough data"}

    def pct_change(old, new):
        return round(((new - old) / old) * 100, 3) if old else 0

    result = {"current": priced[-1]["thb_gram"]}
    times, prices = _timeline(history)
    if len(prices) < 2:
        return result
    latest, current = times[-1], prices[-1]

    for label, hours in TREND_WINDOWS.items():
        window = timedelta(hours=hours)
        tolerance = max(TREND_MIN_TOLERANCE, window * TREND_TOLERANCE)
        j = _point_near(times, latest - window, tolerance)
        if j is None or j == len(times) - 1:
            continue
        result[f"change_{label}"] = pct_change(prices[j], current)
        if label in TREND_RANGES:
            result[f"high_{label}"] = round(max(prices[j:]), 2)
            result[f"low_{label}"] = round(min(prices[j:]), 2)

    # Consecutive hourly moves in one direction, newest first.
    streak, direction = 0, None
    for i in range(len(prices) - 1, 0, -1):
        if times[i] - times[i - 1] > STREAK_MAX_STEP:
            break
        step = ("up" if prices[i] > prices[i - 1]
                else "down" if prices[i] < prices[i - 1] else None)
        if step is None or (direction is not None and step != direction):
            break
        direction = step
        streak += 1

    result["streak"] = streak
    result["streak_direction"] = direction or "flat"
    return result


# Who sees the ML forecasts. The owner always — they are the diagnostics. Anyone
# else only once a model has passed the edge test: until then they were noise
# with a confidence bar on it. Every nightly model failed the test, and so did
# the same model trained on two years of hourly gold (28x the data the bot
# keeps), and two pretrained forecasters, Chronos-Bolt and Chronos-2, scored
# on months they had never seen — none beat always guessing the more common
# direction.


def ml_visible(prediction: dict, show_ml: bool) -> bool:
    return show_ml or prediction.get("ml_has_edge") is True


# Outlook keys that state a direction. "ta.no_edge" says the calls are noise,
# so it needs no label of its own.
DIRECTIONAL_OUTLOOKS = ("ta.bullish", "ta.bearish", "ta.mixed")


def experimental_label(lang: str | None = None) -> str:
    """The tag every UP/DOWN call is shown with, wherever it is shown.

    Kept even when a model passes the daily edge gate: that gate sees about 30
    days, and the two-year walk-forward bench has found no horizon that beats
    the baseline (monthly_report.py). Until the bench says otherwise, a call
    is an experiment, and the message says so next to it.
    """
    return i18n.t("predict.experimental", lang)


def label_outlook(text: str, key: str | None, lang: str | None = None) -> str:
    """`text` with the experimental tag appended if `key` states a direction."""
    if key in DIRECTIONAL_OUTLOOKS:
        return f"{text} · {experimental_label(lang)}"
    return text


def format_prediction_message(prediction: dict, lang: str | None = None,
                              show_ml: bool = False) -> str:
    """Format prediction results into a Telegram-friendly message.

    `show_ml` is for the owner: the ML lines, the live hit-rate and the
    training note appear for everyone else only while a model has an edge.

    Indicator names (RSI, MACD, Bollinger) stay untranslated on purpose — they
    are read as symbols in every locale.
    """
    show = ml_visible(prediction, show_ml)
    lines = [i18n.t("predict.title", lang), "━━━━━━━━━━━━━━━"]

    ta = prediction.get("technical_analysis", {})

    # Current price context
    if ta.get("current_price"):
        lines.append(i18n.t("predict.current", lang,
                            price=ta["current_price"],
                            usd=usd_oz_suffix(prediction.get("usd_oz"))))

    # RSI with visual bar
    if ta.get("rsi") is not None:
        rsi = ta["rsi"]
        if rsi < 30:
            rsi_bar = "▓░░░░ Oversold"
        elif rsi < 40:
            rsi_bar = "▓▓░░░ Low"
        elif rsi < 60:
            rsi_bar = "▓▓▓░░ Neutral"
        elif rsi < 70:
            rsi_bar = "▓▓▓▓░ High"
        else:
            rsi_bar = "▓▓▓▓▓ Overbought"
        lines.append(f"📊 RSI (1h): {rsi} [{rsi_bar}]")

    lines.append("━━━━━━━━━━━━━━━")

    # Moving Averages
    if ta.get("sma5") and ta.get("sma20"):
        cross_pct = ta.get("ma_crossover_pct", 0)
        if cross_pct > 0:
            lines.append(f"📈 SMA5 > SMA20: +{cross_pct}% (Bullish)")
        else:
            lines.append(f"📉 SMA5 < SMA20: {cross_pct}% (Bearish)")

    # MACD
    if ta.get("macd"):
        macd = ta["macd"]
        hist_arrow = "📈" if macd["histogram"] > 0 else "📉"
        lines.append(f"{hist_arrow} MACD: {macd['macd']} | Signal: {macd['signal']} | Hist: {macd['histogram']}")

    # Bollinger Bands
    if ta.get("bollinger"):
        bb = ta["bollinger"]
        lines.append(
            f"📏 Bollinger: ↑{bb['upper']:,.0f} ─{bb['middle']:,.0f}─ ↓{bb['lower']:,.0f} "
            f"(Position: {bb['position']}%)"
        )

    # Momentum & Volatility
    parts = []
    if ta.get("momentum") is not None:
        parts.append(f"Momentum: {ta['momentum']:+.3f}%")
    if ta.get("volatility") is not None:
        parts.append(f"Vol: {ta['volatility']:.4f}%")
    if parts:
        lines.append(f"⚡ {' | '.join(parts)}")

    # Support / Resistance
    sr = ta.get("support_resistance")
    if sr:
        lines.append(
            f"🔻 Support: ฿{sr['support_1']:,.0f} / ฿{sr['support_2']:,.0f}\n"
            f"🔺 Resistance: ฿{sr['resistance_1']:,.0f} / ฿{sr['resistance_2']:,.0f}"
        )

    # Overall TA signal
    lines.append("━━━━━━━━━━━━━━━")
    if ta.get("overall_signal"):
        lines.append(i18n.t("predict.tech_signal", lang,
                            signal=ta["overall_signal"], score=ta.get("buy_score", "?")))

    # What followed this reading before — see ta_track_record.
    track = prediction.get("ta_track")
    if track and track["n"]:
        up = track["move"] == "up"
        hits = track["ups"] if up else track["n"] - track["ups"]
        base = track["base_up"] if up else 1 - track["base_up"]
        lines.append(i18n.t(
            "predict.ta_track_up" if up else "predict.ta_track_down", lang,
            days=track["days"], signal=track["reading"], h=track["horizon"],
            hits=hits, n=track["n"], rate=round(hits / track["n"] * 100),
            base=round(base * 100),
            verdict="✅edge" if track["has_edge"] else "⚠️no-edge"))
    elif track:
        lines.append(i18n.t("predict.ta_track_none", lang,
                            days=track["days"], signal=track["reading"]))

    # The expected range (rangecast.py), rendered by the caller, which owns
    # the range log. Shown to everyone: it claims a coverage, not a
    # direction, and its own record sits next to it.
    if prediction.get("range_text"):
        lines.append(prediction["range_text"].lstrip("\n"))
    # 1, 3 and 6 months (longrange.py): the same kind of claim, from daily
    # closes since 2000, with its replayed hit-rate on each line.
    if prediction.get("long_range_text"):
        lines.append(prediction["long_range_text"].lstrip("\n"))

    # ML Predictions
    if show and prediction.get("predictions"):
        lines.append("")
        lines.append(i18n.t("predict.ml_header", lang))
        lines.append(f"  {experimental_label(lang)}")
        for horizon, pred in sorted(prediction["predictions"].items()):
            if "direction" in pred:
                arrow = "🟢" if pred["direction"] == "UP" else "🔴"
                conf_bar = "▓" * int(pred["confidence"] / 20) + "░" * (5 - int(pred["confidence"] / 20))
                edge_tag = "✅edge" if pred.get("has_edge") else "⚠️no-edge"
                oos = pred.get("oos_accuracy")
                base = pred.get("baseline_accuracy")
                acc_part = ""
                if oos is not None and base is not None:
                    acc_part = f" | OOS {oos}% vs base {base}% {edge_tag}"
                lines.append(
                    f"  {arrow} {horizon}: {pred['direction']} "
                    f"[{conf_bar}] {pred['confidence']}%{acc_part}"
                )
            elif "error" in pred:
                lines.append(f"  ⚠️ {horizon}: {pred['error']}")

        if any(p.get("stale") for p in prediction["predictions"].values()
               if isinstance(p, dict)):
            lines.append(i18n.t("predict.models_stale", lang))

        if prediction.get("ml_has_edge") is False:
            lines.append(i18n.t("predict.no_edge_note", lang))

    # Live (real-world) hit-rate from the prediction tracker
    rates = (prediction.get("hit_rates") or {}) if show else {}
    scored = {h: s for h, s in rates.items() if s.get("n")}
    if scored:
        parts = [
            f"{h}: {s['hit_pct']}% (n={s['n']})"
            for h, s in sorted(scored.items())
        ]
        lines.append(i18n.t("predict.live_hit_rate", lang, parts=" | ".join(parts)))

    # Final Outlook
    lines.append("━━━━━━━━━━━━━━━")
    if show and prediction.get("combined_outlook"):
        outlook = label_outlook(prediction["combined_outlook"],
                                prediction.get("combined_outlook_key"), lang)
        lines.append(f"💡 {outlook}")
    if prediction.get("ta_outlook"):
        lines.append(f"📋 {prediction['ta_outlook']}")

    if not show and prediction.get("predictions"):
        # Say why the section is missing rather than leave a silent gap.
        lines.append(i18n.t("predict.ml_hidden", lang))
    if show_ml and not prediction.get("ml_available"):
        lines.append(i18n.t("predict.ml_note", lang,
                            note=prediction.get("ml_note", "")))

    # Recent headlines, last: reading matter, not part of any figure above.
    if prediction.get("news_text"):
        lines.append(prediction["news_text"])

    return "\n".join(lines)
