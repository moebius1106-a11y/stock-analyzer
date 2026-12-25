"""V11.7 深度個股技術分析與風險決策輔助模組（模組 44｜單層扁平・評分公式與 Vercel 外部風險站一致，見 desk_ui/external_score.py）.

完整收錄 6 大核心分析引擎（純函式計算核心，支援零外部依賴離線單元測試）：
1. 十大技術指標評分與衝突偵測（SMA 20/60、MACD、ADX/DI、RSI、KD、CCI、BBANDS、ATR、OBV、MFI）
2. 產業權重美股隔夜分數（半導體/電子/科技 vs 一般產業）＋ VIX 風險濾網 ＋ 建議部位試算
3. 估值指標五卡（本益比、股價淨值比、每股淨值、殖利率、近四季 EPS；缺值標註 ★待核對）
4. 價量進出場時機規則（4 進場 ＋ 3 出場 ＋ 方向矛盾警示）
5. 風險管理停損停利試算（固定 -8%/+16%、2×ATR、高點回落 10% 移動停損、本機總資金試算）
6. 葛蘭碧八大法則三均線分頁（月線 20MA ±8%、季線 60MA ±12%、年線 200MA ±20% 含 20 日量比）
7. 多子圖 Plotly 互動 K 線圖（7 項顯示切換：SMA / BBANDS / VOLUME / MACD / RSI / KD / ATR）

合規紅線：純輔助分析、非投資建議；R10 起解禁 3443/3037/3374/5274/76101/00631L，2314 台揚已下市不給買賣點；
台股紅漲綠跌、無券商連線與下單功能。
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

TAIPEI_TZ = timezone(timedelta(hours=8))
STALE_DAYS = 5  # 無休市日曆的年份才使用：超過幾個日曆天視為過期
STALE_TRADING_DAYS = 3  # V11.8.2：最新日 K 之後、今天之前缺漏超過幾個交易日才視為過期

# V11.8.2：證交所 2026–2027 平日休市日（含「市場無交易，僅辦理結算交割」日）。
# 來源：https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json&date=20260101
#       https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json&date=20270101
# 原版以日曆天判斷，春節連假期間（2026/02/17–23、2027/02/07–11）會誤報「資料過期」並暫停判讀。
TW_MARKET_CLOSURES = frozenset({
    "2026-01-01", "2026-02-12", "2026-02-13", "2026-02-16", "2026-02-17", "2026-02-18",
    "2026-02-19", "2026-02-20", "2026-02-27", "2026-04-03", "2026-04-06", "2026-05-01",
    "2026-06-19", "2026-09-25", "2026-09-28", "2026-10-09", "2026-10-26", "2026-12-25",
    "2027-01-01", "2027-02-02", "2027-02-03", "2027-02-04", "2027-02-05", "2027-02-08",
    "2027-02-09", "2027-02-10", "2027-03-01", "2027-04-05", "2027-04-06", "2027-04-30",
    "2027-06-09", "2027-09-15", "2027-09-28", "2027-10-11", "2027-10-25", "2027-12-24",
    "2027-12-31",
})
TW_CALENDAR_YEARS = frozenset({2026, 2027})

try:
    import pandas as pd
except ImportError:  # pragma: no cover
    pd = None  # type: ignore[assignment]

try:
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
except ImportError:  # pragma: no cover
    go = None  # type: ignore[assignment]
    make_subplots = None  # type: ignore[assignment]

try:
    import streamlit as st
except ImportError:  # pragma: no cover
    st = None  # type: ignore[assignment]

try:
    import yfinance as yf
except ImportError:  # pragma: no cover
    yf = None  # type: ignore[assignment]

def _load_policy():
    """Load desk_ui/policy.py without running desk_ui/__init__ (which imports this module)."""
    import importlib.util
    import sys as _sys
    from pathlib import Path as _Path
    mod = _sys.modules.get("desk_ui.policy")
    if mod is None:
        spec = importlib.util.spec_from_file_location(
            "desk_ui.policy", _Path(__file__).resolve().parent / "desk_ui" / "policy.py")
        mod = importlib.util.module_from_spec(spec)
        _sys.modules["desk_ui.policy"] = mod
        spec.loader.exec_module(mod)
    return mod


_policy = _load_policy()

# R10：解禁 3443／3037／3374／5274／76101／00631L；只剩已下市代號不給買賣點
RESTRICTED_CODES = set(_policy.PERMANENT_BAN)
ISOLATED_CODES = set(_policy.BLOCKED_CODES)

REFRESH_REVISION = "11120-r154"


# ============================================================================
# 1. Pure-Python / List Technical Indicator Core (Zero-Crash, Offline-Testable)
# ============================================================================

INDICATOR_BASIS_NOTE = (
    "📐 指標參數：RSI(14，Wilder 平滑)、MACD(12, 26, 9；表內為 DIF 與訊號線 DEA)、KD(9, 3, 3) 簡單平均、CCI(14)、"
    "均線 20／60 日（葛蘭碧另用 200 日）、ATR(14，Wilder)｜價格基準：yfinance 未還原權息日 K（不含盤中即時價）"
)


def _sma(vals: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    if n <= 0 or len(vals) < n:
        return out
    s = sum(vals[:n])
    out[n - 1] = s / n
    for i in range(n, len(vals)):
        s += vals[i] - vals[i - n]
        out[i] = s / n
    return out


def _ema(vals: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    if n <= 0 or len(vals) < n:
        return out
    k = 2.0 / (n + 1.0)
    cur = sum(vals[:n]) / n
    out[n - 1] = cur
    for i in range(n, len(vals)):
        cur = vals[i] * k + cur * (1.0 - k)
        out[i] = cur
    return out


def _wilder(vals: list[float], n: int, start: int = 0) -> list[float | None]:
    """Wilder 平滑：以 vals[start:start+n] 的平均為種子，之後 (前值×(n-1)+新值)/n.

    V11.8：價差類序列（RSI 漲跌幅、TR、±DM）第 0 根沒有前一日，需從 start=1 起算，
    否則會把一個假的 0 混進第一筆平均（與標準 Wilder 定義在前 60 根內有明顯落差）。
    """
    out: list[float | None] = [None] * len(vals)
    if n <= 0 or len(vals) < start + n:
        return out
    cur = sum(vals[start:start + n]) / n
    out[start + n - 1] = cur
    for i in range(start + n, len(vals)):
        cur = (cur * (n - 1) + vals[i]) / n
        out[i] = cur
    return out


def _clean_code(ticker: str) -> str:
    value = str(ticker or "").strip().upper()
    match = re.fullmatch(r"([0-9]{4}[A-Z][0-9]|[0-9]{4,6}[A-Z]?)(?:[.]TWO?)?", value)
    return match.group(1) if match else ""


def _fmt_num(v: float | None, dec: int = 2) -> str:
    try:
        v = float(v) if not isinstance(v, bool) else math.nan
    except (ValueError, TypeError, OverflowError):
        v = math.nan
    if not math.isfinite(v):
        return "★待核對"
    val = 0.0 if abs(v) < 1e-12 else v
    return f"{val:,.{dec}f}"


def regular_trade(quote, now: datetime) -> bool:
    """Allow only a confirmed ordinary-session print to update today's bar."""
    if not isinstance(quote, dict) or quote.get("is_trading") is not True:
        return False
    if now.tzinfo is not None:
        now = now.astimezone(TAIPEI_TZ)
    tick = quote.get("time")
    if not isinstance(tick, str) or quote.get("date_str") != now.strftime("%Y%m%d"):
        return False
    try:
        clock = datetime.strptime(tick, "%H:%M:%S").strftime("%H:%M:%S")
        raw = quote.get("match_price")
        return (not isinstance(raw, bool) and 0 < float(raw) < math.inf
                and now.year in TW_CALENDAR_YEARS and _is_tw_trading_day(now.date())
                and tick == clock and "09:00:00" <= tick <= "13:30:00"
                and tick <= now.strftime("%H:%M:%S"))
    except (ValueError, TypeError, OverflowError):
        return False


def momentum_series(c: list[float]):
    """Shared close-only indicators, including identical seeds and warm-up gaps."""
    n = len(c)
    # MACD (12, 26, 9)
    ema12 = _ema(c, 12)
    ema26 = _ema(c, 26)
    macd_line: list[float | None] = [
        (ema12[i] - ema26[i]) if (ema12[i] is not None and ema26[i] is not None) else None
        for i in range(n)
    ]
    valid_macd = [x for x in macd_line if x is not None]
    sig_compact = _ema(valid_macd, 9) if len(valid_macd) >= 9 else [None] * len(valid_macd)
    macd_sig: list[float | None] = [None] * n
    macd_hist: list[float | None] = [None] * n
    idx = 0
    for i in range(n):
        if macd_line[i] is not None:
            macd_sig[i] = sig_compact[idx]
            if macd_sig[i] is not None:
                macd_hist[i] = macd_line[i] - macd_sig[i]  # type: ignore[operator]
            idx += 1

    # RSI(14)
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = c[i] - c[i - 1]
        gains[i] = max(diff, 0.0)
        losses[i] = max(-diff, 0.0)
    ag = _wilder(gains, 14, start=1)
    al = _wilder(losses, 14, start=1)
    rsi: list[float | None] = [None] * n
    for i in range(n):
        if ag[i] is not None and al[i] is not None:
            if ag[i] <= 1e-12 and al[i] <= 1e-12:
                rsi[i] = 50.0
            elif al[i] <= 1e-12:
                rsi[i] = 100.0
            else:
                rsi[i] = 100.0 - 100.0 / (1.0 + ag[i] / al[i])

    return rsi, macd_line, macd_sig, macd_hist


