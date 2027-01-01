"""R14.0：經典策略頁。只讀取每日排程發布的結果並顯示；不下單、不存任何金鑰。"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from html import escape
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st

from . import classic, policy

REFRESH_REVISION = "11120-r190"
BASE = "https://raw.githubusercontent.com/moebius1106-a11y/stock-analyzer/strategy-data/"
ACTIONS = "https://github.com/moebius1106-a11y/stock-analyzer/actions/workflows/classic_strategies.yml"
MAX_BYTES = 3_000_000
TAIPEI = ZoneInfo("Asia/Taipei")
NA = "★待核對"
CSS = """<style>
.cs-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;margin:6px 0 14px}
.cs-card{background:var(--qt-surface);border:1px solid var(--qt-line);border-radius:12px;padding:14px 16px;color:var(--qt-ink)}
.cs-top{display:flex;justify-content:space-between;align-items:center;gap:8px;font-weight:700}
.cs-tag{font-size:.78rem;font-weight:700;padding:2px 9px;border-radius:6px;background:var(--qt-subtle);color:var(--qt-ink-2);white-space:nowrap}
.cs-ok{background:var(--qt-accent-soft);color:var(--qt-accent-ink)}.cs-no{background:var(--qt-warn-soft);color:var(--qt-warn)}
.cs-stop{border-color:var(--qt-warn);background:var(--qt-warn-soft)}
.cs-num{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:10px 0 6px}
.cs-num span{display:block;font-size:.78rem;color:var(--qt-ink-2)}.cs-num b{font-size:1.06rem;font-variant-numeric:tabular-nums}
.cs-up{color:var(--qt-up)}.cs-dn{color:var(--qt-dn)}
.cs-card ul{margin:6px 0 0;padding-left:1.1em;font-size:.86rem;color:var(--qt-ink-2)}.cs-card li{margin:2px 0}
.cs-wrap{overflow-x:auto;border:1px solid var(--qt-line);border-radius:10px;margin:6px 0 14px;background:var(--qt-surface)}
.cs-wrap table{border-collapse:collapse;width:100%;font-size:.88rem;color:var(--qt-ink)}
.cs-wrap th{background:var(--qt-subtle);color:var(--qt-ink-2);text-align:right;font-weight:600;padding:8px 10px;white-space:nowrap}
.cs-wrap td{border-top:1px solid var(--qt-line);text-align:right;padding:8px 10px;white-space:nowrap;font-variant-numeric:tabular-nums}
.cs-six{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:0 18px;margin:6px 0 2px}
.cs-row{border-top:1px solid var(--qt-line);padding:7px 0;font-size:.86rem;line-height:1.5;font-variant-numeric:tabular-nums}
.cs-row small{display:block;color:var(--qt-ink-2);font-size:.8rem}
.cs-foot{color:var(--qt-ink-2);font-size:.8rem;line-height:1.55;margin-top:6px}
.cs-wrap th:first-child,.cs-wrap td:first-child{text-align:left}
</style>"""


# ---------------------------------------------------------------- 讀取
def _get(name: str):
    with requests.get(BASE + name, timeout=(4, 15), stream=True, headers={"User-Agent": "stock-analyzer"}) as r:
        r.raise_for_status()
        out = bytearray()
        for block in r.iter_content(65536):
            out += block
            if len(out) > MAX_BYTES:
                raise ValueError("file too large")
    return json.loads(out.decode("utf-8"))


def valid(d) -> bool:
    """欄位不齊或版本不符就不顯示，改標待核對。"""
    try:
        return (d["schema"] == 1 and set(d["strategies"]) == set(classic.STRATEGIES) and bool(date.fromisoformat(d["data_date"]))
                and all({"stats", "segments", "trades", "verdict", "curve", "live"} <= set(s) for s in d["strategies"].values())
                and {"bench", "equal", "coverage", "control", "window"} <= set(d))
    except Exception:
        return False


@st.cache_data(ttl=600, show_spinner=False)
def load():
    d = _get("latest.json")
    if not valid(d):
        raise ValueError("unexpected format")
    return d


@st.cache_data(ttl=300, show_spinner=False)
def load_control():
    """手動停止狀態另外讀一次：行情抓取失敗的日子，停止仍要立即反映。"""
    ev = _get("control.json")["events"]
    return bool(ev) and ev[-1]["action"] == "stop"


def ready(timeout=0.0):
    """個股頁用：背景讀取每日結果，最多等 timeout 秒，沒好就回傳 None。"""
    from concurrent.futures import wait

    import market_live as ml
    job = ml.background_jobs().submit("classic", load)
    wait([job], timeout=timeout)
    try:
        return ml._ready(job)
    except Exception:
        return None


# ---------------------------------------------------------------- 個股頁
def stock_status(d, code, frame=None, now=None):
    """這檔的六策略現況。優先用每日結果；清單外的股票用個股頁的日線現算。興櫃、可轉債、槓桿 ETF、已下市不算。"""
    from .classic_job import SKIP, closed_only, continuous
    c = policy.bare(code)
    if not c or c in SKIP or c in policy.EMERGING or policy.no_diagnosis_text(c):
        return None
    got = ((d or {}).get("stocks") or {}).get(c)
    if got or frame is None:
        return got
    f = classic.prepare(frame)
    f = continuous(closed_only(f, now or datetime.now(TAIPEI)))[0] if f is not None else None
    return classic.status(f) if f is not None and len(f) >= classic.MIN_BARS else None


def stock_html(d, x, now) -> str:
    """個股頁的六策略摘要：只列條件與現況，不改變主結論與主防守價。"""
    if not x:
        return ""
    late = lag(x["day"], now)
    rows, on = [], []
    checked = {k: v["verdict"]["ok"] for k, v in ((d or {}).get("strategies") or {}).items()}
    good = [classic.STRATEGIES[k]["name"] for k in classic.STRATEGIES if checked.get(k)]
    proof = NA if not checked else f"通過的有 {'、'.join(good)}，其餘未通過" if good else "六種都未通過，只適合觀察"
    for k, info in classic.STRATEGIES.items():
        r = x["rows"][k]
        if r["state"] in ("entry", "hold"):
            on.append(info["name"])
        tag = {"entry": "cs-ok", "exit": "cs-no"}.get(r["state"], "")
        rec = "這檔沒有交易紀錄" if not r["n"] else f'這檔只有 {r["n"]} 筆，太少不列勝率' if r["n"] < 10 else f'這檔 {r["n"]} 筆・勝率 {r["win"]}%・平均每筆 {r["avg"]:+.1f}%'
        stop = f'・模擬停損 {r["stop"]:,.2f}' if r["stop"] else ""
        rows.append(f'<div class="cs-row"><b>{escape(info["name"])}</b> <span class="cs-tag {tag}">{classic.STATE[r["state"]]}</span>'
                    f'<small>{escape(r["level"])}{stop}</small><small>{rec}</small></div>')
    head = f'符合 {len(on)} 種{"：" + "、".join(on) if on else ""}'
    return (f'{CSS}<section class="cs-card" aria-label="六種經典策略" style="margin:8px 0"><b>六種經典策略・{escape(head)}</b><div class="cs-foot" style="margin:2px 0 6px">2 年回測驗證：{proof}</div><div class="cs-six">{"".join(rows)}</div>'
            f'<div class="cs-foot">{escape(x["day"])} 收盤{f"（★落後 {late} 個交易日）" if late else ""}，績效從 {escape(x["start"])} 起算、已扣成本，單檔筆數少、僅供參考。'
            '六種策略的停損是各自規則算出的模擬值；要不要進場與防守價，一律以上方主結論與主防守價為準。每種策略的白話解說在「量化 › 經典策略 › 策略解說」。</div></section>')


# ---------------------------------------------------------------- 顯示
def pct(v, sign=True) -> str:
    return NA if v is None else f"{v:+.1f}%" if sign else f"{v:.1f}%"


def _cls(v) -> str:
    return "" if not v else "cs-up" if v > 0 else "cs-dn"


def _colored(v) -> str:
    return f'<b class="{_cls(v)}">{pct(v)}</b>'


def table(head, rows) -> str:
    """rows 內的字串一律先跳脫；要上色的欄位傳 (數值, "pct")。"""
    def cell(x):
        if isinstance(x, tuple):
            return f'<td>{_colored(x[0])}</td>'
        return f"<td>{escape(NA if x is None else str(x))}</td>"
    body = "".join("<tr>" + "".join(cell(x) for x in r) + "</tr>" for r in rows)
    return f'<div class="cs-wrap" tabindex="0"><table><thead><tr>{"".join(f"<th>{escape(h)}</th>" for h in head)}</tr></thead><tbody>{body}</tbody></table></div>'


def card(key: str, s: dict) -> str:
    info, st_, t, v = classic.STRATEGIES[key], s["stats"], s["trades"], s["verdict"]
    tag = '<span class="cs-tag cs-ok">通過驗證</span>' if v["ok"] else '<span class="cs-tag cs-no">未通過驗證</span>'
    checks = "".join(f'<li>{"✓" if c["ok"] else "✕"} {escape(c["text"])}</li>' for c in v["checks"])
    win = NA if t["win"] is None else f'{t["win"]:.0f}%（{t["n"]} 筆）'
    day = next((x["stop"] for x in s.get("starts") or [] if x["stop"]), None) if s.get("halted") else None
    halt = f'<li>⚠️ {escape(day or "期間")} 觸發緊急停止，之後都是空手</li>' if s.get("halted") else ""
    return (f'<div class="cs-card"><div class="cs-top"><span>{info["icon"]} {escape(info["name"])}</span>{tag}</div>'
            f'<div class="cs-num"><div><span>2 年報酬</span>{_colored(st_["ret"])}</div><div><span>最大回撤</span><b>{pct(st_["mdd"], False)}</b></div>'
            f'<div><span>勝率</span><b style="font-size:.92rem">{win}</b></div></div><ul>{checks}{halt}</ul></div>')


def lag(day: str, now: datetime) -> int:
    from . import screens28
    try:
        return screens28.behind(date.fromisoformat(day), now)
    except Exception:
        return 0


def curve_fig(d: dict, keys, dark: bool):
    import plotly.graph_objects as go
    ink, grid = ("#F0F3F6", "#252F3D") if dark else ("#14171A", "#E2E5E9")
    colors = dict(zip(classic.STRATEGIES, ("#338CED", "#E76624", "#00A888", "#D28E05", "#E24D8B", "#9887EF") if dark
                      else ("#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#6A4CE2")))   # 深淺色各一組，不用紅綠
    fig = go.Figure()
    lines = [(d["strategies"][k]["name"], d["strategies"][k]["curve"], colors[k], "solid", 2) for k in keys]
    lines += [("0050 買進持有", d["bench"]["curve"], ink, "dash", 2), ("等權買進持有", d["equal"]["curve"], "#8E99A8", "dot", 2)]
    for name, c, color, dash, w in lines:
        fig.add_trace(go.Scatter(x=[p[0] for p in c], y=[(p[1] / d["capital"] - 1) * 100 for p in c], name=name, mode="lines",
                                 line=dict(color=color, dash=dash, width=w), hovertemplate="%{y:+.1f}%<extra>" + name + "</extra>"))
    fig.update_layout(height=380, margin=dict(l=8, r=8, t=16, b=8), hovermode="x unified", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=ink), legend=dict(orientation="h", y=-.18), yaxis=dict(ticksuffix="%", gridcolor=grid, zerolinecolor=grid),
                      xaxis=dict(gridcolor=grid))
    return fig


def _tab_plan(d, stopped, late=0):
    st.caption(f"依 {d['data_date']} 收盤排出下一個交易日開盤的模擬計畫。六個策略各用 100 萬模擬資金，互不相干。這是條件檢核，不是買賣建議。")
    if stopped:
        st.error("🛑 緊急停止中：不列出新進場計畫。既有模擬部位排在下一個交易日開盤出場。")
    if late:
        st.warning(f"{NA}：資料慢 {late} 個交易日，這份計畫已經過期，不列出進場名單。")
    passed = [s["name"] for s in d["strategies"].values() if s["verdict"]["ok"]]
    if not passed:
        st.info("六種策略目前都沒有通過 2 年回測驗證。以下只是模擬紀錄，用來觀察，不適合照著做。")
    buys, outs, holds, seen = [], [], [], {}
    for k, s in d["strategies"].items():
        lv = s["live"]
        if not stopped and not late and not lv["halted"]:
            for x in lv["plan"]:
                buys.append([f'{x["code"]} {x["name"]}', s["name"], "通過" if s["verdict"]["ok"] else "未通過", f'{x["close"]:,.2f}', f'{x["stop"]:,.2f}',
                             "—" if x["target"] is None else f'{x["target"]:,.2f}', f'{x["shares"]:,}', f'{(x["close"] - x["stop"]) * x["shares"]:,.0f}'])
                seen.setdefault(f'{x["code"]} {x["name"]}', []).append(s["name"])
        for h in lv["holdings"]:
            row = [f'{h["code"]} {h["name"]}', s["name"], h["entry"], f'{h["entry_px"]:,.2f}', f'{h["close"]:,.2f}' + ("（★沿用舊收盤）" if h.get("late") else ""), (h["pct"],), f'{h["stop"]:,.2f}']
            (outs if h["out"] or stopped else holds).append(row + [h["out"] or "緊急停止"] if h["out"] or stopped else row)
    if not stopped and not late:
        st.markdown(f"##### 下一個交易日的模擬進場（{len(buys)} 筆）")
        many = [f"{k}（{'、'.join(v)}）" for k, v in seen.items() if len(v) > 1]
        if many:
            st.caption("多個策略同時出現：" + "；".join(many))
        st.markdown(table(["股票", "策略", "策略驗證", "收盤", "停損參考", "目標", "股數", "打到停損約虧（元）"], buys) if buys else "今天沒有任何策略出現進場條件。", unsafe_allow_html=True)
    if outs:
        st.markdown(f"##### 下一個交易日的模擬出場（{len(outs)} 筆）")
        st.markdown(table(["股票", "策略", "進場日", "進場價", "收盤", "損益", "停損", "原因"], outs), unsafe_allow_html=True)
    st.markdown(f"##### 目前模擬持股（{len(holds)} 筆）")
    st.markdown(table(["股票", "策略", "進場日", "進場價", "收盤", "損益", "停損"], holds) if holds else "目前沒有模擬持股。", unsafe_allow_html=True)
    st.markdown(f"##### 每日模擬帳戶（{d['live_start']} 起算）")
    if date.fromisoformat(d["data_date"]) < date.fromisoformat(d["live_start"]):
        st.info(f"模擬從 {d['live_start']} 開盤開始，當天收盤後會出現第一筆紀錄。")
    st.caption("逐日記帳：寫下的成交與淨值不會重算，之後增減清單或修改規則都不影響過去的紀錄。")
    rows = []
    for s in d["strategies"].values():
        lv = s["live"]
        state = f"緊急停止（{lv['why']}）" if lv["halted"] else "熔斷中，暫停進場" if lv["paused"] else "執行中"
        rows.append([s["name"], state, f'{lv["equity"]:,}', (lv["ret"],), lv["days"], lv["trade_count"]])
    st.markdown(table(["策略", "狀態", "淨值（元）", "報酬", "交易日數", "已結束筆數"], rows), unsafe_allow_html=True)
    if not late and not stopped:
        _signals(d)


def _signals(d):
    """全部股票 × 六策略：哪些今天剛符合、哪些條件持續中。"""
    stocks = d.get("stocks") or {}
    if not stocks:
        return
    names = {c: n for c, _, n, *_ in policy.WATCHLIST}
    st.markdown("##### 全部股票的六策略狀態")
    st.caption("這裡列出所有符合條件的股票，不受模擬帳戶的部位上限影響。點「個股檢視」或台股診斷可看單檔細節。")
    c1, c2 = st.columns(2)
    key = c1.selectbox("策略", ["六種合計", *classic.STRATEGIES], format_func=lambda k: k if k == "六種合計" else classic.STRATEGIES[k]["name"], key="classic_sig")
    want = c2.selectbox("狀態", ["entry", "hold", "exit"], format_func=classic.STATE.get, key="classic_sig_state")
    rows = []
    for c, x in stocks.items():
        hit = [k for k in ([key] if key in classic.STRATEGIES else classic.STRATEGIES) if x["rows"][k]["state"] == want]
        if hit:
            rows.append([f"{c} {names.get(c, '')}", x["day"][5:], f'{x["close"]:,.2f}', len(hit), "、".join(classic.STRATEGIES[k]["name"] for k in hit)])
    rows.sort(key=lambda r: (-r[3], r[0]))
    st.markdown(table(["股票", "資料日", "收盤", "符合數", "策略"], rows) if rows else "目前沒有股票符合。", unsafe_allow_html=True)


def _tab_backtest(d, dark):
    a, b = d["window"]
    passed = [s["name"] for s in d["strategies"].values() if s["verdict"]["ok"]]
    st.markdown(f"**{a} ～ {b}，{'通過驗證：' + '、'.join(passed) if passed else '六種策略都沒有通過驗證'}。** "
                f"同期間 0050 買進持有 {pct(d['bench']['stats']['ret'])}，同一批股票等權買進持有 {pct(d['equal']['stats']['ret'])}。")
    st.markdown('<div class="cs-grid">' + "".join(card(k, d["strategies"][k]) for k in classic.STRATEGIES) + "</div>", unsafe_allow_html=True)
    names = {d["strategies"][k]["name"]: k for k in classic.STRATEGIES}
    pick = st.multiselect("淨值走勢要比較哪些策略", list(names), default=list(names), key="classic_pick")
    st.plotly_chart(curve_fig(d, [names[n] for n in pick], dark), width="stretch", theme=None, config={"displayModeBar": False}, key="classic_curve")
    st.markdown("##### 分段表現（60／20／20）")
    rows = [[s["name"], *[(g["ret"],) for g in s["segments"]], (s["stats"]["ret"],), pct(s["stats"]["mdd"], False), s["stats"]["sharpe"], s["trades"]["pf"],
             None if s["trades"]["avg"] is None else f'{s["trades"]["avg"]:+.2f}%', None if s["trades"]["hold"] is None else f'{s["trades"]["hold"]:.0f} 天', pct(s["exposure"], False), s["halt_count"]]
            for s in d["strategies"].values()]
    bench = d["bench"]
    rows.append(["0050 買進持有", *[(g["ret"],) for g in bench["segments"]], (bench["stats"]["ret"],), pct(bench["stats"]["mdd"], False), bench["stats"]["sharpe"], "—", "—", "—", "100.0%", "—"])
    st.markdown(table(["策略", "前 60%", "中 20%", "後 20%", "全期", "最大回撤", "夏普", "獲利因子", "平均每筆", "平均持有", "平均持股水位", "熔斷次數"], rows), unsafe_allow_html=True)
    if all(s.get("starts") for s in d["strategies"].values()):
        first = next(iter(d["strategies"].values()))["starts"]
        st.markdown("##### 換個起始日，結果差多少")
        st.caption("緊急停止後不會自動恢復，所以早早停止的策略等於沒測到後面的行情。這裡從四個不同日期各重跑一次，規則完全相同。括號是觸發緊急停止的日期。")
        rows = [[s["name"]] + [f'{pct(x["ret"])}' + (f'（{x["stop"][2:]} 停）' if x["stop"] else "") for x in s["starts"]] for s in d["strategies"].values()]
        rows.append(["0050 買進持有"] + [pct(x["bench"]) for x in first])
        st.markdown(table(["策略"] + [f'{x["start"]} 起' for x in first], rows), unsafe_allow_html=True)
        st.markdown("##### 獲利是不是只靠少數幾筆")
        rows = [[s["name"], x["start"] + " 起", pct(x["ret"]), "—" if x["best"]["share"] is None else f'{x["best"]["share"]:.0f}%', "、".join(x["best"]["rows"]) or "—"]
                for s in d["strategies"].values() for x in s["starts"][:2] if x.get("best")]
        st.markdown(table(["策略", "起始日", "報酬", "最大 3 筆占淨利", "最大 3 筆"], rows), unsafe_allow_html=True)
        st.caption("占比很高代表成績靠少數幾檔大漲；沒押中那幾檔，結果會完全不同。占比超過 100% 表示其餘交易合計是虧損。")
    k = names[st.selectbox("看哪個策略的最近 20 筆交易與熔斷紀錄", list(names), key="classic_trades")]
    s = d["strategies"][k]
    st.markdown(table(["股票", "進場日", "進場價", "出場日", "出場價", "淨報酬", "損益（元）", "原因", "持有天數"],
                      [[f'{t["code"]} {t["name"]}', t["entry"], f'{t["entry_px"]:,.2f}', t["exit"], f'{t["exit_px"]:,.2f}', (t["pct"],), f'{t["pnl"]:,}', t["reason"], t["hold"]]
                       for t in s["recent"]]) if s["recent"] else "這段期間沒有已結束的交易。", unsafe_allow_html=True)
    if s["halts"]:
        st.caption("熔斷紀錄（最近 12 次）：" + "；".join(f'{h["day"]} {h["label"]}' for h in s["halts"]))


@st.cache_data(ttl=3600, max_entries=40, show_spinner=False)
def _history(sym: str):
    import yfinance as yf
    df = classic.adjusted(yf.Ticker(sym).history(period="3y", interval="1d", auto_adjust=False))
    if classic.prepare(df) is None:
        raise ValueError("no data")
    return df


def _tab_stock():
    from .classic_job import closed_only, universe
    st.caption("看單一股票過去 2 年在六種策略下的每筆進出。這裡只算個別交易，不含帳戶的部位上限與熔斷；價格為還原權息價。")
    opts = {f"{c} {name}": sym for c, sym, name, *_ in universe()}
    label = st.selectbox("選一檔股票", list(opts), index=next((i for i, k in enumerate(opts) if k.startswith("2330 ")), 0), key="classic_stock")
    if not st.button("計算這檔的六種策略", key="classic_run", type="primary"):
        return
    try:
        with st.spinner("計算中…"):
            df = closed_only(classic.prepare(_history(opts[label])), datetime.now(TAIPEI))
            res = {k: classic.single(df, k) for k in classic.STRATEGIES}
    except Exception:
        st.warning(f"{NA}：抓不到這檔的歷史日線，請稍後再試。")
        return
    if any(v is None for v in res.values()):
        st.warning(f"{NA}：這檔歷史日線不足，無法計算。")
        return
    rows = []
    for k, r in res.items():
        t = r["stats"]
        now = "今日出現進場條件" if r["today"] else "模擬持有中" if r["holdings"] else "空手"
        rows.append([classic.STRATEGIES[k]["name"], now, t["n"], None if t["win"] is None else f'{t["win"]:.0f}%', (t["avg"],) if t["n"] else "—",
                     "—" if t["pf"] is None else f'{t["pf"]:.2f}', "樣本不足" if t["thin"] else "—"])
    st.markdown(f"**{label}**　日線到 {classic.iso(df.index[-1])}")
    st.markdown(table(["策略", "目前狀態", "交易筆數", "勝率", "平均每筆淨報酬", "獲利因子", "提醒"], rows), unsafe_allow_html=True)
    st.caption("單一股票 2 年內的交易通常不到 30 筆，勝率參考價值有限。能不能進場與防守價，仍以個股頁的主結論為準。")


def _tab_guide(d):
    """白話解說：先講共通觀念，再一次看一種策略。"""
    from . import classic_guide as cg
    names = {v["name"]: k for k, v in classic.STRATEGIES.items()}
    st.markdown(cg.CSS + table(["策略", "類型", "一句話"], [[v["name"], cg.GUIDE[k]["kind"], cg.GUIDE[k]["one"]] for k, v in classic.STRATEGIES.items()])
                .replace('class="cs-wrap"', 'class="cs-wrap cs-guide"') + "<style>.cs-guide td{white-space:normal;text-align:left}.cs-guide td:first-child{white-space:nowrap}.cs-guide th{text-align:left}</style>",
                unsafe_allow_html=True)
    pick = st.radio("選一種策略看詳細解說", list(names), horizontal=True, key="classic_guide")
    st.markdown(cg.html(names[pick], d), unsafe_allow_html=True)
    with st.expander("看策略前，先懂這些共通觀念", expanded=False):
        st.markdown(cg.BASICS)
    st.caption("解說只幫助理解規則，不是買賣建議。能不能進場與防守價，以個股頁的主結論為準。")


def _tab_rules(d):
    st.markdown("##### 六種策略的固定規則（看回測前就訂好，不依結果調整）")
    st.markdown(table(["策略", "進場", "出場", "停損"], [[v["name"], v["entry"], v["exit"], v["stop"]] for v in classic.STRATEGIES.values()])
                .replace('class="cs-wrap"', 'class="cs-wrap cs-rules"'), unsafe_allow_html=True)
    st.markdown("<style>.cs-rules td{white-space:normal;text-align:left;min-width:9em}.cs-rules th{text-align:left}</style>", unsafe_allow_html=True)
    L = classic.LIMITS
    st.markdown(f"""##### 部位、停損與緊急停止

