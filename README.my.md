# 🥇 PPA ရွှေဈေး Monitor v2 (Telegram)

[🇬🇧 English](README.md) · **🇲🇲 မြန်မာ**

ရွှေဈေး ကျဆင်းတဲ့အချိန် **Telegram** ဖြင့် အလိုအလျောက် သတိပေး + **AI ဈေးခန့်မှန်းချက်** + **Portfolio tracking**
GitHub Actions + Python — **ကုန်ကျငွေ $0**

---

## ✨ v2 New Features

- 🔮 **Price Prediction** — RSI, MACD, Bollinger + ML model ဖြင့် 4h/12h/24h ခန့်မှန်း
- 📊 **Portfolio Tracking** — ဝယ်ယူမှု မှတ်တမ်း + P&L tracking
- 🤖 **Interactive Bot** — Telegram commands (/price, /predict, /bought, /portfolio)
- 🌐 **Public Bot** — ဘယ်သူမဆို ဈေးကြည့်နိုင်၊ subscribe လုပ်နိုင်
- 🗣 **3 Languages** — English / မြန်မာ / ไทย, per-user via `/lang`
- 📈 **Multi-timeframe Signals** — 1h, 4h, 24h, 7d trends ကို ယှဉ်ကြည့်
- 🌙 **Rich Evening Summary** — trends, portfolio P&L, prediction outlook
- 💾 **Persistent Storage** — GitHub Gist ဖြင့် data ကို store

---

## 📲 Telegram Commands

### 🌐 Public Commands (ဘယ်သူမဆို သုံးနိုင်)

| Command | Description |
|---|---|
| `/price` | 💰 လက်ရှိ ရွှေဈေး + quick TA + ထိုင်း ရွှေကုန်သည်အသင်း ကြေညာဈေး |
| `/predict` | 🔮 4h/12h/24h ခန့်မှန်းချက် + live hit-rate + 📏 နောက် 24 နာရီ ဈေးအပိုင်းအခြား + 📐 ၁ ပတ်၊ ၁/၃/၆ လ ဈေးအပိုင်းအခြား + 📰 သတင်းခေါင်းစဉ် |
| `/signal` | 🎯 Long / Short ဝင်ဈေး၊ TP1၊ TP2၊ SL (လက်ရှိ volatility အလိုက် တွက်ပေးသည်) |
| `/lot <USD> <risk %> [entry SL]` | 🧮 SL ထိရင် risk ထက် မပိုရှုံးမယ့် lot size တွက်ပေးသည် |
| `/long [entry [SL TP]]`, `/short …` | 📒 Trade စောင့်ကြည့်ပါ — TP1၊ TP2၊ SL ရောက်ရင် အကြောင်းကြားမည် (max 5) |
| `/trades` | 📒 ဖွင့်ထားသော trades + P&L၊ ပိတ်ပြီးသားများ၏ R မှတ်တမ်း |
| `/close <#>` | ✋ Trade ကို လက်ရှိ spot နဲ့ ပိတ်ပါ |
| `/chart [N]` | 📊 N-day ဈေး chart ပုံ (default 7, max 30) |
| `/alert above\|below <USD/oz>` | 🎯 Spot အဆင့်ရောက်ရင် one-shot alert (max 5) |
| `/alerts` | 📋 သင့် price alerts စာရင်း |
| `/delalert <#>` | 🗑 Price alert ဖျက်ပါ |
| `/history [N]` | 📈 N-day ဈေးသမိုင်း (default 7) |
| `/macro` | 🌍 DXY / US10Y / VIX + fear score, and a 📍 note when one sits at a 1-year extreme |
| `/events` | 📅 လာမည့် FOMC / CPI / NFP ကြေညာချက်များ |
| `/news` | 📰 ရွှေဆိုင်ရာ သတင်းများ (အခြေအနေသိရန်သာ) |
| `/subscribe` | 🔔 မနက်/ညနေ ဈေးနှုန်း alerts ရယူပါ |
| `/unsubscribe` | 🔕 Alerts ရပ်ပါ |
| `/settings` | ⚙️ Notification settings ကြည့်ပါ |
| `/mute morning\|evening\|alerts` | 🔕 Category တစ်ခု ပိတ်ပါ |
| `/unmute morning\|evening\|alerts` | 🔔 ပြန်ဖွင့်ပါ |
| `/quiet 22-7` | 🤫 Quiet hours (BKK) — `/quiet off` ဖြင့် ပိတ်ပါ |
| `/lang en\|my\|th` | 🌐 ဘာသာစကား ပြောင်းပါ (English / မြန်မာ / ไทย) |
| `/help` | ❓ Commands အားလုံး + tap-able buttons |

> 🐢 **Rate limit:** chat တစ်ခုလျှင် ၁၀ မိနစ်အတွင်း command ၃၀၊ ပြင်ပ service
> ခေါ်တဲ့ command များ (`/price`, `/chart`, `/macro`, `/news`, `/alert`) အတွက်
> ၁၀။ GitHub quota ကို price alert တွေနဲ့ မျှသုံးနေလို့ပါ။ Owner ကို
> ကန့်သတ်မထားပါ။

