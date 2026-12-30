"""R18.0：量化 › 均線盯盤。台指與台股的長均線碰線觀察；那斯達克與比特幣只觀看對台股開盤的影響。

- 判斷規則在 touch_rules.js（取自 MIT 授權的 ma-touch-monitor，邏輯未改），在瀏覽器裡把同一段行情從頭走一遍，不需要資料庫。
- 只觀察、不下單，也不接微台模擬或任何自動進場：589 天回測沒有比隨機進場好。
- 只看做多方向；跌破均線時寫「不進場、守防守價」。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

from . import paper as P, policy
from .classic_page import CSS, NA, table
from .paper_page import TAIPEI

REFRESH_REVISION = "11120-r180"

NEED = 266
TABS = ["台指", "個股", "海外影響", "回測與規則"]
POINTS = dict(touch=30, cross=20, reject=50, back=20, invalidate=100, closeAbove=50, reset=200, resetAbove=100, near=80, nearRearm=120, stopNear=30, runaway=150)
INDEX_RANGE = 108.0      # 訂規則時加權 5 分 K 的平均高低差（點）：個股用同樣的倍數換算
FLIP_NOTE = "過去 554 次只有 45% 走到目標，55% 先跌回，平均每次虧 9 點；不要拿來當進場依據。"
# 2024-07-29～2026-12-29 共 589 天加權 5 分 K。先訂規則再跑：訊號後下一個報價進場、守型態低點、最多抱一個交易日，每次扣 5.6 點成本。
TOUCH_TEST = [("前 60%", 53, 26, 18.1), ("中 20%", 20, 35, 29.1), ("後 20%", 18, 17, 61.4), ("全部", 91, 26, 29.1), ("隨機進場（對照）", 91, None, 25.5)]
# 2025-01-02～2026-12-29：海外從台股前一天收盤到當天 09:00 的漲跌，對照台股官方 5 分 K。
OVERSEAS = {
    "nq": dict(name="那斯達克期貨", sym="NQ=F", unit="點", n=480, gap=.80, after=-.01, big="1%", up=(98, 96, 1.76, -.15), dn=(79, 96, -1.78, -.08), th=1.0),
    "btc": dict(name="比特幣", sym="BTC-USD", unit="美元", n=479, gap=.45, after=.04, big="2%", up=(82, 82, 1.04, -.09), dn=(82, 74, -1.07, -.18), th=2.0),
}


# ---------------------------------------------------------------- 資料
def index_bars(days: list, keep: int = 14) -> list:
    """官方加權 5 分 K（[日期, 54×開高低收]）→ [[秒, 開, 高, 低, 收]]，缺的那根直接略過。"""
    out = []
    for day, v in days[-keep:]:
        start = datetime.fromisoformat(day).replace(hour=9, tzinfo=TAIPEI)
        for i in range(P.BARS):
            q = v[i * 4:i * 4 + 4]
            if len(q) == 4 and all(x is not None for x in q):
                out.append([int((start + timedelta(minutes=5 * i)).timestamp()), *q])
    return out


def frame_bars(frame) -> list:
    """Yahoo 5 分 K → 同樣格式；數字不完整或高低不合理的那根不用。"""
    if frame is None or getattr(frame, "empty", True) or getattr(frame.index, "tz", None) is None:
        return []
    out = {}
    for ts, r in frame.iterrows():
        try:
            q = [float(r[k]) for k in ("Open", "High", "Low", "Close")]
        except (KeyError, TypeError, ValueError):
            continue
        if all(0 < x < float("inf") for x in q) and q[2] <= min(q) and q[1] >= max(q):
            out[int(ts.timestamp())] = [round(x, 4) for x in q]
    return [[t, *out[t]] for t in sorted(out)]


@st.cache_data(ttl=60, max_entries=48, show_spinner=False)
def fetch(symbol: str) -> list:
    try:
        import yfinance as yf
        return frame_bars(yf.Ticker(symbol).history(period="1mo", interval="5m", auto_adjust=False, timeout=8))
    except Exception:
        return []


def tick(price: float) -> float:
    return next((t for top, t in ((10, .01), (50, .05), (100, .1), (500, .5), (1000, 1.0)) if price < top), 5.0)


def stock_params(bars: list) -> dict | None:
    """台指的點數門檻，依這檔自己的 5 分 K 平均高低差等比例換算；最少一檔。"""
    use = bars[-540:]
    if not use:
        return None
    avg = sum(b[2] - b[3] for b in use) / len(use)
    t = tick(use[-1][4])
    return {k: round(max(v / INDEX_RANGE * avg, t * (2 if v >= 50 else 1)), 4) for k, v in POINTS.items()}


def stale(bars: list, now: datetime, always_open: bool = False) -> bool:
    if not bars:
        return False
    age = now.timestamp() - bars[-1][0]
    m = now.hour * 60 + now.minute
    open_now = always_open or (now.weekday() < 5 and 585 <= m <= 810)
    return age > (45 * 60 if open_now else 5 * 86400)


def since_close(bars: list, now: datetime) -> tuple[float, datetime] | None:
    """海外商品從最近一個台股平日 13:30 到最新一根的漲跌幅（%）。"""
    if not bars:
        return None
    close = now.replace(hour=13, minute=30, second=0, microsecond=0)
    while close.timestamp() > bars[-1][0] or close.weekday() > 4:      # 報價有延遲：最新一根還沒到收盤，就用前一天
        close -= timedelta(days=1)
    cut = close.timestamp()
    before = [b for b in bars if b[0] + 300 <= cut and cut - b[0] <= 4 * 3600]
    if not before:
        return None
    return (bars[-1][4] / before[-1][4] - 1) * 100, close


# ---------------------------------------------------------------- 畫面
def view_html(**data) -> str:
    here = Path(__file__).parent
    common = here.joinpath("paper_view.html").read_text(encoding="utf-8").split("<!-- views -->")[0].replace("微台模擬｜回測與重播", "均線盯盤")
    body = here.joinpath("touch_view.html").read_text(encoding="utf-8")
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return common + body.replace("__RULES__", here.joinpath("touch_rules.js").read_text(encoding="utf-8")).replace("__DATA__", text)


def _show(bars, dark, *, name, unit, dp, judge, params=None, index=False, note="", alert=None, always_open=False):
    if not bars:
        st.warning(f"{NA}：暫時讀不到 {name} 的 5 分 K，沒有資料就不判斷。")
        return
    html = view_html(bars=bars[-1100:], dark=bool(dark), name=name, unit=unit, dp=dp, judge=judge, params=params or POINTS, index=index, note=note,
                     alert=alert or None, show=216 if judge else 288, flipnote=FLIP_NOTE, stale=stale(bars, datetime.now(TAIPEI), always_open))
    st.iframe(html, height="content")


def _alert(key: str, dp: int):
    v = st.number_input("到價提醒（選填）", min_value=0.0, value=0.0, step=10.0 ** -dp, format=f"%.{dp}f", key=key,
                        help="這個頁面開著時，今天碰到這個價位就會標出來。關掉頁面不會通知，本站沒有手機推播。")
    return v or None


@st.fragment(run_every="60s")
def _tab_index(dark):
    from .paper_page import load, load_today
    try:
        days = load()[1]
    except Exception:
        days = []
    extra = [x for x in load_today() if not days or x[0] > days[-1][0]]
    box, alert = st.container(), _alert("touch_alert_ix", 0)
    with box:
        _show(index_bars(days + extra), dark, name="加權指數（代替台指期）", unit=" 點", dp=0, judge=True, index=True,
              note="只有日盤" + ("，今天為 Yahoo 延遲行情" if extra else ""), alert=alert)


@st.fragment(run_every="60s")
def _tab_stock(dark):
    items = {f"{c} {n}": s for c, s, n, _, k in policy.WATCHLIST if k != "興櫃"}
    names = list(items)
    now = str(st.session_state.get("selected_tw_ticker") or "")
    pick = st.selectbox("選一檔股票", names, index=next((i for i, x in enumerate(names) if items[x] == now), next((i for i, x in enumerate(names) if x.startswith("2330 ")), 0)), key="touch_stock")
    bars = fetch(items[pick])
    dp = 2 if not bars or bars[-1][4] < 100 else 1 if bars[-1][4] < 1000 else 0
    box, alert = st.container(), _alert("touch_alert_" + pick.split()[0], dp)
    with box:
        _show(bars, dark, name=pick, unit=" 元", dp=dp, judge=True, params=stock_params(bars), note="Yahoo 5 分 K，盤中約延遲 20 分鐘", alert=alert)
    st.caption(f"{NA}：個股的門檻是依波動從台指換算，還沒有回測過。要不要進場與防守價，一律以個股頁的主結論為準。")


@st.fragment(run_every="60s")
def _tab_overseas(dark):
    now = datetime.now(TAIPEI)
    st.markdown("**那斯達克與比特幣只拿來看對台股開盤的影響，不下單、也不給進出場訊號。**")
    for key, o in OVERSEAS.items():
        bars = fetch(o["sym"])
        got = since_close(bars, now)
        if got:
            v, close = got
            side = o["up"] if v > 0 else o["dn"]
            text = f"從台股 {close:%m/%d} 13:30 到現在 **{v:+.2f}%**。"
            text += (f"過去這麼大的變動有 {side[0]} 次，台股 {side[1]}% 同方向跳空，平均 {side[2]:+.2f}%；但 09:30 之後到收盤平均只有 {side[3]:+.2f}%。" if abs(v) >= o["th"]
                     else f"還不到 {o['big']}，過去對台股開盤的影響有限。")
            st.markdown(f"**{o['name']}**　{text}")
        else:
            st.markdown(f"**{o['name']}**　{NA}：缺少台股收盤時的報價，無法計算變化。")
        _show(bars, dark, name=o["name"], unit=" " + o["unit"], dp=0, judge=False, note="延遲約 10 分鐘" if key == "nq" else "", always_open=key == "btc")


def _tab_rules():
    st.markdown("#### 碰線守住，有沒有比較會漲？沒有證據\n\n589 天的加權 5 分 K 測下來，每次平均賺 29 點，但**隨便挑時間進場也有 25 點**，只贏過 55% 的隨機組合。因此它只當盯盤工具，**沒有接到微台模擬或任何自動進場**。")
    st.markdown(table(["期間", "次數", "勝率", "平均點數"], [[a, n, "—" if w is None else f"{w}%", f"{v:+.1f}"] for a, n, w, v in TOUCH_TEST]), unsafe_allow_html=True)
    st.caption("訊號後的下一個報價進場、守型態低點、最多抱一個交易日，每次扣 5.6 點成本。用的是加權指數日盤，不是台指期成交價，也沒有夜盤。")
    st.markdown("#### 那斯達克決定開高開低，不決定盤中\n\n關聯度 1 代表完全同步，0 代表沒有關係。")
    st.markdown(table(["市場", "開盤跳空", "09:30 後", "大漲同向", "大跌同向"],
           [[o["name"], f"{o['gap']:.2f}", f"{o['after']:.2f}", f"{o['up'][1]}%（{o['up'][0]} 次）", f"{o['dn'][1]}%（{o['dn'][0]} 次）"] for o in OVERSEAS.values()]), unsafe_allow_html=True)
    st.caption("2025-01-02～2026-12-29。大漲大跌：那斯達克 1% 以上、比特幣 2% 以上。比特幣扣掉那斯達克的影響後，和台股跳空的關聯只剩 0.04。過去不代表未來。")
    st.markdown("""#### 規則

