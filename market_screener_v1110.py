"""v11.10.0 Read-only market modules:
- MA60 Quarter-Line Badge Helper (站上季線 / 跌破季線)
- Module 46: ETF Dividend Calendar (TWSE ETF e添富 / TWT48U)
- Module 47: TWSE Full-Market Condition Screener (TWSE BWIBBU_d / T86)

Strict read-only research desk: no order placement, no broker credentials,
and all restricted/isolated codes are unconditionally excluded.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import math
import re
import time
from typing import Any, Callable

import pandas as pd
import requests
import streamlit as st

from stock_analysis_v117 import TAIPEI_TZ, _is_tw_trading_day, missed_trading_days

try:
    from quant_enhancer import RESTRICTED_CODES as _BASE_RESTRICTED
except Exception:
    from desk_ui.policy import BLOCKED_CODES as _BASE_RESTRICTED

REFRESH_REVISION = "11120-r142"
RESTRICTED_CODES: frozenset[str] = frozenset(str(c).strip().upper() for c in _BASE_RESTRICTED)

TWSE_ETF_DIV_URL = "https://www.twse.com.tw/rwd/zh/ETF/etfDiv?response=json"
TWSE_EXRIGHT_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT48U?response=json"
TWSE_BWIBBU_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?response=json"
TWSE_T86_URL = "https://www.twse.com.tw/rwd/zh/fund/T86?selectType=ALLBUT0999&response=json"

DEFAULT_POPULAR_ETFS: tuple[str, ...] = (
    "0050",
    "0056",
    "00878",
    "00919",
    "00929",
    "00713",
    "006208",
    "00850",
    "00679B",
    "00940",
)

_HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.twse.com.tw/",
}
_STOCK_CODE_RE = re.compile(r"^[0-9A-Z]{4,6}$")


def _clean_code(raw: Any) -> str:
    text = str(raw or "").strip().upper()
    if text.endswith(".TWO"):
        text = text[:-4]
    elif text.endswith(".TW"):
        text = text[:-3]
    return text


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    text = str(val).strip().replace(",", "").replace("%", "").replace("元", "")
    if not text or text in {"-", "--", "N/A", "nan", "None", "待公告"}:
        return None
    try:
        f = float(text)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def parse_roc_date(raw: Any) -> str | None:
    """Normalize ROC date (115/12/20, 115年12月20日) or Gregorian date to YYYY-MM-DD."""
    text = str(raw or "").strip()
    if not text or text in {"-", "--", "待公告", "無"}:
        return None
    m = re.search(r"(\d{2,4})\s*[年/\-.]\s*(\d{1,2})\s*[月/\-.]\s*(\d{1,2})", text)
    if not m:
        m8 = re.fullmatch(r"(\d{3,4})(\d{2})(\d{2})", text)      # 7 碼是民國（1151220），8 碼是西元
        if not m8:
            return None
        y, mo, d = int(m8.group(1)), int(m8.group(2)), int(m8.group(3))
        if len(text) == 7:
            y += 1911
    else:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            return None          # 兩碼年份分不清民國或西元，不猜
        if y < 1911:
            y += 1911
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


# ==============================================================================
# 1. MA60 季線狀態標籤與統計（零額外連線）
# ==============================================================================
def quarter_basis(dates, closes):
    """Keep only the inputs needed to replace today's partial bar exactly once."""
    try:
        bars = {}
        for d, c in zip(dates, closes):
            if type(d) is date:
                day = d
            elif isinstance(d, str) and re.fullmatch(r"\d{2}/\d{2}/\d{2}", d):
                day = datetime.strptime(d, "%y/%m/%d").date()
            else:
                day = pd.Timestamp(d).date()
            if not _is_tw_trading_day(day):
                continue
            bars[day] = _safe_float(c)
        return tuple(sorted(bars.items())[-60:])
    except (ValueError, TypeError, OverflowError):
        return ()


def _sessions_missing(earlier: date, later: date) -> int:
    """兩日之間缺幾個交易日；日曆未收錄的年份改用日曆天粗估（5 天內視為連續）。"""
    missed = missed_trading_days(earlier.isoformat(), later)
    return missed if missed is not None else int((later - earlier).days > 5)


def quarter_average(basis, today, current=None):
    """Daily close or 59 preceding sessions plus one verified price for today."""
    bars = [(d, p) for d, p in basis if d <= today and (current is None or d != today)]
    if current is not None:
        if not _is_tw_trading_day(today):
            return None
        bars.append((today, _safe_float(current)))
    bars = bars[-60:]
    if len(bars) < 60 or any(p is None or p <= 0 for _, p in bars):
        return None
    if _sessions_missing(bars[-1][0], today) != 0:
        return None
    if any(_sessions_missing(a[0], b[0]) != 0 for a, b in zip(bars, bars[1:])):
        return None
    return math.fsum(p for _, p in bars) / 60