### 🔒 Owner-Only Commands (bot owner သီးသန့်)

| Command | Description |
|---|---|
| `/bought <THB>` | 📝 ဝယ်ယူမှု မှတ်ပါ (e.g. `/bought 5000`) |
| `/sold <THB>` | 📝 ရောင်းချမှု မှတ်ပါ |
| `/edit <#> <THB>` | ✏️ Entry ပြင်ဆင်ပါ |
| `/delete <#>` | 🗑 Entry ဖျက်ပါ |
| `/portfolio` | 📊 Portfolio P&L |
| `/setthreshold N` | ⚙️ Drop alert % ပြောင်းပါ |
| `/setrisethreshold N` | 📈 Rise alert % ပြောင်းပါ |
| `/status` | 🩺 Bot အခြေအနေ: နောက်ဆုံး run၊ hourly history၊ price feed၊ models၊ calendar၊ range တွက်ချိန်၊ dispatch token |
| `/backup` | 🗄 Backup file: မှတ်တမ်း၊ subscribers၊ alerts၊ trades၊ settings၊ price history — `python restore_backup.py FILE --apply` နဲ့ ပြန်ထည့်ပါ |

Commands reply **instantly via webhook** (primary); the Actions poller is a fallback that checks every **15 minutes**. `/help` and `/start` show **inline buttons** — tap instead of typing.

---

## 📲 Auto Alerts

| အချိန် | Message |
|---|---|
| မနက် 6am–2pm (once) | 🌅 Open ဈေး + trend + TA reading (1h) |
| ညနေ 8–9pm | 🌙 Summary + trends + portfolio + prediction + 📏 24h ဈေးအပိုင်းအခြား |
| တနင်္ဂနွေ ညနေ | 📅 Weekly recap (week change, high/low, best/worst day) + 📐 နောက်တစ်ပတ် ဈေးအပိုင်းအခြား၊ 🚨 alert line နဲ့ live record |
| FOMC / CPI / NFP / PCE မထွက်ခင် ~2 နာရီ | 📅 တစ်ကြိမ်တည်း ကြိုတင်သတိပေးချက် |
| Spot ဈေးက owner ရဲ့ ပျမ်းမျှ ဝယ်ဈေးကို ဖြတ်တဲ့အခါ | 💼 Owner သာ — အပေါ်/အောက် ဖြတ်တိုင်း တစ်ကြိမ် |
| ဈေးကွက်ဖွင့်ချိန် price source ရပ်သွားရင် | 🔀 Owner သာ — ပြန်မလှုပ်မချင်း တခြား source ကို ပြောင်းသုံး |
| Price source အားလုံး ဈေးမပေးရင် | ⚠️ Owner သာ — ရပ်တဲ့အခါ တစ်ကြိမ်၊ ပြန်ရတဲ့အခါ တစ်ကြိမ် |
| `/long` / `/short` trade က TP1၊ TP2၊ SL ရောက်ရင် | 🎯 / 🛑 ဖွင့်ထားသူ တစ်ဦးတည်းကိုသာ |
| စမ်းသပ် signal က paper trade ဖွင့်/ပိတ်ရင် | 🧪 Owner သာ၊ live record ပါ — `/mute alerts` နဲ့ ပိတ်နိုင် |

> 🔄 Price checks run every **5 minutes, 24/7** — gold trades around the clock
> on weekdays, so overnight runs are what make the gap-down alert possible.
> Pip caching + a concurrency guard keep cost down and stop overlapping runs
> racing on the Gist. (The repo is public, so Actions minutes are unlimited; if
> it goes private, widen the cron to `*/15`–`*/30`.)
> 📌 The day's **open** is therefore anchored at ~00:00 BKK, and the drop/rise
> alerts measure from there. The move across the day boundary itself is covered
> separately by the gap-down alert vs yesterday's close.
> ⚙️ Subscribers can `/mute` categories or set `/quiet 22-7` hours — alerts
> respect each user's preferences.
> 🌐 Each user also picks their own language with `/lang` — the same broadcast
> is rendered once per language actually in use, not once per subscriber.

**Drop Alerts (5 levels, threshold = 0.5% default):**

| Level | Trigger | Alert |
|---|---|---|
| 1 | ≥ 1× (0.5%) | 🟡 ရွှေဈေး ကျဆင်း |
| 2 | ≥ 2× (1.0%) | 🟠 ဆက်ကျဆင်း |
| 3 | ≥ 3× (1.5%) | 🔴 ကြီးစွာ ကျဆင်း |
| 4 | ≥ 4× (2.0%) | 🔴🔴 ပြင်းထန်စွာ ကျ |
| 5 | ≥ 5× (2.5%) | 🚨 အကြီးအကျယ် ကျဆင်း |