def compute_series(bars: list[dict[str, float]]) -> dict[str, list[Any]]:
    """Compute all 10 indicator time series from OHLCV bar dicts."""
    n = len(bars)
    o = [float(b["open"]) for b in bars]
    h = [float(b["high"]) for b in bars]
    l = [float(b["low"]) for b in bars]
    c = [float(b["close"]) for b in bars]
    v = [float(b.get("volume", 0.0)) for b in bars]

    sma20 = _sma(c, 20)
    sma60 = _sma(c, 60)
    sma200 = _sma(c, 200)
    vol20 = _sma(v, 20)

    # Bollinger Bands (20, 2)
    bb_up: list[float | None] = [None] * n
    bb_dn: list[float | None] = [None] * n
    for i in range(19, n):
        m = sma20[i]
        if m is not None:
            std = math.sqrt(sum((x - m) ** 2 for x in c[i - 19 : i + 1]) / 20.0)
            bb_up[i] = m + 2.0 * std
            bb_dn[i] = m - 2.0 * std

    rsi, macd_line, macd_sig, macd_hist = momentum_series(c)

    # TR, ATR(14), ADX/+DI/-DI(14)
    tr = [0.0] * n
    pdm = [0.0] * n
    mdm = [0.0] * n
    for i in range(n):
        if i == 0:
            tr[i] = h[i] - l[i]
        else:
            tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
            up = h[i] - h[i - 1]
            dn = l[i - 1] - l[i]
            pdm[i] = up if (up > dn and up > 0) else 0.0
            mdm[i] = dn if (dn > up and dn > 0) else 0.0
    atr = _wilder(tr, 14, start=1)
    sp = _wilder(pdm, 14, start=1)
    sm = _wilder(mdm, 14, start=1)
    pdi: list[float | None] = [None] * n
    mdi: list[float | None] = [None] * n
    adx: list[float | None] = [None] * n
    dx_vals: list[float] = []
    dx_idx: list[int] = []
    for i in range(n):
        if atr[i] and atr[i] > 1e-9 and sp[i] is not None and sm[i] is not None:
            pdi[i] = 100.0 * sp[i] / atr[i]
            mdi[i] = 100.0 * sm[i] / atr[i]
            denom = pdi[i] + mdi[i]
            dx_vals.append(100.0 * abs(pdi[i] - mdi[i]) / denom if denom > 1e-9 else 0.0)
            dx_idx.append(i)
    # V11.8：標準 Wilder ADX＝DX 的 Wilder 平滑（原版用最近 14 筆簡單平均，最後一根誤差可達 14%）
    adx_sm = _wilder(dx_vals, 14)
    for j, i in enumerate(dx_idx):
        adx[i] = adx_sm[j]

    # KD (9, 3, 3)
    k_val: list[float | None] = [None] * n
    d_val: list[float | None] = [None] * n
    cur_k, cur_d = 50.0, 50.0
    for i in range(8, n):
        hh = max(h[i - 8 : i + 1])
        ll = min(l[i - 8 : i + 1])
        rsv = 50.0 if hh <= ll else 100.0 * (c[i] - ll) / (hh - ll)
        cur_k = (2.0 * cur_k + rsv) / 3.0
        cur_d = (2.0 * cur_d + cur_k) / 3.0
        k_val[i], d_val[i] = cur_k, cur_d

    # CCI (20)
    tp = [(h[i] + l[i] + c[i]) / 3.0 for i in range(n)]
    tp_sma = _sma(tp, 20)
    cci: list[float | None] = [None] * n
    for i in range(19, n):
        m = tp_sma[i]
        if m is not None:
            mad = sum(abs(x - m) for x in tp[i - 19 : i + 1]) / 20.0
            cci[i] = 0.0 if mad <= 1e-12 else (tp[i] - m) / (0.015 * mad)

    # OBV
    obv = [0.0] * n
    for i in range(1, n):
        if c[i] > c[i - 1]:
            obv[i] = obv[i - 1] + v[i]
        elif c[i] < c[i - 1]:
            obv[i] = obv[i - 1] - v[i]
        else:
            obv[i] = obv[i - 1]

    # MFI (14)
    mfi: list[float | None] = [None] * n
    pos_mf = [0.0] * n
    neg_mf = [0.0] * n
    for i in range(1, n):
        raw_mf = tp[i] * v[i]
        if tp[i] > tp[i - 1]:
            pos_mf[i] = raw_mf
        elif tp[i] < tp[i - 1]:
            neg_mf[i] = raw_mf
    for i in range(14, n):
        ps = sum(pos_mf[i - 13 : i + 1])
        ns = sum(neg_mf[i - 13 : i + 1])
        if ps <= 1e-12 and ns <= 1e-12:
            mfi[i] = 50.0
        elif ns <= 1e-12:
            mfi[i] = 100.0
        else:
            mfi[i] = 100.0 - 100.0 / (1.0 + ps / ns)

    return {
        "open": o, "high": h, "low": l, "close": c, "volume": v,
        "sma20": sma20, "sma60": sma60, "sma200": sma200, "vol20": vol20,
        "bb_up": bb_up, "bb_dn": bb_dn,
        "macd": macd_line, "macd_sig": macd_sig, "macd_hist": macd_hist,
        "atr": atr, "adx": adx, "pdi": pdi, "mdi": mdi,
        "rsi": rsi, "k": k_val, "d": d_val, "cci": cci, "obv": obv, "mfi": mfi,
    }


def evaluate_ten_indicators(series: dict[str, list[Any]]) -> tuple[list[dict[str, Any]], float]:
    """Build the 10-indicator summary table (7 columns) and aggregate technical score (-100 to +100)."""
    n = len(series["close"])
    if n < 2:
        return [], 0.0
    i, p = n - 1, n - 2
    c_now, c_prev = series["close"][i], series["close"][p]

    rows: list[dict[str, Any]] = []

    def add_row(name: str, cur_s: str, prev_s: str, score: float, cross: str = "無") -> None:
        direction = "偏多" if score > 0 else ("偏空" if score < 0 else "中性")
        rows.append({
            "指標": name, "目前數值": cur_s, "前一日數值": prev_s,
            "分數": round(score, 1), "方向": direction, "交叉": cross, "與多數衝突": "否",
        })

    # 1. SMA 20/60
    s20, s60 = series["sma20"][i], series["sma60"][i]
    ps20, ps60 = series["sma20"][p], series["sma60"][p]
    if s20 is not None and s60 is not None:
        if c_now > s20 and s20 > s60:
            sc = 10.0
        elif c_now < s20 and s20 < s60:
            sc = -10.0
        elif c_now > s20:
            sc = 5.0
        elif c_now < s20:
            sc = -5.0
        else:
            sc = 0.0
        cr = "黃金交叉" if (ps20 is not None and ps60 is not None and ps20 <= ps60 and s20 > s60) else (
            "死亡交叉" if (ps20 is not None and ps60 is not None and ps20 >= ps60 and s20 < s60) else "無"
        )
        add_row("SMA 20/60 均線", f"{s20:.1f} / {s60:.1f}", f"{_fmt_num(ps20,1)} / {_fmt_num(ps60,1)}", sc, cr)
    else:
        add_row("SMA 20/60 均線", "★待核對", "★待核對", 0.0)

    # 2. MACD
    m_now, ms_now, mh_now = series["macd"][i], series["macd_sig"][i], series["macd_hist"][i]
    m_prev, ms_prev, mh_prev = series["macd"][p], series["macd_sig"][p], series["macd_hist"][p]
    if mh_now is not None and m_now is not None and ms_now is not None:
        if abs(mh_now) <= 1e-12:
            sc = 0.0
        elif mh_now > 0 and m_now > 0:
            sc = 10.0
        elif mh_now < 0 and m_now < 0:
            sc = -10.0
        else:
            sc = 5.0 if mh_now > 0 else -5.0
        cr = "黃金交叉" if (m_prev is not None and ms_prev is not None and m_prev <= ms_prev and m_now > ms_now) else (
            "死亡交叉" if (m_prev is not None and ms_prev is not None and m_prev >= ms_prev and m_now < ms_now) else "無"
        )
        add_row("MACD", f"{mh_now:+.2f}", _fmt_num(mh_prev, 2), sc, cr)
    else:
        add_row("MACD", "★待核對", "★待核對", 0.0)

    # 3. ADX / +DI / -DI
    adx_n, pdi_n, mdi_n = series["adx"][i], series["pdi"][i], series["mdi"][i]
    adx_p = series["adx"][p]
    if adx_n is not None and pdi_n is not None and mdi_n is not None:
        strong = adx_n >= 20.0
        sc = (10.0 if strong else 4.0) * (1.0 if pdi_n > mdi_n else (-1.0 if mdi_n > pdi_n else 0.0))
        add_row("ADX / +DI / -DI", f"{adx_n:.1f} (+{pdi_n:.1f}/-{mdi_n:.1f})", _fmt_num(adx_p, 1), sc)
    else:
        add_row("ADX / +DI / -DI", "★待核對", "★待核對", 0.0)

    # 4. RSI
    r_now, r_prev = series["rsi"][i], series["rsi"][p]
    if r_now is not None:
        sc = 8.0 if 55 <= r_now <= 75 else (-8.0 if 25 <= r_now <= 45 else (-4.0 if r_now > 80 else (4.0 if r_now < 20 else 0.0)))
        add_row("RSI", f"{r_now:.1f}", _fmt_num(r_prev, 1), sc)
    else:
        add_row("RSI", "★待核對", "★待核對", 0.0)

    # 5. KD
    kn, dn, kp, dp = series["k"][i], series["d"][i], series["k"][p], series["d"][p]
    if kn is not None and dn is not None:
        sc = 0.0 if abs(kn - dn) <= 1e-12 else (8.0 if kn > dn else -8.0)
        cr = "黃金交叉" if (kp is not None and dp is not None and kp <= dp and kn > dn) else (
            "死亡交叉" if (kp is not None and dp is not None and kp >= dp and kn < dn) else "無"
        )
        add_row("KD 隨機指標", f"K {kn:.1f} / D {dn:.1f}", f"{_fmt_num(kp,1)} / {_fmt_num(dp,1)}", sc, cr)
    else:
        add_row("KD 隨機指標", "★待核對", "★待核對", 0.0)

    # 6. CCI
    cc_n, cc_p = series["cci"][i], series["cci"][p]
    if cc_n is not None:
        if abs(cc_n) <= 1e-12:
            sc = 0.0
        elif cc_n > 100:
            sc = 8.0
        elif cc_n < -100:
            sc = -8.0
        else:
            sc = 3.0 if cc_n > 0 else -3.0
        add_row("CCI", f"{cc_n:.1f}", _fmt_num(cc_p, 1), sc)
    else:
        add_row("CCI", "★待核對", "★待核對", 0.0)

    # 7. Bollinger Bands
    bu, bd, bm = series["bb_up"][i], series["bb_dn"][i], series["sma20"][i]
    if bu is not None and bd is not None and bm is not None and bu > bd:
        pos = (c_now - bd) / (bu - bd)
        sc = 8.0 if c_now > bm and pos < 0.95 else (-8.0 if c_now < bm and pos > 0.05 else 0.0)
        add_row("布林通道 (Bollinger Bands)", f"{pos*100:.0f}% 軌位", f"中軌 {bm:.1f}", sc)
    else:
        add_row("布林通道 (Bollinger Bands)", "★待核對", "★待核對", 0.0)

    # 8. ATR (volatility context, neutral direction score)
    atr_n, atr_p = series["atr"][i], series["atr"][p]
    if atr_n is not None:
        add_row("ATR", f"{atr_n:.2f} ({atr_n/max(c_now,1e-9)*100:.2f}%)", _fmt_num(atr_p, 2), 0.0)
    else:
        add_row("ATR", "★待核對", "★待核對", 0.0)

    # 9. OBV
    obv_n, obv_p = series["obv"][i], series["obv"][p]
    sc_obv = 6.0 if obv_n > obv_p else (-6.0 if obv_n < obv_p else 0.0)
    add_row("OBV", f"{obv_n:,.0f}", f"{obv_p:,.0f}", sc_obv)

    # 10. MFI
    mf_n, mf_p = series["mfi"][i], series["mfi"][p]
    if mf_n is not None:
        sc_mfi = 6.0 if mf_n >= 55 else (-6.0 if mf_n <= 45 else 0.0)
        add_row("MFI", f"{mf_n:.1f}", _fmt_num(mf_p, 1), sc_mfi)
    else:
        add_row("MFI", "★待核對", "★待核對", 0.0)

    # Majority direction & conflict marking
    bulls = sum(1 for r in rows if r["方向"] == "偏多")
    bears = sum(1 for r in rows if r["方向"] == "偏空")
    majority = "偏多" if bulls > bears else ("偏空" if bears > bulls else "中性")
    for r in rows:
        if majority != "中性" and r["方向"] != "中性" and r["方向"] != majority:
            r["與多數衝突"] = "是"

    raw_sum = sum(r["分數"] for r in rows)
    tech_score = max(-100.0, min(100.0, round(raw_sum * (100.0 / 74.0), 1)))
    return rows, tech_score


