"""Module 45. Pure research calculations. Public TWSE inputs or user-provided trades."""

import csv
import io
import math
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import pandas as pd
import requests

TW = timezone(timedelta(hours=8))
T86 = "https://www.twse.com.tw/rwd/zh/fund/T86"
MARGIN = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN"
SIDES = ("外陸資", "投信", "自營商", "三大法人")
FIELDS = (
    "外陸資買賣超股數(不含外資自營商)",
    "投信買賣超股數",
    "自營商買賣超股數",
    "三大法人買賣超股數",
)
MARGIN_FIELDS = (
    "代號",
    "名稱",
    "買進",
    "賣出",
    "現金償還",
    "前日餘額",
    "今日餘額",
    "次一營業日限額",
    "買進",
    "賣出",
    "現券償還",
    "前日餘額",
    "今日餘額",
    "次一營業日限額",
    "資券互抵",
    "註記",
)
SYMBOL = re.compile(r"[0-9]{4}(?:[0-9]{1,2})?(?:[A-Z][0-9]?)?")
BRANCH_FIELDS = ("日期", "代號", "分點", "買進股數", "賣出股數")
MAX_BYTES = 2_000_000
TDCC = "https://openapi.tdcc.com.tw/v1/opendata/1-5"


PCT_TOL = 0.011
"""集保占比欄為百分比取到小數第 2 位。四捨五入誤差最多 0.005；容差取 0.011
（一個最小單位再加浮點餘裕），與原本 1 至 15 級的核對一致。"""


def _tdcc_day(r):
    raw = r.get("資料日期") or r.get("\ufeff資料日期") or ""
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{8}", raw.strip()):
        raise ValueError("集保日期異常")
    try:
        return datetime.strptime(raw.strip(), "%Y%m%d").date()
    except ValueError as e:
        raise ValueError("集保日期異常") from e


def _pct(x):
    """百分比只收十進位數字，拒絕布林、NaN、inf 與科學記號。"""
    if isinstance(x, bool) or not isinstance(x, (str, int, float)):
        raise ValueError("持股比例異常")
    text = str(x).strip()
    if not re.fullmatch(r"[+-]?[0-9]{1,3}(?:\.[0-9]{1,6})?", text):
        raise ValueError("持股比例異常")
    return float(text)


def holder_snapshot(rows, code, *, tdcc_open_data=False):
    """Validate one period. Raw TDCC 1-5 uses a deduction, legacy inputs a signed delta.

    Select the convention at the source. Never try the other sign on failure.
    Groups 16/17 are never chart bars.
    """
    levels = {}
    dates = set()
    for r in rows:
        if not isinstance(r, dict) or str(r.get("證券代號", "")).strip() != code:
            continue
        d = _tdcc_day(r)
        if d > taipei_today():
            raise ValueError("集保日期異常")
        dates.add(d)
        try:
            level = integer(r["持股分級"])
            pct = _pct(r["占集保庫存數比例%"])
            people = integer(r["人數"], True)
            shares = integer(r["股數"], level != 16)
        except (KeyError, TypeError) as e:
            raise ValueError("集保欄位缺漏") from e
        if not 1 <= level <= 17 or level in levels:
            raise ValueError("集保分級異常")
        if level == 16 and tdcc_open_data and (shares < 0 or not 0 <= pct <= 100):
            raise ValueError("集保調整列異常")
        if not math.isfinite(pct) or (level != 16 and not 0 <= pct <= 100):
            raise ValueError("持股比例異常")
        levels[level] = {
            "持股分級": level,
            "人數": people,
            "股數": shares,
            "占比%": pct,
        }
    if len(dates) != 1 or len(levels) != 17:
        raise ValueError("集保資料缺漏或跨期")
    total = levels[17]
    detail = sum(levels[k]["股數"] for k in range(1, 16))
    change = levels[16]["股數"] * (-1 if tdcc_open_data else 1)
    if total["股數"] <= 0 or detail + change != total["股數"]:
        raise ValueError("集保股數未對平")
    # C2：合計列與第 16 級調整列也要和股數一致。合計股數為正，占比應為 100%。
    for k in range(1, 18):
        if abs(100 * levels[k]["股數"] / total["股數"] - levels[k]["占比%"]) > PCT_TOL:
            raise ValueError("股數與持股比例不符")
    return dates.pop(), [levels[n] for n in range(1, 16)], total