**Rise Alerts (5 levels, threshold = 0.5% default):**

| Level | Trigger | Alert |
|---|---|---|
| 1 | ≥ 1× (0.5%) | 🟢 ရွှေဈေး တက်နေတယ် |
| 2 | ≥ 2× (1.0%) | 🟢🟢 ဆက်တက်နေတယ် |
| 3 | ≥ 3× (1.5%) | 🟣 ကြီးစွာ တက် |
| 4 | ≥ 4× (2.0%) | 🟣🟣 ပြင်းထန်စွာ တက် |
| 5 | ≥ 5× (2.5%) | 🚀 အကြီးအကျယ် တက် |

> 💼 Drop / rise / gap alert အောက်က DCA စာကြောင်း ("app ဖွင့်ဝယ်ပါ!"၊ "Profit ယူရန် စဉ်းစားပါ!"၊
> "/bought ဖြင့် မှတ်ပါ") ကို **owner တစ်ယောက်တည်း** ရပါတယ်။ ၂ နှစ်စာ နာရီအလိုက် ရွှေဈေးနဲ့
> ပြန်စစ်ကြည့်တော့ ဒီ alert တွေ ထွက်ပြီးနောက် ဈေးက ပုံမှန်အချိန်ထက် မသာလို့ subscriber တွေက
> အချက်အလက်ကိုပဲ ရပါတယ်။

> 📢 Alerts များကို owner နှင့် `/subscribe` လုပ်ထားသော users အားလုံးကို ပို့ပါသည်
> 🔄 ဈေးပြန်တက်/ကျပြီး reset ဖြစ်မှ alerts ထပ်ပို့ | နေ့သစ်တိုင်း auto reset

---

## ⚙️ Setup

### Step 1 — Telegram Bot ဆောက်ပါ

1. Telegram: **@BotFather** → `/newbot` → Token ယူပါ
2. Bot နှင့် chat ဖွင့်ပြီး message ပို့ပါ
3. `https://api.telegram.org/bot<TOKEN>/getUpdates` မှ Chat ID ယူပါ

### Step 2 — GitHub Personal Access Token ယူပါ

1. https://github.com/settings/tokens → **Generate new token (classic)**
2. Scope: **gist** ကိုသာ check ပါ
3. Token ကို copy ပါ

### Step 3 — Gist ဆောက်ပါ

Local machine မှာ run ပါ:

```bash
GIST_GITHUB_TOKEN=ghp_your_token python setup_gist.py
```

Print ထုတ်လာသည့် `GIST_ID` ကို copy ပါ

### Step 4 — GitHub Repo Secrets ထည့်ပါ

Repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**

| Secret Name | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather မှ bot token |
| `TELEGRAM_CHAT_ID` | Step 1 မှ chat ID |
| `GIST_GITHUB_TOKEN` | Step 2 မှ GitHub token |
| `GIST_ID` | Step 3 မှ Gist ID |

> 🔐 **`WEBHOOK_SECRET` (Vercel webhook သုံးမည်ဆိုလျှင် မဖြစ်မနေ လိုအပ်သည်):**
> the webhook handler **fails closed** — without this it rejects every update
> with 403. Set the same value in the Vercel project environment and in the
> shell you run `setup_webhook.py` from. Generate one with:
>
> ```bash
> python -c "import secrets; print(secrets.token_urlsafe(32))"
> ```
>
> Without it, anyone who learns the webhook URL could forge the owner's chat ID
> and run owner-only commands against your portfolio.

### Step 5 — Push & Test

```bash
git add -A
git commit -m "Gold Monitor v2 — predictions + portfolio"
git push
```

GitHub → **Actions** → **Gold Price Monitor** → **Run workflow**

### Step 6 — Schedule ကို အချိန်မှန်အောင် လုပ်ပါ (external trigger)

GitHub က `*/5` schedule ကို အချိန်မှန် run ပေးမယ်လို့ အာမခံမထားပါ။ Sep–Oct 2026 မှာ
တစ်ရက် 4–8 ကြိမ်သာ run ခဲ့ပြီး 9 နာရီအထိ ခြားခဲ့လို့ price alerts တွေ နာရီပေါင်းများစွာ
နောက်ကျခဲ့ပါတယ်။ **workflow_dispatch** နဲ့ စတဲ့ run က စက္ကန့်ပိုင်းအတွင်း စပါတယ်။ ဒါကြောင့်
ပြင်ပ cron service တစ်ခုကနေ ၅ မိနစ်တစ်ခါ request ပို့ခိုင်းပါ။ မူလ schedule က backstop
အဖြစ် ဆက်ရှိနေပြီး run တွေ 90 မိနစ်ထက် ပိုခြားရင် bot က owner ကို သတိပေးပါမယ်
("⏱ … စစ်ဆေးမှု မပြီးဆုံးခဲ့ပါ")။