def evaluate_granville_8(series: dict[str, list[Any]], ma_key: str, bias_pct: float) -> dict[str, Any]:
    """Evaluate Granville's 8 Rules for a given MA (sma20/sma60/sma200) and divergence threshold."""
    n = len(series["close"])
    ma_arr = series[ma_key]
    if n < 3 or ma_arr[-1] is None or ma_arr[-2] is None:
        return {"available": False, "summary": "資料筆數不足，無法計算此均線之葛蘭碧八大法則。", "buy": [], "sell": []}

    c0, c1, c2 = series["close"][-1], series["close"][-2], series["close"][-3]
    m0, m1 = ma_arr[-1], ma_arr[-2]
    m2 = ma_arr[-3] if ma_arr[-3] is not None else m1
    slope_up = m0 > m1
    slope_dn = m0 < m1
    slope_flat_up = (m0 >= m1) and (m1 <= m2)
    slope_flat_dn = (m0 <= m1) and (m1 >= m2)
    bias = (c0 - m0) / m0 * 100.0 if m0 else 0.0
    v_now = series["volume"][-1]
    v20 = series["vol20"][-1] or 0.0
    vol_ratio = (v_now / v20) if v20 > 0 else 1.0
    vol_ok = vol_ratio >= 1.2

    # V11.8：規則 1 與 2、5 與 6 依「前一日均線方向」互斥，同一事件不重複計數
    was_rising = m1 > m2
    was_falling = m1 < m2
    buy_rules = [
        ("規則1｜均線走平翻揚・股價向上突破", (not was_rising) and (slope_up or slope_flat_up) and c1 <= m1 and c0 > m0, True),
        ("規則2｜均線上揚・假跌破後迅速站回", was_rising and slope_up and c1 < m1 and c0 > m0, True),
        ("規則3｜均線上揚・回檔不破均線即止跌反彈", slope_up and c0 > m0 and 0.0 <= bias <= 2.5 and c0 > c1, False),
        ("規則4｜均線下彎・負乖離過大超跌反彈", slope_dn and bias <= -bias_pct, False),
    ]
    sell_rules = [
        ("規則5｜均線走平轉跌・股價向下跌破", (not was_falling) and (slope_dn or slope_flat_dn) and c1 >= m1 and c0 < m0, True),
        ("規則6｜均線下彎・反彈突破失敗再跌破", was_falling and slope_dn and c1 > m1 and c0 < m0, True),
        ("規則7｜均線下彎・反彈不過均線遇壓回落", slope_dn and c0 < m0 and -2.5 <= bias <= 0.0 and c0 < c1, False),
        ("規則8｜均線上揚・正乖離過大漲多拉回", slope_up and bias >= bias_pct, False),
    ]

    def _pack(items: list[tuple[str, bool, bool]]) -> list[dict[str, Any]]:
        out = []
        for title, trig, needs_vol in items:
            vol_note = f"量比 {vol_ratio:.2f}×（{'放量確認' if vol_ok else '量能偏弱'}）" if needs_vol else f"量比參考 {vol_ratio:.2f}×"
            out.append({
                "title": title, "triggered": bool(trig),
                "detail": f"收盤 {c0:.2f} vs 均線 {m0:.2f}（乖離 {bias:+.2f}%）｜{vol_note}",
            })
        return out

    buy = _pack(buy_rules)
    sell = _pack(sell_rules)
    b_cnt = sum(1 for x in buy if x["triggered"])
    s_cnt = sum(1 for x in sell if x["triggered"])
    if b_cnt and s_cnt:
        summary = f"買賣訊號同時觸發（買 {b_cnt} / 賣 {s_cnt}），方向分歧，建議觀望。"
    elif b_cnt:
        summary = f"觸發 {b_cnt} 項買進訊號（偏多參考，仍須搭配風控與量能確認）。"
    elif s_cnt:
        summary = f"觸發 {s_cnt} 項賣出警戒訊號（建議減碼、停損或避開追高）。"
    else:
        summary = f"目前未觸發明確葛蘭碧八大法則訊號（收盤 {c0:.2f}、均線 {m0:.2f}、乖離 {bias:+.2f}%）。"
    return {"available": True, "summary": summary, "buy": buy, "sell": sell, "bias": bias, "vol_ratio": vol_ratio}


def _t86_last_days(end_iso: str, n: int = 5) -> dict:
    """近 n 個交易日證交所三大法人日報（唯讀）。

    只有「最新一天還沒公布」才往前移一天；其他日子取不到就丟例外，不快取失敗、也不用缺日湊連續天數。"""
    import chip_research as cr
    days = cr.market_days(date.fromisoformat(end_iso), n + 1)
    out = {}
    try:
        out[days[0]] = cr.fetch(days[0], "T86")
    except Exception:
        if days[0] != cr.taipei_today():
            raise
    if not out.get(days[0]):
        out = {}
    for d in (days[1:n] if out else days[1:]):
        out[d] = cr.fetch(d, "T86")
        if not out[d]:
            raise ValueError("T86 缺日")
    return out


if st is not None:
    _t86_last_days = st.cache_data(ttl=900, show_spinner=False)(_t86_last_days)


def enrich_timing_with_public_data(timing: dict, code: str) -> dict:
    """R11.4：「法人連續買超」與「營收年增」改用本站已在用的公開資料（證交所 T86、上市公司月營收），
    取不到才維持 ★待核對。只讀，不推論缺漏。"""
    import chip_research as cr
    try:
        from desk_ui import reader as _rd
        rev = _rd._dataset("revenue").get(code, {})
        summ = _rd.summarize(rev, {}, {}) if rev else {}
        yoy, month = summ.get("yoy"), summ.get("month") or ""
        total = _rd.number(rev.get("累計營業收入-前期比較增減(%)")) if rev else None
    except Exception:
        yoy, month, total = None, "", None
    if yoy is not None:
        for grp, name, hit in (("entry", "營收年增成長", yoy > 0), ("exit", "營收年增衰退", yoy < 0)):
            for r in timing.get(grp, []):
                if r["name"] == name:
                    r.update(triggered=bool(hit), note=f"{month + ' ' if month else '最新'}月營收年增 {yoy:+.2f}%"
                             + (f"，今年累計 {total:+.2f}%" if total is not None else "")
                             + "（上市公司月營收公告；來源只有最近一個月，連續月數 ★待核對）")
    try:
        # 上櫃股不在證交所日報裡，不必查
        series = {} if timing.get("otc") else _t86_last_days(cr.taipei_today().isoformat(), 5)
        if not any(code in day for day in series.values()):
            streak = None
        elif code not in series[max(series)]:
            streak = 0      # 當天日報已公布但沒有這檔：法人沒有買賣，連續中斷，不可回頭用昨天的
        else:
            _, agg = cr.institution_series(series, code)
            streak = next((a["連續同向筆數"] for a in agg if a["類別"] == "三大法人"), None)
    except Exception:
        streak = None
    if streak is not None:
        for r in timing.get("entry", []):
            if r["name"] == "法人籌碼連續買超":
                r.update(triggered=streak >= 3,
                         note=(f"三大法人連續買超 {streak} 日" if streak > 0 else
                               f"三大法人連續賣超 {-streak} 日" if streak < 0 else "最近一日三大法人無買賣超")
                              + "（證交所 T86，門檻連續 3 日）")
    timing["summary"] = timing_summary(timing.get("entry", []), timing.get("exit", []))
    return timing


