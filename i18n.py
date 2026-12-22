"""
Per-user interface language for Gold Monitor (English / Myanmar / Thai).

Every user-facing string lives here keyed by a stable id, with one entry per
language. Callers render with `t(key, lang, **params)`.

Design notes:
  * Myanmar is the DEFAULT and its text is copied verbatim from the original
    hard-coded messages, so existing users see no change until they opt in.
  * Keys hold the FULL message where a message is a fixed block, and small
    fragments where the caller assembles a block conditionally. Placeholders
    are `str.format` style and must match across all three languages — a test
    enforces both that invariant and the absence of missing translations.
  * Tickers and indicator names (RSI, MACD, DXY, VIX, USD, oz) are deliberately
    left untranslated; they are read as symbols in all three locales.
"""

from __future__ import annotations

# Display names shown in /lang, keyed by the code stored in user prefs.
LANGUAGES = {
    "en": "🇬🇧 English",
    "my": "🇲🇲 မြန်မာ",
    "th": "🇹🇭 ไทย",
}

DEFAULT_LANG = "my"

# Accepted spellings for /lang, mapped to a canonical code.
_ALIASES = {
    "en": "en", "eng": "en", "english": "en",
    "my": "my", "mm": "my", "mya": "my", "burmese": "my", "myanmar": "my",
    "မြန်မာ": "my",
    "th": "th", "tha": "th", "thai": "th", "ไทย": "th",
}


def normalize(lang) -> str:
    """Map any user input / stored value to a supported language code."""
    if not isinstance(lang, str):
        return DEFAULT_LANG
    return _ALIASES.get(lang.strip().lower(), DEFAULT_LANG)


def is_supported(lang) -> bool:
    """True if `lang` names a language we actually have (unlike normalize,
    which falls back). Used to reject bad /lang arguments."""
    return isinstance(lang, str) and lang.strip().lower() in _ALIASES


