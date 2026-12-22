"""
Unified Telegram bot core for Gold Monitor.

This module is the single source of truth for:
  * sending / receiving Telegram messages
  * every /command handler
  * command dispatch (owner checks, prefix matching)

Both entrypoints — bot_commands.py (polling) and api/webhook.py (instant
webhook) — are now thin wrappers around dispatch_update() here. Previously each
held its own ~400-line copy of these handlers, which drifted out of sync.
"""

from __future__ import annotations

import math
import os
import re
import time
import traceback
import html as html_module
import json
from datetime import date, datetime, timedelta

import pytz
import requests

import events
import gta
import i18n
import longrange
import news
import storage
import predictor
import rangecast
import regime
import goldapi
import signals
import tradeplan
from gold_format import (fmt, fmt_target, fmt_usd, change_arrow,
                         gold_breakdown, usd_oz_suffix)

BANGKOK_TZ = pytz.timezone("Asia/Bangkok")
TG_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")


# ── Dead-token detection ────────────────────────────────────────
#
# Every Telegram failure in this module is swallowed on purpose: one flaky send
# should not abort a monitor run. But that makes a REVOKED TOKEN invisible —
# every call 401s, every error is caught, the cron reports success, and no
# message ever leaves. Green and mute is the worst state to be in.
#
# It also cannot be reported the usual way: an alert about a dead token would
# need that same dead token to send it. So the only signal left is the process
# itself failing, which turns the Actions run red and emails the owner.

_AUTH_FAILED = False


def auth_failed() -> bool:
    """True if Telegram rejected the bot token (401) at any point this run."""
    return _AUTH_FAILED


def reset_auth_state():
    """Test hook — each cron run is a fresh process, so nothing else needs it."""
    global _AUTH_FAILED
    _AUTH_FAILED = False


def _note_auth_failure(where: str):
    global _AUTH_FAILED
    if not _AUTH_FAILED:  # first occurrence only; every later call would 401 too
        print(f"[bot] ❌ TELEGRAM TOKEN REJECTED (401) during {where}.")
        print("[bot]    No message can be sent, including this warning.")
        print("[bot]    Update TELEGRAM_BOT_TOKEN in the GitHub repo secrets"
              " (and Vercel) to the current token from @BotFather.")
    _AUTH_FAILED = True


def _is_unauthorized(response=None, payload: dict | None = None) -> bool:
    """Telegram signals a bad token as HTTP 401 and error_code 401."""
    if response is not None and getattr(response, "status_code", None) == 401:
        return True
    return bool(payload) and payload.get("error_code") == 401


# ── Telegram I/O ────────────────────────────────────────────────

def send_message(text: str, chat_id: str = "", reply_markup: dict | None = None) -> dict | None:
    """Send a Telegram message (HTML), with a plain-text retry on parse errors.

    `reply_markup` optionally attaches an inline keyboard.
    Returns the Telegram API response dict (or None on hard failure) so callers
    can react to error codes (e.g. 403 = bot blocked).
    """
    cid = chat_id or TG_CHAT_ID
    if not TG_BOT_TOKEN or not cid:
        print(f"[bot] No credentials. Message:\n{text}")
        return None
    payload = {"chat_id": cid, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
            json=payload,
            timeout=10,
        )
        resp = r.json()
        if resp.get("ok"):
            return resp
        if _is_unauthorized(r, resp):
            _note_auth_failure("sendMessage")
            return resp  # retrying cannot help — the token itself is rejected
        print(f"[bot] Telegram error: {resp.get('description')} (code={resp.get('error_code')})")
        # 429 Too Many Requests — respect Telegram's retry_after and retry once.
        if resp.get("error_code") == 429:
            wait = min(resp.get("parameters", {}).get("retry_after", 1), 30)
            print(f"[bot] Rate limited — retrying after {wait}s")
            time.sleep(wait)
            # Resend the ORIGINAL payload — rebuilding it here used to drop
            # reply_markup, so a rate-limited /help arrived with no buttons.
            r = requests.post(
                f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
                json=payload,
                timeout=10,
            )
            return r.json()
        # Retry without HTML parse_mode in case of a formatting error
        if resp.get("error_code") == 400:
            r2 = requests.post(
                f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
                json={"chat_id": cid, "text": text},
                timeout=10,
            )
            resp2 = r2.json()
            print(f"[bot] Retry without HTML: {'OK' if resp2.get('ok') else 'failed'}")
            return resp2
        return resp
    except Exception as e:
        print(f"[bot] Send error: {e}")
        return None


def answer_callback_query(callback_id: str):
    """Ack a button press so Telegram stops showing the loading spinner."""
    if not TG_BOT_TOKEN:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/answerCallbackQuery",
            json={"callback_query_id": callback_id},
            timeout=10,
        )
    except Exception as e:
        print(f"[bot] answerCallbackQuery error: {e}")


def send_photo(photo_url: str, caption: str, chat_id: str = "") -> dict | None:
    """Send a photo by URL via Telegram sendPhoto."""
    cid = chat_id or TG_CHAT_ID
    if not TG_BOT_TOKEN or not cid:
        print(f"[bot] No credentials. Photo: {photo_url}")
        return None
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto",
            json={"chat_id": cid, "photo": photo_url,
                  "caption": caption, "parse_mode": "HTML"},
            timeout=15,
        )
        resp = r.json()
        if not resp.get("ok"):
            print(f"[bot] sendPhoto error: {resp.get('description')}")
        return resp
    except Exception as e:
        print(f"[bot] sendPhoto error: {e}")
        return None


def get_updates(offset: int = 0) -> list:
    """Fetch new Telegram messages (long-poll)."""
    if not TG_BOT_TOKEN:
        return []
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/getUpdates",
            params={"offset": offset, "timeout": 5, "limit": 20},
            timeout=15,
        )
        if _is_unauthorized(r):
            _note_auth_failure("getUpdates")
            return []
        r.raise_for_status()
        return r.json().get("result", [])
    except Exception as e:
        print(f"[bot] getUpdates error: {e}")
        return []


def webhook_status() -> dict:
    """Raw getWebhookInfo result ({} if unset or unreachable)."""
    if not TG_BOT_TOKEN:
        return {}
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/getWebhookInfo",
            timeout=10,
        )
        if _is_unauthorized(r):
            _note_auth_failure("getWebhookInfo")
            return {}
        r.raise_for_status()
        return r.json().get("result", {}) or {}
    except Exception as e:
        print(f"[bot] getWebhookInfo error: {e}")
        return {}


def webhook_is_configured() -> bool:
    """True if a Telegram webhook URL is set.

    Telegram refuses getUpdates (HTTP 409) while a webhook is active, so the
    poller uses this to self-disable and avoid wasted, conflicting runs.
    """
    return bool(webhook_status().get("url"))


# ── Webhook health ──────────────────────────────────────────────
#
# A webhook that is registered but REJECTING updates is the worst failure this
# bot has: the poller self-disables because a webhook exists, the webhook drops
# everything on the floor, and nothing anywhere raises. Commands simply stop,
# silently, until somebody notices by hand. (Exactly that happened after
# WEBHOOK_SECRET was made mandatory — Vercel had the secret but Telegram was
# never re-registered to send it, so every update 403'd.)
#
# Sending still works while receiving is broken — they are separate API calls —
# so the bot can always tell the owner about it.

WEBHOOK_ERROR_WINDOW_MIN = 90   # an error this recent counts as "happening now"
WEBHOOK_PENDING_ALERT = 10      # updates piling up unconsumed
WEBHOOK_WARN_INTERVAL_H = 6     # do not nag on every run


def webhook_health(status: dict | None = None) -> dict:
    """Assess the webhook. `healthy` is True when there is nothing to report.

    A webhook that is not configured at all is NOT unhealthy — that is the
    valid polling setup.
    """
    info = webhook_status() if status is None else status
    url = info.get("url") or ""
    if not url:
        return {"configured": False, "healthy": True, "reason": None,
                "pending": 0, "error": "", "url": ""}

    pending = info.get("pending_update_count", 0) or 0
    error = info.get("last_error_message", "") or ""
    error_at = info.get("last_error_date")

    recent_error = False
    if error and error_at:
        try:
            age_min = (datetime.now(pytz.UTC)
                       - datetime.fromtimestamp(error_at, pytz.UTC)).total_seconds() / 60
            recent_error = 0 <= age_min <= WEBHOOK_ERROR_WINDOW_MIN
        except (ValueError, OSError, TypeError):
            recent_error = False

    reason = None
    if recent_error:
        reason = "error"
    elif pending >= WEBHOOK_PENDING_ALERT:
        # No recent error but a backlog: updates are arriving and not clearing.
        reason = "backlog"

    return {"configured": True, "healthy": reason is None, "reason": reason,
            "pending": pending, "error": error, "url": url}