def evaluate_entry_exit_rules(series: dict[str, list[Any]]) -> dict[str, Any]:
    """Evaluate 4 Entry & 3 Exit price-volume rules with conflict detection."""
    n = len(series["close"])
    if n < 3:
        return {"summary": "資料筆數不足。", "entry": [], "exit": []}
    c0, c1 = series["close"][-1], series["close"][-2]
    o0 = series["open"][-1]
    m20_0, m20_1 = series["sma20"][-1], series["sma20"][-2]
    v0 = series["volume"][-1]
    v20 = series["vol20"][-1] or 0.0
    vr = (v0 / v20) if v20 > 0 else 1.0

    e1 = bool(m20_0 and m20_1 and c1 <= m20_1 and c0 > m20_0 and vr >= 1.5)
    e2 = bool(m20_0 and c0 > m20_0 and 0.0 <= (c0 - m20_0) / m20_0 * 100.0 <= 3.0 and c0 > c1 and c0 > o0)
    x1 = bool(m20_0 and m20_1 and c0 < m20_0 and c1 < m20_1)
    x2 = bool((vr >= 1.8 and c0 <= o0) or (o0 > 0 and (c0 - o0) / o0 <= -0.035))

    entry = [
        {"name": "均線突破＋爆量", "triggered": e1, "note": f"收盤對 20MA 突破且量比 {vr:.2f}×（門檻 ≥ 1.5×）"},
        {"name": "回檔支撐反彈", "triggered": e2, "note": "回測 20MA 上方 3% 內收紅止跌"},
        {"name": "法人籌碼連續買超", "triggered": False, "note": "離線／免費介面無 5 日三大法人資料（★待核對）"},
        {"name": "營收年增成長", "triggered": False, "note": "月營收 YoY 需接公開資訊觀測站（★待核對）"},
    ]
    exit_r = [
        {"name": "跌破關鍵均線", "triggered": x1, "note": "連續 2 個交易日收盤低於 20MA"},
        {"name": "爆量不漲或長黑K", "triggered": x2, "note": f"量比 {vr:.2f}× 收黑或單日長黑跌幅 ≥ 3.5%"},
        {"name": "營收年增衰退", "triggered": False, "note": "月營收 YoY 需接公開資訊觀測站（★待核對）"},
    ]

    e_cnt = sum(1 for r in entry if r["triggered"])
    x_cnt = sum(1 for r in exit_r if r["triggered"])
    if e_cnt and x_cnt:
        summary = "同時出現進場與出場訊號，方向矛盾，建議觀望或降低部位，等待方向明確再行動。"
    elif x_cnt:
        summary = "出現出場訊號，建議考慮減碼、停損或停利，不宜貿然加碼。"
    elif e_cnt:
        summary = "價量出現進場參考訊號，仍須搭配大盤風控、VIX 濾網與部位上限分批評估。"
    else:
        summary = "目前未觸發明確價量進出場規則，建議維持紀律觀察。"
    return {"summary": summary, "entry": entry, "exit": exit_r}


def compute_final_decision(
    tech_score: float,
    overnight_score: float | None,
    use_overnight: bool,
    vix_level: float | None,
    use_vix: bool,
) -> dict[str, Any]:
    """Combine technical score, optional US overnight score, and optional VIX risk filter."""
    if overnight_score is not None and not math.isfinite(overnight_score):
        overnight_score = None
    if vix_level is not None and (not math.isfinite(vix_level) or vix_level <= 0):
        vix_level = None
    if use_overnight and overnight_score is not None:
        final_score = round(tech_score * 0.75 + overnight_score * 0.25, 1)
    else:
        final_score = round(tech_score, 1)

    if not use_vix:
        vix_status, vix_mult = "未啟用", 1.0
    elif vix_level is None:
        vix_status, vix_mult = "★待核對", 0.0
    elif vix_level >= 30.0:
        vix_status, vix_mult = f"極端波動 ({vix_level:.1f})", 0.0
    elif vix_level >= 22.0:
        vix_status, vix_mult = f"高波動警戒 ({vix_level:.1f})", 0.5
    elif vix_level >= 16.0:
        vix_status, vix_mult = f"正常波動 ({vix_level:.1f})", 0.8
    else:
        vix_status, vix_mult = f"低波動穩定 ({vix_level:.1f})", 1.0

    if final_score >= 30.0:
        base_pos, badge, banner = 100, "🟢 偏多觀察", "🟢 偏多結構（仍須遵守分批限價與停損紀律）"
    elif final_score >= 10.0:
        base_pos, badge, banner = 50, "🟡 中性偏多", "🟡 中性偏多，建議小部位分批觀察，不宜追高"
    elif final_score > -15.0:
        base_pos, badge, banner = 25, "⚪ 中性觀望", "⚪ 多空方向未明，建議觀望等待關鍵突破"
    else:
        base_pos, badge, banner = 0, "🔴 偏空觀察", "🔴 偏空，不建議買進（嚴守不追跌、不做空原則）"

    if use_vix and vix_level is None:
        badge, banner = "暫停判讀", "VIX 待核對，暫停判讀與部位建議"
    suggested_pos_pct = int(round(base_pos * vix_mult))
    return {
        "final_score": final_score,
        "vix_status": vix_status,
        "suggested_pos_pct": suggested_pos_pct,
        "badge": badge,
        "banner": banner,
    }


def compute_risk_plan(close_price: float, atr_val: float | None, total_capital: float, suggested_pos_pct: int) -> dict[str, Any]:
    """Client-side stop-loss, take-profit, ATR stop, trailing rule, and position sizing."""
    stop_8 = round(close_price * 0.92, 2)
    tp_16 = round(close_price * 1.16, 2)
    atr_stop = round(close_price - 2.0 * atr_val, 2) if (atr_val is not None and atr_val > 0) else None
    if atr_stop is not None and atr_stop <= 0:
        atr_stop = None     # 波動大於股價一半時算出負價，標待核對
    std_alloc = max(0.0, float(total_capital)) * 0.10
    pos_amount = round(std_alloc * (suggested_pos_pct / 100.0))
    return {
        "fixed_stop_8": stop_8,
        "fixed_tp_16": tp_16,
        "atr_stop_2x": atr_stop,
        "trailing_rule": "進場後最高價回落 10%",
        "suggested_amount": pos_amount,
    }


# ============================================================================
# 2. Data Fetchers (Graceful Degradation, Cached, Offline-Safe)
# ============================================================================

def dividend_yield_pct(info: dict[str, Any], price: float | None) -> float | None:
    """V11.8：回傳殖利率（百分比數字，例如 1.85 代表 1.85%）。

    Yahoo 的 ``dividendYield`` 已改為百分比（AAPL 回傳 0.32 代表 0.32%），原版再乘 100 會高估 100 倍。
    優先以「年配息 ÷ 股價」自行計算；其次用仍為小數的 ``trailingAnnualDividendYield``；
    最後才採用 ``dividendYield`` 原值（已是百分比）。超過 30% 視為異常，回傳 None（★待核對）。
    """
    def _num(x: Any) -> float | None:
        try:
            f = float(x)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None

    rate = _num(info.get("dividendRate"))
    if rate is None:
        rate = _num(info.get("trailingAnnualDividendRate"))
    px = _num(price) or _num(info.get("currentPrice")) or _num(info.get("regularMarketPrice"))
    trailing = _num(info.get("trailingAnnualDividendYield"))
    raw = _num(info.get("dividendYield"))
    if rate is not None and rate >= 0 and px and px > 0:
        out = rate / px * 100.0
    elif trailing is not None:
        out = trailing * 100.0
    elif raw is not None:
        out = raw
    else:
        return None
    return round(out, 2) if 0.0 <= out <= 30.0 else None


def valid_daily_bars(bars):
    """Reject impossible prices, non-finite values or ambiguous date order."""
    previous = None
    try:
        for bar in bars:
            day = date.fromisoformat(str(bar["date"]))
            if previous is not None and previous >= day:
                return False
            previous = day
            values = [float(bar[k]) for k in ("open", "high", "low", "close", "volume")]
            op, high, low, close, volume = values
            if not all(math.isfinite(v) for v in values) or volume < 0:
                return False
            # V11.8.3：容許百萬分之一的浮點誤差（資料源四捨五入），明顯錯誤仍拒絕
            tol = 1e-6 * max(abs(high), 1.0)
            if not (0 < low and low <= min(op, close) + tol and max(op, close) <= high + tol):
                return False
    except (TypeError, KeyError, ValueError, OverflowError):
        return False
    return previous is not None


def checked_daily_frame(frame):
    """Use the same missing-row limit and OHLC checks as module 44."""
    keys = ["Open", "High", "Low", "Close", "Volume"]
    try:
        if frame is None or frame.empty or not frame.columns.is_unique:
            return None
        if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
            return None
        data = frame[keys].astype("float64").dropna()
        if len(data) < 5 or len(frame) - len(data) > 0.05 * len(frame):
            return None
        bars = (dict(date=str(idx.date()), open=o, high=h, low=l, close=c, volume=v)
                for idx, o, h, l, c, v in data.itertuples(name=None))
        return data.copy() if valid_daily_bars(bars) else None
    except (AttributeError, ValueError, TypeError, KeyError, OverflowError):
        return None


