"""Read-only company, news and portfolio panels. Dates stay attached to their source."""
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import escape
import math
import re
from urllib.parse import urlsplit

import requests
import streamlit as st
from stock_analysis_v117 import TAIPEI_TZ

BASE = "https://openapi.twse.com.tw/v1/"
DATASETS = {
    "closing": ("exchangeReport/STOCK_DAY_ALL", "Code"),
    "revenue": ("opendata/t187ap05_L", "公司代號"),
    "valuation": ("exchangeReport/BWIBBU_ALL", "Code"),
    "company": ("opendata/t187ap03_L", "公司代號"),
}
MOPS = "https://mops.twse.com.tw/mops/"


def number(raw):
    try:
        value = float(str(raw).replace(",", "").strip().rstrip("%"))
        return value if math.isfinite(value) else None
    except (ValueError, TypeError, OverflowError):
        return None


def dated(raw, month=False):
    value = str(raw or "").strip()
    if not re.fullmatch(r"[0-9]{5,6}" if month else r"[0-9]{7,8}", value):
        return ""
    if len(value) % 2:
        value = str(1911 + int(value[:3])) + value[3:]
    try:
        return datetime.strptime(value, "%Y%m" if month else "%Y%m%d").strftime(
            "%Y/%m" if month else "%Y/%m/%d")
    except ValueError:
        return ""


@st.cache_data(ttl=900, show_spinner=False, max_entries=4)
def _dataset(kind):
    endpoint, field = DATASETS[kind]
    response = requests.get(BASE + endpoint, timeout=(2.5, 5))
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("Report format")
    return {str(row[field]).strip(): row for row in rows if isinstance(row, dict) and field in row}


def verified_bar(code, day, original):
    """Reconcile a missing listed close using one entire daily report bar."""
    try:
        row = _dataset("closing").get(code, {})
    except (requests.RequestException, ValueError):
        return None
    if str(row.get("Code")) != code or dated(row.get("Date")) != day.strftime("%Y/%m/%d"):
        return None
    bar = {k: number(row.get(field)) for k, field in
           (("Open", "OpeningPrice"), ("High", "HighestPrice"), ("Low", "LowestPrice"),
            ("Close", "ClosingPrice"), ("Volume", "TradeVolume"))}
    if any(x is None or x <= 0 for x in bar.values()):
        return None
    if not bar["Low"] <= min(bar["Open"], bar["Close"]) <= max(bar["Open"], bar["Close"]) <= bar["High"]:
        return None
    for field in ("Open", "High", "Low"):
        n = number(original.get(field))
        if n is None or not math.isclose(n, bar[field], rel_tol=1e-6, abs_tol=0.0001):
            return None
    return bar


def summarize(revenue, valuation, company):
    month = dated(revenue.get("資料年月"), True)
    day = dated(valuation.get("Date"))
    published = dated(company.get("出表日期"))
    series = []
    if month:
        for label, key in (("去年同月", "去年當月營收"), ("上月", "上月營收"), ("本月", "當月營收")):
            n = number(revenue.get("營業收入-" + key))
            series.append((label, None if n is None else n / 100000))
    def growth(i):
        if series and series[i][1] and series[i][1] > 0 and series[-1][1] is not None:
            return (series[-1][1] / series[i][1] - 1) * 100
        return None
    return dict(month=month, series=series, yoy=growth(0), mom=growth(1), day=day,
                multiples=[number(valuation.get(k)) if day else None
                           for k in ("PEratio", "PBratio", "DividendYield")],
                published=published, listed=dated(company.get("上市日期")) if published else "",
                capital=number(company.get("實收資本額")) if published else None)


def _paint(value, unit="", digits=2, signed=True):
    if value is None:
        return '<b class="rd-dim">待核對</b>'
    style = ("rd-up" if value > 0 else "rd-down" if value < 0 else "") if signed else ""
    spec = ("+" if signed else "") + f",.{digits}f"
    return f'<b class="{style}">{format(value, spec)}{unit}</b>'


def _panel(body):
    st.markdown('<section class="rd-panel">' + body + '</section>', unsafe_allow_html=True)


def _external(label, href):
    return f'<a target="_blank" rel="noopener noreferrer" href="{escape(href)}">{escape(label)} ↗</a>'


def financial(code, symbol):
    st.subheader(f"{code}　營收與估值")
    if symbol != code + ".TW" or not re.fullmatch(r"[0-9]{4,6}[A-Z]?", code):
        st.info("這裡提供上市公司資料。上櫃公司請到公開資訊觀測站查詢。")
        st.link_button("公開資訊觀測站", MOPS)
        return
    data = {}
    with st.spinner("讀取上市公司公告…"):
        for kind in ("revenue", "valuation", "company"):
            try:
                data[kind] = _dataset(kind).get(code, {})
            except (requests.RequestException, ValueError, OSError):
                data[kind] = {}
    a = summarize(**data)
    if a["month"]:
        scale = max([abs(n) for _, n in a["series"] if n is not None] + [0.01])
        bars = "".join(
            f'<div class="rd-bar"><span>{label}</span><div><i style="width:{abs(n)/scale*100 if n is not None else 0:.3f}%"></i></div>'
            f'{_paint(n, signed=False)}</div>' for label, n in a["series"])
        name = escape(str(data["revenue"].get("公司名稱", "")))
        _panel(f'<header>{name}　月營收 <small>{a["month"]} · 億元</small></header>'
               f'<div class="rd-pair"><div>比去年同月 {_paint(a["yoy"], "%")}</div>'
               f'<div>比上個月 {_paint(a["mom"], "%")}</div></div>{bars}'
               '<footer>年增率適合比較相同季節，月增率看最近變化。長條表示金額大小，營收還沒扣掉成本。</footer>')
    else:
        st.info("目前沒有可核對的月營收或資料月份。")
    if a["day"]:
        terms = zip(("本益比", "股價淨值比", "殖利率"), a["multiples"], ("倍", "倍", "%"),
                    ("股價相對每股盈餘", "股價相對每股淨值", "股利相對股價"))
        _panel(f'<header>估值速讀 <small>{a["day"]} · 盤後</small></header>' + "".join(
            f'<div class="rd-row"><div>{term}<small>{desc}</small></div>{_paint(v,unit,signed=False)}</div>'
            for term, v, unit, desc in terms))
    else:
        st.info("這檔股票沒有可核對的盤後估值。")
    if a["published"]:
        company = escape(str(data["company"].get("公司名稱", code)))
        capital = a["capital"] / 1e8 if a["capital"] is not None else None
        _panel(f'<header>{company}</header><div class="rd-row">上市日期 <b>{a["listed"] or "待核對"}</b></div>'
               f'<div class="rd-row">實收資本額 {_paint(capital, " 億元", signed=False)}</div>'
               f'<footer>公司資料出表日　{a["published"]}</footer>')
    st.caption("來源為證交所上市公司公開報表，每 15 分鐘重新查詢，請以各欄資料日期為準。")
    st.link_button("到公開資訊觀測站查財報與重大訊息", MOPS)


