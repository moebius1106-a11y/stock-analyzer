"""V10.27 tradermonty 78 項交易工具鏈實戰模組（手機優先 RWD・零放空零當沖純分析版）.

核心整合技能（來自 tradermonty/claude-trading-skills）：
1. exposure-coach + market-top-detector + ftd-detector + pre-trade-discipline-gate：
   四合一市場曝險總教練、IBD 出貨日與跟進日偵測、下單前 6 項紀律閘門。
2. exit-manager：系統化現股波段分批防守、移動保護線與 00631L 反彈調節紀律檢核。
3. volatility-target-sizer：20/60 日年化實現波動率目標權重上限與無交易緩衝帶（不試算個人總資金）。
4. vcp-intraday-entry：5 分 K 盤中 VCP 樞紐價與相對量能純結構檢核（純觀察，絕非當沖建議）。
5. dividend-growth-ranker：高股息與低波動防禦領息標的 0~100 綜合評分排行。

硬性安全紅線：
- 不建議做空、不建議放空、不建議當沖、零槓桿；純粹提供量化分析建議，非投資建議。
- 台股紅漲綠跌；R10 解禁 3443/3037/3374/5274/76101/00631L，2314 已下市不給買賣點。
- 資料品管（data-quality-checker）：所有數據即時連線，缺失一律標註 ★待核對，絕不捏造。
"""

from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

TAIPEI_TZ = timezone(timedelta(hours=8))
REFRESH_REVISION = "11120-r162"

from desk_ui import policy as _policy

# R10：解禁 3443／3037／3374／5274／76101／00631L；只剩已下市代號不給買賣點
RESTRICTED_CODES = set(_policy.PERMANENT_BAN)
ISOLATED_CODES = set(_policy.BLOCKED_CODES)

DIVIDEND_DEFENSE_UNIVERSE: list[tuple[str, str]] = [
    ("2603.TW", "2603 長榮"),
    ("1303.TW", "1303 南亞"),
    ("2412.TW", "2412 中華電"),
    ("2881.TW", "2881 富邦金"),
    ("2891.TW", "2891 中信金"),
    ("2301.TW", "2301 光寶科"),
    ("2357.TW", "2357 華碩"),
    ("2002.TW", "2002 中鋼"),
    ("1101.TW", "1101 台泥"),
    ("0056.TW", "0056 元大高股息"),
    ("00878.TW", "00878 國泰永續高股息"),
    ("00919.TW", "00919 群益台灣精選高息"),
]


def _safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None:
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _normalize_sym(raw: str) -> tuple[str, str, bool]:
    s = (raw or "").strip().upper()
    if not s:
        return "2330.TW", "2330", True
    if s.endswith(".TW") or s.endswith(".TWO"):
        return s, s.split(".")[0], True
    if s[0].isdigit():
        return f"{s}.TW", s, True
    return s, s, False