def completed_us_frame(frame, now=None):
    """R11.9：只留已收盤的美股交易日。VIX 有延長交易時段，台灣傍晚起 Yahoo 會多一根「今天」未完成的 K 棒，
    若當成收盤，會和外部站、首頁顯示的 VIX 收盤不同。美東 16:20 前剔除當日。"""
    if frame is None or not len(frame):
        return frame
    from zoneinfo import ZoneInfo
    ny = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    cut = ny.date() if (ny.hour, ny.minute) < (16, 20) else ny.date() + timedelta(days=1)
    return frame[[i.date() < cut for i in frame.index]]


def us_close_meta(ticker_obj) -> dict | None:
    """Yahoo 隨日線一起提供的正規盤最新價與時間；history() 之後呼叫，不另外查報價。"""
    from zoneinfo import ZoneInfo
    try:
        m = ticker_obj.get_history_metadata() or {}
        px, ts = m.get("regularMarketPrice"), m.get("regularMarketTime")
        if isinstance(px, bool) or not math.isfinite(float(px)) or float(px) <= 0 or ts is None:
            return None
        at = ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts
        if not isinstance(at, datetime):
            at = datetime.fromtimestamp(float(at), timezone.utc)
        if at.tzinfo is None:
            return None
        return {"symbol": str(m.get("symbol") or ""), "price": float(px),
                "at": at.astimezone(ZoneInfo("America/New_York"))}
    except Exception:
        return None


def fill_us_close(frame, meta: dict | None, now=None):
    """R12.7：Yahoo 日線有時整天是空值。最近一個已收盤交易日缺收盤價時，用同一來源的正規盤收盤價補上。

    只補最近一場、只補收盤價（開高低量留空，不推算），而且報價時間必須在那一場收盤之後；
    中間還缺其他交易日、期貨、日曆未收錄的年份都不補，沿用原本的日線。"""
    from desk_ui import us_market as um
    if frame is None or not len(frame) or not meta or str(meta.get("symbol", "")).endswith("=F"):
        return frame
    ny = (now or datetime.now(timezone.utc)).astimezone(um.ET)
    at, day = meta["at"], meta["at"].date()
    if day.year not in um.YEARS or not um.is_trading_day(day):
        return frame
    close_at = next(b for k, _, b in um.segments(day) if k == "regular")
    if at < close_at or ny < close_at + timedelta(minutes=20):
        return frame
    prev, nxt = day - timedelta(days=1), day + timedelta(days=1)
    while not um.is_trading_day(prev):
        prev -= timedelta(days=1)
    while not um.is_trading_day(nxt):
        nxt += timedelta(days=1)
    if ny >= next(b for k, _, b in um.segments(nxt) if k == "regular") + timedelta(minutes=20):
        return frame            # 之後又有一場已收盤，這個報價不是最近一場
    valid = frame[pd.to_numeric(frame["Close"], errors="coerce") > 0]
    if not len(valid) or valid.index[-1].date() != prev:
        return frame
    row = pd.DataFrame({"Close": [meta["price"]]}, index=pd.DatetimeIndex([pd.Timestamp(day)]).tz_localize(valid.index.tz))
    return pd.concat([valid, row.reindex(columns=valid.columns)])


def _twse_valuation_table(day_iso: str) -> tuple[str, dict]:
    """證交所個股本益比／淨值比／殖利率日報：先讀 day_iso，當天未公布才往前找 1–2 個交易日。
    OpenAPI 的 BWIBBU_ALL 會晚一天，不使用。全部失敗時丟出例外，避免把空結果存進快取。"""
    import market_screener_v1110 as ms
    import requests
    d = date.fromisoformat(day_iso)
    for dd in ms._recent_tw_trading_dates(3, d):
        try:
            r = requests.get(f"{ms.TWSE_BWIBBU_URL}&selectType=ALL&date={dd}", timeout=(2.5, 5), headers=ms._HTTP_HEADERS)
            r.raise_for_status()
            got, table = ms.parse_twse_bwibbu_payload(r.json())
        except Exception:
            continue        # 單日逾時不放棄，繼續找前一個交易日
        if table and got == date.fromisoformat(dd).isoformat():
            return got, table
    raise ValueError("BWIBBU_d unavailable")


if st is not None:
    _twse_valuation_table = st.cache_data(ttl=900, show_spinner=False)(_twse_valuation_table)


def official_valuation(val: dict, code: str, close: float | None) -> dict:
    """R11.9：上市公司的本益比、股價淨值比、殖利率以證交所公告為準（與外部站同來源），並記錄資料日期。
    取不到（上櫃、ETF、連線失敗）才沿用 Yahoo，來源照實標示。"""
    out = dict(val, source="Yahoo Finance", val_day="")
    if str(val.get("sym", "")).endswith(".TWO"):
        return out          # 上櫃股不在證交所日報裡
    try:
        day, table = _twse_valuation_table(str(val.get("bar_day", "")))
        row = table.get(code) or {}
        pe, pb, dy = row.get("pe"), row.get("pbr"), row.get("yield_pct")
    except Exception:
        return out
    if not any(x is not None for x in (pe, pb, dy)):
        return out
    out.update(pe=pe, pb=pb, yield_pct=dy, source="證交所公告", val_day=day, div_year=row.get("div_year", ""))
    # 每股淨值由官方股價淨值比回推時，收盤價必須是同一天，否則標待核對
    same = close and pb and pb > 0 and day == str(val.get("bar_day", ""))
    out["bps"] = round(close / pb, 2) if same else None
    return out


def timing_summary(entry: list, exit_r: list) -> str:
    """進出場摘要；只有基本面（營收、法人）成立時，不寫成「價量出現進場訊號」。"""
    e = [r["name"] for r in entry if r["triggered"]]
    x = [r["name"] for r in exit_r if r["triggered"]]
    if e and x:
        return "同時出現進場與出場訊號，方向矛盾，建議觀望或降低部位，等待方向明確再行動。"
    if x == ["營收年增衰退"]:
        return "價量尚未出現出場訊號；目前成立的只有營收年增衰退，不能單獨作為出場依據，以上方最終判斷與主防守價為準。"
    if x:
        return "出現出場訊號，建議考慮減碼、停損或停利，不宜貿然加碼。"
    if any(n in ("均線突破＋爆量", "回檔支撐反彈") for n in e):
        return "價量出現進場參考訊號，仍須搭配大盤風控、VIX 濾網與部位上限分批評估。"
    if e:
        return "價量尚未出現進場訊號；目前成立的只有" + "、".join(e) + "，不能單獨作為進場依據，以上方最終判斷為準。"
    return "目前未觸發明確價量進出場規則，建議維持紀律觀察。"


def _recent_closes(frame, n):
    if frame is None or len(frame) < n:
        return None
    dates = [i.date() for i in frame.index[-n:]]
    values = [float(v) for v in frame["Close"].iloc[-n:]]
    if (dates != sorted(set(dates)) or is_date_stale(dates[-1].isoformat())[0]
            or any(not math.isfinite(v) or v <= 0 for v in values)):
        return None
    return values


def _fetch_stock_ohlcv_and_valuation(code: str) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    if yf is None or pd is None:
        return [], {}, "未安裝 yfinance/pandas"
    if code in RESTRICTED_CODES or code in _policy.CONVERTIBLE:   # 已下市仍抓歷史圖表，訊號由畫面暫停
        return [], {}, ""
    for suffix in ((".TWO", ".TW") if code in {"3324", "8042"} else (".TW", ".TWO")):
        sym = f"{code}{suffix}"
        try:
            tk = yf.Ticker(sym)
            df = tk.history(period="2y", interval="1d", auto_adjust=False)   # R12：外部站取 400 個日曆天，由 window() 裁切
            if df is None or df.empty:
                continue
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            if not df.index.is_unique or not df.index.is_monotonic_increasing:
                continue
            if "Volume" not in df:
                continue
            # V11.8.3：單列缺值（例如盤中未完成的當日列、資料源偶發缺漏）先刪除，不再整檔放棄；
            # 刪除比例超過 5% 才視為資料不可信。刪除列數顯示於畫面。
            total_rows = len(df)
            df = df.dropna(subset=["Open", "High", "Low", "Close", "Volume"])
            dropped_rows = total_rows - len(df)
            if len(df) < 5 or dropped_rows > 0.05 * total_rows:
                continue
            bars = [
                {
                    "date": str(idx.date()),
                    "open": float(r["Open"]),
                    "high": float(r["High"]),
                    "low": float(r["Low"]),
                    "close": float(r["Close"]),
                    "volume": float(r.get("Volume", 0.0) or 0.0),
                }
                for idx, r in df.iterrows()
            ]
            if not valid_daily_bars(bars):
                continue
            info = {}
            try:
                info = tk.info or {}
            except Exception:
                info = {}
            val = {
                "pe": info.get("trailingPE"),
                "pb": info.get("priceToBook"),
                "bps": info.get("bookValue"),
                "yield_pct": dividend_yield_pct(info, bars[-1]["close"] if bars else None),
                "eps_ttm": info.get("trailingEps"),
                "name": info.get("shortName") or code,
                "dropped_rows": dropped_rows,
            }
            return bars, val, sym
        except Exception:
            continue
    return [], {}, ""


def _us_closes(sym: str, period: str, need: int) -> tuple[list[float], str] | None:
    """最近 need 個已收盤交易日的收盤價與最後一天日期；缺資料回 None。"""
    try:
        tk = yf.Ticker(sym)
        h = completed_us_frame(tk.history(period=period, interval="1d", auto_adjust=False))
        h = fill_us_close(h, us_close_meta(tk)).dropna(subset=["Close"])
        values = _recent_closes(h, need)
        return (values, h.index[-1].date().isoformat()) if values else None
    except Exception:
        return None


def _us_index_closes(industry: str) -> tuple[dict[str, tuple[list[float], str] | None], bool]:
    """三大指數的收盤價，以及已取得的日期是否一致。R12.9：Yahoo 有時只有一個指數慢一天，不可混算。"""
    from desk_ui import external_score as xs
    got = {k: _us_closes(k, "6mo", 60) for k in xs.US_WEIGHTS.get(industry, xs.US_WEIGHTS["半導體/電子/科技"])}
    return got, len({v[1] for v in got.values() if v}) <= 1