def headlines(items):
    result = []
    seen = set()
    for row in items or []:
        if not isinstance(row, dict):
            continue
        url = str(row.get("link") or "").strip()
        title = str(row.get("title") or "").strip()
        try:
            parts = urlsplit(url)
            if (not title or parts.scheme != "https" or not parts.hostname or parts.username
                    or any(c.isspace() or c in "\\<>" for c in url) or url in seen):
                continue
        except ValueError:
            continue
        result.append('<article><small>' + escape(str(row.get("time") or "時間待核對"))
                      + '　·　' + escape(str(row.get("publisher") or parts.hostname)) + '</small>'
                      + _external(title, url) + '</article>')
        seen.add(url)
    return "".join(result)


def local_articles(items):
    articles = []
    for row in items or []:
        if not isinstance(row, dict):
            continue
        try:
            stamp = parsedate_to_datetime(row.get("published_rfc") or "")
            if not stamp.tzinfo:
                continue
            local = stamp.astimezone(TAIPEI_TZ)
        except (TypeError, ValueError, OverflowError, IndexError):
            continue
        publisher = str(row.get("source") or "Google 新聞")
        title = str(row.get("title") or "").removesuffix(" - " + publisher)
        articles.append(dict(title=title, publisher=publisher, link=row.get("link"),
                             time=local.strftime("%m/%d %H:%M"), stamp=local))
    return sorted(articles, key=lambda r: r["stamp"], reverse=True)


def news(symbol, fetch, local_fetch=None, name=""):
    st.subheader(f"{symbol}　新聞動態")
    mode = st.radio("新聞來源", ["中文報導", "國際報導"], horizontal=True, key="rd_news_lang")
    code = symbol.split(".")[0]
    local = mode == "中文報導"
    with st.spinner("讀取相關報導…"):
        if local:
            query = f"{name} {code}" if name and name != code else f"台股 {code}"
            body = headlines(local_articles(local_fetch(query + " when:7d", max_items=10) if local_fetch else []))
        else:
            body = headlines(fetch(symbol) if fetch else [])
    if body:
        source = "Google 新聞 · 近 7 日搜尋" if local else "Yahoo Finance"
        _panel(f'<header>相關報導 <small>{source}</small></header>' + body)
        st.caption("時間以台北時間顯示，報導可能同時提及不同公司。點標題可查原文。")
    else:
        st.info("暫無可連回原文的報導，可直接查閱公司公告。")
    st.link_button("公開資訊觀測站 · 重大訊息", MOPS)


def returns(frame):
    horizons = (5, 20, 60, 120)
    if frame is None or not {"date", "close"} <= set(frame) or not len(frame):
        return "", [None] * len(horizons)
    days = frame.drop_duplicates("date", keep="last").sort_values("date")
    closes = [number(n) for n in days.close]
    last = closes[-1]
    values = [100 * (last / closes[-1-n] - 1) if len(closes) > n and last and last > 0
              and closes[-1-n] and closes[-1-n] > 0 else None for n in horizons]
    return str(days.date.iloc[-1])[:10], values


def compare(holdings, focus, symbol_for, history, t86, excluded):
    flows = focus == "持股法人"
    report, date = t86() if flows else ({}, "")
    headers = ("外陸資", "投信", "自營商", "合計") if flows else ("5 日", "20 日", "60 日", "120 日")
    keys = ("foreign_lots", "trust_lots", "dealer_lots", "total_lots")
    note = (f"證交所上市法人 · {date or '日期待核對'} · 張。正值為買超，負值為賣超。" if flows else
            "各檔最近日 K 與前 5、20、60、120 個交易日的收盤價比較。未加計股息，與帳戶報酬不同。")
    st.caption(note)
    rows = []
    for h in holdings:
        code = h["code"]
        symbol = symbol_for(code)
        if flows:
            record = report.get(code, {}) if date and symbol.endswith(".TW") and code not in excluded else {}
            values = [number(record.get(k)) for k in keys]
            stamp = ""
        else:
            pack = history(symbol) if code not in excluded else {}
            stamp, values = returns(pack.get("df"))
        cells = "".join(f'<div><small>{label}</small>{_paint(v, "" if flows else "%", 3 if flows else 2)}</div>'
                        for label, v in zip(headers, values))
        rows.append(f'<header>{escape(str(h.get("name") or ""))} {escape(code)}<small>{escape(stamp)}</small></header>'
                    f'<div class="rd-compare">{cells}</div>')
    _panel("".join(rows))