1. **ဒီ repo ရဲ့ workflow ကိုပဲ စခွင့်ရှိတဲ့ token ဖန်တီးပါ** —
   https://github.com/settings/personal-access-tokens/new (*fine-grained token*)
   - Repository access: **Only select repositories** → `goldmonitor`
   - Permissions → Repository → **Actions: Read and write** (ကျန်တာ ဘာမှ မပေးပါနဲ့)
   - Expiration: တစ်နှစ်အထိ။ အဆင့် 4 အတွက် ကုန်မယ့်ရက်ကို မှတ်ထားပါ။
2. **Token အလုပ်လုပ်မလုပ် စစ်ပါ** — `HTTP 204` ထွက်ပြီး Actions မှာ *workflow_dispatch*
   run အသစ် ပေါ်ရပါမယ်:

```bash
read -rs TOKEN   # paste the token, then Enter
curl -s -o /dev/null -w "HTTP %{http_code}\n" -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  -H "Content-Type: application/json" \
  https://api.github.com/repos/<owner>/goldmonitor/actions/workflows/gold_monitor.yml/dispatches \
  -d '{"ref":"main"}'
```

3. **Cron job ဆောက်ပါ** — ဥပမာ https://cron-job.org (အခမဲ့):
   - URL: `https://api.github.com/repos/<owner>/goldmonitor/actions/workflows/gold_monitor.yml/dispatches`
   - Schedule: ၅ မိနစ်တစ်ခါ
   - Advanced → request method **POST**; headers `Authorization: Bearer <TOKEN>`,
     `Accept: application/vnd.github+json`, `Content-Type: application/json`;
     body `{"ref":"main"}`
   - Job history မှာ `204` response တွေ ပေါ်ရင် အလုပ်လုပ်နေပါပြီ။
4. **Token ကုန်မယ့်ရက်ကို bot ကို ပြောထားပါ** — ဒါဆိုရင် alert တွေ နောက်ကျမှ သိရမယ့်အစား
   ကုန်ခါနီး ၁၄ ရက်နဲ့ ၃ ရက်မှာ (ကုန်သွားရင် နေ့တိုင်း) သတိပေးပါမယ်။ Repo variable ကို
   token ကုန်မယ့်ရက်နဲ့ ထည့်ပါ (ရက်စွဲပဲ၊ secret မဟုတ်ပါ)။ Token အသစ်လဲတိုင်း ပြန်ပြင်ပါ:

```bash
gh variable set DISPATCH_TOKEN_EXPIRES --body 2027-12-01
```

   ကျန်ရက်ကို `/status` မှာ ကြည့်လို့ရပါတယ်။

> ဒီ token က ဒီ repo ရဲ့ workflow run တွေကို စတာ၊ ပြန် run တာ၊ ရပ်တာ၊ ဖျက်တာပဲ
> လုပ်နိုင်ပါတယ်။ Secrets ဖတ်တာ၊ code ပြင်တာ မလုပ်နိုင်ပါ။ ပေါက်ကြားသွားရင် အဲဒီ settings
> page မှာ ဖျက်ပြီး အသစ်ဆောက်ပါ။

---

## 🔮 Prediction: How It Works

**Technical Analysis (always available):**
RSI, SMA (5/20), EMA, MACD, Bollinger Bands, Momentum on the **1h** chart — trading
hours only, so a weekend leaves the reading where Friday's close left it — combined
into one symmetric reading: `OVERSOLD` / `DIPPING` / `NEUTRAL` / `RISING` /
`OVERBOUGHT`. The reading describes the move; it is not a buy or sell call.
RSI is RSI(14) with Wilder's smoothing, over the last ~14 **trading hours**, not days.

**Is the reading worth anything?** Every night the bot replays the reading over its
stored history and grades it the way the ML models are graded: how often the price
was higher 24h later, against how often it was higher after *any* hour, with a
binomial test on independent windows. `/predict` shows that record next to the
reading, with `✅edge` / `⚠️no-edge`. Replayed over two years of hourly gold, no
reading had an edge.

**ML Model (after 100+ data points ≈ 4 days):**
GradientBoosting classifier trained on historical features. Predicts price direction for 4h, 12h, and 24h horizons. Auto-retrains daily at 3am.

Accuracy is measured **out-of-sample** (train on the first 80%, score the most recent unseen 20%) and compared against a majority-class baseline. A horizon is only treated as a real signal when it beats that baseline (`✅edge`); otherwise it is labelled `⚠️no-edge` and the outlook says to treat the ML calls as noise. Until a model passes, the ML lines, the outlook and the live hit-rate go to the **owner only**; subscribers see a one-line note instead. More data does not change the verdict: the same model trained on two years of hourly gold, and the pretrained forecasters Chronos-Bolt and Chronos-2, all failed the same test. Gold is close to a random walk at the hourly scale, so do not be surprised when models show no edge — that is the honest result, not a bug.