def _inject_tm_mobile_css() -> None:
    st.markdown(
        """
        <style>
        .tm-disclaimer {
            background: rgba(161, 92, 7, 0.09);
            border: 1px solid rgba(161, 92, 7, 0.32);
            border-radius: 10px;
            padding: 0.7rem 0.9rem;
            font-size: 0.84rem;
            line-height: 1.55;
            margin-bottom: 0.75rem;
            word-break: break-word;
        }
        .tm-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
            gap: 0.6rem;
            width: 100%;
            margin-bottom: 0.75rem;
            box-sizing: border-box;
        }
        .tm-card {
            background: var(--qt-surface, rgba(128, 128, 128, 0.06));
            border: 1px solid var(--qt-line, rgba(128, 128, 128, 0.22));
            border-radius: 10px;
            padding: 0.75rem 0.9rem;
            min-width: 0;
            box-sizing: border-box;
            word-break: break-word;
            box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
        }
        .tm-title {
            font-size: 0.78rem;
            opacity: 0.82;
            font-weight: 600;
            margin-bottom: 0.2rem;
        }
        .tm-val {
            font-size: 1.18rem;
            font-weight: 700;
            font-family: "JetBrains Mono", ui-monospace, monospace;
            font-variant-numeric: tabular-nums;
            line-height: 1.25;
            margin-bottom: 0.15rem;
        }
        .tm-sub {
            font-size: 0.76rem;
            opacity: 0.85;
            line-height: 1.35;
        }
        .tm-box {
            background: var(--qt-subtle, rgba(128, 128, 128, 0.05));
            border: 1px solid var(--qt-line, rgba(128, 128, 128, 0.22));
            border-left: 3px solid #0F5C6E;
            border-radius: 10px;
            padding: 0.8rem 0.95rem;
            margin-bottom: 0.65rem;
            font-size: 0.88rem;
            line-height: 1.6;
            word-break: break-word;
        }
        .tm-box-red { border-left-color: #ef4444; }
        .tm-box-green { border-left-color: #22c55e; }
        .tm-up { color: #ef4444 !important; font-weight: 700; }
        .tm-dn { color: #22c55e !important; font-weight: 700; }
        @media (max-width: 768px) {
            .tm-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                gap: 0.42rem !important;
            }
            .tm-card { padding: 0.58rem 0.62rem !important; }
            .tm-val { font-size: 1.02rem !important; }
            .tm-title, .tm-sub { font-size: 0.73rem !important; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _fetch_daily_raw(symbol: str, period: str = "6mo") -> pd.DataFrame | None:
    try:
        df = yf.Ticker(symbol).history(period=period)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
        df = df.dropna(subset=["Close"])
        return df if not df.empty else None
    except Exception:
        return None


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_daily(symbol: str, period: str = "6mo") -> pd.DataFrame | None:
    return _fetch_daily_raw(symbol, period=period)


@st.cache_data(ttl=180, show_spinner=False)
def _fetch_intraday_5m(symbol: str) -> pd.DataFrame | None:
    try:
        df = yf.Ticker(symbol).history(period="5d", interval="5m")
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
        df = df.dropna(subset=["Close"])
        return df if not df.empty else None
    except Exception:
        return None


@st.cache_data(ttl=300, show_spinner=False)
def compute_exposure_and_top_risk() -> dict[str, Any]:
    """整合 exposure-coach + ibd-distribution-day-monitor + market-top-detector + ftd-detector。"""
    tw = _fetch_daily("^TWII", "6mo")
    sp = _fetch_daily("^GSPC", "6mo")
    vix = _fetch_daily("^VIX", "3mo")

    def _count_dist_days(df: pd.DataFrame | None) -> int | None:
        if df is None or len(df) < 26 or "Volume" not in df.columns:
            return None
        sub = df.tail(26).copy()
        ret = sub["Close"].pct_change()
        vol_up = sub["Volume"] > sub["Volume"].shift(1)
        dist = (ret <= -0.002) & vol_up
        return int(dist.sum())

    def _ftd_status(df: pd.DataFrame | None) -> str:
        if df is None or len(df) < 20:
            return "★待核對"
        # 漲幅與量增要在切片前算好，否則第 4 日沒有前一日可比，永遠算不到
        full = df.assign(_ret=df["Close"].pct_change(),
                         _vol_up=(df["Volume"] > df["Volume"].shift(1)) if "Volume" in df.columns else False)
        sub = full.tail(20)
        lows = pd.to_numeric(sub["Low"] if "Low" in sub.columns else sub["Close"], errors="coerce").to_numpy()
        if np.isnan(lows).all():
            return "★待核對"
        pos = int(np.nanargmin(lows))
        days_since_low = (len(sub) - 1) - pos
        if days_since_low < 4:
            return f"反彈第 {days_since_low} 日（尚未進入第 4-10 日跟進窗）"
        if days_since_low <= 10:
            recent = sub.iloc[pos + 4 :]
            if ((recent["_ret"] >= 0.0125) & recent["_vol_up"]).any():
                return f"第 {days_since_low} 日窗口出現放量強彈訊號（仍須防破低）"
            return f"反彈第 {days_since_low} 日（等待單日 >= +1.25% 帶量跟進日）"
        return "距近期低點逾 10 日（依均線結構判定）"

    tw_dist = _count_dist_days(tw)
    sp_dist = _count_dist_days(sp)
    vix_last = float(vix["Close"].iloc[-1]) if vix is not None and len(vix) else None

    tw_below_ma20 = None
    if tw is not None and len(tw) >= 20:
        tw_below_ma20 = float(tw["Close"].iloc[-1]) < float(tw["Close"].rolling(20).mean().iloc[-1])

    # 啟發式做頭風險評分 (0~100, 參考 market-top-detector 聲明：此為啟發式分數而非事件機率)
    risk_score = 25
    if tw_dist is not None:
        risk_score += min(tw_dist * 6, 30)
    if sp_dist is not None:
        risk_score += min(sp_dist * 4, 20)
    if vix_last is not None and vix_last >= 20:
        risk_score += 15 if vix_last < 25 else 25
    if tw_below_ma20:
        risk_score += 10
    risk_score = max(0, min(100, risk_score))

    if any(x is None for x in (tw_dist, sp_dist, vix_last, tw_below_ma20)):
        # 四項缺任何一項都不給綠燈：缺資料不等於沒有風險
        missing = "、".join(n for n, x in (("台股出貨日", tw_dist), ("美股出貨日", sp_dist), ("VIX", vix_last),
                                          ("台股月線", tw_below_ma20)) if x is None)
        posture, cash_band, light, risk_score = f"缺少{missing}，暫不判斷", "35%～40%", "★待核對", None
    elif risk_score >= 70:
        posture, cash_band, light = "高防禦警戒（收縮曝險）", "35%～40%", "🔴 紅燈防禦"
    elif risk_score >= 45:
        posture, cash_band, light = "中性警戒（分批限價、禁追高）", "30%～35%", "🟡 黃燈警戒"
    else:
        posture, cash_band, light = "穩健偏多（嚴守零股分批）", "25%～30%", "🟢 綠燈穩健"

    return {
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S CST"),
        "tw_dist": tw_dist,
        "sp_dist": sp_dist,
        "vix_last": vix_last,
        "tw_ftd": _ftd_status(tw),
        "risk_score": risk_score,
        "posture": posture,
        "cash_band": cash_band,
        "light": light,
    }


@st.cache_data(ttl=300, show_spinner=False)
def compute_exit_and_vol_plan(raw_symbol: str, target_vol_pct: float = 15.0) -> dict[str, Any]:
    """整合 exit-manager + volatility-target-sizer（純現股波段分析，絕不建議放空或當沖）。"""
    sym, code, is_tw = _normalize_sym(raw_symbol)
    df = _fetch_daily(sym, "6mo")
    if df is None and is_tw and sym.endswith(".TW"):
        sym = sym.replace(".TW", ".TWO")
        df = _fetch_daily(sym, "6mo")
    if df is None or len(df) < 25:
        return {"ok": False, "symbol": sym, "error": "無法取得足夠歷史日線資料（★待核對）。"}

    c = df["Close"]
    h = df["High"] if "High" in df.columns else c
    l = df["Low"] if "Low" in df.columns else c
    last = float(c.iloc[-1])
    prev = float(c.iloc[-2])
    pct = (last - prev) / prev * 100 if prev else 0.0

    ma5 = float(c.rolling(5).mean().iloc[-1])
    ma10 = float(c.rolling(10).mean().iloc[-1])
    ma20 = float(c.rolling(20).mean().iloc[-1])
    ma60 = float(c.rolling(60).mean().iloc[-1]) if len(c) >= 60 else float(c.mean())

    tr = pd.concat([(h - l), (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
    atr14 = float(tr.rolling(14).mean().iloc[-1])

    rets = c.pct_change().dropna()
    vol20 = float(rets.tail(20).std() * np.sqrt(252) * 100) if len(rets) >= 20 else None
    vol60 = float(rets.tail(60).std() * np.sqrt(252) * 100) if len(rets) >= 60 else None   # R11.4：樣本不足不沿用 20 日值

    # volatility-target-sizer 純比例公式（不觸及個人金額）
    ref_vol = max(vol20 or 20.0, 5.0)
    raw_weight = min(100.0, round((target_vol_pct / ref_vol) * 100.0, 1))
    # 針對 00631L 等槓桿 ETF 額外壓低建議權重參考（波動約為大盤兩倍）
    is_00631L = code in _policy.LEVERAGED_ETFS
    if is_00631L:
        raw_weight = min(raw_weight, 10.0)

    from desk_ui import entry as _entry, verdict as _verdict
    main = _verdict.unify(_entry.analyze(_verdict.frame_from_ohlc(df)), last) or {}
    return {
        "ok": True,
        "main_stop": main.get("stop"),
        "main_title": main.get("title", "★待核對（日線不足）"),
        "symbol": sym,
        "code": code,
        "price": last,
        "pct": pct,
        "ma5": ma5,
        "ma10": ma10,
        "ma20": ma20,
        "ma60": ma60,
        "atr14": atr14,
        "stop_15atr": max(0.0, last - 1.5 * atr14),
        "stop_20atr": max(0.0, last - 2.0 * atr14),
        "vol20": vol20,
        "vol60": vol60,
        "target_weight_cap": raw_weight,
        "is_00631L": is_00631L,
        "is_restricted": code in RESTRICTED_CODES,
        "is_isolated": code in ISOLATED_CODES,
    }


@st.cache_data(ttl=180, show_spinner=False)
def compute_vcp_intraday_check(raw_symbol: str) -> dict[str, Any]:
    """整合 vcp-intraday-entry：檢核最新 5 分 K 與 20 日樞紐高點（純結構參考，不建議當沖）。"""
    sym, code, is_tw = _normalize_sym(raw_symbol)
    daily = _fetch_daily(sym, "3mo")
    if daily is None and is_tw and sym.endswith(".TW"):
        sym = sym.replace(".TW", ".TWO")
        daily = _fetch_daily(sym, "3mo")
    intra = _fetch_intraday_5m(sym)

    if daily is None or len(daily) < 20:
        return {"ok": False, "symbol": sym, "error": "無法取得日線樞紐基準（★待核對）。"}

    pivot_20d = float(daily["High"].tail(20).max()) if "High" in daily.columns else float(daily["Close"].tail(20).max())
    ma20 = float(daily["Close"].rolling(20).mean().iloc[-1])
    last_daily = float(daily["Close"].iloc[-1])

    bar_time = "★盤後／休市中"
    bar_close = last_daily
    rvol = None
    if intra is not None and len(intra) >= 10:
        bar_close = float(intra["Close"].iloc[-1])
        bar_time = str(intra.index[-1])[:16]
        vols = intra["Volume"].dropna()
        avg_v = float(vols.iloc[:-1].tail(30).mean()) if len(vols) > 5 else 0.0
        last_v = float(vols.iloc[-1]) if len(vols) else 0.0
        if avg_v > 0:
            rvol = last_v / avg_v

    dist_pivot_pct = (bar_close - pivot_20d) / pivot_20d * 100 if pivot_20d else 0.0
    if dist_pivot_pct > 4.0:
        status = "⚠️ 過熱乖離警示（距 20 日樞紐逾 +4%，嚴禁市價追高）"
    elif dist_pivot_pct >= -0.5 and (rvol is None or rvol >= 1.2):
        status = "🎯 接近／測試 20 日樞紐區（靜待 10:00 後縮量回測守穩再看）"
    elif bar_close < ma20:
        status = "🔻 位於月線(20MA)下方整理（非 Stage 2 突破結構，嚴禁接刀）"
    else:
        status = "⚖️ 樞紐下方收斂整理中（持續觀察量能是否收縮）"

    return {
        "ok": True,
        "symbol": sym,
        "code": code,
        "bar_time": bar_time,
        "bar_close": bar_close,
        "pivot_20d": pivot_20d,
        "ma20": ma20,
        "dist_pivot_pct": dist_pivot_pct,
        "rvol": rvol,
        "status": status,
        "is_restricted": code in RESTRICTED_CODES,
        "is_isolated": code in ISOLATED_CODES,
    }


@st.cache_data(ttl=600, show_spinner=False)
def compute_dividend_defense_ranking() -> pd.DataFrame:
    """整合 dividend-growth-ranker：平行掃描高息防禦股 0~100 評分。"""
    def _eval_one(item: tuple[str, str]) -> dict[str, Any]:
        sym, label = item
        df = _fetch_daily_raw(sym, "6mo")
        info: dict[str, Any] = {}
        try:
            info = yf.Ticker(sym).info or {}
        except Exception:
            info = {}

        if df is None or len(df) < 20:
            return {"標的": label, "現價": None, "殖利率%": None, "站上月線": "★待核對", "年化波動%": None, "防禦評分": 0}

        c = df["Close"]
        last = float(c.iloc[-1])
        ma20 = float(c.rolling(20).mean().iloc[-1])
        above = last >= ma20
        vol = float(c.pct_change().dropna().tail(60).std() * np.sqrt(252) * 100)
        # 與十大指標頁共用同一算法（年配息 ÷ 股價優先；Yahoo 的 dividendYield 已是百分比，不再乘 100）
        from stock_analysis_v117 import dividend_yield_pct
        dy_pct = dividend_yield_pct(info, last)
        pe = _safe_float(info.get("trailingPE"))

        score = 40
        if dy_pct is not None:
            score += min(int(dy_pct * 4), 30)
        if above:
            score += 15
        if vol < 25:
            score += 15
        elif vol < 35:
            score += 8
        if pe is not None and 0 < pe <= 16:
            score += 10
        score = max(0, min(100, score))

        return {
            "標的": label,
            "現價": round(last, 2),
            "殖利率%": round(dy_pct, 2) if dy_pct is not None else None,
            "站上月線": "✅" if above else "❌",
            "年化波動%": round(vol, 1),
            "防禦評分": score,
        }

    with ThreadPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(_eval_one, DIVIDEND_DEFENSE_UNIVERSE))
    df_out = pd.DataFrame(rows).sort_values(by="防禦評分", ascending=False)
    return df_out


def render_tradermonty_suite_hub_mode() -> None:
    """渲染 V10.27 tradermonty 78 項交易工具鏈實戰中心（手機優先 RWD）。"""
    _inject_tm_mobile_css()

    st.subheader("🧭 V10.27 專業交易員風控與出場工具鏈（tradermonty 78 項整合）")
    st.markdown(
        """
        <div class="tm-disclaimer">
            ⚠️ <b>核心安全宣告</b>：本系統<b>純粹提供量化分析與紀律檢核參考，非投資建議</b>；
            嚴格遵守<b>「不建議做空、不建議放空、不建議當沖、零融資融券槓桿」</b>原則，
            僅供現股零股（ROD 限價）波段研究使用，最終決策由使用者自行負責。
        </div>
        """,
        unsafe_allow_html=True,
    )

    tabs = st.tabs([
        "🚦 1.曝險與紀律閘門",
        "🚪 2.分批出場管理",
        "⚖️ 3.波動率權重",
        "🎯 4.VCP 5分K檢核",
        "💰 5.高息防禦榜",
    ])

    # ==================== Tab 1: Exposure Coach + Top Risk + Discipline Gate ====================
    with tabs[0]:
        _tm_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        with st.spinner("正在計算台美股出貨日、跟進日與市場做頭風險分數..."):
            exp = compute_exposure_and_top_risk()

        try:
            from desk_ui import visual_hub as _vh
            st.markdown(_vh.top_risk_gauge_html(exp, dark=_tm_dark), unsafe_allow_html=True)
        except Exception:
            pass
        st.markdown(
            f"""
            <div class="tm-grid">
                <div class="tm-card">
                    <div class="tm-title">啟發式做頭風險分</div>
                    <div class="tm-val">{f"{exp['risk_score']} / 100" if exp['risk_score'] is not None else '★待核對'}</div>
                    <div class="tm-sub">&gt;=70 高防禦 / &lt;45 穩健</div>
                </div>
                <div class="tm-card">
                    <div class="tm-title">台股近 25 日出貨日</div>
                    <div class="tm-val">{exp['tw_dist'] if exp['tw_dist'] is not None else '★待核對'} 天</div>
                    <div class="tm-sub">價跌 &gt;=0.2% 且量增</div>
                </div>
                <div class="tm-card">
                    <div class="tm-title">美股 S&P500 出貨日</div>
                    <div class="tm-val">{exp['sp_dist'] if exp['sp_dist'] is not None else '★待核對'} 天</div>
                    <div class="tm-sub">IBD 機構派發追蹤</div>
                </div>
                <div class="tm-card">
                    <div class="tm-title">VIX 恐慌指數</div>
                    <div class="tm-val">{f"{exp['vix_last']:.2f}" if exp['vix_last'] is not None else '★待核對'}</div>
                    <div class="tm-sub">&lt;20 平靜 / &gt;=25 警戒</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("#### 🛡️ 下單前 6 項紀律檢核閘門（`pre-trade-discipline-gate`）")
        st.caption("規劃現股零股前逐項勾選，任一紅線未過即自動攔截提醒：")
        g1 = st.checkbox("1. 本次為「現股零股 ROD 限價單」（絕不做空、不放空、不當沖、零槓桿）", value=True, key="tm_g1")
        g2 = st.checkbox("2. 標的非已下市股（2314 台揚已於 2026/12/21 終止上市）", value=True, key="tm_g2")
        g3 = st.checkbox("3. 並非在 09:00～10:00 開盤衝動追高或接急跌刀", value=False, key="tm_g3")
        g4 = st.checkbox("4. 不對槓桿型 ETF（如 00631L，波動約大盤兩倍）加碼或攤平", value=True, key="tm_g4")
        g5 = st.checkbox("5. 保留防禦現金已達標（常態 25%～40%，紅燈 35%～40%）", value=True, key="tm_g5")
        g6 = st.checkbox("6. 已先寫好「論點推翻條件」與主防守價", value=False, key="tm_g6")

        _gates = [g1, g2, g3, g4, g5, g6]
        try:
            from desk_ui import visual_hub as _vh
            st.markdown(_vh.discipline_progress_html(sum(1 for g in _gates if g), 6, dark=_tm_dark), unsafe_allow_html=True)
        except Exception:
            pass
        passed = all(_gates)
        if passed:
            st.success("✅ **通過 6 項紀律閘門**（僅供量化研究檢核，請依單筆零股規格理性執行）。")
        else:
            _miss = "、".join(f"第 {i} 項" for i, g in enumerate(_gates, 1) if not g)
            st.error(f"🚫 **紀律閘門攔截**：{_miss}尚未勾選確認，建議先暫緩操作、保持觀望與現金防禦！")

    # ==================== Tab 2: Exit Manager ====================
    with tabs[1]:
        st.markdown("### 🚪 系統化分批出場與防守線管理（`exit-manager`）")
        st.caption("輸入代碼檢視現股波段移動保護線與 ATR 防插針底線（純研究參考，非投資建議）")

        if "tm_sym" not in st.session_state:
            st.session_state.tm_sym = "2330.TW"

        ec1, ec2 = st.columns([2.2, 1.0])
        with ec1:
            sym_in = st.text_input("股票代碼", value=st.session_state.tm_sym, key="tm_exit_in", label_visibility="collapsed")
        with ec2:
            if st.button("🔄 計算防守線", type="primary", use_container_width=True, key="tm_exit_btn"):
                st.session_state.tm_sym = sym_in.strip().upper() or "2330.TW"
                st.rerun()

        q_list = [("00631L.TW", "💎 00631L"), ("2330.TW", "2330 台積電"), ("3231.TW", "3231 緯創"), ("7765.TW", "7765 中華資安"), ("NVDA", "NVDA 輝達"), ("AVGO", "AVGO 博通")]
        for i in range(0, len(q_list), 2):
            b1, b2 = st.columns(2)
            for col_o, (qs, ql) in zip((b1, b2), q_list[i : i + 2]):
                if col_o.button(ql, use_container_width=True, key=f"tm_q_{qs}"):
                    st.session_state.tm_sym = qs
                    st.rerun()

        stop_text = _policy.no_diagnosis_text(st.session_state.tm_sym)   # 已下市、可轉債不試算
        plan = {} if stop_text else compute_exit_and_vol_plan(st.session_state.tm_sym, 15.0)
        if stop_text:
            st.warning(stop_text)
        elif not plan.get("ok"):
            st.warning(plan.get("error"))
        else:
            if plan["is_00631L"]:
                st.info(_policy.leverage_text(plan["code"]) + "權重參考上限 10%。")

            pct_cls = "tm-up" if plan["pct"] > 0 else "tm-dn"
            st.markdown(
                f"""
                <div class="tm-box"><b>主結論：{plan['main_title']}</b><br>
                    主防守價 <b>{f"{plan['main_stop']:,.2f}" if plan['main_stop'] else '★待核對'}</b>
                    （與個股頁相同；下方 ATR 與均線只是波動參考，不是停損）</div>
                <div class="tm-grid">
                    <div class="tm-card">
                        <div class="tm-title">{plan['symbol']} 最新價</div>
                        <div class="tm-val">{plan['price']:,.2f}</div>
                        <div class="tm-sub"><span class="{pct_cls}">{plan['pct']:+.2f}%</span></div>
                    </div>
                    <div class="tm-card">
                        <div class="tm-title">14 日 ATR 波動幅</div>
                        <div class="tm-val">{plan['atr14']:,.2f}</div>
                        <div class="tm-sub">單日平均震幅參考</div>
                    </div>
                    <div class="tm-card">
                        <div class="tm-title">波動參考 (1.5x ATR)</div>
                        <div class="tm-val">{plan['stop_15atr']:,.2f}</div>
                        <div class="tm-sub">5MA {plan['ma5']:,.1f} / 10MA {plan['ma10']:,.1f}</div>
                    </div>
                    <div class="tm-card">
                        <div class="tm-title">波動參考 (2.0x ATR)</div>
                        <div class="tm-val">{plan['stop_20atr']:,.2f}</div>
                        <div class="tm-sub">20MA {plan['ma20']:,.1f} / 60MA {plan['ma60']:,.1f}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            try:
                from desk_ui import visual_hub as _vh
                _fig_ex = _vh.plotly_exit_ladder_fig(plan, dark=_tm_dark)
                if _fig_ex is not None:
                    st.plotly_chart(_fig_ex, width="stretch", config={"displayModeBar": False})
            except Exception:
                pass
            st.markdown(
                f"""
                <div class="tm-box tm-box-green">
                    <b>📋 現股波段三階分批保護參考（純分析・非投資建議）</b><br>
                    • <b>第 1 階（高檔獲利保護）</b>：乖離過大或爆量留長上影線時，可評估先減碼部分鎖定現金。<br>
                    • <b>第 2 階（短線轉弱警戒）</b>：收盤有效跌破 <b>10MA（{plan['ma10']:,.2f}）</b> 或 <b>1.5x ATR（{plan['stop_15atr']:,.2f}）</b> 時停止加碼。<br>
                    • <b>第 3 階（波段結構失效）</b>：帶量有效跌破 <b>20MA（{plan['ma20']:,.2f}）</b> ，或跌破<b>主防守價（{f"{plan['main_stop']:,.2f}" if plan['main_stop'] else '★待核對'}）</b>時依紀律離場。
                </div>
                """,
                unsafe_allow_html=True,
            )

    # ==================== Tab 3: Volatility Target Sizer ====================
    with tabs[2]:
        st.markdown("### ⚖️ 實現波動率目標權重控管（`volatility-target-sizer`）")
        st.caption("純粹以波動率推算權重比例上限（不詢問也不試算您的個人總資金）")
        target_vol = st.slider("設定目標年化波動率上限 (%)", min_value=8, max_value=25, value=15, step=1, key="tm_tvol")
        vplan = {} if stop_text else compute_exit_and_vol_plan(st.session_state.tm_sym, float(target_vol))
        if stop_text:
            st.warning(stop_text)
        elif vplan.get("ok"):
            v20 = vplan["vol20"]
            v60 = vplan["vol60"]
            cap = vplan["target_weight_cap"]
            st.markdown(
                f"""
                <div class="tm-grid">
                    <div class="tm-card">
                        <div class="tm-title">20 日年化實現波動</div>
                        <div class="tm-val">{f"{v20:.1f}%" if v20 else "★待核對"}</div>
                        <div class="tm-sub">短期真實劇烈程度</div>
                    </div>
                    <div class="tm-card">
                        <div class="tm-title">60 日年化實現波動</div>
                        <div class="tm-val">{f"{v60:.1f}%" if v60 else "★待核對"}</div>
                        <div class="tm-sub">中期基準波動率</div>
                    </div>
                    <div class="tm-card">
                        <div class="tm-title">波動目標權重參考上限</div>
                        <div class="tm-val">{cap:.1f}%</div>
                        <div class="tm-sub">無交易緩衝帶 ±2.0%</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            try:
                from desk_ui import visual_hub as _vh
                _fig_vol = _vh.plotly_vol_compare_fig(v20, v60, float(target_vol), dark=_tm_dark)
                if _fig_vol is not None:
                    st.plotly_chart(_fig_vol, width="stretch", config={"displayModeBar": False})
            except Exception:
                pass
            st.info("💡 **波動率控管原理**：波動率愈高（例如 2x 槓桿 ETF 或高波動妖股），單一標的權重上限應自動等比例縮小，才能避免單一標的重創整體防禦水位。")

    # ==================== Tab 4: VCP 5m Intraday Entry Check ====================
    with tabs[3]:
        st.markdown("### 🎯 VCP 5 分 K 盤中結構純檢核（`vcp-intraday-entry`）")
        st.caption("⚠️ 本功能僅供盤中量價結構觀察與防追高警示，**絕不建議當沖或市價追單**。")
        chk = {} if stop_text else compute_vcp_intraday_check(st.session_state.tm_sym)
        if stop_text:
            st.warning(stop_text)
        elif not chk.get("ok"):
            st.warning(chk.get("error"))
        else:
            rvol_str = f"{chk['rvol']:.2f}x" if chk["rvol"] is not None else "★待核對（休市）"
            st.markdown(
                f"""
                <div class="tm-box">
                    <b>{chk['symbol']} 5 分 K 結構判讀</b>：{chk['status']}<br>
                    <span style="font-size:0.78rem; opacity:0.8;">最新 K 棒時間：{chk['bar_time']}</span>
                </div>
                <div class="tm-grid">
                    <div class="tm-card">
                        <div class="tm-title">最新 5 分 K 收盤</div>
                        <div class="tm-val">{chk['bar_close']:,.2f}</div>
                        <div class="tm-sub">20MA：{chk['ma20']:,.2f}</div>
                    </div>
                    <div class="tm-card">
                        <div class="tm-title">20 日樞紐高點</div>
                        <div class="tm-val">{chk['pivot_20d']:,.2f}</div>
                        <div class="tm-sub">距樞紐 {chk['dist_pivot_pct']:+.2f}%</div>
                    </div>
                    <div class="tm-card">
                        <div class="tm-title">5 分 K 相對量能</div>
                        <div class="tm-val">{rvol_str}</div>
                        <div class="tm-sub">&gt;=1.2x 表量能放大</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # ==================== Tab 5: Dividend Growth Ranker ====================
    with tabs[4]:
        st.markdown("### 💰 高股息與低波動防禦領息榜（`dividend-growth-ranker`）")
        st.caption("動盪盤勢中篩選具殖利率護城河與低波動之現股／原型 ETF 防禦標的（0～100 分，表格可左右滑動）")
        with st.spinner("正在平行掃描高息防禦股殖利率、月線與波動度..."):
            div_df = compute_dividend_defense_ranking()
        try:
            from desk_ui import visual_hub as _vh
            _fig_div = _vh.plotly_dividend_rank_fig(div_df, dark=_tm_dark)
            if _fig_div is not None:
                st.plotly_chart(_fig_div, width="stretch", config={"displayModeBar": False})
        except Exception:
            pass
        st.dataframe(div_df, use_container_width=True, hide_index=True)
        st.caption("📌 註：殖利率係依 Yahoo Finance 最新公開配息推算，實際配息金額仍以公司／投信公告為準；本排行純粹量化研究參考，非投資建議。")
