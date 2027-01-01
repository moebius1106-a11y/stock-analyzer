"""R15.0：籌碼與財報每日更新。由 GitHub Actions 執行：python -m desk_ui.chips_job --out out

每日籌碼與估值：證交所、櫃買中心官方日報（一次一個市場，逐日補齊）；集保：官方開放資料；
月營收、季報、股利：FinMind 免費公開 API（不用金鑰，超過額度就停，下次再補）。
只整理監控清單內的股票；沒有券商、金鑰或委託功能。
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from desk_ui import chips, chips_plus, policy
from desk_ui.classic_job import SKIP, _num

REFRESH_REVISION = "11120-r181"
TAIPEI = timezone(timedelta(hours=8))
KEEP_DAYS, PE_MONTHS, KEEP_WEEKS = 120, 36, 104
FUND_CALLS = 270                  # FinMind 免費額度每小時 300 次，留餘裕
UA = {"User-Agent": "Mozilla/5.0"}
TW, TP = "https://www.twse.com.tw/rwd/zh/", "https://www.tpex.org.tw/www/zh-tw/"
# (網址, 代號欄位置, [(欄位代碼, 位置, 必須相符的欄名, 除數)])。欄名對不上就整份不用，避免官方改版時讀錯欄。
REPORTS = {
    ("TW", "inst"): (TW + "fund/T86?date={d}&selectType=ALLBUT0999&response=json", 0,
                     [("f", 4, "外陸資買賣超股數(不含外資自營商)", 1000), ("t", 10, "投信買賣超股數", 1000), ("s", 11, "自營商買賣超股數", 1000), ("sum", 18, "三大法人買賣超股數", 1000)]),
    ("TW", "ratio"): (TW + "fund/MI_QFIIS?date={d}&selectType=ALLBUT0999&response=json", 0, [("fr", 7, "全體外資及陸資持股比率", 1), ("sh", 3, "發行股數", 1)]),
    ("TW", "margin"): (TW + "marginTrading/MI_MARGN?date={d}&selectType=ALL&response=json", 0, [("mg", 6, "今日餘額", 1), ("ms", 12, "今日餘額", 1)]),
    ("TW", "day"): (TW + "dayTrading/TWTB4U?date={d}&selectType=All&response=json", 0, [("dt", 3, "當日沖銷交易成交股數", 1000)]),
    ("TW", "lend"): (TW + "marginTrading/TWT93U?date={d}&response=json", 0, [("sl", 12, "當日餘額", 1000)]),
    ("TW", "pe"): (TW + "afterTrading/BWIBBU_d?date={d}&selectType=ALL&response=json", 0, [("pe", None, "本益比", 1), ("pb", None, "股價淨值比", 1), ("dy", None, "殖利率(%)", 1)]),
    ("TP", "inst"): (TP + "insti/dailyTrade?type=Daily&sect=EW&date={s}&response=json", 0,
                     [("f", 4, "買賣超股數", 1000), ("t", 13, "買賣超股數", 1000), ("s", 22, "買賣超股數", 1000), ("sum", 23, "三大法人買賣超股數合計", 1000)]),
    ("TP", "ratio"): (TP + "insti/qfii?date={s}&response=json", 1, [("fr", 7, "僑外資及陸資持股比率(E=C/A)", 1), ("sh", 3, "發行股數(A)", 1)]),
    ("TP", "margin"): (TP + "margin/balance?date={s}&response=json", 0, [("mg", 6, "資餘額", 1), ("ms", 14, "券餘額", 1)]),
    ("TP", "day"): (TP + "intraday/stat?type=Daily&date={s}&response=json", 0, [("dt", 3, "當日沖銷交易成交股數", 1000)]),
    ("TP", "lend"): (TP + "margin/sbl?date={s}&response=json", 0, [("sl", 12, "當日餘額", 1000)]),
    ("TP", "pe"): (TP + "afterTrading/peQryDate?date={s}&response=json", 0, [("pe", None, "本益比", 1), ("pb", None, "股價淨值比", 1), ("dy", None, "殖利率(%)", 1)]),
}
DEPTH = {"TW": KEEP_DAYS, "TP": 10}          # 櫃買中心對自動主機回應很慢：只抓最近 10 日，更早的由 backfill 一次補齊
DAILY_KINDS = ("inst", "ratio", "margin", "day", "lend")


def universe() -> list[tuple]:
    return [(c, sym, name, group, kind == "ETF" or c.startswith("00")) for c, sym, name, group, kind in policy.WATCHLIST
            if c not in policy.EMERGING and c not in SKIP and len(c) <= 6]


TOTAL = 40                        # 單次請求總秒數上限：官方網站有時會慢慢傳，一般逾時設定擋不住


def _get(url):
    import requests
    stop = time.monotonic() + TOTAL
    with requests.get(url, headers=UA, timeout=(6, 15), stream=True) as r:
        r.raise_for_status()
        out = bytearray()
        for block in r.iter_content(65536):
            out += block
            if time.monotonic() > stop:
                raise ConnectionError("too slow")
    return json.loads(bytes(out))               # 由內容判斷編碼，含開頭帶 BOM 的檔案


def _value(raw, div):
    v = _num(str(raw).replace("%", ""))
    return None if v is None else round(v / div, 3) if div > 1 else v


def parse_report(market, kind, day: date, j) -> dict:
    """{代號: {欄位: 值}}；日期、欄名或合計不符就不用。"""
    _, at, spec = REPORTS[market, kind]
    if str(j.get("stat")).upper() != "OK" or str(j.get("date")) != f"{day:%Y%m%d}":
        raise ValueError("not published")
    for t in j.get("tables") or [j]:
        names = [str(n).replace(" ", "") for n in t.get("fields") or []]
        where = [names.index(n) if i is None and names.count(n) == 1 else i for _, i, n, _ in spec]
        if all(i is not None and i < len(names) and names[i] == n for i, (_, _, n, _) in zip(where, spec)):
            break
    else:
        raise ValueError("columns changed")
    out = {}
    for r in t.get("data") or []:
        if len(r) != len(names):
            continue
        code = str(r[at]).strip()
        x = {k: _value(r[i], div) for i, (k, _, _, div) in zip(where, spec)}
        if kind == "inst":
            total = x.pop("sum")
            if None in (*x.values(), total) or abs(sum(x.values()) - total) > .01:
                continue
        out[code] = x
    if not out:
        raise ValueError("empty")
    return out


def new_stock(code, name) -> dict:
    return dict(schema=1, code=code, name=name, d=dict(dates=[], **{k: [] for k in chips.DAILY}), pe=[], h=[], rev=[], fin=[], div=[], fund_at=None)


def put_day(st, day: str, values: dict) -> None:
    """把一天的數值放進對的位置；同一天可分批補不同欄位。"""
    d = st["d"]
    values = dict(values)
    shares = values.pop("sh", None)
    if shares and day >= max(d["dates"], default=day):
        st["shares"] = int(shares)
    if day not in d["dates"]:
        i = sum(x < day for x in d["dates"])
        d["dates"].insert(i, day)
        for k in chips.DAILY:
            d[k].insert(i, None)
    i = d["dates"].index(day)
    for k, v in values.items():
        if v is not None:
            d[k][i] = v


def trading_days(end: date, n: int) -> list[date]:
    from stock_analysis_v117 import TW_CALENDAR_YEARS, _is_tw_trading_day
    out = []
    while len(out) < n and end.year in TW_CALENDAR_YEARS:
        if _is_tw_trading_day(end):
            out.append(end)
        end -= timedelta(days=1)
    return out


def month_ends(today: date, n: int) -> list[date]:
    out, first = [], today.replace(day=1)
    for _ in range(n):
        last = first - timedelta(days=1)
        out.append(last)
        first = last.replace(day=1)
    return out


def reopen_holes(market, stocks, codes, done) -> None:
    """標成抓過、但整個市場那天都是空的（同一天其他報表卻有資料）：代表當時連線失敗，重新開放補抓。"""
    first = {kind: REPORTS[market, kind][2][0][0] for kind in DAILY_KINDS}
    seen = {kind: {day for c in codes for day, v in zip(stocks[c]["d"]["dates"], stocks[c]["d"][col]) if v is not None} for kind, col in first.items()}
    traded = set().union(*seen.values())
    traded = set(sorted(traded)[-DEPTH[market]:])          # 只重抓這個市場會抓的範圍
    for kind in DAILY_KINDS:
        key = f"{market}:{kind}"
        done[key] = [d for d in done.get(key, []) if d in seen[kind] or d not in traded]
    if traded and any(stocks[c]["d"]["dates"] and not stocks[c].get("shares") for c in codes):      # 還沒有發行股數：重抓最近一天的持股比率表
        done[f"{market}:ratio"] = [d for d in done[f"{market}:ratio"] if d != max(traded)]


def fill_market(market, stocks: dict, codes: set, done: dict, today: date, deadline: float, get, pause: float) -> list[str]:
    """補一個市場缺的日報：先近 5 日，再估值，最後補舊的；到時限就停，下次接著補。回傳失敗說明。"""
    bad, lost = [], []                     # lost：連續連線失敗的次數，太多就先停手
    reopen_holes(market, stocks, codes, done)

    def one(kind, day):
        if time.time() > deadline or len(lost) >= 6:
            return None
        url = REPORTS[market, kind][0].format(d=f"{day:%Y%m%d}", s=f"{day:%Y/%m/%d}")
        for again in range(2):
            try:
                body = get(url)
                lost.clear()
                return parse_report(market, kind, day, body)
            except ValueError as e:                        # 官方有回應，但那天沒有資料
                bad.append(f"{market} {kind} {day:%m/%d} {str(e)[:40]}")
                return {}
            except Exception as e:                         # 連線問題：隔一下再試一次，仍失敗就留到下次
                bad.append(f"{market} {kind} {day:%m/%d} 連線失敗 {type(e).__name__}")
                lost.append(1)
                time.sleep(pause * 3)
            finally:
                time.sleep(pause)
        return False

    def daily(some) -> bool:
        for day in some:
            for kind in DAILY_KINDS:
                key = f"{market}:{kind}"
                if day.isoformat() in done.setdefault(key, []):
                    continue
                got = one(kind, day)
                if got is None:
                    return False
                if got:
                    for c in codes & set(got):
                        put_day(stocks[c], day.isoformat(), got[c])
                if got or (got == {} and day not in days[:5]):      # 近 5 日可能只是還沒公布，下次再看
                    done[key].append(day.isoformat())
        return True
    days = trading_days(today, min(KEEP_DAYS, DEPTH[market]))
    if not daily(days[:5]):
        return bad
    # 估值：最近一個交易日＋每月最後一個有資料的日子
    key = f"{market}:pe"
    months = done.setdefault(key, [])
    for day in days[:2]:
        got = one("pe", day)
        if got:
            _put_pe(stocks, codes, day, got)
            break
    for end in month_ends(today, PE_MONTHS):
        tag = f"{end:%Y-%m}"
        if tag in months:
            continue
        for back in range(10):
            day = end - timedelta(days=back)
            if day.weekday() > 4:
                continue
            got = one("pe", day)
            if got is None:
                return bad
            if got:
                _put_pe(stocks, codes, day, got)
                break
            if got is False:
                break
        if got is not False:
            months.append(tag)
    daily(days[5:])
    return bad


# ---------------------------------------------------------------- 處置股與注意股（官方公告）
ALERTS = {
    ("TW", "punish"): (TW + "announcement/punish?startDate={a:%Y%m%d}&endDate={b:%Y%m%d}&response=json", ("證券代號", "公布日期", "處置起迄時間", "處置內容")),
    ("TW", "notice"): (TW + "announcement/notice?startDate={a:%Y%m%d}&endDate={b:%Y%m%d}&response=json", ("證券代號", "日期", "注意交易資訊", "注意交易資訊")),
    ("TP", "punish"): (TP + "bulletin/disposal?startDate={a:%Y/%m/%d}&endDate={b:%Y/%m/%d}&response=json", ("證券代號", "公布日期", "處置起訖時間", "處置內容")),
    ("TP", "notice"): (TP + "bulletin/attention?startDate={a:%Y/%m/%d}&endDate={b:%Y/%m/%d}&response=json", ("證券代號", "公告日期", "注意交易資訊", "注意交易資訊")),
}


CLAUSE = {t: i for i, t in enumerate("一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四".split(), 1)}


def roc_days(text) -> list[str]:
    """民國日期（115/12/24 或 115.12.24）轉西元；可一次取出起訖兩天。"""
    import re
    return [date(int(y) + 1911, int(m), int(d)).isoformat() for y, m, d in re.findall(r"(\d{3})[/.](\d{1,2})[/.](\d{1,2})", str(text))]


def parse_alerts(kind, names, j, codes: set) -> dict:
    import re
    import unicodedata
    if str(j.get("stat")).upper() != "OK":
        raise ValueError("not published")
    t = (j.get("tables") or [j])[0]
    head = [str(f).strip() for f in t.get("fields") or []]
    at = [head.index(n) for n in names]            # 欄名變了就丟出錯誤，不猜
    out: dict = {}
    for r in t.get("data") or []:
        if len(r) <= max(at) or str(r[at[0]]).strip() not in codes:
            continue
        code, day, main, body = (str(r[i]).strip() for i in at)
        days = roc_days(day)
        if kind == "punish":
            span = roc_days(main)
            if len(span) != 2 or not days:
                continue
            m = re.search(r"約每(.{1,4}?)分鐘撮合一次", unicodedata.normalize("NFKC", body))
            num = {"二": "2", "五": "5", "十": "10", "二十": "20", "二十五": "25", "四十五": "45", "六十": "60"}
            every = num.get(m[1], m[1] if m[1].isdigit() else None) if m else None
            out.setdefault(code, []).append(dict(kind=kind, day=days[0], start=span[0], end=span[1], every=every))
        elif days:
            text = re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", main))
            law = {CLAUSE.get(m) for m in re.findall(r"第([一二三四五六七八九十]{1,3})款", text)}
            out.setdefault(code, []).append(dict(kind=kind, day=days[0], text=text[:160], first=1 in law, counts=bool(law & set(range(1, 9)))))
    return out


def fetch_alerts(codes: dict, today: date, get=_get, pause=2.2) -> tuple[dict | None, list[str]]:
    """任何一個來源失敗就整份標為待核對，避免把「沒抓到」誤當成「沒有處置」。"""
    out: dict = {}
    for (market, kind), (url, names) in ALERTS.items():
        try:
            got = parse_alerts(kind, names, get(url.format(a=today - timedelta(days=40 if kind == "punish" else 50), b=today)), codes[market])
        except Exception as e:
            return None, [f"處置注意 {market} {kind} {str(e)[:40]}"]
        for c, items in got.items():
            out.setdefault(c, []).extend(items)
        time.sleep(pause)
    sessions = [d.isoformat() for d in reversed(trading_days(today, 31))]
    sessions = [d for d in sessions if d <= max((a["day"] for v in out.values() for a in v), default="")][-30:]      # 最新一天還沒公告時不提前算
    for c, items in out.items():
        every = sorted((a for a in items if a["kind"] == "notice"), key=lambda a: a["day"])
        notice = every[-1:]
        used = max((a["day"] for a in items if a["kind"] == "punish"), default="")       # 已經用來處置過的次數不重複算
        if notice and sessions:
            notice = [dict(day=notice[0]["day"], kind="notice", text=notice[0]["text"], risk=chips.punish_risk([[a["day"], a["first"]] for a in every if a["counts"] and a["day"] > used], sessions))]
        out[c] = sorted((a for a in items if a["kind"] == "punish"), key=lambda a: a["end"])[-1:] + notice
    return out, []


def _put_pe(stocks, codes, day, got):
    for c in codes & set(got):
        x = got[c]
        rows = {r[0]: r for r in stocks[c]["pe"]}
        rows[day.isoformat()] = [day.isoformat(), x["pe"] or None, x["pb"] or None, x["dy"]]
        stocks[c]["pe"] = [rows[k] for k in sorted(rows)]


def trim_pe(rows, today: date) -> list:
    """每月留最後一筆，加上最新一筆；只留近 3 年。"""
    cut = (today - timedelta(days=PE_MONTHS * 31)).isoformat()
    last = {r[0][:7]: r for r in sorted(rows) if r[0] >= cut}
    return [last[k] for k in sorted(last)]


# ---------------------------------------------------------------- 月營收、季報、股利
FINMIND = "https://api.finmindtrade.com/api/v4/data?dataset={k}&data_id={c}&start_date={s}"


class QuotaError(RuntimeError):
    pass


def finmind(kind, code, start: date, get=_get) -> list[dict]:
    try:
        j = get(FINMIND.format(k=kind, c=code, s=start.isoformat()))
    except Exception as e:
        if any(str(k) in str(e) for k in (402, 429)):
            raise QuotaError("quota") from e
        raise
    if j.get("status") in (402, 429):
        raise QuotaError("quota")
    if j.get("msg") != "success":
        raise ValueError(str(j.get("msg"))[:60])
    return [r for r in j.get("data") or [] if str(r.get("stock_id")) == code]


def _day(v):
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        return None


def to_revenue(rows) -> list:
    return sorted([f'{int(r["revenue_year"])}-{int(r["revenue_month"]):02d}', round(r["revenue"] / 1e6, 2), _day(r.get("create_time"))]
                  for r in rows if r.get("revenue", 0) > 0)


def to_statements(income, balance) -> list:
    pick = dict(Revenue="rev", GrossProfit="gross", OperatingIncome="op", PreTaxIncome="pretax", TotalNonoperatingIncomeAndExpense="nonop",
                EquityAttributableToOwnersOfParent="net", EPS="eps")
    q: dict = {}
    for r in income:
        k = pick.get(r["type"])
        if k and r.get("value") is not None:
            q.setdefault(r["date"], {})[k] = float(r["value"]) if k == "eps" else round(r["value"] / 1e6, 2)
    for r in balance:
        k = {"EquityAttributableToOwnersOfParent": "equity", "Liabilities": "debt"}.get(r["type"])
        if k and r.get("value") is not None and r["date"] in q:
            q[r["date"]][k] = round(r["value"] / 1e6, 2)
    return [[f"{d[:4]}Q{(int(d[5:7]) + 2) // 3}", *(q[d].get(k) for k in chips.FIN[1:])] for d in sorted(q) if q[d].get("rev") is not None]


def to_dividends(rows) -> list:
    out = []
    for r in rows:
        cash = round((r.get("CashEarningsDistribution") or 0) + (r.get("CashStatutorySurplus") or 0), 4)
        stock = round((r.get("StockEarningsDistribution") or 0) + (r.get("StockStatutorySurplus") or 0), 4)
        if cash > 0 or stock > 0:
            out.append([str(r.get("year") or ""), cash, stock, _day(r.get("CashExDividendTradingDate")), _day(r.get("StockExDividendTradingDate")), _day(r.get("CashDividendPaymentDate"))])
    return sorted(out, key=lambda r: r[3] or r[4] or "9999")


def fundamentals(st, etf: bool, today: date, get=_get) -> int:
    """更新一檔；全部抓成功才寫入，避免只更新一半。回傳用掉的次數。"""
    div = to_dividends(finmind("TaiwanStockDividend", st["code"], date(today.year - 10, 1, 1), get))
    if etf:
        st.update(div=div, fund_at=today.isoformat())
        return 1
    rev = to_revenue(finmind("TaiwanStockMonthRevenue", st["code"], date(today.year - 5, 1, 1), get))
    start = date(today.year - 5, 1, 1)
    fin = to_statements(finmind("TaiwanStockFinancialStatements", st["code"], start, get), finmind("TaiwanStockBalanceSheet", st["code"], start, get))
    st.update(div=div, rev=rev, fin=fin, fund_at=today.isoformat())
    return 4


def wants_fund(st, etf, today: date) -> tuple:
    """(優先序, 要不要更新)：沒抓過最先；每月 1～15 日缺上月營收次之；其餘 7 天更新一次。"""
    if not st["fund_at"]:
        return 0, True
    last = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    if not etf and today.day <= 15 and st["fund_at"] < today.isoformat() and (not st["rev"] or st["rev"][-1][0] < last):
        return 1, True
    return 2, (today - date.fromisoformat(st["fund_at"])).days >= 7


def fill_fundamentals(stocks, meta, today: date, get=_get, pause=.35, used=0) -> list[str]:
    todo = sorted((p, st["fund_at"] or "", c) for c, st in stocks.items() for p, ok in [wants_fund(st, meta[c][4], today)] if ok)
    bad = []
    for _, _, c in todo:
        if used >= FUND_CALLS:
            break
        try:
            used += fundamentals(stocks[c], meta[c][4], today, get)
        except QuotaError:
            bad.append("FinMind 額度用完，下次接著補")
            break
        except Exception as e:
            used += 1
            bad.append(f"財報 {c} {str(e)[:40]}")
        time.sleep(pause)
    return bad


def fill_holders(stocks, get=_get) -> list[str]:
    """集保開放資料只提供最近一週；每週累積一筆。"""
    from chip_research import TDCC, holder_snapshot
    try:
        by: dict = {}
        for r in get(TDCC):
            c = str(r.get("證券代號", "")).strip()
            if c in stocks:
                by.setdefault(c, []).append(r)
    except Exception as e:
        return [f"集保 {str(e)[:40]}"]
    bad = []
    for c, rows in by.items():
        try:
            day, levels, _ = holder_snapshot(rows, c, tdcc_open_data=True)
            keep = {h[0]: h for h in stocks[c]["h"]}
            keep[day.isoformat()] = [day.isoformat(), [x["占比%"] for x in levels], [x["人數"] for x in levels]]
            stocks[c]["h"] = [keep[k] for k in sorted(keep)][-KEEP_WEEKS:]
        except ValueError as e:
            bad.append(f"集保 {c} {str(e)[:30]}")
    return bad


# ---------------------------------------------------------------- 清單外的股票：網頁上即時整理單一檔
def daily_history(code: str, start: date, get=_get) -> dict:
    """單一股票的每日籌碼（4 次請求）：{日期: {欄位: 值}}，單位與官方日報相同。"""
    days: dict = {}
    for r in finmind("TaiwanStockInstitutionalInvestorsBuySell", code, start, get):
        k = {"Foreign_Investor": "f", "Investment_Trust": "t", "Dealer_self": "s", "Dealer_Hedging": "s", "Dealer": "s"}.get(r["name"])
        if k:
            x = days.setdefault(r["date"], {})
            x[k] = round(x.get(k, 0) + (r["buy"] - r["sell"]) / 1000, 3)
    for kind, conv in (("TaiwanStockShareholding", lambda r: dict(fr=r["ForeignInvestmentSharesRatio"])),
                       ("TaiwanStockMarginPurchaseShortSale", lambda r: dict(mg=r["MarginPurchaseTodayBalance"], ms=r["ShortSaleTodayBalance"])),
                       ("TaiwanStockDayTrading", lambda r: dict(dt=round(r["Volume"] / 1000, 3)))):
        for r in finmind(kind, code, start, get):
            days.setdefault(r["date"], {}).update(conv(r))
    return days


def backfill(stocks, codes, today: date, get=_get, pause=.35) -> tuple[int, list[str]]:
    """上櫃股較早的籌碼一次補齊；之後只在官方日報沒抓到最近一天時補那幾天。只填空格，不覆蓋已有的官方日報。"""
    used, bad, oldest = 0, [], trading_days(today, KEEP_DAYS)[-1]
    newest = max((st["d"]["dates"][-1] for st in stocks.values() if st["d"]["dates"]), default="")
    for c in sorted(codes):
        st = stocks[c]
        have = {d for d, v in zip(st["d"]["dates"], st["d"]["f"]) if v is not None}
        if st.get("back") and (newest in have or st["back"] == today.isoformat()):
            continue
        since = today - timedelta(days=14) if st.get("back") else oldest
        try:
            got = daily_history(c, since, get)
        except QuotaError:
            return used, [*bad, "FinMind 額度用完，歷史籌碼下次接著補"]
        except Exception as e:
            used += 4
            bad.append(f"歷史籌碼 {c} {str(e)[:40]}")
            continue
        used += 4
        for day, values in got.items():
            d = st["d"]
            at = d["dates"].index(day) if day in d["dates"] else None
            put_day(st, day, {k: v for k, v in values.items() if at is None or d[k][at] is None})
        if got:
            st["back"] = today.isoformat()
        time.sleep(pause)
    return used, bad


def one_stock(code: str, name: str, today: date, get=_get) -> dict:
    st = new_stock(code, name)
    days = daily_history(code, today - timedelta(days=130), get)
    for d in sorted(days):
        put_day(st, d, days[d])
    if not st["d"]["dates"]:
        raise ValueError("no data")
    st["pe"] = trim_pe([[r["date"], r["PER"] or None, r["PBR"] or None, r["dividend_yield"]] for r in finmind("TaiwanStockPER", code, today - timedelta(days=PE_MONTHS * 31), get)], today)
    fundamentals(st, code.startswith("00"), today, get)
    return st


# ---------------------------------------------------------------- 清單比較
def fetch_prices(sym: str):
    """5 年日線。回傳（還原權息日線, 除息後填息天數）；分割已由來源調整，股利與價格同一基準。"""
    import yfinance as yf

    from desk_ui import classic
    for _ in range(3):
        try:
            raw = yf.Ticker(sym).history(period="5y", interval="1d", auto_adjust=False)
            k = raw["Adj Close"] / raw["Close"]
            adj = raw.assign(**{c: raw[c] * k for c in ("Open", "High", "Low", "Close")})
            df = classic.prepare(adj[["Open", "High", "Low", "Close", "Volume"]])
            if df is not None:
                return df, fill_days(raw)
        except Exception:
            continue
    return None, None


def fill_days(raw) -> list:
    """每次除息：[除息日, 現金股利, 第幾個交易日收盤漲回除息前一日收盤]；還沒漲回是 None。"""
    c = raw["Close"].dropna()
    c = c[c > 0]
    cash = raw["Dividends"].reindex(c.index).fillna(0) if "Dividends" in raw else c * 0
    out = []
    for i in range(1, len(c)):
        if cash.iloc[i] > 0:
            back = (c.iloc[i:] >= c.iloc[i - 1]).to_numpy()
            out.append([c.index[i].date().isoformat(), round(float(cash.iloc[i]), 4), int(back.argmax()) + 1 if back.any() else None])
    return out


def build_calendar(stocks, today: date) -> list:
    """近 7 天到未來 60 天的除息、除權與股利發放。"""
    a, b, out = (today - timedelta(days=7)).isoformat(), (today + timedelta(days=60)).isoformat(), []
    for c, st in stocks.items():
        for period, cash, stock, ex, ex2, pay in st["div"]:
            for day, kind, text in ((ex, "除息", f"每股現金 {cash:g} 元") if cash else (None,) * 3, (ex2, "除權", f"每股股票 {stock:g} 元") if stock else (None,) * 3,
                                    (pay, "發放現金", f"每股 {cash:g} 元") if cash else (None,) * 3):
                if day and a <= day <= b:
                    out.append([day, c, kind, text])
    return sorted(out)


def price_facts(frame) -> dict:
    """還原權息報酬與日線摘要（只取需要的部分，不發布逐日行情）。"""
    if frame is None or len(frame) < 30:
        return {}
    c = frame.Close
    r = {k: round(float(c.iloc[-1] / c.iloc[-1 - n] - 1) * 100, 2) if len(c) > n else None for k, n in (("r5", 5), ("r21", 21), ("r63", 63), ("r252", 252))}
    t = chips.traits([float(v) for v in c], [float(v) for v in frame.Volume])
    daily = c.pct_change().iloc[-252:].dropna()
    return dict(r, px_day=frame.index[-1].date().isoformat(), px=float(c.iloc[-1]), run=t["run"], high=t["high"] - t["low"], volx=t["volx"],
                vola=float(daily.std() * 252 ** .5 * 100) if len(daily) >= 120 else None)


def as_price(frame) -> dict | None:
    if frame is None:
        return None
    f = frame.iloc[-130:]
    return dict(volume={i.date().isoformat(): v / 1000 for i, v in zip(f.index, f.Volume)}, close=[float(v) for v in f.Close])


def build_index(stocks, meta, frames, today: date, now: datetime, bad, alerts=None) -> dict:
    rows = {}
    for c, st in stocks.items():
        _, _, name, group, etf = meta[c]
        if not st["d"]["dates"]:
            continue
        x = chips.facts(st, as_price(frames.get(c)), today)
        v, q = x["val"], x["q"] or {}
        rows[c] = dict(name=name, group=group, etf=etf, day=x["day"], f5=x["f5"], t5=x["t5"], f5v=x["f5_vol"], t5v=x["t5_vol"], fr=x["fr"], fr20=x["fr20"], mg20=x["mg20"], day5=x["day5"],
                       rev3=x["rev3"], yoy=(x["rev"] or {}).get("yoy"), roe=q.get("roe"), eps=q.get("ttm_eps"), pe=v.get("pe"), pe_rank=v.get("pe_rank"), pb=v.get("pb"), dy=v.get("dy"),
                       f_turn=x["f_turn"], div_years=x["div_years"], payout=x["payout"], fill=x["fill"].get("rate") if x["fill"].get("n", 0) >= 3 else None, turn60=x["turn60"],
                       **chips.extra_fields(st, x),
                       **price_facts(frames.get(c)))
    for c, r in rows.items():
        r["peer_pe"] = chips.peer_pe(rows, c, r["group"])
        st = stocks[c]             # 個股頁與持股體檢共用同一份屬性與體質
        price = as_price(frames.get(c))
        st["style"] = chips_plus.snapshot(st, price, chips.facts(st, price, today), r["etf"])
        r["style"] = {k: st["style"][k] for k in ("scores", "best", "best_score", "quality_badge")}
        for k, v in r.items():
            if isinstance(v, float):
                r[k] = round(v, 2)
    days = sorted(r["day"] for r in rows.values())
    return dict(schema=1, generated=now.isoformat(timespec="seconds"), data_date=days[-1] if days else None,
                coverage=dict(want=len(meta), have=len(rows), fund=sum(bool(s["fund_at"]) for s in stocks.values())), problems=bad[:40], alerts=alerts, calendar=build_calendar(stocks, today), rows=rows)


def read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def known_reports(done: dict, meta) -> dict:
    """抓過的日報清單。只有清單真的新增股票時才從頭走一遍；查無資料的股票（如可轉債）不算新增。"""
    before = done.pop("codes", None)
    if before is not None and set(meta) - set(before):
        done = {}
    return {**done, "codes": sorted(meta)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--minutes", type=float, default=14)
    a = p.parse_args(argv)
    out, now = Path(a.out), datetime.now(TAIPEI)
    today, began = now.date(), time.time()
    deadline = began + a.minutes * 60

    def step(name):
        print(f"{name}完成，累計 {(time.time() - began) / 60:.1f} 分", flush=True)
    meta = {w[0]: w for w in universe()}
    stocks = {}
    for c, w in meta.items():
        st = read(out / "stock" / f"{c}.json", None)
        stocks[c] = {**st, "name": w[2]} if st and chips.valid(st) else new_stock(c, w[2])
    done = known_reports(read(out / "done.json", {}), meta)
    codes = {m: {c for c, w in meta.items() if w[1].endswith(end)} for m, end in (("TW", ".TW"), ("TP", ".TWO"))}
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(fill_market, m, stocks, codes[m], done, today, deadline, _get, 2.2) for m in codes]
        bad = [x for j in jobs for x in j.result()]
    step("官方日報")
    alerts, miss = fetch_alerts(codes, today)
    bad += miss
    step("處置與注意股")
    used, miss = backfill(stocks, codes["TP"], today)
    step("歷史籌碼")
    bad += miss + fill_holders(stocks) + fill_fundamentals(stocks, meta, today, used=used)
    step("集保與財報")
    keep = {d.isoformat() for d in trading_days(today, KEEP_DAYS)}
    for st in stocks.values():
        d = st["d"]
        ok = [i for i, x in enumerate(d["dates"]) if x in keep]
        for k in ("dates", *chips.DAILY):
            d[k] = [d[k][i] for i in ok]
        st["pe"] = trim_pe(st["pe"], today)
    with ThreadPoolExecutor(4) as pool:
        got = dict(zip(meta, pool.map(lambda w: fetch_prices(w[1]), meta.values())))
    step("日線")
    frames = {c: f for c, (f, _) in got.items()}
    for c, (_, fill) in got.items():
        if fill is not None:
            stocks[c]["fill"] = fill
    index = build_index(stocks, meta, frames, today, now, bad, alerts)
    if len(index["rows"]) < len(meta) * .6:
        raise SystemExit(f"只有 {len(index['rows'])} 檔有資料，不發布：{bad[:6]}")
    for c, st in stocks.items():
        if not chips.valid(st):
            raise SystemExit(f"{c} 格式不符，不發布")
        write(out / "stock" / f"{c}.json", st)
    write(out / "done.json", {k: sorted(v)[-200:] for k, v in done.items()})
    write(out / "index.json", index)
    print(index["data_date"], index["coverage"], len(bad), bad[:12])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