def _fetch_overnight_and_vix(industry: str, use_overnight: bool, use_vix: bool) -> tuple[float | None, dict | None]:
    """R12：美股隔夜分數與 VIX 分級改用外部風險站公式（desk_ui/external_score.py）；只採已收盤交易日。
    三大指數的最後交易日不同時，隔夜分數回 None（★待核對）。"""
    if yf is None:
        return None, None
    from desk_ui import external_score as xs
    overnight = None
    if use_overnight:
        got, same_day = _us_index_closes(industry)
        overnight = xs.overnight_score({k: v[0] if v else [] for k, v in got.items()}, industry) if same_day else None
    values, day = (_us_closes("^VIX", "2y", 260) if use_vix else None) or ([], "")
    vix = xs.vix_state(values)
    if vix:
        vix["date"] = day
    return overnight, vix


def _us_index_details(industry: str) -> list[str]:
    """美股三大指數明細（已收盤交易日，逐項標日期），供中文判斷說明引用。"""
    from desk_ui import external_score as xs
    got, same_day = _us_index_closes(industry)
    out = [xs.index_text(xs.INDEX_NAMES[k], xs.index_detail(v[0] if v else [])) + (f"〔{v[1][5:].replace('-', '/')} 收盤〕" if v else "")
           for k, v in got.items()]
    if not same_day:
        out.append("★待核對：三個指數的最後交易日不同，資料源有一部分慢了，隔夜分數暫不計算")
    return out


def data_age_days(last_date: str, today: date | None = None) -> int | None:
    """V11.8：最後一根 K 棒距今幾天（台北日期）；格式錯誤回傳 None."""
    try:
        d = date.fromisoformat(str(last_date)[:10])
    except ValueError:
        return None
    return ((today or datetime.now(TAIPEI_TZ).date()) - d).days


def _is_tw_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in TW_MARKET_CLOSURES


def missed_trading_days(last_date: str, today: date | None = None) -> int | None:
    """V11.8.2：最新日 K 之後、今天之前（不含今天）缺漏的交易日數.

    日期無效或任一端不在 TW_CALENDAR_YEARS 時回傳 None（由呼叫端改用日曆天規則）。
    """
    try:
        last = date.fromisoformat(str(last_date)[:10])
    except ValueError:
        return None
    ref = today or datetime.now(TAIPEI_TZ).date()
    if last.year not in TW_CALENDAR_YEARS or ref.year not in TW_CALENDAR_YEARS:
        return None
    d, missed = last + timedelta(days=1), 0
    while d < ref:
        missed += _is_tw_trading_day(d)
        d += timedelta(days=1)
    return missed


def is_date_stale(last_date: str, today: date | None = None) -> tuple[bool, int | None]:
    """日期無效、未來日期（age < 0）或缺漏超過 STALE_TRADING_DAYS 個交易日皆視為不可信.

    V11.8.2：有證交所日曆的年份改以「交易日」計算，連假不再誤判；
    其他年份沿用 V11.8.1 的日曆天規則（超過 STALE_DAYS）。
    """
    age = data_age_days(last_date, today=today)
    if age is None or age < 0:  # V11.8.3：採 Codex 嚴格判斷，日 K 不可能晚於今天
        return True, age
    missed = missed_trading_days(last_date, today=today)
    if missed is None:
        return age > STALE_DAYS, age
    return missed > STALE_TRADING_DAYS, age


# V11.8：快取 5 分鐘。原版每次勾選圖表項目都會重新抓一年日 K、三檔美股與 VIX。
if st is not None and hasattr(st, "cache_data"):
    _fetch_stock_cached = st.cache_data(ttl=300, show_spinner=False)(_fetch_stock_ohlcv_and_valuation)
    _fetch_overnight_cached = st.cache_data(ttl=300, show_spinner=False)(_fetch_overnight_and_vix)
    _us_details_cached = st.cache_data(ttl=300, show_spinner=False)(_us_index_details)
else:  # pragma: no cover
    _fetch_stock_cached = _fetch_stock_ohlcv_and_valuation
    _fetch_overnight_cached = _fetch_overnight_and_vix
    _us_details_cached = _us_index_details


# ============================================================================
# 3. Plotly Multi-Pane Renderer & Streamlit Mode Entry
# ============================================================================

def _render_plotly_chart(bars: list[dict[str, Any]], series: dict[str, list[Any]], opts: dict[str, bool], dark: bool, code: str = "") -> None:
    if go is None or make_subplots is None:
        st.warning("尚未安裝 Plotly，無法繪製互動 K 線圖。")
        return
    from desk_ui import technical
    technical(bars, series, dark, symbol=code)
    dates = [b["date"] for b in bars]
    sub_keys = [k for k in ("VOLUME", "MACD", "RSI", "KD", "ATR") if opts.get(k)]
    n_rows = 1 + len(sub_keys)
    heights = [0.46] + [round(0.54 / len(sub_keys), 3)] * len(sub_keys) if sub_keys else [1.0]
    titles = [""] + sub_keys  # V11.8：價格圖標題與區塊大標重複，且會和頂端圖例重疊

    fig = make_subplots(rows=n_rows, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=heights, subplot_titles=titles)
    fig.add_trace(
        go.Candlestick(
            x=dates, open=series["open"], high=series["high"], low=series["low"], close=series["close"],
            name="K線", increasing_line_color="#DC2626", decreasing_line_color="#059669",
        ),
        row=1, col=1,
    )
    if opts.get("SMA"):
        fig.add_trace(go.Scatter(x=dates, y=series["sma20"], name="SMA20", line=dict(color="#0284C7", width=1.6)), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates, y=series["sma60"], name="SMA60", line=dict(color="#D97706", width=1.6)), row=1, col=1)
    if opts.get("BBANDS"):
        fig.add_trace(go.Scatter(x=dates, y=series["bb_up"], name="布林上軌", line=dict(color="#94A3B8", dash="dot", width=1.1)), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates, y=series["bb_dn"], name="布林下軌", line=dict(color="#94A3B8", dash="dot", width=1.1)), row=1, col=1)

    for idx, key in enumerate(sub_keys, start=2):
        if key == "VOLUME":
            fig.add_trace(go.Bar(x=dates, y=series["volume"], name="成交量", marker_color="#64748B"), row=idx, col=1)
        elif key == "MACD":
            fig.add_trace(go.Scatter(x=dates, y=series["macd"], name="MACD", line=dict(color="#0284C7", width=1.4)), row=idx, col=1)
            fig.add_trace(go.Scatter(x=dates, y=series["macd_sig"], name="訊號線", line=dict(color="#D97706", width=1.4)), row=idx, col=1)
            fig.add_trace(go.Bar(x=dates, y=series["macd_hist"], name="柱狀圖", marker_color="#94A3B8"), row=idx, col=1)
        elif key == "RSI":
            # V11.8.2（dataviz 驗證）：V11.8.1 的亮青 #06B6D4 在預設亮色白底對比僅 2.43:1（< 3:1），
            # 且深色超出亮度區間；#8B5CF6 白底 4.23:1、深色 4.46:1，兩種主題皆通過
            fig.add_trace(go.Scatter(x=dates, y=series["rsi"], name="RSI", line=dict(color="#8B5CF6", width=1.5)), row=idx, col=1)
        elif key == "KD":
            # V11.8（dataviz）：紅／綠保留給漲跌語意，K／D 改用已驗證的分類色（藍、橘）
            fig.add_trace(go.Scatter(x=dates, y=series["k"], name="K值", line=dict(color="#0284C7", width=1.4)), row=idx, col=1)
            fig.add_trace(go.Scatter(x=dates, y=series["d"], name="D值", line=dict(color="#D97706", width=1.4)), row=idx, col=1)
        elif key == "ATR":
            fig.add_trace(go.Scatter(x=dates, y=series["atr"], name="ATR", line=dict(color="#64748B", width=1.4)), row=idx, col=1)

    fig.update_layout(
        height=380 + 170 * len(sub_keys),
        xaxis_rangeslider_visible=False,
        template="plotly_dark" if dark else "plotly_white",
        # V11.8.2：明確指定背景與文字色。深空曜石是自訂 CSS 深色，Streamlit 預設圖表主題仍是亮色，
        # 原版在深色頁面上會出現一整塊白底圖表
        paper_bgcolor="#0B1120" if dark else "#FFFFFF",
        plot_bgcolor="#0B1120" if dark else "#FFFFFF",
        font=dict(color="#E2E8F0" if dark else "#1E293B"),
        margin=dict(l=12, r=12, t=86, b=16),
        # V11.8（dataviz）：圖例移到頂端，貼近價格圖；原版在所有子圖最下方，距資料逾千像素
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, xanchor="left", font=dict(size=11)),
    )
    st.plotly_chart(fig, use_container_width=True, theme=None)  # V11.8.2：不讓 Streamlit 主題覆蓋深色設定


