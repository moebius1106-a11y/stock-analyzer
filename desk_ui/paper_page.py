"""R17.0：量化 › 微台模擬。看盤重播、即時模擬、回測、實單準備與規則。全部模擬，沒有任何下單功能。"""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from time import monotonic

import streamlit as st

from . import paper as P
from .classic_page import CSS, NA, _colored, table

REFRESH_REVISION = "11120-r190"
TAIPEI = timezone(timedelta(hours=8))
BASE = "https://raw.githubusercontent.com/moebius1106-a11y/stock-analyzer/paper-data/"
ACTIONS = "https://github.com/moebius1106-a11y/stock-analyzer/actions/workflows/paper_sim.yml"
MAX_BYTES = 6_000_000
COLORS = {"ma10_100": "#2F6BD8", "ma20_60": "#D2691E", "orb60": "#B08A00", "pullback": "#1B9A8A", "channel": "#C0508A", "mine": "#7A5BD0"}
WARM = 45                       # 重播前先載入的暖身天數
TABS = ("看盤重播", "即時模擬", "回測", "實單準備", "我的策略", "規則與影片拆解")


# ---------------------------------------------------------------- 讀取
def _get(name: str):
    import requests
    with requests.get(BASE + name, timeout=(4, 20), stream=True, headers={"User-Agent": "stock-analyzer"}) as r:
        r.raise_for_status()
        out = bytearray()
        for block in r.iter_content(65536):
            out += block
            if len(out) > MAX_BYTES:
                raise ValueError("file too large")
    return json.loads(out.decode("utf-8"))


def valid(d) -> bool:
    try:
        return d["schema"] == 1 and {"live", "strategies", "basis", "control", "count", "last"} <= set(d) and {"days", "fills", "issues"} <= set(d["live"])
    except Exception:
        return False


_SYNC_RETRY = 30
_SYNC_WARNING = f"{NA}：行情檔尚未同步"


def _bars_pending(d, days) -> bool:
    """只比正式行情與已公布的末日。中間缺日仍交給 recover 核對。"""
    published = (d or {}).get("live", {}).get("days")
    if not isinstance(published, list) or not published:
        return False
    try:
        last = date.fromisoformat(published[-1]).isoformat()
    except (TypeError, ValueError):
        return False  # 末日格式有誤，保留原本的對帳檢查
    return last == published[-1] and (not days or days[-1][0] < last)


@st.cache_data(ttl=600, show_spinner=False)
def _snapshot():
    d, b = _get("latest.json"), _get("bars.json")
    if not valid(d) or b.get("schema") != 1:
        raise ValueError("unexpected format")
    try:
        d["status"] = _get("status.json")
    except Exception:
        d["status"] = None
    b["days"] = P.clean_days(b["days"])
    from .paper_job import history
    return d, history(b), monotonic()


def _status_behind(d) -> bool:
    """帳本已公布新的一天，狀態檔還是前一次的成功紀錄。"""
    s, done = d.get("status"), d["live"]["days"][-1:]
    return bool(done) and isinstance(s, dict) and s.get("state") == "ok" and str(s.get("ledger_day") or "") < str(done[0])


def load():
    d, days, fetched = _snapshot()
    # 幾個檔案可能在不同時間更新。只讓這組落後的快取提前失效。
    if (_bars_pending(d, days) or _status_behind(d)) and monotonic() - fetched >= _SYNC_RETRY:
        _snapshot.clear()
        try:
            d, days, _ = _snapshot()
        except Exception:
            pass                    # 重抓失敗先留著原本的內容，畫面繼續待核對並自動重試
    return d, days


def health(d: dict | None, now: datetime, days: list | None = None) -> dict:
    """帳本能不能信：對帳異常、排程失敗、資料落後都要說清楚；讀不到狀態時不可當作正常。"""
    if d is None:
        return dict(level="unknown", text=f"{NA}：讀不到帳本，無法確認對帳結果。")
    from .paper_job import _calendar_days
    s = d.get("status") if isinstance(d.get("status"), dict) else {}
    done = d["live"]["days"][-1] if d["live"]["days"] else None
    until = f"帳本停在 {done}。" if done else "模擬帳戶還沒有公布任何一天。"
    bad = [*d["live"]["issues"], *(d.get("issues") or [])]
    if bad:
        return dict(level="error", text=f"對帳異常：{bad[0]}。{until}在站長檢查完成前，以下模擬帳戶數字請勿採用。")
    if s.get("state") == "error":
        return dict(level="error", text=f"排程停止更新：{s.get('reason') or '原因不明'}。{until}")
    if days is not None and _bars_pending(d, days):
        return dict(level="unknown", text=_SYNC_WARNING)
    due = [x for x in _calendar_days((now.date() - timedelta(days=1)).isoformat()) if x not in (s.get("closed") or [])]
    if due and (done is None or done < due[-1]):
        return dict(level="late", text=f"資料落後：應該更新到 {due[-1]}。{until}")
    if s.get("state") not in ("ok", "waiting"):
        return dict(level="unknown", text=f"{NA}：讀不到排程狀態，無法確認最近一次更新與對帳是否成功。{until}")
    if s["state"] == "waiting":
        return dict(level="waiting", text=f"{s.get('reason') or '等待今天的正式行情'}。{until}")
    if s.get("ledger_day") != done:
        return dict(level="unknown", text=f"{NA}：排程對帳日期與帳本不一致。{until}")
    return dict(level="ok", text=f"最近一次排程正常，{'已對帳到 ' + done if done else '帳本尚未開始'}。")


