"""R10 一鍵全 101 檔跨市場即時戰報 × 全日 54 時段 5 分鐘預測 × LINE 純文字自動切篇引擎（單檔扁平架構）.

核心模組（模組 41 & 42）：
- 模組 41｜⚡ 一鍵跨市連線與全日 54 時段（09:00–13:30）每 5 分鐘規則式情境估算引擎（未經回測校準）：
  平行連線最新華爾街終盤（費半、博通、美光、輝達、超微、谷哥、台積電 ADR、那指期、VIX、美債、美元、日圓、油金、BTC）
  與台股加權／台指期貨，結合 60 日波浪費波防線，自動產出四版本條件機率矩陣與全 54 時段 5 分鐘節奏表。
- 模組 42｜📋 2330 & ★8039 波浪三維度硬驗證 ＋ 全 101 檔自選股戰報 ＋ LINE 記事本 5,000 字自動切篇一鍵複製：
  串接 mobile_chip_hub.analyze_elliott_wave_v11() 與 quant_enhancer.FULL_WATCHLIST_67，平行掃描全 101 檔（含 ★8039 台虹與台積電擴廠 6 檔），
  封裝為零 HTML 標籤、每篇嚴格 <= 5,000 字元之 LINE 純文字一鍵複製框，支援預設極淨白科技與深空曜石雙主題。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from html import escape as escape_txt
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Callable

import numpy as _np
import pandas as pd
import streamlit as st
import yfinance as yf

try:
    from macro_weekly_radar import (
        UPCOMING_MACRO_EVENTS,
        WEEKLY_BASELINE_DATE,
        WEEKLY_MACRO_CONTEXT,
        fetch_global_weekly_radar_snapshot,
    )
except Exception:
    UPCOMING_MACRO_EVENTS = []
    WEEKLY_BASELINE_DATE = "最新基準"
    WEEKLY_MACRO_CONTEXT = {}
    fetch_global_weekly_radar_snapshot = None

try:
    from mobile_chip_hub import analyze_elliott_wave_v11
except Exception:
    analyze_elliott_wave_v11 = None

from desk_ui import policy as _policy

try:
    from quant_enhancer import FULL_WATCHLIST_67, RESTRICTED_CODES
except Exception:
    FULL_WATCHLIST_67 = list(_policy.WATCHLIST_78)
    RESTRICTED_CODES = set(_policy.BLOCKED_CODES)

TAIPEI_TZ = timezone(timedelta(hours=8))
DISCLAIMER_LINE = "⚠️ 僅供量化研究參考，非投資建議，最終決策由使用者自行負責。不做空、不當沖、零槓桿。"
DIVIDER = "━━━━━━━━━━━━━━"

# 華爾街核心連線清單
WALL_STREET_TARGETS: list[tuple[str, str, str]] = [
    ("DJI", "^DJI", "道瓊"),
    ("SPX", "^GSPC", "標普500"),
    ("IXIC", "^IXIC", "那斯達克"),
    ("SOX", "^SOX", "費城半導體"),
    ("AVGO", "AVGO", "博通"),
    ("MU", "MU", "美光"),
    ("NVDA", "NVDA", "輝達"),
    ("AMD", "AMD", "超微"),
    ("GOOGL", "GOOGL", "谷哥"),
    ("TSM", "TSM", "台積電ADR"),
    ("NQ", "NQ=F", "那指期貨"),
    ("VIX", "^VIX", "VIX恐慌"),
    ("TNX", "^TNX", "10Y美債"),
    ("DXY", "DX-Y.NYB", "美元指數"),
    ("EUR", "EURUSD=X", "歐元兌美元"),
    ("US2Y", "UST-2Y", "2Y美債"),            # 美國財政部官方每日殖利率；Yahoo 的 2YY=F 幾乎沒有成交
    ("JPY", "JPY=X", "美元兌日圓"),
    ("TWD", "TWD=X", "美元兌台幣"),
    ("GOLD", "GC=F", "黃金期貨"),
    ("WTI", "CL=F", "WTI原油"),
    ("BRENT", "BZ=F", "布蘭特原油"),
    ("BTC", "BTC-USD", "BTC比特幣"),
    ("WTX", "WTX=F", "台指期貨"),
]

# R10：戰報日曆（台灣時間）。來源已查證：美國 12/23 公布 PCE 與第三季 GDP；12/24 美股美東 13:00 提前收盤、
# 12/25 聖誕節休市；台股 12/25（五）行憲紀念日休市；2027/1/1 台美股皆休市。過期事件自動不顯示。
WARROOM_CALENDAR: list[dict[str, str]] = [
    {"dt": "2026-12-23 21:30", "label": "12/23 (三) 21:30", "event": "🇺🇸 美國 PCE 物價與第三季 GDP", "impact": "高"},
    {"dt": "2026-12-25 02:00", "label": "12/25 (五) 02:00", "event": "🇺🇸 美股平安夜提前收盤（美東 13:00）", "impact": "中"},
    {"dt": "2026-12-25 09:00", "label": "12/25 (五)", "event": "🇹🇼 台股休市（行憲紀念日）＋🇺🇸 美股聖誕節休市", "impact": "休市"},
    {"dt": "2027-01-01 09:00", "label": "1/1 (五)", "event": "🇹🇼 台股・🇺🇸 美股元旦休市", "impact": "休市"},
]


def upcoming_events(now_tw: datetime | None = None) -> list[dict[str, str]]:
    """合併週報事件與戰報日曆，只留尚未結束者（事件時間後 2 小時內仍列出），依時間排序。"""
    now_tw = (now_tw or datetime.now(TAIPEI_TZ)).astimezone(TAIPEI_TZ)
    out, seen = [], set()
    for e in [*UPCOMING_MACRO_EVENTS, *WARROOM_CALENDAR]:
        try:
            at = datetime.strptime(e["dt"], "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI_TZ)
        except (KeyError, ValueError):
            continue
        if at + timedelta(hours=2) >= now_tw and e["event"] not in seen:
            seen.add(e["event"])
            out.append((at, e))
    return [e for _, e in sorted(out, key=lambda x: x[0])]


# R10：101 檔群組顯示順序與標題（來源 desk_ui/policy.py）
DELISTED_GROUP = "🚫已下市"
GROUP_DISPLAY_ORDER: list[tuple[str, str]] = [
    *[(k, f"{n}. {t}") for n, (k, t) in enumerate(_policy.GROUP_TITLES, 1)],
    ("📌我的自選", f"{len(_policy.GROUP_TITLES) + 1}. 📌 我的自選股（不在內建清單者）"),
    (DELISTED_GROUP, f"{len(_policy.GROUP_TITLES) + 2}. 🚫 已下市（保留歷史紀錄，不給買賣點）"),
]
MY_GROUP = "📌我的自選"
_CODE_RE = re.compile(r"[0-9]{4,6}[A-Z]?")


def build_watchlist_specs(extra_symbols=None, base_codes=None, lookup=None) -> list[tuple[str, str, str, str, str]]:
    """內建清單加上使用者自選股（去重；已下市代號歸入已下市組）。extra_symbols 為 [(yf 代號, 名稱), ...]。

    R10：base_codes 為「⭐ 我的清單」的代號順序；給定時只保留清單內的內建標的，清單外的代號當自選股加入。"""
    builtin = {s[0]: s for s in FULL_WATCHLIST_67}
    # lookup：只用來查清單外代號的市場別（.TWO）與名稱，不會因此加進清單
    known = {}
    for item in [*(extra_symbols or []), *(lookup or [])]:
        try:
            sym, name = item
        except (TypeError, ValueError):
            continue
        known.setdefault(re.sub(r"\.TWO?$", "", str(sym or "").strip().upper()), (sym, name))
    if base_codes:
        order = [str(c).strip().upper() for c in base_codes if str(c).strip()]
        specs = [builtin[c] for c in dict.fromkeys(order) if c in builtin]
        extra_symbols = [known.get(c, (c, c)) for c in order if c not in builtin] + list(extra_symbols or [])
    else:
        specs = list(FULL_WATCHLIST_67)
    seen = {s[0] for s in specs}
    for item in extra_symbols or []:
        try:
            sym, name = item
        except (TypeError, ValueError):
            continue
        sym = str(sym or "").strip().upper()
        code = sym.rsplit(".", 1)[0] if sym.endswith((".TW", ".TWO")) else sym
        if not _CODE_RE.fullmatch(code) or code in seen:
            continue
        if not sym.endswith((".TW", ".TWO")):
            sym = f"{code}.TW"
        clean = re.sub(r"[<>\"'`\x00-\x1f]", "", str(name or code))[:16] or code
        # 已下市代號仍列出（歸入已下市組，只顯示下市說明，不查價）
        specs.append((code, sym, clean, DELISTED_GROUP if code in RESTRICTED_CODES else MY_GROUP, "個股"))
        seen.add(code)
    return specs


def collect_extra_symbols(tw_favorites=None, stock_names=None, session=None, typed: str = "") -> list[tuple[str, str]]:
    """彙整要加進戰報的代號：自選清單、行動籌碼室自選卡、庫存動態持股、手動追加（逗號分隔）。"""
    names = stock_names or {}
    pool: list[str] = [str(x) for x in (tw_favorites or []) if isinstance(x, str)]
    sess = session or {}
    for row in sess.get("mc_watchlist") or []:
        if isinstance(row, dict) and row.get("code"):
            pool.append(str(row.get("yf_ticker") or row["code"]))
    pf = sess.get("pf_table")
    if isinstance(pf, pd.DataFrame) and "代號" in pf.columns:
        pool.extend(str(x) for x in pf["代號"].dropna().tolist())
    for tok in re.split(r"[,，、\s]+", typed or ""):
        if tok.strip():
            pool.append(tok.strip())
    out: list[tuple[str, str]] = []
    for raw in pool[:200]:
        sym = raw.strip().upper()
        code = sym.rsplit(".", 1)[0] if sym.endswith((".TW", ".TWO")) else sym
        if not sym.endswith((".TW", ".TWO")):
            sym = f"{code}.TWO" if f"{code}.TWO" in names else f"{code}.TW"
        out.append((sym, names.get(sym) or names.get(code) or code))
    return out


def _quote_time(q, now):
    remote = q.get("_source_now")
    if isinstance(remote, datetime) and remote.tzinfo and remote.date() == now.date():
        if 0 < (remote-now).total_seconds() <= 20:
            return remote
    return now


def ma_tag(code: str, above_ma20: bool, v_ratio: float, chg_pct: float) -> str:
    if code in _policy.LEVERAGED_ETFS:
        return "槓桿 ETF・反彈遇壓分批調節"
    if above_ma20:
        return "站穩月線量增・ROD分批觀察" if v_ratio >= 1.1 else "守穩月線・拉回限價"
    return "跌停/重挫消化・09:30前禁接刀" if chg_pct <= -8.5 else "月線下方整理・防禦觀望"


def apply_live_quotes(rows: list[dict[str, Any]], quotes: dict[str, dict[str, Any]] | None,
                      now: datetime | None = None) -> list[dict[str, Any]]:
    """用證交所當日實際成交價覆蓋日線收盤。參考價（未成交）不覆蓋；每列標示價格來源與時間。"""
    now = (now or datetime.now(TAIPEI_TZ)).astimezone(TAIPEI_TZ)
    from stock_analysis_v117 import regular_trade
    from market_live import delayed_close
    from market_screener_v1110 import quarter_average
    today = now.strftime("%Y%m%d")
    out = []
    for r in rows:
        row = dict(r)
        q = (quotes or {}).get(row.get("yf_sym") or "")
        live_ok = False
        if not row.get("restricted") and isinstance(q, dict) and q.get("is_trading") is True \
                and q.get("date_str") == today:
            try:
                px, prev = float(q["match_price"]), float(q.get("yesterday_close") or 0)
                tick = str(q.get("time") or "")
                sym = row.get("yf_sym") or ""
                market = "otc" if sym.endswith(".TWO") else "tse"
                late = delayed_close(q, _quote_time(q, now))
                live_ok = ((regular_trade(q, _quote_time(q, now)) or late) and not isinstance(q["yesterday_close"], bool)
                           and math.isfinite(prev) and prev > 0 and q.get("market", market) == market
                           and q.get("code", row.get("code")) == row.get("code"))
            except (TypeError, ValueError, KeyError, OverflowError):
                live_ok = False
        if live_ok:
            row["live"] = True
            row["src"] = f"延後收盤 {tick}" if late else f"成交 {tick}"
            row["close"] = round(px, 2)
            row["chg_pct"] = round((px / prev - 1.0) * 100.0, 2)
            row["live_prev"] = prev
            row["_retag"] = True
            row["live_ohl"] = tuple(q.get(k) for k in ("open", "high", "low"))
            try:
                row["vol_lots"] = int(q.get("lots") or row.get("vol_lots") or 0)
            except (TypeError, ValueError):
                pass
            if row.get("ok") and row.get("ma20"):
                row["above_ma20"] = px >= float(row["ma20"])
            elif not row.get("ok"):
                row.update(ok=True, ma20=None, above_ma20=None, est_lo=None, est_hi=None, up_prob=None,
                           tag="均線資料不足・僅列即時價")
        else:
            row["live"] = False
            if row.get("ok"):
                row["src"] = f"日線 {row.get('bar_date', '')}".strip()
        if row.pop("_retag", False) and row.get("ma20") and "v_ratio" in row:
            # 盤中站上或跌破月線時，位階說明要跟著改，不能停在昨天
            row["tag"] = ma_tag(row["code"], row["above_ma20"], row["v_ratio"], row["chg_pct"])
        if "quarter_basis" in row:
            row["ma60"] = quarter_average(row["quarter_basis"], now.date(), px if live_ok else None)
        out.append(row)
    return out


def watchlist_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    active = [r for r in rows if not r.get("restricted")]
    live = sum(1 for r in active if r.get("live"))
    daily = sum(1 for r in active if r.get("ok") and not r.get("live"))
    return {"total": len(rows), "live": live, "daily": daily, "pending": len(active) - live - daily,
            "restricted": len(rows) - len(active)}


def _is_dark_mode() -> bool:
    try:
        ud = st.session_state.get("user_data", {})
        if isinstance(ud, dict):
            return "深空曜石" in str(ud.get("ui_theme", ""))
    except Exception:
        pass
    return False


def _safe_f(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _next_tw_trading_day(now_tw: datetime) -> tuple[str, str, str]:
    """依目前台灣時間判斷目標交易日與盤勢階段（盤前／盤中含10點開盤確認／盤後次日）."""
    wd_map = ["一", "二", "三", "四", "五", "六", "日"]
    hm = now_tw.strftime("%H:%M")

    from stock_analysis_v117 import _is_tw_trading_day
    if _is_tw_trading_day(now_tw.date()) and "09:00:00" <= now_tw.strftime("%H:%M:%S") < "13:30:00":
        target_dt = now_tw
        if hm < "10:00":
            phase = "盤中開盤換手期（09:00–10:00 禁追高／靜待 10:00 確認點）"
        else:
            phase = f"盤中即時推演（已過 10:00 確認點・目前 {hm}）"
    elif _is_tw_trading_day(now_tw.date()) and hm < "09:00":
        target_dt = now_tw
        phase = "今日盤前開盤預測（鎖定 09:00 開盤與 10:00 確認點）"
    else:
        target_dt = now_tw + timedelta(days=1)
        while not _is_tw_trading_day(target_dt.date()):
            target_dt += timedelta(days=1)
        phase = "次一交易日開盤與全日預測（鎖定 09:00 開盤與 10:00 確認點）"

    date_str = target_dt.strftime("%Y/%m/%d")
    short_date = target_dt.strftime("%m/%d")
    wd_str = wd_map[target_dt.weekday()]
    return date_str, f"週{wd_str}({short_date})", phase


def _inject_warroom_css() -> None:
    """注入 Quiet Precision Terminal 戰報中心雙主題卡片樣式."""
    dark = _is_dark_mode()
    if dark:
        c = {
            "bg": "#151B23",
            "sub": "#151B23",
            "bdr": "#252F3D",
            "sbdr": "#252F3D",
            "tp": "#F0F3F6",
            "ts": "#CBD5E1",
            "tm": "#9AA5B4",
            "acc": "#56B4C6",
            "acc_bg": "rgba(86, 180, 198, 0.14)",
            "up": "#F26B7E",
            "dn": "#36C999",
            "wn": "#E8A849",
            "sh": "0 1px 2px rgba(0,0,0,0.28)",
        }
    else:
        c = {
            "bg": "#FFFFFF",
            "sub": "#FFFFFF",
            "bdr": "#E2E5E9",
            "sbdr": "#E2E5E9",
            "tp": "#14171A",
            "ts": "#525A65",
            "tm": "#57606A",
            "acc": "#0F5C6E",
            "acc_bg": "#E5F1F4",
            "up": "#C8233F",
            "dn": "#037D58",
            "wn": "#A15C07",
            "sh": "0 1px 2px rgba(20,23,26,0.04)",
        }

    st.markdown(
        f"""
        <style>
        .wr-hero {{
            background: {c['bg']};
            border: 1px solid {c['bdr']};
            border-radius: 12px;
            padding: 14px 16px;
            margin-bottom: 10px;
            box-shadow: {c['sh']};
        }}
        .wr-hero-top {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 6px;
            margin-bottom: 6px;
        }}
        .wr-title {{ font-size: 1.0rem; font-weight: 700; letter-spacing: -0.015em; color: {c['tp']}; }}
        .wr-badge {{
            font-size: 0.72rem; font-weight: 700; color: {c['acc']};
            background: {c['acc_bg']}; border: 1px solid {c['bdr']};
            border-radius: 6px; padding: 2px 8px; white-space: nowrap;
            font-family: "JetBrains Mono", ui-monospace, monospace;
        }}
        .wr-sub {{ font-size: 0.78rem; color: {c['ts']}; line-height: 1.5; }}
        .wr-kpi-grid {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 10px;
            margin-bottom: 10px;
        }}
        .wr-kpi {{
            background: {c['sub']};
            border: 1px solid {c['sbdr']};
            border-radius: 10px;
            padding: 10px 12px;
            box-shadow: {c['sh']};
        }}
        .wr-kpi-lbl {{ font-size: 0.74rem; color: {c['tm']}; font-weight: 600; }}
        .wr-kpi-val {{ font-size: 1.05rem; font-weight: 700; color: {c['tp']}; margin-top: 2px; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        .wr-kpi-sub {{ font-size: 0.74rem; color: {c['ts']}; margin-top: 2px; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        .wr-part-hdr {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 6px;
            background: {c['sub']};
            border: 1px solid {c['bdr']};
            border-radius: 10px;
            padding: 9px 12px;
            margin: 10px 0 6px 0;
        }}
        .wr-part-title {{ font-size: 0.86rem; font-weight: 700; color: {c['tp']}; }}
        .wr-part-len {{ font-size: 0.74rem; font-weight: 600; color: {c['acc']}; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        @media (max-width: 400px) {{
            .wr-kpi-grid {{ grid-template-columns: 1fr; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# ==============================================================================
# 一、 平行即時資料抓取管線（純執行緒安全・零捏造・缺失標註 ★待核對）
# ==============================================================================
def _fetch_single_quote_raw(sym: str) -> dict[str, Any]:
    try:
        h = yf.Ticker(sym).history(period="10d", interval="1d", timeout=4)
        if h is None or h.empty:
            return {"ok": False, "symbol": sym}
        if isinstance(h.columns, pd.MultiIndex):
            h.columns = h.columns.get_level_values(0)
        closes = pd.to_numeric(h["Close"], errors="coerce").dropna()
        if len(closes) < 2:
            return {"ok": False, "symbol": sym}
        c1, c0 = float(closes.iloc[-1]), float(closes.iloc[-2])
        diff = c1 - c0
        pct = (diff / c0 * 100.0) if c0 > 0 else 0.0
        return {
            "ok": True,
            "symbol": sym,
            "price": c1,
            "prev": c0,
            "diff": diff,
            "pct": round(pct, 2),
            "last_date": str(closes.index[-1])[:10],
        }
    except Exception:
        return {"ok": False, "symbol": sym}


TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                "{0}/all?type=daily_treasury_yield_curve&field_tdr_date_value={0}&page&_format=csv")


def parse_treasury_2y(text: str, today) -> dict[str, Any]:
    """財政部 CSV → 2 年期殖利率；超過 7 天沒更新、缺值或格式不符都回傳 ok=False。"""
    import csv
    import io
    rows = []
    for r in csv.DictReader(io.StringIO(text or "")):
        v = _safe_f(r.get("2 Yr"))
        try:
            day = datetime.strptime(str(r.get("Date")), "%m/%d/%Y").date()
        except ValueError:
            continue
        if v and 0 < v < 30:
            rows.append((day, v))
    rows.sort()
    if len(rows) < 2 or not 0 <= (today - rows[-1][0]).days <= 7:
        return {"ok": False, "symbol": "UST-2Y"}
    (_, c0), (day, c1) = rows[-2:]
    return {"ok": True, "symbol": "UST-2Y", "price": c1, "prev": c0, "diff": c1 - c0, "pct": round((c1 / c0 - 1) * 100, 2),
            "last_date": day.isoformat(), "source": "美國財政部"}


def _fetch_us2y(now: datetime | None = None) -> dict[str, Any]:
    import requests
    today = (now or datetime.now(TAIPEI_TZ)).date()
    for year in (today.year, today.year - 1):      # 年初還沒有兩筆資料時改讀前一年
        try:
            r = requests.get(TREASURY_CSV.format(year), timeout=(2.0, 6.0), headers={"User-Agent": "Mozilla/5.0"})
            got = parse_treasury_2y(r.text if r.status_code == 200 else "", today)
        except Exception:
            continue
        if got["ok"]:
            return got
    return {"ok": False, "symbol": "UST-2Y"}


def next_session_base(index, now_tw: datetime) -> bool:
    """盤前、收盤後到下一次開盤之間，最近一個交易日的收盤就是下一交易日的基準。
    開盤後還停在前一日，或中間缺了交易日，都不能當基準。"""
    from stock_analysis_v117 import _is_tw_trading_day, missed_trading_days
    if not index or index.get("status") != "前次收盤":
        return False
    if _is_tw_trading_day(now_tw.date()) and now_tw.strftime("%H:%M") >= "09:00":
        return False
    return missed_trading_days(index["day"], now_tw.date()) == 0


def light_reason(vix_px, spx_px, jpy_px) -> str:
    """燈號是哪一條規則觸發的。"""
    out = []
    if vix_px is not None and vix_px >= 20:
        out.append(f"VIX {vix_px:.2f} 達 {'25' if vix_px >= 25 else '20'} 以上")
    if spx_px is not None and spx_px < 7000:
        out.append(f"標普 {spx_px:,.0f} 跌破 7,000")
    if jpy_px is not None and jpy_px >= 160:
        out.append(f"美元兌日圓 {jpy_px:.2f} 達 160 警戒線")
    return "、".join(out)


def taifex_session(now: datetime) -> str:
    """台指期目前該看哪一盤：'0' 日盤（08:45–15:00）、'1' 夜盤（15:00–隔日 08:45，週末沿用週五夜盤）。"""
    from stock_analysis_v117 import _is_tw_trading_day
    if now.tzinfo is not None:
        now = now.astimezone(TAIPEI_TZ)
    hm = now.hour * 100 + now.minute
    return "0" if _is_tw_trading_day(now.date()) and 845 <= hm < 1500 else "1"


def parse_taifex(payload: dict[str, Any], session: str) -> dict[str, Any]:
    """期交所行情網近月台指期 → 戰報報價格式；沒有成交價回傳 ok=False，不補數字。"""
    suffix = "-F" if session == "0" else "-M"
    for x in ((payload or {}).get("RtData") or {}).get("QuoteList") or []:
        sym = str(x.get("SymbolID", ""))
        if re.fullmatch(r"TXF[A-Z][0-9]" + suffix, sym):   # 排除價差合約（如 TXFA7/B7-F）
            last, ref = _safe_f(x.get("CLastPrice")), _safe_f(x.get("CRefPrice"))
            if not last or not ref or last <= 0 or ref <= 0:
                continue        # 結算日近月沒有成交時，改看次月
            d, t = str(x.get("CDate", "")), str(x.get("CTime", "")).zfill(6)
            return {"ok": True, "symbol": sym, "price": last, "prev": ref, "diff": last - ref,
                    "pct": round((last / ref - 1) * 100, 2), "last_date": f"{d[:4]}-{d[4:6]}-{d[6:8]}",
                    "session": "日盤" if session == "0" else "夜盤", "time": f"{t[:2]}:{t[2:4]}", "source": "期交所"}
    return {"ok": False, "symbol": "TXF"}


def _fetch_taifex_quote(now: datetime | None = None) -> dict[str, Any]:
    """R11.7：Yahoo 沒有台指期報價，改讀期交所行情網（唯讀公開資料）。"""
    import requests
    first = taifex_session(now or datetime.now(TAIPEI_TZ))

    def _one(session):
        r = requests.post("https://mis.taifex.com.tw/futures/api/getQuoteList", timeout=(2.0, 4.0),
                          json={"MarketType": session, "SymbolType": "F", "KindID": "1", "CID": "TXF", "ExpireMonth": "",
                                "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"},
                          headers={"User-Agent": "Mozilla/5.0", "Referer": "https://mis.taifex.com.tw/futures/",
                                   "Origin": "https://mis.taifex.com.tw"})
        return parse_taifex(r.json(), session)

    for session in (first, "0" if first == "1" else "1"):   # 這一盤還沒有成交時，沿用前一盤（畫面會標日盤／夜盤與時間）
        try:
            got = _one(session)
        except Exception:
            continue
        if got["ok"]:
            return got
    return {"ok": False, "symbol": "TXF"}


def fetch_taifex_night() -> dict[str, Any]:
    """R18.2：最近一場台指夜盤（15:00～隔日 05:00）；日盤時段也能查到已收盤的那一場。"""
    import requests
    r = requests.post("https://mis.taifex.com.tw/futures/api/getQuoteList", timeout=(2.0, 5.0),
                      json={"MarketType": "1", "SymbolType": "F", "KindID": "1", "CID": "TXF", "ExpireMonth": "",
                            "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"},
                      headers={"User-Agent": "Mozilla/5.0", "Referer": "https://mis.taifex.com.tw/futures/",
                               "Origin": "https://mis.taifex.com.tw"})
    return parse_taifex(r.json(), "1")


def _build_wave_df_from_hist(hist: pd.DataFrame | None) -> pd.DataFrame | None:
    if hist is None or hist.empty or len(hist) < 20:
        return None
    h = hist.copy()
    if isinstance(h.columns, pd.MultiIndex):
        h.columns = h.columns.get_level_values(0)
    df = h[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
    df = df[df["Close"] > 0]
    if len(df) < 20:
        return None

    df["ma5"] = df["Close"].rolling(5, min_periods=3).mean()
    df["ma20"] = df["Close"].rolling(20, min_periods=10).mean()
    df["ma60"] = df["Close"].rolling(60, min_periods=30).mean()
    ema12 = df["Close"].ewm(span=12, adjust=False).mean()
    ema26 = df["Close"].ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    macd = dif.ewm(span=9, adjust=False).mean()
    df["dif"] = dif
    df["osc"] = dif - macd
    df["volume_lots"] = (df["Volume"] / 1000.0).round(0)

    return pd.DataFrame(
        {
            "date": [idx.strftime("%y/%m/%d") for idx in df.index],
            "open": df["Open"].values,
            "high": df["High"].values,
            "low": df["Low"].values,
            "close": df["Close"].values,
            "ma5": df["ma5"].values,
            "ma20": df["ma20"].values,
            "ma60": df["ma60"].values,
            "volume_lots": df["volume_lots"].values,
            "dif": df["dif"].values,
            "osc": df["osc"].values,
        }
    )


def _col_f64(df: pd.DataFrame, col: str) -> _np.ndarray:
    s = df[col]
    if pd.api.types.is_numeric_dtype(s.dtype):
        return s.to_numpy(dtype=float, copy=False)
    return pd.to_numeric(s, errors="coerce").to_numpy(dtype=float, copy=False)


def _dl_bars(df: pd.DataFrame, n: int = 270) -> dict[str, Any] | None:
    """R11.6：每日目標價與回檔數據用的精簡日 K（日期、開高低收）。"""
    if "Open" not in df.columns:
        return None
    o, h, l, c = _col_f64(df, "Open"), _col_f64(df, "High"), _col_f64(df, "Low"), _col_f64(df, "Close")
    m = _np.isfinite(o) & _np.isfinite(h) & _np.isfinite(l) & _np.isfinite(c)
    if not m.all():
        o, h, l, c = o[m], h[m], l[m], c[m]
        idx_m = df.index[m]
    else:
        idx_m = df.index
    if len(c) > n:
        o, h, l, c, idx_m = o[-n:], h[-n:], l[-n:], c[-n:], idx_m[-n:]
    dates = idx_m.date.tolist() if isinstance(idx_m, pd.DatetimeIndex) else [pd.Timestamp(i).date() for i in idx_m]
    return {"date": dates, "open": o.tolist(), "high": h.tolist(), "low": l.tolist(), "close": c.tolist()}


def _fetch_leader_deep_pack(yf_sym: str) -> dict[str, Any]:
    """抓取核心個股（^TWII / 2330.TW / 8039.TW）近 1 年日線並計算波浪、費波與三維度指標."""
    try:
        hist = yf.Ticker(yf_sym).history(period="1y", interval="1d", auto_adjust=False, timeout=4)
        if hist is None or hist.empty:
            return {"ok": False, "symbol": yf_sym}
        if isinstance(hist.columns, pd.MultiIndex):
            hist.columns = hist.columns.get_level_values(0)
        from market_live import repair_daily
        hist = repair_daily(hist, yf_sym)
        df = hist[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
        df = df[df["Close"] > 0]
        if len(df) < 20:
            return {"ok": False, "symbol": yf_sym}

        c1 = float(df["Close"].iloc[-1])
        c0 = float(df["Close"].iloc[-2]) if len(df) >= 2 else c1
        pct = ((c1 - c0) / c0 * 100.0) if c0 > 0 else 0.0
        vol_lots = int(round(float(df["Volume"].iloc[-1]) / 1000.0))
        v5 = float(df["Volume"].tail(5).mean()) / 1000.0
        v20 = float(df["Volume"].tail(20).mean()) / 1000.0
        v_ratio = round(v5 / v20, 2) if v20 > 0 else None

        ma5 = float(df["Close"].rolling(5).mean().iloc[-1])
        ma20 = float(df["Close"].rolling(20).mean().iloc[-1])
        ma60 = float(df["Close"].rolling(60).mean().iloc[-1]) if len(df) >= 60 else None
        ma200 = float(df["Close"].rolling(200).mean().iloc[-1]) if len(df) >= 200 else None
        hi60 = float(df["High"].tail(60).max())
        lo60 = float(df["Low"].tail(60).min())
        hi52 = float(df["High"].max())
        lo52 = float(df["Low"].min())

        hl = df["High"] - df["Low"]
        hc = (df["High"] - df["Close"].shift()).abs()
        lc = (df["Low"] - df["Close"].shift()).abs()
        atr14 = float(pd.concat([hl, hc, lc], axis=1).max(axis=1).rolling(14).mean().iloc[-1])

        wave_df = _build_wave_df_from_hist(df.tail(130))
        ew_res = (
            analyze_elliott_wave_v11(wave_df, reversal_pct=5.0)
            if (analyze_elliott_wave_v11 is not None and wave_df is not None)
            else {"has_data": False}
        )

        dif_last = float(wave_df["dif"].iloc[-1]) if (wave_df is not None and pd.notna(wave_df["dif"].iloc[-1])) else None
        osc_last = float(wave_df["osc"].iloc[-1]) if (wave_df is not None and pd.notna(wave_df["osc"].iloc[-1])) else None

        try:  # R11.2：大盤 K 棒／型態／SMC 白話（模組 47）
            from desk_ui import kbar as _kbar
            tail = df.tail(120)
            kb_idx = _kbar.analyze([dict(open=float(r.Open), high=float(r.High), low=float(r.Low), close=float(r.Close),
                                         volume=float(getattr(r, "Volume", 0) or 0), date=pd.Timestamp(i).strftime("%y/%m/%d"))
                                    for i, r in tail.iterrows()]) if "Open" in tail.columns else None
        except Exception:
            kb_idx = None
        return {
            "kbar": kb_idx,
            "dl_bars": _dl_bars(df),
            "ok": True,
            "symbol": yf_sym,
            "last_date": str(df.index[-1])[:10],
            "close": c1,
            "prev": c0,
            "pct": round(pct, 2),
            "vol_lots": vol_lots,
            "v5_lots": round(v5, 0),
            "v20_lots": round(v20, 0),
            "v_ratio": v_ratio,
            "ma5": ma5,
            "ma20": ma20,
            "ma60": ma60,
            "ma200": ma200,
            "ma20_gap": round(((c1 - ma20) / ma20) * 100.0, 2) if ma20 > 0 else 0.0,
            "ma60_gap": round(((c1 - ma60) / ma60) * 100.0, 2) if (ma60 and ma60 > 0) else None,
            "hi60": hi60,
            "lo60": lo60,
            "hi52": hi52,
            "lo52": lo52,
            "atr14": atr14,
            "dif": round(dif_last, 2) if dif_last is not None else None,
            "osc": round(osc_last, 2) if osc_last is not None else None,
            "ew": ew_res,
        }
    except Exception:
        return {"ok": False, "symbol": yf_sym}


FALLBACK_BUDGET_SEC = 6.0


def _fetch_watchlist_histories(specs) -> dict[str, pd.DataFrame]:
    """R4：只下載日線（兩批同時進行），不依賴開盤偏向，可與海外報價並行。"""
    specs = list(specs)
    symbols = [s[1] for s in specs if s[0] not in RESTRICTED_CODES]
    hist_map: dict[str, pd.DataFrame] = {}
    from market_live import repair_daily

    def _download(chunk):
        found: dict[str, pd.DataFrame] = {}
        try:
            raw = yf.download(
                tickers=chunk,
                period="6mo",
                interval="1d",
                group_by="ticker",
                timeout=4,
                progress=False,
                threads=True,
                auto_adjust=False,
            )
            if raw is None or raw.empty:
                return found
            if isinstance(raw.columns, pd.MultiIndex):
                lvl0 = raw.columns.get_level_values(0)
                lvl1 = raw.columns.get_level_values(1)
                pos_map: dict[str, list[int]] = {}
                for pos, s_col in enumerate(lvl0):
                    pos_map.setdefault(s_col, []).append(pos)
                for sym in chunk:
                    cols_pos = pos_map.get(sym)
                    if cols_pos:
                        sub = raw.iloc[:, cols_pos]
                        sub.columns = lvl1[cols_pos]
                        sub = repair_daily(sub, sym)
                        if "Close" in sub.columns and sub["Close"].isna().any():
                            sub = sub.dropna(subset=["Close"])
                        if not sub.empty:
                            found[sym] = sub
            elif len(chunk) == 1:
                sub = repair_daily(raw, chunk[0])
                if "Close" in sub.columns and sub["Close"].isna().any():
                    sub = sub.dropna(subset=["Close"])
                if not sub.empty:
                    found[chunk[0]] = sub
        except Exception:
            pass
        return found

    chunks = [symbols[i: i + 35] for i in range(0, len(symbols), 35)]
    if chunks:
        with ThreadPoolExecutor(max_workers=len(chunks)) as ex:
            for found in ex.map(_download, chunks):
                hist_map.update(found)

    missing_specs = [s for s in specs if s[0] not in RESTRICTED_CODES and s[1] not in hist_map]

    def _fallback_one(spec: tuple[str, str, str, str, str]) -> tuple[str, pd.DataFrame | None]:
        sym = spec[1]
        cands = [sym]
        if sym.endswith(".TW"):
            cands.append(sym[:-3] + ".TWO")
        elif sym.endswith(".TWO"):
            cands.append(sym[:-4] + ".TW")
        for cand in cands:
            try:
                h = yf.Ticker(cand).history(period="6mo", interval="1d", auto_adjust=False, timeout=3)
                if h is not None and not h.empty:
                    if isinstance(h.columns, pd.MultiIndex):
                        h.columns = h.columns.get_level_values(0)
                    h = repair_daily(h, cand).dropna(subset=["Close"])
                    if len(h) >= 2:
                        return sym, h
            except Exception:
                continue
        return sym, None

    if missing_specs:
        # R4：批次下載失敗時逐檔備援最多 6 秒；時間到就先回傳，未取得者標 ★待核對，
        # 避免 67 檔 × 兩個市場逐一重試把戰報拖到 30 秒以上。
        from concurrent.futures import wait as _wait
        ex = ThreadPoolExecutor(max_workers=12)
        futs = [ex.submit(_fallback_one, spec) for spec in missing_specs]
        _wait(futs, timeout=FALLBACK_BUDGET_SEC)
        for f in futs:
            if f.done() and not f.cancelled() and f.exception() is None:
                sym, df_fb = f.result()
                if df_fb is not None:
                    hist_map[sym] = df_fb
            else:
                f.cancel()
        ex.shutdown(wait=False, cancel_futures=True)
    return hist_map


def _fetch_67_watchlist_metrics(lead_bias_pct: float, specs=None, hist_map=None) -> list[dict[str, Any]]:
    """自選清單（內建 67 檔＋使用者自選）日線收盤、漲跌%、均線位階、量能比與區間估算.

    R4：hist_map 可由呼叫端先行（與海外報價同時）下載後傳入；未傳入時才在此下載。
    """
    from market_screener_v1110 import quarter_basis
    from desk_ui import kbar as _kbar
    specs = list(specs) if specs is not None else list(FULL_WATCHLIST_67)
    if not specs:
        return []
    if hist_map is None:
        hist_map = _fetch_watchlist_histories(specs)

    rows_out: list[dict[str, Any]] = []
    for code, yf_sym, name, group_lbl, asset_type in specs:
        if code in RESTRICTED_CODES:
            rows_out.append(
                {
                    "code": code,
                    "yf_sym": yf_sym,
                    "name": name,
                    "group": group_lbl,
                    "type": asset_type,
                    "ok": False,
                    "restricted": True,
                    "note": "🚫 " + (_policy.blocked_text(code) or "已下市，不給買賣點"),
                }
            )
            continue

        df = hist_map.get(yf_sym)
        if df is None or len(df) < 2:
            rows_out.append(
                {
                    "code": code,
                    "yf_sym": yf_sym,
                    "name": name,
                    "group": group_lbl,
                    "type": asset_type,
                    "ok": False,
                    "restricted": False,
                    "note": "★待核對",
                }
            )
            continue

        c_raw = _col_f64(df, "Close")
        m_c = _np.isfinite(c_raw)
        if m_c.all():
            idx_c = df.index
            c_arr = c_raw
            h_raw = _col_f64(df, "High")
            l_raw = _col_f64(df, "Low")
            v_raw = _col_f64(df, "Volume")
            o_raw = _col_f64(df, "Open") if "Open" in df.columns else None
        else:
            idx_c = df.index[m_c]
            c_arr = c_raw[m_c]
            h_raw = _col_f64(df, "High")[m_c]
            l_raw = _col_f64(df, "Low")[m_c]
            v_raw = _col_f64(df, "Volume")[m_c]
            o_raw = _col_f64(df, "Open")[m_c] if "Open" in df.columns else None

        n_bars = len(c_arr)
        if n_bars < 2:
            rows_out.append(
                {
                    "code": code,
                    "yf_sym": yf_sym,
                    "name": name,
                    "group": group_lbl,
                    "type": asset_type,
                    "ok": False,
                    "restricted": False,
                    "note": "★待核對",
                }
            )
            continue

        h_arr = h_raw if _np.isfinite(h_raw).all() else _np.where(_np.isfinite(h_raw), h_raw, c_arr)
        l_arr = l_raw if _np.isfinite(l_raw).all() else _np.where(_np.isfinite(l_raw), l_raw, c_arr)
        v_arr = v_raw if _np.isfinite(v_raw).all() else _np.where(_np.isfinite(v_raw), v_raw, 0.0)
        is_dt_idx = isinstance(idx_c, pd.DatetimeIndex)
        dates_c = idx_c.date.tolist() if is_dt_idx else [pd.Timestamp(i).date() for i in idx_c]

        kb_note = ""
        if o_raw is not None:   # R11：K 棒白話一行（型態・結構事件・圖表型態）
            try:
                o_arr = o_raw if _np.isfinite(o_raw).all() else _np.where(_np.isfinite(o_raw), o_raw, c_arr)
                start = max(0, n_bars - 120)
                o_l = o_arr[start:].tolist()
                h_l = h_arr[start:].tolist()
                l_l = l_arr[start:].tolist()
                c_l = c_arr[start:].tolist()
                v_l = v_arr[start:].tolist()
                dts = [f"{d.year % 100:02d}/{d.month:02d}/{d.day:02d}" for d in dates_c[start:]]
                kb_note = _kbar.brief([
                    {"open": o_l[k], "high": h_l[k], "low": l_l[k], "close": c_l[k], "volume": v_l[k], "date": dts[k]}
                    for k in range(len(dts))
                ])
            except Exception:
                kb_note = ""

        c1 = float(c_arr[-1])
        c0 = float(c_arr[-2])
        chg_pct = round(((c1 - c0) / c0) * 100.0, 2) if c0 > 0 else 0.0

        ma5 = float(c_arr[-5:].mean())
        ma20 = float(c_arr[-20:].mean()) if n_bars >= 20 else ma5
        above_ma20 = c1 >= ma20

        v_lots = int(round(float(v_arr[-1]) / 1000.0))
        v5 = float(v_arr[-5:].mean())
        v20 = float(v_arr[-20:].mean()) if n_bars >= 20 else v5
        v_ratio = (v5 / v20) if v20 > 0 else 1.0

        hl = h_arr - l_arr
        tr = hl.copy()
        prev_c = c_arr[:-1]
        tr[1:] = _np.maximum(hl[1:], _np.maximum(_np.abs(h_arr[1:] - prev_c), _np.abs(l_arr[1:] - prev_c)))
        atr_mean = float(tr[-14:].mean()) if n_bars >= 5 else None
        atr_pct = (atr_mean / max(c1, 0.01) * 100.0) if atr_mean is not None else 2.8
        atr_pct = max(1.0, min(atr_pct, 6.5))

        beta_mult = 1.85 if code == "00631L" else (1.25 if group_lbl in ("🏭台積電擴廠", "⚡AI科技供應鏈", "⭐重點星號", "⭐特殊星號觀察", "🔥解禁高波動焦點") else 0.95)
        expected_mid = max(-4.5, min(4.5, lead_bias_pct * beta_mult + (0.35 if above_ma20 else -0.25)))
        est_lo = round(max(-9.5, expected_mid - 0.65 * atr_pct), 1)
        est_hi = round(min(9.5, expected_mid + 0.85 * atr_pct), 1)
        if est_hi <= est_lo:
            est_hi = round(est_lo + 1.5, 1)

        raw_prob = 52 + int(round(expected_mid * 9.0)) + (5 if above_ma20 else -4)
        up_prob = max(32, min(84, raw_prob))

        tag = ma_tag(code, above_ma20, v_ratio, chg_pct)

        atr_abs = atr_mean if atr_mean is not None else c1 * 0.028
        low20 = float(l_arr[-20:].min())
        vk_low = None
        t10_start = max(0, n_bars - 10)
        for pos in range(t10_start, n_bars):
            w_start = max(0, pos - 19)
            w_len = pos - w_start + 1
            if w_len >= 5 and v_arr[pos] >= 1.5 * float(v_arr[w_start:pos + 1].mean()) and l_arr[pos] < c1:
                lv = float(l_arr[pos])
                if vk_low is None or lv > vk_low:
                    vk_low = lv
        try:
            last_d = dates_c[-1]
            bar_date = f"{last_d.month:02d}/{last_d.day:02d}"
        except Exception:
            bar_date = ""

        if o_raw is None:
            dl_bars = None
        else:
            m_dl = _np.isfinite(o_raw) & _np.isfinite(h_raw) & _np.isfinite(l_raw)
            if m_dl.all():
                dl_start = max(0, n_bars - 270)
                dl_bars = {
                    "date": dates_c[dl_start:],
                    "open": o_raw[dl_start:].tolist(),
                    "high": h_raw[dl_start:].tolist(),
                    "low": l_raw[dl_start:].tolist(),
                    "close": c_arr[dl_start:].tolist(),
                }
            else:
                dl_bars = _dl_bars(df)

        rows_out.append(
            {
                "code": code,
                "yf_sym": yf_sym,
                "bar_date": bar_date,
                "quarter_basis": quarter_basis(dates_c, c_arr.tolist()),
                "name": name,
                "group": group_lbl,
                "type": asset_type,
                "ok": True,
                "restricted": False,
                "close": round(c1, 2),
                "chg_pct": chg_pct,
                "vol_lots": v_lots,
                "above_ma20": above_ma20,
                "v_ratio": round(float(v_ratio), 3),
                "ma20": round(ma20, 2),
                "est_lo": est_lo,
                "est_hi": est_hi,
                "up_prob": up_prob,
                "tag": tag,
                "atr": round(atr_abs, 4),
                "low20": round(low20, 2),
                "vk_low": None if vk_low is None else round(vk_low, 2),
                "kbar": kb_note,
                "dl_bars": dl_bars,
            }
        )

    return rows_out


@st.cache_data(ttl=300, show_spinner=False)
def fetch_full_warroom_bundle(extra_symbols: tuple = ()) -> dict[str, Any]:
    """平行整合華爾街終盤、全球五維度週報、大盤／2330／★8039 深度波浪與全 101 檔即時數據."""
    us_quotes: dict[str, dict[str, Any]] = {}
    from market_live import background_jobs, _ready
    macro_job = (background_jobs().submit("weekly_macro", fetch_global_weekly_radar_snapshot)
                 if fetch_global_weekly_radar_snapshot is not None else None)
    wl_specs = build_watchlist_specs(extra_symbols)
    # R4：海外報價、三檔深度波浪與自選股日線同時開始；日線下載不需要等開盤偏向
    with ThreadPoolExecutor(max_workers=len(WALL_STREET_TARGETS) + 4) as ex:
        fut_hist = ex.submit(_fetch_watchlist_histories, wl_specs)
        fut_us = {k: ex.submit(_fetch_taifex_quote) if k == "WTX" else ex.submit(_fetch_us2y) if k == "US2Y" else ex.submit(_fetch_single_quote_raw, sym)
                  for k, sym, _ in WALL_STREET_TARGETS}
        fut_tw = ex.submit(_fetch_leader_deep_pack, "^TWII")
        fut_2330 = ex.submit(_fetch_leader_deep_pack, "2330.TW")
        fut_8039 = ex.submit(_fetch_leader_deep_pack, "8039.TW")

        for k, f in fut_us.items():
            try:
                us_quotes[k] = f.result(timeout=10)
            except Exception:
                us_quotes[k] = {"ok": False}

        def _pack(f):
            try:
                return f.result(timeout=12) or {"ok": False}
            except Exception:       # 單一標的逾時只標 ★待核對，不讓整份戰報失敗
                return {"ok": False}
        tw_pack, p2330, p8039 = _pack(fut_tw), _pack(fut_2330), _pack(fut_8039)
        try:
            wl_hist = fut_hist.result(timeout=20)
        except Exception:
            wl_hist = {}

    sox_pct = us_quotes.get("SOX", {}).get("pct", 0.0) if us_quotes.get("SOX", {}).get("ok") else 0.0
    tsm_pct = us_quotes.get("TSM", {}).get("pct", 0.0) if us_quotes.get("TSM", {}).get("ok") else 0.0
    nq_pct = us_quotes.get("NQ", {}).get("pct", 0.0) if us_quotes.get("NQ", {}).get("ok") else 0.0
    # 只有夜盤能代表下一個開盤方向；日盤漲跌已反映在當天指數，不重複計入
    wtx = us_quotes.get("WTX", {})
    wtx_pct = wtx.get("pct", 0.0) if wtx.get("ok") and wtx.get("session") == "夜盤" else 0.0
    vix_px = us_quotes.get("VIX", {}).get("price", 20.0) if us_quotes.get("VIX", {}).get("ok") else 20.0
    spx_px = us_quotes.get("SPX", {}).get("price", 7066.0) if us_quotes.get("SPX", {}).get("ok") else 7066.0

    lead_bias_pct = round(
        (0.35 * tsm_pct) + (0.30 * sox_pct) + (0.20 * nq_pct) + (0.15 * wtx_pct),
        2,
    )
    tw_prev_pct = tw_pack.get("pct", 0.0) if tw_pack.get("ok") else 0.0
    if tw_prev_pct <= -3.0 and (sox_pct > 1.0 or tsm_pct > 1.0):
        lead_bias_pct = round(lead_bias_pct + 0.55, 2)

    watchlist_67 = _fetch_67_watchlist_metrics(lead_bias_pct=lead_bias_pct, specs=wl_specs, hist_map=wl_hist)
    macro_snap = None
    if macro_job is not None:
        from concurrent.futures import wait
        wait([macro_job], timeout=1)
        macro_snap = _ready(macro_job)

    return {
        "generated_at": datetime.now(TAIPEI_TZ).strftime("%Y/%m/%d %H:%M（CST）"),
        "us_quotes": us_quotes,
        "tw_pack": tw_pack,
        "p2330": p2330,
        "p8039": p8039,
        "macro_snap": macro_snap,
        "lead_bias_pct": lead_bias_pct,
        "vix_px": vix_px,
        "spx_px": spx_px,
        "watchlist_67": watchlist_67,
    }


# ==============================================================================
# 二、 54 時段 5 分鐘規則式情境估算表 ＆ 完整 LINE 純文字自動切篇組裝器
# ==============================================================================
def index_kbar_lines(tw_pack: dict[str, Any]) -> list[str]:
    """R11.2：大盤（加權）K 棒／型態／SMC 白話三件事（模組 47 強制輸出）。"""
    kb = (tw_pack or {}).get("kbar") if (tw_pack or {}).get("ok") else None
    if not kb or not kb.get("ok"):
        return ["- 大盤 K 棒白話（模組 47）：日 K 資料不足 ★待核對"]
    sm = kb["summary"]
    pick = [ln for ln in sm["lines"] if ln.startswith(("② 結構", "③ 最新 K 棒", "④ 圖表型態", "⑥ SMC"))]
    return [f"- 大盤 K 棒白話（模組 47｜加權日 K）：{sm['title']}", *[f"  {ln}" for ln in pick], f"  {sm['next']}"]


def preopen_line(us: dict[str, Any]) -> str:
    """R11：08:45 開盤前四項檢查表（美股收漲跌、VIX 是否超過 20、試撮漲跌家數、台指夜盤紅黑）。"""
    def pct(k):
        q = (us or {}).get(k) or {}
        return q.get("pct") if q.get("ok") else None
    ix, dj, vix_q, wtx = pct("IXIC"), pct("DJI"), (us or {}).get("VIX") or {}, pct("WTX")
    if ix is None and dj is None:
        a = "① 美股 ★待核對"
    else:
        ref = ix if ix is not None else dj
        a = f"① 美股{'收漲→台股易開高' if ref > 0 else '收跌→台股易開低' if ref < 0 else '平盤'}（那指 {ix:+.2f}%）" if ix is not None \
            else f"① 美股{'收漲' if dj > 0 else '收跌'}（道瓊 {dj:+.2f}%）"
    vp = vix_q.get("price") if vix_q.get("ok") else None
    b = "② VIX ★待核對" if vp is None else f"② VIX {vp:.2f}（{'超過 20：今天波動大' if vp > 20 else '20 以下：盤勢相對穩'}）"
    c = "③ 試撮漲跌家數：08:30 後看「即時 → 大盤分時」，上漲家數多＝氣氛偏多"
    wq = (us or {}).get("WTX") or {}
    if wtx is not None and wq.get("session") == "日盤":
        return f"- 08:45 開盤前檢查表：{a}｜{b}｜{c}｜④ 台指期日盤 {wq['price']:,.0f}（{wtx:+.2f}%，{wq.get('time', '')}；夜盤方向請於 08:45 前看）"
    d = "④ 台指夜盤 ★待核對" if wtx is None else f"④ 台指夜盤{'收紅' if wtx > 0 else '收黑' if wtx < 0 else '平盤'}（{wtx:+.2f}%，開盤方向重要參考）"
    return f"- 08:45 開盤前檢查表：{a}｜{b}｜{c}｜{d}"


def _tick(price: float, code: str = "") -> float:
    """台股升降單位（ETF 與股票分開）。"""
    if str(code).startswith("00"):
        return 0.01 if price < 50 else 0.05
    for cap, t in ((10, 0.01), (50, 0.05), (100, 0.1), (500, 0.5), (1000, 1.0)):
        if price < cap:
            return t
    return 5.0


def _to_tick(price: float, code: str = "", up: bool = False) -> float:
    t = _tick(price, code)
    n = math.ceil(price / t - 1e-9) if up else math.floor(price / t + 1e-9)
    return round(n * t, 2)


def _px(v: float) -> str:
    return f"{v:,.2f}" if v < 100 else f"{v:,.1f}" if v < 1000 else f"{v:,.0f}"


def prob_light(up_prob) -> str:
    """漲機率 ≥55 🔴（偏漲）、≤45 🟢（偏跌）、其餘 ⚪（震盪）；台股紅漲綠跌。"""
    if up_prob is None:
        return "⚪"
    return "🔴" if up_prob >= 55 else "🟢" if up_prob <= 45 else "⚪"


def trade_plan(row: dict[str, Any]) -> dict[str, Any]:
    """R10 短線買賣點（規則式，未經回測校準）：ROD 買點區間、停利區間、防守價.

    防守價 = max(近 20 日低點, 近 10 日量 ≥1.5×20 日均量且低於現價之 K 棒低點)。
    位置：跌破防守價不進場；站不上 20 日均線等站回；離 20 日均線超過 max(8%, 3×ATR/價) 拉高不追。
    買點：20 日均線與「現價−1 ATR」較高者 ～ 現價−0.2 ATR；停利：買點中值 +1R ～ +2R
    （R＝買點中值−防守價，至少 1 個 ATR）。拉高時回測區間不低於防守價。
    """
    code = str(row.get("code", ""))
    px, ma20, atr, low20 = (row.get(k) for k in ("close", "ma20", "atr", "low20"))
    if not row.get("ok") or row.get("restricted") or not px or not ma20 or not atr or low20 is None:
        return {"state": "pending", "text": "買賣點 ★待核對（日線或均線不足）"}
    px, ma20, atr = float(px), float(ma20), float(atr)
    vk = row.get("vk_low")
    defense = max(float(low20), float(vk)) if vk is not None and float(vk) < px else float(low20)
    defense = _to_tick(defense, code)
    if px <= defense:
        return {"state": "broken", "defense": defense,
                "text": f"跌破防守 {_px(defense)}・不進場，等止穩"}
    stretch = max(0.08, 3 * atr / px)
    if px > ma20 * (1 + stretch):
        lo = _to_tick(max(ma20, defense + _tick(defense, code)), code)
        hi = max(lo, _to_tick(max(ma20, defense) + 0.5 * atr, code))
        return {"state": "stretched", "defense": defense, "buy": (lo, hi),
                "text": f"拉高不追・等回測 {_px(lo)}~{_px(hi)}｜防守 {_px(defense)}"}
    if px < ma20:
        return {"state": "below", "defense": defense,
                "text": f"月線下・站回 {_px(_to_tick(ma20, code, up=True))} 再評估｜防守 {_px(defense)}"}
    hi = _to_tick(px - 0.2 * atr, code)
    lo = _to_tick(max(ma20, px - atr, defense + _tick(defense, code)), code)
    if lo > hi:
        lo = hi
    mid = (lo + hi) / 2
    risk = mid - defense
    if risk <= 0:
        return {"state": "pending", "defense": defense, "text": f"防守 {_px(defense)}・買點空間不足，觀望"}
    r_eff = max(risk, atr)  # 防守貼近時，停利至少以 1 個 ATR 為單位，避免停利落在買點旁
    t1, t2 = _to_tick(mid + r_eff, code, up=True), _to_tick(mid + 2 * r_eff, code, up=True)
    return {"state": "buy", "defense": defense, "buy": (lo, hi), "take": (t1, t2),
            "risk_pct": round(risk / mid * 100, 1), "tight": risk < 0.5 * atr,
            "text": f"買 {_px(lo)}~{_px(hi)} ROD｜停利 {_px(t1)}~{_px(t2)}｜防守 {_px(defense)}"}


def top6_candidates(rows: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """零股可入手 Top 8：站上月線、未拉高、防守距離 ≤8% 且不小於半個 ATR（太貼近易被雜訊掃出）者，
    依漲機率高、風險距離小排序（規則式篩選）。槓桿 ETF 與可轉債不列入。"""
    picks = []
    for r in rows:
        if r.get("type") in ("可轉債", "興櫃") or r.get("code") == "00631L" or r.get("up_prob") is None:
            continue
        plan = trade_plan(r)
        if plan["state"] == "buy" and plan["risk_pct"] <= 8.0 and not plan["tight"]:
            picks.append((r, plan))
    picks.sort(key=lambda x: (-int(x[0]["up_prob"]), x[1]["risk_pct"]))
    return picks[:8]


def _m46_phase(hm0: str) -> str:
    """模組 46：盤中主力真實成本線三步驟對應的盤勢節奏。"""
    if hm0 < "09:15":
        return "S1 鎖定成本線・不進場"
    if hm0 < "10:00":
        return "S2 拉高不追・等回測（47：掃低收回才算）"
    if hm0 < "10:05":
        return "10點確認・首踩不買"
    if hm0 < "11:30":
        return "S2 回踩缺口/成本線不破才 ROD"
    if hm0 < "12:30":
        return "S3 10分鐘動能檢核"
    if hm0 < "13:25":
        return "S3 大量K低移動護利"
    return "尾盤集合競價・不追價"


def _build_54_slots_5min_table(
    base_idx: float,
    lead_bias_pct: float,
    base_close_up_prob: int,
) -> list[str]:
    """產出 09:00～13:30 全 54 個 5 分鐘時段之規則式情境估算.

    V11.7 說明：本表由「開盤偏向」與「收紅機率」兩個輸入，依固定形狀（前段 ±6、中段正弦、尾段餘弦）
    展開成 54 格，區間寬度固定為 ±max(45 點, 0.22%)。不是統計模型，未經回測校準，不可稱為精準機率。
    R10 格式：時間｜燈號（漲機率 ≥55 🔴、≤45 🟢、其餘 ⚪）｜漲/跌機率｜預估點位區間｜模組 46 盤勢節奏。
    """
    lines: list[str] = []
    start_dt = datetime(2026, 1, 1, 9, 0)
    open_shift = max(-2.2, min(2.4, lead_bias_pct * 0.85))
    mid_shift = open_shift * 0.78
    close_shift = open_shift * 0.88

    for slot_i in range(54):
        t0 = start_dt + timedelta(minutes=slot_i * 5)
        t1 = t0 + timedelta(minutes=5)
        hm0 = t0.strftime("%H:%M")
        hm1 = t1.strftime("%H:%M")

        if slot_i < 12:
            frac = slot_i / 12.0
            drift = open_shift * (1.05 - 0.20 * frac)
            prob = min(94, max(20, base_close_up_prob + (6 if open_shift >= 0 else -6)))
        elif slot_i == 12:
            drift = mid_shift
            prob = min(90, max(22, base_close_up_prob))
        elif slot_i < 30:
            frac = (slot_i - 12) / 18.0
            drift = mid_shift + (close_shift - mid_shift) * 0.4 * math.sin(frac * math.pi)
            prob = min(88, max(24, base_close_up_prob - 2 + int(round(2 * math.sin(frac * math.pi)))))
        elif slot_i < 42:
            frac = (slot_i - 30) / 12.0
            drift = mid_shift + (close_shift - mid_shift) * (0.5 + 0.35 * frac)
            prob = min(88, max(25, base_close_up_prob + 1))
        else:
            frac = (slot_i - 42) / 12.0
            drift = close_shift * (0.98 + 0.04 * math.cos(frac * math.pi))
            prob = min(88, max(25, base_close_up_prob - (2 if slot_i >= 50 else 0)))

        est_pt = base_idx * (1.0 + drift / 100.0)
        band = max(45.0, base_idx * 0.0022)
        lo_pt = int(round(est_pt - band))
        hi_pt = int(round(est_pt + band))
        dn_prob = 100 - prob
        lines.append(f"{hm0}-{hm1}｜{prob_light(prob)}｜漲{prob:2d}%/跌{dn_prob:2d}%｜{lo_pt:,}~{hi_pt:,}｜{_m46_phase(hm0)}")

    return lines


def _format_leader_wave_section(
    code: str,
    title_label: str,
    pack: dict[str, Any],
    adr_note: str = "",
    extra_guard: str = "",
) -> str:
    """產出 2330 / ★8039 波浪三大鐵律 × 費波測距 × 三維度硬驗證純文字區塊."""
    if not pack.get("ok"):
        return f"🌊【{title_label}】\n- 最新行情：★待核對（暫無即時日線資料）"

    c = pack["close"]
    pct = pack["pct"]
    vol_lots = pack["vol_lots"]
    ew = pack.get("ew") or {}
    ma5, ma20, ma60 = pack["ma5"], pack["ma20"], pack["ma60"]
    ma20_gap = pack["ma20_gap"]
    v_ratio = pack["v_ratio"]
    dif, osc = pack["dif"], pack["osc"]

    lines = [
        f"🌊【{title_label}（{pack['last_date']} 收 {c:,.2f} / {pct:+.2f}% / 量 {vol_lots:,} 張）V11.5 結構診斷】",
    ]
    live = pack.get("live")
    if isinstance(live, dict) and live.get("close"):
        lines.append(f"- 盤中即時：現 {live['close']:,.2f} / {live['chg_pct']:+.2f}%（{live['src']}）；"
                     f"以下結構仍以 {pack['last_date']} 日線計算。")
    if ew.get("has_data"):
        lines.append(f"1. 艾略特波浪三大鐵律（{ew['wave_type']}｜{ew['wave_stage']}）：")
        for r_txt, ok_f in ew.get("cardinal_rules", []):
            lines.append(f"  - {'✅' if ok_f else '⚠️'} {r_txt}")
        if ew.get("extension_alert"):
            lines.append(f"  - {ew['extension_alert']}")
        lines.append(f"  - 備選數法：{ew['alt_read']}")

        lines.append(f"2. 費波那契與修正波測距（基準價 {c:,.2f}）：")
        fib_parts = [
            f"{f_it['label']} {f_it['price']:,.2f} ({f_it['gap_pct']:+.1f}%)"
            for f_it in ew.get("fib_targets", [])
        ]
        lines.append("  - " + " ｜ ".join(fib_parts))
    else:
        lines.append("1. 艾略特波浪：★待核對（有效波段轉折資料累積中）")

    ma60_str = f"{ma60:,.1f}" if ma60 else "★待核對"
    ma_status = "▲ 站上月線" if c >= ma20 else "▼ 月線下方修正"
    vol_str = (
        f"5D/20D 均量比 {v_ratio:.2f}x（5日均 {int(pack['v5_lots']):,} 張 vs 20日均 {int(pack['v20_lots']):,} 張）"
        if v_ratio is not None
        else "★待核對"
    )
    macd_str = f"DIF {dif:+.2f} / OSC {osc:+.2f}" if (dif is not None and osc is not None) else "★待核對"

    lines.append("3. 均線 × 量能 × MACD 三維度硬驗證：")
    lines.append(f"  - 均線：{ma_status}（5MA {ma5:,.1f} / 20MA {ma20:,.1f} / 60MA {ma60_str}｜月線乖離 {ma20_gap:+.2f}%）")
    lines.append(f"  - 量能：{vol_str}")
    lines.append(f"  - MACD：{macd_str}（{ew.get('resonance_score', '結構校驗中')}）")
    if adr_note:
        lines.append(f"4. 跨市連動與防呆：{adr_note}")
    if extra_guard:
        lines.append(f"  - 防呆紀律：{extra_guard}")
    return "\n".join(lines)


def split_line_memo_parts(
    report_title: str,
    meta_line: str,
    sections: list[str],
    max_chars: int = 4850,
) -> list[str]:
    """將完整戰報依段落安全切分為多篇純文字（每篇嚴格 <= 5,000 字元、零 HTML 標籤、每篇附免責聲明）."""
    clean_sections = [re.sub(r"</?[A-Za-z][^<>]*>", "", s).strip() for s in sections if s and s.strip()]
    # 頁首、頁尾與兩次免責聲明都要算進字數，不能用固定值估
    overhead = 2 * len(DISCLAIMER_LINE) + len(report_title) + len(meta_line) + 3 * len(DIVIDER) + 140
    limit = min(max_chars, 4950)
    body_budget = max(500, limit - overhead)
    clean_sections = ["\n".join(ln[i:i + body_budget - 60] for ln in s.splitlines()
                                for i in range(0, max(len(ln), 1), body_budget - 60)) for s in clean_sections]

    chunks: list[list[str]] = []
    cur_lines: list[str] = []
    cur_len = 0

    for sec in clean_sections:
        sec_lines = sec.splitlines()
        block_text = "\n".join(sec_lines)
        block_len = len(block_text) + len(DIVIDER) + 2

        if cur_lines and (cur_len + block_len > body_budget):
            if block_len > body_budget:
                for ln in sec_lines:
                    ln_len = len(ln) + 1
                    if cur_lines and (cur_len + ln_len > body_budget):
                        chunks.append(cur_lines)
                        cur_lines = [ln]
                        cur_len = ln_len
                    else:
                        cur_lines.append(ln)
                        cur_len += ln_len
                cur_lines.append(DIVIDER)
                cur_len += len(DIVIDER) + 1
            else:
                chunks.append(cur_lines)
                cur_lines = sec_lines + [DIVIDER]
                cur_len = block_len
        else:
            if block_len > body_budget:
                for ln in sec_lines:
                    ln_len = len(ln) + 1
                    if cur_lines and (cur_len + ln_len > body_budget):
                        chunks.append(cur_lines)
                        cur_lines = [ln]
                        cur_len = ln_len
                    else:
                        cur_lines.append(ln)
                        cur_len += ln_len
                cur_lines.append(DIVIDER)
                cur_len += len(DIVIDER) + 1
            else:
                cur_lines.extend(sec_lines + [DIVIDER])
                cur_len += block_len

    if cur_lines:
        chunks.append(cur_lines)

    total_parts = max(1, len(chunks))
    final_parts: list[str] = []
    for idx, ch_lines in enumerate(chunks, 1):
        while ch_lines and ch_lines[-1] == DIVIDER:
            ch_lines.pop()
        hdr = (
            f"{DISCLAIMER_LINE}\n\n"
            f"📋【{report_title}｜第 {idx} 篇／共 {total_parts} 篇】\n"
            f"{meta_line}\n"
            f"{DIVIDER}"
        )
        ftr = (
            f"\n{DIVIDER}\n⬇️ 請接續複製【第 {idx + 1} 篇／共 {total_parts} 篇】"
            if idx < total_parts
            else (f"\n{DIVIDER}\n✅ V11.12.0 R19.0 一鍵戰報結束（嚴守 09:00–10:00 不追高、ROD 限價分批與防禦現金紀律）"
                  f"\n{DISCLAIMER_LINE}")
        )
        part_txt = hdr + "\n" + "\n".join(ch_lines) + ftr
        final_parts.append(part_txt)

    return final_parts


def build_warroom_report_parts(
    bundle: dict[str, Any],
    twse_dash: dict[str, Any] | None = None,
    compact_mode: bool = False,
) -> dict[str, Any]:
    """根據即時 bundle 組裝完整 V11.5 戰報與切篇後之 LINE 記事本純文字清單."""
    now_tw = datetime.now(TAIPEI_TZ)
    target_date_full, target_wd_str, session_phase = _next_tw_trading_day(now_tw)

    import market_live as market
    us = dict(bundle["us_quotes"])
    direct = bool(twse_dash and twse_dash.get("market98"))
    index = twse_dash.get("index") if direct else None
    fx = twse_dash.get("fx") if direct else None
    if direct:
        us["TWD"] = ({"ok": True, "price": fx["price"]} if fx and fx["usable"] else {"ok": False})
    tw_pack = bundle["tw_pack"]
    p2330 = bundle["p2330"]
    p8039 = bundle["p8039"]
    macro_snap = bundle["macro_snap"]
    lead_bias = float(bundle["lead_bias_pct"])
    model_ready = not direct or all(us.get(k, {}).get("ok") for k in ("TSM", "SOX", "NQ"))
    wl67 = bundle["watchlist_67"]

    # R11.6：大盤與全清單的每日目標價、命中率與回檔（參考線，不取代防守價）
    from desk_ui import daily_levels as _dl
    try:
        import market_live as _ml
        dl_index = _dl.index_result(pd.DataFrame(tw_pack["dl_bars"]), index, now_tw, _ml.index_daily()) if tw_pack.get("dl_bars") else None
    except Exception:
        dl_index = None
    from desk_ui import outlook as _ol
    ctx = _ol.current(wait=8) if direct else None
    dl_index = _dl.with_probs(dl_index, ctx)
    dl_rows: dict[str, Any] = {}
    for _r in wl67:
        try:
            dl_rows[_r["code"]] = _dl.with_probs(_dl.row_result(_r, now_tw), ctx)
        except Exception:
            dl_rows[_r["code"]] = None

    if ctx:       # 個股漲機率同樣改用模型；複製一份，不改到快取
        wl67 = [dict(r, up_prob=int(round(dl_rows[r["code"]]["up"]))) if (dl_rows.get(r["code"]) or {}).get("up") is not None else r
                for r in wl67]

    tw_base = 0.0
    tw_base_pct = 0.0
    base_note = ""
    if direct:
        if index and (index["usable"] or next_session_base(index, now_tw)):
            tw_base, tw_base_pct = index["price"], index["pct"]
            if not index["usable"]:
                base_note = f"（{index['day'][5:].replace('-', '/')} 收盤）"
    elif twse_dash and _safe_f(twse_dash.get("twii_price")) and float(twse_dash["twii_price"]) > 1000:
        tw_base = float(twse_dash["twii_price"])
        tw_base_pct = float(twse_dash.get("twii_pct", 0.0))
    elif tw_pack.get("ok"):
        tw_base = float(tw_pack["close"])
        tw_base_pct = float(tw_pack["pct"])

    def _q_str(k: str, fmt: str = ",.2f", unit: str = "", show_pct: bool = True) -> str:
        item = us.get(k, {})
        if not item.get("ok"):
            return "★待核對"
        px_s = f"{unit}{format(item['price'], fmt)}" if unit != "%" else f"{format(item['price'], fmt)}%"
        if show_pct:
            return f"{px_s}（{item['pct']:+.2f}%）"
        return px_s

    # 週末或報價過久時，判斷仍視為沒有即時匯率；文字則列出最後報價與時間，和頁首一致
    twd_text = _q_str("TWD", ".3f", "", False)
    if not us.get("TWD", {}).get("ok") and fx:
        twd_text = f"{fx['price']:.3f}（{fx['status']}，{fx['day'][5:].replace('-', '/')} {fx['time'][:5]}）"

    _u2 = us.get("US2Y", {})
    us2y_text = _q_str("US2Y", ".2f", "%", False) + (f"（財政部 {_u2['last_date'][5:].replace('-', '/')}）" if _u2.get("ok") and _u2.get("source") else "")
    vix_px = us.get("VIX", {}).get("price") if us.get("VIX", {}).get("ok") else None
    spx_px = us.get("SPX", {}).get("price") if us.get("SPX", {}).get("ok") else None
    jpy_px = us.get("JPY", {}).get("price") if us.get("JPY", {}).get("ok") else None
    twd_px = us.get("TWD", {}).get("price") if us.get("TWD", {}).get("ok") else None

    if vix_px is None and spx_px is None:
        light_tag, cash_band = "跨市資料不足", "暫停"
    elif (vix_px is not None and vix_px >= 25.0) or (spx_px is not None and spx_px < 7000.0):
        light_tag = "🔴 紅燈高防禦"
        cash_band = "35%～40%"
    elif (vix_px is not None and vix_px >= 20.0) or (jpy_px is not None and jpy_px >= 160.0):
        light_tag = "🟡 黃燈高警戒"
        cash_band = "30%～35%"
    else:
        light_tag = "🟢 綠燈穩健"
        cash_band = "25%～30%"

    why_light = light_reason(vix_px, spx_px, jpy_px)
    open_up_prob = max(25, min(95, int(round(56 + lead_bias * 18))))
    close_up_prob = max(28, min(85, int(round(52 + lead_bias * 13))))
    prob_src = "規則估算，未經回測"
    if ctx:       # R18.2：有驗證過的模型時，機率改用模型；四大劇本與 54 格仍是規則估算
        open_up_prob, close_up_prob = int(round(ctx["p_open"] * 100)), int(round(ctx["p_up"] * 100))
        prob_src = f"依{_ol.LABEL[ctx['mode']]}，沒看過的資料收盤方向命中 {_ol.VALID[ctx['mode']]['hit']}%" + ("" if ctx["final"] else "，暫定")
    close_dn_prob = 100 - close_up_prob

    if lead_bias >= 1.2:
        p_v1, p_v2, p_v3, p_v4 = 48, 28, 16, 8
    elif lead_bias >= 0.3:
        p_v1, p_v2, p_v3, p_v4 = 42, 24, 22, 12
    elif lead_bias >= -0.6:
        p_v1, p_v2, p_v3, p_v4 = 30, 22, 30, 18
    else:
        p_v1, p_v2, p_v3, p_v4 = 18, 14, 34, 34

    adr_note = ""
    if us.get("TSM", {}).get("ok") and p2330.get("ok") and twd_px:
        tsm_p = float(us["TSM"]["price"])
        implied_2330 = (tsm_p * float(twd_px)) / 5.0
        prem = ((implied_2330 - p2330["close"]) / p2330["close"]) * 100.0
        adr_note = f"TSM ADR {_q_str('TSM', ',.2f', '$')} 折台幣 {implied_2330:,.1f} 元（折溢價 {prem:+.2f}%）"

    sections: list[str] = []

    vix_disp = f"{vix_px:.2f}" if vix_px is not None else "★待核對"
    _hm = now_tw.strftime("%H:%M")
    us_phase = (f"美股盤中・台北 {_hm} 取得" if (_hm >= "21:30" or _hm < "05:00") and now_tw.weekday() < 6
                else f"前一交易日收盤・台北 {_hm} 取得")
    context98 = (f"證交所 {index['day']} {index['time']} {index['status']}　"
                 f"{index['price']:,.2f}（{index['pct']:+.2f}%） 昨收 {index['prev']:,.2f}"
                 if index else "證交所加權暫缺")
    fx98 = (f"USD/TWD {fx['price']:.3f}（{market.view_meta(fx)}）" if fx else "USD/TWD 待核對")
    _wq = us.get("WTX", {})
    wtx_note = f"［{_wq['session']} {_wq['time']}］" if _wq.get("ok") and _wq.get("session") else ""
    sec1 = "\n".join([
        f"🚨【一、防禦燈號・現金水位・美股與台指夜盤實核（{session_phase}）】",
        f"- 當前燈號：{light_tag}（{'觸發原因：' + why_light + '｜' if why_light else ''}VIX {vix_disp}｜跨市領先動能 {lead_bias:+.2f}%｜華爾街費半 {_q_str('SOX', ',.1f')}）。",
        f"- 防禦現金水位：建議保留 {cash_band} 防禦現金（已扣 T+2 交割款）。",
        "- 升級 🔴 紅燈觸發條件：若標普 500 有效跌破 7,000 點，或 VIX 重新站上 25，立即升格紅燈（現金拉高至 35%～40%、暫停進場）。",
        f"- 美股最新（{us_phase}）：道瓊 {_q_str('DJI', ',.0f')}｜標普 {_q_str('SPX', ',.1f')}｜那指 {_q_str('IXIC', ',.0f')}｜費半 {_q_str('SOX', ',.1f')}",
        f"- 焦點股：TSM ADR {_q_str('TSM', ',.2f', '$')}｜輝達 {_q_str('NVDA', ',.2f', '$')}｜美光 {_q_str('MU', ',.2f', '$')}｜博通 {_q_str('AVGO', ',.2f', '$')}｜超微 {_q_str('AMD', ',.2f', '$')}",
        f"- 期指實核：那指期 {_q_str('NQ', ',.1f')}｜台指期（含夜盤，以期交所為準）{_q_str('WTX', ',.0f')}{wtx_note}",
        preopen_line(us),
        "- 硬性風控紅線：僅限現股零股（ROD 限價單）、09:00～10:00 嚴禁衝動追高或接急跌刀；不做空、不當沖、零槓桿；2314 台揚已於 2026/12/21 終止上市，不給買賣點；76101 可轉債無日 K 時標 ★待核對。",
    ])
    if direct:
        if not model_ready:
            sec1 = sec1.replace(f"跨市領先動能 {lead_bias:+.2f}%", "跨市資料不足，動能暫停估算")
        sec1 = context98 + "\n" + fx98 + "\n" + sec1
    sections.append(sec1)

    shock_d = macro_snap["shock_diag"] if macro_snap else "★待核對"
    div_d = macro_snap["div_signal"] if macro_snap else "★待核對"
    flow_d = macro_snap["flow_diag"] if macro_snap else "★待核對"
    spx_g = macro_snap["spx_guard"][0] if macro_snap else "★待核對"
    btc_g = macro_snap["btc_guard"][0] if macro_snap else "★待核對"

    cal_lines = [f"  - {e['label']}｜{e['event']}（衝擊：{e['impact']}）" for e in upcoming_events(now_tw)]
    sec2 = "\n".join([
        "🌍【二、全球全維度總經重點（原油・黃金・外匯・美債・外電・央行・休市）】",
        f"- 原油與黃金：WTI {_q_str('WTI', '.2f', '$')}｜布蘭特 {_q_str('BRENT', '.2f', '$')}｜黃金 {_q_str('GOLD', ',.1f', '$')}",
        f"- 外匯：DXY {_q_str('DXY', '.2f', '', False)}｜美元兌台幣 {twd_text}"
        f"｜美元兌日圓 {_q_str('JPY', '.2f', '', False)}｜歐元兌美元 {_q_str('EUR', '.4f', '', False)}",
        f"- 美債殖利率：10Y {_q_str('TNX', '.2f', '%', False)}｜2Y {us2y_text}｜VIX {vix_disp}｜BTC {_q_str('BTC', ',.0f', '$')}",
        f"1. 衝擊集中度：{shock_d}",
        f"2. 利率油價背離：{div_d}",
        f"3. 資金避險象限：{flow_d}",
        f"4. 雙核心防線：標普（7,000/7,037）{spx_g}｜BTC（46,000/46,400）{btc_g}",
        "5. 央行・經濟數據・休市日曆（台灣時間）：",
        *(cal_lines or ["  - 近期日曆 ★待更新（已列事件皆已過期）"]),
        "6. 重要外電、財報與法說會：見「即時 → 外電法說」頁；未列入者 ★待核對，不在此補估。",
        "7. 突發產業事件（如重大資安事件、駭客攻擊、停工）：見「即時 → 外電法說」頁；"
        "資安防禦應變專區 23 檔常隨事件異動，事件未經查證一律 ★待核對，不據以追價。",
    ])
    sections.append(sec2)

    if tw_base > 0 and tw_pack.get("ok") and model_ready:
        hi60, lo60 = tw_pack["hi60"], tw_pack["lo60"]
        span60 = max(hi60 - lo60, 1.0)
        f236 = lo60 + span60 * 0.236
        f382 = lo60 + span60 * 0.382
        f500 = lo60 + span60 * 0.500
        ma20_tw = tw_pack["ma20"]

        def _rng(lo_p: float, hi_p: float) -> str:
            return f"{lo_p:+.2f}%～{hi_p:+.2f}%（{tw_base*(1+lo_p/100):,.0f}～{tw_base*(1+hi_p/100):,.0f}）"

        o_mid = max(-1.8, min(2.2, lead_bias * 0.85))
        sec3 = "\n".join([
            f"🔮【三、{target_wd_str} 台股開盤／收盤漲跌機率與四大劇本（{"劇本為" if ctx else ""}規則式情境估算，未經回測校準｜基準 {tw_base:,.2f} / {tw_base_pct:+.2f}%{base_note}）】",
            f"- 大盤 60 日波浪費波防線（區間 {lo60:,.1f}～{hi60:,.1f}｜月線 20MA {ma20_tw:,.1f}）：",
            f"  - 上檔反壓：0.236 {f236:,.0f} ➔ 0.382 {f382:,.0f} ➔ 0.500 中軸 {f500:,.0f}",
            f"  - 下檔防守：{lo60:,.0f}（60日低點鐵底）➔ 2.0×ATR 防插針 {tw_base - 2*tw_pack['atr14']:,.0f}",
            *_dl.index_lines(dl_index),
            *index_kbar_lines(tw_pack),
            f"- ⚖️ 總機率定調：開盤收紅 {open_up_prob}%｜終場收紅 {close_up_prob}.0% vs. 收黑 {close_dn_prob}.0%（{prob_src}）",
            "- 四版本條件機率矩陣：",
            f"  - 【版本一・順應美股跳空後消化賣壓守穩收紅（機率 {p_v1}%）】開估 {_rng(o_mid-0.3, o_mid+0.3)}｜收估 {_rng(o_mid-0.5, o_mid+0.4)}",
            f"  - 【版本二・外資回補＋量能放大逾 5 日均量直攻反壓（機率 {p_v2}%）】開估 {_rng(o_mid+0.1, o_mid+0.7)}｜收估 {_rng(o_mid+0.5, o_mid+1.3)}",
            f"  - 【版本三・無量開高走低回測平盤留上影（機率 {p_v3}%）】開估 {_rng(o_mid-0.4, o_mid+0.1)}｜收估 {_rng(-0.4, 0.5)}",
            f"  - 【版本四・避險賣壓湧現翻黑回測前低（機率 {p_v4}%）】開估 {_rng(o_mid-0.9, o_mid-0.2)}｜收估 {_rng(-1.8, -0.5)}",
            "- ⏱️ 盤中四階段與 10:00 關鍵確認點：",
            "  1. 09:00～10:00 🔴 開盤換手禁追高區：消化隔夜情緒與解套賣壓，嚴禁市價追單！",
            "  2. 10:00～11:30 ⭐ 台灣時間 10 點開盤確認＋量能真偽檢核：確認站穩 VWAP 且預估量增方採 ROD 限價。",
            "  3. 11:30～12:30 🟢 午盤攻防：💎★ 00631L 若反彈遇壓評估分批調節回收現金。",
            "  4. 12:30～13:30 🟡 尾盤結算微調：防當沖獲利回吐，依 5MA 與月線確認留倉強度。",
        ])
    else:
        sec3 = "\n".join([f"🔮【三、{target_wd_str} 大盤 K 棒白話＋台股開盤／收盤漲跌機率】",
                          *_dl.index_lines(dl_index),
                          *index_kbar_lines(tw_pack),
                          "- 加權或跨市資料不足，暫停機率情境估算（★待核對）"])
    sections.append(sec3)

    if not compact_mode and tw_base > 0 and model_ready:
        slot_lines = _build_54_slots_5min_table(tw_base, lead_bias, close_up_prob)
        sec4 = "\n".join([
            f"⏱️【四、{target_wd_str} 09:00–13:30 全 54 時段每 5 分鐘預測漲跌燈號表】",
            "（規則式情境估算，未經回測校準：由開盤偏向與收紅機率依固定形狀展開，不可作為下單依據）",
            "格式：時間｜燈號（🔴偏漲／🟢偏跌／⚪震盪）｜漲/跌機率｜預估點位區間｜模組46/47盤勢節奏",
            *slot_lines,
        ])
        sections.append(sec4)

    sec5_2330 = _format_leader_wave_section(
        code="2330",
        title_label="六之一、2330 台積電",
        pack=p2330,
        adr_note=adr_note,
        extra_guard="09:00 嚴禁市價追高，待 10:00 後拉回守穩以 ROD 限價每次 1～2 股分批觀察。",
    )

    sec5_8039 = _format_leader_wave_section(
        code="8039",
        title_label="六之二、★ 8039 台虹",
        pack=p8039,
        adr_note="重點星號追蹤股（FCCL 與先進封裝膜題材；若跌破 0.618 嚴禁因便宜重壓攤平）。",
        extra_guard="09:00～09:30 禁接急跌刀；須見爆量止穩且隔日縮量不破低再小額 ROD（1,000～3,000 元）觀察。",
    )

    by_grp: dict[str, list[dict[str, Any]]] = {}
    for row in wl67:
        by_grp.setdefault(row["group"], []).append(row)

    core = (_policy.G_SPECIAL, _policy.G_STAR, _policy.G_FIVE, _policy.G_CORE, MY_GROUP)
    target_groups = [g for g in GROUP_DISPLAY_ORDER if g[0] in core] if compact_mode else GROUP_DISPLAY_ORDER
    top6 = top6_candidates(wl67)  # R11.2：Top 8
    top_lines = [f"💎【五之一、{target_wd_str} 零股可入手 Top 8（規則式篩選：站上月線、未拉高、防守距離 0.5 ATR～8%；非推薦）】"]
    for n, (it, plan) in enumerate(top6, 1):
        top_lines.append(f"{n}. {it['code']} {it['name']}（{'現' if it.get('live') else '收'} {_px(float(it['close']))}"
                         f" / {it['chg_pct']:+.2f}%）{prob_light(it.get('up_prob'))}漲{it['up_prob']}%"
                         f"｜{plan['text']}｜風險 {plan['risk_pct']:.1f}%｜{_dl.brief(dl_rows.get(it['code']))}{('｜K:' + it['kbar']) if it.get('kbar') else ''}")
    if top6:
        top_lines.append(f"- R1／S1（{_dl.day_label(dl_rows)}）是用前一交易日高低收推算的上、下檔參考價；括號為過去 60 個交易日碰到的比例，"
                         "回檔為收盤距當日高點的中位數。只是歷史統計，不保證會到。")
    if not top6:
        top_lines.append("- 今日無符合條件標的：保留現金、等回測，不勉強進場。")
    top_lines.append("- 進場依模組 46：09:00–09:15 不進場；回測成本線且三波賣壓不破才 ROD 零股分批；跌破防守價即出場。")
    sections.append("\n".join(top_lines))

    wl_header_title = (
        f"📌【五之二、{target_wd_str} 核心重點股短線買賣點（精簡版）】"
        if compact_mode
        else f"📌【五之二、{target_wd_str} 全 {len(wl67)} 檔自選股短線買賣點總表】"
    )
    sections.append(wl_header_title + "\n格式：代號 名稱（現/收 價 / 漲跌%）燈號 漲機率｜買點（ROD）｜停利｜防守價｜位階"
                    + ("\n（漲機率＝收盤高於前收的機率，依台指夜盤或美股、個股對大盤的連動與波動估算；大半在開盤跳空就反映，不是追價訊號" if ctx else
                       "\n（漲機率是「跨市動能＋是否站上月線」的規則估算，未經回測；條件相同的股票數字會一樣"
                       + ("" if model_ready else "；目前跨市資料不足，只反映月線位置")) + "）")

    shown = 0
    for grp_key, grp_title in target_groups:
        items = by_grp.get(grp_key, [])
        if not items and grp_key != DELISTED_GROUP:
            continue
        shown += 1
        grp_lines = [f"▸ {shown}. {re.sub(r'^[0-9]+[.] ', '', grp_title)}"]
        for it in items:
            if it.get("restricted"):
                grp_lines.append(f"  - {it['code']} {it['name']}：{it['note']}")
            elif not it.get("ok"):
                why = _policy.convertible_text(it["code"]) or "查無即時成交與日線資料"
                grp_lines.append(f"  - {it['code']} {it['name']}：★待核對（{why}）")
            else:
                px_lbl = "現" if it.get("live") else "收"
                src = f"｜{it['src']}" if it.get("src") else ""
                # 只有即時價、沒有日線者不給機率與買賣點（標籤已寫明均線資料不足）
                plan = (f"{prob_light(it['up_prob'])}漲{it['up_prob']}%｜{trade_plan(it)['text']}"
                        if it.get("up_prob") is not None else "")
                grp_lines.append(
                    f"  - {it['code']} {it['name']}（{px_lbl} {it['close']:,.2f} / {it['chg_pct']:+.2f}%{src}）"
                    f"{plan}｜{it['tag']}{('｜K:' + it['kbar']) if it.get('kbar') else ''}"
                    f"{'｜興櫃：無漲跌幅限制、量小價差大，僅供觀察' if it.get('type') == '興櫃' else ''}"
                )
        if grp_key == DELISTED_GROUP and not items:
            grp_lines.extend(f"  - {_policy.blocked_text(c)}" for c in _policy.DELISTED)
        sections.append("\n".join(grp_lines))

    if not compact_mode:
        dl_items = [r for r in wl67 if not r.get("restricted")]
        dl_miss = [str(r["code"]) for r in dl_items if not dl_rows.get(r["code"])]
        sections.append("\n".join([
            f"📏【五之三、全 {len(dl_items)} 檔每日目標價與回檔總表（{_dl.day_label(dl_rows)}）】",
            "格式：代號 名稱｜R1（過去 60 個交易日碰到比例）S1（同）｜回檔＝收盤距當日高點中位數。參考線，進出場以防守價為準",
            *[f"- {r['code']} {r['name']}｜{_dl.brief(dl_rows[r['code']])}" for r in dl_items if dl_rows.get(r["code"])],
            *([f"- ★待核對（日線不足或缺最近交易日）：{'、'.join(dl_miss)}"] if dl_miss else [])]))

    sections.append(sec5_2330)
    sections.append(sec5_8039)

    sec_contra = "\n".join([
        "🛡️【七、反方審查失效邊界總結（紀律閘門）】",
        f"- 若 {target_wd_str} 開盤受美股跳空走高，最大風險為 09:00 衝動追高買在壓力缺口，隨後遭遇前波套牢與量縮拉回。",
        f"- 請嚴格保留 {cash_band} 防禦現金，09:00～10:00 讓市場先完成換手，確認 10:00 後量能與月線支撐有效再執行現股零股 ROD 限價分批紀律！",
    ])
    sections.append(sec_contra)

    tw_base_str = f"{tw_base:,.2f}（{tw_base_pct:+.2f}%）" if tw_base > 0 else "★待核對"
    wtx_str = _q_str("WTX", ",.0f")
    live_at = bundle.get("live_at") or "★待核對"
    meta_line = (f"盤勢更新：{bundle['generated_at']}｜個股即時報價：{live_at}｜台股基準：{tw_base_str}"
                 f"｜台指期：{wtx_str}｜台股紅漲綠跌")
    if direct:
        meta_line = (f"{context98}｜個股查詢 {live_at}｜背景資料 {bundle['generated_at']}｜台股紅漲綠跌")
    report_title = f"V11.12.0 R19.0 一鍵戰報｜燈號 ✕ 總經 ✕ 54時段 ✕ Top8 ✕ 全{len(wl67)}檔買賣點（{target_wd_str}）"

    parts = split_line_memo_parts(
        report_title=report_title,
        meta_line=meta_line,
        sections=sections,
        max_chars=4850,
    )

    ok_67_cnt = sum(1 for r in wl67 if r.get("ok"))
    counts = watchlist_counts(wl67)
    return {
        "dl_index": dl_index,
        "dl_rows": dl_rows,
        "parts": parts,
        "target_wd_str": target_wd_str,
        "session_phase": session_phase,
        "light_tag": light_tag,
        "light_reason": why_light,
        "ai_picks": [(r, plan["text"]) for r, plan in top6],
        "base_note": base_note,
        "cash_band": cash_band,
        "vix_px": vix_px,
        "tw_base": tw_base,
        "tw_base_pct": tw_base_pct,
        "prob_src": prob_src,
        "open_up_prob": open_up_prob,
        "model_ready": model_ready,
        "close_up_prob": close_up_prob,
        "sox_str": _q_str("SOX", ",.1f"),
        "tsm_str": _q_str("TSM", ",.2f", "$"),
        "ok_67_cnt": ok_67_cnt,
        "total_67_cnt": len(wl67),
        "counts": counts,
    }


# ==============================================================================
# 三、 V11.5 主控渲染介面（一鍵點擊即產出・LINE 記事本自動切篇一鍵複製）
# ==============================================================================
@st.cache_data(ttl=10, show_spinner=False)
def _cached_live_quotes(_fetch_batch_fn, symbols: tuple) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """快取短於 20 秒的畫面更新間隔，避免抓取耗時讓下一輪沿用舊批次。"""
    try:
        quotes = _fetch_batch_fn(list(symbols)) or {}
    except Exception:
        quotes = {}
    status = (getattr(getattr(_fetch_batch_fn, "worker", None), "status", None)
              or getattr(_fetch_batch_fn, "last_status", None) or {})
    return quotes, datetime.now(TAIPEI_TZ).strftime("%H:%M:%S"), dict(status)


def render_daily_warroom_report_mode(
    fetch_twse_dashboard_fn: Callable[[], dict[str, Any]] | None = None,
    fetch_live_batch_fn: Callable[[list[str]], dict[str, Any]] | None = None,
    extra_symbols: list[tuple[str, str]] | None = None,
    stock_names: dict[str, str] | None = None,
    market_fn=None,
    ai_key_fn: Callable[[], str] | None = None,
) -> None:
    """渲染一鍵戰報：內建清單＋自選股＋行動自選卡＋庫存＋手動追加，盤中以證交所成交價覆蓋日線收盤."""
    _inject_warroom_css()
    typed = st.text_input("追加監控代號（選填，逗號分隔，例如 2881,2882,00878）", key="v115_wr_extra_codes",
                          max_chars=300)
    pooled = collect_extra_symbols(stock_names=stock_names, session=st.session_state, typed=typed)
    extra = tuple((str(a), str(b)) for a, b in list(extra_symbols or []) + pooled)
    my_codes = st.session_state.get("mqd_watch_codes")
    my_codes = my_codes if isinstance(my_codes, list) and my_codes else None
    if my_codes:
        # 使用「我的清單」時以清單為準：自選卡與庫存只提供名稱和市場別，不會把已移除的股票加回來
        added = collect_extra_symbols(stock_names=stock_names, session={}, typed=typed)
        specs = build_watchlist_specs(added, base_codes=my_codes, lookup=extra)
        extra = tuple((str(a), str(b)) for a, b in added)
    else:
        specs = build_watchlist_specs(extra)
    if my_codes:
        st.caption(f"⭐ 依「我的清單」{len(my_codes)} 檔產出（到「⚡ 一鍵戰報 → ⭐ 我的清單」可還原完整 101 檔）")
    n_total = len(specs)

    c_top1, c_top2 = st.columns([1.45, 1.0])
    with c_top1:
        compact_opt = st.toggle(
            "📄 精簡單篇模式（省略 54 時段表）",
            value=False,
            key="v115_wr_compact_toggle",
        )
    with c_top2:
        if st.button(f"🔄 立即重新連線刷新全 {n_total} 檔", type="primary", use_container_width=True, key="v115_wr_force_refresh"):
            if market_fn:
                market_fn(force=True)
            # Manual price refresh should not purge every user's daily data
            # or trigger another full rerun just to read the same symbols.
            symbols = tuple(s[1] for s in specs if s[0] not in RESTRICTED_CODES)
            _cached_live_quotes.clear(fetch_live_batch_fn, symbols)
            if fetch_twse_dashboard_fn is not None and hasattr(fetch_twse_dashboard_fn, "clear"):
                fetch_twse_dashboard_fn.clear()
            st.caption("已要求更新成交與加權。跨市分析及日線資料每 5 分鐘重查。")

    import market_live as market
    auto = st.toggle("自動更新戰報與加權走勢（20 秒）", value=market.is_open(market.clock()), key="auto98_wr")
    @st.fragment(run_every=20 if auto else None)
    def _refresh_report():
        return _render_report_data(extra, specs, n_total, compact_opt, fetch_live_batch_fn,
                                   fetch_twse_dashboard_fn, market_fn, ai_key_fn)
    pending = _refresh_report()
    if pending is None and st.session_state.pop("wr_fill_need", False):
        symbols = tuple(s[1] for s in specs if s[0] not in RESTRICTED_CODES)

        @st.fragment(run_every=FILL_EVERY)
        def _fill_report():
            # 第一次只記時間；約 4 秒後清掉這組代號的報價快取並重畫，批次只補查缺少的代號。
            import time as _time
            fs = st.session_state.setdefault("wr_fill", {"tries": 0, "armed": 0.0})
            now = _time.monotonic()
            if not fs["armed"]:
                fs["armed"] = now
                return
            if now - fs["armed"] < FILL_EVERY - 0.5:
                return
            fs["tries"] += 1
            fs["armed"] = 0.0
            _cached_live_quotes.clear(fetch_live_batch_fn, symbols)
            st.rerun()
        _fill_report()
    if pending is not None:
        # This lightweight timer only watches the initial load. It never
        # polls a data provider. A full rerun removes it once the cache is ready.
        @st.fragment(run_every=1)
        def _finish_report():
            if pending.done():
                st.rerun()      # 失敗時也重畫一次：上方會改顯示原因，並停止每秒檢查
        _finish_report()


REFRESH_REVISION = "11120-r190"
FILL_TRIES = 3
FILL_EVERY = 4


def _prev_phase(slot, value):
    """回傳 (上一筆, 目前值, 相位)，給 motion.roll 使用。"""
    from desk_ui import motion as live_motion
    prev, phase = live_motion.step(st.session_state, slot, value)
    return prev, value, phase


def fill_progress_html(state, got: int, total: int, attempt: int, dark: bool = False) -> str:
    """R5.1：證交所補齊進度。進度條以 transform 伸縮（重畫時平滑過渡），數字滾動。"""
    from desk_ui import motion as live_motion
    ink, hint, track, run = (("#e6eefb", "#9fb3cc", "#1b2a40", "#69e8d6") if dark
                             else ("#102b49", "#506783", "#e3ebf5", "#1060bf"))
    total = max(int(total), 1)
    got = max(0, min(int(got), total))
    ratio = got / total
    got_html = live_motion.roll(*_prev_phase("fill_got", str(got)))
    return (f'<div role="progressbar" aria-valuemin="0" aria-valuemax="{total}" aria-valuenow="{got}" '
            f'aria-label="證交所報價補齊 {got}/{total} 檔" style="margin:6px 0 12px;color:{ink};font-size:.88rem;'
            'font-variant-numeric:tabular-nums">'
            f'<div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap">'
            f'<span>證交所報價補齊中　{got_html} / {total} 檔</span>'
            f'<small style="color:{hint}">為避免超過證交所頻率上限分批查詢 · 第 {attempt} 輪</small></div>'
            f'<div style="height:6px;border-radius:3px;background:{track};overflow:hidden;margin-top:6px">'
            f'<i class="lm-fill" style="display:block;height:100%;background:{run};transform-origin:left center;'
            f'transform:scaleX({ratio:.4f})"></i></div></div>')


@st.cache_resource(show_spinner=False)
def _report_jobs():
    from market_live import _PublicJobs
    return _PublicJobs(2)


@st.cache_data(ttl=300, show_spinner=False)
def _cached_extra_histories(extra_specs: tuple) -> dict:
    """使用者自選股（不在內建清單者）的日線，5 分鐘快取；只有新增的幾檔需要下載。"""
    return _fetch_watchlist_histories(list(extra_specs))


class _MergedJob:
    """共用資料包＋自選股日線兩個工作合併成一個可等待的結果。"""

    def __init__(self, base, extra, extra_specs, keep=None):
        self.base, self.extra, self.extra_specs = base, extra, extra_specs
        self.keep = keep  # R10：我的清單的代號順序；None 表示完整內建清單

    def _jobs(self):
        return [j for j in (self.base, self.extra) if j is not None]

    def done(self):
        return all(j.done() for j in self._jobs())

    def exception(self):
        if not self.base.done():
            return None
        return self.base.exception()

    def result(self):
        bundle = dict(self.base.result())
        if self.extra_specs:
            hist = {}
            if self.extra is not None and self.extra.done() and self.extra.exception() is None:
                hist = self.extra.result() or {}
            extra_rows = _fetch_67_watchlist_metrics(bundle.get("lead_bias_pct", 0.0),
                                                     specs=list(self.extra_specs), hist_map=hist)
            bundle["watchlist_67"] = list(bundle["watchlist_67"]) + extra_rows
        if self.keep is not None:
            rank = {c: i for i, c in enumerate(self.keep)}
            rows = [r for r in bundle["watchlist_67"] if r.get("code") in rank]
            bundle["watchlist_67"] = sorted(rows, key=lambda r: rank[r.get("code")])
        return bundle


def warroom_bundle_job(specs) -> _MergedJob:
    """R4：共用資料包一律只算內建公開清單，所有使用者共用同一份（也可在首頁預先備好）；
    使用者自選股另開小工作下載日線，與共用資料包同時進行，到齊後合併。"""
    base_codes = {s[0] for s in FULL_WATCHLIST_67}
    extra_specs = tuple(tuple(s) for s in specs if s[0] not in base_codes)
    jobs = _report_jobs()
    base = jobs.submit("base", fetch_full_warroom_bundle, ())
    extra = jobs.submit(("extra",) + extra_specs, _cached_extra_histories, extra_specs) if extra_specs else None
    codes = [s[0] for s in specs]
    keep = None if set(codes) >= base_codes else codes
    return _MergedJob(base, extra, extra_specs, keep)


def prefetch_shared_bundle() -> None:
    """首頁畫完後在背景預備共用戰報資料包（5 分鐘快取，所有使用者共用），點進戰報時可直接顯示。"""
    try:
        _report_jobs().submit("base", fetch_full_warroom_bundle, ())
    except Exception:
        pass


def report_progress_html(live_done: bool, live_count: int, base_done: bool, extra_total: int,
                         extra_done: bool, dark: bool = False) -> str:
    """R4：戰報載入進度。逐項顯示已完成與進行中的步驟；進行中的步驟有不確定進度條（減少動態效果時靜止）。"""
    ink, hint, track, ok, run = (("#e6eefb", "#9fb3cc", "#1b2a40", "#42dca0", "#69e8d6") if dark
                                 else ("#102b49", "#506783", "#e3ebf5", "#027252", "#1060bf"))
    steps = [("證交所成交", live_done, f"當日 {live_count} 檔" if live_done else "查詢中"),
             ("海外與 101 檔日線", base_done, "完成" if base_done else "整理中")]
    if extra_total:
        steps.append(("自選股補抓", extra_done, f"{extra_total} 檔" if extra_done else "下載中"))
    items = []
    for name, done, note in steps:
        mark = "✓" if done else "…"
        items.append(
            f'<div role="listitem" class="{"done" if done else "run"}"><span class="m" aria-hidden="true">{mark}</span>'
            f'<span>{escape_txt(name)}</span><small>{escape_txt(note)}</small>'
            + ('' if done else '<i class="bar"><i></i></i>') + '</div>')
    finished = sum(1 for _, d, _ in steps if d)
    return f"""
<style>
.r4-prog{{margin:6px 0 10px;padding:0;display:grid;gap:8px;font-variant-numeric:tabular-nums}}
.r4-prog>div{{display:grid;grid-template-columns:22px 1fr auto;align-items:center;gap:4px 8px;color:{ink};font-size:.9rem}}
.r4-prog small{{color:{hint}}}
.r4-prog .m{{width:20px;height:20px;border-radius:50%;display:grid;place-items:center;font-size:.75rem;font-weight:700;
 background:{track};color:{hint}}}
.r4-prog>div.done .m{{background:{ok};color:#fff}}
.r4-prog .bar{{grid-column:2/4;height:3px;border-radius:2px;background:{track};overflow:hidden;display:block}}
.r4-prog .bar i{{display:block;height:100%;width:40%;background:{run};border-radius:2px;
 animation:r4-run 1.1s cubic-bezier(.4,0,.2,1) infinite;will-change:transform}}
@keyframes r4-run{{from{{transform:translateX(-100%)}}to{{transform:translateX(250%)}}}}
@media (prefers-reduced-motion:reduce){{.r4-prog .bar i{{animation:none;width:100%;opacity:.35}}}}
</style>
<div class="r4-prog" role="status" aria-live="polite" aria-label="戰報載入進度 {finished}/{len(steps)}"><div role="list" style="display:contents">{"".join(items)}</div></div>"""


def _waiting_rows(specs, quotes):
    # Without daily data only verified prints are eligible for the board.
    rows = [dict(code=c, yf_sym=s, name=name, restricted=c in RESTRICTED_CODES, ok=False)
            for c, s, name, _, _ in specs]
    return apply_live_quotes(rows, quotes)


def _render_daily_levels(built, rows) -> None:
    """R11.6：大盤目標價與回檔卡片，以及全清單總表（可排序）。"""
    from desk_ui import daily_levels as _dl
    with st.expander("📏 大盤目標價與回檔數據", expanded=True):
        st.markdown(_dl.html(built.get("dl_index"), dark=_is_dark_mode()), unsafe_allow_html=True)
    tbl = _dl.table(rows, built.get("dl_rows") or {})
    day = _dl.day_label(built.get("dl_rows") or {})
    if tbl.empty:
        return
    with st.expander(f"📏 全 {len(tbl)} 檔每日目標價與回檔總表（{day}）", expanded=False):
        st.caption("點欄位標題可排序。R1、R2 是上檔參考，S1、S2 是下檔參考；「碰R1%」是依台指夜盤或美股、價位距離與波動估算的機率；「收漲%」是收盤高於前收的機率。"
                   "只是歷史統計，不是買賣建議；進出場以主結論與主防守價為準。")
        pct = [c for c in tbl.columns if "%" in c]
        st.dataframe(tbl, hide_index=True, use_container_width=True, key="wr_daily_levels",
                     column_config={**{c: st.column_config.NumberColumn(c, format="%.1f") for c in pct},
                                    **{c: st.column_config.NumberColumn(c, format="%.2f")
                                       for c in ("現價", "R1", "R2", "S1", "S2")}})


def _render_report_data(extra, specs, n_total, compact_opt, fetch_live_batch_fn, fetch_twse_dashboard_fn, market_fn, ai_key_fn=None):
    from concurrent.futures import wait
    import market_live as market
    job = warroom_bundle_job(specs)
    with st.spinner(f"⚡ 正在同步華爾街終盤、台股基準、波浪三維度與全 {n_total} 檔自選股即時報價..."):
        quotes, live_at, link = {}, "★待核對", {}
        syms = tuple(s[1] for s in specs if s[0] not in RESTRICTED_CODES)
        if fetch_live_batch_fn is not None:
            quotes, live_at, link = _cached_live_quotes(fetch_live_batch_fn, syms)
        wait(job._jobs(), timeout=0.35)
        background = job.result() if job.done() and job.exception() is None else None
        if background is None:
            rows = _waiting_rows(specs, quotes)
            count = watchlist_counts(rows)
            snap = market_fn() if market_fn else {"index": None, "fx": None}
            st.markdown(f'<div class="wr-live-ready">報價查詢 {live_at} · 當日成交 {count["live"]} 檔'
                        f' · 待核對 {count["pending"]} 檔 · 已下市 {count["restricted"]} 檔</div>',
                        unsafe_allow_html=True)
            if job.done() and job.exception():
                st.warning("跨市或日線來源暫時無法取得，保留已核對的成交。請稍後刷新。")
            else:
                st.markdown(report_progress_html(
                    live_done=fetch_live_batch_fn is None or live_at != "★待核對", live_count=count["live"],
                    base_done=job.base.done(), extra_total=len(job.extra_specs),
                    extra_done=job.extra is None or job.extra.done(), dark=_is_dark_mode()),
                    unsafe_allow_html=True)
            if market_fn:
                market.market_chart(snap, key="report", dark=_is_dark_mode())
            tiles = market.breadth_html(rows, snap["index"], _is_dark_mode(), state=st.session_state)
            if tiles:
                st.markdown(tiles, unsafe_allow_html=True)
            return job if not job.done() or job.exception() is None else None
        bundle = dict(background)
        if fetch_live_batch_fn is not None:
            bundle["watchlist_67"] = apply_live_quotes(bundle["watchlist_67"], quotes)
            for key, code in (("p2330", "2330"), ("p8039", "8039")):
                hit = next((r for r in bundle["watchlist_67"] if r.get("code") == code and r.get("live")), None)
                if hit and isinstance(bundle.get(key), dict):
                    bundle[key] = {**bundle[key], "live": {k: hit[k] for k in ("close", "chg_pct", "src")}}
            valid = watchlist_counts(bundle["watchlist_67"])["live"]
            bundle["live_at"] = f"{live_at} 收到 {len(quotes)} 檔，採用 {valid} 檔"
            if quotes and not valid:
                today = datetime.now(TAIPEI_TZ).strftime("%Y%m%d")
                if all(isinstance(q, dict) and re.fullmatch(r"\d{8}", str(q.get("date_str","")))
                       and str(q["date_str"]) < today for q in quotes.values()):
                    bundle["live_at"] = f"{live_at} 收到 {len(quotes)} 檔歷史報價，尚無今日成交"
            bundle["link"] = link
            try:
                gate = market.MIS_GATE.state()
            except Exception:
                gate = {}
            fill = st.session_state.setdefault("wr_fill", {"tries": 0, "armed": 0.0})
            deferred = int(link.get("deferred_batches") or 0)
            filling = bool(deferred and not gate.get("cooling") and fill["tries"] < FILL_TRIES)
            if filling:
                # R5.1：批次被流量閘門暫緩（非證交所拒絕），自動補查並顯示進度。
                st.session_state["wr_fill_need"] = True
                st.markdown(fill_progress_html(st.session_state, valid, len(syms), fill["tries"] + 1,
                                               _is_dark_mode()), unsafe_allow_html=True)
            elif link.get("failed_batches"):
                st.warning(f"證交所 {link['failed_batches']} 批未完整取得。只列已核對成交，其餘分開標示。")
            if not deferred:
                st.session_state["wr_fill"] = {"tries": 0, "armed": 0.0}
            if filling:
                pass                    # 補齊中只顯示進度條，不同時顯示「未取得」警告
            elif gate.get("cooling"):
                st.warning(f"證交所限流冷卻中（約 {int(gate.get('cool_left', 0))} 秒後自動重試）。"
                           "冷卻期間沿用最近一筆報價並標示成交時間，其餘為日線收盤。")
            elif link.get("ok") is False:
                st.warning(f"證交所即時報價未取得（{escape_txt(str(link.get('reason', '')))}），"
                           "以下價格為日線收盤，請以標示的日期為準。")
        else:
            bundle["watchlist_67"] = apply_live_quotes(bundle["watchlist_67"], {})
        twse_dash = None
        import market_live as market
        if market_fn is not None:
            snap = market_fn()
            twse_dash = market.dash_fields(snap)
        elif fetch_twse_dashboard_fn is not None:
            try:
                twse_dash = fetch_twse_dashboard_fn()
            except Exception:
                twse_dash = None
        built = build_warroom_report_parts(bundle=bundle, twse_dash=twse_dash, compact_mode=compact_opt)

    if market_fn:
        from market_screener_v1110 import summarize_ma60_breadth

        market.market_chart(snap, key="report", dark=_is_dark_mode())
        ma60_stat = summarize_ma60_breadth(bundle["watchlist_67"])
        if ma60_stat["total"]:
            st.caption(
                f"季線分布（60 日）　▲ 站上季線 {ma60_stat['above']} 檔 · "
                f"▼ 跌破季線 {ma60_stat['below']} 檔"
                + (f" · ⚪ 待核對 {ma60_stat['unknown']} 檔" if ma60_stat["unknown"] else "")
            )
        summary = market.breadth_html(bundle["watchlist_67"], snap["index"], _is_dark_mode(),
                                      state=st.session_state, show_tiles=False)
        if summary:
            st.markdown(summary, unsafe_allow_html=True)
        tiles = market.breadth_html(bundle["watchlist_67"], snap["index"], _is_dark_mode(), state=st.session_state)
        if tiles:
            with st.expander(f"自選股漲跌分布　{built['counts']['live']} 檔當日成交", expanded=False):
                st.caption("依漲跌幅排序，格內為成交價與最後成交時間。日線、已下市與缺報價者均未計入。")
                st.markdown(tiles, unsafe_allow_html=True)
    parts = built["parts"]
    momentum = (f"跨市動能 {bundle['lead_bias_pct']:+.2f}% · 非大盤漲跌"
                if built["model_ready"] else "需核對費半、TSM 與那指期")

    from desk_ui import motion as live_motion
    kpi_live = live_motion.roll(*_prev_phase("kpi_live", str(built['counts']['live'])))
    kpi_daily = live_motion.roll(*_prev_phase("kpi_daily", str(built['counts']['daily'])))
    verdict = live_motion.verdict_html(
        st.session_state, light_tag=built["light_tag"], cash_band=built["cash_band"], vix=built.get("vix_px"),
        open_prob=built.get("open_up_prob"), close_prob=built.get("close_up_prob"),
        target=str(built["target_wd_str"]).split("(")[0].split("（")[0], momentum=momentum,
        ready=bool(built["model_ready"]), dark=_is_dark_mode())
    st.caption(f"開盤與終場機率：{built.get('prob_src', '規則估算，未經回測')}。")
    st.markdown(live_motion.done_chip(
        st.session_state, "wr_done", (bundle.get("generated_at"), bundle.get("live_at")),
        f"戰報已更新 · {bundle.get('generated_at') or '★待核對'}",
        dark=_is_dark_mode()), unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="wr-hero">
            <div class="wr-hero-top">
                <span class="wr-title">一鍵全 {built['total_67_cnt']} 檔跨市即時戰報</span>
                <span class="wr-badge">已自動切分 {len(parts)} 篇｜每篇 ≤ 5,000 字</span>
            </div>
            <div class="wr-sub">
                <b>目標時段</b>：{built['target_wd_str']} · {built['session_phase']}<br>
                <b>LINE 一鍵複製說明</b>：直接點擊下方各篇純文字框右上角的「複製」圖示，即可零跑版貼入 LINE 記事本。
            </div>
        </div>
        {verdict}
        <div class="wr-kpi-grid">
            <div class="wr-kpi">
                <div class="wr-kpi-lbl">華爾街費半 / TSM ADR</div>
                <div class="wr-kpi-val" style="font-size:0.86rem;">{built['sox_str']}</div>
                <div class="wr-kpi-sub">TSM：{built['tsm_str']}</div>
            </div>
            <div class="wr-kpi">
                <div class="wr-kpi-lbl">全 {built['total_67_cnt']} 檔價格來源</div>
                <div class="wr-kpi-val">當日成交 {kpi_live}｜日線 {kpi_daily}</div>
                <div class="wr-kpi-sub">待核對 {built['counts']['pending']}｜已下市 {built['counts']['restricted']}｜報價 {escape_txt(bundle.get('live_at') or '★待核對')}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _render_daily_levels(built, bundle["watchlist_67"])

    from desk_ui import warroom_ai
    warroom_ai.render(bundle, built, twse_dash, ai_key_fn)

    for idx, part_txt in enumerate(parts, 1):
        char_len = len(part_txt)
        ok_badge = "符合 5,000 字內" if char_len <= 5000 else "略逾 5,000 字，請分段貼上"
        st.markdown(
            f"""
            <div class="wr-part-hdr">
                <span class="wr-part-title">LINE 記事本複製框　第 {idx} 篇／共 {len(parts)} 篇</span>
                <span class="wr-part-len">{char_len:,} / 5,000 字元 {ok_badge}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.code(part_txt, language="text")

    full_blob = ("\n\n" + "=" * 32 + "\n\n").join(parts)
    st.download_button(
        label="💾 下載完整 V11.12.0 戰報純文字檔 (.txt)",
        data=full_blob.encode("utf-8"),
        file_name=f"V11_10_0_Warroom_Report_{datetime.now(TAIPEI_TZ).strftime('%Y%m%d_%H%M')}.txt",
        mime="text/plain",
        use_container_width=True,
        key="v115_wr_dl_txt",
    )