def render_stock_analysis_v117_mode(stock_names: dict[str, str] | None = None) -> None:
    """渲染深度個股技術分析與風險決策輔助面板（模組 44）."""
    from desk_ui import external_score as xs
    dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
    st.markdown("### 🔬 深度個股技術分析 × 葛蘭碧八大法則（V11.8 模組 44，R12 公式）")
    st.caption("⚠️ 本系統僅提供技術面與市場風險輔助分析，所有內容皆由固定規則計算產生，不構成投資建議，亦不保證獲利；嚴守不做空、不放空、不當沖、零槓桿原則。")

    with st.form("v117_stock_analysis_form"):
        c1, c2 = st.columns(2)
        with c1:
            raw_code = st.text_input("台股股票代號", value="2330", placeholder="例如 2330", key="v117_code")
        with c2:
            industry = st.selectbox("產業別（美股權重模板）", list(xs.US_WEIGHTS), key="v117_ind")
        c3, c4 = st.columns(2)
        with c3:
            use_overnight = st.checkbox("納入美股隔夜市場分數", value=True, key="v117_use_ov")
        with c4:
            use_vix = st.checkbox("啟用 VIX 風險濾網", value=True, key="v117_use_vix")
        submitted = st.form_submit_button("🔍 開始分析", type="primary", use_container_width=True)

    chart_keys = ["SMA", "BBANDS", "VOLUME", "MACD", "RSI", "KD", "ATR"]
    chart_default = ["SMA", "BBANDS", "VOLUME", "MACD"]
    if hasattr(st, "pills"):
        # V11.8（frontend-design）：手機上 7 個勾選框會疊成 7 行，改為可換行的多選膠囊
        picked = st.pills("技術圖表顯示項目", chart_keys, selection_mode="multi", default=chart_default, key="v118_chart_opts")
        chart_opts = {k: k in (picked or []) for k in chart_keys}
    else:  # Streamlit < 1.40
        st.markdown("**技術圖表顯示項目**")
        tc = st.columns(7)
        chart_opts = {k: tc[i].checkbox(k, value=k in chart_default, key=f"v117_c_{k.lower()}") for i, k in enumerate(chart_keys)}

    code = _clean_code(raw_code)
    if not code:
        st.warning("請輸入台股代號，可附 .TW 或 .TWO。")
        return
    if code in _policy.BLOCKED_CODES:
        st.warning("🚫 " + _policy.blocked_text(code))   # 顯示歷史結構，進出場訊號暫停
    if code in _policy.CONVERTIBLE:
        st.warning("★待核對：" + _policy.convertible_text(code))
        return
    if _policy.leverage_text(code):
        st.info(_policy.leverage_text(code))

    if submitted or st.session_state.get("v117_last_code") == code:
        st.session_state["v117_last_code"] = code
    else:
        st.info("請點選「🔍 開始分析」執行計算。")
        return

    with st.spinner(f"正在載入 {code} 歷史價量與跨市風險數據…"):
        bars, val, sym_used = _fetch_stock_cached(code)
        overnight_score, vix = _fetch_overnight_cached(industry, use_overnight, use_vix)

    if len(bars) < 25 or not valid_daily_bars(bars):
        st.error(f"無法取得 `{code}` 足夠歷史 K 線資料（★待核對），請確認代號或網路連線。")
        return

    # R12：評分、葛蘭碧、結論全部採外部風險站公式；日 K 只取最近 400 個日曆天
    bars = xs.window(bars)
    series = compute_series(bars)
    ind = xs.indicators(bars, series)
    # 圖表與表格同一套算法：KD、CCI 用外部站口徑；OBV 從區間第一根的成交量起算；5 日線先算完再裁切
    series.update(xs.kd_cci(bars), ma5=_sma(series["close"], 5), obv=[None if o is None else o + series["volume"][0] for o in series["obv"]])
    if ind is None:
        st.warning(f"`{code}` 只有 {len(bars)} 根日 K，不足以計算季線與十大指標（★待核對），僅顯示歷史圖表。")
        _render_plotly_chart(bars[-120:], {k: v[-120:] for k, v in series.items()}, chart_opts, dark=dark, code=code)
        return
    tech_score, cats = xs.technical_score(ind)
    clash = xs.conflicts(ind)
    failed = xs.buy_filter(ind, cats, series, overnight_score if use_overnight else None)
    vix_info = vix if isinstance(vix, dict) else None
    res = xs.decide(tech_score, overnight_score if use_overnight else None, vix_info if use_vix else None, failed)
    pos_pct = int(round(res["position"] * 100))
    if not use_vix:
        vix_txt = "未啟用"
    elif vix is None:
        vix_txt = "★待核對"
    elif vix_info:
        vix_txt = f"{vix_info['label']}（{vix_info['close']:.2f}）"
    else:
        vix_txt = f"{float(vix):.1f}"
    icon = ":red[▲]" if res["final"] >= 35 and pos_pct else ":green[▼]" if res["final"] <= -35 else "⏸️" if "風險過高" in res["label"] else "⚪"   # 台股慣例：紅偏多、綠偏空
    dec = {"final_score": res["final"], "vix_status": vix_txt, "suggested_pos_pct": pos_pct,
           "badge": f"{icon} {res['label']}",
           "banner": f"{icon} {res['label']}" + ("（不建議買進，也不做空）" if res["final"] <= -35 else "")}
    disp_name = (stock_names or {}).get(code) or val.get("name") or code
    close_now = series["close"][-1]
    atr_now = series["atr"][-1]

    # 結論橫幅 + 6 KPI
    stale, age = is_date_stale(bars[-1]["date"])
    if stale:
        # V11.8.1：資料過期或未來日期異常時，統一暫停方向結論與部位建議
        dec = dict(dec, suggested_pos_pct=0, badge="⏸️ 資料時效異常・暫停判讀",
                   banner="⏸️ 資料過期或日期異常，暫停方向判讀與部位建議（★待核對）")
        age_desc = f"距今 {age} 天" if age is not None else "日期格式異常"
        st.warning(f"⚠️ 最新日 K 為 `{bars[-1]['date']}`（{age_desc}，可能停牌、資料源延遲或時鐘異常）；"
                   "以下分數僅供結構檢視，★待核對，不可視為今日訊號。")
    paused = stale or code in ISOLATED_CODES or (use_vix and dec["vix_status"] == "★待核對")
    if paused and not stale:
        reason = "已下市，僅保留歷史紀錄" if code in ISOLATED_CODES else "啟用的 VIX 濾網缺少有效資料"
        dec = dict(dec, suggested_pos_pct=0, badge="暫停判讀",
                   banner=f"⏸️ {reason}，暫停方向與部位建議（★待核對）")
    st.info(f"外部站公式：**{dec['banner']}**（未通過回測，不是買賣訊號） ｜ `{disp_name}（{code}）` ｜ 資料日期：`{bars[-1]['date']}`")
    if val.get("dropped_rows"):
        st.caption(f"ℹ️ 資料源有 {val['dropped_rows']} 列缺值已略過（未超過 5%，其餘日 K 照常分析）。")
    if use_overnight and overnight_score is None:
        st.caption("ℹ️ 美股隔夜分數★待核對（三大指數缺資料或日期不一致，各指數日期見下方「中文判斷說明」），最終方向分數僅採個股技術分數。")
    k1, k2, k3 = st.columns(3)
    k1.metric("收盤價", f"{close_now:,.2f}")
    k2.metric("參考分數（暫停判讀）" if paused else "最終方向分數", f"{dec['final_score']:+.1f}")
    k3.metric("個股技術分數", f"{tech_score:+.1f}", help="四大類加權：趨勢 35%、動能 25%、波動 20%、量能 20%")
    k4, k5, k6 = st.columns(3)
    k4.metric("美股隔夜分數", f"{overnight_score:+.1f}" if (use_overnight and overnight_score is not None) else ("未啟用" if not use_overnight else "★待核對"))
    from desk_ui import us_market as um
    vix_day, vix_late = um.close_note(vix_info.get("date"), datetime.now(timezone.utc)) if use_vix and vix_info else ("", False)
    k5.metric("VIX 風險狀態", dec["vix_status"], delta=vix_day or None, delta_color="off", delta_arrow="off")
    k6.metric("建議部位（佔標準部位）", "暫停（★待核對）" if paused else f"{dec['suggested_pos_pct']}%",
              delta=None if paused else "公式值・未通過回測", delta_color="off", delta_arrow="off")
    if vix_late:
        st.caption(f"⚠️ VIX 是 {vix_day}，資料源還沒有最近一場的收盤價；風險分級與部位上限沿用這個舊數值（★待核對）。")
    st.warning(xs.BACKTEST_NOTE)
    with st.expander("📉 這套公式的回測結果（2017～2026）", expanded=False):
        st.markdown(xs.BACKTEST_DETAIL)

    # 中文判斷說明
    ups, downs = ([f"{xs.NAMES[k]}（{v['value']}）" for k, v in ind.items() if v["score"] * sign > 0] for sign in (1, -1))
    vix_note = xs.position_cap(vix_info)[1]      # 與 decide() 同一來源，不會寫出公式給不到的部位
    vix_more = f"：{vix_note}" if vix_note else ""
    us_lines = "".join(f"  - {t}\n" for t in _us_details_cached(industry)) if use_overnight else ""
    st.markdown("#### 📝 中文判斷說明")
    st.markdown(
        f"- **綜合分數**：最終方向分數 `{dec['final_score']:+.1f}`（個股技術 `{tech_score:+.1f}`；VIX `{dec['vix_status']}`{f"〔{vix_day}〕" if vix_day else ""}{vix_more}）。\n"
        f"- **偏多指標**：{'、'.join(ups) or '無'}\n- **偏空指標**：{'、'.join(downs) or '無'}\n"
        f"- **買進條件檢查**：{'；'.join(failed) if failed else '通過'}\n"
        + (f"- **美股隔夜**（{industry}權重，已收盤資料）：\n{us_lines}" if us_lines else "")
        + (f"- **最終判斷**：{dec['badge']}（僅供檢視，不提供部位建議）。" if paused
           else f"- **公式判斷**：{dec['badge']}，公式部位為標準部位的 `{dec['suggested_pos_pct']}%`（未通過回測，不建議照著進出）。")
    )

    # 十大技術指標摘要（視覺儀表 ＋ 四大類權重拆解 ＋ 動態分數條 ＋ 明細表）
    st.markdown("#### 📊 十大技術指標摘要")
    try:
        from desk_ui import visual_hub as _vh
        st.markdown(
            _vh.indicator_score_panel_html(
                dec["final_score"],
                tech_score,
                ind,
                overnight_score=overnight_score if use_overnight else None,
                paused=paused,
                dark=dark,
            ),
            unsafe_allow_html=True,
        )
        st.markdown(_vh.category_weights_html(cats, xs.CATEGORIES, dark=dark), unsafe_allow_html=True)
        st.markdown(_vh.indicators_bar_html(ind, xs.NAMES, dark=dark), unsafe_allow_html=True)
    except Exception:
        pass
    if pd is not None:
        group = {k: name for name, _, keys in xs.CATEGORIES for k in keys}
        st.dataframe(pd.DataFrame([{
            "指標": xs.NAMES[k], "方向": "偏多" if v["score"] > 0 else "偏空" if v["score"] < 0 else "中立",
            "分數（-2～+2）": v["score"], "目前數值": v["value"], "前一日數值": v["prev"],
            "交叉": {1: "黃金交叉", -1: "死亡交叉"}.get(v["cross"], "無"), "與多數衝突": "是" if k in clash else "否",
            "類別": group[k], "計分方式": v["why"]} for k, v in ind.items()]), use_container_width=True, hide_index=True)
    st.caption(INDICATOR_BASIS_NOTE + f"｜計算基準日：{bars[-1]['date']}")

    # 估值指標 5 卡
    val = official_valuation(dict(val, bar_day=bars[-1]["date"], sym=sym_used), code, close_now)
    st.markdown("#### 💰 估值指標")
    vc = st.columns(5)
    loss = val.get("pe") is None and isinstance(val.get("eps_ttm"), (int, float)) and val["eps_ttm"] < 0
    vc[0].metric("本益比", "虧損不適用" if loss else _fmt_num(val.get("pe"), 2))
    vc[1].metric("股價淨值比", _fmt_num(val.get("pb"), 2))
    vc[2].metric("每股淨值", _fmt_num(val.get("bps"), 2))
    vc[3].metric("殖利率", f"{val['yield_pct']:.2f}%" if val.get("yield_pct") is not None else "★待核對")
    vc[4].metric("近四季 EPS（TTM）", _fmt_num(val.get("eps_ttm"), 2))
    st.caption(f"本益比、股價淨值比、殖利率：{val['source']}" + (f"（資料日 {val['val_day']}" + (f"，股利年度 {val['div_year']}" if val.get("div_year") else "") + "）" if val["val_day"] else "")
               + ("" if not val["val_day"] else "；每股淨值由收盤價 ÷ 股價淨值比回推" if val.get("bps") is not None
                  else "；公告日與收盤日不同，每股淨值暫不回推")
               + "。近四季 EPS：Yahoo Finance，為最近四季合計；外部站顯示的是當年度累計到該季的 EPS，兩者定義不同。")

    if paused:
        st.caption("僅顯示歷史圖表，暫停進出場規則、風險金額試算與葛蘭碧訊號。")
        _render_plotly_chart(bars[-120:], {k: v[-120:] for k, v in series.items()}, chart_opts, dark=dark, code=code)
        return

    timing = enrich_timing_with_public_data(dict(xs.entry_exit(series), otc=str(sym_used).endswith(".TWO")), code)
    # 進出場時機建議（視覺膠囊卡）
    st.markdown("#### 🎯 進出場時機建議（價量技術面）")
    st.caption(timing["summary"])
    st.caption("除「跌破關鍵均線」外，價量規則的門檻外部站沒有公開，本頁依實際觸發案例推估，偶爾可能與外部站不同；"
               "法人買賣超以證交所最新日報為準，外部站可能慢一天。")
    try:
        from desk_ui import visual_hub as _vh
        ec1, ec2 = st.columns(2)
        with ec1:
            st.markdown("**進場時機（4 項規則）**")
            st.markdown(_vh.rule_cards_html(timing["entry"], kind="entry", dark=dark), unsafe_allow_html=True)
        with ec2:
            st.markdown("**出場時機（3 項規則）**")
            st.markdown(_vh.rule_cards_html(timing["exit"], kind="exit", dark=dark), unsafe_allow_html=True)
    except Exception:
        ec1, ec2 = st.columns(2)
        with ec1:
            st.markdown("**進場時機（4 項規則）**")
            for r in timing["entry"]:
                st.markdown(f"{':red[▲]' if r['triggered'] else '⚪'} **{r['name']}**{'（已觸發）' if r['triggered'] else ''} — {r['note']}")
        with ec2:
            st.markdown("**出場時機（3 項規則）**")
            for r in timing["exit"]:
                st.markdown(f"{':green[▼]' if r['triggered'] else '⚪'} **{r['name']}**{'（已觸發）' if r['triggered'] else ''} — {r['note']}")

    # 風險管理停損停利試算（附視覺價位對照尺）
    st.markdown("#### 🛡️ 風險管理建議（停損停利試算）")
    st.caption("以下是本模組的停損停利試算線（固定 8%、2×ATR），用來比較不同停損方法；"
               "實際停損以「即時 › 個股」與「台股診斷」最上方主結論的主防守價為準（全站同一個數字）。")
    total_cap = st.number_input("試算資金（元，由執行網站的主機計算，請使用假設金額）", min_value=10_000, max_value=500_000_000, value=1_000_000, step=50_000, key="v117_cap")
    rp = compute_risk_plan(close_now, atr_now, float(total_cap), dec["suggested_pos_pct"])
    rc = st.columns(5)
    rc[0].metric("固定停損 (-8%)", f"{rp['fixed_stop_8']:,.2f}")
    rc[1].metric("固定停利 (+16%)", f"{rp['fixed_tp_16']:,.2f}")
    rc[2].metric("ATR 停損 (2×ATR)", _fmt_num(rp["atr_stop_2x"], 2))
    if rp.get("atr_stop_2x") and close_now and (close_now - rp["atr_stop_2x"]) / close_now > 0.10:
        st.caption(f"⚠️ ATR 停損距離 {(close_now - rp['atr_stop_2x']) / close_now * 100:.1f}%，超過 10%（台股單日漲跌幅），"
                   "波動過大時以固定 8% 停損為準，新進場部位宜縮小。")
    rc[3].metric("移動停損規則", "高點回落 10%")
    rc[4].metric("建議部位金額", "暫停（★待核對）" if stale else f"約 {rp['suggested_amount']:,} 元",
                      delta=None if stale else "公式值・未通過回測", delta_color="off", delta_arrow="off")
    try:
        from desk_ui import visual_hub as _vh
        st.markdown(_vh.risk_ruler_html(close_now, rp["fixed_stop_8"], rp.get("atr_stop_2x"), rp["fixed_tp_16"], dark=dark), unsafe_allow_html=True)
    except Exception:
        pass

    # 葛蘭碧八大法則（3 分頁・動態規則視覺卡）
    st.markdown("#### 📐 葛蘭碧八大法則（月線／季線／年線）")
    gt1, gt2, gt3 = st.tabs(["月線（20日均線 ±8%）", "季線（60日均線 ±12%）", "年線（200日均線 ±20%）"])
    for tab, (mk, bp) in zip((gt1, gt2, gt3), (("sma20", 8.0), ("sma60", 12.0), ("sma200", 20.0))):
        with tab:
            g = xs.granville(series["close"], series["volume"], int(mk[3:]), bp)
            if g is None:
                st.caption("資料筆數不足，無法計算此均線的葛蘭碧法則（★待核對）。")
                continue
            hits = g["hits"]
            buys, sells = [k for k in hits if k <= 4], [k for k in hits if k > 4]
            st.caption("買進與賣出訊號同時出現，方向分歧。" if buys and sells else
                       "出現買進訊號：" + "、".join(xs.RULES[k] for k in buys) + "。" if buys else
                       "出現賣出訊號：" + "、".join(xs.RULES[k] for k in sells) + "。" if sells else
                       "目前未觸發任何買進或賣出訊號。")
            st.caption(f"收盤 {close_now:,.2f}、均線 {g['ma']:,.2f}（乖離 {g['bias']:+.2f}%），均線近 5 日"
                       f"{'上升' if g['slope'] > 0 else '下降' if g['slope'] < 0 else '持平'}，"
                       + (f"量為 20 日均量 {g['vol_ratio']:.2f} 倍" if g["vol_ratio"] is not None else "量能 ★待核對"))
            try:
                from desk_ui import visual_hub as _vh
                gb1, gb2 = st.columns(2)
                for col, title, kind_k, ks in ((gb1, "買進訊號（規則 1–4）", "entry", range(1, 5)), (gb2, "賣出訊號（規則 5–8）", "exit", range(5, 9))):
                    with col:
                        st.markdown(f"**{title}**")
                        card_items = [
                            {
                                "name": f"規則{k}｜{xs.RULES[k]}",
                                "triggered": k in hits,
                                "badge": "量能確認" if k in g["volume_ok"] else "",
                                "note": g["notes"][k],
                            }
                            for k in ks
                        ]
                        st.markdown(_vh.rule_cards_html(card_items, kind=kind_k, dark=dark), unsafe_allow_html=True)
            except Exception:
                gb1, gb2 = st.columns(2)
                for col, title, mark, ks in ((gb1, "買進訊號（規則 1–4）", ":red[▲]", range(1, 5)), (gb2, "賣出訊號（規則 5–8）", ":green[▼]", range(5, 9))):
                    with col:
                        st.markdown(f"**{title}**")
                        for k in ks:
                            name = f"規則{k}｜{xs.RULES[k]}"
                            badge = " :blue-badge[量能確認]" if k in g["volume_ok"] else ""
                            st.markdown(f"{mark} **{name}**（已觸發）{badge}" if k in hits else f"⚪ {name}")
                            st.caption(g["notes"][k])
            st.caption(f"「量能確認」：規則 1、5 需量達 20 日均量 {xs.VOLUME_UP} 倍；規則 2、6 需低於 {xs.VOLUME_DOWN} 倍。外部站沒有公開門檻，此為本站推估，不影響是否觸發。")

    # K 線與技術圖表
    st.markdown("#### 📈 K 線與技術圖表")
    _render_plotly_chart(bars[-120:], {k: v[-120:] for k, v in series.items()}, chart_opts, dark=dark, code=code)