@st.cache_data(ttl=300, show_spinner=False)
def load_control() -> list:
    events = _get("control.json")["events"]
    if not isinstance(events, list):
        raise ValueError("停止紀錄格式異常")
    clean = []
    for e in events:
        day = date.fromisoformat(e["date"]).isoformat()
        if e["action"] not in ("stop", "resume") or (clean and day < clean[-1]["date"]):
            raise ValueError("停止紀錄內容異常")
        clean.append(dict(date=day, action=e["action"]))
    return clean


class _ControlUnavailable(Exception):
    """無法核實停止狀態，暫停畫面的帳戶試算。"""


_CONTROL_WARNING = f"{NA}：讀不到站長的停止紀錄，暫停顯示即時口數與委託，請稍後重新整理。"


def current(d: dict, days: list, pressed: str | None = None) -> dict:
    """模擬帳戶現況。站長停止照排程規則，從下一個交易日生效；本畫面的停止從按下後的下一根 K 棒生效。"""
    # 盤中暫估不可補上尚未讀到的正式交易日。
    if _bars_pending(d, days):
        return dict(sync_pending=True, warning=_SYNC_WARNING, issues=[])
    from .paper_job import stop_days
    try:
        ev = load_control()
    except Exception as exc:
        raise _ControlUnavailable from exc
    extra = load_today()
    use = [x[0] for x in days] + [x[0] for x in extra if x[0] > days[-1][0]]
    state = live_state(days, extra, d["live_start"], tuple(sorted(stop_days({"events": ev}, use))), pressed)
    published = d.get("live")
    if state and published and not pressed:
        # 使用者自行按停的試算會刻意偏離帳本。其他情形須核實已公布期間的每筆成交。
        issues = P.recover(published["fills"], state["fills"], published_days=published["days"], rerun_days=state["days"])
        if issues:
            return dict(state, issues=[*state["issues"], *issues])
    return state


def halt_index(dates: list[str], pressed: str | None) -> int | None:
    """按下時間 → 之後第一根 5 分 K 的序號；行情還沒走到時回 None。"""
    if not pressed:
        return None
    day, t = pressed[:10], pressed[11:19]
    for n, d in enumerate(dates):
        if d > day:
            return n * P.BARS
        if d == day:
            return next((n * P.BARS + k for k in range(P.BARS) if P.bar_time(k) + ":00" >= t), (n + 1) * P.BARS if n + 1 < len(dates) else None)
    return None