def warn_owner_if_webhook_broken(bot_state: dict) -> bool:
    """Tell the owner when the webhook is registered but not delivering.

    Throttled via `bot_state`, which the CALLER persists — returns True when
    something changed and a save is worthwhile. Never raises: a monitoring
    check must not be able to break the thing it monitors.
    """
    if not (TG_BOT_TOKEN and TG_CHAT_ID):
        return False
    try:
        health = webhook_health()
        if auth_failed():
            # The token is dead: webhook_status() returned {} because of a 401,
            # not because no webhook is set — and any warning we sent would be
            # rejected too. gold_monitor turns this into a failed run instead.
            return False
        if health["healthy"]:
            # Recovered: clear the stamp so the next outage warns immediately.
            return bool(bot_state.pop("webhook_warned_at", None))

        last = bot_state.get("webhook_warned_at")
        if last:
            try:
                age_h = (datetime.now(pytz.UTC)
                         - datetime.fromisoformat(last)).total_seconds() / 3600
                if 0 <= age_h < WEBHOOK_WARN_INTERVAL_H:
                    return False
            except (ValueError, TypeError):
                pass  # unparseable stamp — treat as never warned

        lang = storage.get_user_lang(TG_CHAT_ID)
        key = ("webhook.broken_error" if health["reason"] == "error"
               else "webhook.broken_backlog")
        send_message(
            i18n.t(key, lang,
                   error=html_module.escape(health["error"] or "—"),
                   pending=health["pending"]),
            TG_CHAT_ID,
        )
        print(f"[bot] WEBHOOK UNHEALTHY ({health['reason']}): "
              f"{health['error']!r} pending={health['pending']}")
        bot_state["webhook_warned_at"] = datetime.now(pytz.UTC).isoformat()
        return True
    except Exception as e:
        print(f"[bot] webhook health check failed: {e}")
        return False


# ── The bot's other inputs ──────────────────────────────────────
# Same contract as the webhook check: throttled through `bot_state`, which the
# caller persists (True = save it), and never raising.

FEED_STUCK_WARN_INTERVAL_H = 12
CALENDAR_WARN_INTERVAL_H = 7 * 24
# The 1-week to 6-month ranges are recalibrated nightly; two missed nights
# is a broken fetch, not a slow one. /predict drops them at MAX_AGE_DAYS.
LONG_RANGE_WARN_AFTER_H = 48
LONG_RANGE_WARN_INTERVAL_H = 24
# The cron-job.org token: one heads-up at each of these, then daily once gone.
TOKEN_WARN_DAYS = (14, 3)
TOKEN_EXPIRED_WARN_INTERVAL_H = 24


def _warned_within(stamp, now: datetime, hours: float) -> bool:
    """True if `stamp` is less than `hours` old. An unreadable stamp counts as
    never warned — muting a warning forever is the worse failure."""
    if not stamp:
        return False
    try:
        age_h = (now - datetime.fromisoformat(stamp)).total_seconds() / 3600
    except (ValueError, TypeError):
        return False
    return 0 <= age_h < hours


def warn_owner_if_feed_stuck(bot_state: dict, history: list, usd_oz, now: datetime) -> bool:
    """Tell the owner when spot has not moved through hours of trading."""
    if not (TG_BOT_TOKEN and TG_CHAT_ID) or usd_oz is None:
        return False
    try:
        hours = goldapi.hours_frozen(history, usd_oz, now)
        if hours < goldapi.STUCK_AFTER_OPEN_HOURS:
            # Moving again: re-arm, so the next freeze is reported at once.
            return bool(bot_state.pop("feed_stuck_warned_at", None))
        if _warned_within(bot_state.get("feed_stuck_warned_at"), now,
                          FEED_STUCK_WARN_INTERVAL_H):
            return False
        lang = storage.get_user_lang(TG_CHAT_ID)
        send_message(i18n.t("monitor.feed_stuck", lang, hours=int(hours),
                            price=fmt_usd(usd_oz)), TG_CHAT_ID)
        print(f"[bot] SPOT FROZEN at {usd_oz} for {hours:.1f} trading hours")
        bot_state["feed_stuck_warned_at"] = now.isoformat()
        return True
    except Exception as e:
        print(f"[bot] feed check failed: {e}")
        return False


def stale_calendar_text(status: dict, lang: str) -> str:
    """The owner's "calendar needs updating" line, naming what runs out."""
    short = status.get("short") or list(events.EVENT_TYPES)
    names = ", ".join(i18n.t(events.EVENT_TYPES[t]["key"], lang)
                      for t in short if t in events.EVENT_TYPES)
    return i18n.t("events.stale", lang, types=names,
                  days=status.get("days_left", 0))


def warn_owner_if_calendar_stale(bot_state: dict, now: datetime) -> bool:
    """Tell the owner, once a week, when a release type is about to run out.

    /events already said so, but only to an owner who happened to run it — and
    nothing else would notice until CPI or PCE quietly stopped appearing.
    """
    if not (TG_BOT_TOKEN and TG_CHAT_ID):
        return False
    try:
        status = events.calendar_status(now)
        if not status["stale"]:
            return bool(bot_state.pop("calendar_warned_at", None))
        if _warned_within(bot_state.get("calendar_warned_at"), now,
                          CALENDAR_WARN_INTERVAL_H):
            return False
        lang = storage.get_user_lang(TG_CHAT_ID)
        send_message(stale_calendar_text(status, lang), TG_CHAT_ID)
        bot_state["calendar_warned_at"] = now.isoformat()
        return True
    except Exception as e:
        print(f"[bot] calendar check failed: {e}")
        return False


def warn_owner_if_long_range_stale(bot_state: dict, model_data: dict, now: datetime) -> bool:
    """Tell the owner, once a day, when the long-range calibration is stale.

    Without this the ranges would just vanish from /predict a week after the
    Yahoo fetch broke. "Never calibrated" counts only once a fetch has been
    tried and failed, so a fresh install is not warned before its first night.
    """
    if not (TG_BOT_TOKEN and TG_CHAT_ID):
        return False
    try:
        cal = model_data.get("long_range")
        age = longrange.age_hours(cal, now)
        stale = (age >= LONG_RANGE_WARN_AFTER_H if age is not None
                 else bool(model_data.get("long_range_tried")))
        if not stale:
            return bool(bot_state.pop("long_range_warned_at", None))
        if _warned_within(bot_state.get("long_range_warned_at"), now,
                          LONG_RANGE_WARN_INTERVAL_H):
            return False
        lang = storage.get_user_lang(TG_CHAT_ID)
        when = (_stamp((cal or {}).get("computed")) if age is not None
                else None) or i18n.t("status.never", lang)
        send_message(i18n.t("monitor.long_range_stale", lang, when=when,
                            days=longrange.MAX_AGE_DAYS), TG_CHAT_ID)
        bot_state["long_range_warned_at"] = now.isoformat()
        return True
    except Exception as e:
        print(f"[bot] long-range check failed: {e}")
        return False


def token_days_left(expires, now: datetime) -> int | None:
    """Days from today (Bangkok) to `expires` (YYYY-MM-DD), or None if unset/bad."""
    try:
        day = date.fromisoformat(str(expires).strip())
    except (TypeError, ValueError):
        return None
    return (day - now.astimezone(BANGKOK_TZ).date()).days


def warn_owner_if_token_expiring(bot_state: dict, expires, now: datetime) -> bool:
    """Warn the owner before the cron-job.org token runs out.

    When it expires the five-minute runs stop and only GitHub's own schedule
    is left, hours apart. The run-gap watchdog lives inside those runs, so it
    can only report the gap late. The expiry date comes from the repo
    variable DISPATCH_TOKEN_EXPIRES. It is also kept in bot_state, so /status
    (which runs on Vercel, without that variable) can show it, and a new date
    re-arms the warnings.
    """
    expires = str(expires or "").strip() or None
    changed = False
    if bot_state.get("dispatch_token_expires") != expires:
        if expires:
            bot_state["dispatch_token_expires"] = expires
        else:
            bot_state.pop("dispatch_token_expires", None)
        bot_state.pop("token_warned", None)
        changed = True
    if not (TG_BOT_TOKEN and TG_CHAT_ID) or not expires:
        return changed
    try:
        days = token_days_left(expires, now)
        if days is None:
            print(f"[bot] DISPATCH_TOKEN_EXPIRES is not a YYYY-MM-DD date: {expires!r}")
            return changed
        if days > TOKEN_WARN_DAYS[0]:
            return changed
        warned = bot_state.get("token_warned") or {}
        if days <= 0:
            if _warned_within(warned.get("at"), now, TOKEN_EXPIRED_WARN_INTERVAL_H):
                return changed
            stage, key = 0, "monitor.token_expired"
        else:
            stage = next(d for d in sorted(TOKEN_WARN_DAYS) if days <= d)
            if warned.get("stage") is not None and warned["stage"] <= stage:
                return changed
            key = "monitor.token_expiring"
        lang = storage.get_user_lang(TG_CHAT_ID)
        send_message(i18n.t(key, lang, days=days, date=expires), TG_CHAT_ID)
        bot_state["token_warned"] = {"stage": stage, "at": now.isoformat()}
        return True
    except Exception as e:
        print(f"[bot] token check failed: {e}")
        return changed


# ── User-supplied numbers ───────────────────────────────────────

