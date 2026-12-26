"""R12.5：美股即時交易時段（台灣時間）。純時間推算，不連網、不含報價。

依據：NYSE Arca Extended Hours FAQ 與 NYSE Holidays & Trading Hours（2026/12/23 查核）。
- 2026/12/06（日）21:00 ET 起，Nasdaq 與 NYSE Arca 每週五天、每天 23 小時；每日 20:00–21:00 ET 暫停。
- 夜盤屬於下一個交易日；隔天休市（假日、週末）的前一晚沒有夜盤，假日當晚 21:00 恢復。
- 提早收盤日：正規盤 13:00 ET 結束，盤後到 17:00 ET。
日曆只收錄 2026～2028；超出範圍一律標「待核對」，不猜日期。
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo

REFRESH_REVISION = "11120-r164"
ET = ZoneInfo("America/New_York")
TPE = timezone(timedelta(hours=8))
YEARS = (2026, 2027, 2028)
NIGHT_START = date(2026, 12, 7)       # 第一個有夜盤的交易日
HOLIDAYS = frozenset({
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07",
    "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06",
    "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23",
    "2028-12-25"})
EARLY = frozenset({"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"})
NAMES = {"night": "夜盤", "pre": "盤前", "regular": "正規盤", "post": "盤後"}
WEEK = "一二三四五六日"


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def segments(d: date) -> list[tuple[str, datetime, datetime]]:
    """交易日 d 的四個時段（美東時間）。非交易日回傳空清單。"""
    if not is_trading_day(d):
        return []
    at = lambda day, h, m=0: datetime.combine(day, time(h, m), ET)
    early = d.isoformat() in EARLY
    close, late = (13, 17) if early else (16, 20)
    out = [("pre", at(d, 4), at(d, 9, 30)), ("regular", at(d, 9, 30), at(d, close)), ("post", at(d, close), at(d, late))]
    if d >= NIGHT_START:
        out.insert(0, ("night", at(d - timedelta(days=1), 21), at(d, 4)))
    return out


def close_lag(day: str | None, now: datetime) -> int | None:
    """R13.0：某個收盤日比「最近一場已收盤的正規盤」慢幾個交易日；收盤後 20 分鐘才算定案。日曆未收錄或日期無效回 None。"""
    try:
        have = date.fromisoformat(str(day))
    except ValueError:
        return None
    d = now.astimezone(ET).date()
    if have.year not in YEARS or d.year not in YEARS or have > d:
        return None
    lag = 0
    while d > have:
        regular = next((b for k, _, b in segments(d) if k == "regular"), None)
        lag += regular is not None and now >= regular + timedelta(minutes=20)
        d -= timedelta(days=1)
    return lag


def close_note(day: str | None, now: datetime) -> tuple[str, bool]:
    """收盤日期的畫面文字，以及資料是否落後。"""
    if not day:
        return "", False
    lag = close_lag(day, now)
    text = f"{day[5:].replace('-', '/')} 收盤"
    return (f"{text}・資料慢 {lag} 個交易日", True) if lag else (text, False)


def vix_text(info, now: datetime) -> tuple[str, bool]:
    """R13.2：給 AI 與畫面用的 VIX 文字。沒有有效數值就寫★待核對，不代入任何預設值。"""
    info = info if isinstance(info, dict) and info.get("has_data") else {}
    try:
        price, pct = float(info["vix_price"]), float(info["vix_pct"])
    except (KeyError, TypeError, ValueError):
        return "★待核對（查無資料）", False
    if not (math.isfinite(price) and price > 0 and math.isfinite(pct) and 0 <= pct <= 100):
        return "★待核對（查無資料）", False
    day = close_note(info.get("date"), now)[0]
    return f"{price:.2f}（{day + '；' if day else ''}過去 252 日的 {pct:.1f}% 百分位）", True


def status(now: datetime) -> dict | None:
    """目前時段、下一次切換，以及最近的正規盤開收盤時間。日曆未收錄時回傳 None。"""
    et = now.astimezone(ET)
    if et.year not in YEARS or (et.date() + timedelta(days=12)).year not in YEARS:
        return None
    segs = [s for i in range(-1, 12) for s in segments(et.date() + timedelta(days=i))]
    # 以絕對時間比較：日光節約時間切換的週末也不會差一小時
    cur = next((s for s in segs if s[1].timestamp() <= now.timestamp() < s[2].timestamp()), None)
    later = [s for s in segs if s[1].timestamp() > now.timestamp()]
    regular = cur if cur and cur[0] == "regular" else next(s for s in later if s[0] == "regular")
    key = cur[0] if cur else "pause" if later[0][1].timestamp() - max(
        (s[2].timestamp() for s in segs if s[2].timestamp() <= now.timestamp()), default=0) <= 3600 else "closed"
    return {"key": key, "start": cur[1] if cur else None, "end": cur[2] if cur else later[0][1],
            "next": later[0][0], "regular": regular, "early": regular[1].date().isoformat() in EARLY,
            "day": regular[1].date()}


def left(target: datetime, now: datetime) -> str:
    m = max(0, int((target.timestamp() - now.timestamp() + 59) // 60))
    d, h, m = m // 1440, m % 1440 // 60, m % 60
    return "".join(x for x in (f"{d} 天 " if d else "", f"{h} 小時 " if h or d else "", f"{m} 分")).strip()


def tw(t: datetime, now: datetime | None = None) -> str:
    """台灣時間；不是今天就附日期。"""
    x = t.astimezone(TPE)
    same = now is not None and x.date() == now.astimezone(TPE).date()
    return f"{x:%H:%M}" if same else f"{x:%m/%d}（{WEEK[x.weekday()]}）{x:%H:%M}"


def bar_html(now: datetime, *, dark: bool = False) -> str:
    ink, sub, card, line = (("#F0F3F6", "#9AA5B4", "#151B23", "#252F3D") if dark
                            else ("#14171A", "#525A65", "#FFFFFF", "#E2E5E9"))
    live, calm, idle = ("#56B4C6", "#E8A849", "#8E99A8") if dark else ("#0F5C6E", "#A15C07", "#5F6975")
    box = (f'<section aria-label="美股交易狀態" style="background:{card};color:{ink};border:1px solid {line};border-radius:10px;'
           'padding:7px 14px;margin:0 0 8px;font-size:12.5px;line-height:1.55;box-shadow:0 1px 2px rgba(20,23,26,.03);'
           'font-variant-numeric:tabular-nums">')
    s = status(now)
    if s is None:
        return box + '🇺🇸 <b>美股</b>　★待核對（休市日曆尚未收錄這段期間）</section>'
    label = {"night": "夜盤交易中", "pre": "盤前交易中", "regular": "正規盤交易中", "post": "盤後交易中",
             "pause": "每日暫停 1 小時", "closed": "休市"}[s["key"]]
    color = live if s["key"] == "regular" else idle if s["key"] in ("pause", "closed") else calm
    if s["key"] in ("pause", "closed"):
        now_txt = f'{tw(s["end"], now)} {NAMES[s["next"]]}開始，還有 {left(s["end"], now)}'
    else:
        now_txt = f'{tw(s["end"], now)} {"收盤" if s["key"] == "regular" else "結束"}，還有 {left(s["end"], now)}'
    _, op, cl = s["regular"]
    early = "　⚠️ 提早收盤日" if s["early"] else ""
    reg = (f'本場正規盤 {tw(op, now)} 開盤 → <b>{tw(cl, now)} 收盤</b>' if s["key"] == "regular" else
           f'下一場正規盤 <b>{tw(op, now)} 開盤</b> → <b>{tw(cl, now)} 收盤</b>（還有 {left(op, now)}）')
    rows = "".join(
        f'<tr{" style=font-weight:700" if a.timestamp() <= now.timestamp() < b.timestamp() else ""}>'
        f'<td style="padding:2px 10px 2px 0">{NAMES[k]}{"　◀ 現在" if a.timestamp() <= now.timestamp() < b.timestamp() else ""}</td>'
        f'<td style="padding:2px 10px 2px 0">{tw(a)} – {tw(b)}</td><td style="padding:2px 0;color:{sub}">{a:%H:%M}–{b:%H:%M}</td></tr>'
        for k, a, b in segments(s["day"]))
    d = s["day"]
    return (box + '<div style="display:flex;flex-wrap:wrap;gap:0 10px;align-items:baseline">'
            f'<b>🇺🇸 美股</b><b style="color:{color}">● {escape(label)}</b><span>{now_txt}</span></div>'
            f'<div>{reg}{early}</div>'
            f'<details><summary style="cursor:pointer;color:{sub};padding:4px 0">23 小時交易時段表（台灣時間）</summary>'
            f'<div style="overflow-x:auto"><table style="border-collapse:collapse;color:inherit;font-size:12.5px">'
            f'<tr style="text-align:left;color:{sub}"><th>{d:%m/%d}（{WEEK[d.weekday()]}）美股交易日</th><th>台灣時間</th><th>美東</th></tr>{rows}</table></div>'
            f'<div style="color:{sub};font-size:12px">2026/12/06 起 Nasdaq 與 NYSE Arca 每週五天、每天交易 23 小時，正規盤時間不變。'
            '夜盤算下一個交易日；隔天休市的前一晚沒有夜盤。夜盤只接受限價單，各券商是否開放不同。'
            '這裡只顯示時段，不含夜盤報價；本站美股漲跌仍以正規盤收盤為準。</div></details></section>')