def compute_ma60_badge(close: Any, ma60: Any) -> dict[str, Any]:
    """Compute quarter-line (60MA) standing status and percentage gap."""
    c = _safe_float(close)
    m = _safe_float(ma60)
    if c is None or m is None or c <= 0 or m <= 0:
        return {
            "status": "unknown",
            "label": "季線待核對",
            "emoji_label": "⚪ 季線待核對",
            "gap_pct": None,
            "css": "",
        }
    gap = round(((c - m) / m) * 100.0, 2)
    if c >= m:
        return {
            "status": "above",
            "label": "站上季線",
            "emoji_label": "🟢 站上季線",
            "gap_pct": gap,
            "css": "bull",
        }
    return {
        "status": "below",
        "label": "跌破季線",
        "emoji_label": "🔴 跌破季線",
        "gap_pct": gap,
        "css": "warn",
    }


def summarize_ma60_breadth(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Count above/below/unknown MA60 status across watchlist rows."""
    above = below = unknown = 0
    for r in rows or []:
        if r.get("restricted") or _clean_code(r.get("code")) in RESTRICTED_CODES:
            continue
        badge = r.get("ma60_badge")
        if not isinstance(badge, dict):
            px = r.get("price") if r.get("price") is not None else r.get("close")
            badge = compute_ma60_badge(px, r.get("ma60"))
        st_code = badge.get("status")
        if st_code == "above":
            above += 1
        elif st_code == "below":
            below += 1
        else:
            unknown += 1
    return {"above": above, "below": below, "unknown": unknown, "total": above + below + unknown}


def filter_rows_by_ma60(rows: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    """Filter watchlist rows by '站上季線' or '跌破季線'."""
    if mode not in ("站上季線", "跌破季線"):
        return [r for r in rows or [] if not r.get("restricted") and _clean_code(r.get("code")) not in RESTRICTED_CODES]
    target = "above" if mode == "站上季線" else "below"
    out = []
    for r in rows or []:
        if r.get("restricted") or _clean_code(r.get("code")) in RESTRICTED_CODES:
            continue
        badge = r.get("ma60_badge")
        if not isinstance(badge, dict):
            px = r.get("price") if r.get("price") is not None else r.get("close")
            badge = compute_ma60_badge(px, r.get("ma60"))
        if badge.get("status") == target:
            out.append(r)
    return out


# ==============================================================================
# 2. 模組 46：ETF 配息行事曆（TWSE ETF e添富 ＋ TWT48U 除權息預告）
# ==============================================================================
def _extract_table_fields_data(payload: Any) -> tuple[list[str], list[list[Any]], str]:
    if not isinstance(payload, dict):
        return [], [], ""
    data_date = parse_roc_date(payload.get("date")) or str(payload.get("date") or "").strip()
    if isinstance(payload.get("fields"), list) and isinstance(payload.get("data"), list):
        return [str(f).strip() for f in payload["fields"]], payload["data"], data_date
    for tbl in payload.get("tables") or []:
        if isinstance(tbl, dict) and isinstance(tbl.get("fields"), list) and isinstance(tbl.get("data"), list):
            return [str(f).strip() for f in tbl["fields"]], tbl["data"], data_date
    return [], [], data_date


def _find_col(fields: list[str], keywords: tuple[str, ...]) -> int | None:
    for idx, f in enumerate(fields):
        if any(k in f for k in keywords):
            return idx
    return None


def parse_twse_etf_div_payload(payload: Any) -> list[dict[str, Any]]:
    """Parse TWSE etfDiv JSON payload into normalized dividend records."""
    fields, data, data_date = _extract_table_fields_data(payload)
    if not fields or not data:
        return []
    i_code = _find_col(fields, ("證券代號", "代號"))
    i_name = _find_col(fields, ("證券簡稱", "證券名稱", "名稱"))
    i_ex = _find_col(fields, ("除息交易日", "除息日"))
    i_pay = _find_col(fields, ("收益分配發放日", "發放日"))
    i_amt = _find_col(fields, ("收益分配金額", "每單位", "配息金額", "分配金額"))
    if i_code is None:
        return []
    records: list[dict[str, Any]] = []
    for row in data:
        if not isinstance(row, (list, tuple)) or i_code >= len(row):
            continue
        code = _clean_code(row[i_code])
        if not _STOCK_CODE_RE.fullmatch(code) or code in RESTRICTED_CODES:
            continue
        name = str(row[i_name]).strip() if (i_name is not None and i_name < len(row)) else code
        ex_date = parse_roc_date(row[i_ex]) if (i_ex is not None and i_ex < len(row)) else None
        pay_date = parse_roc_date(row[i_pay]) if (i_pay is not None and i_pay < len(row)) else None
        cash_div = _safe_float(row[i_amt]) if (i_amt is not None and i_amt < len(row)) else None
        if cash_div is not None and cash_div < 0:
            cash_div = None
        records.append({
            "code": code,
            "name": name,
            "ex_date": ex_date,
            "pay_date": pay_date,
            "cash_div": cash_div,
            "source": "TWSE ETF e添富",
            "data_date": data_date or "",
        })
    return records


def parse_twse_exright_payload(payload: Any) -> list[dict[str, Any]]:
    """Parse TWSE TWT48U upcoming ex-dividend preview table."""
    fields, data, data_date = _extract_table_fields_data(payload)
    if not fields or not data:
        return []
    i_ex = _find_col(fields, ("除權息日期", "除權除息日期", "除息日"))
    i_code = _find_col(fields, ("股票代號", "證券代號", "代號"))
    i_name = _find_col(fields, ("名稱", "簡稱"))
    i_amt = _find_col(fields, ("現金股利", "息值"))
    if i_code is None:
        return []
    records: list[dict[str, Any]] = []
    for row in data:
        if not isinstance(row, (list, tuple)) or i_code >= len(row):
            continue
        code = _clean_code(row[i_code])
        if not _STOCK_CODE_RE.fullmatch(code) or code in RESTRICTED_CODES:
            continue
        name = str(row[i_name]).strip() if (i_name is not None and i_name < len(row)) else code
        ex_date = parse_roc_date(row[i_ex]) if (i_ex is not None and i_ex < len(row)) else None
        cash_div = _safe_float(row[i_amt]) if (i_amt is not None and i_amt < len(row)) else None
        if cash_div is not None and cash_div < 0:
            cash_div = None
        records.append({
            "code": code,
            "name": name,
            "ex_date": ex_date,
            "pay_date": None,
            "cash_div": cash_div,
            "source": "TWSE 除權息預告",
            "data_date": data_date or "",
        })
    return records


def build_etf_dividend_rows(
    target_codes: list[str] | tuple[str, ...],
    div_records: list[dict[str, Any]],
    stock_names: dict[str, str] | None = None,
    today: date | None = None,
    restricted_codes: frozenset[str] | set[str] | None = None,
) -> list[dict[str, Any]]:
    """Match target ETF codes with official dividend records; unannounced items show '待公告'."""
    today_d = today or datetime.now(TAIPEI_TZ).date()
    blocked = set(RESTRICTED_CODES) | {str(c).strip().upper() for c in (restricted_codes or ())}
    names = stock_names or {}

    seen: set[str] = set()
    clean_targets: list[str] = []
    for raw in target_codes or []:
        c = _clean_code(raw)
        if not c or c in seen or c in blocked or not _STOCK_CODE_RE.fullmatch(c):
            continue
        seen.add(c)
        clean_targets.append(c)

    by_code: dict[str, list[dict[str, Any]]] = {}
    for rec in div_records or []:
        c = _clean_code(rec.get("code"))
        if not c or c in blocked:
            continue
        by_code.setdefault(c, []).append(rec)

    rows: list[dict[str, Any]] = []
    for code in clean_targets:
        cands = by_code.get(code, [])
        chosen: dict[str, Any] | None = None
        if cands:
            upcoming = [r for r in cands if r.get("ex_date") and r["ex_date"] >= today_d.isoformat()]
            if upcoming:
                chosen = min(upcoming, key=lambda r: (r["ex_date"], 0 if r.get("pay_date") else 1))
            else:
                dated = [r for r in cands if r.get("ex_date")]
                chosen = max(dated, key=lambda r: r["ex_date"]) if dated else cands[0]

        if chosen and chosen.get("ex_date") and chosen.get("cash_div") is None:
            other = next((r for r in cands if r.get("ex_date") == chosen["ex_date"]
                          and (r.get("cash_div") or 0) > 0), None)
            if other:
                chosen = dict(chosen, cash_div=other["cash_div"],
                              source=chosen.get("source", "") + " / " + other.get("source", ""))
        display_name = (
            (chosen.get("name") if chosen and chosen.get("name") else None)
            or names.get(f"{code}.TW")
            or names.get(f"{code}.TWO")
            or names.get(code)
            or code
        )

        if not chosen or not chosen.get("ex_date"):
            rows.append({
                "code": code,
                "name": display_name,
                "ex_date": "待公告",
                "cash_div": None,
                "cash_div_str": "待公告",
                "pay_date": "待公告",
                "status": "⏳ 待公告",
                "sort_rank": 3,
                "days_left": 9999,
                "source": chosen.get("source", "TWSE ETF e添富") if chosen else "TWSE ETF e添富",
            })
            continue

        ex_iso = chosen["ex_date"]
        pay_iso = chosen.get("pay_date") or "待公告"
        amt = chosen.get("cash_div")
        amt_str = f"{amt:.4f}".rstrip("0").rstrip(".") if amt is not None else "待公告"
        ex_dt = date.fromisoformat(ex_iso)
        delta = (ex_dt - today_d).days
        if delta > 0:
            status = f"📅 即將除息 (D-{delta})"
            rank = 0
        elif delta == 0:
            status = "🔔 今日除息"
            rank = 0
        else:
            if pay_iso != "待公告" and pay_iso >= today_d.isoformat():
                status = "💰 已除息・待發放"
                rank = 1
            else:
                status = "✅ 最近一次已除息"
                rank = 2

        rows.append({
            "code": code,
            "name": display_name,
            "ex_date": ex_iso,
            "cash_div": amt,
            "cash_div_str": amt_str,
            "pay_date": pay_iso,
            "status": status,
            "sort_rank": rank,
            "days_left": delta if delta >= 0 else 5000 - delta,
            "source": chosen.get("source", "TWSE ETF e添富"),
        })

    rows.sort(key=lambda r: (r["sort_rank"], r["days_left"], r["code"]))
    return rows


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_etf_dividend_sources() -> dict[str, Any]:
    """Fetch official TWSE ETF dividend & ex-right preview tables (read-only)."""
    now_str = datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S")
    records: list[dict[str, Any]] = []
    sources: list[str] = []
    errors: list[str] = []
    data_dates: list[str] = []

    with requests.Session() as sess:
        sess.headers.update(_HTTP_HEADERS)
        for url, parser, label in (
            (TWSE_ETF_DIV_URL, parse_twse_etf_div_payload, "TWSE ETF e添富"),
            (TWSE_EXRIGHT_URL, parse_twse_exright_payload, "TWSE 除權息預告"),
        ):
            try:
                resp = sess.get(url, timeout=6)
                resp.raise_for_status()
                js = resp.json()
                parsed = parser(js)
                if parsed:
                    records.extend(parsed)
                    sources.append(label)
                    d0 = next((r.get("data_date") for r in parsed if r.get("data_date")), "")
                    if d0:
                        data_dates.append(d0)
            except Exception as exc:
                errors.append(f"{label}: {type(exc).__name__}")

    return {
        "records": records,
        "sources": sources,
        "data_date": max(data_dates) if data_dates else "來源未註明",
        "fetched_at": now_str,
        "errors": errors,
    }


def render_etf_dividend_calendar_section(
    watchlist_codes: list[str] | tuple[str, ...] | None = None,
    portfolio_codes: list[str] | tuple[str, ...] | None = None,
    stock_names: dict[str, str] | None = None,
    compact: bool = False,
    key_prefix: str = "etf_div",
) -> None:
    """Render Module 46: ETF Dividend Calendar inside ETF Zone or Portfolio Pulse."""
    combined: list[str] = []
    for src_list in (portfolio_codes or [], watchlist_codes or []):
        for raw in src_list:
            c = _clean_code(raw)
            if c.startswith("00") and c not in combined and c not in RESTRICTED_CODES:
                combined.append(c)

    if not compact:
        for c in DEFAULT_POPULAR_ETFS:
            if c not in combined and c not in RESTRICTED_CODES:
                combined.append(c)

    if not combined:
        st.caption("目前清單中未偵測到 ETF 代號（00 開頭）。")
        return

    if not compact:
        c1, c2 = st.columns([3, 1])
        with c1:
            custom_txt = st.text_input(
                "追加查詢 ETF 代號（逗號分隔，例如 0050, 00919, 00679B）",
                value="",
                key=f"{key_prefix}_custom",
            )
        with c2:
            st.write("")
            if st.button("🔄 更新配息資料", key=f"{key_prefix}_refresh", use_container_width=True):
                fetch_etf_dividend_sources.clear()
                st.rerun()
        for tok in re.split(r"[,\s、;]+", custom_txt.strip()):
            c = _clean_code(tok)
            if c.startswith("00") and _STOCK_CODE_RE.fullmatch(c) and c not in combined and c not in RESTRICTED_CODES:
                combined.insert(0, c)

    pack = fetch_etf_dividend_sources()
    rows = build_etf_dividend_rows(combined, pack["records"], stock_names=stock_names)

    src_lbl = " / ".join(pack["sources"]) if pack["sources"] else "證交所公開接口暫無回應"
    st.caption(
        f"📅 資料日期：{pack['data_date']}｜來源：{src_lbl}｜查詢時間：{pack['fetched_at']}（台北時間）"
    )
    if not pack["records"]:
        st.warning("配息來源暫時無法核對，請稍後重試。")
        return
    if len(pack["sources"]) < 2:
        st.warning("部分來源缺漏，未查到的配息資料仍待核對。")
        for row in rows:
            if row["ex_date"] == "待公告":
                row.update(ex_date="待核對", cash_div_str="待核對", pay_date="待核對",
                           status="資料不完整", source="來源缺漏")

    df = pd.DataFrame([
        {
            "代號": r["code"],
            "ETF 名稱": r["name"],
            "除息交易日": r["ex_date"],
            "每單位配息(元)": r["cash_div_str"],
            "發放日": r["pay_date"],
            "狀態": r["status"],
            "資料來源": r["source"],
        }
        for r in rows
    ])
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.caption("說明：僅整理證交所公開配息資訊，未公告項目標示「待公告」，不預測配息亦不構成投資建議。")


# ==============================================================================
# 3. 模組 47：全市場上市條件選股器（TWSE BWIBBU_d ＋ T86 外資連買）
# ==============================================================================
def _positive(raw: Any) -> float | None:
    value = _safe_float(raw)
    return value if value is not None and value > 0 else None


def parse_twse_bwibbu_payload(payload: Any) -> tuple[str, dict[str, dict[str, Any]]]:
    """Parse TWSE BWIBBU_d (PE, Dividend Yield %, PBR) daily market table."""
    fields, data, data_date = _extract_table_fields_data(payload)
    if not fields or not data:
        return data_date, {}
    i_code = _find_col(fields, ("證券代號", "代號"))
    i_name = _find_col(fields, ("證券名稱", "名稱"))
    i_yield = _find_col(fields, ("殖利率",))
    i_pe = _find_col(fields, ("本益比",))
    i_pbr = _find_col(fields, ("股價淨值比",))
    i_div = _find_col(fields, ("股利年度",))
    if i_code is None:
        return data_date, {}

    out: dict[str, dict[str, Any]] = {}
    for row in data:
        if not isinstance(row, (list, tuple)) or i_code >= len(row):
            continue
        code = _clean_code(row[i_code])
        if not _STOCK_CODE_RE.fullmatch(code) or code in RESTRICTED_CODES:
            continue
        name = str(row[i_name]).strip() if (i_name is not None and i_name < len(row)) else code
        out[code] = {
            "code": code,
            "name": name,
            "yield_pct": _safe_float(row[i_yield]) if (i_yield is not None and i_yield < len(row)) else None,
            # 虧損公司的本益比公告為「-」或 0，都不是真的 0 倍
            "pe": _positive(row[i_pe]) if (i_pe is not None and i_pe < len(row)) else None,
            "pbr": _positive(row[i_pbr]) if (i_pbr is not None and i_pbr < len(row)) else None,
            "div_year": str(row[i_div]).strip() if (i_div is not None and i_div < len(row)) else "",
        }
    return data_date, out


def parse_twse_t86_payload(payload: Any) -> tuple[str, dict[str, dict[str, Any]]]:
    """Parse TWSE T86 daily institutional buy/sell table (convert shares to lots)."""
    fields, data, data_date = _extract_table_fields_data(payload)
    if not fields or not data:
        return data_date, {}
    i_code = _find_col(fields, ("證券代號", "代號"))
    i_foreign = _find_col(fields, ("外陸資買賣超股數(不含外資自營商)", "外資買賣超股數"))
    i_trust = _find_col(fields, ("投信買賣超股數",))
    i_total = _find_col(fields, ("三大法人買賣超股數",))
    if i_code is None or i_foreign is None:
        return data_date, {}

    out: dict[str, dict[str, Any]] = {}
    for row in data:
        if not isinstance(row, (list, tuple)) or i_code >= len(row) or i_foreign >= len(row):
            continue
        code = _clean_code(row[i_code])
        if not _STOCK_CODE_RE.fullmatch(code) or code in RESTRICTED_CODES:
            continue
        f_sh = _safe_float(row[i_foreign])
        t_sh = _safe_float(row[i_trust]) if (i_trust is not None and i_trust < len(row)) else None
        tot_sh = _safe_float(row[i_total]) if (i_total is not None and i_total < len(row)) else None
        if f_sh is None:
            continue
        out[code] = {
            "foreign_lots": f_sh / 1000.0,
            "trust_lots": t_sh / 1000.0 if t_sh is not None else None,
            "total_lots": tot_sh / 1000.0 if tot_sh is not None else None,
        }
    return data_date, out


def compute_foreign_buy_streak(
    daily_t86_maps: list[tuple[str, dict[str, dict[str, Any]]]],
) -> dict[str, dict[str, Any]]:
    """Compute consecutive foreign net-buy days and 5-day cumulative foreign lots.

    `daily_t86_maps` should be ordered newest trading day first.
    """
    if not daily_t86_maps:
        return {}
    by_day = {}
    for raw_day, entries in daily_t86_maps:
        day = parse_roc_date(raw_day)
        if day and _is_tw_trading_day(date.fromisoformat(day)):
            by_day.setdefault(day, entries)
    ordered = []
    for day in sorted(by_day, reverse=True)[:5]:
        if ordered and _sessions_missing(date.fromisoformat(day), date.fromisoformat(ordered[-1][0])) != 0:
            break
        ordered.append((day, by_day[day]))
    all_codes: set[str] = set()
    for _, m in ordered:
        all_codes.update(m.keys())

    stats: dict[str, dict[str, Any]] = {}
    for code in all_codes:
        if code in RESTRICTED_CODES:
            continue
        streak = 0
        streak_alive = True
        cum_foreign = 0.0
        latest_foreign = latest_total = None
        available = 0
        for idx, (_, day_map) in enumerate(ordered):
            rec = day_map.get(code)
            fl = _safe_float(rec.get("foreign_lots")) if rec else None
            if fl is None:
                break
            available += 1
            if idx == 0:
                latest_foreign = fl
                latest_total = _safe_float(rec.get("total_lots"))
            cum_foreign += fl
            if streak_alive and fl > 0:
                streak += 1
            else:
                streak_alive = False
        stats[code] = {
            "foreign_lots_latest": latest_foreign,
            "foreign_5d_lots": round(cum_foreign, 3) if available == 5 else None,
            "foreign_buy_streak": streak if available else None,
            "inst_total_lots_latest": latest_total,
            "available_days": available,
        }
    return stats


def screen_twse_market(
    bwibbu_map: dict[str, dict[str, Any]],
    foreign_stats: dict[str, dict[str, Any]] | None = None,
    *,
    min_yield: float = 4.0,
    max_pe: float = 15.0,
    max_pbr: float | None = None,
    min_foreign_streak: int = 0,
    min_foreign_5d_lots: float | None = None,
    high_yield_warn_pct: float = 10.0,
    restricted_codes: frozenset[str] | set[str] | None = None,
) -> list[dict[str, Any]]:
    """Screen TWSE listed stocks by valuation + foreign institutional streak."""
    blocked = set(RESTRICTED_CODES) | {str(c).strip().upper() for c in (restricted_codes or ())}
    f_map = foreign_stats or {}
    results: list[dict[str, Any]] = []

    for raw_code, rec in (bwibbu_map or {}).items():
        code = _clean_code(raw_code)
        if not _STOCK_CODE_RE.fullmatch(code) or code in blocked:
            continue
        y = _safe_float(rec.get("yield_pct"))
        pe = _safe_float(rec.get("pe"))
        pbr = _safe_float(rec.get("pbr"))
        if y is None or y < float(min_yield):
            continue
        if pe is None or pe <= 0 or pe > float(max_pe):
            continue
        if max_pbr is not None and (pbr is None or pbr <= 0 or pbr > float(max_pbr)):
            continue

        fst = f_map.get(code, {})
        streak = fst.get("foreign_buy_streak")
        f5d = _safe_float(fst.get("foreign_5d_lots"))
        f1d = _safe_float(fst.get("foreign_lots_latest"))
        inst1d = _safe_float(fst.get("inst_total_lots_latest"))

        if int(min_foreign_streak) > 0 and (streak is None or streak < int(min_foreign_streak)):
            continue
        if min_foreign_5d_lots is not None and (f5d is None or f5d < float(min_foreign_5d_lots)):
            continue

        warn = (
            f"⚠️ 殖利率≥{high_yield_warn_pct:.0f}%，請先查一次性獲利或貼息"
            if y >= float(high_yield_warn_pct)
            else "正常"
        )
        results.append({
            "code": code,
            "name": str(rec.get("name") or code).strip(),
            "yield_pct": round(y, 2),
            "pe": round(pe, 2),
            "pbr": round(pbr, 2) if pbr is not None else None,
            "foreign_buy_streak": streak,
            "foreign_lots_latest": f1d,
            "foreign_5d_lots": f5d,
            "inst_total_lots_latest": inst1d,
            "yield_alert": warn,
        })

    results.sort(key=lambda r: (-r["yield_pct"], -(r["foreign_buy_streak"] or 0), r["pe"], r["code"]))
    return results


def _recent_tw_trading_dates(max_days: int = 5, today: date | None = None) -> list[str]:
    d = today or datetime.now(TAIPEI_TZ).date()
    out: list[str] = []
    guard = 0
    while len(out) < max_days and guard < 25:
        if _is_tw_trading_day(d):
            out.append(d.strftime("%Y%m%d"))
        d -= timedelta(days=1)
        guard += 1
    return out


REQUEST_GAP_SEC = 0.6     # 連續查詢證交所日報的間隔，避免被限流


class _NoReport(RuntimeError):
    """沒有估值表；帶著連線紀錄往外丟，不寫進快取。"""

    def __init__(self, pack):
        super().__init__("BWIBBU_d unavailable")
        self.pack = pack


def fetch_twse_screener_data(lookback_days: int = 5) -> dict[str, Any]:
    try:
        return _screener_cached(lookback_days)
    except _NoReport as exc:
        return exc.pack


@st.cache_data(ttl=1800, show_spinner=False)
def _screener_cached(lookback_days: int = 5) -> dict[str, Any]:
    """Fetch TWSE BWIBBU_d (latest available trading day) and recent T86 tables."""
    now_str = datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S")
    cand_dates = _recent_tw_trading_dates(max_days=max(lookback_days + 2, 7))
    bwibbu_date = ""
    bwibbu_map: dict[str, dict[str, Any]] = {}
    t86_days: list[tuple[str, dict[str, dict[str, Any]]]] = []
    errors: list[str] = []

    with requests.Session() as sess:
        sess.headers.update(_HTTP_HEADERS)
        for d_str in cand_dates[:4]:
            try:
                r = sess.get(f"{TWSE_BWIBBU_URL}&selectType=ALL&date={d_str}", timeout=6)
                r.raise_for_status()
                dd, parsed = parse_twse_bwibbu_payload(r.json())
                if parsed:
                    if dd != date.fromisoformat(d_str).isoformat():
                        errors.append(f"BWIBBU_d({d_str}) 日期不符")
                        continue
                    bwibbu_date = dd
                    bwibbu_map = parsed
                    break
            except Exception as exc:
                errors.append(f"BWIBBU_d({d_str}): {type(exc).__name__}")

        for d_str in cand_dates:
            if len(t86_days) >= lookback_days:
                break
            time.sleep(REQUEST_GAP_SEC)
            try:
                r = sess.get(f"{TWSE_T86_URL}&date={d_str}", timeout=6)
                r.raise_for_status()
                dd, parsed = parse_twse_t86_payload(r.json())
                if parsed:
                    if dd != date.fromisoformat(d_str).isoformat():
                        errors.append(f"T86({d_str}) 日期不符")
                        continue
                    if t86_days and _sessions_missing(date.fromisoformat(dd), date.fromisoformat(t86_days[-1][0])) != 0:
                        errors.append("T86 交易日不連續")
                        break
                    t86_days.append((dd, parsed))
            except Exception as exc:
                errors.append(f"T86({d_str}): {type(exc).__name__}")

    foreign_stats = compute_foreign_buy_streak(t86_days)
    pack = {
        "bwibbu_date": bwibbu_date,
        "bwibbu_map": bwibbu_map,
        "t86_dates": [d for d, _ in t86_days],
        "foreign_stats": foreign_stats,
        "fetched_at": now_str,
        "errors": errors,
    }
    if not bwibbu_map:
        raise _NoReport(pack)      # 失敗不快取，下次可立即重試
    return pack


def render_twse_market_screener_mode(
    stock_names: dict[str, str] | None = None,
    on_pick_stock_fn: Callable[[str], None] | None = None,
) -> None:
    """Render Module 47: Full TWSE Market Condition Screener."""
    st.subheader("🔎 模組 47｜全市場上市條件選股器（TWSE 官方公開資料）")
    st.caption("僅依證交所每日公開之本益比／殖利率／PBR（BWIBBU_d）與三大法人日報（T86）整理篩選，非投資建議、無下單功能，並自動隔離所有禁查股號。")

    p1, p2, p3, p4 = st.columns(4)
    if p1.button("💰 高息價值 (殖利率≥4%·PE≤15)", use_container_width=True, key="scr_preset_val"):
        st.session_state.update(scr_min_yield=4.0, scr_max_pe=15.0, scr_use_pbr=False, scr_min_streak=0)
    if p2.button("🏦 外資連3買價值 (PE≤18)", use_container_width=True, key="scr_preset_for"):
        st.session_state.update(scr_min_yield=3.0, scr_max_pe=18.0, scr_use_pbr=False, scr_min_streak=3)
    if p3.button("💎 低估低PBR (PBR≤1.5)", use_container_width=True, key="scr_preset_pbr"):
        st.session_state.update(scr_min_yield=4.0, scr_max_pe=15.0, scr_use_pbr=True, scr_max_pbr=1.5, scr_min_streak=0)
    if p4.button("🔄 重新抓取證交所日報", use_container_width=True, key="scr_refresh_btn"):
        _screener_cached.clear()
        st.rerun()

    c1, c2, c3, c4 = st.columns(4)
    min_yield = c1.number_input("最低殖利率 (%)", min_value=0.0, max_value=30.0, step=0.5, value=float(st.session_state.get("scr_min_yield", 4.0)), key="scr_min_yield")
    max_pe = c2.number_input("最高本益比 (PE)", min_value=1.0, max_value=100.0, step=1.0, value=float(st.session_state.get("scr_max_pe", 15.0)), key="scr_max_pe")
    min_streak = c3.slider("外資至少連買天數", min_value=0, max_value=5, value=int(st.session_state.get("scr_min_streak", 0)), key="scr_min_streak")
    use_pbr = c4.checkbox("限制股價淨值比 (PBR)", value=bool(st.session_state.get("scr_use_pbr", False)), key="scr_use_pbr")
    max_pbr: float | None = None
    if use_pbr:
        max_pbr = float(c4.number_input("最高 PBR", min_value=0.2, max_value=20.0, step=0.1, value=float(st.session_state.get("scr_max_pbr", 2.0)), key="scr_max_pbr"))

    with st.spinner("正在連線證交所 BWIBBU_d 與 T86 日報..."):
        pack = fetch_twse_screener_data(lookback_days=5)

    if not pack["bwibbu_map"]:
        st.warning("目前無法取得證交所 BWIBBU_d 估值資料，請稍後重試。")
        if pack["errors"]:
            st.caption("連線紀錄：" + "；".join(pack["errors"][:3]))
        return

    t86_span = f"{pack['t86_dates'][-1]}～{pack['t86_dates'][0]}（共 {len(pack['t86_dates'])} 交易日）" if pack["t86_dates"] else "無 T86 資料"
    st.info(
        f"📌 **估值資料日**：{pack['bwibbu_date']}（TWSE `BWIBBU_d`）｜"
        f"**法人資料**：{t86_span}（TWSE `T86`）｜**查詢時間**：{pack['fetched_at']}"
    )

    if len(pack["t86_dates"]) < 5 or pack["t86_dates"][0] != pack["bwibbu_date"]:
        st.warning("估值與法人報表日期有差異或未滿五日。連買只計連續可核對日，缺漏的五日合計留白。")
    matched = screen_twse_market(
        pack["bwibbu_map"],
        pack["foreign_stats"],
        min_yield=min_yield,
        max_pe=max_pe,
        max_pbr=max_pbr,
        min_foreign_streak=min_streak,
    )

    warn_cnt = sum(1 for r in matched if r["yield_alert"] != "正常")
    st.markdown(
        f'<div role="region" aria-label="選股篩選統計" style="padding:10px 14px;border-radius:12px;border:1px solid rgba(131,154,179,.32);margin-bottom:10px;font-variant-numeric:tabular-nums;box-shadow:0 1px 2px rgba(20,23,26,.04);">'
        f'符合條件：<b>{len(matched)}</b> 檔上市股（全市場掃描 {len(pack["bwibbu_map"])} 檔）'
        f'　｜　高殖利率提醒（≥10%）：<b>{warn_cnt}</b> 檔</div>',
        unsafe_allow_html=True,
    )

    if not matched:
        st.caption("目前條件下無符合個股，可適度放寬本益比、殖利率或外資連買天數。")
        return

    df = pd.DataFrame([
        {
            "代號": r["code"],
            "名稱": r["name"],
            "殖利率(%)": r["yield_pct"],
            "本益比(PE)": r["pe"],
            "股價淨值比(PBR)": r["pbr"],
            "外資連買(日)": r["foreign_buy_streak"],
            "外資當日(張)": r["foreign_lots_latest"],
            "外資近5日(張)": r["foreign_5d_lots"],
            "三大法人當日(張)": r["inst_total_lots_latest"],
            "高殖利率提醒": r["yield_alert"],
        }
        for r in matched
    ])
    try:
        from desk_ui import visual_hub as _vh
        _scr_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        _sc1, _sc2 = st.columns([1.25, 1.0])
        with _sc1:
            _fig_q = _vh.plotly_screener_quadrant_fig(df, dark=_scr_dark)
            if _fig_q is not None:
                st.plotly_chart(_fig_q, width="stretch", config={"displayModeBar": False})
        with _sc2:
            _fig_f = _vh.plotly_screener_foreign_top_fig(df, dark=_scr_dark)
            if _fig_f is not None:
                st.plotly_chart(_fig_f, width="stretch", config={"displayModeBar": False})
    except Exception:
        pass
    st.dataframe(df, hide_index=True, use_container_width=True)

    d1, d2 = st.columns([2, 1])
    with d1:
        if on_pick_stock_fn:
            pick_opts = [f"{r['code']} {r['name']}" for r in matched[:50]]
            chosen_lbl = st.selectbox("快速帶入「🇹🇼 台股診斷」深度檢視", options=pick_opts, key="scr_jump_pick")
            if st.button("🚀 切換至台股診斷", type="primary", use_container_width=True, key="scr_jump_btn"):
                on_pick_stock_fn(chosen_lbl.split()[0])
    with d2:
        st.download_button(
            "💾 下載篩選清單 (.csv)",
            data=df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"twse_screener_{pack['bwibbu_date'] or 'latest'}.csv",
            mime="text/csv",
            use_container_width=True,
            key="scr_dl_csv",
        )
    st.caption("⚠️ 提醒：高殖利率（≥10%）常伴隨一次性業外獲利、景氣循環高點或長期貼息風險，請務必搭配基本面與技術面核對。")