def yahoo_days(frame, now: datetime) -> list:
    """Yahoo 加權 5 分線 → 和官方檔相同的格式。還沒收完的那根不用；13:30 的收盤價併入最後一根。"""
    got = {}
    if frame is None or getattr(frame, "empty", True) or frame.index.tz is None:
        return []
    for ts, r in frame.iterrows():
        t = ts.tz_convert(TAIPEI)
        m = t.hour * 60 + t.minute - 540
        q = [r.get(k) for k in ("Open", "High", "Low", "Close")]
        if m < 0 or m % 5 or m > 270 or any(x is None or x != x or x <= 1000 for x in q):
            continue
        if m < 270 and t + timedelta(minutes=5) > now:
            continue
        v = got.setdefault(t.date().isoformat(), [None] * (P.BARS * 4))
        q = [round(float(x)) for x in q]
        q[1], q[2] = max(q), min(q)
        k = min(m // 5, P.BARS - 1) * 4
        if m == 270 and v[k] is not None:
            o, h, low, _ = v[k:k + 4]
            q = [o, max(h, q[3]), min(low, q[3]), q[3]]
        v[k:k + 4] = q
    try:
        return P.clean_days(sorted([d, v] for d, v in got.items()))
    except ValueError:
        return []


@st.cache_data(ttl=45, show_spinner=False)
def load_today() -> list:
    try:
        import yfinance as yf
        return yahoo_days(yf.Ticker("^TWII").history(period="5d", interval="5m", auto_adjust=False, timeout=8), datetime.now(TAIPEI))
    except Exception:
        return []


# ---------------------------------------------------------------- 計算
@st.cache_data(ttl=3600, max_entries=24, show_spinner=False)
def replay(days: list, n: int, custom: dict | None = None) -> dict:
    """最近 n 天從空手開始；指標用更早的行情暖身。"""
    use = days[-(n + WARM + 60):]
    f = P.frame(use)
    start = use[max(0, len(use) - n)][0]
    r = P.simulate(f, start)
    fl, risk, issues = P.fills(f, r), [dict(x, t=P.when(f, x["i"], True)) for x in r["risk"]], list(r["issues"])
    mine = None
    if custom:
        m = P.simulate(f, start, keys=["mine"], custom=custom)
        fl, mine = fl + P.fills(f, m), P.stats(m["accounts"]["mine"])
        issues += m["issues"]
    cut = max(0, len(use) - n - WARM)
    for x in fl:
        x["i"] -= cut * P.BARS
    return dict(days=use[cut:], start=len(use) - n - cut, fills=sorted(fl, key=lambda x: x["i"]), risk=risk, issues=issues, stats={k: P.stats(a) for k, a in r["accounts"].items()}, mine=mine)


def _number(value):
    """保留零，排除布林、無限大與非數字。"""
    if type(value) in (int, float) and abs(value) <= 2**53 - 1 and math.isfinite(value):
        return value
    return None


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _period(row):
    row = _mapping(row)
    try:
        start, end = (date.fromisoformat(row[key]) for key in ("start", "end"))
        days = row["days"]
        if type(days) is int and 0 < days <= (end - start).days + 1:
            return dict(start=start.isoformat(), end=end.isoformat(), days=days)
    except (KeyError, ValueError, TypeError):
        pass
    return {}


def _validation_data(d, dark):
    """只讀排程輸出。空格保留位置，缺一個策略或時段不影響其他格。"""
    strategies = _mapping(d.get("strategies"))
    stress = _mapping(d.get("stress"))
    rows = []
    for key, info in P.STRATEGIES.items():
        base = _mapping(strategies.get(key)).get("stats")
        tests = [_mapping(stress.get(s)).get(key) for s in ("cost_x2", "delay_1")]
        cases = []
        for raw in [base, *tests]:
            stats = {f: _number(_mapping(raw).get(f)) for f in ("ret", "pnl", "mdd", "n", "win", "pf", "avg")}
            if type(stats["n"]) is not int or stats["n"] < 0:
                stats["n"] = None
            if stats["mdd"] is not None and stats["mdd"] < 0:
                stats["mdd"] = None
            cases.append(stats)
        rows.append(dict(name=info["name"], cases=cases))

    walk = d.get("walk")
    walk = walk if isinstance(walk, list) else []
    periods = []
    # 可用日期與回測交易日定位缺段，避免第 4 段被錯標為第 3 段。
    dates = d.get("curve_days")
    calendar = (isinstance(dates, list) and len(dates) >= 5 and all(isinstance(x, str) for x in dates)
                and dates == sorted(set(dates)))
    if not calendar:
        # 沒有日期索引時，必須湊齊五個有序且不重疊的時段，才能依序定位。
        spans = [_period(x) for x in walk] if len(walk) == 5 else []
        if not all(spans) or not spans or any(a["end"] >= b["start"] for a, b in zip(spans, spans[1:])):
            walk = []
    for i in range(5):
        row = _mapping(walk[i]) if i < len(walk) else {}
        if calendar:
            lo, hi = i * len(dates) // 5, (i + 1) * len(dates) // 5
            matches = [_mapping(x) for x in walk if _mapping(x).get("start") == dates[lo]]
            row = matches[0] if len(matches) == 1 else {}
            if row.get("end") != dates[hi - 1] or row.get("days") != hi - lo:
                row = {}
        period = _period(row)
        values = _mapping(row.get("ret")) if period else {}
        periods.append(dict(**period, values=[_number(values.get(key)) for key in P.STRATEGIES]))
    return dict(dark=bool(dark), rows=rows, periods=periods)


def _paper_html(data, *, validation=False):
    # 兩種介面共用色票，僅傳送當前頁的內容與腳本。
    template = Path(__file__).with_name("paper_view.html").read_text(encoding="utf-8")
    common, views = template.split("<!-- views -->")
    replay_html, report_html = views.split("<!-- validation -->")
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return common + (report_html if validation else replay_html).replace("__DATA__", text)


def view_html(rp: dict, dark: bool, custom: dict | None = None) -> str:
    keys = [*P.STRATEGIES, *(["mine"] if custom else [])]
    info = {**P.STRATEGIES, "mine": dict(name="我的策略", tf=(custom or {}).get("tf", 30))}
    data = dict(days=rp["days"], start=rp["start"], dark=dark, cap=P.CAPITAL, st=[dict(n=info[k]["name"], tf=info[k]["tf"], c=COLORS[k]) for k in keys],
                fills=[[x["i"], keys.index(x["k"]), x["side"], x["q"], x["px"], x["fee"], x["why"]] for x in rp["fills"]])
    return _paper_html(data)


@st.cache_data(ttl=45, max_entries=8, show_spinner=False)
def live_state(days: list, extra: list, live_start: str, stopped: tuple, pressed: str | None = None) -> dict:
    """已公布的模擬帳戶，加上今天還沒進官方檔的行情（暫估）。"""
    from .paper_job import LIVE_WARM
    last = days[-1][0]
    use = [x for x in days if x[0] >= LIVE_WARM] + [x for x in extra if x[0] > last]
    if not use or use[-1][0] < live_start:
        return {}
    f = P.frame(use)
    r = P.simulate(f, live_start, stopped=set(stopped), halt_at=halt_index(f["dates"], pressed))
    acc = {k: dict(pos=a["pos"], avg=a["avg"], stop=a["stop"], blocked=a["blocked"], stats=P.stats(a), day=a["equity"][-1] - ([a["capital"], *a["equity"]][-2])) for k, a in r["accounts"].items()}
    orders = [dict(o, t=P.when(f, o["i"], o["kind"] != "停損"), at=None if o["at"] is None else P.when(f, o["at"])) for o in r["orders"]]
    seen = [i for i in range(len(f["ok"])) if f["ok"][i]]
    done = max(seen) if seen else -1
    gap = [i for i in range((len(use) - 1) * P.BARS, done) if not f["ok"][i]]
    return dict(days=r["days"], acc=acc, orders=orders, fills=P.fills(f, r), risk=[dict(x, t=P.when(f, x["i"], True)) for x in r["risk"]], issues=r["issues"], mark=r["mark"], until=P.when(f, done, True), gap=len(gap), provisional=use[-1][0] > last)


# ---------------------------------------------------------------- 顯示
def money(v) -> str:
    return NA if v is None else f"{v:+,.0f}"


def account_cards(acc: dict, mark) -> str:
    out = []
    for k, a in acc.items():
        s = P.STRATEGIES[k]
        tag = f'<span class="cs-tag cs-ok">多 {a["pos"]} 口</span>' if a["pos"] else '<span class="cs-tag">空手</span>'
        hold = f'均價 {a["avg"]:,.0f}・防守 {a["stop"]:,.0f}・未平倉 {money((mark - a["avg"]) * a["pos"] * P.POINT)} 元' if a["pos"] else "沒有部位"
        block = "<li>⚠️ 今天已達單日虧損 5%，停到隔天</li>" if a["blocked"] else ""
        cls = "cs-up" if a["day"] > 0 else "cs-dn" if a["day"] < 0 else ""
        out.append(f'<div class="cs-card" style="border-top:3px solid {COLORS[k]}"><div class="cs-top"><span>{escape(s["name"])}</span>{tag}</div>'
                   f'<div class="cs-num"><div><span>累計</span>{_colored(a["stats"]["ret"])}</div><div><span>今日（元）</span><b class="{cls}">{money(a["day"])}</b></div><div><span>已完成</span><b>{a["stats"]["n"]} 筆</b></div></div>'
                   f'<ul><li>{escape(hold)}</li>{block}</ul></div>')
    return f'<div class="cs-grid">{"".join(out)}</div>'


def lots_bar(used: int) -> str:
    return (f'<div class="cs-card" style="margin:6px 0 12px"><div class="cs-top"><span>合計使用口數</span><b>{used}／{P.MAX_ALL} 口</b></div>'
            f'<div style="height:8px;border-radius:4px;background:var(--qt-subtle);margin-top:8px;overflow:hidden"><div style="height:100%;width:{used / P.MAX_ALL:.0%};background:var(--qt-accent)"></div></div></div>')


def _tab_replay(days, dark):
    custom = st.session_state.get("paper_custom")
    n = st.segmented_control("重播天數", [10, 30, 60], default=30, key="paper_n", format_func=lambda x: f"最近 {x} 天") or 30
    if len(days) < n + 20:
        st.info(f"歷史行情還在補（目前 {len(days)} 天），補足後就能重播 {n} 天。")
        return
    rp = replay(days, n, custom)
    st.iframe(view_html(rp, dark, custom), height="content")
    st.markdown(f'<div class="cs-foot" style="color:var(--qt-warn);font-weight:700">⚠️ 這段行情在 {P.FROZEN[5:].replace("-", "/")} 訂規則前就已經發生，績效會偏好看，不能當成未來的表現。</div>', unsafe_allow_html=True)
    hit = f"期間觸發單日虧損停止 {len(rp['risk'])} 次。" if rp["risk"] else ""
    st.caption(f"每個策略各有 {P.CAPITAL:,.0f} 元，從空手開始。價格是加權指數，不是微台成交價。{hit}")
    names = {k: s["name"] for k, s in P.STRATEGIES.items()}
    best = sorted(rp["stats"].items(), key=lambda x: -x[1]["pnl"])
    body = [[names[k], (s["ret"], "pct"), f'{s["pnl"]:+,.0f}', f'{s["mdd"]:.1f}%', s["n"], NA if s["win"] is None else f'{s["win"]:.0f}%' if s["n"] >= 10 else "筆數太少"] for k, s in best]
    if rp["mine"]:
        s = rp["mine"]
        body.append(["我的策略", (s["ret"], "pct"), f'{s["pnl"]:+,.0f}', f'{s["mdd"]:.1f}%', s["n"], NA if s["win"] is None else f'{s["win"]:.0f}%' if s["n"] >= 10 else "筆數太少"])
    st.markdown("**策略比較**")
    st.markdown(_comparison(["策略", "報酬", "損益（元）", "最大回撤", "完成筆數", "勝率"], body), unsafe_allow_html=True)


@st.fragment(run_every="60s")
def _tab_live(d, days, pressed):
    try:
        s = current(d, days, pressed)
    except _ControlUnavailable:
        st.warning(_CONTROL_WARNING)
        return
    if s.get("sync_pending"):
        return  # 頁首已顯示待核對，不能用空帳戶代替
    trust = health(d, datetime.now(TAIPEI), days)["level"] == "ok" and s.get("days", [])[-1:] == d["live"]["days"][-1:] and not s.get("issues")
    basis = "盤中暫估（Yahoo 延遲行情，收盤後以正式檔重算，成交可能不同）" if s.get("provisional") else "已用正式行情計算並對帳" if trust and not pressed else "正式行情試算，尚未確認對帳"
    if not s:
        st.info(f"模擬帳戶從 {d['live_start']} 開盤起算，目前五個策略都空手。開盤後這裡每分鐘更新一次；收盤後用正式行情重算並對帳。")
        st.markdown(account_cards({k: dict(pos=0, avg=0, stop=None, blocked=False, day=0.0, stats=dict(ret=0.0, n=0)) for k in P.STRATEGIES}, 0), unsafe_allow_html=True)
        st.markdown(lots_bar(0), unsafe_allow_html=True)
        return
    st.caption(f"行情到 {s['until']}・指數 {s['mark']:,.0f}・{basis}")
    for x in s["issues"]:
        st.error(f"對帳異常：{x}。以下是未通過核對的試算，請勿採用。")
    if s["gap"]:
        st.warning(f"今天有 {s['gap']} 段 5 分鐘行情中斷：中斷期間不送買單，平倉單保留到行情恢復。")
    st.markdown(account_cards(s["acc"], s["mark"]), unsafe_allow_html=True)
    st.markdown(lots_bar(sum(a["pos"] for a in s["acc"].values())), unsafe_allow_html=True)
    for x in s["risk"][-3:]:
        st.warning(f"{x['t']}　{P.STRATEGIES.get(x['k'], {}).get('name', '全部策略')}：{x['why']}，已平倉並停到隔天。")
    st.markdown("**最近成交（模擬）**")
    st.markdown(table(["時間", "策略", "動作", "口數", "價格"], [[x["t"][5:], P.STRATEGIES[x["k"]]["name"], f'{x["why"]}（{"買" if x["side"] > 0 else "賣"}）', x["q"], f'{x["px"]:,}'] for x in s["fills"][-15:][::-1]] or [["還沒有成交", "", "", "", ""]]), unsafe_allow_html=True)


def _validation(data):
    complete = sum(all(s[k] is not None for k in ("ret", "pnl", "mdd", "n"))
                   and (s["n"] == 0 or (s["win"] is not None and s["avg"] is not None))
                   for row in data["rows"] for s in row["cases"])
    cells = sum(v is not None for p in data["periods"] for v in p["values"])
    if complete != 15 or cells != 25:
        missing = []
        if complete != 15:
            missing.append(f"壓力測試 {complete}/15 組（含原始）")
        if cells != 25:
            missing.append(f"分段表現 {cells}/25 格")
        st.warning(f"{NA}｜{'、'.join(missing)}。排程尚未發布完整數值或分段日期有缺漏，缺項不計為零。")
    if cells or any(s[k] is not None for r in data["rows"] for s in r["cases"][1:] for k in ("ret", "pnl", "mdd")):
        st.iframe(_paper_html(data, validation=True), height="content")


def _comparison(headers, rows):
    # 狹窄畫面改成策略名稱加欄名／數字，免去左右來回滑動對照。
    name = f"paper-list-{len(headers)}"
    html = table(headers, rows)
    labels = "".join(f'.{name} td:nth-child({i})::before{{content:"{h}"}}'
                     for i, h in enumerate(headers, 1) if i > 1)
    style = """
    .paper-list {container-type:inline-size}
    @container (max-width:740px) {
      .paper-list .cs-wrap table,.paper-list tbody,.paper-list tr{display:block}
      .paper-list thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
      .paper-list tr{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,120px),1fr))}
      .paper-list .cs-wrap td{white-space:normal;overflow-wrap:anywhere;text-align:left}
      .paper-list td:first-child{grid-column:1/-1;background:var(--qt-subtle);font-weight:bold}
      .paper-list td::before{display:block;color:var(--qt-ink-2);font-size:.8rem}
    """
    return f'<div class="paper-list {name}"><style>{style}{labels}}}</style>{html}</div>'


def _tab_backtest(d, dark):
    if not d["strategies"]:
        st.info(f"{NA}｜歷史行情還在補（{d['count']}／{d['wanted']} 天），尚不足以計算回測、壓力測試與分段表現。")
        return
    a, b, n = d["window"]
    st.markdown(f"**{a}～{b} · {n} 個交易日**　加權指數 5 分 K 模擬，已扣手續費、期交稅與滑價。")
    coverage = "歷史行情還在補，補齊後數字會變" if d["count"] < d["wanted"] else "已收齊預計行情"
    waiting = _mapping(d.get("history")).get("waiting", 0)
    extra = f" · {waiting} 天因缺口未納入" if waiting else ""
    st.caption(f"{coverage}（{d['count']}／{d['wanted']} 天）{extra}。非微台實際成交價，過去績效不代表未來。")
    data = _validation_data(d, dark)
    _validation(data)
    bench = _number(_mapping(d.get("bench")).get("pnl"))
    amount = f"{bench:+,.0f} 元" if bench is not None else NA
    st.markdown(f"**原始績效**　對照組是一直抱 {P.MAX_EACH} 口，損益為 {amount}。")
    names = {k: s["name"] for k, s in P.STRATEGIES.items()}
    rows = []
    for row in data["rows"]:
        stats = row["cases"][0]
        rows.append([row["name"], (stats["ret"], "pct"),
                     NA if stats["pnl"] is None else f'{stats["pnl"]:+,.0f}',
                     NA if stats["mdd"] is None else f'{stats["mdd"]:.1f}%', stats["n"],
                     NA if stats["win"] is None else f'{stats["win"]:.0f}%',
                     NA if stats["pf"] is None else f'{stats["pf"]:.2f}'])
    st.markdown(_comparison(["策略", "報酬", "損益（元）", "最大回撤", "完成筆數", "勝率", "賺賠比"], rows), unsafe_allow_html=True)
    st.markdown("**分三段看：前面賺、最後一段賠，多半是規則剛好適合過去**")
    st.caption("三段沿用同一條資產曲線，按 60%、20%、20% 切分。五段按交易日平均分組，每段重新從空手開始。")
    head = ["前 60%", "中間 20%", "最後 20%"]
    rows = []
    for key, name in names.items():
        segments = _mapping(d["strategies"].get(key)).get("segments") or []
        by_name = {x["name"]: _number(x.get("ret")) for x in segments if isinstance(x, dict) and x.get("name") in head}
        rows.append([name, *[(by_name.get(h), "pct") for h in head]])
    st.markdown(_comparison(["策略", *head], rows), unsafe_allow_html=True)
    import plotly.graph_objects as go
    ink, grid = ("#F0F3F6", "#2A3440") if dark else ("#14171A", "#E2E5E9")
    fig = go.Figure()
    for k, name in names.items():
        curve = _mapping(d["strategies"].get(k)).get("curve")
        if isinstance(curve, list) and curve and isinstance(d.get("curve_days"), list) and len(curve) == len(d["curve_days"]):
            fig.add_scatter(x=d["curve_days"], y=[(v / P.CAPITAL - 1) * 100 if _number(v) is not None else None for v in curve],
                            name=name, line=dict(color=COLORS[k], width=2))
    if len(fig.data) < len(names):
        st.caption(f"{NA}｜部分策略缺少完整的資產曲線。")
    fig.update_layout(height=320, margin=dict(l=8, r=8, t=10, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color=ink), legend=dict(orientation="h", y=-.2, font=dict(color=ink)), hovermode="x unified")
    fig.update_yaxes(title="累計報酬 %", gridcolor=grid, automargin=True)
    fig.update_xaxes(gridcolor=grid, automargin=True)
    if fig.data:
        st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False}, key="paper_curve")
    st.caption(f"期間因合計口數或足額限制擋下 {d['blocked']} 張買單，觸發單日虧損停止 {d['risk']} 次。過去績效不代表未來。")


