"""R17.0：量化 › 微台模擬。看盤重播、即時模擬、回測、實單準備與規則。全部模擬，沒有任何下單功能。"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

import streamlit as st

from . import paper as P
from .classic_page import CSS, NA, _colored, table

REFRESH_REVISION = "11120-r171"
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


@st.cache_data(ttl=600, show_spinner=False)
def load():
    d, b = _get("latest.json"), _get("bars.json")
    if not valid(d) or b.get("schema") != 1:
        raise ValueError("unexpected format")
    return d, P.clean_days(b["days"])


@st.cache_data(ttl=300, show_spinner=False)
def load_control() -> list:
    return [dict(date=e["date"], action=e["action"]) for e in _get("control.json")["events"]]


def current(d: dict, days: list, stopped: bool) -> dict:
    """模擬帳戶現況：站長的停止紀錄、本畫面的緊急停止與今天的暫估行情都算進去。"""
    from .paper_job import stop_days
    try:
        ev = load_control()
    except Exception:
        ev = []
    extra = load_today()
    use = [x[0] for x in days] + [x[0] for x in extra if x[0] > days[-1][0]]
    halt = {datetime.now(TAIPEI).date().isoformat()} if stopped else set()
    return live_state(days, extra, d["live_start"], tuple(sorted(halt | stop_days({"events": ev}, use))))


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


def view_html(rp: dict, dark: bool, custom: dict | None = None) -> str:
    keys = [*P.STRATEGIES, *(["mine"] if custom else [])]
    info = {**P.STRATEGIES, "mine": dict(name="我的策略", tf=(custom or {}).get("tf", 30))}
    data = dict(days=rp["days"], start=rp["start"], dark=dark, cap=P.CAPITAL, st=[dict(n=info[k]["name"], tf=info[k]["tf"], c=COLORS[k]) for k in keys],
                fills=[[x["i"], keys.index(x["k"]), x["side"], x["q"], x["px"], x["fee"], x["why"]] for x in rp["fills"]])
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (Path(__file__).parent / "paper_view.html").read_text(encoding="utf-8").replace("__DATA__", text)


@st.cache_data(ttl=45, max_entries=8, show_spinner=False)
def live_state(days: list, extra: list, live_start: str, stopped: tuple) -> dict:
    """已公布的模擬帳戶，加上今天還沒進官方檔的行情（暫估）。"""
    from .paper_job import LIVE_WARM
    last = days[-1][0]
    use = [x for x in days if x[0] >= LIVE_WARM] + [x for x in extra if x[0] > last]
    if not use or use[-1][0] < live_start:
        return {}
    f = P.frame(use)
    r = P.simulate(f, live_start, stopped=set(stopped))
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
    st.markdown(table(["策略", "報酬", "損益（元）", "最大回撤", "完成筆數", "勝率"], body), unsafe_allow_html=True)


@st.fragment(run_every="60s")
def _tab_live(d, days, stopped):
    s = current(d, days, stopped)
    if not s:
        st.info(f"模擬帳戶從 {d['live_start']} 開盤起算，目前五個策略都空手。開盤後這裡每分鐘更新一次；收盤後用正式行情重算並對帳。")
        st.markdown(account_cards({k: dict(pos=0, avg=0, stop=None, blocked=False, day=0.0, stats=dict(ret=0.0, n=0)) for k in P.STRATEGIES}, 0), unsafe_allow_html=True)
        st.markdown(lots_bar(0), unsafe_allow_html=True)
        return
    st.caption(f"行情到 {s['until']}・指數 {s['mark']:,.0f}・{'盤中暫估（Yahoo 延遲行情，收盤後以正式檔重算，成交可能不同）' if s['provisional'] else '已用正式行情計算並對帳'}")
    if s["gap"]:
        st.warning(f"今天有 {s['gap']} 段 5 分鐘行情中斷：中斷期間不送買單，平倉單保留到行情恢復。")
    st.markdown(account_cards(s["acc"], s["mark"]), unsafe_allow_html=True)
    st.markdown(lots_bar(sum(a["pos"] for a in s["acc"].values())), unsafe_allow_html=True)
    for x in s["risk"][-3:]:
        st.warning(f"{x['t']}　{P.STRATEGIES.get(x['k'], {}).get('name', '全部策略')}：{x['why']}，已平倉並停到隔天。")
    st.markdown("**最近成交（模擬）**")
    st.markdown(table(["時間", "策略", "動作", "口數", "價格"], [[x["t"][5:], P.STRATEGIES[x["k"]]["name"], f'{x["why"]}（{"買" if x["side"] > 0 else "賣"}）', x["q"], f'{x["px"]:,}'] for x in s["fills"][-15:][::-1]] or [["還沒有成交", "", "", "", ""]]), unsafe_allow_html=True)


def _tab_backtest(d, dark):
    if not d["strategies"]:
        st.info(f"歷史行情還在補（{d['count']}／{d['wanted']} 天），補到足夠天數才計算回測。")
        return
    a, b, n = d["window"]
    st.markdown(f"**{a}～{b}，{n} 個交易日**，扣手續費、期交稅與滑價。對照組是一直抱 {P.MAX_EACH} 口：{d['bench']['pnl']:+,.0f} 元。")
    if d["count"] < d["wanted"]:
        st.caption(f"歷史行情還在補：{d['count']}／{d['wanted']} 天，補齊後數字會變。")
    names = {k: s["name"] for k, s in P.STRATEGIES.items()}
    st.markdown(table(["策略", "報酬", "損益（元）", "最大回撤", "完成筆數", "勝率", "賺賠比"], [[names[k], (s["stats"]["ret"], "pct"), f'{s["stats"]["pnl"]:+,.0f}', f'{s["stats"]["mdd"]:.1f}%', s["stats"]["n"],
                NA if s["stats"]["win"] is None else f'{s["stats"]["win"]:.0f}%', NA if s["stats"]["pf"] is None else f'{s["stats"]["pf"]:.2f}'] for k, s in d["strategies"].items()]), unsafe_allow_html=True)
    st.markdown("**分三段看：前面賺、最後一段賠，多半是規則剛好適合過去**")
    head = [x["name"] for x in next(iter(d["strategies"].values()))["segments"]]
    st.markdown(table(["策略", *head], [[names[k], *[(x["ret"], "pct") for x in s["segments"]]] for k, s in d["strategies"].items()]), unsafe_allow_html=True)
    import plotly.graph_objects as go
    ink, grid = ("#F0F3F6", "#2A3440") if dark else ("#14171A", "#E2E5E9")
    fig = go.Figure()
    for k, s in d["strategies"].items():
        fig.add_scatter(x=d["curve_days"], y=[(v / P.CAPITAL - 1) * 100 for v in s["curve"]], name=names[k], line=dict(color=COLORS[k], width=2))
    fig.update_layout(height=320, margin=dict(l=8, r=8, t=10, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color=ink), legend=dict(orientation="h", y=-.2, font=dict(color=ink)), hovermode="x unified")
    fig.update_yaxes(title="累計報酬 %", gridcolor=grid, automargin=True)
    fig.update_xaxes(gridcolor=grid, automargin=True)
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False}, key="paper_curve")
    st.caption(f"期間因合計口數或足額限制擋下 {d['blocked']} 張買單，觸發單日虧損停止 {d['risk']} 次。過去績效不代表未來。")


def pipeline(s: dict, d: dict, stopped: bool) -> str:
    n = {x: sum(o["st"] == x for o in s.get("orders", [])) for x in ("成交", "取消", "擋下", "已送出")}
    steps = [("下單", "訊號成立後產生唯一編號的模擬單，下一根 5 分 K 才成交；同一編號重送不會重複下單。", f"成交 {n['成交']}・待成交 {n['已送出']}"),
             ("風控", f"每策略 {P.MAX_EACH} 口、合計 {P.MAX_ALL} 口、契約總值不超過淨值、單日虧 {P.DAY_LOSS:.0%} 停到隔天。", f"擋下 {n['擋下']} 張"),
             ("停損", "進場同時設好防守價，只往上移；每根 5 分 K 檢查，跳空就用開盤價出場。", "每筆部位都有防守價"),
             ("對帳", "用成交單重算口數與現金，和帳上逐一比對；不一致就停。", "無誤" if not (s.get("issues") or d["live"]["issues"]) else "異常"),
             ("斷線恢復", "行情中斷時取消買單、保留平倉單；重新啟動後從原始行情重跑，和已公布的成交逐筆核對。", f"今日中斷 {s.get('gap', 0)} 段")]
    body = "".join(f'<div class="cs-row"><b>{a}</b> <span class="cs-tag cs-ok">{escape(c)}</span><small>{escape(b)}</small></div>' for a, b, c in steps)
    return (f'<div class="cs-card"><div class="cs-top"><span>送單流程（模擬委託簿）</span><span class="cs-tag cs-no">真實送單：關閉</span></div>{body}'
            f'<div class="cs-foot">{"🛑 緊急停止中。" if stopped else ""}本站沒有券商連線、沒有金鑰欄位，也沒有可以打開的開關；這一頁只演練流程。</div></div>')


def _tab_ready(d, days, stopped):
    s = current(d, days, stopped)
    st.markdown(pipeline(s, d, stopped), unsafe_allow_html=True)
    for x in [*(s.get("issues") or []), *d["live"]["issues"]]:
        st.error(f"對帳異常：{x}。新進場已停止採用，請站長檢查。")
    if s.get("orders"):
        st.markdown("**最近的模擬委託**")
        st.markdown(table(["編號", "送出", "買賣", "口數", "狀態", "成交價", "原因"], [[o["id"], o["t"][5:], "買" if o["side"] > 0 else "賣", o["q"], o["st"], "—" if o["px"] is None else f'{o["px"]:,}', o["why"]] for o in s["orders"][-12:][::-1]]), unsafe_allow_html=True)
    st.markdown("**上線關卡**：五項績效與穩定度檢查。全部過關也不會自動開啟真實下單。")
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
    try:
        ev = load_control()
        remote = bool(ev) and ev[-1]["action"] == "stop"
    except Exception:
        remote = bool(d and d["control"]["stopped"])
    c1, c2 = st.columns([3, 1.2], vertical_alignment="center")
    stopped = c2.toggle("🛑 緊急停止", key="paper_halt", help="立刻在你的畫面停用模擬帳戶並平倉。要停掉每日排程，請到「規則與影片拆解」最下方。") or remote
    with c1:
        if d is None:
            st.warning(f"{NA}：讀不到行情檔。可能是第一次排程還沒跑完，請稍後重新整理。")
        else:
            st.caption(f"行情 {d['first']}～{d['last']}（{d['count']} 天）｜更新於 {d['generated_at'][:16].replace('T', ' ')}｜下單：未連線（本站沒有這項功能）")
    if stopped:
        st.markdown(f'<div class="cs-card cs-stop">🛑 <b>緊急停止中</b>　{"每日排程已由站長停止。" if remote else "只影響你的畫面。"}模擬帳戶今天平倉、不送新單。</div>', unsafe_allow_html=True)
    tab = st.segmented_control("微台模擬分頁", TABS, default=TABS[0], key="paper_tab", label_visibility="collapsed") or TABS[0]
    if tab == TABS[5]:
        _tab_rules(d)
    elif not days:
        return
    elif tab == TABS[0]:
        _tab_replay(days, dark)
    elif tab == TABS[1]:
        _tab_live(d, days, stopped)
    elif tab == TABS[2]:
        _tab_backtest(d, dark)
    elif tab == TABS[3]:
        _tab_ready(d, days, stopped)
    else:
        _tab_mine(days)