Only hours the market is **open** are graded, in training, in the live
hit-rate and in `backtest.py`. The bot stores a point every hour, weekends
included, and a call made while the market is shut is "graded" against the
same frozen price, which counts as UP. Before this was fixed those free UP
labels lifted the 4h baseline to 65% on two years of real gold and inflated
every accuracy figure with it.

The TA reading appears in the morning message, price alerts and `/price`; `/predict`
shows it next to the ML outlook.

**Live accuracy tracking:** every evening the bot records its ML predictions, then
scores them once they mature (4h/12h/24h later) against the actual price. The real
hit-rate appears in the owner's `/predict` and evening summary — so you can see whether
the models work in the real world, not just in backtests.

**Trying a new idea? Run the bench first.** `backtest.py` replays a long history
through the same features, labels, model and edge test, but in **walk-forward
folds**: train on everything before a block, score the block, move on, with an
embargo so no training label reaches into the block it is scored on. The folds'
independent windows are pooled into one binomial test, which has far more power
than the daily 30-day gate. A change to the predictor should pass here before it ships.

```bash
pip install -r requirements-ml.txt
python backtest.py --file goldmonitor-backup-2026-11-01.json   # a /backup file
python backtest.py --yahoo 730 --save history-2y.json          # 2y hourly GC=F + THB=X
python backtest.py --synthetic 4000                            # random walk smoke test
```

`--compare` runs the current model next to three candidates: the same features
plus **macro drivers** (changes in DXY, the 10Y yield and VIX, and gold against
the dollar, over 4h and 24h), and a **daily** view (one row per New York close,
1-day and 5-day horizons) with and without them. Trying several candidates is
several chances to get lucky, so the comparison only calls an edge when it
clears 0.05 divided by the number of tests in the table. None of these
candidates is wired into the bot: one gets added only if it passes here on real
data.

Or run **Actions → Backtest → Run workflow**: it fetches two years of hourly
gold and the three drivers and posts the comparison to the run's summary
page. Yahoo has no hourly spot series, so that run uses COMEX futures (`GC=F`), which move with spot hour to
hour but sit at a different level. The event calendar only starts in September
2026, so the two event features carry no information before then.

**📏 Expected range (everyone):** the direction is close to a coin flip, but how
*far* gold is likely to move can be forecast, because volatility clusters.
`/predict` and the evening summary show a band for the next 24h, centred on
today's price:

```
📏 Next 24h likely range (80%): $4,152 – $4,246/oz (±1.1%)
   Held 33/41 times so far (80%), aiming for 80%
```

The width comes from an EWMA of hourly volatility over market hours only, times
the square root of the market hours left in the window (a Friday evening's 24h
holds about 5, so its band is narrow, and a fully closed window shows no band).
The multiplier is measured from the stored history, as the 80th percentile of
how far the price actually travelled, rather than taken from a normal curve:
gold's tails are fatter than that. Each evening's band is recorded and graded
24h later, and the share that held is shown next to the next one.
`backtest.py --compare` replays it over the whole history and flags it if it
holds much less *or much more* often than 80%, since a band that is too wide
is wrong too. It says nothing about direction. Prices are shown in dollars per ounce, from
spot at the same moment (baht per gram for older rows without spot); grading
stays in baht.

**Trend-aware range (on):** can the 7-day trend tell the
band which way to lean, e.g. "+2.0% / −1.1%" in an uptrend instead of "±1.4%"?
`rangecast.forecast(..., trend=...)` builds that band: the same width, but each
side measured from past hours that were in the same trend (up, sideways or
down, by the 7-day change in sigma units). `backtest.py --compare` replays it
against the centred band on the same evenings, from the bot's 30 days and from
all earlier history, and also prints how far gold actually went in the next
24h in each trend. On two years of gold (743 evenings) the all-history band held 81.2% (9.0%
missed below, 9.8% above) and beat the centred band at p = 0.002, while the
30-day one failed, so the bot uses fixed sides fitted on those two years
(`rangecast.TREND_SIDES` and `TREND_SIDES_FITTED_TO`; the backtest prints
fresh lines to paste). The
centred band held 82.2% overall but in uptrends broke out above 14.9% of the
time. On a random walk the trend band correctly loses.