def pipeline(s: dict, d: dict, stopped: bool, state: str = "unknown") -> str:
    book = "異常" if s.get("issues") or state == "error" else "無誤" if state == "ok" else "待核對"
    n = {x: sum(o["st"] == x for o in s.get("orders", [])) for x in ("成交", "取消", "擋下", "已送出")}
    steps = [("下單", "訊號成立後產生唯一編號的模擬單，下一根 5 分 K 才成交；同一編號重送不會重複下單。", f"成交 {n['成交']}・待成交 {n['已送出']}"),
             ("風控", f"每策略 {P.MAX_EACH} 口、合計 {P.MAX_ALL} 口、契約總值不超過淨值、單日虧 {P.DAY_LOSS:.0%} 停到隔天。", f"擋下 {n['擋下']} 張"),
             ("停損", "進場同時設好防守價，只往上移；每根 5 分 K 檢查，跳空就用開盤價出場。", "每筆部位都有防守價"),
             ("對帳", "用成交單重算口數與現金，和帳上逐一比對；不一致就停。", book),
             ("斷線恢復", "行情中斷時取消買單、保留平倉單；重新啟動後從原始行情重跑，和已公布的成交逐筆核對。", f"今日中斷 {s.get('gap', 0)} 段")]
    body = "".join(f'<div class="cs-row"><b>{a}</b> <span class="cs-tag {"cs-no" if c in ("異常", "待核對") else "cs-ok"}">{escape(c)}</span><small>{escape(b)}</small></div>' for a, b, c in steps)
    return (f'<div class="cs-card"><div class="cs-top"><span>送單流程（模擬委託簿）</span><span class="cs-tag cs-no">真實送單：關閉</span></div>{body}'
            f'<div class="cs-foot">{"🛑 緊急停止中。" if stopped else ""}本站沒有券商連線、沒有金鑰欄位，也沒有可以打開的開關；這一頁只演練流程。</div></div>')