def taipei_today():
    return datetime.now(TW).date()


def integer(x, nonnegative=False):
    text = str(x).strip()
    if not re.fullmatch(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", text):
        raise ValueError("股數應為整數")
    n = int(text.replace(",", ""))
    if abs(n) > 10**12 or (nonnegative and n < 0):
        raise ValueError("數量超出範圍")
    return n


def valid_date(payload, day):
    if (
        not isinstance(payload, dict)
        or payload.get("stat") != "OK"
        or payload.get("date") != day.strftime("%Y%m%d")
        or day > taipei_today()
    ):
        raise ValueError("報表未發布、日期不符或資料格式已變更")


def safe_name(value):
    if not isinstance(value, str):
        raise ValueError("名稱格式不符")
    t = value.strip()
    if (
        not t
        or len(t) > 64
        or t[0] in "=+-@"
        # C0/C1 控制字元、格式字元（零寬、雙向覆寫）及行／段分隔符會讓 CSV 與畫面顯示失真
        or any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") for ch in t)
    ):
        raise ValueError("名稱格式不符")
    return t


def _row_code(row, at):
    """回傳可辨識的證券代號；不是列、沒有代號欄或格式不符時回傳 None。"""
    if not isinstance(row, list) or len(row) <= at or not isinstance(row[at], str):
        return None
    code = row[at].strip()
    return code if SYMBOL.fullmatch(code) else None


def parse_twse(payload, day, kind="T86"):
    """Keep original units. Refuse ambiguous schema and conflicting codes."""
    valid_date(payload, day)
    if kind == "T86":
        fields = payload.get("fields") or []
        required = ("證券代號", "證券名稱", *FIELDS)
        if not isinstance(fields, list) or any(
            fields.count(key) != 1 for key in required
        ):
            raise ValueError("無法確認 T86 欄名")
        positions = [fields.index(k) for k in required]
        rows = payload.get("data")
    elif kind == "MARGIN":
        raw_tables = payload.get("tables", [])
        if not isinstance(raw_tables, list):
            raise ValueError("無法確認資券表欄名")
        tables = [
            r
            for r in raw_tables
            if isinstance(r, dict) and r.get("fields") == list(MARGIN_FIELDS)
        ]
        if len(tables) != 1:
            raise ValueError("無法確認資券表欄名")
        rows = tables[0].get("data")
        positions = [0, 1, 5, 6, 11, 12, 14]
    else:
        raise ValueError("未知報表")
    if not isinstance(rows, list) or not rows:
        raise ValueError("查無報表")
    # C1：先以代號欄（不論列長）統計出現次數。可辨識的代號只要出現兩次以上，
    # 整個代號隔離，與列順序、其他欄位是否完整無關。讀不到代號的殘列不猜測。
    code_at = positions[0]
    counts = defaultdict(int)
    for row in rows:
        code = _row_code(row, code_at)
        if code is not None:
            counts[code] += 1
    result = {}
    for row in rows:
        code = _row_code(row, code_at)
        if code is None or counts[code] != 1 or len(row) <= max(positions):
            continue
        _, name, *values = (row[i] for i in positions)
        try:
            name = safe_name(name)
            numbers = [integer(x, kind == "MARGIN") for x in values]
            if kind == "T86":
                if sum(numbers[:3]) != numbers[-1]:
                    continue
                rec = dict(zip(SIDES, numbers))
            else:
                before_f, f, before_s, s, offset = numbers
                rec = {
                    "融資餘額": f,
                    "融資增減": f - before_f,
                    "融券餘額": s,
                    "融券增減": s - before_s,
                    "券資比%": round(100 * s / f, 3) if f else None,
                    "資券互抵": offset,
                }
            result[code] = {"代號": code, "名稱": name, **rec}
        except (ValueError, TypeError):
            continue
    if not result:
        raise ValueError("沒有可核對的有效資料列")
    return result


def fetch(day, kind):
    endpoint, group = {"T86": (T86, "ALLBUT0999"), "MARGIN": (MARGIN, "ALL")}[kind]
    if day > taipei_today():
        raise ValueError("尚未到達查詢日")
    r = requests.get(
        endpoint,
        params={
            "date": day.strftime("%Y%m%d"),
            "selectType": group,
            "response": "json",
        },
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=(2.5, 5),
        allow_redirects=False,
    )
    if r.status_code != 200:
        raise ValueError("報表來源未回應")
    return parse_twse(r.json(), day, kind)


def market_days(end, n):
    from stock_analysis_v117 import TW_CALENDAR_YEARS, _is_tw_trading_day

    if not 1 <= n <= 20:
        raise ValueError("查詢區間無效")
    days = []
    while len(days) < n:
        if end.year not in TW_CALENDAR_YEARS:
            raise ValueError("交易日曆未涵蓋這段期間")
        if _is_tw_trading_day(end):
            days.append(end)
        end -= timedelta(days=1)
    return days


def ranked(records, field, side="全部", scope=None, limit=20):
    allowed = set(scope) if scope is not None else None
    rows = [
        r
        for code, r in records.items()
        if (allowed is None or code in allowed) and r.get(field) is not None
    ]
    if side == "正值":
        rows = [r for r in rows if r[field] > 0]
    if side == "負值":
        rows = [r for r in rows if r[field] < 0]
    return sorted(
        rows, key=lambda r: ((1 if side == "負值" else -1) * r[field], r["代號"])
    )[:limit]


def institution_series(series, code):
    """Dates supplied in descending order, gaps break runs and invalidate totals."""
    rows = []
    for d, records in sorted(series.items(), reverse=True):
        rec = records.get(code, {})
        rows.append({"日期": d.isoformat(), **{k: rec.get(k) for k in SIDES}})
    aggregates = []
    for field in SIDES:
        items = [r[field] for r in rows]
        streak = 0
        for v in items:
            if not v or (streak and v * streak < 0):
                break
            streak += 1 if v > 0 else -1
        aggregates.append(
            {
                "類別": field,
                "合計股數": sum(items) if items and None not in items else None,
                "連續同向筆數": streak if items and items[0] is not None else None,
            }
        )
    return rows, aggregates


def price_frame(history):
    """Use only real bars. The mobile source encodes dates as yy/mm/dd."""
    keys = ["date", "open", "high", "low", "close", "volume_lots"]
    if (
        not isinstance(history, pd.DataFrame)
        or not set(keys) <= set(history)
        or any(list(history.columns).count(k) != 1 for k in keys)
        or history.empty
    ):
        raise ValueError("無可用日 K")
    df = history[keys].copy()
    df["date"] = pd.to_datetime(df["date"], format="%y/%m/%d", errors="coerce")
    dates = df.date
    if (
        dates.isna().any()
        or not dates.is_monotonic_increasing
        or dates.duplicated().any()
        or dates.iloc[-1].date() > taipei_today()
    ):
        raise ValueError("日 K 日期無效、倒序、重複或來自未來")
    for k in keys[1:]:
        if df[k].map(lambda x: isinstance(x, bool)).any():
            raise ValueError("價量格式不符")
        df[k] = pd.to_numeric(df[k], errors="coerce")
        if df[k].isna().any() or not df[k].map(math.isfinite).all():
            raise ValueError("價量缺漏")
    if (
        (df.low <= 0)
        | (df.low > df[["open", "close"]].min(axis=1))
        | (df.high < df[["open", "close"]].max(axis=1))
        | (df.volume_lots < 0)
    ).any():
        raise ValueError("日 K 高低價或成交量不符")
    return df.reset_index(drop=True)


def rolloff(df, periods):
    result = []
    for n in periods:
        if type(n) is not int or not 2 <= n <= 120:
            raise ValueError("均線週期超出範圍")
        if len(df) < n:
            continue
        segment = df.tail(n)
        first = segment.iloc[0]
        result.append(
            {
                "週期": n,
                "均價": round(float(segment.close.mean()), 3),
                "下期扣抵日": first.date.date().isoformat(),
                "扣抵價": float(first.close),
                "收盤與扣抵價差": round(float(segment.close.iloc[-1]) - float(first.close), 3),
            }
        )
    return result


def load_branches(raw, code):
    """Only the selected security, one row per date/branch/optional price."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("CSV 大小不得超過 2 MB")
    try:
        reader = csv.reader(
            io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True
        )
        header = tuple(next(reader, []))
        if header not in (BRANCH_FIELDS, (*BRANCH_FIELDS, "成交價")):
            raise ValueError("欄位或順序不符，請依範本匯出 UTF-8 CSV")
        output = []
        seen = set()
        for i, row in enumerate(reader, 2):
            if not row:
                continue
            if i > 20001:
                raise ValueError("資料超過 20,000 列")
            try:
                if len(row) != len(header):
                    raise ValueError()
                d, c, name, buy, sell, *price = row
                if (
                    not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)
                    or date.fromisoformat(d) > taipei_today()
                ):
                    raise ValueError()
                if c != code or not SYMBOL.fullmatch(c):
                    raise ValueError()
                name = safe_name(name)
                buy, sell = integer(buy, True), integer(sell, True)
                if not buy + sell:
                    raise ValueError()
                p = None
                if price:
                    if not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,4})?", price[0]):
                        raise ValueError()
                    p = Decimal(price[0])
                    if p <= 0:
                        raise ValueError()
                key = (d, name, p)
                if key in seen:
                    raise ValueError()
                seen.add(key)
                output.append((d, name, buy, sell, p))
            except (ValueError, InvalidOperation) as e:
                raise ValueError(
                    f"第 {i} 列有日期、代號、分點、數量、價格或重複問題"
                ) from e
    except (UnicodeError, csv.Error) as e:
        raise ValueError("CSV 無法解讀，請使用 UTF-8") from e
    if not output:
        raise ValueError("CSV 沒有成交紀錄")
    return output


def branch_report(rows, days, top):
    if type(days) is not int or type(top) is not int or days not in (1, 5, 20) or top not in (5, 10, 15):
        raise ValueError("區間或家數不符")
    active = sorted({x[0] for x in rows}, reverse=True)[:days]
    if len(active) != days:
        raise ValueError(f"只有 {len(active)} 個資料日，未滿 {days} 日")
    branches = defaultdict(lambda: [0, 0, Decimal(0), Decimal(0)])
    prices = defaultdict(lambda: [0, 0])
    turnover = defaultdict(lambda: [0, 0])
    for d, name, b, s, p in rows:
        if d not in active:
            continue
        v = branches[name]
        v[0] += b
        v[1] += s
        t = turnover[d, p]
        t[0] += b
        t[1] += s
        if p is not None:
            v[2] += p * b
            v[3] += p * s
            prices[p][0] += b
            prices[p][1] += s
    report = []
    for name, (b, s, bp, sp) in branches.items():
        entry = {"分點": name, "買進股數": b, "賣出股數": s, "淨買股數": b - s}
        if prices:
            entry.update(
                {
                    "買均價": float(round(bp / b, 4)) if b else None,
                    "賣均價": float(round(sp / s, 4)) if s else None,
                }
            )
        report.append(entry)
    report.sort(key=lambda r: (-r["淨買股數"], r["分點"]))
    total = sum(b for b, s in turnover.values())
    balanced = total > 0 and all(b == s for b, s in turnover.values())
    share = sum(max(0, r["淨買股數"]) for r in report[:top])
    distribution = (
        [
            {"成交價": float(p), "成交股數": b, "占比%": round(b * 100 / total, 3)}
            for p, (b, s) in sorted(prices.items(), reverse=True)
        ]
        if balanced
        else []
    )
    return {
        "days": active,
        "rows": report,
        "buyers": sum(r["淨買股數"] > 0 for r in report),
        "sellers": sum(r["淨買股數"] < 0 for r in report),
        "balanced": balanced,
        "distribution": distribution,
        "ratio": round(share * 100 / total, 3) if balanced else None,
    }