- **單筆風險**：打到停損最多虧帳戶的 {L['risk']:.0%}；單檔部位最多 {L['position']:.0%}。
- **分散**：最多 {L['slots']} 檔、同族群最多 {L['group']:.0%}、總持股最多 {L['exposure']:.0%}，至少留 {1 - L['exposure']:.0%} 現金。
- **熔斷**：單日回撤 2% 隔天不進場；單週 5% 本週不進場；單月 8% 本月不進場。
- **緊急停止**：自高點回撤 15%，下一個交易日開盤全部出場，而且**不會自動恢復**。
- **成交**：收盤出訊號、隔天開盤成交；買進當天不賣（不當沖）；漲停鎖死買不到、跌停鎖死賣不掉。
- **成本**：手續費 0.1425%（買賣各一次）、證交稅 0.3%（ETF 0.1%）、滑價 0.1%。只做多，零融資融券。""")
    cov = (d or {}).get("coverage") or {}
    st.markdown("##### 這個回測的限制\n\n- **清單是現在挑的**：這批股票多半是近年表現好的，回測結果會偏樂觀。已下市股票不在內。\n"
                "- 日線看不出盤中先碰到停損還是目標；同一天都碰到時，一律當成先停損。\n- 2 年只涵蓋一段行情，換一種市況結果可能不同。過去績效不代表未來。"
                + (f"\n- 本次使用 {cov['used']}／{cov['wanted']} 檔。" + (f"{NA}（抓不到日線）：{'、'.join(cov['missing'])}。" if cov["missing"] else "")
                   + (f"最新一天缺資料：{'、'.join(cov['behind'])}。" if cov["behind"] else "")
                   + (f"\n- 單日變動超過 11% 視為價格不連續（興櫃時期、剛掛牌或未還原），只採用之後的日線：{'、'.join(cov['trimmed'])}。" if cov.get("trimmed") else "") if cov else ""))


def render(dark: bool | None = None) -> None:
    if dark is None:
        theme = str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        dark = bool(re.search("深色|曜石|Muse", theme))
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown("### 🧪 經典策略自動分析\n\n六種經典策略每個交易日收盤後自動執行：回測近 2 年、更新模擬帳戶、排出下一個交易日的模擬計畫。**全部是模擬，不接券商、不會下單。**")
    try:
        d = load()
    except Exception:
        d = None
    try:
        remote_stop = load_control()
    except Exception:
        remote_stop = bool(d and d["control"]["stopped"])
    late_days = lag(d["data_date"], datetime.now(TAIPEI)) if d else 0
    c1, c2 = st.columns([3, 1.2], vertical_alignment="center")
    local = c2.toggle("🛑 緊急停止", key="classic_stop", help="立刻在你的畫面停用所有進場計畫。要停掉每日排程本身，請用下方的 GitHub 開關。")
    stopped = remote_stop or local
    with c1:
        if d is None:
            st.warning(f"{NA}：讀不到每日結果。可能是排程還沒跑完，請稍後重新整理。")
        else:
            late = f"・⚠️ 資料慢 {late_days} 個交易日" if late_days else ""
            st.caption(f"資料日 {d['data_date']}（產生於 {d['generated_at'][:16].replace('T', ' ')}）{late}｜{d['coverage']['used']}／{d['coverage']['wanted']} 檔")
    if stopped:
        where = "每日排程已由站長緊急停止。" if remote_stop else "你已在這個畫面按下緊急停止（只影響你自己）。"
        st.markdown(f'<div class="cs-card cs-stop">🛑 <b>緊急停止中</b>　{where}</div>', unsafe_allow_html=True)
    tabs = st.tabs(["今日計畫", "策略解說", "2 年回測", "個股檢視", "規則與限制"])
    with tabs[0]:
        if d:
            _tab_plan(d, stopped, late_days)
    with tabs[1]:
        _tab_guide(d)
    with tabs[2]:
        if d:
            _tab_backtest(d, dark)
    with tabs[3]:
        _tab_stock()
    with tabs[4]:
        _tab_rules(d)
        with st.expander("站長專用：停止或恢復每日排程"):
            st.markdown(f"到 [GitHub 的每日排程頁]({ACTIONS})，按 **Run workflow**，選 `stop` 緊急停止、`resume` 恢復、`run` 立即重跑。只有這個網站的 GitHub 擁有者能操作。")