def _tab_ready(d, days, pressed, stopped):
    try:
        s = current(d, days, pressed)
    except _ControlUnavailable:
        st.warning(_CONTROL_WARNING)
        return
    if s.get("sync_pending"):
        return
    st.markdown(pipeline(s, d, stopped, health(d, datetime.now(TAIPEI), days)["level"]), unsafe_allow_html=True)
    for x in [*(s.get("issues") or []), *d["live"]["issues"]]:
        st.error(f"對帳異常：{x}。新進場已停止採用，請站長檢查。")
    if s.get("orders"):
        st.markdown("**最近的模擬委託**")
        st.markdown(table(["編號", "送出", "買賣", "口數", "狀態", "成交價", "原因"], [[o["id"], o["t"][5:], "買" if o["side"] > 0 else "賣", o["q"], o["st"], "—" if o["px"] is None else f'{o["px"]:,}', o["why"]] for o in s["orders"][-12:][::-1]]), unsafe_allow_html=True)
    st.markdown("**上線關卡**：六項績效與穩定度檢查。全部過關也不會自動開啟真實下單。")
    if not d["strategies"]:
        st.info("回測還沒算好，關卡暫時無法判定。")
        return
    cards = []
    for k, v in d["strategies"].items():
        ok = sum(g["ok"] for g in v["gates"])
        rows = "".join(f'<li>{"✓" if g["ok"] else "✕"} {escape(g["text"])}</li>' for g in v["gates"])
        cards.append(f'<div class="cs-card" style="border-top:3px solid {COLORS[k]}"><div class="cs-top"><span>{escape(P.STRATEGIES[k]["name"])}</span><span class="cs-tag {"cs-ok" if ok == len(v["gates"]) else "cs-no"}">{ok}／{len(v["gates"])} 過關</span></div><ul>{rows}</ul></div>')
    st.markdown(f'<div class="cs-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


def _tab_mine(days):
    st.markdown("調整均線策略的參數，按「套用」後會出現在「看盤重播」最後一格。")
    cur = st.session_state.get("paper_custom") or dict(tf=30, fast=15, slow=80, stop=2.0, adds=1)
    with st.form("paper_form"):
        c = st.columns(5)
        tf = c[0].selectbox("K 線", [5, 15, 30], index=[5, 15, 30].index(cur["tf"]), format_func=lambda x: f"{x} 分", key="paper_tf")
        fast = c[1].number_input("快線 EMA", 3, 60, cur["fast"], key="paper_fast")
        slow = c[2].number_input("慢線 EMA", 10, 200, cur["slow"], key="paper_slow")
        stop = c[3].number_input("停損（ATR 倍數）", 1.0, 5.0, float(cur["stop"]), .5, key="paper_stop_atr")
        adds = c[4].number_input("最多口數", 1, P.MAX_EACH, cur["adds"], key="paper_adds")
        go = st.form_submit_button("套用", type="primary")
    if go:
        if fast >= slow:
            st.error("快線要小於慢線。")
        else:
            st.session_state["paper_custom"] = dict(tf=int(tf), fast=int(fast), slow=int(slow), stop=float(stop), adds=int(adds))
            st.success("已套用，請到「看盤重播」查看。")
    got = st.session_state.get("paper_custom")
    if got and len(days) >= 50:
        s = replay(days, 30, got)["mine"]
        st.markdown(table(["最近 30 天", "損益（元）", "最大回撤", "完成筆數"], [[(s["ret"], "pct"), f'{s["pnl"]:+,.0f}', f'{s["mdd"]:.1f}%', s["n"]]]), unsafe_allow_html=True)
    st.caption("參數試越多次，越容易挑到剛好適合過去的組合。這裡的結果不會進入正式的模擬帳戶，也不會保存。")


VIDEO = [
    ("微台每點 10 元、5 分到 60 分 K 線", "✓ 同規格；價格改用加權指數，沒有夜盤"),
    ("五個策略並排、進出場標記、均價線", "✓ 已做；策略規則是本站自訂，影片沒有公開規則"),
    ("30 天重播：播放、暫停、從頭、速度、EMA 切換", "✓ 已做，另可拖曳時間軸"),
    ("每日盈虧表與成交紀錄", "✓ 已做，另加合計列"),
    ("回測／即時模擬／實單 三頁", "✓ 已做；「實單」改成實單準備，只演練流程"),
    ("AI 比較、上線關卡、覆蓋到我的", "✓ 策略比較、六項關卡、我的策略"),
    ("緊急停止", "✓ 畫面立即停用；站長可停掉每日排程"),
    ("其中一個策略多空雙向", "✕ 不做：本站不做空"),
    ("20 萬本金操作最多 3 口（約 6 倍槓桿）", "✕ 不做：改為每策略 150 萬足額，契約總值不超過淨值"),
]


def _tab_rules(d):
    st.markdown("**風控規則**")
    st.markdown(table(["項目", "規則"], [["每個策略", f"最多 {P.MAX_EACH} 口"], ["全部合計", f"最多 {P.MAX_ALL} 口，超過就擋下"], ["單日虧損", f"單一策略或合計虧 {P.DAY_LOSS:.0%}，全部平倉並停到隔天"],
                                          ["緊急停止", "取消買單、下一根 K 棒平倉"], ["成本", f"每口單邊手續費 {P.FEE} 元（假設值）＋期交稅十萬分之二＋滑價 {P.SLIP} 點"], ["本金", f"每策略 {P.CAPITAL:,.0f} 元，契約總值不超過淨值"]]), unsafe_allow_html=True)
    st.markdown("**五個策略**")
    st.markdown(table(["策略", "週期", "進場與加碼", "出場"], [[s["name"], f'{s["tf"]} 分', s["rule"], s["out"]] for s in P.STRATEGIES.values()]).replace("<table>", '<table style="white-space:normal;min-width:720px">').replace("<td>", '<td style="white-space:normal;text-align:left">'), unsafe_allow_html=True)
    b = d["basis"] if d else {}
    st.markdown("**用加權指數代替微台的誤差**")
    if b.get("n"):
        st.markdown(f"拿 {b['n']} 天的收盤比較，微台近月和指數平均差 **{b['avg']} 點**，95% 的日子在 {b['p95']} 點以內；最近一天（{b['last_day']}）差 {b['last']:+d} 點。微台有夜盤、換月與逆價差，真實結果會不同。")
    else:
        st.markdown(NA)
    st.caption("為什麼不用微台分鐘檔：期交所下載頁需要人工驗證，本站不繞過。影片裡的「更新失敗 403」是同一個現象。")
    st.markdown("**影片拆解對照**")
    st.markdown(table(["影片功能", "本站"], [list(x) for x in VIDEO]).replace("<td>", '<td style="white-space:normal;text-align:left">'), unsafe_allow_html=True)
    st.markdown("影片畫面本身也顯示：5 個策略 30 天後 **2 賺 3 賠**，最差的一度虧 44%，而且註明「含 AI 設計時看過的日子，績效偏好看」。")
    with st.expander("站長專用：停止或恢復每日排程"):
        st.markdown(f"到 [GitHub 的每日排程頁]({ACTIONS})，按 **Run workflow**，選 `stop`、`resume` 或 `run`。只有這個網站的 GitHub 擁有者能操作。")


@st.fragment(run_every=_SYNC_RETRY)
def _wait_for_bars(started: float, last_bar: str, last_day: str):
    # 即時分頁的定時刷新會沿用舊參數，須由外層重新取得兩份檔案。
    if monotonic() - started >= _SYNC_RETRY:
        st.rerun()
    st.warning(f"{_SYNC_WARNING}。正式行情{last_bar}，帳本到 {last_day}。暫停試算，{_SYNC_RETRY} 秒後自動重試。")


def render(dark: bool | None = None) -> None:
    if dark is None:
        theme = str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        dark = bool(re.search("深色|曜石|Muse", theme))
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown("### 🤖 微台自動交易模擬\n\n五個策略照固定規則自動進出場，可以重播、看即時模擬與回測。**全部是模擬，沒有券商連線，不會送出任何委託**；期貨本身有高槓桿與追繳風險，這裡不是買賣建議。")
    try:
        d, days = load()
    except Exception:
        d, days = None, []
    pending = _bars_pending(d, days)
    ev, known = [], True
    try:
        ev = load_control()
        remote = bool(ev) and ev[-1]["action"] == "stop"
    except Exception:
        remote, known = False, False
    c1, c2 = st.columns([3, 1.2], vertical_alignment="center")
    local = c2.toggle("🛑 緊急停止", key="paper_halt", help="只影響你的畫面：從按下後的下一根 5 分 K 平倉並停用，之前的成交不變。要停掉每日排程，請到「規則與影片拆解」最下方。")
    if not local:
        st.session_state.pop("paper_halt_at", None)
    pressed = st.session_state.setdefault("paper_halt_at", datetime.now(TAIPEI).isoformat(timespec="seconds")) if local else None
    with c1:
        if d is None:
            st.warning(f"{NA}：讀不到行情檔。可能是第一次排程還沒跑完，請稍後重新整理。")
        else:
            label = "回測報告" if pending else "行情"
            st.caption(f"{label} {d['first']}～{d['last']}（{d['count']} 天）｜更新於 {d['generated_at'][:16].replace('T', ' ')}｜下單：未連線（本站沒有這項功能）")
    if remote:
        since = f"{ev[-1]['date']} 之後的" if ev else ""
        st.markdown(f'<div class="cs-card cs-stop" style="margin-bottom:1.25rem">🛑 <b>站長已停止每日排程</b>　從{since}下一個交易日開盤起平倉、不送新單；停止當天已發生的成交不變。</div>', unsafe_allow_html=True)
    if local:
        st.markdown(f'<div class="cs-card cs-stop" style="margin-bottom:1.25rem">🛑 <b>緊急停止中</b>　只影響你的畫面。{pressed[5:16].replace("T", " ")} 按下，從下一根 5 分 K 起平倉、不送新單；之前的成交不變。</div>', unsafe_allow_html=True)
    if not known:
        st.warning(_CONTROL_WARNING)
    hs = health(d, datetime.now(TAIPEI), days)
    if pending:
        _wait_for_bars(monotonic(), f"到 {days[-1][0]}" if days else "尚無完整資料", d["live"]["days"][-1])
        if hs["level"] == "error":
            st.error(hs["text"])
    elif known or hs["level"] != "ok":
        {"error": st.error, "late": st.warning, "unknown": st.warning, "waiting": st.info}.get(hs["level"], st.caption)(hs["text"])
    tab = st.segmented_control("微台模擬分頁", TABS, default=TABS[0], key="paper_tab", label_visibility="collapsed") or TABS[0]
    if tab == TABS[5]:
        _tab_rules(d)
    elif not days or (not known and tab in (TABS[1], TABS[3])):
        return
    elif tab == TABS[0]:
        _tab_replay(days, dark)
    elif tab == TABS[1]:
        _tab_live(d, days, pressed)
    elif tab == TABS[2]:
        _tab_backtest(d, dark)
    elif tab == TABS[3]:
        _tab_ready(d, days, pressed, remote or local)
    else:
        _tab_mine(days)