1. 均線是 5 分 K 的 266 根平均，加權日盤約 5 個交易日。
2. 價格回到均線上方 30 點內，開始觀察。
3. 沒跌破並回升到均線上方 50 點，或跌破後 15 分鐘內站回 20 點，記為「碰線後守住」。
4. 跌破均線 100 點，或連續兩根收盤低於均線 50 點，就算失效，不進場。
5. 一輪結束後，價格要先回到均線上方 200 點，才會重新觀察。

個股把這些點數依自己的波動等比例換算。

#### 沒有放進來的功能

- **做空訊號**：本站不建議做空。
- **手機推播**：需要自己的伺服器與金鑰，本站沒有。
- **選擇權隱含波動與價差提醒**：缺少可以穩定取得的官方即時來源。

判斷規則取自開源專案 [ma-touch-monitor](https://github.com/l1944tw-ian/ma-touch-monitor)（MIT 授權）。""")


def render(dark: bool | None = None) -> None:
    import re
    if dark is None:
        theme = str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        dark = bool(re.search("深色|曜石|Muse", theme))
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown("### 📏 均線盯盤\n\n看價格回到長均線時守不守得住。**只觀察、不下單**，也不是買賣建議。")
    tab = st.segmented_control("均線盯盤分頁", TABS, default=TABS[0], key="touch_tab", label_visibility="collapsed") or TABS[0]
    if tab == TABS[0]:
        _tab_index(dark)
    elif tab == TABS[1]:
        _tab_stock(dark)
    elif tab == TABS[2]:
        _tab_overseas(dark)
    else:
        _tab_rules()