def parse_amount(raw) -> float | None:
    """Parse a number typed by a user. None if it is not a FINITE number.

    float() accepts "nan", "inf" and "1e400", and every range check that
    follows then passes them through: `nan <= 0` and `nan > 10` are BOTH
    False. The consequences are silent and permanent —

      * /setthreshold nan  -> `d >= threshold` is never true again, so drop
        and rise alerts stop firing with no error anywhere;
      * /alert above nan   -> an alert that can never trigger, holding one of
        the user's five slots for good;
      * /bought inf        -> every portfolio figure becomes inf or nan;

    and all three persist to the Gist as `NaN` / `Infinity`, which json.dumps
    emits happily but is not valid JSON for anything else that reads the file.

    Thousands separators are stripped so "5,000" works everywhere (/alert
    already allowed it).
    """
    try:
        val = float(str(raw).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


# ── Command Handlers ────────────────────────────────────────────
#
# Every handler takes the caller's language as its last argument. dispatch_update
# resolves it ONCE per update and threads it through, so a command costs no extra
# Gist read no matter how many strings it renders.

def cmd_price(chat_id: str, lang: str):
    thb_gram, usd_oz, thb_rate = goldapi.get_gold_price()
    if thb_gram is None:
        send_message(i18n.t("err.price_fetch", lang), chat_id)
        return

    history = storage.get_price_history()
    trend = predictor.get_trend_summary(history) if history else {}
    gb = gold_breakdown(thb_gram)

    lines = [
        i18n.t("price.header", lang),
        "━━━━━━━━━━━━━━━",
        i18n.t("price.pure", lang),
        i18n.t("price.baht_weight", lang, value=fmt(gb["baht_9999"])),
        i18n.t("price.per_gram", lang, value=fmt(gb["gram_9999"])),
        i18n.t("price.jewelry", lang),
        i18n.t("price.baht_weight", lang, value=fmt(gb["baht_9650"])),
        i18n.t("price.per_gram", lang, value=fmt(gb["gram_9650"])),
    ]
    # What Thai shops actually quote, next to the computed figures above.
    gta_line = gta.format_line(gta.fetch_latest(), lang)
    if gta_line:
        lines.append(gta_line)
    lines += [
        "━━━━━━━━━━━━━━━",
        i18n.t("price.spot", lang, value=fmt_usd(usd_oz)),
        i18n.t("price.rate", lang, value=thb_rate),
    ]

    if trend.get("change_1h") is not None:
        lines.append(i18n.t("price.changes_header", lang))
        for key, label in [("change_1h", "1h"), ("change_4h", "4h"),
                           ("change_24h", "24h"), ("change_7d", "7d")]:
            if key in trend:
                arrow = change_arrow(trend[key])
                lines.append(f"  {arrow} {label}: {trend[key]:+.3f}%")

    if len(history) >= 14:
        ta = predictor.analyze(history)
        if ta.get("overall_signal"):
            lines.append(i18n.t("price.signal", lang, signal=ta["overall_signal"]))
        if ta.get("rsi"):
            lines.append(i18n.t("price.rsi", lang, value=ta["rsi"]))

    send_message("\n".join(lines), chat_id)


def cmd_predict(chat_id: str, lang: str):
    history = storage.get_price_history()
    if len(history) < 15:
        send_message(i18n.t("predict.need_data", lang, n=len(history)), chat_id)
        return

    model_data = storage.load_model_data()
    # Score any matured predictions first so the hit-rate shown is current.
    resolved = predictor.resolve_predictions(model_data, history)
    resolved = rangecast.resolve(model_data, history) or resolved
    resolved = longrange.resolve_weeks(model_data, history) or resolved
    if resolved:
        storage.save_model_data(model_data)
    prediction = predictor.predict(history, model_data, lang)
    prediction["hit_rates"] = predictor.prediction_hit_rates(model_data)
    prediction["range_text"] = rangecast.format_block(
        rangecast.forecast(history, trend=rangecast.BOT_TREND), rangecast.track(model_data), lang)
    # 1/3/6 months, from the nightly calibration on daily closes.
    prediction["long_range_text"] = longrange.format_block(
        model_data.get("long_range"), history, lang,
        week_record=longrange.week_track(model_data))
    # Headlines to read beside the ranges. They are never an input to them.
    prediction["news_text"] = news.format_block(news.fetch_headlines(), lang)
    is_owner = bool(TG_CHAT_ID) and str(chat_id) == str(TG_CHAT_ID)
    msg = predictor.format_prediction_message(prediction, lang, show_ml=is_owner)
    send_message(msg, chat_id)


# ── /chart — price chart via QuickChart (no matplotlib dependency) ──

QUICKCHART_CREATE_URL = "https://quickchart.io/chart/create"
CHART_MAX_POINTS = 96  # downsample target so the config stays small


def _downsample(items: list, max_points: int) -> list:
    """Evenly thin a list to at most max_points, always keeping the last item."""
    if len(items) <= max_points:
        return items
    step = len(items) / max_points
    sampled = [items[int(i * step)] for i in range(max_points)]
    if sampled[-1] is not items[-1]:
        sampled[-1] = items[-1]
    return sampled


def chart_points(history: list, days: int) -> list:
    """The priced points backing both the chart and its caption.

    Single source of truth on purpose: the caption used to slice the raw
    history and filter afterwards, while the config filtered and then sliced,
    so any entry missing "thb_gram" made the two disagree about the window —
    and could leave the caption with an empty list to index.
    """
    return predictor.priced_points(history)[-days * 24:]


def build_chart_config(history: list, days: int) -> dict | None:
    """Build a Chart.js config for the last `days` of price history."""
    points = chart_points(history, days)
    if len(points) < 2:
        return None
    points = _downsample(points, CHART_MAX_POINTS)
    labels = [p["ts"][5:16].replace("T", " ") for p in points]  # "MM-DD HH:MM"
    prices = [p["thb_gram"] for p in points]
    return {
        "type": "line",
        "data": {
            "labels": labels,
            "datasets": [{
                "label": "THB/gram (99.99%)",
                "data": prices,
                "borderColor": "#d4a017",
                "backgroundColor": "rgba(212,160,23,0.15)",
                "fill": True,
                "pointRadius": 0,
                "borderWidth": 2,
                "tension": 0.2,
            }],
        },
        "options": {
            "title": {"display": True, "text": f"Gold Price — last {days}d"},
            "legend": {"display": False},
            "scales": {
                "xAxes": [{"ticks": {"maxTicksLimit": 8, "fontSize": 9}}],
                "yAxes": [{"ticks": {"maxTicksLimit": 8}}],
            },
        },
    }


def _quickchart_short_url(config: dict) -> str | None:
    """Create a short chart URL via QuickChart's create endpoint."""
    try:
        r = requests.post(
            QUICKCHART_CREATE_URL,
            json={"chart": config, "width": 800, "height": 420,
                  "backgroundColor": "white"},
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        if data.get("success") and data.get("url"):
            return data["url"]
    except Exception as e:
        print(f"[bot] quickchart error: {e}")
    return None


def cmd_chart(chat_id: str, args: str, lang: str):
    try:
        days = int(args.strip()) if args.strip() else 7
    except ValueError:
        days = 7
    days = max(1, min(days, 30))

    history = storage.get_price_history()
    config = build_chart_config(history, days)
    if config is None:
        send_message(i18n.t("chart.no_data", lang), chat_id)
        return

    url = _quickchart_short_url(config)
    if url is None:
        send_message(i18n.t("chart.unavailable", lang), chat_id)
        return

    points = chart_points(history, days)
    prices = [p["thb_gram"] for p in points]
    change = ((prices[-1] - prices[0]) / prices[0]) * 100 if prices[0] else 0
    caption = i18n.t(
        "chart.caption", lang,
        days=days, now=fmt(prices[-1]), usd=usd_oz_suffix(points[-1].get("usd_oz")),
        arrow=change_arrow(change),
        change=change, high=fmt(max(prices)), low=fmt(min(prices)),
    )
    resp = send_photo(url, caption, chat_id)
    if not resp or not resp.get("ok"):
        # Fallback: at least give the user the link.
        send_message(f"{caption}\n🔗 {url}", chat_id)


def cmd_macro(chat_id: str, lang: str):
    """Macro context (DXY / US10Y / VIX) plus the current market regime.

    The regime half needs no network at all — it is computed from the price
    history we already store — so it is still shown when the macro fetch fails.
    """
    macro = signals.fetch_macro()
    block = signals.format_macro_block(macro, lang) if macro else ""

    history = storage.get_price_history()
    vol = regime.vol_regime(history)
    div_key = regime.divergence(
        predictor.get_trend_summary(history).get("change_24h") if len(history) >= 2 else None,
        macro,
    )

    lines = []
    if block:
        lines += [block, "━━━━━━━━━━━━━━━"]

    lines.append(i18n.t("regime.header", lang))
    if not vol.get("available"):
        lines.append(i18n.t("regime.unavailable", lang,
                            have=vol.get("have", 0), need=vol.get("need", 0)))
    elif vol["level"] == "extreme":
        lines.append(i18n.t("regime.vol_extreme", lang,
                            ratio=regime.display_ratio(vol["ratio"])))
    elif vol["level"] == "elevated":
        lines.append(i18n.t("regime.vol_elevated", lang,
                            ratio=regime.display_ratio(vol["ratio"])))
    elif vol["level"] == "calm":
        lines.append(i18n.t("regime.calm", lang,
                            ratio=regime.display_ratio(vol["ratio"])))
    else:
        lines.append(i18n.t("regime.normal", lang,
                            ratio=regime.display_ratio(vol["ratio"])))

    if vol.get("shock"):
        lines.append(i18n.t("regime.shock", lang,
                            sigma=regime.display_sigma(vol["sigma"]),
                            move=vol["last_move"]))
    if div_key:
        lines.append(i18n.t(div_key, lang))

    if not block and not vol.get("available"):
        send_message(i18n.t("macro.unavailable", lang), chat_id)
        return

    lines += ["━━━━━━━━━━━━━━━", i18n.t("macro.footer", lang)]
    send_message("\n".join(lines), chat_id)


# ── /events — scheduled high-impact releases ────────────────────

def format_countdown(hours: float, lang: str) -> str:
    """"3d 4h" / "4h 20m" — coarse on purpose, these are not to-the-second."""
    total_min = max(0, int(hours * 60))
    if total_min >= 24 * 60:
        return i18n.t("events.countdown_d", lang,
                      d=total_min // (24 * 60), h=(total_min % (24 * 60)) // 60)
    return i18n.t("events.countdown_h", lang, h=total_min // 60, m=total_min % 60)


def format_event_line(event, now, lang: str) -> str:
    return i18n.t(
        "events.line", lang,
        emoji=event.emoji,
        name=i18n.t(event.label_key, lang),
        est=i18n.t("events.estimated", lang) if event.estimated else "",
        when=event.when(BANGKOK_TZ).strftime("%a %d %b, %H:%M"),
        countdown=format_countdown(event.hours_until(now), lang),
    )


def cmd_events(chat_id: str, lang: str):
    now = datetime.now(pytz.UTC)
    upcoming = events.upcoming(now, limit=6)
    if not upcoming:
        send_message(i18n.t("events.none", lang), chat_id)
        return

    lines = [i18n.t("events.header", lang), "━━━━━━━━━━━━━━━"]
    lines += [format_event_line(e, now, lang) for e in upcoming]
    lines += ["━━━━━━━━━━━━━━━", i18n.t("events.footer", lang)]

    # Only the owner can act on a stale calendar, so only the owner is told.
    status = events.calendar_status(now)
    if status["stale"] and TG_CHAT_ID and chat_id == TG_CHAT_ID:
        lines.append("")
        lines.append(stale_calendar_text(status, lang))

    send_message("\n".join(lines), chat_id)


def cmd_news(chat_id: str, lang: str):
    """Recent gold-related headlines. Context only — nothing is interpreted."""
    headlines = news.fetch_headlines()
    if not headlines:
        # An empty list means either "source down" or "genuinely nothing", and
        # the fetch layer logs which. Tell the user the recoverable one.
        send_message(i18n.t("news.unavailable", lang), chat_id)
        return
    send_message(news.format_block(headlines, lang).lstrip("\n"), chat_id)


def cmd_bought(chat_id: str, args: str, lang: str):
    amount = parse_amount(args)
    if amount is None:
        send_message(i18n.t("bought.usage", lang), chat_id)
        return

    if amount <= 0:
        send_message(i18n.t("err.amount_positive", lang), chat_id)
        return

    thb_gram, _, _ = goldapi.get_gold_price()
    if thb_gram is None:
        send_message(i18n.t("err.price_fetch_retry", lang), chat_id)
        return

    entry = storage.log_buy(amount, thb_gram)
    send_message(
        i18n.t("bought.ok", lang, amount=fmt(amount), price=fmt(thb_gram),
               grams=entry["grams"],
               when=datetime.now(BANGKOK_TZ).strftime("%d %b %Y %H:%M")),
        chat_id,
    )


def cmd_sold(chat_id: str, args: str, lang: str):
    amount = parse_amount(args)
    if amount is None:
        send_message(i18n.t("sold.usage", lang), chat_id)
        return

    if amount <= 0:
        send_message(i18n.t("err.amount_positive", lang), chat_id)
        return

    thb_gram, _, _ = goldapi.get_gold_price()
    if thb_gram is None:
        send_message(i18n.t("err.price_fetch_retry", lang), chat_id)
        return

    entry = storage.log_sell(amount, thb_gram)
    if entry is None:
        send_message(i18n.t("sold.not_enough", lang), chat_id)
        return

    send_message(
        i18n.t("sold.ok", lang, amount=fmt(amount), price=fmt(thb_gram),
               grams=entry["grams"],
               when=datetime.now(BANGKOK_TZ).strftime("%d %b %Y %H:%M")),
        chat_id,
    )


def cmd_edit(chat_id: str, args: str, lang: str):
    parts = args.strip().split()
    if len(parts) != 2:
        send_message(i18n.t("edit.usage", lang), chat_id)
        return

    new_amount = parse_amount(parts[1])
    try:
        index = int(parts[0])
    except ValueError:
        index = None
    if index is None or new_amount is None:
        send_message(i18n.t("edit.numbers", lang), chat_id)
        return

    if new_amount <= 0:
        send_message(i18n.t("err.amount_positive", lang), chat_id)
        return

    try:
        entry = storage.edit_entry(index, new_amount)
    except storage.InsufficientGold:
        send_message(i18n.t("entry.would_oversell", lang), chat_id)
        return
    if entry is None:
        send_message(i18n.t("edit.not_found", lang, index=index), chat_id)
        return

    type_label = i18n.t("entry.buy" if entry["type"] == "buy" else "entry.sell", lang)
    send_message(
        i18n.t("edit.ok", lang, index=index, type=type_label,
               amount=fmt(new_amount), price=fmt(entry["price_per_gram"]),
               grams=entry["grams"]),
        chat_id,
    )


def cmd_delete(chat_id: str, args: str, lang: str):
    try:
        index = int(args.strip())
    except (ValueError, AttributeError):
        send_message(i18n.t("delete.usage", lang), chat_id)
        return

    try:
        entry = storage.delete_entry(index)
    except storage.InsufficientGold:
        send_message(i18n.t("entry.would_oversell", lang), chat_id)
        return
    if entry is None:
        send_message(i18n.t("delete.not_found", lang, index=index), chat_id)
        return

    type_label = i18n.t("entry.buy" if entry["type"] == "buy" else "entry.sell", lang)
    send_message(
        i18n.t("delete.ok", lang, index=index, type=type_label,
               amount=fmt(entry["amount_thb"]), price=fmt(entry["price_per_gram"])),
        chat_id,
    )


def cmd_portfolio(chat_id: str, lang: str):
    thb_gram, usd_oz, _ = goldapi.get_gold_price()
    if thb_gram is None:
        send_message(i18n.t("err.price_fetch_short", lang), chat_id)
        return

    pnl = storage.get_portfolio_pnl(thb_gram)
    skipped = pnl.get("skipped_rows", [])
    # A ledger holding ONLY unreadable rows is not empty — saying so would hide
    # exactly the entries the owner needs to fix.
    if pnl["num_buys"] == 0 and pnl["num_sells"] == 0 and not skipped:
        send_message(i18n.t("portfolio.empty", lang), chat_id)
        return

    profit_emoji = "🟢" if pnl["pnl_thb"] >= 0 else "🔴"
    lines = [
        i18n.t("portfolio.header", lang),
        "━━━━━━━━━━━━━━━",
        i18n.t("portfolio.counts", lang, buys=pnl["num_buys"], sells=pnl["num_sells"]),
        i18n.t("portfolio.invested", lang, value=fmt(pnl["total_invested"])),
        i18n.t("portfolio.holdings", lang, grams=pnl["total_grams"]),
        i18n.t("portfolio.avg_cost", lang, value=fmt(pnl["avg_cost"])),
        i18n.t("portfolio.current_price", lang, value=fmt(pnl["current_price"]),
               usd=usd_oz_suffix(usd_oz)),
        "━━━━━━━━━━━━━━━",
        i18n.t("portfolio.current_value", lang, value=fmt(pnl["current_value"])),
    ]

    if pnl["realized_pnl"] != 0:
        lines.append(i18n.t(
            "portfolio.realized", lang,
            emoji="🟢" if pnl["realized_pnl"] >= 0 else "🔴",
            value=fmt(pnl["realized_pnl"])))
    if pnl.get("unrealized_pnl") is not None and pnl["total_grams"] > 0:
        lines.append(i18n.t(
            "portfolio.unrealized", lang,
            emoji="🟢" if pnl["unrealized_pnl"] >= 0 else "🔴",
            value=fmt(pnl["unrealized_pnl"])))

    lines.append(i18n.t("portfolio.total", lang, emoji=profit_emoji,
                        value=fmt(pnl["pnl_thb"]), pct=pnl["pnl_pct"]))

    if skipped:
        lines.append(i18n.t("portfolio.skipped_rows", lang,
                            rows=", ".join(f"#{n}" for n in skipped)))

    if pnl["entries"]:
        # Number each row by its REAL position in the ledger, because /edit and
        # /delete take that number. num_buys + num_sells only matched it while
        # every row was counted as one or the other — unreadable ones included.
        # Once those are left out of the counts, every number after one shifts,
        # and /delete removes the wrong entry.
        total_entries = pnl.get("total_entries", len(pnl["entries"]))
        start_idx = max(1, total_entries - len(pnl["entries"]) + 1)
        lines.append(i18n.t("portfolio.recent", lang))
        for i, e in enumerate(pnl["entries"]):
            lines.append(_ledger_line(e, start_idx + i, lang))

    send_message("\n".join(lines), chat_id)


def _ledger_line(e, idx: int, lang: str) -> str:
    """One /portfolio ledger row. Never raises — this is where an unreadable row
    has to be SHOWN, with the number that fixes it, not crash the command."""
    if not storage.entry_is_usable(e):
        return f"  ⚠️ #{idx} " + i18n.t("portfolio.unreadable_entry", lang)
    is_buy = e.get("type", "buy") == "buy"
    icon = "🟢" if is_buy else "🔴"
    label = i18n.t("entry.buy" if is_buy else "entry.sell", lang)
    ts = str(e.get("ts") or "")[:10]
    price = e.get("price_per_gram")
    at = f"{fmt(price)}/g" if storage._finite_number(price) else "?"
    return f"  {icon} #{idx} {label} {ts}: {fmt(e['amount_thb'])} @ {at}"


def cmd_history(chat_id: str, args: str, lang: str):
    try:
        days = int(args.strip()) if args.strip() else 7
    except ValueError:
        days = 7
    # Clamp BOTH ends: `dates[-0:]` is the whole list and `dates[-(-3):]` skips
    # from the front, so 0 and negatives used to dump far more than requested.
    days = max(1, min(days, 30))

    history = storage.get_price_history()
    if len(history) < 2:
        send_message(i18n.t("err.not_enough_data", lang), chat_id)
        return

    daily = {}
    for h in predictor.priced_points(history):
        if not h.get("ts"):
            continue
        date = h["ts"][:10]
        if date not in daily:
            daily[date] = {"prices": [], "usd": []}
        daily[date]["prices"].append(h["thb_gram"])
        daily[date]["usd"].append(h.get("usd_oz", 0))

    if not daily:
        send_message(i18n.t("err.not_enough_data", lang), chat_id)
        return

    dates = sorted(daily.keys())[-days:]
    lines = [i18n.t("history.header", lang, days=len(dates)), "━━━━━━━━━━━━━━━"]

    for date in dates:
        p = daily[date]["prices"]
        high, low, close, opn = max(p), min(p), p[-1], p[0]
        change = ((close - opn) / opn) * 100
        arrow = change_arrow(change)
        # usd_oz is 0 for pre-v2 entries that predate the field — the suffix
        # falls away rather than printing "$0/oz".
        lines.append(
            f"{arrow} {date}: {fmt(close)}{usd_oz_suffix(daily[date]['usd'][-1])} "
            f"(H:{fmt(high)} L:{fmt(low)} {change:+.2f}%)"
        )

    send_message("\n".join(lines), chat_id)


def cmd_setthreshold(chat_id: str, args: str, lang: str):
    val = parse_amount(args)
    if val is None:
        send_message(i18n.t("threshold.usage_drop", lang), chat_id)
        return

    if val <= 0 or val > 10:
        send_message(i18n.t("threshold.range", lang), chat_id)
        return

    storage.set_bot_setting("drop_threshold", val)
    # The monitor fires 5 equally spaced levels at 1x–5x this value, so quote
    # the real ladder rather than a "1.5x strong alert" tier that never fires.
    send_message(
        i18n.t("threshold.drop_ok", lang, val=val, l1=val, l2=val * 2,
               l3=val * 3, l4=val * 4, l5=val * 5),
        chat_id,
    )


def cmd_setrisethreshold(chat_id: str, args: str, lang: str):
    val = parse_amount(args)
    if val is None:
        send_message(i18n.t("threshold.usage_rise", lang), chat_id)
        return

    if val <= 0 or val > 10:
        send_message(i18n.t("threshold.range", lang), chat_id)
        return

    storage.set_bot_setting("rise_threshold", val)
    send_message(
        i18n.t("threshold.rise_ok", lang, val=val, l1=val, l2=val * 2,
               l3=val * 3, l4=val * 4, l5=val * 5),
        chat_id,
    )


# ── Price-level alerts ──────────────────────────────────────────

def cmd_alert(chat_id: str, args: str, lang: str):
    """/alert above 3500 | /alert below 3200 — one-shot alert on USD/oz spot."""
    parts = args.strip().lower().split()
    if len(parts) != 2 or parts[0] not in ("above", "below"):
        send_message(i18n.t("alert.usage", lang), chat_id)
        return
    price = parse_amount(parts[1])
    if price is None:
        send_message(i18n.t("alert.usage", lang), chat_id)
        return
    if price <= 0:
        send_message(i18n.t("alert.price_positive", lang), chat_id)
        return

    # Sanity check against the current spot so "above" alerts below market
    # (which would fire instantly) are rejected with a helpful message.
    _, usd_oz, _ = goldapi.get_gold_price()
    if usd_oz is not None:
        if parts[0] == "above" and price <= usd_oz:
            send_message(i18n.t("alert.must_be_above", lang, price=fmt_usd(usd_oz)), chat_id)
            return
        if parts[0] == "below" and price >= usd_oz:
            send_message(i18n.t("alert.must_be_below", lang, price=fmt_usd(usd_oz)), chat_id)
            return

    if not storage.add_level_alert(chat_id, parts[0], price):
        send_message(i18n.t("alert.limit", lang, max=storage.MAX_ALERTS_PER_USER), chat_id)
        return

    key = "alert.ok_above" if parts[0] == "above" else "alert.ok_below"
    text = i18n.t(key, lang, price=fmt_usd(price))
    # For scale: which range the target sits in. Never costs the reply.
    if usd_oz is not None:
        try:
            context = longrange.alert_context(
                storage.load_model_data().get("long_range"), usd_oz, price, parts[0], lang)
        except Exception as e:
            print(f"[bot] alert context failed: {e}")
            context = ""
        if context:
            text += "\n" + context
    send_message(text, chat_id)


def cmd_alerts(chat_id: str, lang: str):
    alerts = storage.get_user_alerts(chat_id)
    if not alerts:
        send_message(i18n.t("alerts.empty", lang), chat_id)
        return
    lines = [i18n.t("alerts.header", lang), "━━━━━━━━━━━━━━━"]
    for i, a in enumerate(alerts, 1):
        arrow = "⬆️" if a["dir"] == "above" else "⬇️"
        lines.append(f"  #{i} {arrow} {a['dir']} "
                     f"{fmt_target(a['price'], storage.alert_unit(a))}")
    lines.append("━━━━━━━━━━━━━━━")
    lines.append(i18n.t("alerts.delete_hint", lang))
    send_message("\n".join(lines), chat_id)


def cmd_delalert(chat_id: str, args: str, lang: str):
    try:
        index = int(args.strip())
    except (ValueError, AttributeError):
        send_message(i18n.t("delalert.usage", lang), chat_id)
        return
    removed = storage.remove_level_alert(chat_id, index)
    if removed is None:
        send_message(i18n.t("delalert.not_found", lang, index=index), chat_id)
        return
    send_message(i18n.t("delalert.ok", lang, dir=removed["dir"],
                        price=fmt_target(removed["price"],
                                         storage.alert_unit(removed))), chat_id)


# ── Long / Short plans and tracked trades (tradeplan.py) ───────

def _side_label(side: str, lang: str) -> str:
    return i18n.t(f"trade.{side}", lang)


def trade_levels_text(trade: dict, lang: str) -> str:
    """Entry, stop and target(s) of a plan or a trade, with $ distances."""
    lines = [i18n.t("trade.entry", lang, price=fmt_usd(trade["entry"]))]
    for key in ("tp1", "tp2", "sl"):
        if trade.get(key):
            # A lone target is just "TP".
            label = "TP" if key == "tp1" and not trade.get("tp2") else key.upper()
            gain = tradeplan.profit(trade, trade[key])
            lines.append(f"  {'🛑' if key == 'sl' else '🎯'} {label}: "
                         f"<b>{fmt_usd(trade[key])}</b> "
                         f"({'+' if gain >= 0 else '−'}{fmt_usd(abs(gain))})")
    return "\n".join(lines)


def _signed_usd(value: float) -> str:
    return f"{'+' if value >= 0 else '−'}{fmt_usd(abs(value))}"


def signal_record_text(book: dict | None, lang: str) -> str:
    rec = tradeplan.record(book)
    if not rec:
        return i18n.t("signal.live_none", lang)
    return i18n.t("signal.live", lang, won=rec["won"], n=rec["n"],
                  r=f"{rec['total_r']:+.1f}")


def cmd_signal(chat_id: str, lang: str):
    """/signal: entry, stop and targets for both sides.

    Everyone gets both sides. Which side the experimental signal is on goes to
    the owner only, like the ML outlook in /predict: it has no proven edge.
    """
    history = storage.get_price_history()
    _, usd_oz, _ = goldapi.get_gold_price()
    both = tradeplan.plan(history, usd_oz)
    if not both:
        send_message(i18n.t("signal.need_data", lang), chat_id)
        return
    now = datetime.now(BANGKOK_TZ)
    lines = [i18n.t("signal.header", lang, price=fmt_usd(both["price"]))]
    if not goldapi.market_should_be_open(now):
        lines.append(i18n.t("signal.closed", lang))
    if TG_CHAT_ID and str(chat_id) == str(TG_CHAT_ID):
        side = tradeplan.signal_side(predictor.analyze(history).get("overall_signal"))
        lines.append(i18n.t("signal.side", lang, side=_side_label(side, lang)) if side
                     else i18n.t("signal.no_side", lang))
        lines.append(i18n.t("signal.caveat", lang, ratio=f"{tradeplan.TP_R[0]:g}",
                            **tradeplan.BACKTEST["signal"]))
        lines.append(signal_record_text(
            storage.load_trades().get(tradeplan.SIGNAL_KEY), lang))
    for side in tradeplan.SIDES:
        lines += ["━━━━━━━━━━━━━━━", f"<b>{_side_label(side, lang)}</b>",
                  trade_levels_text(both[side], lang)]
    rates = tradeplan.BACKTEST["rates"]
    lines += ["━━━━━━━━━━━━━━━",
              i18n.t("signal.lot", lang, risk=fmt_usd(both["long"]["risk"])),
              i18n.t("signal.rates", lang,
                     long1=rates["long"]["tp1"][0], long2=rates["long"]["tp2"][0],
                     short1=rates["short"]["tp1"][0], short2=rates["short"]["tp2"][0])]
    for event in events.upcoming(now, within_hours=events.LOOKAHEAD_HOURS, limit=2):
        lines.append("⚠️ " + format_event_line(event, now, lang).strip())
    lines.append(i18n.t("signal.footer", lang))
    send_message("\n".join(lines), chat_id)


def _parse_trade_args(args: str) -> list | None:
    """The numbers in "4010", "4010 3980 4070" or "4010 sl 3980 tp 4070".

    [] for none, None if anything else was typed.
    """
    values = [parse_amount(p) for p in re.split(r"\s+", args.strip().lower())
              if p and p not in ("sl", "tp", "@")]
    if any(v is None or v <= 0 for v in values) or len(values) not in (0, 1, 3):
        return None
    return values


def _open_trade(chat_id: str, args: str, lang: str, side: str):
    """/long and /short [entry [SL TP]]: follow a trade and report its levels."""
    values = _parse_trade_args(args)
    if values is None:
        send_message(i18n.t("trade.usage", lang), chat_id)
        return
    _, usd_oz, _ = goldapi.get_gold_price()
    if usd_oz is None:
        send_message(i18n.t("err.price_fetch", lang), chat_id)
        return
    if any(abs(v / usd_oz - 1) > tradeplan.MAX_DISTANCE for v in values):
        send_message(i18n.t("trade.too_far", lang, price=fmt_usd(usd_oz)), chat_id)
        return

    entry = values[0] if values else usd_oz
    if len(values) == 3:
        lv = {"side": side, "entry": round(entry, 2), "sl": round(values[1], 2),
              "tp1": round(values[2], 2)}
    else:
        both = tradeplan.plan(storage.get_price_history(), entry)
        if not both:
            send_message(i18n.t("signal.need_data", lang), chat_id)
            return
        lv = both[side]
    sign = 1 if side == "long" else -1
    if not sign * lv["sl"] < sign * lv["entry"] < sign * lv["tp1"]:
        send_message(i18n.t(f"trade.order_{side}", lang), chat_id)
        return
    if not sign * lv["sl"] < sign * usd_oz < sign * (lv.get("tp2") or lv["tp1"]):
        # It would close on the next check.
        send_message(i18n.t("trade.already_past", lang, price=fmt_usd(usd_oz)), chat_id)
        return

    books = storage.load_trades()
    book = books.setdefault(str(chat_id), {})
    if len(book.get("open", [])) >= tradeplan.MAX_OPEN_PER_USER:
        send_message(i18n.t("trade.limit", lang, max=tradeplan.MAX_OPEN_PER_USER), chat_id)
        return
    trade = tradeplan.new_trade(lv, datetime.now(BANGKOK_TZ))
    book.setdefault("open", []).append(trade)
    if not storage.save_trades(books):
        send_message(i18n.t("trade.not_saved", lang), chat_id)
        return
    send_message(i18n.t("trade.opened", lang, side=_side_label(side, lang),
                        levels=trade_levels_text(trade, lang)), chat_id)


def cmd_lot(chat_id: str, args: str, lang: str):
    """/lot <balance> <risk %> [entry SL]: the lot size for that risk.

    Without an entry and SL it uses spot and /signal's stop distance.
    """
    values = [parse_amount(p.strip("$%")) for p in args.split()]
    if (any(v is None or v <= 0 for v in values) or len(values) not in (2, 4)
            or values[1] > 100):
        send_message(i18n.t("lot.usage", lang), chat_id)
        return
    balance, risk_pct = values[:2]
    _, usd_oz, _ = goldapi.get_gold_price()
    if usd_oz is None:
        send_message(i18n.t("err.price_fetch", lang), chat_id)
        return
    if len(values) == 4:
        entry, sl = values[2:]
        if any(abs(v / usd_oz - 1) > tradeplan.MAX_DISTANCE for v in (entry, sl)):
            send_message(i18n.t("trade.too_far", lang, price=fmt_usd(usd_oz)), chat_id)
            return
        distance = abs(entry - sl)
        if distance < 0.01:
            send_message(i18n.t("lot.usage", lang), chat_id)
            return
    else:
        both = tradeplan.plan(storage.get_price_history(), usd_oz)
        if not both:
            send_message(i18n.t("signal.need_data", lang), chat_id)
            return
        entry, distance = usd_oz, both["long"]["risk"]

    size = tradeplan.lot_size(balance, risk_pct, distance)
    lines = [i18n.t("lot.header", lang),
             i18n.t("lot.risk", lang, balance=fmt_usd(balance), pct=f"{risk_pct:g}",
                    budget=fmt_usd(size["budget"])),
             i18n.t("lot.distance" if len(values) == 4 else "lot.distance_auto", lang,
                    distance=fmt_usd(distance)),
             "━━━━━━━━━━━━━━━"]
    if size["lots"]:
        oz = size["lots"] * tradeplan.OZ_PER_LOT
        lines += [i18n.t("lot.result", lang, lots=f"{size['lots']:,.2f}", oz=f"{oz:,.0f}",
                         loss=fmt_usd(size["loss"])),
                  i18n.t("lot.value", lang, value=fmt_usd(oz * entry),
                         leverage=f"{oz * entry / balance:,.1f}")]
    else:
        lines.append(i18n.t("lot.too_small", lang, loss=fmt_usd(size["min_loss"]),
                            pct=f"{size['min_loss'] / balance * 100:,.1f}"))
    lines.append(i18n.t("lot.footer", lang))
    send_message("\n".join(lines), chat_id)


def cmd_long(chat_id: str, args: str, lang: str):
    _open_trade(chat_id, args, lang, "long")


def cmd_short(chat_id: str, args: str, lang: str):
    _open_trade(chat_id, args, lang, "short")


def cmd_trades(chat_id: str, lang: str):
    book = storage.load_trades().get(str(chat_id)) or {}
    rec = tradeplan.record(book)
    if not book.get("open") and not rec:
        send_message(i18n.t("trades.empty", lang), chat_id)
        return
    lines = [i18n.t("trades.header", lang)]
    if book.get("open"):
        _, usd_oz, _ = goldapi.get_gold_price()
        if usd_oz is not None:
            lines.append(i18n.t("price.spot", lang, value=fmt_usd(usd_oz)))
        for i, trade in enumerate(book["open"], 1):
            lines += ["━━━━━━━━━━━━━━━",
                      f"<b>#{i} {_side_label(trade['side'], lang)}</b>"
                      + (" · TP1 ✅" if trade.get("tp1_at") else ""),
                      trade_levels_text(trade, lang)]
            if usd_oz is not None:
                lines.append(i18n.t("trades.now", lang,
                                    pnl=_signed_usd(tradeplan.profit(trade, usd_oz)),
                                    r=f"{tradeplan.result_r(trade, usd_oz):+.2f}"))
    lines.append("━━━━━━━━━━━━━━━")
    if rec:
        lines.append(i18n.t("trades.record", lang, won=rec["won"], n=rec["n"],
                            r=f"{rec['total_r']:+.1f}"))
    if book.get("open"):
        lines.append(i18n.t("trades.hint", lang))
    send_message("\n".join(lines), chat_id)


def cmd_close(chat_id: str, args: str, lang: str):
    """/close <#>: stop following a trade, closing it at the current spot."""
    try:
        index = int(args.strip().lstrip("#"))
    except ValueError:
        send_message(i18n.t("close.usage", lang), chat_id)
        return
    books = storage.load_trades()
    book = books.get(str(chat_id)) or {}
    if not 1 <= index <= len(book.get("open", [])):
        send_message(i18n.t("close.not_found", lang, index=index), chat_id)
        return
    _, usd_oz, _ = goldapi.get_gold_price()
    if usd_oz is None:
        send_message(i18n.t("err.price_fetch", lang), chat_id)
        return
    trade = book["open"][index - 1]
    tradeplan.close(book, trade, "manual", usd_oz, datetime.now(BANGKOK_TZ))
    if not storage.save_trades(books):
        send_message(i18n.t("trade.not_saved", lang), chat_id)
        return
    send_message(trade_event_text("manual", trade, usd_oz, lang), chat_id)


def trade_event_text(event: str, trade: dict, price: float, lang: str) -> str:
    """The message for a trade that reached a level or was closed."""
    at = trade["tp1"] if event == "tp1" else trade["exit"]
    return i18n.t(f"trade.event_{event}", lang, side=_side_label(trade["side"], lang),
                  entry=fmt_usd(trade["entry"]), at=fmt_usd(at), price=fmt_usd(price),
                  sl=fmt_usd(trade["sl"]), tp2=fmt_usd(trade.get("tp2") or trade["tp1"]),
                  pnl=_signed_usd(tradeplan.profit(trade, at)),
                  r=f"{tradeplan.result_r(trade, at):+.2f}")


def cmd_subscribe(chat_id: str, lang: str):
    if TG_CHAT_ID and chat_id == TG_CHAT_ID:
        send_message(i18n.t("subscribe.owner", lang), chat_id)
        return
    added = storage.add_subscriber(chat_id)
    send_message(i18n.t("subscribe.ok" if added else "subscribe.already", lang), chat_id)


def cmd_unsubscribe(chat_id: str, lang: str):
    if TG_CHAT_ID and chat_id == TG_CHAT_ID:
        send_message(i18n.t("unsubscribe.owner", lang), chat_id)
        return
    removed = storage.remove_subscriber(chat_id)
    send_message(
        i18n.t("unsubscribe.ok" if removed else "unsubscribe.not_subscribed", lang),
        chat_id,
    )


# ── Notification preferences ────────────────────────────────────

_PREF_LABEL_KEYS = {"morning": "settings.morning", "evening": "settings.evening",
                    "alerts": "settings.alerts"}


def cmd_settings(chat_id: str, lang: str):
    prefs = storage.get_user_prefs(chat_id)
    lines = [i18n.t("settings.header", lang), "━━━━━━━━━━━━━━━"]
    for key, label_key in _PREF_LABEL_KEYS.items():
        state = i18n.t("settings.on" if prefs.get(key, True) else "settings.off", lang)
        lines.append(f"  {i18n.t(label_key, lang)}: {state}")
    quiet = prefs.get("quiet")
    lines.append(i18n.t("settings.quiet", lang,
                        value=quiet if quiet else i18n.t("settings.off", lang)))
    lines.append(i18n.t("settings.language", lang,
                        value=i18n.LANGUAGES[i18n.normalize(lang)]))
    lines += ["━━━━━━━━━━━━━━━", i18n.t("settings.hints", lang)]
    send_message("\n".join(lines), chat_id)


def _cmd_mute_unmute(chat_id: str, args: str, lang: str, value: bool):
    key = args.strip().lower()
    if key not in storage.PREF_CATEGORIES:
        send_message(
            i18n.t("mute.usage", lang, cmd="unmute" if value else "mute"), chat_id)
        return
    storage.set_user_pref(chat_id, key, value)
    send_message(
        i18n.t("mute.result", lang,
               icon="🔔" if value else "🔕",
               label=i18n.t(_PREF_LABEL_KEYS[key], lang),
               state=i18n.t("mute.on" if value else "mute.off", lang)),
        chat_id,
    )


def cmd_mute(chat_id: str, args: str, lang: str):
    _cmd_mute_unmute(chat_id, args, lang, False)


def cmd_unmute(chat_id: str, args: str, lang: str):
    _cmd_mute_unmute(chat_id, args, lang, True)


def cmd_quiet(chat_id: str, args: str, lang: str):
    spec = args.strip().lower()
    if spec in ("off", "0"):
        storage.set_user_pref(chat_id, "quiet", None)
        send_message(i18n.t("quiet.off", lang), chat_id)
        return
    if storage.parse_quiet_hours(spec) is None:
        send_message(i18n.t("quiet.usage", lang), chat_id)
        return
    storage.set_user_pref(chat_id, "quiet", spec)
    send_message(i18n.t("quiet.ok", lang, spec=spec), chat_id)


# ── Interface language ──────────────────────────────────────────

def cmd_lang(chat_id: str, args: str, lang: str):
    """/lang — show the current language; /lang en|my|th — change it.

    The confirmation is deliberately rendered in the NEW language so the user
    can see straight away whether they picked the one they wanted.
    """
    choice = args.strip().lower()
    usage = i18n.t("lang.usage", lang, current=i18n.LANGUAGES[i18n.normalize(lang)])
    if not choice:
        send_message(usage, chat_id)
        return
    if not i18n.is_supported(choice):
        # Say so explicitly — otherwise a rejected value is indistinguishable
        # from the user simply asking to see the options.
        send_message(
            i18n.t("lang.invalid", lang, choice=html_module.escape(choice))
            + "\n" + usage,
            chat_id,
        )
        return

    new_lang = i18n.normalize(choice)
    storage.set_user_pref(chat_id, "lang", new_lang)
    send_message(i18n.t("lang.ok", new_lang, lang=i18n.LANGUAGES[new_lang]), chat_id)


# Inline keyboard shown with /help and /start — tap instead of typing.
def main_keyboard(lang: str | None = None) -> dict:
    """Localised inline keyboard. callback_data stays the raw command."""
    return {
        "inline_keyboard": [
            [{"text": i18n.t("btn.price", lang), "callback_data": "/price"},
             {"text": i18n.t("btn.predict", lang), "callback_data": "/predict"}],
            [{"text": i18n.t("btn.signal", lang), "callback_data": "/signal"},
             {"text": i18n.t("btn.trades", lang), "callback_data": "/trades"}],
            [{"text": i18n.t("btn.chart", lang), "callback_data": "/chart"},
             {"text": i18n.t("btn.macro", lang), "callback_data": "/macro"}],
            [{"text": i18n.t("btn.subscribe", lang), "callback_data": "/subscribe"},
             {"text": i18n.t("btn.settings", lang), "callback_data": "/settings"}],
        ]
    }


def _stamp(iso) -> str | None:
    """"10-26 18:40" in Bangkok time, or None for a missing/unreadable stamp."""
    try:
        return datetime.fromisoformat(iso).astimezone(BANGKOK_TZ).strftime("%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def _horizon_hours(item) -> int:
    """Sort key for ("24h", model) pairs: 4h, 12h, 24h — not "12h" < "24h" < "4h"."""
    digits = item[0].rstrip("h")
    return int(digits) if digits.isdigit() else 0


def cmd_status(chat_id: str, lang: str):
    """Owner: the bot's own health on one screen.

    Everything the watchdogs check — when the monitor last ran, whether the
    history is filling hourly, whether spot is moving, how the models did, how
    much calendar is left — read from the Gist, with no outside calls. Each
    watchdog only speaks up when something is wrong; this is for "is it all
    fine right now?".
    """
    now = datetime.now(BANGKOK_TZ)
    lines = [i18n.t("status.title", lang), "━━━━━━━━━━━━━━━"]

    day = storage.load_day_state()
    last_run = day.get("last_run_at")
    try:
        ago_h = (now - datetime.fromisoformat(last_run)).total_seconds() / 3600
        lines.append(i18n.t("status.last_run", lang, ago=format_countdown(ago_h, lang),
                            when=_stamp(last_run)))
    except (TypeError, ValueError):
        lines.append(i18n.t("status.last_run_none", lang))

    history = storage.get_price_history()
    times, _ = predictor._timeline(history)
    recent = sum(1 for t in times if timedelta(0) <= now - t <= timedelta(hours=24))
    lines.append(i18n.t("status.history", lang, n=len(history), recent=recent))

    latest = next((h for h in reversed(history)
                   if isinstance(h, dict) and h.get("usd_oz") is not None), None)
    if latest:
        frozen = goldapi.hours_frozen(history, latest["usd_oz"], now)
        key = ("status.feed_frozen" if frozen >= goldapi.STUCK_AFTER_OPEN_HOURS
               else "status.feed_moving")
        lines.append(i18n.t(key, lang, price=fmt_usd(latest["usd_oz"]), hours=int(frozen)))

    model_data = storage.load_model_data()
    models = model_data.get("models") or {}
    trained = _stamp(model_data.get("last_trained"))
    if models and trained:
        edges = " · ".join(f"{h} {'✅' if (m or {}).get('has_edge') else '✗'}"
                           for h, m in sorted(models.items(), key=_horizon_hours))
        lines.append(i18n.t("status.ml", lang, when=trained, edges=edges))
    else:
        lines.append(i18n.t("status.ml_none", lang))
    rates = {h: r for h, r in predictor.prediction_hit_rates(model_data).items() if r.get("n")}
    if rates:
        lines.append(i18n.t("status.hit_rate", lang, parts=" | ".join(
            f"{h} {r['hit_pct']}% (n={r['n']})" for h, r in sorted(rates.items()))))

    cal = events.calendar_status(now)
    runway = " · ".join(f"{t.upper()} {d}d" for t, d in (cal.get("runway") or {}).items())
    lines.append(i18n.t("status.calendar", lang, runway=runway or "—",
                        flag=" ⚠️" if cal.get("stale") else ""))

    ranges = model_data.get("long_range")
    age = longrange.age_hours(ranges, now)
    if age is None:
        lines.append(i18n.t("status.long_range_none", lang))
    else:
        lines.append(i18n.t(
            "status.long_range", lang, when=_stamp(ranges.get("computed")),
            asof=ranges.get("asof", "?"), thb="✓" if ranges.get("thb") else "✗",
            flag=" ⚠️" if age >= LONG_RANGE_WARN_AFTER_H else ""))

    bot_state = storage.load_bot_state()
    expires = bot_state.get("dispatch_token_expires")
    days = token_days_left(expires, now) if expires else None
    if days is None:
        lines.append(i18n.t("status.token_none", lang))
    elif days <= 0:
        lines.append(i18n.t("status.token_expired", lang, date=expires))
    else:
        lines.append(i18n.t("status.token", lang, days=days, date=expires,
                            flag=" ⚠️" if days <= TOKEN_WARN_DAYS[0] else ""))

    warned = [(name, _stamp(src.get(key))) for name, src, key in (
        ("run gap", day, "run_gap_warned_at"), ("feed", bot_state, "feed_stuck_warned_at"),
        ("calendar", bot_state, "calendar_warned_at"), ("ranges", bot_state, "long_range_warned_at"),
        ("token", bot_state.get("token_warned") or {}, "at"),
        ("webhook", bot_state, "webhook_warned_at"))]
    parts = [f"{name} {when}" for name, when in warned if when]
    if parts:
        lines.append(i18n.t("status.warnings", lang, parts=" · ".join(parts)))

    send_message("\n".join(lines), chat_id)


def send_document(chat_id: str, filename: str, data: bytes, caption: str = "") -> dict | None:
    """Send a file to a chat. Returns the API response, or None on failure."""
    if not TG_BOT_TOKEN or not chat_id:
        print(f"[bot] No credentials. Document {filename} not sent")
        return None
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendDocument",
            data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"},
            files={"document": (filename, data, "application/json")},
            timeout=30,
        )
        resp = r.json()
        if not resp.get("ok"):
            print(f"[bot] sendDocument error: {resp.get('description')}")
        return resp
    except Exception as e:
        print(f"[bot] sendDocument failed: {e}")
        return None


def send_backup(chat_id: str, lang: str) -> bool:
    """Send the owner the backup file (storage.backup_snapshot). True if sent."""
    snap = storage.backup_snapshot()
    if snap is None:
        send_message(i18n.t("backup.unavailable", lang), chat_id)
        return False
    files = snap["files"]
    stamp = snap["created"][:10]
    subs = files.get(storage.SUBSCRIBERS_FILE)
    caption = i18n.t("backup.caption", lang, date=stamp,
                     entries=len(files.get(storage.BUY_LOG_FILE) or []),
                     points=len(files.get(storage.PRICE_HISTORY_FILE) or []),
                     subscribers=len(subs) if isinstance(subs, list)
                     else len(storage._subs_of(subs or {})))
    data = json.dumps(snap, indent=1, ensure_ascii=False).encode("utf-8")
    resp = send_document(chat_id, f"goldmonitor-backup-{stamp}.json", data, caption)
    return bool(resp and resp.get("ok"))


def cmd_backup(chat_id: str, lang: str):
    """Owner: the backup file, on request (there is no scheduled one)."""
    send_backup(chat_id, lang)


def cmd_help(chat_id: str, lang: str):
    send_message(i18n.t("help.text", lang), chat_id, reply_markup=main_keyboard(lang))


# ── Dispatch ────────────────────────────────────────────────────

# Public commands — anyone can use
PUBLIC_COMMANDS = {
    "/price": lambda cid, _, lang: cmd_price(cid, lang),
    "/predict": lambda cid, _, lang: cmd_predict(cid, lang),
    "/macro": lambda cid, _, lang: cmd_macro(cid, lang),
    "/events": lambda cid, _, lang: cmd_events(cid, lang),
    "/news": lambda cid, _, lang: cmd_news(cid, lang),
    "/chart": cmd_chart,
    "/history": cmd_history,
    "/alert": cmd_alert,
    "/alerts": lambda cid, _, lang: cmd_alerts(cid, lang),
    "/delalert": cmd_delalert,
    "/signal": lambda cid, _, lang: cmd_signal(cid, lang),
    "/lot": cmd_lot,
    "/long": cmd_long,
    "/short": cmd_short,
    "/trades": lambda cid, _, lang: cmd_trades(cid, lang),
    "/close": cmd_close,
    "/settings": lambda cid, _, lang: cmd_settings(cid, lang),
    "/mute": cmd_mute,
    "/unmute": cmd_unmute,
    "/quiet": cmd_quiet,
    "/lang": cmd_lang,
    "/language": cmd_lang,
    "/subscribe": lambda cid, _, lang: cmd_subscribe(cid, lang),
    "/unsubscribe": lambda cid, _, lang: cmd_unsubscribe(cid, lang),
    "/help": lambda cid, _, lang: cmd_help(cid, lang),
    "/start": lambda cid, _, lang: cmd_help(cid, lang),
}

# Owner-only commands — require matching TELEGRAM_CHAT_ID
OWNER_COMMANDS = {
    "/bought": cmd_bought,
    "/sold": cmd_sold,
    "/edit": cmd_edit,
    "/delete": cmd_delete,
    "/portfolio": lambda cid, _, lang: cmd_portfolio(cid, lang),
    "/setthreshold": cmd_setthreshold,
    "/setrisethreshold": cmd_setrisethreshold,
    "/status": lambda cid, _, lang: cmd_status(cid, lang),
    "/backup": lambda cid, _, lang: cmd_backup(cid, lang),
}

COMMANDS = {**PUBLIC_COMMANDS, **OWNER_COMMANDS}

# Commands that make an outbound third-party request — the gold API, Yahoo /
# Stooq, QuickChart, a news feed. They get a tighter allowance than the rest
# because abusing them costs somebody else's quota, not just ours.
EXTERNAL_COMMANDS = {"/price", "/chart", "/macro", "/news", "/alert",
                     "/signal", "/lot", "/long", "/short", "/trades", "/close"}

# Commands that do something again if the same update is delivered twice.
# /edit, the thresholds and the settings only set a value, so they are not here.
ONCE_COMMANDS = {"/bought", "/sold", "/delete", "/alert", "/delalert",
                 "/long", "/short", "/close"}


def _parse_command(text: str) -> tuple:
    """Parse '/cmd@bot args' -> (cmd, args), with prefix-glue recovery.

    Recovers the bracketed template form users paste from /help — '/bought<5000>'
    becomes ('/bought', '5000'). Digits glued directly to the word ('/bought5000')
    cannot be split unambiguously and are left alone, so they surface as an
    unknown command rather than a silently misread amount.
    """
    parts = text.split(maxsplit=1)
    cmd = parts[0].lower().split("@")[0]
    args = parts[1] if len(parts) > 1 else ""

    if cmd not in COMMANDS:
        m = re.match(r"^(/\w+)", cmd)
        if m:
            base_cmd = m.group(1)
            if base_cmd in COMMANDS:
                extra = re.sub(r"[<>]", "", cmd[len(base_cmd):]).strip()
                if extra and not args:
                    args = extra
                cmd = base_cmd
    return cmd, args


# ── Rate-limit memory ────────────────────────────────────────────
#
# The limiter keeps its state in the Gist — and reading the Gist is the very
# cost it exists to bound. Each inbound message used to pay one full Gist
# download BEFORE the check could refuse it, so a throttled flood still spent
# one GitHub request per message: five refused commands, five downloads.
#
# So a chat that has been refused is remembered here until its window frees,
# and dropped before any storage read at all. It is process memory: it lasts
# for one warm Vercel container or one poller batch, and a cold start re-learns
# the refusal with a single read. That covers the case that matters — a flood
# lands on the same warm container, message after message.

_refused_until: dict = {}
_REFUSED_MEMORY_MAX = 1000


def _recently_refused(chat_id: str) -> bool:
    """True while `chat_id` is inside a refusal this process already saw."""
    until = _refused_until.get(chat_id)
    if until is None:
        return False
    if storage._now_ts() >= until:
        del _refused_until[chat_id]
        return False
    return True


def _remember_refusal(chat_id: str, retry_after: int):
    """Hold a refusal in memory, keeping the table bounded under a wide flood."""
    now = storage._now_ts()
    if len(_refused_until) >= _REFUSED_MEMORY_MAX:
        for cid in [c for c, until in _refused_until.items() if until <= now]:
            del _refused_until[cid]
        if len(_refused_until) >= _REFUSED_MEMORY_MAX:
            # Thousands of distinct chats all over their limit at once: stay
            # bounded and let each re-learn its refusal from the Gist.
            _refused_until.clear()
    _refused_until[chat_id] = now + retry_after


def dispatch_update(update: dict) -> bool:
    """Process a single Telegram update. Returns True if a command was handled.

    Shared by both the poller and the webhook so command behaviour and access
    control can never drift between the two entrypoints again.
    """
    # One update is one logical run. The cron entrypoints are fresh processes,
    # but a warm Vercel container is not — without this, a second command on
    # the same container would be served from the first one's cached Gist.
    storage.reset_cache()
    signals.reset_cache()
    gta.reset_cache()

    # Inline keyboard button press — ack the spinner, then re-dispatch the
    # button's callback_data exactly as if the user had typed the command.
    cq = update.get("callback_query")
    if cq:
        if cq.get("id"):
            answer_callback_query(str(cq["id"]))
        data = (cq.get("data") or "").strip()
        chat_id = str(cq.get("message", {}).get("chat", {}).get("id", ""))
        if not data or not chat_id or not data.startswith("/"):
            return False
        return dispatch_update({"update_id": update.get("update_id"),
                                "message": {"text": data, "chat": {"id": chat_id}}})

    msg = update.get("message", {})
    text = (msg.get("text") or "").strip()
    chat_id = str(msg.get("chat", {}).get("id", ""))

    if not text or not chat_id or not text.startswith("/"):
        return False

    cmd, args = _parse_command(text)
    # Fail closed: if TELEGRAM_CHAT_ID is not configured, NOBODY is owner.
    # (Previously everyone was owner in that case — an unsafe default for a
    # public bot where a missing env var would expose portfolio commands.)
    is_owner = bool(TG_CHAT_ID) and (chat_id == TG_CHAT_ID)

    # A chat this process already refused is dropped before ANY storage read —
    # otherwise the read below is exactly the cost the limiter is meant to cap.
    if not is_owner and _recently_refused(chat_id):
        print(f"[bot] Dropped '{cmd}': chat still rate limited "
              f"(no Gist read)")
        return False

    # Resolved once and threaded into the handler, so rendering a message with
    # dozens of strings costs no extra Gist round-trips.
    lang = storage.get_user_lang(chat_id)

    # Rate limit before doing any work — including for an unknown command,
    # which still costs a Gist read and a Telegram send. The owner is never
    # throttled: the monitor's own alerts must never be the thing that trips.
    if not is_owner:
        verdict = storage.allow_command(chat_id, cmd in EXTERNAL_COMMANDS)
        if not verdict["allowed"]:
            _remember_refusal(chat_id, verdict["retry_after"])
            print(f"[bot] Rate limited a chat on '{cmd}' "
                  f"(retry in {verdict['retry_after']}s)")
            if verdict["notify"]:
                send_message(
                    i18n.t("err.rate_limited", lang,
                           minutes=max(1, round(verdict["retry_after"] / 60))),
                    chat_id)
            return False

    handler = COMMANDS.get(cmd)
    if not handler:
        safe_cmd = html_module.escape(cmd)
        send_message(i18n.t("err.unknown_command", lang, cmd=safe_cmd), chat_id)
        return False

    if cmd in OWNER_COMMANDS and not is_owner:
        print(f"[bot] Owner-only command '{cmd}' from an unauthorized chat")
        send_message(i18n.t("err.owner_only", lang), chat_id)
        return False

    # No chat id and no arguments: the poller runs in a PUBLIC repo's Actions,
    # where anyone can read this, and /bought's argument is the owner's money.
    print(f"[bot] Command: {cmd} from {'owner' if is_owner else 'user'} lang={lang}")
    try:
        update_id = update.get("update_id")
        if (cmd in ONCE_COMMANDS and update_id is not None
                and not storage.claim_update(update_id)):
            print(f"[bot] {cmd}: update already handled, ignoring the redelivery")
            return False
        handler(chat_id, args, lang)
    except storage.NotSaved as e:
        print(f"[bot] {cmd}: NOT saved ({e})")
        send_message(i18n.t("err.not_saved", lang), chat_id)
    except Exception as e:
        # The exception text is for the owner and the logs only. Anyone can
        # talk to this bot, and a requests error carries the URL that raised
        # it — for a storage failure that is the private Gist's id.
        print(f"[bot] Command error: {type(e).__name__}: {e}")
        traceback.print_exc()
        if is_owner:
            send_message(i18n.t("err.generic", lang,
                                error=html_module.escape(f"{type(e).__name__}: {e}")),
                         chat_id)
        else:
            send_message(i18n.t("err.generic_short", lang), chat_id)
    return True