**📐 1-week and 1, 3 and 6-month ranges (everyone, `/predict`):** the same
kind of band for longer horizons, from gold's daily closes since 2000 (Yahoo `GC=F`).
`longrange.py` fetches them once a night (first run after 03:00, retried hourly
if Yahoo fails) and stores the calibration in `model_data.json`. For the months, sigma is
the sd of the last two years of daily returns. The week uses an EWMA (lambda
0.94) instead, since a week is mostly the volatility of the moment: with the
two-year sd it held 82.8% on 2004–2014 and 78.0% on 2015–2026, and with the
EWMA 80.8% and 79.6%. The band's sides are quantiles of past 5/21/63/126-day
moves in sigma units. A plain 80% band held only about 72% of
the time at 3 months and 66% at 6, because gold trends for months at a time, so
3 months uses 85% quantiles and 6 months 90%. Both were picked on 2004–2014 and
then held 79.9% and 83.5% on 2015–2026. Each night the whole history is replayed
walk-forward and the share that held is shown on each line ("held 80% in
tests"). The 6-month band is wide (about −17% / +48% at 25% yearly volatility)
and rests on about 43 independent windows. It is hidden once the calibration is
a week old. Three recent headlines follow, as reading matter only: they are not
an input to any band.

**🏪 Bar prices:** under each band, the same horizon on the 96.5% bar price per
baht-weight, computed from spot (before any shop's buy/sell spread). Gold in baht
is gold in dollars times USD/THB, and the two partly cancel, so a dollar band put
on the baht price held 84–87% of the time instead of 80%. The baht bands are
therefore calibrated on their own series (GC=F × THB=X, from December 2003),
with the same sigma kinds and quantile levels, nothing re-tuned. On 2015–2026
they held 78–80%. If the THB=X fetch fails, the dollar bands still show, without
the 🏪 lines.

**Weekly live record:** the 1-week band is the one range that can be graded
quickly, so it keeps a live record as well as the replay. Each Sunday evening
the recap shows next week's band (with its 🏪 line) and stores that same band.
Seven days later it is graded against spot, the same way as the 24h range: a
data gap past the target voids it. The tally ("live 3/4") sits on the Sunday
block, the 1-week line in `/predict` and the monthly report.

**🚨 Weekly alert lines:** the 80% band says where the week *ends*; on the way there
gold touched its edge in about 35% of weeks (daily highs and lows, 2003–2026), too
often to alert on. The edges of the 95% band were touched in about 10% of weeks,
roughly five a year, so those are the alert lines. The Sunday recap shows them; when
spot passes one during the week, everyone gets one alert for that side ("gold got
that far up in about 5.6% of weeks since 2003"). The rates are recomputed nightly
from daily highs and lows. Those are futures extremes, so if anything they overstate
how often 5-minute spot samples get there. The "sent" mark is saved before the
alert goes out, so a failed save cannot turn into an alert every five minutes.

**🎯 Long / Short plans (`/signal`, `tradeplan.py`):** the SL sits one ordinary
trading day's move from the entry (EWMA volatility over 23 market hours, "1R"), TP1
1.5R and TP2 2R the other way, so the levels widen in a jumpy week. Replayed over
Aug 2024 – Dec 2026 hourly gold with a $0.30/oz cost, a trade reached TP1 before the
SL 37–39% of the time from either side, about what luck gives at 1:1.5. Of six ways of
choosing the side, "follow the move" (long when the TA reading is RISING / OVERBOUGHT,
short when DIPPING / OVERSOLD) did best:

| SL:TP | Trades | Won | Average | p-value |
|---|---|---|---|---|
| 1:1 | 516 | 55.0% | +0.12R | 0.002 (but +0.05R when entered an hour late) |
| **1:1.5 (the signal)** | 356 | 39.6% | +0.08R | 0.10, not proven |
| 1:2 | 293 | 31.4% | +0.14R | 0.05, not proven |

The owner chose 1:1.5. The signal is shown to the owner only, marked 🧪, and
paper-traded live; the live record beside it is what will settle it. Re-run it with
Actions → **Backtest** → *plans only*. The bot places no orders and checks spot every
few minutes, so it can miss a brief touch: keep the real SL at your broker.

**📐 `/alert` context:** when you set a price alert, the reply also says which range
the target sits in ("inside the 1 month 80% range"), or that it is beyond even the
6-month one. The ranges describe where gold ended in past cases, not whether it
touched a price on the way, so this understates how reachable a target is.

**Calibration watchdog:** if the nightly calibration has not landed for 48 hours,
the owner gets one Telegram warning a day until it does (`/predict` drops the
ranges at 7 days). `/status` shows when it last ran, how far its daily data
reaches, and whether the baht side is there.

**Monthly accuracy report:** on the 1st of each month (07:00 Bangkok),
**Actions → Monthly Report** runs `monthly_report.py` for the month just ended
and puts a one-page summary in the run's summary and its `monthly-report`
artifact: the bot's live UP/DOWN hit-rate and range record (from the Gist),
the walk-forward direction bench on two years of Yahoo gold, the shipped range
band replayed on the month with misses split below and above and its mean
width, an out-of-sample replay of only the evenings after the trend sides were
fitted (`rangecast.TREND_SIDES_FITTED_TO`), and whether the trend sides have
drifted enough (0.15 sigma) to refit. Direction is judged on one primary
horizon (24h) for live and bench alike: the hit rate with its 95% Wilson
interval against always guessing UP on the same windows, an edge only when the
whole interval clears it. Every UP/DOWN call the bot shows is labelled
"🧪 experimental, no proven edge". One month holds about 22
evenings, so its range rate moves ±17 points by chance; the 2-year row is the
one to judge the band on. It also lists the 1-week to 6-month ranges' replay
(dollar and baht) and the weekly live record. Run it by hand with a `YYYY-MM` for any other month.

**Reliability:** price history is stored hourly (alert checks still run every 5
minutes); if the monitor itself crashes, the owner gets a 🛑 Telegram alert instead
of silent failure; Telegram rate limits (429) are respected with retry; owner
commands fail closed if `TELEGRAM_CHAT_ID` is unset.

**Dead token → red run:** a revoked `TELEGRAM_BOT_TOKEN` cannot report itself —
the alert would need the same token. Every Telegram call is deliberately
error-swallowing, so the symptom used to be a *green run that sent nothing*.
Both entrypoints now detect a 401 and exit non-zero, turning the Actions run red
so GitHub emails you.

**Webhook watchdog:** a webhook that is *registered but rejecting updates* is the
worst failure mode here — the poller self-disables because a webhook exists, the
webhook drops everything, and nothing raises. Commands just stop. Both the monitor
and the poller now check `getWebhookInfo` and send the owner a 🛑 alert (at most
once every 6h) naming the Telegram error and the fix. The check lives in the
**monitor** as well as the poller, because the poller workflow can itself be
disabled.

---

## 🌐 Language (English / မြန်မာ / ไทย)

Every alert and command reply is localised per user.

```
/lang          # show the current language + options
/lang en       # English
/lang my       # မြန်မာ  (default)
/lang th       # ไทย
```

The choice is stored per chat alongside the other notification preferences and
shows up in `/settings`. **Myanmar stays the default**, so existing users see
no change unless they opt in. Aliases are accepted (`english`, `mm`, `ไทย`, …).

Broadcasts are rendered **once per language present among the recipients** —
a 500-subscriber alert still builds at most three message bodies.

Indicator and ticker names (RSI, MACD, DXY, VIX, USD/oz) are deliberately left
untranslated; they read as symbols in all three locales.

**Adding a language:** add its code to `LANGUAGES` and `_ALIASES` in
`i18n.py`, then fill in the new entry for every key in `STRINGS`. The test
suite fails on any missing translation or mismatched `{placeholder}` set, so
an incomplete language cannot ship silently.

---

## 📅 Event Calendar (TA တစ်ခုတည်း မလုံလောက်ရခြင်း)

Technical indicators describe what the price *has done*. They say nothing about
a Fed decision landing in twenty minutes — and that is where gold's largest
moves come from. `events.py` adds the timing of scheduled US releases:

| | |
|---|---|
| 🏛 FOMC | Rate decision, 14:00 ET |
| 📈 CPI | US inflation, 08:30 ET |
| 👷 NFP | Non-Farm Payrolls, 08:30 ET first Friday (generated, marked *estimated*) |
| 🧾 PCE | US PCE inflation, 08:30 ET |

What it does with them:

- **Before** a release — alerts carry `⚠️ FOMC rate decision in 0h 30m — expect volatility`
- **After** one — `📰 FOMC rate decision just released — this move is likely event-driven`
- **Inside either window** — the TA signal is still shown but explicitly flagged
  as unreliable, because "RSI oversold" 20 minutes before CPI means very little
- **Daily messages** — the morning and evening summaries list anything due in
  the next 24h
- **`/events`** — the next few releases with a countdown, in your language

It also feeds the ML model two new features, `hours_to_event` and
`in_event_window`. Every other feature is derived from the price series itself,
which is a large part of why the models honestly report no edge on a
near-random walk; event timing is the first genuinely **exogenous** input.

> ⚠️ **This calendar is hand-maintained and must be kept current.** Dates are
> the one part of the feature that cannot be derived or tested into
> correctness. Top up `CALENDAR` in `events.py` once a year from
> [federalreserve.gov](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)
> and [bls.gov](https://www.bls.gov/schedule/news_release/cpi.htm).
> `/events` warns the owner when fewer than 45 days remain.

**It does not predict direction.** It says *something scheduled is happening* —
a fact about the calendar, not a forecast about the price.

---

## 🔍 Market Regime (အကြောင်းရင်း မသိဘဲ ဈေးလှုပ်ရှားမှု ရှာဖွေခြင်း)

The event calendar covers moves you can see coming. This covers the rest: it
detects that *something happened* without needing to know what. Two independent
checks, both from data the bot already has — no news feed, no API, no key.

**1. Volatility regime.** Compares realized volatility over the last 6h against
its own 7-day baseline. A jump is the fingerprint of news landing, whatever the
news was.

```
⚡ Volatility 2.6× normal — larger moves than usual
🌪 Volatility 7.5× normal — something is moving this market
❗ Last move -1.00% — 7.9σ vs its own baseline, worth checking the news
```

The baseline deliberately **excludes** the recent window. Including it would let
a spike inflate the very baseline it is measured against — which is how naive
versions of this end up never firing.

**2. Driver divergence.** Gold usually falls when the dollar and yields rise.
When it climbs against **both** at once, the move is not a rates story:

```
🛡 Gold rising against BOTH a stronger dollar and higher yields
   — safe-haven bid, not a rates move
🩸 Gold falling despite a weaker dollar and lower yields
   — looks like forced selling
```

DXY and US10Y are already fetched for `/macro`, so this costs nothing extra.
Yield moves are compared in **percentage points** (3bp deadband), not percent —
for a 10Y near 4.5%, a "0.10% change" is ~0.005pp, i.e. nothing.

The two are complementary: a steady one-directional drift has *low* volatility
(all moves the same sign) but still trips the single-bar shock check and the
divergence check.

Shown in alerts and the evening summary only when something is actually
unusual — a quiet market adds no lines. `/macro` always shows the current
regime. Neither check predicts direction; one says "this move is unusually
large", the other "this move is not explained by the usual drivers".

---

## 📰 သတင်းခေါင်းစဉ်များ (အခြေအနေ သိရှိရန်သာ)

The final piece answers the question the other two provoke: *"something just
happened — what was it?"*

`/news` shows recent gold-related headlines from **Google News RSS** (free,
keyless), falling back to [GDELT](https://www.gdeltproject.org/) if that fails.
GDELT was the original primary and proved unusable alone: it answers HTTP 429
on most calls from shared/serverless IPs, and its relevance for this query is
poor (mining-company earnings calls, unrelated market wraps). In alerts they appear
**only when the regime detector or the event calendar already flagged
something**, so headlines always arrive as an explanation for a move the bot
detected by other means — never as a standalone prompt to act. That also keeps
the fetch off the hot path for the ~288 quiet runs a day.

**What this deliberately does NOT do:**

- ❌ No sentiment scoring
- ❌ No direction inferred from a headline
- ❌ Never feeds a buy/sell signal, an alert threshold, or an ML feature

Headline sentiment maps poorly onto gold's actual reaction — the same
"conflict escalates" story can precede a rally or a fade depending on
positioning, and the sign is not stable enough to trade on. Presenting it as a
signal would contradict the honest-metrics posture the rest of this project
holds to. Two tests exist purely to keep that boundary from eroding: one
asserts no headline ever reaches the model, another fails if `news.py` ever
grows a `sentiment` / `bullish` / `signal` function.

Headlines are third-party text, so titles, URLs and domains are all
HTML-escaped before they reach Telegram.

---

## 📁 Files

```
goldmonitor/
├── gold_monitor.py          # Main monitor (alerts, summaries) — cron entrypoint
├── events.py                # Scheduled FOMC/CPI/NFP calendar + event windows
├── regime.py                # Volatility regime + gold/driver divergence
├── news.py                  # GDELT headlines — display only, no sentiment
├── i18n.py                  # Translation catalogue (en / my / th) + t()
├── predictor.py             # TA indicators + ML prediction (honest OOS eval)
├── rangecast.py             # 24h expected-range forecast + its live record
├── longrange.py             # 1-week to 6-month ranges (USD + baht bar), weekly live record
├── backtest.py              # Offline walk-forward bench for the predictor
├── monthly_report.py        # Month-end accuracy summary (live record + bench)
├── storage.py               # GitHub Gist persistent storage
├── goldapi.py               # Price + FX fetch, multi-source fallback (shared)
├── gold_format.py           # Price formatting helpers (shared)
├── bot_core.py              # Telegram I/O + all /command handlers + dispatch (shared)
├── bot_commands.py          # Polling entrypoint (thin) — self-disables if webhook set
├── api/
│   └── webhook.py           # Vercel webhook entrypoint (thin, instant replies)
├── tests/                   # pytest suite (math, portfolio, dispatch, fallbacks)
├── setup_gist.py            # One-time Gist setup script
├── setup_webhook.py         # Webhook setup script
├── vercel.json              # Vercel deployment config
├── requirements.txt         # Runtime dependencies (webhook + poller)
├── requirements-ml.txt      # + numpy/scikit-learn, training only
├── requirements-dev.txt     # + pytest for tests
├── .github/workflows/
│   ├── gold_monitor.yml     # Price check (cron)
│   ├── bot_commands.yml     # Command polling (fallback to webhook)
│   ├── tests.yml            # pytest on every PR
│   ├── backtest.yml         # Manual: run backtest.py on 2y of hourly gold
│   └── monthly-report.yml   # 1st of the month: monthly_report.py
└── README.md
```

> ⚡ **Webhook vs polling:** the Vercel webhook gives instant replies. Telegram
> rejects `getUpdates` (HTTP 409) while a webhook is set, so the polling job now
> auto-disables when a webhook is configured — the two no longer conflict. Use
> the webhook as primary; polling is the keyless fallback.

> 🧪 **Tests:** `pip install -r requirements-dev.txt && pytest` — also run in CI on every pull request and push to `main`, on Python 3.11 and 3.12.