STRINGS: dict[str, dict[str, str]] = {
    # ── Shared errors ───────────────────────────────────────────
    "err.price_fetch": {
        "en": "⚠️ Could not fetch the price — API error",
        "my": "⚠️ ဈေးနှုန်း ယူမရပါ — API error",
        "th": "⚠️ ดึงราคาไม่สำเร็จ — API error",
    },
    "err.price_fetch_short": {
        "en": "⚠️ Could not fetch the price",
        "my": "⚠️ ဈေးနှုန်း ယူမရပါ",
        "th": "⚠️ ดึงราคาไม่สำเร็จ",
    },
    "err.price_fetch_retry": {
        "en": "⚠️ Could not fetch the price — please try again",
        "my": "⚠️ ဈေးနှုန်း ယူမရ — ထပ်ကြိုးစားပါ",
        "th": "⚠️ ดึงราคาไม่สำเร็จ — ลองใหม่อีกครั้ง",
    },
    "err.amount_positive": {
        "en": "⚠️ Amount must be greater than 0",
        "my": "⚠️ ပမာဏ 0 ထက်ကြီးရပါမည်",
        "th": "⚠️ จำนวนเงินต้องมากกว่า 0",
    },
    "err.generic": {
        "en": "⚠️ Error: {error}",
        "my": "⚠️ Error: {error}",
        "th": "⚠️ ข้อผิดพลาด: {error}",
    },
    "err.generic_short": {
        "en": "⚠️ Something went wrong — please try again shortly",
        "my": "⚠️ တစ်ခုခု မှားယွင်းသွားပါသည် — ခဏနေ ပြန်စမ်းပါ",
        "th": "⚠️ เกิดข้อผิดพลาด — ลองใหม่อีกสักครู่",
    },
    # Not "nothing changed": a write that timed out may still have landed, and
    # retyping /bought on that promise would log it twice.
    "err.not_saved": {
        "en": ("⚠️ <b>Could not confirm that it was saved.</b>\n"
               "Check /portfolio, /alerts or /settings before trying again"),
        "my": ("⚠️ <b>သိမ်းပြီးကြောင်း အတည်မပြုနိုင်ပါ။</b>\n"
               "ထပ်မလုပ်ခင် /portfolio၊ /alerts သို့မဟုတ် /settings တွင် စစ်ကြည့်ပါ"),
        "th": ("⚠️ <b>ยืนยันไม่ได้ว่าบันทึกแล้ว</b>\n"
               "ตรวจสอบ /portfolio, /alerts หรือ /settings ก่อนลองใหม่"),
    },
    "err.rate_limited": {
        "en": ("🐢 Slow down a moment — too many commands.\n"
               "Try again in about {minutes} min."),
        "my": ("🐢 ခဏ နားပါဦး — command အရမ်းများနေပါပြီ။\n"
               "{minutes} မိနစ်ခန့်အကြာမှာ ပြန်စမ်းပါ။"),
        "th": ("🐢 ช้าลงหน่อย — ใช้คำสั่งถี่เกินไป\n"
               "ลองใหม่ในอีกประมาณ {minutes} นาที"),
    },
    "err.unknown_command": {
        "en": "❓ Unknown command: {cmd}\nType /help for available commands",
        "my": "❓ Unknown command: {cmd}\nType /help for available commands",
        "th": "❓ ไม่รู้จักคำสั่ง: {cmd}\nพิมพ์ /help เพื่อดูคำสั่งทั้งหมด",
    },
    # Owner: the nightly calibration of the 1-week to 6-month ranges has not
    # landed for LONG_RANGE_WARN_AFTER_H (bot_core). {when} is a stamp or "never".
    "monitor.long_range_stale": {
        "en": ("⚠️ <b>Long ranges not refreshed</b>\n"
               "Last calibration: {when}. The nightly Yahoo fetch of daily gold is failing; "
               "/predict hides the 1-week to 6-month ranges once they are {days} days old."),
        "my": ("⚠️ <b>ရေရှည် ဈေးအပိုင်းအခြား update မဖြစ်ပါ</b>\n"
               "နောက်ဆုံး တွက်ခဲ့ချိန်: {when}။ ညစဉ် Yahoo ကနေ ရွှေဈေး daily data ယူတာ မအောင်မြင်နေပါ။ "
               "{days} ရက် ဟောင်းသွားရင် /predict က ၁ ပတ်–၆ လ range တွေကို မပြတော့ပါ။"),
        "th": ("⚠️ <b>ช่วงราคาระยะยาวไม่ได้อัปเดต</b>\n"
               "คำนวณล่าสุด: {when} การดึงข้อมูลทองรายวันจาก Yahoo ทุกคืนล้มเหลว "
               "/predict จะซ่อนช่วงราคา 1 สัปดาห์–6 เดือนเมื่อเก่ากว่า {days} วัน"),
    },
    # Owner: the cron-job.org token that triggers the 5-minute runs.
    "monitor.token_expiring": {
        "en": ("🔑 <b>The cron-job.org token expires in {days} days</b> ({date})\n"
               "After that the 5-minute runs stop and only GitHub's backup schedule is left, "
               "hours apart. Make a new fine-grained token (Actions: read and write), put it in "
               "the cron-job.org job, then set the repo variable DISPATCH_TOKEN_EXPIRES to its new date."),
        "my": ("🔑 <b>cron-job.org token က {days} ရက်နေရင် သက်တမ်းကုန်ပါမယ်</b> ({date})\n"
               "ကုန်သွားရင် ၅ မိနစ်တစ်ခါ run တာ ရပ်သွားပြီး နာရီပေါင်းများစွာ ခြားတဲ့ GitHub ရဲ့ အရန် schedule ပဲ ကျန်ပါမယ်။ "
               "Fine-grained token အသစ် (Actions: read and write) လုပ်ပြီး cron-job.org job ထဲ ထည့်ပါ။ "
               "ပြီးရင် repo variable DISPATCH_TOKEN_EXPIRES ကို ရက်အသစ်နဲ့ ပြင်ပါ။"),
        "th": ("🔑 <b>token ของ cron-job.org จะหมดอายุในอีก {days} วัน</b> ({date})\n"
               "หลังจากนั้นการรันทุก 5 นาทีจะหยุด เหลือแค่ตารางสำรองของ GitHub ที่ห่างกันหลายชั่วโมง "
               "สร้าง fine-grained token ใหม่ (Actions: read and write) ใส่ใน job ของ cron-job.org "
               "แล้วแก้ repo variable DISPATCH_TOKEN_EXPIRES เป็นวันที่ใหม่"),
    },
    "monitor.token_expired": {
        "en": ("🛑 <b>The cron-job.org token has expired</b> ({date})\n"
               "Runs now come only from GitHub's backup schedule, hours apart, so alerts arrive "
               "late or not at all. Make a new token, put it in the cron-job.org job, then "
               "update DISPATCH_TOKEN_EXPIRES."),
        "my": ("🛑 <b>cron-job.org token သက်တမ်းကုန်သွားပါပြီ</b> ({date})\n"
               "အခု run တွေက နာရီပေါင်းများစွာ ခြားတဲ့ GitHub ရဲ့ အရန် schedule ကနေပဲ လာလို့ alert တွေ "
               "နောက်ကျ ဒါမှမဟုတ် ပျောက်နိုင်ပါတယ်။ Token အသစ်လုပ်ပြီး cron-job.org job ထဲ ထည့်ပါ၊ "
               "ပြီးရင် DISPATCH_TOKEN_EXPIRES ကို ပြင်ပါ။"),
        "th": ("🛑 <b>token ของ cron-job.org หมดอายุแล้ว</b> ({date})\n"
               "ตอนนี้การรันมาจากตารางสำรองของ GitHub เท่านั้น ห่างกันหลายชั่วโมง การแจ้งเตือนอาจช้าหรือหายไป "
               "สร้าง token ใหม่ ใส่ใน job ของ cron-job.org แล้วแก้ DISPATCH_TOKEN_EXPIRES"),
    },
    "status.title": {"en": "🩺 <b>Bot status</b>", "my": "🩺 <b>Bot အခြေအနေ</b>",
                     "th": "🩺 <b>สถานะบอท</b>"},
    "status.last_run": {
        "en": "⏱ Last monitor run: {ago} ago ({when} BKK)",
        "my": "⏱ နောက်ဆုံး monitor run: {ago} အရင် ({when} BKK)",
        "th": "⏱ monitor ทำงานล่าสุด: {ago} ที่แล้ว ({when} BKK)",
    },
    "status.last_run_none": {
        "en": "⏱ Last monitor run: not recorded yet",
        "my": "⏱ နောက်ဆုံး monitor run: မှတ်တမ်း မရှိသေးပါ",
        "th": "⏱ monitor ทำงานล่าสุด: ยังไม่มีบันทึก",
    },
    "status.history": {
        "en": "📈 History: {n} points · {recent} in the last 24h (expect ~24)",
        "my": "📈 History: {n} points · နောက်ဆုံး 24h တွင် {recent} ခု (~24 ရှိသင့်)",
        "th": "📈 ประวัติ: {n} จุด · {recent} จุดใน 24 ชม. ล่าสุด (ควรมี ~24)",
    },
    "status.feed_moving": {
        "en": "💰 Spot {price}/oz — moving",
        "my": "💰 Spot {price}/oz — လှုပ်ရှားနေသည်",
        "th": "💰 Spot {price}/oz — ขยับปกติ",
    },
    "status.feed_frozen": {
        "en": "💰 Spot {price}/oz — unchanged for {hours}h of trading ⚠️",
        "my": "💰 Spot {price}/oz — ဈေးကွက်ဖွင့်ချိန် {hours} နာရီ မပြောင်းပါ ⚠️",
        "th": "💰 Spot {price}/oz — ไม่ขยับมา {hours} ชม. ของเวลาซื้อขาย ⚠️",
    },
    "status.ml": {
        "en": "🤖 ML trained {when} · edge: {edges}",
        "my": "🤖 ML train ခဲ့ချိန် {when} · edge: {edges}",
        "th": "🤖 ML เทรนล่าสุด {when} · edge: {edges}",
    },
    "status.ml_none": {
        "en": "🤖 ML: not trained yet",
        "my": "🤖 ML: train မလုပ်ရသေးပါ",
        "th": "🤖 ML: ยังไม่ได้เทรน",
    },
    "status.hit_rate": {
        "en": "🎯 Live hit-rate: {parts}",
        "my": "🎯 Live hit-rate: {parts}",
        "th": "🎯 ความแม่นยำจริง: {parts}",
    },
    "status.calendar": {
        "en": "📅 Calendar left: {runway}{flag}",
        "my": "📅 Calendar ကျန်ရက်: {runway}{flag}",
        "th": "📅 ปฏิทินเหลือ: {runway}{flag}",
    },
    "status.long_range": {
        "en": "📐 Ranges calibrated {when} (daily data to {asof}) · baht {thb}{flag}",
        "my": "📐 Range တွက်ခဲ့ချိန် {when} (daily data {asof} ထိ) · baht {thb}{flag}",
        "th": "📐 คำนวณช่วงราคา {when} (ข้อมูลรายวันถึง {asof}) · บาท {thb}{flag}",
    },
    "status.long_range_none": {
        "en": "📐 Ranges: not calibrated yet",
        "my": "📐 Range: မတွက်ရသေးပါ",
        "th": "📐 ช่วงราคา: ยังไม่ได้คำนวณ",
    },
    "status.token": {
        "en": "🔑 Dispatch token: {days} days left ({date}){flag}",
        "my": "🔑 Dispatch token: {days} ရက် ကျန် ({date}){flag}",
        "th": "🔑 Dispatch token: เหลือ {days} วัน ({date}){flag}",
    },
    "status.token_expired": {
        "en": "🔑 Dispatch token: expired {date} ⚠️",
        "my": "🔑 Dispatch token: {date} မှာ သက်တမ်းကုန်ပြီ ⚠️",
        "th": "🔑 Dispatch token: หมดอายุแล้ว {date} ⚠️",
    },
    "status.token_none": {
        "en": "🔑 Dispatch token expiry: not set (repo variable DISPATCH_TOKEN_EXPIRES)",
        "my": "🔑 Dispatch token သက်တမ်း: မသတ်မှတ်ရသေးပါ (repo variable DISPATCH_TOKEN_EXPIRES)",
        "th": "🔑 วันหมดอายุ dispatch token: ยังไม่ได้ตั้ง (repo variable DISPATCH_TOKEN_EXPIRES)",
    },
    "status.never": {"en": "never", "my": "မရှိသေး", "th": "ยังไม่มี"},
    "status.warnings": {
        "en": "🔔 Last warnings (BKK): {parts}",
        "my": "🔔 နောက်ဆုံး သတိပေးချက်များ (BKK): {parts}",
        "th": "🔔 คำเตือนล่าสุด (BKK): {parts}",
    },
    "portfolio.cost_above": {
        "en": ("💼 <b>Gold crossed above your average cost</b>\n"
               "{price}/g vs your average {avg}/g — your holding is now in profit"),
        "my": ("💼 <b>ရွှေဈေး သင့်ပျမ်းမျှ ဝယ်ဈေးထက် ပြန်တက်သွားပြီ</b>\n"
               "{price}/g၊ သင့်ပျမ်းမျှ {avg}/g — လက်ကျန်ရွှေ အမြတ်ထဲ ရောက်နေပြီ"),
        "th": ("💼 <b>ราคาทองขึ้นเหนือต้นทุนเฉลี่ยของคุณ</b>\n"
               "{price}/g เทียบต้นทุนเฉลี่ย {avg}/g — ทองที่ถืออยู่กลับมามีกำไร"),
    },
    "portfolio.cost_below": {
        "en": ("💼 <b>Gold crossed below your average cost</b>\n"
               "{price}/g vs your average {avg}/g — your holding is now at a loss"),
        "my": ("💼 <b>ရွှေဈေး သင့်ပျမ်းမျှ ဝယ်ဈေးအောက် ကျသွားပြီ</b>\n"
               "{price}/g၊ သင့်ပျမ်းမျှ {avg}/g — လက်ကျန်ရွှေ အရှုံးထဲ ရောက်နေပြီ"),
        "th": ("💼 <b>ราคาทองลงต่ำกว่าต้นทุนเฉลี่ยของคุณ</b>\n"
               "{price}/g เทียบต้นทุนเฉลี่ย {avg}/g — ทองที่ถืออยู่ตอนนี้ขาดทุน"),
    },
    "backup.caption": {
        "en": ("🗄 <b>Gold Monitor backup</b> — {date}\n"
               "{entries} ledger entries · {points} price points · {subscribers} subscribers\n"
               "Keep this file. Restore with: <code>python restore_backup.py FILE --apply</code>"),
        "my": ("🗄 <b>Gold Monitor backup</b> — {date}\n"
               "မှတ်တမ်း {entries} ခု · ဈေးနှုန်း point {points} ခု · subscriber {subscribers} ဦး\n"
               "ဒီ file ကို သိမ်းထားပါ။ ပြန်ထည့်ရန်: <code>python restore_backup.py FILE --apply</code>"),
        "th": ("🗄 <b>สำรองข้อมูล Gold Monitor</b> — {date}\n"
               "รายการ {entries} · ราคา {points} จุด · ผู้ติดตาม {subscribers} คน\n"
               "เก็บไฟล์นี้ไว้ กู้คืนด้วย: <code>python restore_backup.py FILE --apply</code>"),
    },
    "backup.unavailable": {
        "en": "⚠️ Backup skipped — the Gist could not be read, so it would have been empty",
        "my": "⚠️ Backup မလုပ်ပါ — Gist ကို ဖတ်မရလို့ backup ဗလာ ဖြစ်သွားမှာပါ",
        "th": "⚠️ ข้ามการสำรองข้อมูล — อ่าน Gist ไม่ได้ ไฟล์สำรองจะว่างเปล่า",
    },
    "err.owner_only": {
        "en": "🔒 This command is for the bot owner only",
        "my": "🔒 ဒီ command က bot owner အတွက်သာ ဖြစ်ပါတယ်",
        "th": "🔒 คำสั่งนี้สำหรับเจ้าของบอทเท่านั้น",
    },
    "err.not_enough_data": {
        "en": "📊 Collecting data — not enough history yet",
        "my": "📊 Data collecting — not enough history yet",
        "th": "📊 กำลังเก็บข้อมูล — ประวัติยังไม่พอ",
    },

    # ── /price ──────────────────────────────────────────────────
    "price.header": {
        "en": "💰 <b>Gold Price Right Now</b>",
        "my": "💰 <b>ရွှေဈေး အခုလက်ရှိ</b>",
        "th": "💰 <b>ราคาทองตอนนี้</b>",
    },
    "price.pure": {
        "en": "🥇 <b>99.99% (Pure)</b>",
        "my": "🥇 <b>99.99% (Pure)</b>",
        "th": "🥇 <b>99.99% (ทองคำแท่ง)</b>",
    },
    "price.jewelry": {
        "en": "🥈 <b>96.50%</b>",
        "my": "🥈 <b>96.50%</b>",
        "th": "🥈 <b>96.50% (ทองรูปพรรณ)</b>",
    },
    "price.baht_weight": {
        "en": "  1 baht: {value}",
        "my": "  ဘတ်သား: {value}",
        "th": "  1 บาททอง: {value}",
    },
    "price.per_gram": {
        "en": "  1g: {value}",
        "my": "  1g: {value}",
        "th": "  1 กรัม: {value}",
    },
    # The Thai Gold Traders Association's announcement (gta.py). "Shops buy"
    # is what you get selling to a shop, "sell" what you pay buying from one.
    "gta.line": {
        "en": ("🏪 Thai Gold Traders Assoc. #{seq} ({when}) — 96.5%, per baht:\n"
               "   bar: shops buy {bar_buy} · sell {bar_sell}\n"
               "   jewelry: shops sell {jewelry_sell}"),
        "my": ("🏪 ထိုင်း ရွှေကုန်သည်အသင်း ကြိမ် {seq} ({when}) — 96.5%၊ ဘတ်သား:\n"
               "   ရွှေတုံး: ဆိုင်ဝယ် {bar_buy} · ဆိုင်ရောင်း {bar_sell}\n"
               "   လက်ဝတ်: ဆိုင်ရောင်း {jewelry_sell}"),
        "th": ("🏪 สมาคมค้าทองคำ ครั้งที่ {seq} ({when}) — 96.5% ต่อบาท:\n"
               "   ทองแท่ง: รับซื้อ {bar_buy} · ขายออก {bar_sell}\n"
               "   ทองรูปพรรณ: ขายออก {jewelry_sell}"),
    },
    "price.spot": {
        "en": "🌐 USD : {value}/oz",
        "my": "🌐 USD : {value}/oz",
        "th": "🌐 USD : {value}/oz",
    },
    "price.rate": {
        "en": "💱 Rate: 1 USD = {value} THB",
        "my": "💱 Rate: 1 USD = {value} THB",
        "th": "💱 อัตรา: 1 USD = {value} THB",
    },
    "price.changes_header": {
        "en": "\n📊 <b>Changes:</b>",
        "my": "\n📊 <b>Changes:</b>",
        "th": "\n📊 <b>การเปลี่ยนแปลง:</b>",
    },
    "price.signal": {
        "en": "\n🎯 TA (1h): <b>{signal}</b>",
        "my": "\n🎯 TA (1h): <b>{signal}</b>",
        "th": "\n🎯 TA (1 ชม.): <b>{signal}</b>",
    },
    "price.rsi": {
        "en": "📊 RSI (1h): {value}",
        "my": "📊 RSI (1h): {value}",
        "th": "📊 RSI (1 ชม.): {value}",
    },

    # ── /predict ────────────────────────────────────────────────
    "predict.need_data": {
        "en": ("📊 Data points: {n}/100\n"
               "TA requires 15+, ML requires 100+.\n"
               "Keep running — data accumulates every hour!"),
        "my": ("📊 Data points: {n}/100\n"
               "TA requires 15+, ML requires 100+.\n"
               "Keep running — data accumulates every hour!"),
        "th": ("📊 จำนวนข้อมูล: {n}/100\n"
               "TA ต้องการ 15+, ML ต้องการ 100+\n"
               "ปล่อยให้ทำงานต่อ — ข้อมูลจะเพิ่มขึ้นทุกชั่วโมง!"),
    },

    "predict.title": {
        "en": "🔮 Gold Price Outlook",
        "my": "🔮 ရွှေဈေး ခန့်မှန်းချက်",
        "th": "🔮 แนวโน้มราคาทอง",
    },
    "predict.current": {
        "en": "💰 Current: ฿{price:,.0f}/g{usd}",
        "my": "💰 လက်ရှိဈေး: ฿{price:,.0f}/g{usd}",
        "th": "💰 ราคาปัจจุบัน: ฿{price:,.0f}/g{usd}",
    },
    "predict.ml_ready": {
        "en": "Have {n} data points — models auto-train at 3am BKK",
        "my": "Data {n} ခု ရှိပြီ — 3am BKK တွင် auto-train ဖြစ်ပါမည်",
        "th": "มีข้อมูล {n} จุดแล้ว — โมเดลจะเทรนอัตโนมัติเวลา 03:00 น. (BKK)",
    },
    "predict.ml_collecting": {
        "en": "Data {n}/100 — {need} more needed",
        "my": "Data {n}/100 — {need} ခု ထပ်လိုပါသေးသည်",
        "th": "ข้อมูล {n}/100 — ต้องการอีก {need} จุด",
    },
    "predict.ml_note": {
        "en": "ℹ️ ML: {note}",
        "my": "ℹ️ ML: {note}",
        "th": "ℹ️ ML: {note}",
    },
    "predict.ml_header": {
        "en": "🤖 ML Predictions:",
        "my": "🤖 ML Predictions:",
        "th": "🤖 การพยากรณ์ ML:",
    },
    # Every UP/DOWN call carries this. The walk-forward bench (backtest.py)
    # has never found a horizon that beats the baseline, and a daily gate
    # passing on 30 days of data is not proof, so the label stays even then.
    "predict.experimental": {
        "en": "🧪 experimental, no proven edge",
        "my": "🧪 စမ်းသပ်ဆဲ၊ သက်သေပြနိုင်သော edge မရှိသေး",
        "th": "🧪 ทดลอง ยังไม่มี edge ที่พิสูจน์ได้",
    },
    "predict.ml_hidden": {
        "en": "ℹ️ ML forecasts are hidden until a model beats a coin-flip on data it has not seen",
        "my": "ℹ️ မမြင်ဖူးသော data ပေါ်တွင် coin-flip ထက် သာသည့် model မရှိမချင်း ML ခန့်မှန်းချက်များကို မပြပါ",
        "th": "ℹ️ ซ่อนการพยากรณ์ ML ไว้จนกว่าจะมีโมเดลที่ทำได้ดีกว่าการเดาสุ่มบนข้อมูลที่ไม่เคยเห็น",
    },
    "predict.no_edge_note": {
        "en": "  ⚠️ No model beats a coin-flip out-of-sample — ML is noise here.",
        "my": "  ⚠️ No model beats a coin-flip out-of-sample — ML is noise here.",
        "th": "  ⚠️ ไม่มีโมเดลใดชนะการเดาสุ่มนอกกลุ่มตัวอย่าง — ML เป็น noise",
    },
    "predict.live_hit_rate": {
        "en": "🎯 Live hit-rate: {parts}",
        "my": "🎯 Live hit-rate: {parts}",
        "th": "🎯 ความแม่นยำจริง: {parts}",
    },
    "predict.tech_signal": {
        "en": "🎯 TA (1h): {signal} (score: {score})",
        "my": "🎯 TA (1h): {signal} (score: {score})",
        "th": "🎯 TA (1 ชม.): {signal} (คะแนน: {score})",
    },
    # What followed the current reading in the stored history, graded like the
    # ML models (predictor.ta_track_record). "up" readings count higher
    # prices, "down" readings lower ones.
    "predict.ta_track_up": {
        "en": "📐 Last {days}d after {signal}: higher {h}h later in {hits}/{n} cases ({rate}%) vs {base}% after any hour {verdict}",
        "my": "📐 လွန်ခဲ့သော {days} ရက်: {signal} ပြပြီး {h} နာရီအကြာ ဈေးမြင့်သွားတာ {hits}/{n} ကြိမ် ({rate}%)၊ ပုံမှန်အချိန် {base}% {verdict}",
        "th": "📐 {days} วันที่ผ่านมา หลัง {signal}: อีก {h} ชม. ราคาสูงขึ้น {hits}/{n} ครั้ง ({rate}%) เทียบกับ {base}% ของทุกชั่วโมง {verdict}",
    },
    "predict.ta_track_down": {
        "en": "📐 Last {days}d after {signal}: lower {h}h later in {hits}/{n} cases ({rate}%) vs {base}% after any hour {verdict}",
        "my": "📐 လွန်ခဲ့သော {days} ရက်: {signal} ပြပြီး {h} နာရီအကြာ ဈေးနိမ့်သွားတာ {hits}/{n} ကြိမ် ({rate}%)၊ ပုံမှန်အချိန် {base}% {verdict}",
        "th": "📐 {days} วันที่ผ่านมา หลัง {signal}: อีก {h} ชม. ราคาต่ำลง {hits}/{n} ครั้ง ({rate}%) เทียบกับ {base}% ของทุกชั่วโมง {verdict}",
    },
    "predict.ta_track_none": {
        "en": "📐 Last {days}d: no {signal} readings to check yet",
        "my": "📐 လွန်ခဲ့သော {days} ရက်: စစ်ဆေးရန် {signal} မရှိသေးပါ",
        "th": "📐 {days} วันที่ผ่านมา: ยังไม่มี {signal} ให้ตรวจสอบ",
    },

    # The expected-range forecast (rangecast.py). A band, centred on today's
    # price, that the close `h` hours from now should land in `cov`% of the
    # time. It says nothing about direction.
    "range.line": {
        "en": "\n📏 Next {h}h likely range ({cov}%): {low} – {high} (±{pct}%)",
        "my": "\n📏 နောက် {h} နာရီ ဖြစ်နိုင်ခြေရှိသော ဈေးအပိုင်းအခြား ({cov}%): {low} – {high} (±{pct}%)",
        "th": "\n📏 ช่วงราคาที่น่าจะเป็นใน {h} ชม. ข้างหน้า ({cov}%): {low} – {high} (±{pct}%)",
    },
    "range.track": {
        "en": "\n   Held {inside}/{n} times so far ({rate}%), aiming for {cov}%",
        "my": "\n   ယခုထိ အပိုင်းအခြားအတွင်း ရှိခဲ့တာ {inside}/{n} ကြိမ် ({rate}%)၊ ရည်မှန်းချက် {cov}%",
        "th": "\n   ที่ผ่านมาราคาอยู่ในช่วง {inside}/{n} ครั้ง ({rate}%) เป้าหมาย {cov}%",
    },

    # The trend-aware range: the two sides measured apart, from past
    # moments in the same 7-day trend. {up}/{down} are percent from today.
    "range.line_trend": {
        "en": "\n📏 Next {h}h likely range ({cov}%): {low} – {high} (+{up}% / −{down}%, {trend})",
        "my": "\n📏 နောက် {h} နာရီ ဖြစ်နိုင်ခြေရှိသော ဈေးအပိုင်းအခြား ({cov}%): {low} – {high} (+{up}% / −{down}%၊ {trend})",
        "th": "\n📏 ช่วงราคาที่น่าจะเป็นใน {h} ชม. ข้างหน้า ({cov}%): {low} – {high} (+{up}% / −{down}%, {trend})",
    },
    "range.trend_up": {
        "en": "7-day uptrend",
        "my": "၇ ရက် အတက်လမ်းကြောင်း",
        "th": "แนวโน้มขาขึ้น 7 วัน",
    },
    "range.trend_down": {
        "en": "7-day downtrend",
        "my": "၇ ရက် အကျလမ်းကြောင်း",
        "th": "แนวโน้มขาลง 7 วัน",
    },
    "range.trend_side": {
        "en": "7-day sideways",
        "my": "၇ ရက် ဘေးတိုက်",
        "th": "แนวโน้มทรงตัว 7 วัน",
    },

    # The 1-week and 1/3/6-month ranges (longrange.py), from daily closes.
    # {held} is the share of past bands that held in the nightly replay.
    "longrange.header": {
        "en": "📐 <b>Longer-term likely ranges</b> (aim {cov}%)",
        "my": "📐 <b>ရေရှည် ဖြစ်နိုင်ခြေရှိသော ဈေးအပိုင်းအခြား</b> (ရည်မှန်းချက် {cov}%)",
        "th": "📐 <b>ช่วงราคาที่น่าจะเป็นระยะยาว</b> (เป้าหมาย {cov}%)",
    },
    "longrange.line": {
        "en": "  {label}: {low} – {high} (−{down}% / +{up}%) · held {held}% in tests",
        "my": "  {label}: {low} – {high} (−{down}% / +{up}%) · စမ်းသပ်မှုတွင် {held}% မှန်ခဲ့",
        "th": "  {label}: {low} – {high} (−{down}% / +{up}%) · ทดสอบย้อนหลังอยู่ในช่วง {held}%",
    },
    "longrange.1w": {"en": "1 week", "my": "၁ ပတ်", "th": "1 สัปดาห์"},
    "longrange.1m": {"en": "1 month", "my": "၁ လ", "th": "1 เดือน"},
    "longrange.3m": {"en": "3 months", "my": "၃ လ", "th": "3 เดือน"},
    "longrange.6m": {"en": "6 months", "my": "၆ လ", "th": "6 เดือน"},
    # 🏪: the same band on the 96.5% bar price per baht-weight, from the
    # baht calibration (gold priced in baht has its own spread of moves).
    "longrange.bar": {
        "en": "     🏪 Bar {low} – {high} per baht-weight (−{down}% / +{up}%) · held {held}%",
        "my": "     🏪 ဆိုင်ဈေး (၁ ဘတ်ချိန်) {low} – {high} (−{down}% / +{up}%) · {held}% မှန်ခဲ့",
        "th": "     🏪 ทองแท่ง {low} – {high} ต่อบาท (−{down}% / +{up}%) · ทดสอบ {held}%",
    },
    "longrange.bar_note": {
        "en": "   🏪 = 96.5% bar from spot, before the shop's buy/sell spread",
        "my": "   🏪 = spot ဈေးကနေ တွက်ထားတဲ့ 96.5% ရွှေတုံးဈေး (ဆိုင်ရဲ့ အဝယ်/အရောင်း ကွာဟချက် မပါ)",
        "th": "   🏪 = ทองแท่ง 96.5% คำนวณจาก spot ยังไม่รวมส่วนต่างรับซื้อ/ขายออกของร้าน",
    },
    # The weekly band's own live record: Sundays' bands graded a week on.
    "longrange.live": {
        "en": " · live {inside}/{n}",
        "my": " · live မှာ {inside}/{n} ကြိမ် မှန်",
        "th": " · ใช้จริง {inside}/{n} ครั้ง",
    },
    "longrange.week_header": {
        "en": "📐 <b>Next week's likely range</b> ({cov}%)",
        "my": "📐 <b>နောက်တစ်ပတ် ဖြစ်နိုင်ခြေရှိသော ဈေးအပိုင်းအခြား</b> ({cov}%)",
        "th": "📐 <b>ช่วงราคาที่น่าจะเป็นสัปดาห์หน้า</b> ({cov}%)",
    },
    "longrange.week_line": {
        "en": "  {low} – {high} (−{down}% / +{up}%)",
        "my": "  {low} – {high} (−{down}% / +{up}%)",
        "th": "  {low} – {high} (−{down}% / +{up}%)",
    },
    "longrange.tested": {
        "en": "   Held {held}% in tests",
        "my": "   စမ်းသပ်မှုတွင် {held}% မှန်ခဲ့",
        "th": "   ทดสอบย้อนหลังอยู่ในช่วง {held}%",
    },
    # The weekly alert lines (ALERT_LEVEL band) on the Sunday recap, and the
    # alert sent when spot passes one. {rate} is the replayed touch rate.
    "longrange.alert_lines": {
        "en": "   🚨 Alert if gold passes {low} or {high} (reached in ~{rate}% of weeks)",
        "my": "   🚨 {low} အောက် ဒါမှမဟုတ် {high} အထက် ရောက်ရင် alert ပို့မယ် (အပတ် ~{rate}% မှာသာ ရောက်ခဲ့)",
        "th": "   🚨 แจ้งเตือนถ้าราคาผ่าน {low} หรือ {high} (เคยไปถึงราว {rate}% ของสัปดาห์)",
    },
    "longrange.break_up": {
        "en": ("📐 <b>Gold passed this week's upper alert line</b> ⬆️\n"
               "{price}/oz is above {line}, set on Sunday. Gold got that far up in about "
               "{rate}% of weeks since {since}. Sunday's 80% range: {low} – {high}.\n"
               "<i>How far it has come, not where it goes next.</i>"),
        "my": ("📐 <b>ရွှေဈေးက ဒီအပတ် အပေါ် alert line ကို ကျော်သွားပါပြီ</b> ⬆️\n"
               "{price}/oz က တနင်္ဂနွေက သတ်မှတ်ထားတဲ့ {line} ထက် မြင့်နေပါတယ်။ {since} ကစပြီး "
               "အပတ် {rate}% လောက်မှာသာ ဒီလောက်ထိ တက်ခဲ့ပါတယ်။ တနင်္ဂနွေက 80% range: {low} – {high}\n"
               "<i>ဘယ်လောက် ရောက်လာပြီလဲ ပြတာပါ၊ နောက် ဘယ်ကို သွားမလဲ မဟုတ်ပါ။</i>"),
        "th": ("📐 <b>ทองผ่านเส้นแจ้งเตือนด้านบนของสัปดาห์นี้</b> ⬆️\n"
               "{price}/oz สูงกว่า {line} ที่ตั้งไว้วันอาทิตย์ ตั้งแต่ปี {since} ทองขึ้นไปถึงระดับนี้ราว "
               "{rate}% ของสัปดาห์ ช่วง 80% ของวันอาทิตย์: {low} – {high}\n"
               "<i>บอกว่ามาไกลแค่ไหน ไม่ใช่ว่าจะไปทางไหนต่อ</i>"),
    },
    "longrange.break_down": {
        "en": ("📐 <b>Gold passed this week's lower alert line</b> ⬇️\n"
               "{price}/oz is below {line}, set on Sunday. Gold got that far down in about "
               "{rate}% of weeks since {since}. Sunday's 80% range: {low} – {high}.\n"
               "<i>How far it has come, not where it goes next.</i>"),
        "my": ("📐 <b>ရွှေဈေးက ဒီအပတ် အောက် alert line ကို ကျော်သွားပါပြီ</b> ⬇️\n"
               "{price}/oz က တနင်္ဂနွေက သတ်မှတ်ထားတဲ့ {line} ထက် နိမ့်နေပါတယ်။ {since} ကစပြီး "
               "အပတ် {rate}% လောက်မှာသာ ဒီလောက်ထိ ကျခဲ့ပါတယ်။ တနင်္ဂနွေက 80% range: {low} – {high}\n"
               "<i>ဘယ်လောက် ရောက်လာပြီလဲ ပြတာပါ၊ နောက် ဘယ်ကို သွားမလဲ မဟုတ်ပါ။</i>"),
        "th": ("📐 <b>ทองผ่านเส้นแจ้งเตือนด้านล่างของสัปดาห์นี้</b> ⬇️\n"
               "{price}/oz ต่ำกว่า {line} ที่ตั้งไว้วันอาทิตย์ ตั้งแต่ปี {since} ทองลงไปถึงระดับนี้ราว "
               "{rate}% ของสัปดาห์ ช่วง 80% ของวันอาทิตย์: {low} – {high}\n"
               "<i>บอกว่ามาไกลแค่ไหน ไม่ใช่ว่าจะไปทางไหนต่อ</i>"),
    },
    # /alert: where the target sits against the 1-week to 6-month ranges.
    "longrange.alert_inside": {
        "en": "📐 For scale: {price} is inside the {label} 80% range ({low} – {high})",
        "my": "📐 နှိုင်းယှဉ်ရန်: {price} က {label} 80% range ({low} – {high}) အတွင်းမှာ ရှိပါတယ်",
        "th": "📐 เทียบให้เห็นภาพ: {price} อยู่ในช่วง 80% ของ {label} ({low} – {high})",
    },
    "longrange.alert_beyond": {
        "en": "📐 For scale: {price} is beyond even the {label} 80% range ({low} – {high}), so it needs an unusually big move",
        "my": "📐 နှိုင်းယှဉ်ရန်: {price} က {label} 80% range ({low} – {high}) ရဲ့ အပြင်မှာတောင် ရှိလို့ ပုံမှန်ထက် အများကြီး လှုပ်မှ ရောက်နိုင်ပါတယ်",
        "th": "📐 เทียบให้เห็นภาพ: {price} อยู่นอกช่วง 80% ของ {label} ({low} – {high}) ต้องเคลื่อนไหวมากผิดปกติจึงจะถึง",
    },
    "longrange.footer": {
        "en": "   From gold's daily moves, tested since {since}. A range, not a direction.",
        "my": "   ရွှေဈေး နေ့စဉ် လှုပ်ခဲ့ပုံကို အခြေခံပြီး {since} ကစ စမ်းသပ်ထားတာပါ။ ဈေးအပိုင်းအခြားသာ ဖြစ်ပြီး တက်/ကျ ခန့်မှန်းချက် မဟုတ်ပါ။",
        "th": "   อิงจากการเคลื่อนไหวรายวันของราคาทอง ทดสอบตั้งแต่ปี {since} เป็นช่วงราคา ไม่ใช่ทิศทาง",
    },

    # ── /chart ──────────────────────────────────────────────────
    "chart.no_data": {
        "en": "📊 Collecting data — not enough history for a chart yet",
        "my": "📊 Data collecting — not enough history for a chart yet",
        "th": "📊 กำลังเก็บข้อมูล — ยังไม่พอสำหรับสร้างกราฟ",
    },
    "chart.unavailable": {
        "en": "⚠️ Chart service unavailable — please try again shortly",
        "my": "⚠️ Chart service unavailable — ခဏနေ ပြန်စမ်းပါ",
        "th": "⚠️ บริการกราฟใช้งานไม่ได้ — ลองใหม่อีกสักครู่",
    },
    "chart.caption": {
        "en": ("📊 <b>Gold Price {days}-Day Chart</b>\n"
               "💰 Now: {now}/g{usd} | {arrow} {change:+.2f}%\n"
               "⬆️ High: {high} | ⬇️ Low: {low}"),
        "my": ("📊 <b>ရွှေဈေး {days}-Day Chart</b>\n"
               "💰 Now: {now}/g{usd} | {arrow} {change:+.2f}%\n"
               "⬆️ High: {high} | ⬇️ Low: {low}"),
        "th": ("📊 <b>กราฟราคาทอง {days} วัน</b>\n"
               "💰 ตอนนี้: {now}/g{usd} | {arrow} {change:+.2f}%\n"
               "⬆️ สูงสุด: {high} | ⬇️ ต่ำสุด: {low}"),
    },

    # ── /macro ──────────────────────────────────────────────────
    "macro.unavailable": {
        "en": "⚠️ Could not fetch macro data — please try again shortly",
        "my": "⚠️ Macro data ယူမရပါ — ခဏနေ ပြန်စမ်းပါ",
        "th": "⚠️ ดึงข้อมูล macro ไม่สำเร็จ — ลองใหม่อีกสักครู่",
    },
    "macro.footer": {
        "en": "ℹ️ Gold drivers — context only, not a forecast",
        "my": "ℹ️ Gold drivers — context only, not a forecast",
        "th": "ℹ️ ปัจจัยขับเคลื่อนราคาทอง — เป็นบริบทเท่านั้น ไม่ใช่การพยากรณ์",
    },
    "macro.year_high": {
        "en": "  📍 {name} is at a 1-year high",
        "my": "  📍 {name} သည် ၁ နှစ်အတွင်း အမြင့်ဆုံး ဖြစ်နေသည်",
        "th": "  📍 {name} อยู่ที่จุดสูงสุดในรอบ 1 ปี",
    },
    "macro.year_low": {
        "en": "  📍 {name} is at a 1-year low",
        "my": "  📍 {name} သည် ၁ နှစ်အတွင်း အနိမ့်ဆုံး ဖြစ်နေသည်",
        "th": "  📍 {name} อยู่ที่จุดต่ำสุดในรอบ 1 ปี",
    },
    "macro.above_pct": {
        "en": "  📍 {name} is higher than on {pct}% of days in the past year",
        "my": "  📍 {name} သည် လွန်ခဲ့သော ၁ နှစ်၏ ရက်ပေါင်း {pct}% ထက် မြင့်နေသည်",
        "th": "  📍 {name} สูงกว่า {pct}% ของวันในรอบปีที่ผ่านมา",
    },
    "macro.below_pct": {
        "en": "  📍 {name} is lower than on {pct}% of days in the past year",
        "my": "  📍 {name} သည် လွန်ခဲ့သော ၁ နှစ်၏ ရက်ပေါင်း {pct}% ထက် နိမ့်နေသည်",
        "th": "  📍 {name} ต่ำกว่า {pct}% ของวันในรอบปีที่ผ่านมา",
    },
    "macro.title": {
        "en": "🌍 <b>Macro &amp; Fear</b>",
        "my": "🌍 <b>Macro &amp; Fear</b>",
        "th": "🌍 <b>Macro &amp; ความกลัว</b>",
    },
    "macro.fear": {
        "en": "  🌡 Fear: {score}/100 ({label})",
        "my": "  🌡 Fear: {score}/100 ({label})",
        "th": "  🌡 ความกลัว: {score}/100 ({label})",
    },
    "macro.bias": {
        "en": "  🧭 Gold bias: {bias}",
        "my": "  🧭 Gold bias: {bias}",
        "th": "  🧭 แนวโน้มทอง: {bias}",
    },
    "macro.fear.calm": {"en": "Calm", "my": "Calm", "th": "สงบ"},
    "macro.fear.normal": {"en": "Normal", "my": "Normal", "th": "ปกติ"},
    "macro.fear.elevated": {"en": "Elevated", "my": "Elevated", "th": "สูงขึ้น"},
    "macro.fear.high": {"en": "High fear", "my": "High fear", "th": "กลัวมาก"},
    "macro.fear.na": {"en": "n/a", "my": "n/a", "th": "ไม่มีข้อมูล"},
    "macro.bias.tailwind": {
        "en": "tailwind (dollar/yields easing)",
        "my": "tailwind (dollar/yields easing)",
        "th": "หนุน (ดอลลาร์/ผลตอบแทนอ่อนลง)",
    },
    "macro.bias.headwind": {
        "en": "headwind (dollar/yields rising)",
        "my": "headwind (dollar/yields rising)",
        "th": "กดดัน (ดอลลาร์/ผลตอบแทนสูงขึ้น)",
    },
    "macro.bias.mixed": {"en": "mixed", "my": "mixed", "th": "ผสม"},

    # ── /bought and /sold ───────────────────────────────────────
    "bought.usage": {
        "en": ("📝 Usage: <code>/bought 5000</code>\n"
               "5000 = amount you spent (THB)"),
        "my": ("📝 Usage: <code>/bought 5000</code>\n"
               "5000 = ဝယ်ယူသည့် ငွေပမာဏ (THB)"),
        "th": ("📝 วิธีใช้: <code>/bought 5000</code>\n"
               "5000 = จำนวนเงินที่ซื้อ (THB)"),
    },
    "bought.ok": {
        "en": ("✅ <b>Purchase logged!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💵 Amount: {amount}\n"
               "💰 Price: {price}/gram\n"
               "⚖️ Gold: {grams:.4f} grams\n"
               "📅 {when}"),
        "my": ("✅ <b>ဝယ်ယူမှု မှတ်တမ်းတင်ပြီး!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💵 ပမာဏ: {amount}\n"
               "💰 ဈေးနှုန်း: {price}/gram\n"
               "⚖️ ရွှေ: {grams:.4f} grams\n"
               "📅 {when}"),
        "th": ("✅ <b>บันทึกการซื้อแล้ว!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💵 จำนวนเงิน: {amount}\n"
               "💰 ราคา: {price}/กรัม\n"
               "⚖️ ทอง: {grams:.4f} กรัม\n"
               "📅 {when}"),
    },
    "sold.usage": {
        "en": ("📝 Usage: <code>/sold 5000</code>\n"
               "5000 = amount you sold for (THB)"),
        "my": ("📝 Usage: <code>/sold 5000</code>\n"
               "5000 = ရောင်းချသည့် ငွေပမာဏ (THB)"),
        "th": ("📝 วิธีใช้: <code>/sold 5000</code>\n"
               "5000 = จำนวนเงินที่ขายได้ (THB)"),
    },
    "sold.not_enough": {
        "en": "⚠️ Not enough gold — your portfolio holds less than that",
        "my": "⚠️ ရွှေ မလုံလောက်ပါ — portfolio ထဲမှာ ရွှေအနည်းငယ်သာ ရှိပါသည်",
        "th": "⚠️ ทองไม่พอ — พอร์ตของคุณมีน้อยกว่านั้น",
    },
    "entry.would_oversell": {
        "en": ("⚠️ That would leave a sale with no gold behind it — "
               "check /portfolio first"),
        "my": ("⚠️ ဒီပြောင်းလဲမှုက ရောင်းချမှုတစ်ခုကို ရွှေမရှိဘဲ ကျန်ခဲ့စေပါမည် — "
               "/portfolio အရင်စစ်ပါ"),
        "th": ("⚠️ การแก้ไขนี้จะทำให้มีรายการขายที่ไม่มีทองรองรับ — "
               "ตรวจ /portfolio ก่อน"),
    },
    "sold.ok": {
        "en": ("✅ <b>Sale logged!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💵 Amount: {amount}\n"
               "💰 Price: {price}/gram\n"
               "⚖️ Gold: {grams:.4f} grams\n"
               "📅 {when}"),
        "my": ("✅ <b>ရောင်းချမှု မှတ်တမ်းတင်ပြီး!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💵 ပမာဏ: {amount}\n"
               "💰 ဈေးနှုန်း: {price}/gram\n"
               "⚖️ ရွှေ: {grams:.4f} grams\n"
               "📅 {when}"),
        "th": ("✅ <b>บันทึกการขายแล้ว!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💵 จำนวนเงิน: {amount}\n"
               "💰 ราคา: {price}/กรัม\n"
               "⚖️ ทอง: {grams:.4f} กรัม\n"
               "📅 {when}"),
    },

    # ── /edit and /delete ───────────────────────────────────────
    "edit.usage": {
        "en": ("📝 Usage: <code>/edit 3 6000</code>\n"
               "3 = entry number (see /portfolio)\n"
               "6000 = corrected amount (THB)"),
        "my": ("📝 Usage: <code>/edit 3 6000</code>\n"
               "3 = entry နံပါတ် (/portfolio မှာ ကြည့်ပါ)\n"
               "6000 = ပြင်ဆင်လိုသည့် ပမာဏ (THB)"),
        "th": ("📝 วิธีใช้: <code>/edit 3 6000</code>\n"
               "3 = หมายเลขรายการ (ดูที่ /portfolio)\n"
               "6000 = จำนวนเงินที่แก้ไข (THB)"),
    },
    "edit.numbers": {
        "en": "⚠️ /edit &lt;number&gt; &lt;amount&gt; — both must be numeric",
        "my": "⚠️ /edit &lt;နံပါတ်&gt; &lt;ပမာဏ&gt; — ဂဏန်းဖြစ်ရပါမည်",
        "th": "⚠️ /edit &lt;หมายเลข&gt; &lt;จำนวนเงิน&gt; — ต้องเป็นตัวเลข",
    },
    "edit.not_found": {
        "en": "⚠️ Entry #{index} not found — check /portfolio for numbers",
        "my": "⚠️ Entry #{index} မရှိပါ — /portfolio မှာ နံပါတ်ကြည့်ပါ",
        "th": "⚠️ ไม่พบรายการ #{index} — ดูหมายเลขที่ /portfolio",
    },
    "edit.ok": {
        "en": ("✏️ <b>Entry #{index} updated!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "📋 Type: {type}\n"
               "💵 Amount: {amount}\n"
               "💰 Price: {price}/gram\n"
               "⚖️ Gold: {grams:.4f} grams"),
        "my": ("✏️ <b>Entry #{index} ပြင်ဆင်ပြီး!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "📋 Type: {type}\n"
               "💵 ပမာဏ: {amount}\n"
               "💰 ဈေးနှုန်း: {price}/gram\n"
               "⚖️ ရွှေ: {grams:.4f} grams"),
        "th": ("✏️ <b>แก้ไขรายการ #{index} แล้ว!</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "📋 ประเภท: {type}\n"
               "💵 จำนวนเงิน: {amount}\n"
               "💰 ราคา: {price}/กรัม\n"
               "⚖️ ทอง: {grams:.4f} กรัม"),
    },
    "delete.usage": {
        "en": ("📝 Usage: <code>/delete 3</code>\n"
               "3 = entry number to remove"),
        "my": ("📝 Usage: <code>/delete 3</code>\n"
               "3 = ဖျက်လိုသည့် entry နံပါတ်"),
        "th": ("📝 วิธีใช้: <code>/delete 3</code>\n"
               "3 = หมายเลขรายการที่ต้องการลบ"),
    },
    "delete.not_found": {
        "en": "⚠️ Entry #{index} not found",
        "my": "⚠️ Entry #{index} မရှိပါ",
        "th": "⚠️ ไม่พบรายการ #{index}",
    },
    "delete.ok": {
        "en": ("🗑 <b>Entry #{index} deleted!</b>\n"
               "📋 {type}: {amount} @ {price}/g"),
        "my": ("🗑 <b>Entry #{index} ဖျက်ပြီး!</b>\n"
               "📋 {type}: {amount} @ {price}/g"),
        "th": ("🗑 <b>ลบรายการ #{index} แล้ว!</b>\n"
               "📋 {type}: {amount} @ {price}/g"),
    },
    "entry.buy": {"en": "BUY", "my": "ဝယ်ယူ", "th": "ซื้อ"},
    "entry.sell": {"en": "SELL", "my": "ရောင်းချ", "th": "ขาย"},

    # ── /portfolio ──────────────────────────────────────────────
    "portfolio.empty": {
        "en": ("📂 No entries yet\n"
               "Use: <code>/bought 5000</code> to log a purchase\n"
               "Use: <code>/sold 3000</code> to log a sale"),
        "my": ("📂 မှတ်တမ်း မရှိသေးပါ\n"
               "Use: <code>/bought 5000</code> to log a purchase\n"
               "Use: <code>/sold 3000</code> to log a sale"),
        "th": ("📂 ยังไม่มีรายการ\n"
               "ใช้: <code>/bought 5000</code> เพื่อบันทึกการซื้อ\n"
               "ใช้: <code>/sold 3000</code> เพื่อบันทึกการขาย"),
    },
    "portfolio.header": {
        "en": "📊 <b>Gold Portfolio</b>",
        "my": "📊 <b>ရွှေ Portfolio</b>",
        "th": "📊 <b>พอร์ตทองคำ</b>",
    },
    "portfolio.counts": {
        "en": "📦 Buys: {buys} | Sells: {sells}",
        "my": "📦 Buys: {buys} | Sells: {sells}",
        "th": "📦 ซื้อ: {buys} | ขาย: {sells}",
    },
    "portfolio.invested": {
        "en": "💵 Invested: {value}",
        "my": "💵 Invested: {value}",
        "th": "💵 เงินลงทุน: {value}",
    },
    "portfolio.holdings": {
        "en": "⚖️ Holdings: {grams:.4f} grams",
        "my": "⚖️ Holdings: {grams:.4f} grams",
        "th": "⚖️ ถือครอง: {grams:.4f} กรัม",
    },
    "portfolio.avg_cost": {
        "en": "📈 Avg buy cost: {value}/gram",
        "my": "📈 Avg buy cost: {value}/gram",
        "th": "📈 ต้นทุนเฉลี่ย: {value}/กรัม",
    },
    "portfolio.skipped_rows": {
        "en": ("⚠️ Left out of these figures — cannot be read: {rows}\n"
               "Fix or remove them with /edit or /delete"),
        "my": ("⚠️ ဒီကိန်းဂဏန်းတွေထဲ မထည့်ထားပါ — ဖတ်လို့မရသော entry: {rows}\n"
               "/edit သို့မဟုတ် /delete ဖြင့် ပြင်ပါ"),
        "th": ("⚠️ ไม่ได้นำมาคิดในตัวเลขนี้ — อ่านรายการไม่ได้: {rows}\n"
               "แก้หรือลบด้วย /edit หรือ /delete"),
    },
    "portfolio.unreadable_entry": {
        "en": "unreadable entry — left out of the totals",
        "my": "ဖတ်လို့မရသော entry — စုစုပေါင်းထဲ မထည့်ထားပါ",
        "th": "รายการที่อ่านไม่ได้ — ไม่ได้นำมาคิดในยอดรวม",
    },
    "portfolio.current_price": {
        "en": "💰 Current price: {value}/gram{usd}",
        "my": "💰 Current price: {value}/gram{usd}",
        "th": "💰 ราคาปัจจุบัน: {value}/กรัม{usd}",
    },
    "portfolio.current_value": {
        "en": "💎 Current value: {value}",
        "my": "💎 Current value: {value}",
        "th": "💎 มูลค่าปัจจุบัน: {value}",
    },
    "portfolio.realized": {
        "en": "{emoji} Realized P&amp;L: {value}",
        "my": "{emoji} Realized P&amp;L: {value}",
        "th": "{emoji} กำไร/ขาดทุนที่รับรู้แล้ว: {value}",
    },
    "portfolio.unrealized": {
        "en": "{emoji} Unrealized P&amp;L: {value}",
        "my": "{emoji} Unrealized P&amp;L: {value}",
        "th": "{emoji} กำไร/ขาดทุนที่ยังไม่รับรู้: {value}",
    },
    "portfolio.total": {
        "en": "{emoji} <b>Total P&amp;L: {value} ({pct:+.2f}%)</b>",
        "my": "{emoji} <b>Total P&amp;L: {value} ({pct:+.2f}%)</b>",
        "th": "{emoji} <b>กำไร/ขาดทุนรวม: {value} ({pct:+.2f}%)</b>",
    },
    "portfolio.recent": {
        "en": "\n📝 <b>Recent entries:</b>",
        "my": "\n📝 <b>Recent entries:</b>",
        "th": "\n📝 <b>รายการล่าสุด:</b>",
    },

    # ── /history ────────────────────────────────────────────────
    "history.header": {
        "en": "📊 <b>Gold Price — {days}-Day History</b>",
        "my": "📊 <b>ရွှေဈေး {days}-Day History</b>",
        "th": "📊 <b>ประวัติราคาทอง {days} วัน</b>",
    },

    # ── /setthreshold and /setrisethreshold ─────────────────────
    "threshold.usage_drop": {
        "en": "Usage: <code>/setthreshold 0.5</code>",
        "my": "Usage: <code>/setthreshold 0.5</code>",
        "th": "วิธีใช้: <code>/setthreshold 0.5</code>",
    },
    "threshold.usage_rise": {
        "en": "Usage: <code>/setrisethreshold 0.5</code>",
        "my": "Usage: <code>/setrisethreshold 0.5</code>",
        "th": "วิธีใช้: <code>/setrisethreshold 0.5</code>",
    },
    "threshold.range": {
        "en": "⚠️ Must be between 0.1 and 10",
        "my": "⚠️ 0.1 — 10 ကြား ဖြစ်ရပါမည်",
        "th": "⚠️ ต้องอยู่ระหว่าง 0.1 — 10",
    },
    "threshold.drop_ok": {
        "en": ("✅ Drop alert threshold → <b>{val}%</b>\n"
               "🟡 L1: ≥{l1:g}% | 🟠 L2: ≥{l2:g}% | 🔴 L3: ≥{l3:g}%\n"
               "🔴🔴 L4: ≥{l4:g}% | 🚨 L5: ≥{l5:g}%"),
        "my": ("✅ Drop alert threshold → <b>{val}%</b>\n"
               "🟡 L1: ≥{l1:g}% | 🟠 L2: ≥{l2:g}% | 🔴 L3: ≥{l3:g}%\n"
               "🔴🔴 L4: ≥{l4:g}% | 🚨 L5: ≥{l5:g}%"),
        "th": ("✅ เกณฑ์แจ้งเตือนราคาลง → <b>{val}%</b>\n"
               "🟡 L1: ≥{l1:g}% | 🟠 L2: ≥{l2:g}% | 🔴 L3: ≥{l3:g}%\n"
               "🔴🔴 L4: ≥{l4:g}% | 🚨 L5: ≥{l5:g}%"),
    },
    "threshold.rise_ok": {
        "en": ("✅ Rise alert threshold → <b>{val}%</b>\n"
               "🟢 L1: ≥{l1:g}% | 🟢🟢 L2: ≥{l2:g}% | 🟣 L3: ≥{l3:g}%\n"
               "🟣🟣 L4: ≥{l4:g}% | 🚀 L5: ≥{l5:g}%"),
        "my": ("✅ Rise alert threshold → <b>{val}%</b>\n"
               "🟢 L1: ≥{l1:g}% | 🟢🟢 L2: ≥{l2:g}% | 🟣 L3: ≥{l3:g}%\n"
               "🟣🟣 L4: ≥{l4:g}% | 🚀 L5: ≥{l5:g}%"),
        "th": ("✅ เกณฑ์แจ้งเตือนราคาขึ้น → <b>{val}%</b>\n"
               "🟢 L1: ≥{l1:g}% | 🟢🟢 L2: ≥{l2:g}% | 🟣 L3: ≥{l3:g}%\n"
               "🟣🟣 L4: ≥{l4:g}% | 🚀 L5: ≥{l5:g}%"),
    },

    # ── /alert, /alerts, /delalert ──────────────────────────────
    "alert.usage": {
        "en": ("📝 Usage — targets are USD per ounce:\n"
               "<code>/alert above 3500</code> — tell me when spot reaches $3,500/oz\n"
               "<code>/alert below 3200</code> — tell me when it drops under $3,200/oz\n"
               "📋 /alerts — see the alerts you have set"),
        "my": ("📝 Usage — target က USD/oz ဖြစ်ပါသည်:\n"
               "<code>/alert above 3500</code> — spot $3,500/oz ရောက်ရင် အကြောင်းကြားပါ\n"
               "<code>/alert below 3200</code> — spot $3,200/oz အောက်ကျရင် အကြောင်းကြားပါ\n"
               "📋 /alerts — သတ်မှတ်ထားသော alerts ကြည့်ပါ"),
        "th": ("📝 วิธีใช้ — ตั้งเป็น USD ต่อออนซ์:\n"
               "<code>/alert above 3500</code> — แจ้งเมื่อ spot ถึง $3,500/oz\n"
               "<code>/alert below 3200</code> — แจ้งเมื่อ spot ต่ำกว่า $3,200/oz\n"
               "📋 /alerts — ดูการแจ้งเตือนที่ตั้งไว้"),
    },
    "alert.price_positive": {
        "en": "⚠️ Price must be greater than 0",
        "my": "⚠️ ဈေးနှုန်း 0 ထက်ကြီးရပါမည်",
        "th": "⚠️ ราคาต้องมากกว่า 0",
    },
    "alert.must_be_above": {
        "en": "⚠️ Must be higher than the current spot {price}/oz (above alert)",
        "my": "⚠️ လက်ရှိ spot {price}/oz ထက် မြင့်ရပါမည် (above alert)",
        "th": "⚠️ ต้องสูงกว่า spot ปัจจุบัน {price}/oz (above alert)",
    },
    "alert.must_be_below": {
        "en": "⚠️ Must be lower than the current spot {price}/oz (below alert)",
        "my": "⚠️ လက်ရှိ spot {price}/oz ထက် နိမ့်ရပါမည် (below alert)",
        "th": "⚠️ ต้องต่ำกว่า spot ปัจจุบัน {price}/oz (below alert)",
    },
    "alert.limit": {
        "en": "⚠️ You can have at most {max} alerts — remove one with /delalert first",
        "my": "⚠️ Alert {max} ခုထက် မပိုနိုင်ပါ — /delalert ဖြင့် အရင်ဖျက်ပါ",
        "th": "⚠️ ตั้งได้สูงสุด {max} รายการ — ลบด้วย /delalert ก่อน",
    },
    "alert.ok_above": {
        "en": ("✅ <b>Alert set!</b>\n"
               "⬆️ I will tell you when spot reaches {price}/oz\n"
               "ℹ️ One-shot — it is removed automatically after it fires"),
        "my": ("✅ <b>Alert သတ်မှတ်ပြီး!</b>\n"
               "⬆️ Spot {price}/oz ရောက်ရင် အကြောင်းကြားပါမည်\n"
               "ℹ️ တစ်ကြိမ်သာ — fire ပြီးရင် auto ဖျက်ပါမည်"),
        "th": ("✅ <b>ตั้งการแจ้งเตือนแล้ว!</b>\n"
               "⬆️ จะแจ้งเมื่อ spot ถึง {price}/oz\n"
               "ℹ️ ครั้งเดียว — จะถูกลบอัตโนมัติหลังแจ้ง"),
    },
    "alert.ok_below": {
        "en": ("✅ <b>Alert set!</b>\n"
               "⬇️ I will tell you when spot drops under {price}/oz\n"
               "ℹ️ One-shot — it is removed automatically after it fires"),
        "my": ("✅ <b>Alert သတ်မှတ်ပြီး!</b>\n"
               "⬇️ Spot {price}/oz အောက်ကျရင် အကြောင်းကြားပါမည်\n"
               "ℹ️ တစ်ကြိမ်သာ — fire ပြီးရင် auto ဖျက်ပါမည်"),
        "th": ("✅ <b>ตั้งการแจ้งเตือนแล้ว!</b>\n"
               "⬇️ จะแจ้งเมื่อ spot ต่ำกว่า {price}/oz\n"
               "ℹ️ ครั้งเดียว — จะถูกลบอัตโนมัติหลังแจ้ง"),
    },
    "alerts.empty": {
        "en": ("📂 No alerts yet\n"
               "Use: <code>/alert above 3500</code> or <code>/alert below 3200</code>"),
        "my": ("📂 Alert မရှိသေးပါ\n"
               "Use: <code>/alert above 3500</code> or <code>/alert below 3200</code>"),
        "th": ("📂 ยังไม่มีการแจ้งเตือน\n"
               "ใช้: <code>/alert above 3500</code> หรือ <code>/alert below 3200</code>"),
    },
    "alerts.header": {
        "en": "🎯 <b>Your Price Alerts</b>",
        "my": "🎯 <b>သင့် Price Alerts</b>",
        "th": "🎯 <b>การแจ้งเตือนราคาของคุณ</b>",
    },
    "alerts.delete_hint": {
        "en": "🗑 Remove with: <code>/delalert 1</code>",
        "my": "🗑 ဖျက်ရန်: <code>/delalert 1</code>",
        "th": "🗑 ลบด้วย: <code>/delalert 1</code>",
    },
    "delalert.usage": {
        "en": "📝 Usage: <code>/delalert 1</code> (see numbers in /alerts)",
        "my": "📝 Usage: <code>/delalert 1</code> (/alerts မှာ နံပါတ်ကြည့်ပါ)",
        "th": "📝 วิธีใช้: <code>/delalert 1</code> (ดูหมายเลขที่ /alerts)",
    },
    "delalert.not_found": {
        "en": "⚠️ Alert #{index} not found — check /alerts",
        "my": "⚠️ Alert #{index} မရှိပါ — /alerts မှာ ကြည့်ပါ",
        "th": "⚠️ ไม่พบการแจ้งเตือน #{index} — ดูที่ /alerts",
    },
    "delalert.ok": {
        "en": "🗑 Alert removed: {dir} {price}",
        "my": "🗑 Alert ဖျက်ပြီး: {dir} {price}",
        "th": "🗑 ลบการแจ้งเตือนแล้ว: {dir} {price}",
    },

    # ── /signal, /long, /short, /trades, /close (tradeplan.py) ──
    "trade.long": {"en": "🟢 LONG", "my": "🟢 LONG (အတက်)", "th": "🟢 LONG (ขาขึ้น)"},
    "trade.short": {"en": "🔴 SHORT", "my": "🔴 SHORT (အကျ)", "th": "🔴 SHORT (ขาลง)"},
    "trade.entry": {
        "en": "  ▶️ Entry: {price}",
        "my": "  ▶️ ဝင်ဈေး: {price}",
        "th": "  ▶️ เข้า: {price}",
    },
    "signal.header": {
        "en": "🎯 <b>Long / Short TP &amp; SL</b>\n🌍 Spot: {price}/oz",
        "my": "🎯 <b>Long / Short TP &amp; SL</b>\n🌍 Spot: {price}/oz",
        "th": "🎯 <b>Long / Short TP &amp; SL</b>\n🌍 Spot: {price}/oz",
    },
    "signal.need_data": {
        "en": "⏳ Not enough price history yet to size a stop",
        "my": "⏳ SL တွက်ရန် ဈေးနှုန်းမှတ်တမ်း မလုံလောက်သေးပါ",
        "th": "⏳ ข้อมูลราคายังไม่พอสำหรับคำนวณ SL",
    },
    "signal.closed": {
        "en": "🔒 The market is closed. It can open at a different price",
        "my": "🔒 ဈေးကွက် ပိတ်ထားပါသည်။ ပြန်ဖွင့်ချိန် ဈေးကွာနိုင်ပါသည်",
        "th": "🔒 ตลาดปิดอยู่ ราคาเปิดอาจต่างจากนี้",
    },
    "signal.side": {
        "en": "🧪 Signal: <b>{side}</b> (following the current move)",
        "my": "🧪 Signal: <b>{side}</b> (လက်ရှိ ဈေးသွားရာဘက်)",
        "th": "🧪 สัญญาณ: <b>{side}</b> (ตามทิศทางปัจจุบัน)",
    },
    "signal.no_side": {
        "en": "🧪 Signal: none now, the price has no clear move",
        "my": "🧪 Signal: ယခု မရှိပါ၊ ဈေးက ဘက်မရွေးသေးပါ",
        "th": "🧪 สัญญาณ: ยังไม่มี ราคายังไม่เลือกทิศทาง",
    },
    "signal.caveat": {
        "en": ("⚠️ Experimental, SL:TP = 1:{ratio}. It won {won}% of {n} trades in a 2-year "
               "replay, about break-even for this ratio: no proven edge"),
        "my": ("⚠️ စမ်းသပ်ဆဲ၊ SL:TP = 1:{ratio}။ ၂ နှစ်စာ ပြန်စစ်ရာ trade {n} ခုတွင် {won}% နိုင်သည်။ "
               "ဤ ratio အတွက် အရင်းကျေရုံခန့်သာဖြစ်ပြီး အမြတ်ရမည်ဟု သက်သေမပြနိုင်သေးပါ"),
        "th": ("⚠️ ทดลอง SL:TP = 1:{ratio} ย้อนหลัง 2 ปีชนะ {won}% จาก {n} ครั้ง "
               "ใกล้จุดคุ้มทุนของอัตราส่วนนี้ ยังไม่พิสูจน์ว่าได้เปรียบ"),
    },
    "signal.live": {
        "en": "📒 Live signal record: won {won} of {n}, total {r}R",
        "my": "📒 Signal live မှတ်တမ်း: {n} ခုတွင် {won} ခုနိုင်၊ စုစုပေါင်း {r}R",
        "th": "📒 สถิติสัญญาณจริง: ชนะ {won} จาก {n} รวม {r}R",
    },
    "signal.live_none": {
        "en": "📒 Live signal record: no closed trades yet",
        "my": "📒 Signal live မှတ်တမ်း: ပိတ်ပြီး trade မရှိသေးပါ",
        "th": "📒 สถิติสัญญาณจริง: ยังไม่มีรายการที่ปิด",
    },
    "signal.lot": {
        "en": "💵 0.01 lot (1 oz) loses about {risk} at the SL. Size yours: <code>/lot 1000 1</code>",
        "my": "💵 0.01 lot (1 oz) ဆိုလျှင် SL ထိပါက {risk} ခန့် ရှုံးမည်။ Lot တွက်ရန်: <code>/lot 1000 1</code>",
        "th": "💵 0.01 lot (1 oz) ขาดทุนประมาณ {risk} เมื่อถึง SL คำนวณ lot: <code>/lot 1000 1</code>",
    },
    "signal.rates": {
        "en": ("📊 2-year replay, target reached before the SL:\n"
               "  LONG: TP1 {long1}% · TP2 {long2}%\n"
               "  SHORT: TP1 {short1}% · TP2 {short2}%"),
        "my": ("📊 ၂ နှစ်စာ ပြန်စစ်ချက်၊ SL မထိမီ TP ရောက်နှုန်း:\n"
               "  LONG: TP1 {long1}% · TP2 {long2}%\n"
               "  SHORT: TP1 {short1}% · TP2 {short2}%"),
        "th": ("📊 ย้อนหลัง 2 ปี ถึง TP ก่อน SL:\n"
               "  LONG: TP1 {long1}% · TP2 {long2}%\n"
               "  SHORT: TP1 {short1}% · TP2 {short2}%"),
    },
    "signal.footer": {
        "en": ("ℹ️ The SL is one normal day's move away. For reference, not advice.\n"
               "👉 /long or /short: I will tell you when TP or SL is reached"),
        "my": ("ℹ️ SL အကွာအဝေး = ပုံမှန် တစ်ရက်စာ ဈေးလှုပ်ရှားမှု။ ကိုးကားရန်သာ၊ အကြံပေးချက် မဟုတ်ပါ။\n"
               "👉 /long သို့မဟုတ် /short: TP / SL ရောက်လျှင် အကြောင်းကြားပါမည်"),
        "th": ("ℹ️ SL ห่างเท่าการเคลื่อนไหวปกติหนึ่งวัน ใช้อ้างอิง ไม่ใช่คำแนะนำ\n"
               "👉 /long หรือ /short: จะแจ้งเมื่อถึง TP หรือ SL"),
    },
    "signal.new": {
        "en": "🧪 <b>New signal: {side}</b> (experimental) · SL:TP 1:{ratio}\n{levels}",
        "my": "🧪 <b>Signal အသစ်: {side}</b> (စမ်းသပ်ဆဲ) · SL:TP 1:{ratio}\n{levels}",
        "th": "🧪 <b>สัญญาณใหม่: {side}</b> (ทดลอง) · SL:TP 1:{ratio}\n{levels}",
    },
    "signal.tag": {
        "en": "🧪 Signal trade (experimental)",
        "my": "🧪 Signal trade (စမ်းသပ်ဆဲ)",
        "th": "🧪 รายการตามสัญญาณ (ทดลอง)",
    },
    "lot.usage": {
        "en": ("📝 Usage:\n"
               "<code>/lot 1000 1</code> a $1,000 account risking 1%, with the /signal SL\n"
               "<code>/lot 1000 1 4010 3980</code> the same with your own entry and SL"),
        "my": ("📝 Usage:\n"
               "<code>/lot 1000 1</code> account $1,000၊ risk 1%၊ /signal ၏ SL ဖြင့်\n"
               "<code>/lot 1000 1 4010 3980</code> ကိုယ်ပိုင် ဝင်ဈေးနှင့် SL ဖြင့်"),
        "th": ("📝 วิธีใช้:\n"
               "<code>/lot 1000 1</code> พอร์ต $1,000 เสี่ยง 1% ใช้ SL จาก /signal\n"
               "<code>/lot 1000 1 4010 3980</code> ใช้ราคาเข้าและ SL ของคุณ"),
    },
    "lot.header": {
        "en": "🧮 <b>Lot size</b>",
        "my": "🧮 <b>Lot size တွက်ချက်မှု</b>",
        "th": "🧮 <b>คำนวณขนาด Lot</b>",
    },
    "lot.risk": {
        "en": "💼 {balance} × {pct}% = {budget} at risk",
        "my": "💼 {balance} × {pct}% = အများဆုံး ရှုံးခံနိုင်ငွေ {budget}",
        "th": "💼 {balance} × {pct}% = เสี่ยงได้ {budget}",
    },
    "lot.distance": {
        "en": "🛑 SL distance: {distance}/oz",
        "my": "🛑 SL အကွာအဝေး: {distance}/oz",
        "th": "🛑 ระยะ SL: {distance}/oz",
    },
    "lot.distance_auto": {
        "en": "🛑 SL distance: {distance}/oz (from /signal)",
        "my": "🛑 SL အကွာအဝေး: {distance}/oz (/signal မှ)",
        "th": "🛑 ระยะ SL: {distance}/oz (จาก /signal)",
    },
    "lot.result": {
        "en": "✅ <b>{lots} lot</b> ({oz} oz), losing about {loss} at the SL",
        "my": "✅ <b>{lots} lot</b> ({oz} oz)၊ SL ထိလျှင် {loss} ခန့် ရှုံးမည်",
        "th": "✅ <b>{lots} lot</b> ({oz} oz) ขาดทุนประมาณ {loss} เมื่อถึง SL",
    },
    "lot.value": {
        "en": "📦 Position value {value}, {leverage}× your account",
        "my": "📦 Position တန်ဖိုး {value}၊ account ၏ {leverage} ဆ",
        "th": "📦 มูลค่าสถานะ {value} เท่ากับ {leverage} เท่าของพอร์ต",
    },
    "lot.too_small": {
        "en": ("⚠️ Even 0.01 lot would lose {loss} at this SL, {pct}% of the account. "
               "That is over your limit: skip the trade, or use a smaller contract"),
        "my": ("⚠️ 0.01 lot ဖြင့်ပင် ဤ SL တွင် {loss} (account ၏ {pct}%) ရှုံးမည်။ "
               "သတ်မှတ်ထားသော risk ထက် များသဖြင့် မဝင်ပါနှင့်၊ သို့မဟုတ် contract အသေးကို သုံးပါ"),
        "th": ("⚠️ แม้ 0.01 lot ก็จะขาดทุน {loss} ที่ SL นี้ คิดเป็น {pct}% ของพอร์ต "
               "เกินที่ตั้งไว้ ควรข้ามไป หรือใช้สัญญาขนาดเล็กกว่า"),
    },
    "lot.footer": {
        "en": "ℹ️ 1 lot = 100 oz; check your broker's contract. Spread and gaps can add to the loss",
        "my": "ℹ️ 1 lot = 100 oz ဖြင့် တွက်ထားသည်၊ broker ၏ contract ကို စစ်ပါ။ Spread နှင့် ဈေးကွာဟမှုကြောင့် ပိုရှုံးနိုင်သည်",
        "th": "ℹ️ 1 lot = 100 oz โปรดตรวจสัญญาของโบรกเกอร์ สเปรดและช่องว่างราคาอาจทำให้ขาดทุนมากกว่านี้",
    },
    "trade.usage": {
        "en": ("📝 Usage, prices in USD/oz:\n"
               "<code>/long</code> enter at spot, TP and SL worked out for you\n"
               "<code>/long 4010</code> your own entry\n"
               "<code>/long 4010 3980 4070</code> entry, SL, TP\n"
               "<code>/short</code> works the same way"),
        "my": ("📝 Usage, ဈေးများက USD/oz ဖြစ်ပါသည်:\n"
               "<code>/long</code> လက်ရှိ spot ဖြင့်ဝင်၊ TP / SL ကို bot က တွက်ပေးမည်\n"
               "<code>/long 4010</code> ကိုယ့်ဝင်ဈေးဖြင့်\n"
               "<code>/long 4010 3980 4070</code> ဝင်ဈေး၊ SL၊ TP\n"
               "<code>/short</code> လည်း အတူတူပါ"),
        "th": ("📝 วิธีใช้ ราคาเป็น USD/oz:\n"
               "<code>/long</code> เข้าที่ spot บอทคำนวณ TP / SL ให้\n"
               "<code>/long 4010</code> ราคาเข้าของคุณ\n"
               "<code>/long 4010 3980 4070</code> ราคาเข้า, SL, TP\n"
               "<code>/short</code> ใช้แบบเดียวกัน"),
    },
    "trade.too_far": {
        "en": "⚠️ That is too far from spot ({price}/oz). Check the numbers",
        "my": "⚠️ Spot ({price}/oz) နှင့် အလွန်ကွာနေပါသည်။ ဂဏန်းများ ပြန်စစ်ပါ",
        "th": "⚠️ ห่างจาก spot ({price}/oz) มากเกินไป กรุณาตรวจตัวเลข",
    },
    "trade.order_long": {
        "en": "⚠️ For a LONG: SL below the entry, TP above it",
        "my": "⚠️ LONG အတွက် SL က ဝင်ဈေးအောက်၊ TP က ဝင်ဈေးအထက် ဖြစ်ရပါမည်",
        "th": "⚠️ LONG: SL ต้องต่ำกว่าราคาเข้า และ TP ต้องสูงกว่า",
    },
    "trade.order_short": {
        "en": "⚠️ For a SHORT: SL above the entry, TP below it",
        "my": "⚠️ SHORT အတွက် SL က ဝင်ဈေးအထက်၊ TP က ဝင်ဈေးအောက် ဖြစ်ရပါမည်",
        "th": "⚠️ SHORT: SL ต้องสูงกว่าราคาเข้า และ TP ต้องต่ำกว่า",
    },
    "trade.already_past": {
        "en": "⚠️ Spot ({price}/oz) is already past the SL or TP of this trade",
        "my": "⚠️ Spot ({price}/oz) သည် ဤ trade ၏ SL သို့မဟုတ် TP ကို ကျော်နေပြီ ဖြစ်ပါသည်",
        "th": "⚠️ Spot ({price}/oz) เลย SL หรือ TP ของรายการนี้แล้ว",
    },
    "trade.limit": {
        "en": "⚠️ You can follow at most {max} trades. Close one with /close first",
        "my": "⚠️ Trade {max} ခုထက် မပိုနိုင်ပါ။ /close ဖြင့် အရင်ပိတ်ပါ",
        "th": "⚠️ ติดตามได้สูงสุด {max} รายการ ปิดด้วย /close ก่อน",
    },
    "trade.not_saved": {
        "en": "⚠️ Could not save it, nothing changed. Please try again",
        "my": "⚠️ သိမ်းမရပါ၊ ဘာမှ မပြောင်းပါ။ ထပ်ကြိုးစားပါ",
        "th": "⚠️ บันทึกไม่สำเร็จ ไม่มีอะไรเปลี่ยน กรุณาลองอีกครั้ง",
    },
    "trade.opened": {
        "en": ("✅ <b>Following {side}</b>\n{levels}\n"
               "🔔 I check about every 5 minutes and will tell you at TP / SL.\n"
               "⚠️ This is not a real order. Set the SL at your broker too"),
        "my": ("✅ <b>{side} ကို စောင့်ကြည့်နေပါပြီ</b>\n{levels}\n"
               "🔔 ၅ မိနစ်ခန့်တစ်ကြိမ် စစ်ပြီး TP / SL ရောက်လျှင် အကြောင်းကြားပါမည်။\n"
               "⚠️ ဒါက order အစစ် မဟုတ်ပါ။ Broker မှာလည်း SL ထားပါ"),
        "th": ("✅ <b>กำลังติดตาม {side}</b>\n{levels}\n"
               "🔔 ตรวจทุกประมาณ 5 นาที และจะแจ้งเมื่อถึง TP / SL\n"
               "⚠️ นี่ไม่ใช่คำสั่งซื้อขายจริง กรุณาตั้ง SL ที่โบรกเกอร์ด้วย"),
    },
    "trade.event_tp1": {
        "en": ("🎯 <b>TP1 reached</b> · {side}\n"
               "Entry {entry} → TP1 {at} ({pnl}/oz, {r}R)\n"
               "🌍 Spot: {price}/oz\n"
               "Still following to TP2 {tp2}, SL {sl}"),
        "my": ("🎯 <b>TP1 ရောက်ပါပြီ</b> · {side}\n"
               "ဝင်ဈေး {entry} → TP1 {at} ({pnl}/oz, {r}R)\n"
               "🌍 Spot: {price}/oz\n"
               "TP2 {tp2}၊ SL {sl} အထိ ဆက်စောင့်ကြည့်နေပါမည်"),
        "th": ("🎯 <b>ถึง TP1</b> · {side}\n"
               "เข้า {entry} → TP1 {at} ({pnl}/oz, {r}R)\n"
               "🌍 Spot: {price}/oz\n"
               "ติดตามต่อถึง TP2 {tp2}, SL {sl}"),
    },
    "trade.event_tp": {
        "en": ("🏁 <b>Target reached</b> · {side}\n"
               "Entry {entry} → {at} ({pnl}/oz, {r}R)\n🌍 Spot: {price}/oz"),
        "my": ("🏁 <b>TP ရောက်ပါပြီ</b> · {side}\n"
               "ဝင်ဈေး {entry} → {at} ({pnl}/oz, {r}R)\n🌍 Spot: {price}/oz"),
        "th": ("🏁 <b>ถึงเป้าหมาย TP</b> · {side}\n"
               "เข้า {entry} → {at} ({pnl}/oz, {r}R)\n🌍 Spot: {price}/oz"),
    },
    "trade.event_sl": {
        "en": ("🛑 <b>SL reached</b> · {side}\n"
               "Entry {entry} → {at} ({pnl}/oz, {r}R)\n🌍 Spot: {price}/oz"),
        "my": ("🛑 <b>SL ထိပါပြီ</b> · {side}\n"
               "ဝင်ဈေး {entry} → {at} ({pnl}/oz, {r}R)\n🌍 Spot: {price}/oz"),
        "th": ("🛑 <b>ถึง SL</b> · {side}\n"
               "เข้า {entry} → {at} ({pnl}/oz, {r}R)\n🌍 Spot: {price}/oz"),
    },
    "trade.event_time": {
        "en": ("⌛ <b>Closed after 7 days</b> · {side}\n"
               "Entry {entry} → {at} ({pnl}/oz, {r}R)"),
        "my": ("⌛ <b>၇ ရက်ပြည့်၍ ပိတ်ပါသည်</b> · {side}\n"
               "ဝင်ဈေး {entry} → {at} ({pnl}/oz, {r}R)"),
        "th": ("⌛ <b>ปิดหลังครบ 7 วัน</b> · {side}\n"
               "เข้า {entry} → {at} ({pnl}/oz, {r}R)"),
    },
    "trade.event_manual": {
        "en": ("✅ <b>Trade closed</b> · {side}\n"
               "Entry {entry} → {at} ({pnl}/oz, {r}R)"),
        "my": ("✅ <b>Trade ပိတ်ပြီး</b> · {side}\n"
               "ဝင်ဈေး {entry} → {at} ({pnl}/oz, {r}R)"),
        "th": ("✅ <b>ปิดรายการแล้ว</b> · {side}\n"
               "เข้า {entry} → {at} ({pnl}/oz, {r}R)"),
    },
    "trades.empty": {
        "en": "📂 No trades yet. See the levels with /signal, start with /long or /short",
        "my": "📂 Trade မရှိသေးပါ။ /signal ဖြင့် အဆင့်များကြည့်ပြီး /long သို့မဟုတ် /short ဖြင့် စပါ",
        "th": "📂 ยังไม่มีรายการ ดูระดับราคาที่ /signal แล้วเริ่มด้วย /long หรือ /short",
    },
    "trades.header": {
        "en": "📒 <b>Your trades</b>",
        "my": "📒 <b>သင့် trades</b>",
        "th": "📒 <b>รายการของคุณ</b>",
    },
    "trades.now": {
        "en": "  💵 Now: {pnl}/oz ({r}R)",
        "my": "  💵 ယခု: {pnl}/oz ({r}R)",
        "th": "  💵 ตอนนี้: {pnl}/oz ({r}R)",
    },
    "trades.record": {
        "en": "📊 Closed: won {won} of {n}, total {r}R (1R = the risk to the SL)",
        "my": "📊 ပိတ်ပြီး: {n} ခုတွင် {won} ခုနိုင်၊ စုစုပေါင်း {r}R (1R = SL အထိ ရှုံးနိုင်သည့်ပမာဏ)",
        "th": "📊 ปิดแล้ว: ชนะ {won} จาก {n} รวม {r}R (1R = ความเสี่ยงถึง SL)",
    },
    "trades.hint": {
        "en": "✋ Close one at spot: <code>/close 1</code>",
        "my": "✋ လက်ရှိ spot ဖြင့် ပိတ်ရန်: <code>/close 1</code>",
        "th": "✋ ปิดที่ราคา spot: <code>/close 1</code>",
    },
    "close.usage": {
        "en": "📝 Usage: <code>/close 1</code> (see numbers in /trades)",
        "my": "📝 Usage: <code>/close 1</code> (/trades မှာ နံပါတ်ကြည့်ပါ)",
        "th": "📝 วิธีใช้: <code>/close 1</code> (ดูหมายเลขที่ /trades)",
    },
    "close.not_found": {
        "en": "⚠️ Trade #{index} not found. Check /trades",
        "my": "⚠️ Trade #{index} မရှိပါ။ /trades မှာ ကြည့်ပါ",
        "th": "⚠️ ไม่พบรายการ #{index} ดูที่ /trades",
    },

    # ── /subscribe and /unsubscribe ─────────────────────────────
    "subscribe.owner": {
        "en": "✅ You are the bot owner — you always receive alerts",
        "my": "✅ သင်က bot owner ဖြစ်ပါတယ် — အမြဲတမ်း alerts ရရှိပါတယ်",
        "th": "✅ คุณคือเจ้าของบอท — จะได้รับการแจ้งเตือนเสมอ",
    },
    "subscribe.ok": {
        "en": ("✅ <b>Subscribed!</b>\n"
               "🌅 Morning gold price\n"
               "🌙 Evening summary\n"
               "📊 Price alerts\n"
               "━━━━━━━━━━━━━━━\n"
               "Send /unsubscribe to stop"),
        "my": ("✅ <b>Subscribe လုပ်ပြီးပါပြီ!</b>\n"
               "🌅 မနက်ခင်း ရွှေဈေး\n"
               "🌙 ညနေ အနှစ်ချုပ်\n"
               "📊 ဈေးနှုန်း alerts\n"
               "━━━━━━━━━━━━━━━\n"
               "ရပ်ချင်ရင် /unsubscribe ရိုက်ပါ"),
        "th": ("✅ <b>สมัครรับข้อมูลแล้ว!</b>\n"
               "🌅 ราคาทองตอนเช้า\n"
               "🌙 สรุปตอนเย็น\n"
               "📊 แจ้งเตือนราคา\n"
               "━━━━━━━━━━━━━━━\n"
               "พิมพ์ /unsubscribe เพื่อหยุด"),
    },
    "subscribe.already": {
        "en": "ℹ️ Already subscribed — use /unsubscribe to stop",
        "my": "ℹ️ Subscribe ဖြစ်ပြီးသားပါ — /unsubscribe နဲ့ ရပ်နိုင်ပါတယ်",
        "th": "ℹ️ สมัครไว้แล้ว — ใช้ /unsubscribe เพื่อหยุด",
    },
    "unsubscribe.owner": {
        "en": "ℹ️ You are the bot owner — you cannot unsubscribe",
        "my": "ℹ️ သင်က bot owner ဖြစ်ပါတယ် — unsubscribe လုပ်လို့မရပါ",
        "th": "ℹ️ คุณคือเจ้าของบอท — ยกเลิกไม่ได้",
    },
    "unsubscribe.ok": {
        "en": "👋 Unsubscribed — no more alerts will be sent",
        "my": "👋 Unsubscribe လုပ်ပြီးပါပြီ — alerts ပို့တော့မှာ မဟုတ်ပါ",
        "th": "👋 ยกเลิกแล้ว — จะไม่ส่งการแจ้งเตือนอีก",
    },
    "unsubscribe.not_subscribed": {
        "en": "ℹ️ You are not subscribed — send /subscribe to start",
        "my": "ℹ️ Subscribe မလုပ်ရသေးပါ — /subscribe နဲ့ စတင်ပါ",
        "th": "ℹ️ คุณยังไม่ได้สมัคร — พิมพ์ /subscribe เพื่อเริ่ม",
    },

    # ── /settings, /mute, /quiet ────────────────────────────────
    "settings.header": {
        "en": "⚙️ <b>Notification Settings</b>",
        "my": "⚙️ <b>Notification Settings</b>",
        "th": "⚙️ <b>ตั้งค่าการแจ้งเตือน</b>",
    },
    "settings.morning": {"en": "🌅 Morning", "my": "🌅 Morning", "th": "🌅 ตอนเช้า"},
    "settings.evening": {"en": "🌙 Evening", "my": "🌙 Evening", "th": "🌙 ตอนเย็น"},
    "settings.alerts": {"en": "📊 Price alerts", "my": "📊 Price alerts", "th": "📊 แจ้งเตือนราคา"},
    "settings.on": {"en": "🔔 ON", "my": "🔔 ON", "th": "🔔 เปิด"},
    "settings.off": {"en": "🔕 OFF", "my": "🔕 OFF", "th": "🔕 ปิด"},
    "settings.quiet": {
        "en": "  🤫 Quiet hours: {value}",
        "my": "  🤫 Quiet hours: {value}",
        "th": "  🤫 ช่วงเวลาเงียบ: {value}",
    },
    "settings.language": {
        "en": "  🌐 Language: {value}",
        "my": "  🌐 Language: {value}",
        "th": "  🌐 ภาษา: {value}",
    },
    "settings.hints": {
        "en": ("🔕 <code>/mute morning|evening|alerts</code>\n"
               "🔔 <code>/unmute morning|evening|alerts</code>\n"
               "🤫 <code>/quiet 22-7</code> | <code>/quiet off</code>\n"
               "🌐 <code>/lang en|my|th</code>"),
        "my": ("🔕 <code>/mute morning|evening|alerts</code>\n"
               "🔔 <code>/unmute morning|evening|alerts</code>\n"
               "🤫 <code>/quiet 22-7</code> | <code>/quiet off</code>\n"
               "🌐 <code>/lang en|my|th</code>"),
        "th": ("🔕 <code>/mute morning|evening|alerts</code>\n"
               "🔔 <code>/unmute morning|evening|alerts</code>\n"
               "🤫 <code>/quiet 22-7</code> | <code>/quiet off</code>\n"
               "🌐 <code>/lang en|my|th</code>"),
    },
    "mute.usage": {
        "en": "📝 Usage: <code>/{cmd} morning|evening|alerts</code>",
        "my": "📝 Usage: <code>/{cmd} morning|evening|alerts</code>",
        "th": "📝 วิธีใช้: <code>/{cmd} morning|evening|alerts</code>",
    },
    "mute.result": {
        "en": "{icon} {label} notifications: <b>{state}</b>",
        "my": "{icon} {label} notifications: <b>{state}</b>",
        "th": "{icon} การแจ้งเตือน {label}: <b>{state}</b>",
    },
    "mute.on": {"en": "ON", "my": "ON", "th": "เปิด"},
    "mute.off": {"en": "OFF", "my": "OFF", "th": "ปิด"},
    "quiet.off": {
        "en": "🔔 Quiet hours: <b>OFF</b> — notifications may arrive any time",
        "my": "🔔 Quiet hours: <b>OFF</b> — အချိန်မရွေး notifications ရပါမည်",
        "th": "🔔 ช่วงเวลาเงียบ: <b>ปิด</b> — รับการแจ้งเตือนได้ทุกเวลา",
    },
    "quiet.usage": {
        "en": ("📝 Usage: <code>/quiet 22-7</code> (BKK hours, silent 22:00–07:00)\n"
               "Turn off with: <code>/quiet off</code>"),
        "my": ("📝 Usage: <code>/quiet 22-7</code> (BKK နာရီ၊ 22:00–07:00 ဆိတ်ငြိမ်)\n"
               "ပိတ်ရန်: <code>/quiet off</code>"),
        "th": ("📝 วิธีใช้: <code>/quiet 22-7</code> (เวลากรุงเทพฯ เงียบ 22:00–07:00)\n"
               "ปิดด้วย: <code>/quiet off</code>"),
    },
    "quiet.ok": {
        "en": ("🤫 Quiet hours: <b>{spec}</b> (BKK)\n"
               "Broadcast notifications are held during this window\n"
               "ℹ️ Your /alert price alerts still come through"),
        "my": ("🤫 Quiet hours: <b>{spec}</b> (BKK)\n"
               "ဤအချိန်အတွင်း broadcast notifications မပို့ပါ\n"
               "ℹ️ /alert price alerts များက ဆက်ရပါမည်"),
        "th": ("🤫 ช่วงเวลาเงียบ: <b>{spec}</b> (เวลากรุงเทพฯ)\n"
               "จะไม่ส่งการแจ้งเตือนทั่วไปในช่วงนี้\n"
               "ℹ️ การแจ้งเตือนราคาจาก /alert ยังส่งตามปกติ"),
    },

    # ── /lang ───────────────────────────────────────────────────
    "lang.usage": {
        "en": ("🌐 <b>Language</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "Current: <b>{current}</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "<code>/lang en</code> — English\n"
               "<code>/lang my</code> — မြန်မာ\n"
               "<code>/lang th</code> — ไทย\n"
               "ℹ️ Applies to alerts and command replies"),
        "my": ("🌐 <b>ဘာသာစကား</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "လက်ရှိ: <b>{current}</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "<code>/lang en</code> — English\n"
               "<code>/lang my</code> — မြန်မာ\n"
               "<code>/lang th</code> — ไทย\n"
               "ℹ️ Alerts နှင့် command အဖြေများအတွက် အကျုံးဝင်ပါသည်"),
        "th": ("🌐 <b>ภาษา</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "ปัจจุบัน: <b>{current}</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "<code>/lang en</code> — English\n"
               "<code>/lang my</code> — မြန်မာ\n"
               "<code>/lang th</code> — ไทย\n"
               "ℹ️ มีผลกับการแจ้งเตือนและคำตอบของคำสั่ง"),
    },
    "lang.invalid": {
        "en": "⚠️ Unknown language: {choice}",
        "my": "⚠️ ဘာသာစကား မသိပါ: {choice}",
        "th": "⚠️ ไม่รู้จักภาษา: {choice}",
    },
    "lang.ok": {
        "en": ("✅ Language set to <b>{lang}</b>\n"
               "All alerts and replies will now be in English."),
        "my": ("✅ ဘာသာစကား <b>{lang}</b> သို့ ပြောင်းပြီးပါပြီ\n"
               "Alerts နှင့် အဖြေအားလုံး မြန်မာဘာသာဖြင့် ရရှိပါမည်။"),
        "th": ("✅ ตั้งภาษาเป็น <b>{lang}</b> แล้ว\n"
               "การแจ้งเตือนและคำตอบทั้งหมดจะเป็นภาษาไทย"),
    },

    # ── /help ───────────────────────────────────────────────────
    "help.text": {
        "en": ("🤖 <b>Gold Monitor Commands</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 /price — current gold price\n"
               "🔮 /predict — 4h/12h/24h outlook\n"
               "🎯 /signal — Long / Short entry, TP and SL levels\n"
               "🧮 /lot &lt;USD&gt; &lt;risk %&gt; — lot size for your risk\n"
               "📒 /long | /short — follow a trade, told at TP / SL\n"
               "📒 /trades — your trades | ✋ /close &lt;#&gt;\n"
               "📊 /chart [N] — N-day price chart (default 7)\n"
               "🎯 /alert above|below &lt;USD/oz&gt; — alert me at a spot level\n"
               "📋 /alerts — your alerts | 🗑 /delalert &lt;#&gt;\n"
               "🌍 /macro — DXY / US10Y / VIX + fear score\n"
               "📅 /events — upcoming FOMC / CPI / NFP releases\n"
               "📰 /news — recent gold headlines (context only)\n"
               "📝 /bought &lt;THB&gt; — log a purchase\n"
               "📝 /sold &lt;THB&gt; — log a sale\n"
               "✏️ /edit &lt;#&gt; &lt;THB&gt; — edit an entry\n"
               "🗑 /delete &lt;#&gt; — delete an entry\n"
               "📊 /portfolio — portfolio P&amp;L\n"
               "🩺 /status — bot health (owner)\n"
               "🗄 /backup — backup file of your data (owner)\n"
               "📈 /history [N] — N-day price history\n"
               "⚙️ /setthreshold N — change drop alert %\n"
               "📈 /setrisethreshold N — change rise alert %\n"
               "🔔 /subscribe — receive price alerts\n"
               "🔕 /unsubscribe — stop alerts\n"
               "⚙️ /settings — notifications (mute / quiet hours)\n"
               "🌐 /lang en|my|th — change language\n"
               "❓ /help — this menu\n"
               "━━━━━━━━━━━━━━━\n"
               "⚡ Instant replies via webhook"),
        "my": ("🤖 <b>Gold Monitor Commands</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 /price — လက်ရှိ ရွှေဈေး\n"
               "🔮 /predict — 4h/12h/24h ခန့်မှန်းချက်\n"
               "🎯 /signal — Long / Short ဝင်ဈေး၊ TP၊ SL\n"
               "🧮 /lot &lt;USD&gt; &lt;risk %&gt; — risk အလိုက် lot size တွက်ပါ\n"
               "📒 /long | /short — trade စောင့်ကြည့်၊ TP / SL ရောက်လျှင် အကြောင်းကြား\n"
               "📒 /trades — သင့် trades | ✋ /close &lt;#&gt;\n"
               "📊 /chart [N] — N-day ဈေး chart (default 7)\n"
               "🎯 /alert above|below &lt;USD/oz&gt; — spot ရောက်ရင် အကြောင်းကြားပါ\n"
               "📋 /alerts — သင့် alerts | 🗑 /delalert &lt;#&gt;\n"
               "🌍 /macro — DXY / US10Y / VIX + fear score\n"
               "📅 /events — လာမည့် FOMC / CPI / NFP ကြေညာချက်များ\n"
               "📰 /news — ရွှေဆိုင်ရာ သတင်းများ (အခြေအနေသိရန်သာ)\n"
               "📝 /bought &lt;THB&gt; — ဝယ်ယူမှု မှတ်ပါ\n"
               "📝 /sold &lt;THB&gt; — ရောင်းချမှု မှတ်ပါ\n"
               "✏️ /edit &lt;#&gt; &lt;THB&gt; — entry ပြင်ဆင်ပါ\n"
               "🗑 /delete &lt;#&gt; — entry ဖျက်ပါ\n"
               "📊 /portfolio — Portfolio P&amp;L\n"
               "🩺 /status — bot အခြေအနေ (owner)\n"
               "🗄 /backup — data backup file (owner)\n"
               "📈 /history [N] — N-day ဈေးသမိုင်း\n"
               "⚙️ /setthreshold N — Drop alert % ပြောင်းပါ\n"
               "📈 /setrisethreshold N — Rise alert % ပြောင်းပါ\n"
               "🔔 /subscribe — ဈေးနှုန်း alerts ရယူပါ\n"
               "🔕 /unsubscribe — alerts ရပ်ပါ\n"
               "⚙️ /settings — notification settings (mute / quiet hours)\n"
               "🌐 /lang en|my|th — ဘာသာစကား ပြောင်းပါ\n"
               "❓ /help — ဤ menu\n"
               "━━━━━━━━━━━━━━━\n"
               "⚡ Instant replies via webhook"),
        "th": ("🤖 <b>คำสั่ง Gold Monitor</b>\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 /price — ราคาทองปัจจุบัน\n"
               "🔮 /predict — แนวโน้ม 4h/12h/24h\n"
               "🎯 /signal — ราคาเข้า TP และ SL ของ Long / Short\n"
               "🧮 /lot &lt;USD&gt; &lt;risk %&gt; — คำนวณขนาด lot ตามความเสี่ยง\n"
               "📒 /long | /short — ติดตามรายการ แจ้งเมื่อถึง TP / SL\n"
               "📒 /trades — รายการของคุณ | ✋ /close &lt;#&gt;\n"
               "📊 /chart [N] — กราฟราคา N วัน (ค่าเริ่มต้น 7)\n"
               "🎯 /alert above|below &lt;USD/oz&gt; — แจ้งเตือนที่ระดับ spot ที่กำหนด\n"
               "📋 /alerts — การแจ้งเตือนของคุณ | 🗑 /delalert &lt;#&gt;\n"
               "🌍 /macro — DXY / US10Y / VIX + คะแนนความกลัว\n"
               "📅 /events — FOMC / CPI / NFP ที่กำลังจะประกาศ\n"
               "📰 /news — ข่าวทองล่าสุด (เป็นบริบทเท่านั้น)\n"
               "📝 /bought &lt;THB&gt; — บันทึกการซื้อ\n"
               "📝 /sold &lt;THB&gt; — บันทึกการขาย\n"
               "✏️ /edit &lt;#&gt; &lt;THB&gt; — แก้ไขรายการ\n"
               "🗑 /delete &lt;#&gt; — ลบรายการ\n"
               "📊 /portfolio — กำไร/ขาดทุนพอร์ต\n"
               "🩺 /status — สถานะบอท (เจ้าของ)\n"
               "🗄 /backup — ไฟล์สำรองข้อมูล (เจ้าของ)\n"
               "📈 /history [N] — ประวัติราคา N วัน\n"
               "⚙️ /setthreshold N — เปลี่ยน % แจ้งเตือนราคาลง\n"
               "📈 /setrisethreshold N — เปลี่ยน % แจ้งเตือนราคาขึ้น\n"
               "🔔 /subscribe — รับการแจ้งเตือนราคา\n"
               "🔕 /unsubscribe — หยุดการแจ้งเตือน\n"
               "⚙️ /settings — ตั้งค่าการแจ้งเตือน (mute / quiet hours)\n"
               "🌐 /lang en|my|th — เปลี่ยนภาษา\n"
               "❓ /help — เมนูนี้\n"
               "━━━━━━━━━━━━━━━\n"
               "⚡ ตอบทันทีผ่าน webhook"),
    },

    # ── Webhook health (owner-only operational alert) ───────────
    "webhook.broken_error": {
        "en": ("🛑 <b>Webhook is rejecting updates</b>\n"
               "Telegram says: <code>{error}</code>\n"
               "Pending: {pending}\n"
               "━━━━━━━━━━━━━━━\n"
               "Commands are NOT reaching the bot. The poller cannot take over "
               "while a webhook is registered.\n"
               "Fix: re-run <code>setup_webhook.py</code> with the same "
               "WEBHOOK_SECRET as Vercel, or delete the webhook "
               "(<code>--delete</code>) and re-enable the poller workflow."),
        "my": ("🛑 <b>Webhook က updates များ လက်မခံပါ</b>\n"
               "Telegram: <code>{error}</code>\n"
               "Pending: {pending}\n"
               "━━━━━━━━━━━━━━━\n"
               "Commands များ bot ဆီ မရောက်ပါ။ Webhook ရှိနေသရွေ့ poller က "
               "အစားထိုး၍ မရပါ။\n"
               "ဖြေရှင်းရန်: Vercel ရှိ WEBHOOK_SECRET အတိုင်း "
               "<code>setup_webhook.py</code> ပြန်run ပါ၊ သို့မဟုတ် webhook ကို "
               "<code>--delete</code> ဖြင့် ဖျက်ပြီး poller workflow ပြန်ဖွင့်ပါ။"),
        "th": ("🛑 <b>Webhook ปฏิเสธ update</b>\n"
               "Telegram แจ้ง: <code>{error}</code>\n"
               "ค้างอยู่: {pending}\n"
               "━━━━━━━━━━━━━━━\n"
               "คำสั่งไม่ถึงบอท และ poller ทำงานแทนไม่ได้ตราบใดที่ยังมี webhook\n"
               "แก้ไข: รัน <code>setup_webhook.py</code> ใหม่ด้วย WEBHOOK_SECRET "
               "เดียวกับ Vercel หรือลบ webhook (<code>--delete</code>) "
               "แล้วเปิด workflow poller อีกครั้ง"),
    },
    "monitor.feed_failover": {
        "en": ("🔀 <b>Price source switched</b>\n"
               "{frozen} is stuck at {price}/oz, so the bot is using {backup} ({alt}/oz) "
               "until it moves again"),
        "my": ("🔀 <b>Price source ပြောင်းလိုက်ပြီ</b>\n"
               "{frozen} က {price}/oz မှာ ရပ်နေလို့ ပြန်မလှုပ်မချင်း {backup} ({alt}/oz) ကို သုံးပါမည်"),
        "th": ("🔀 <b>เปลี่ยนแหล่งราคาแล้ว</b>\n"
               "{frozen} ค้างที่ {price}/oz บอทจึงใช้ {backup} ({alt}/oz) จนกว่าจะกลับมาขยับ"),
    },
    "monitor.feed_stuck": {
        "en": ("⚠️ <b>Spot has not moved for {hours}h of trading</b> ({price}/oz)\n"
               "The price source may be stuck — alerts and the TA reading stay "
               "frozen until it moves. A market holiday can also cause this."),
        "my": ("⚠️ <b>ဈေးကွက်ဖွင့်ချိန် {hours} နာရီကြာ spot ဈေး မပြောင်းပါ</b> ({price}/oz)\n"
               "Price source ရပ်နေခြင်း ဖြစ်နိုင်သည် — ဈေးပြန်မလှုပ်မချင်း alerts နှင့် "
               "TA reading ရပ်နေမည်။ ဈေးကွက် ပိတ်ရက်ကြောင့်လည်း ဖြစ်နိုင်သည်။"),
        "th": ("⚠️ <b>ราคา spot ไม่ขยับมา {hours} ชม. ของเวลาซื้อขาย</b> ({price}/oz)\n"
               "แหล่งราคาอาจค้าง — การแจ้งเตือนและ TA จะหยุดนิ่งจนกว่าราคาจะขยับ "
               "วันหยุดตลาดก็ทำให้เกิดได้"),
    },
    "webhook.broken_backlog": {
        "en": ("⚠️ <b>Webhook backlog building up</b>\n"
               "{pending} updates pending and not clearing.\n"
               "The endpoint may be down or timing out — check the Vercel logs."),
        "my": ("⚠️ <b>Webhook တွင် updates စုပုံနေသည်</b>\n"
               "{pending} ခု ကျန်နေပြီး မလျော့ပါ။\n"
               "Endpoint ပျက်နေခြင်း ဖြစ်နိုင်သည် — Vercel logs စစ်ပါ။"),
        "th": ("⚠️ <b>Webhook มี update ค้างสะสม</b>\n"
               "ค้างอยู่ {pending} รายการและไม่ลดลง\n"
               "endpoint อาจล่มหรือ timeout — ตรวจสอบ log ของ Vercel"),
    },

    # ── News headlines (context only — never a signal) ──────────
    "news.header": {
        "en": "📰 <b>Recent headlines</b>",
        "my": "📰 <b>လတ်တလော သတင်းခေါင်းစဉ်များ</b>",
        "th": "📰 <b>พาดหัวข่าวล่าสุด</b>",
    },
    "news.footer": {
        "en": "ℹ️ Headlines for context — the bot does not interpret them or trade on them",
        "my": "ℹ️ အခြေအနေ သိရှိရန်သာ — bot က ဤသတင်းများကို အဓိပ္ပာယ်ဖွင့်ခြင်း မရှိပါ",
        "th": "ℹ️ พาดหัวข่าวเพื่อเป็นบริบท — บอทไม่ตีความและไม่ใช้ตัดสินใจซื้อขาย",
    },
    "news.none": {
        "en": "📰 No recent gold-related headlines found.",
        "my": "📰 ရွှေနှင့် သက်ဆိုင်သော သတင်း မတွေ့ပါ။",
        "th": "📰 ไม่พบพาดหัวข่าวเกี่ยวกับทองล่าสุด",
    },
    "news.unavailable": {
        "en": "⚠️ News source unavailable — please try again shortly",
        "my": "⚠️ သတင်း ရင်းမြစ် ယူမရပါ — ခဏနေ ပြန်စမ်းပါ",
        "th": "⚠️ แหล่งข่าวใช้งานไม่ได้ — ลองใหม่อีกสักครู่",
    },

    # ── Market regime (volatility + driver divergence) ──────────
    "regime.vol_elevated": {
        "en": "⚡ Volatility {ratio}× normal — larger moves than usual",
        "my": "⚡ ဈေးလှုပ်ရှားမှု ပုံမှန်ထက် {ratio} ဆ — ပုံမှန်ထက် ကြီးမားသည်",
        "th": "⚡ ความผันผวน {ratio} เท่าของปกติ — ราคาขยับแรงกว่าปกติ",
    },
    "regime.vol_extreme": {
        "en": "🌪 Volatility {ratio}× normal — something is moving this market",
        "my": "🌪 ဈေးလှုပ်ရှားမှု ပုံမှန်ထက် {ratio} ဆ — တစ်ခုခု ဖြစ်နေသည်",
        "th": "🌪 ความผันผวน {ratio} เท่าของปกติ — มีบางอย่างกำลังขับเคลื่อนตลาด",
    },
    "regime.shock": {
        "en": "❗ Last move {move:+.2f}% — {sigma}σ vs its own baseline, worth checking the news",
        "my": "❗ နောက်ဆုံး ပြောင်းလဲမှု {move:+.2f}% — baseline ထက် {sigma}σ၊ သတင်း စစ်သင့်သည်",
        "th": "❗ การเปลี่ยนแปลงล่าสุด {move:+.2f}% — {sigma}σ เทียบค่าปกติ ควรเช็กข่าว",
    },
    "regime.div.safe_haven": {
        "en": "🛡 Gold rising against BOTH a stronger dollar and higher yields — safe-haven bid, not a rates move",
        "my": "🛡 ဒေါ်လာနှင့် yields နှစ်ခုလုံး တက်နေချိန် ရွှေတက် — safe-haven ဝယ်လိုအား၊ အတိုးနှုန်း အကြောင်း မဟုတ်",
        "th": "🛡 ทองขึ้นสวนทางทั้งดอลลาร์แข็งและผลตอบแทนสูงขึ้น — แรงซื้อสินทรัพย์ปลอดภัย ไม่ใช่เรื่องดอกเบี้ย",
    },
    "regime.div.liquidation": {
        "en": "🩸 Gold falling despite a weaker dollar and lower yields — looks like forced selling",
        "my": "🩸 ဒေါ်လာနှင့် yields ကျနေသော်လည်း ရွှေကျနေ — အတင်းရောင်းချမှု ဖြစ်နိုင်",
        "th": "🩸 ทองลงทั้งที่ดอลลาร์อ่อนและผลตอบแทนลดลง — น่าจะเป็นการเทขาย",
    },
    "regime.header": {
        "en": "🔍 <b>Market Regime</b>",
        "my": "🔍 <b>ဈေးကွက် အခြေအနေ</b>",
        "th": "🔍 <b>สภาวะตลาด</b>",
    },
    "regime.calm": {
        "en": "😴 Volatility {ratio}× normal — quiet market",
        "my": "😴 ဈေးလှုပ်ရှားမှု ပုံမှန်ထက် {ratio} ဆ — ငြိမ်သက်နေသည်",
        "th": "😴 ความผันผวน {ratio} เท่าของปกติ — ตลาดเงียบ",
    },
    "regime.normal": {
        "en": "🟢 Volatility {ratio}× normal",
        "my": "🟢 ဈေးလှုပ်ရှားမှု ပုံမှန်ထက် {ratio} ဆ",
        "th": "🟢 ความผันผวน {ratio} เท่าของปกติ",
    },
    "regime.unavailable": {
        "en": "📊 Collecting data — {have}/{need} points needed for a volatility baseline",
        "my": "📊 Data စုဆောင်းနေသည် — volatility baseline အတွက် {have}/{need} လိုအပ်သည်",
        "th": "📊 กำลังเก็บข้อมูล — ต้องการ {have}/{need} จุดเพื่อคำนวณค่าฐาน",
    },

    # ── Economic event calendar ─────────────────────────────────
    "event.type.fomc": {
        "en": "FOMC rate decision", "my": "FOMC အတိုးနှုန်း ဆုံးဖြတ်ချက်",
        "th": "การประชุม FOMC (ดอกเบี้ย)",
    },
    "event.type.cpi": {
        "en": "US CPI inflation", "my": "US CPI ငွေကြေးဖောင်းပွမှု",
        "th": "เงินเฟ้อ CPI สหรัฐ",
    },
    "event.type.nfp": {
        "en": "US Non-Farm Payrolls", "my": "US Non-Farm Payrolls (အလုပ်အကိုင်)",
        "th": "การจ้างงานนอกภาคเกษตรสหรัฐ",
    },
    "event.type.pce": {
        "en": "US PCE inflation", "my": "US PCE ငွေကြေးဖောင်းပွမှု",
        "th": "เงินเฟ้อ PCE สหรัฐ",
    },
    "event.type.other": {"en": "Scheduled release", "my": "သတ်မှတ်ထားသော ကြေညာချက်",
                         "th": "การประกาศตามกำหนด"},

    "predict.models_stale": {
        "en": "ℹ️ Models are being rebuilt for updated features — ML resumes after the 3am BKK retrain.",
        "my": "ℹ️ Features ပြောင်းထားသဖြင့် models ပြန်တည်ဆောက်နေပါသည် — 3am BKK retrain ပြီးမှ ML ပြန်ရပါမည်။",
        "th": "ℹ️ กำลังสร้างโมเดลใหม่สำหรับฟีเจอร์ที่อัปเดต — ML จะกลับมาหลังเทรนรอบ 03:00 น. (BKK)",
    },
    "events.header": {
        "en": "📅 <b>Upcoming Market Events</b>",
        "my": "📅 <b>လာမည့် ဈေးကွက် အဖြစ်အပျက်များ</b>",
        "th": "📅 <b>เหตุการณ์ตลาดที่กำลังจะมาถึง</b>",
    },
    "events.line": {
        "en": "{emoji} <b>{name}</b>{est}\n     {when} (BKK) — in {countdown}",
        "my": "{emoji} <b>{name}</b>{est}\n     {when} (BKK) — နောက် {countdown}",
        "th": "{emoji} <b>{name}</b>{est}\n     {when} (BKK) — อีก {countdown}",
    },
    "events.estimated": {
        "en": " <i>(estimated)</i>", "my": " <i>(ခန့်မှန်း)</i>",
        "th": " <i>(ประมาณการ)</i>",
    },
    "events.none": {
        "en": "📅 No scheduled events on the calendar.",
        "my": "📅 သတ်မှတ်ထားသော အဖြစ်အပျက် မရှိပါ။",
        "th": "📅 ไม่มีเหตุการณ์ในปฏิทิน",
    },
    "events.footer": {
        "en": "ℹ️ Gold often moves sharply around these — timing only, not a forecast",
        "my": "ℹ️ ဤအချိန်များတွင် ရွှေဈေး ပြင်းထန်စွာ လှုပ်ရှားတတ်သည် — အချိန်သာ၊ ခန့်မှန်းချက် မဟုတ်ပါ",
        "th": "ℹ️ ราคาทองมักผันผวนแรงช่วงนี้ — บอกเวลาเท่านั้น ไม่ใช่การพยากรณ์",
    },
    "events.stale": {
        "en": ("⚠️ <b>Calendar needs updating</b> — {types}: only {days}d of dates left.\n"
               "Add the next dates to CALENDAR in events.py from "
               "federalreserve.gov / bls.gov / bea.gov."),
        "my": ("⚠️ <b>Calendar update လိုအပ်သည်</b> — {types}: {days} ရက်စာသာ ကျန်တော့သည်။\n"
               "events.py ထဲရှိ CALENDAR ကို federalreserve.gov / bls.gov / bea.gov "
               "မှ နောက်ရက်စွဲများ ဖြည့်ပါ။"),
        "th": ("⚠️ <b>ต้องอัปเดตปฏิทิน</b> — {types}: เหลือวันที่อีกเพียง {days} วัน\n"
               "เพิ่มวันถัดไปใน CALENDAR ใน events.py จาก "
               "federalreserve.gov / bls.gov / bea.gov"),
    },
    "events.countdown_h": {"en": "{h}h {m}m", "my": "{h}h {m}m", "th": "{h} ชม. {m} น."},
    "events.countdown_d": {"en": "{d}d {h}h", "my": "{d}d {h}h", "th": "{d} วัน {h} ชม."},

    "events.headsup": {
        "en": ("{emoji} <b>Coming up: {name}</b>{est}\n"
               "⏰ {when} BKK — in {countdown}\n"
               "Gold often moves sharply around this release — timing only, not a forecast"),
        "my": ("{emoji} <b>မကြာမီ: {name}</b>{est}\n"
               "⏰ {when} BKK — နောက် {countdown}\n"
               "ဤကြေညာချက်အချိန်တွင် ရွှေဈေး ပြင်းထန်စွာ လှုပ်ရှားတတ်သည် — အချိန်သာ၊ ခန့်မှန်းချက် မဟုတ်ပါ"),
        "th": ("{emoji} <b>ใกล้ถึงแล้ว: {name}</b>{est}\n"
               "⏰ {when} น. (BKK) — อีก {countdown}\n"
               "ราคาทองมักผันผวนแรงช่วงประกาศนี้ — บอกเวลาเท่านั้น ไม่ใช่การพยากรณ์"),
    },
    "events.banner_pre": {
        "en": "\n⚠️ <b>{name} in {countdown}</b> — expect volatility",
        "my": "\n⚠️ <b>{name} — နောက် {countdown}</b> — ဈေးလှုပ်ရှားမှု ကြီးနိုင်သည်",
        "th": "\n⚠️ <b>{name} อีก {countdown}</b> — คาดว่าจะผันผวน",
    },
    "events.banner_post": {
        "en": "\n📰 <b>{name} just released</b> — this move is likely event-driven",
        "my": "\n📰 <b>{name} ထွက်ပြီ</b> — ဤဈေးလှုပ်ရှားမှုမှာ သတင်းကြောင့် ဖြစ်နိုင်သည်",
        "th": "\n📰 <b>{name} เพิ่งประกาศ</b> — ราคาที่ขยับน่าจะมาจากข่าวนี้",
    },
    "events.ta_caution": {
        "en": "\n⚠️ TA is unreliable inside an event window — treat the signal with caution",
        "my": "\n⚠️ Event window အတွင်း TA မမှန်တတ်ပါ — signal ကို သတိဖြင့် သုံးပါ",
        "th": "\n⚠️ TA ไม่น่าเชื่อถือในช่วงเหตุการณ์ — ใช้สัญญาณอย่างระมัดระวัง",
    },

    # ── Inline keyboard button labels ───────────────────────────
    "btn.price": {"en": "💰 Price", "my": "💰 Price", "th": "💰 ราคา"},
    "btn.predict": {"en": "🔮 Predict", "my": "🔮 Predict", "th": "🔮 พยากรณ์"},
    "btn.signal": {"en": "🎯 TP / SL", "my": "🎯 TP / SL", "th": "🎯 TP / SL"},
    "btn.trades": {"en": "📒 Trades", "my": "📒 Trades", "th": "📒 รายการ"},
    "btn.chart": {"en": "📊 Chart", "my": "📊 Chart", "th": "📊 กราฟ"},
    "btn.macro": {"en": "🌍 Macro", "my": "🌍 Macro", "th": "🌍 Macro"},
    "btn.subscribe": {"en": "🔔 Subscribe", "my": "🔔 Subscribe", "th": "🔔 สมัคร"},
    "btn.settings": {"en": "⚙️ Settings", "my": "⚙️ Settings", "th": "⚙️ ตั้งค่า"},

    # ── Monitor broadcasts ──────────────────────────────────────
    "monitor.run_gap": {
        "en": ("⏱ <b>No completed check for {gap}</b>\n"
               "Price alerts could have arrived that late. If this keeps "
               "happening, GitHub's schedule is lagging — see README → "
               "Step 6 (reliable schedule)."),
        "my": ("⏱ <b>{gap} ကြာအောင် စစ်ဆေးမှု မပြီးဆုံးခဲ့ပါ</b>\n"
               "Price alerts များ ဤမျှ နောက်ကျနိုင်ခဲ့သည်။ ထပ်ခါထပ်ခါ ဖြစ်နေပါက "
               "GitHub schedule နောက်ကျနေခြင်း ဖြစ်သည် — README → "
               "Step 6 (reliable schedule) ကို ကြည့်ပါ။"),
        "th": ("⏱ <b>ไม่มีการตรวจที่เสร็จสมบูรณ์มา {gap}</b>\n"
               "การแจ้งเตือนราคาอาจล่าช้าได้เท่านี้ ถ้าเกิดซ้ำ แปลว่าตารางเวลา"
               "ของ GitHub ล่าช้า — ดู README → Step 6 (reliable schedule)"),
    },
    # Owner only, once per outage (gold_monitor.note_price_outage).
    "monitor.api_error": {
        "en": ("⚠️ <b>No gold price</b>\nEvery price source failed, so alerts are paused. "
               "I keep trying and will tell you when it is back"),
        "my": ("⚠️ <b>ရွှေဈေး ယူမရပါ</b>\nPrice source အားလုံး မရသဖြင့် alerts များ ခဏရပ်ထားပါသည်။ "
               "ဆက်ကြိုးစားနေပြီး ပြန်ရလျှင် အကြောင်းကြားပါမည်"),
        "th": ("⚠️ <b>ดึงราคาทองไม่ได้</b>\nแหล่งราคาทั้งหมดล้มเหลว การแจ้งเตือนจึงหยุดชั่วคราว "
               "จะลองต่อและแจ้งเมื่อกลับมา"),
    },
    "monitor.api_back": {
        "en": "✅ Gold price is back after {duration}. Alerts are running again",
        "my": "✅ ရွှေဈေး ပြန်ရပါပြီ ({duration} ကြာခဲ့သည်)။ Alerts များ ပြန်အလုပ်လုပ်နေပါပြီ",
        "th": "✅ ราคาทองกลับมาแล้ว หลังขาดไป {duration} การแจ้งเตือนทำงานต่อแล้ว",
    },
    "monitor.morning": {
        "en": ("🌅 <b>Morning Gold Price</b>\n"
               "📅 {when} (BKK)\n"
               "━━━━━━━━━━━━━━━\n"
               "🥇 <b>99.99% (Pure)</b>\n"
               "  1 baht: {baht_9999}\n"
               "  1g: {gram_9999}\n"
               "🥈 <b>96.50%</b>\n"
               "  1 baht: {baht_9650}\n"
               "  1g: {gram_9650}\n"
               "━━━━━━━━━━━━━━━\n"
               "🌐 Spot     : {usd_oz}/oz\n"
               "💱 Rate     : 1 USD = {thb_rate} THB\n"
               "⚙️ Alert    : ↓{drop}% drop | ↑{rise}% rise"
               "{extras}\n"
               "━━━━━━━━━━━━━━━\n"
               "✅ Monitoring started!"),
        "my": ("🌅 <b>ရွှေဈေး မနက်ခင်း</b>\n"
               "📅 {when} (BKK)\n"
               "━━━━━━━━━━━━━━━\n"
               "🥇 <b>99.99% (Pure)</b>\n"
               "  ဘတ်သား: {baht_9999}\n"
               "  1g: {gram_9999}\n"
               "🥈 <b>96.50%</b>\n"
               "  ဘတ်သား: {baht_9650}\n"
               "  1g: {gram_9650}\n"
               "━━━━━━━━━━━━━━━\n"
               "🌐 Spot     : {usd_oz}/oz\n"
               "💱 Rate     : 1 USD = {thb_rate} THB\n"
               "⚙️ Alert    : ↓{drop}% drop | ↑{rise}% rise"
               "{extras}\n"
               "━━━━━━━━━━━━━━━\n"
               "✅ Monitoring စပြီ!"),
        "th": ("🌅 <b>ราคาทองตอนเช้า</b>\n"
               "📅 {when} (BKK)\n"
               "━━━━━━━━━━━━━━━\n"
               "🥇 <b>99.99% (ทองคำแท่ง)</b>\n"
               "  1 บาททอง: {baht_9999}\n"
               "  1 กรัม: {gram_9999}\n"
               "🥈 <b>96.50% (ทองรูปพรรณ)</b>\n"
               "  1 บาททอง: {baht_9650}\n"
               "  1 กรัม: {gram_9650}\n"
               "━━━━━━━━━━━━━━━\n"
               "🌐 Spot     : {usd_oz}/oz\n"
               "💱 อัตรา    : 1 USD = {thb_rate} THB\n"
               "⚙️ แจ้งเตือน : ↓{drop}% ลง | ↑{rise}% ขึ้น"
               "{extras}\n"
               "━━━━━━━━━━━━━━━\n"
               "✅ เริ่มติดตามแล้ว!"),
    },
    "monitor.trend": {
        "en": "\n📊 Trend: {parts}",
        "my": "\n📊 Trend: {parts}",
        "th": "\n📊 แนวโน้ม: {parts}",
    },
    "monitor.trends": {
        "en": "\n📊 Trends: {parts}",
        "my": "\n📊 Trends: {parts}",
        "th": "\n📊 แนวโน้ม: {parts}",
    },
    "monitor.ta_signal": {
        "en": "\n🎯 TA (1h): {signal}",
        "my": "\n🎯 TA (1h): {signal}",
        "th": "\n🎯 TA (1 ชม.): {signal}",
    },
    "monitor.drop": {
        "en": ("{emoji} <b>{title}!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 Now     : {price}/g\n"
               "🌐 Spot    : {usd_oz}/oz\n"
               "📈 Open    : {open}/g\n"
               "📉 Drop    : {pct:.2f}% (Level {level})\n"
               "⬇️ Day Low : {low}/g"
               "{ta}{advice}"),
        "my": ("{emoji} <b>{title}!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 လက်ရှိ  : {price}/g\n"
               "🌐 Spot    : {usd_oz}/oz\n"
               "📈 Open    : {open}/g\n"
               "📉 ကျဆင်းမှု : {pct:.2f}% (Level {level})\n"
               "⬇️ ယနေ့ Low: {low}/g"
               "{ta}{advice}"),
        "th": ("{emoji} <b>{title}!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 ตอนนี้   : {price}/g\n"
               "🌐 Spot    : {usd_oz}/oz\n"
               "📈 เปิด     : {open}/g\n"
               "📉 ลดลง    : {pct:.2f}% (ระดับ {level})\n"
               "⬇️ ต่ำสุดวันนี้: {low}/g"
               "{ta}{advice}"),
    },
    "monitor.rise": {
        "en": ("{emoji} <b>{title}!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 Now      : {price}/g\n"
               "🌐 Spot     : {usd_oz}/oz\n"
               "📈 Open     : {open}/g\n"
               "🚀 Rise     : +{pct:.2f}% (Level {level})\n"
               "⬆️ Day High : {high}/g"
               "{ta}{advice}"),
        "my": ("{emoji} <b>{title}!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 လက်ရှိ  : {price}/g\n"
               "🌐 Spot    : {usd_oz}/oz\n"
               "📈 Open    : {open}/g\n"
               "🚀 တက်မှု   : +{pct:.2f}% (Level {level})\n"
               "⬆️ ယနေ့ High: {high}/g"
               "{ta}{advice}"),
        "th": ("{emoji} <b>{title}!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 ตอนนี้    : {price}/g\n"
               "🌐 Spot     : {usd_oz}/oz\n"
               "📈 เปิด      : {open}/g\n"
               "🚀 เพิ่มขึ้น  : +{pct:.2f}% (ระดับ {level})\n"
               "⬆️ สูงสุดวันนี้: {high}/g"
               "{ta}{advice}"),
    },
    # The owner's DCA prompts under a drop / rise / gap alert. Only the owner
    # gets them: replayed over two years of hourly gold, the price did no
    # better after any of these alerts than after an ordinary hour, so for
    # subscribers they were buy and sell calls with nothing behind them — and
    # /bought, which the footer pointed to, is an owner command.
    "alert.log_buy": {
        "en": "📝 Log it with /bought &lt;THB&gt;",
        "my": "📝 /bought &lt;THB&gt; ဖြင့် မှတ်ပါ",
        "th": "📝 บันทึกด้วย /bought &lt;THB&gt;",
    },
    "gap.advice": {
        "en": "👉 Overnight dip — check for a DCA opportunity!",
        "my": "👉 ည/နံနက်ပိုင်း ဈေးကျ — DCA အခွင့်အရေး စစ်ပါ!",
        "th": "👉 ราคาลงช่วงกลางคืน — พิจารณาโอกาส DCA!",
    },
    "monitor.gap": {
        "en": ("🌃 <b>Overnight Gap Down!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 Now         : {price}/g\n"
               "🌐 Spot        : {usd_oz}/oz\n"
               "📕 Prev close  : {prev_close}/g\n"
               "📉 Drop        : {pct:.2f}% (vs yesterday's close)\n"
               "⬇️ Day Low     : {low}/g"
               "{ta}{advice}"),
        "my": ("🌃 <b>ည/အိပ်ရာထ ဈေးကျ (Gap Down)!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 လက်ရှိ   : {price}/g\n"
               "🌐 Spot     : {usd_oz}/oz\n"
               "📕 မနေ့ပိတ် : {prev_close}/g\n"
               "📉 ကျဆင်းမှု : {pct:.2f}% (မနေ့ပိတ်ဈေးနှင့်)\n"
               "⬇️ ယနေ့ Low : {low}/g"
               "{ta}{advice}"),
        "th": ("🌃 <b>ราคาลงข้ามคืน (Gap Down)!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 ตอนนี้      : {price}/g\n"
               "🌐 Spot       : {usd_oz}/oz\n"
               "📕 ปิดเมื่อวาน : {prev_close}/g\n"
               "📉 ลดลง       : {pct:.2f}% (เทียบราคาปิดเมื่อวาน)\n"
               "⬇️ ต่ำสุดวันนี้ : {low}/g"
               "{ta}{advice}"),
    },
    "monitor.evening": {
        "en": ("🌙 <b>Evening Gold Summary</b>\n"
               "📅 {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 Now      : {price}/g\n"
               "📊 Open     : {open}/g\n"
               "{arrow} Today       : {change:+.2f}%\n"
               "⬆️ Day High  : {high}/g\n"
               "⬇️ Day Low   : {low}/g\n"
               "🌐 Spot: {usd_oz}/oz"
               "{extras}\n"
               "━━━━━━━━━━━━━━━"),
        "my": ("🌙 <b>ညနေ ရွှေဈေး အနှစ်ချုပ်</b>\n"
               "📅 {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 ယခု      : {price}/g\n"
               "📊 Open     : {open}/g\n"
               "{arrow} ယနေ့ change : {change:+.2f}%\n"
               "⬆️ Day High  : {high}/g\n"
               "⬇️ Day Low   : {low}/g\n"
               "🌐 Spot: {usd_oz}/oz"
               "{extras}\n"
               "━━━━━━━━━━━━━━━"),
        "th": ("🌙 <b>สรุปราคาทองตอนเย็น</b>\n"
               "📅 {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "💰 ตอนนี้     : {price}/g\n"
               "📊 เปิด       : {open}/g\n"
               "{arrow} วันนี้        : {change:+.2f}%\n"
               "⬆️ สูงสุดวันนี้ : {high}/g\n"
               "⬇️ ต่ำสุดวันนี้ : {low}/g\n"
               "🌐 Spot: {usd_oz}/oz"
               "{extras}\n"
               "━━━━━━━━━━━━━━━"),
    },
    "monitor.portfolio": {
        "en": ("\n\n💼 <b>Portfolio:</b>\n"
               "  ⚖️ {grams:.4f}g ({buys} buys)\n"
               "  {emoji} P&amp;L: {pnl} ({pct:+.2f}%)"),
        "my": ("\n\n💼 <b>Portfolio:</b>\n"
               "  ⚖️ {grams:.4f}g ({buys} buys)\n"
               "  {emoji} P&amp;L: {pnl} ({pct:+.2f}%)"),
        "th": ("\n\n💼 <b>พอร์ต:</b>\n"
               "  ⚖️ {grams:.4f}g ({buys} ครั้ง)\n"
               "  {emoji} กำไร/ขาดทุน: {pnl} ({pct:+.2f}%)"),
    },
    "monitor.streak_up": {
        "en": "\n🔥 {hours}h consecutive rise",
        "my": "\n🔥 {hours}h consecutive rise",
        "th": "\n🔥 ขึ้นต่อเนื่อง {hours} ชม.",
    },
    "monitor.streak_down": {
        "en": "\n🔥 {hours}h consecutive decline",
        "my": "\n🔥 {hours}h consecutive decline",
        "th": "\n🔥 ลงต่อเนื่อง {hours} ชม.",
    },
    "monitor.outlook": {
        "en": "\n🔮 Tomorrow: {outlook}",
        "my": "\n🔮 Tomorrow: {outlook}",
        "th": "\n🔮 พรุ่งนี้: {outlook}",
    },
    "monitor.hit_rate": {
        "en": "\n🎯 ML live hit-rate: {parts}",
        "my": "\n🎯 ML live hit-rate: {parts}",
        "th": "\n🎯 ความแม่นยำ ML จริง: {parts}",
    },
    "monitor.level_alert": {
        "en": ("🎯 <b>Price Alert Hit!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "{arrow} Target : {dir} {target}\n"
               "💰 Now    : {price}/g\n"
               "🌐 Spot   : {usd_oz}/oz\n"
               "━━━━━━━━━━━━━━━\n"
               "ℹ️ This alert was removed automatically — set a new one with /alert"),
        "my": ("🎯 <b>Price Alert ထိပြီ!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "{arrow} သတ်မှတ်ချက်: {dir} {target}\n"
               "💰 လက်ရှိဈေး : {price}/g\n"
               "🌐 Spot      : {usd_oz}/oz\n"
               "━━━━━━━━━━━━━━━\n"
               "ℹ️ ဤ alert ကို auto ဖျက်ပြီးပါပြီ — /alert ဖြင့် အသစ်သတ်မှတ်နိုင်ပါသည်"),
        "th": ("🎯 <b>ถึงราคาที่ตั้งไว้แล้ว!</b>\n"
               "⏰ {when}\n"
               "━━━━━━━━━━━━━━━\n"
               "{arrow} เป้าหมาย : {dir} {target}\n"
               "💰 ตอนนี้   : {price}/g\n"
               "🌐 Spot    : {usd_oz}/oz\n"
               "━━━━━━━━━━━━━━━\n"
               "ℹ️ ลบการแจ้งเตือนนี้อัตโนมัติแล้ว — ตั้งใหม่ด้วย /alert"),
    },
    "monitor.weekly": {
        "en": ("\n\n📅 <b>Weekly Recap (7d, USD/oz)</b>\n"
               "  {arrow} Week: {change:+.2f}% ({open} → {close})\n"
               "  ⬆️ High: {high} | ⬇️ Low: {low}\n"
               "  🏆 Best day: {best_day} ({best:+.2f}%)\n"
               "  💔 Worst day: {worst_day} ({worst:+.2f}%)"),
        "my": ("\n\n📅 <b>သီတင်းပတ် အနှစ်ချုပ် (7d, USD/oz)</b>\n"
               "  {arrow} Week: {change:+.2f}% ({open} → {close})\n"
               "  ⬆️ High: {high} | ⬇️ Low: {low}\n"
               "  🏆 Best day: {best_day} ({best:+.2f}%)\n"
               "  💔 Worst day: {worst_day} ({worst:+.2f}%)"),
        "th": ("\n\n📅 <b>สรุปรายสัปดาห์ (7 วัน, USD/oz)</b>\n"
               "  {arrow} สัปดาห์: {change:+.2f}% ({open} → {close})\n"
               "  ⬆️ สูงสุด: {high} | ⬇️ ต่ำสุด: {low}\n"
               "  🏆 วันที่ดีที่สุด: {best_day} ({best:+.2f}%)\n"
               "  💔 วันที่แย่ที่สุด: {worst_day} ({worst:+.2f}%)"),
    },
    "monitor.ml_deps_missing": {
        "en": ("⚠️ <b>ML training cannot run</b>\n"
               "numpy / scikit-learn are missing from the monitor job — check "
               "that it installs <code>requirements-ml.txt</code>.\n"
               "Predictions keep working on technical analysis only."),
        "my": ("⚠️ <b>ML training မလုပ်နိုင်ပါ</b>\n"
               "Monitor job မှာ numpy / scikit-learn မရှိပါ — "
               "<code>requirements-ml.txt</code> install လုပ်မလုပ် စစ်ပါ။\n"
               "ခန့်မှန်းချက်များက technical analysis နဲ့ ဆက်အလုပ်လုပ်ပါမည်။"),
        "th": ("⚠️ <b>เทรนโมเดลไม่ได้</b>\n"
               "งาน monitor ไม่มี numpy / scikit-learn — ตรวจว่าติดตั้ง "
               "<code>requirements-ml.txt</code> แล้วหรือยัง\n"
               "การพยากรณ์จะใช้ technical analysis ต่อไป"),
    },
    "monitor.crash": {
        "en": ("🛑 <b>Gold Monitor crashed</b>\n"
               "<code>{error}</code>\n"
               "Check GitHub Actions logs."),
        "my": ("🛑 <b>Gold Monitor crashed</b>\n"
               "<code>{error}</code>\n"
               "Check GitHub Actions logs."),
        "th": ("🛑 <b>Gold Monitor ล่ม</b>\n"
               "<code>{error}</code>\n"
               "ตรวจสอบ log ของ GitHub Actions"),
    },

    # ── Drop / rise alert titles and advice ─────────────────────
    "drop.1.title": {
        "en": "Gold price falling", "my": "ရွှေဈေး ကျဆင်း", "th": "ราคาทองลดลง",
    },
    # Deliberately names no product: this used to point at a specific
    # third-party trading app, which the project rename would have turned into
    # a reference to something that does not exist.
    "drop.1.advice": {
        "en": "👉 Open your gold app and buy!",
        "my": "👉 သင့်ရွှေ app ဖွင့်ဝယ်ပါ!",
        "th": "👉 เปิดแอปทองของคุณแล้วซื้อเลย!",
    },
    "drop.2.title": {
        "en": "Gold price still falling", "my": "ရွှေဈေး ဆက်ကျဆင်း", "th": "ราคาทองลดลงต่อ",
    },
    "drop.2.advice": {
        "en": "💡 Consider a DCA buy!", "my": "💡 DCA ဝယ်ရန် စဉ်းစားပါ!",
        "th": "💡 พิจารณาซื้อแบบ DCA!",
    },
    "drop.3.title": {
        "en": "Gold price down sharply", "my": "ရွှေဈေး ကြီးစွာ ကျဆင်း", "th": "ราคาทองลดลงมาก",
    },
    "drop.3.advice": {
        "en": "🔥 Good chance to add to your DCA!",
        "my": "🔥 DCA ထပ်ဝယ်ရန် အခွင့်ကောင်း!",
        "th": "🔥 โอกาสดีที่จะ DCA เพิ่ม!",
    },
    "drop.4.title": {
        "en": "Gold price down severely", "my": "ရွှေဈေး ပြင်းထန်စွာ ကျ", "th": "ราคาทองดิ่งแรง",
    },
    "drop.4.advice": {
        "en": "⚠️ Be careful, but consider a DCA buy!",
        "my": "⚠️ သတိထားပြီး DCA စဉ်းစားပါ!",
        "th": "⚠️ ระวัง แต่พิจารณา DCA ได้!",
    },
    "drop.5.title": {
        "en": "Gold price crashing", "my": "ရွှေဈေး အကြီးအကျယ် ကျဆင်း", "th": "ราคาทองดิ่งหนัก",
    },
    "drop.5.advice": {
        "en": "🏦 Urgent — review your portfolio!",
        "my": "🏦 အရေးပေါ် — portfolio စစ်ဆေးပါ!",
        "th": "🏦 เร่งด่วน — ตรวจสอบพอร์ตของคุณ!",
    },
    "rise.1.title": {
        "en": "Gold price is rising", "my": "ရွှေဈေး တက်နေပါတယ်", "th": "ราคาทองกำลังขึ้น",
    },
    "rise.1.advice": {
        "en": "💎 Your portfolio value is up!",
        "my": "💎 Portfolio တန်ဖိုး တက်နေပါပြီ!",
        "th": "💎 มูลค่าพอร์ตของคุณเพิ่มขึ้นแล้ว!",
    },
    "rise.2.title": {
        "en": "Gold price keeps rising", "my": "ရွှေဈေး ဆက်တက်နေတယ်", "th": "ราคาทองขึ้นต่อ",
    },
    "rise.2.advice": {
        "en": "📊 Consider taking profit!", "my": "📊 Profit ယူရန် စဉ်းစားပါ!",
        "th": "📊 พิจารณาขายทำกำไร!",
    },
    "rise.3.title": {
        "en": "Gold price up sharply", "my": "ရွှေဈေး ကြီးစွာ တက်", "th": "ราคาทองขึ้นมาก",
    },
    "rise.3.advice": {
        "en": "💰 Consider taking partial profit!",
        "my": "💰 Partial profit ယူရန် စဉ်းစားပါ!",
        "th": "💰 พิจารณาขายทำกำไรบางส่วน!",
    },
    "rise.4.title": {
        "en": "Gold price up steeply", "my": "ရွှေဈေး ပြင်းထန်စွာ တက်", "th": "ราคาทองพุ่งแรง",
    },
    "rise.4.advice": {
        "en": "⚡ Price is high — take profit!", "my": "⚡ ဈေးမြင့်ချိန် — profit ယူပါ!",
        "th": "⚡ ราคาสูง — ขายทำกำไร!",
    },
    "rise.5.title": {
        "en": "Gold price surging", "my": "ရွှေဈေး အကြီးအကျယ် တက်", "th": "ราคาทองพุ่งทะยาน",
    },
    "rise.5.advice": {
        "en": "🏆 Big gain — consider selling!", "my": "🏆 အမြတ်ကြီး — sell စဉ်းစားပါ!",
        "th": "🏆 กำไรมาก — พิจารณาขาย!",
    },

    # ── Technical-analysis readings (/predict) ──────────────────
    # They describe what the 1h indicators show. They do not tell anyone to
    # buy or sell: replayed over two years of hourly gold, the price did no
    # better after the old "STRONG BUY — the best time to buy" than after any
    # other hour.
    "ta.oversold": {
        "en": "📉 OVERSOLD — sharp fall across the 1h indicators; describes the move, not a forecast",
        "my": "📉 OVERSOLD — 1h indicator များအားလုံးတွင် ဈေးပြင်းပြင်းကျထားသည်။ ဖြစ်ပြီးသားကို ပြခြင်းသာ၊ ခန့်မှန်းချက် မဟုတ်ပါ",
        "th": "📉 OVERSOLD — ร่วงแรงในตัวชี้วัด 1 ชม. บอกสิ่งที่เกิดขึ้นแล้ว ไม่ใช่การพยากรณ์",
    },
    "ta.dipping": {
        "en": "↘️ DIPPING — below its recent 1h average",
        "my": "↘️ DIPPING — 1h ပျမ်းမျှထက် ဈေးနိမ့်နေသည်",
        "th": "↘️ DIPPING — ต่ำกว่าค่าเฉลี่ย 1 ชม. ล่าสุด",
    },
    "ta.neutral": {
        "en": "➡️ NEUTRAL — no clear move on the 1h chart",
        "my": "➡️ NEUTRAL — 1h chart တွင် ထင်ရှားသော လှုပ်ရှားမှု မရှိပါ",
        "th": "➡️ NEUTRAL — ไม่มีการเคลื่อนไหวชัดเจนบนกราฟ 1 ชม.",
    },
    "ta.rising": {
        "en": "↗️ RISING — above its recent 1h average",
        "my": "↗️ RISING — 1h ပျမ်းမျှထက် ဈေးမြင့်နေသည်",
        "th": "↗️ RISING — สูงกว่าค่าเฉลี่ย 1 ชม. ล่าสุด",
    },
    "ta.overbought": {
        "en": "📈 OVERBOUGHT — sharp rise across the 1h indicators; describes the move, not a forecast",
        "my": "📈 OVERBOUGHT — 1h indicator များအားလုံးတွင် ဈေးပြင်းပြင်းတက်ထားသည်။ ဖြစ်ပြီးသားကို ပြခြင်းသာ၊ ခန့်မှန်းချက် မဟုတ်ပါ",
        "th": "📈 OVERBOUGHT — ขึ้นแรงในตัวชี้วัด 1 ชม. บอกสิ่งที่เกิดขึ้นแล้ว ไม่ใช่การพยากรณ์",
    },
    "ta.no_edge": {
        "en": "⚠️ ML models show no historical edge over a coin-flip — treat their calls as noise",
        "my": "⚠️ ML models show no historical edge over a coin-flip — treat their calls as noise",
        "th": "⚠️ โมเดล ML ไม่มีความได้เปรียบเหนือการเดาสุ่ม — ถือว่าเป็น noise",
    },
    "ta.bullish": {
        "en": "ML models (with edge) lean BULLISH",
        "my": "ML models (with edge) lean BULLISH",
        "th": "โมเดล ML (ที่มี edge) เอนไปทาง BULLISH",
    },
    "ta.bearish": {
        "en": "ML models (with edge) lean BEARISH",
        "my": "ML models (with edge) lean BEARISH",
        "th": "โมเดล ML (ที่มี edge) เอนไปทาง BEARISH",
    },
    "ta.mixed": {
        "en": "ML models (with edge) are MIXED",
        "my": "ML models (with edge) are MIXED",
        "th": "โมเดล ML (ที่มี edge) ให้ผลผสม",
    },
}


def t(key: str, lang: str | None = None, /, **params) -> str:
    """Render `key` in `lang`, falling back to the default language.

    `key` and `lang` are positional-only so that **params can use ANY name —
    including "lang" and "key", which several strings legitimately need as
    placeholders. Without that, `t("lang.ok", code, lang=...)` would raise
    "got multiple values for argument 'lang'".

    An unknown key returns the key itself rather than raising — a missing
    string should degrade to something inspectable in Telegram, never take
    down a scheduled broadcast. A test asserts the catalogue is complete.
    """
    entry = STRINGS.get(key)
    if entry is None:
        return key
    code = normalize(lang)
    text = entry.get(code) or entry.get(DEFAULT_LANG) or key
    if not params:
        return text
    try:
        return text.format(**params)
    except (KeyError, IndexError, ValueError) as e:
        print(f"[i18n] format failed for {key!r}/{code}: {e}")
        return text
