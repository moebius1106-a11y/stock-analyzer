"""V10.25 八大核心量化與風控強化模組（線上 Streamlit Cloud 完整整合版）.

整合以下 8 項專業量化與財務技能：
1. dcf-valuation: 5 年 FCF 折現估值 + Gordon Growth + 3x3 敏感度矩陣 + 101 檔觀察清單總表
2. finrl-stock-trading: 市場亂流指數 (Turbulence Index) 與波動率分級
3. backtest-expert: 無前視偏誤樣本內/樣本外 (IS 60% / OOS 40%) + 1.5x 滑價壓測 + Sharpe/Sortino/Calmar/Wilson CI
4. position-sizer: 14 日 ATR 與 2.0x ATR 防插針警示價緩衝 + 選用式固定風險部位試算器
5. drawdown-circuit-breaker: 單日/單週/單月回撤與連虧冷卻熔斷風控閘門
6. vcp-screener: Minervini Stage 2 波動收縮型態 (Volatility Contraction Pattern) 掃描
7. canslim-screener: CANSLIM 動能與營收成長綜合評分排名 (0~100 分)
8. macro-regime-detector: 6 大跨資產比值與股債相關性之 5 種宏觀體制判讀
"""

from __future__ import annotations

import json
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

from backtest import wilson_confidence_interval

logging.getLogger("yfinance").setLevel(logging.CRITICAL)
REFRESH_REVISION = "11120-r162"

BASE_DIR = Path(__file__).resolve().parent
TAIPEI_TZ = timezone(timedelta(hours=8))

# R10：解禁 3443／3037／3374／5274／76101／00631L；只排除已下市（2314 台揚，2026-12-21 終止上市）
from desk_ui import policy as _policy

RESTRICTED_CODES = set(_policy.BLOCKED_CODES)
ISOLATED_WATCH_CODES = set(_policy.BLOCKED_CODES)

DEFAULT_CORE_UNIVERSE: list[tuple[str, str]] = [
    ("2330.TW", "2330 台積電"),
    ("2317.TW", "2317 鴻海"),
    ("2454.TW", "2454 聯發科"),
    ("2308.TW", "2308 台達電"),
    ("3017.TW", "3017 奇鋐"),
    ("3653.TW", "3653 健策"),
    ("2345.TW", "2345 智邦"),
    ("6669.TW", "6669 緯穎"),
    ("2382.TW", "2382 廣達"),
    ("3711.TW", "3711 日月光投控"),
    ("2383.TW", "2383 台光電"),
    ("3044.TW", "3044 健鼎"),
    ("2408.TW", "2408 南亞科"),
    ("2344.TW", "2344 華邦電"),
    ("2603.TW", "2603 長榮"),
    ("3163.TWO", "3163 波若威"),
    ("7765.TW", "7765 中華資安"),
    ("6690.TWO", "6690 安碁資訊"),
    ("8039.TW", "8039 台虹"),
    ("2404.TW", "2404 漢唐"),
    ("6196.TW", "6196 帆宣"),
    ("6488.TWO", "6488 環球晶"),
    ("5434.TW", "5434 崇越"),
    ("3680.TWO", "3680 家登"),
    ("1560.TW", "1560 中砂"),
]

# 市場別與名稱以 desk_ui/policy.py 為準，避免兩份清單各寫各的
_LISTED = {c: (sym, f"{c} {name}") for c, sym, name, _, _ in _policy.WATCHLIST}
DEFAULT_CORE_UNIVERSE = [_LISTED.get(sym.split(".")[0], (sym, label)) for sym, label in DEFAULT_CORE_UNIVERSE]

# R10 全 101 檔核心觀察清單（來源 desk_ui/policy.py；保留舊名 FULL_WATCHLIST_67 供既有模組相容）
# 格式：(code, yf_symbol, name, category_group, asset_type)
FULL_WATCHLIST_78: list[tuple[str, str, str, str, str]] = list(_policy.WATCHLIST_78)
FULL_WATCHLIST_67 = FULL_WATCHLIST_78

_WATCHLIST_SYMBOL_MAP: dict[str, str] = {c: sym for c, sym, _, _, _ in FULL_WATCHLIST_67}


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


def _normalize_yf_df(df: pd.DataFrame | None) -> pd.DataFrame | None:
    if df is None or df.empty:
        return None
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    if "Close" not in out.columns:
        return None
    out["Close"] = pd.to_numeric(out["Close"], errors="coerce")
    out = out.dropna(subset=["Close"])
    out = out[out["Close"] > 0]
    return out if not out.empty else None


def _get_dcf_cache_path() -> Path:
    for cand in (
        BASE_DIR / "dcf_58_cache.json",
        BASE_DIR / "data" / "dcf_58_cache.json",
        BASE_DIR / "prompts" / "dcf_58_cache.json",
    ):
        if cand.exists():
            return cand
    return BASE_DIR / "dcf_58_cache.json"


@st.cache_data(ttl=3600, show_spinner=False)
def load_dcf_58_raw() -> dict[str, Any]:
    cache_path = _get_dcf_cache_path()
    if not cache_path.exists():
        return {"updated_at": None, "count": 0, "items": []}
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except Exception:
        return {"updated_at": None, "count": 0, "items": []}


def resolve_quant_symbol(raw_ticker: str) -> str:
    """將純數字台股代碼或一般代碼轉為標準 yfinance 代碼（優先查詢內建 101 檔清單映射）."""
    t = str(raw_ticker or "").strip().upper()
    if not t:
        return "2330.TW"
    if "." in t or t.startswith("^") or "=" in t:
        return t
    if t in _WATCHLIST_SYMBOL_MAP:
        return _WATCHLIST_SYMBOL_MAP[t]
    raw_cache = load_dcf_58_raw()
    for it in raw_cache.get("items", []):
        if str(it.get("code", "")).upper() == t and it.get("yf_symbol"):
            return str(it["yf_symbol"])
    if t.isdigit() or (len(t) >= 4 and t[:4].isdigit()):
        return f"{t}.TW"
    return t


def _fetch_yf_history_raw(ticker: str, period: str = "6mo", auto_adjust: bool = False) -> pd.DataFrame | None:
    """純執行緒安全歷史日線抓取（自動支援 .TW -> .TWO 上櫃備援）."""
    cands = [ticker]
    if ticker.upper().endswith(".TW"):
        cands.append(ticker[:-3] + ".TWO")
    elif ticker.upper().endswith(".TWO"):
        cands.append(ticker[:-4] + ".TW")
    for sym in cands:
        try:
            df = yf.Ticker(sym).history(period=period, interval="1d", auto_adjust=auto_adjust)
            norm = _normalize_yf_df(df)
            if norm is not None:
                return norm
        except Exception:
            continue
    return None


@st.cache_data(ttl=600, show_spinner=False)
def _fetch_yf_history_cached(ticker: str, period: str = "6mo", auto_adjust: bool = False) -> pd.DataFrame | None:
    return _fetch_yf_history_raw(ticker, period=period, auto_adjust=auto_adjust)


def _fetch_yf_info_raw(ticker: str) -> tuple[str, dict[str, Any]]:
    """純執行緒安全基本面 info 抓取（自動支援 .TW <-> .TWO 上櫃備援）."""
    cands = [ticker]
    if ticker.upper().endswith(".TW"):
        cands.append(ticker[:-3] + ".TWO")
    elif ticker.upper().endswith(".TWO"):
        cands.append(ticker[:-4] + ".TW")
    for sym in cands:
        try:
            info = yf.Ticker(sym).info
            if isinstance(info, dict) and (
                info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
            ):
                return sym, dict(info)
        except Exception:
            continue
    return ticker, {}


@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_yf_info_cached(ticker: str) -> dict[str, Any]:
    _, info = _fetch_yf_info_raw(ticker)
    return info


# ==============================================================================
# 1. FinRL 市場亂流指數 (Turbulence Index)
# ==============================================================================
def compute_turbulence_index(
    ticker: str = "^TWII",
    lookback: int = 60,
    df_override: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """計算近 5 日 vs 60 日年化波動率與單日異常報酬平方亂流分數."""
    try:
        used_ticker = ticker
        df = _normalize_yf_df(df_override) if df_override is not None else _fetch_yf_history_cached(ticker, "6mo", False)
        if (df is None or len(df) < lookback + 5) and ticker == "^TWII":
            df = _fetch_yf_history_cached("0050.TW", "6mo", False)
            used_ticker = "0050.TW (台股代理)"
        if df is None or len(df) < 30:
            return {"ticker": used_ticker, "has_data": False, "status": "★待核對（歷史日線不足 30 筆）"}

        rets = df["Close"].pct_change().dropna()
        if len(rets) < 20:
            return {"ticker": used_ticker, "has_data": False, "status": "★待核對"}

        eff_lb = min(lookback, len(rets))
        recent_vol = float(rets.tail(5).std() * np.sqrt(252) * 100.0)
        hist_vol = float(rets.tail(eff_lb).std() * np.sqrt(252) * 100.0)
        last_ret = float(rets.iloc[-1])
        mean_ret = float(rets.tail(eff_lb).mean())
        std_ret = float(rets.tail(eff_lb).std())
        z_score = ((last_ret - mean_ret) / std_ret) if std_ret > 1e-9 else 0.0
        turbulence = round(z_score ** 2, 2)

        regime = "NORMAL"
        regime_label = "🟢 NORMAL（常態波動）"
        if turbulence >= 4.0 or (hist_vol > 0 and recent_vol > hist_vol * 1.6):
            regime = "HIGH_TURBULENCE"
            regime_label = "🔴 HIGH_TURBULENCE（劇烈亂流警戒）"
        elif turbulence >= 2.0 or (hist_vol > 0 and recent_vol > hist_vol * 1.25):
            regime = "ELEVATED"
            regime_label = "🟡 ELEVATED（波動升溫注意）"

        return {
            "has_data": True,
            "ticker": used_ticker,
            "annualized_vol_5d_pct": round(recent_vol, 2),
            "annualized_vol_60d_pct": round(hist_vol, 2),
            "z_score": round(z_score, 2),
            "turbulence_score": turbulence,
            "regime": regime,
            "regime_label": regime_label,
        }
    except Exception:
        return {"ticker": ticker, "has_data": False, "status": "★待核對"}


# ==============================================================================
# 2. Backtest Expert 無前視偏誤樣本內外切分 + 1.5x 滑價壓測回測
# ==============================================================================
def compute_ma_crossover_backtest(
    ticker: str = "0050.TW",
    is_etf: bool | None = None,
    fast_ma: int = 5,
    slow_ma: int = 20,
    slippage_mult: float = 1.5,
    df_override: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """2 年期無前視偏誤均線策略回測（前 60% 樣本內 / 後 40% 樣本外 + 滑價壓力測試）."""
    try:
        sym = resolve_quant_symbol(ticker)
        df = _normalize_yf_df(df_override) if df_override is not None else _fetch_yf_history_cached(sym, "2y", True)
        if df is None or len(df) < max(80, slow_ma + 30):
            return {"ticker": sym, "has_data": False, "status": "★待核對（歷史日線不足 80 筆）"}

        clean_code = sym.split(".")[0]
        is_tw = sym.endswith(".TW") or sym.endswith(".TWO")
        if is_etf is None:
            is_etf = clean_code.startswith(("00", "01")) or sym in {"SPY", "QQQ", "IWM", "TLT"}

        close = df["Close"].astype(float)
        ma_f = close.rolling(fast_ma, min_periods=fast_ma).mean()
        ma_s = close.rolling(slow_ma, min_periods=slow_ma).mean()

        # T 日收盤確認訊號，T+1 日開盤成交。隔夜跳空只有前一天就持有的部位才拿得到，
        # 舊版用收盤對收盤計算，等於把進場當天的跳空也算成獲利。
        raw_cond = (ma_f > ma_s) & ma_f.notna() & ma_s.notna()
        signal = raw_cond.astype(float).shift(1).fillna(0.0)
        opens = pd.to_numeric(df["Open"], errors="coerce") if "Open" in df.columns else pd.Series(np.nan, index=df.index)
        opens = opens.where(opens > 0).fillna(close)      # 缺開盤價時視為收盤才成交（較保守）
        held = signal.shift(1).fillna(0.0)
        gap_ret = (opens / close.shift(1) - 1.0).fillna(0.0)
        day_ret = (close / opens - 1.0).fillna(0.0)

        base_slip = 0.0005 * max(1.0, float(slippage_mult))
        if is_tw:
            fee = 0.001425 * 0.6
            tax = 0.001 if is_etf else 0.003
            buy_cost = fee + base_slip
            sell_cost = fee + tax + base_slip
            cost_note = f"台股手續費(6折)+證交稅({'0.1% ETF' if is_etf else '0.3% 現股'})+{slippage_mult:.1f}x滑價"
        else:
            buy_cost = 0.0005 + base_slip
            sell_cost = 0.0005 + base_slip
            cost_note = f"海外市場雙邊摩擦與 {slippage_mult:.1f}x 滑價壓測"

        trades_diff = signal.diff().fillna(0.0)
        costs = pd.Series(0.0, index=df.index)
        costs[trades_diff > 0] = buy_cost
        costs[trades_diff < 0] = sell_cost
        if signal.iloc[-1] > 0:
            costs.iloc[-1] += sell_cost                   # 期末仍持有時，以賣出成本結算

        strat_ret = (1.0 + held * gap_ret) * (1.0 + signal * day_ret) - 1.0 - costs

        # 統計完整筆數之交易勝率與 Wilson 95% 信賴區間
        entry_indices = np.where(trades_diff.values > 0)[0]
        exit_indices = np.where(trades_diff.values < 0)[0]
        trade_pnls: list[float] = []
        for ent_i in entry_indices:
            later_exits = exit_indices[exit_indices > ent_i]
            end_i = int(later_exits[0]) if len(later_exits) > 0 else len(strat_ret) - 1
            seg = strat_ret.iloc[ent_i : end_i + 1]
            if not seg.empty:
                comp = float((1.0 + seg).prod() - 1.0)
                trade_pnls.append(comp)

        t_cnt = len(trade_pnls)
        wins = sum(1 for x in trade_pnls if x > 0)
        ci_low, ci_high = wilson_confidence_interval(wins, t_cnt) if t_cnt > 0 else (0.0, 0.0)

        warm = min(int(slow_ma), len(strat_ret) - 2)      # 均線暖機期沒有訊號，不列入統計
        split_idx = warm + int((len(strat_ret) - warm) * 0.6)
        is_ret = strat_ret.iloc[warm:split_idx]
        oos_ret = strat_ret.iloc[split_idx:]

        def _calc_slice_metrics(r: pd.Series) -> dict[str, float]:
            if r.empty:
                return {"cum_ret_pct": 0.0, "max_drawdown_pct": 0.0, "sharpe": 0.0, "sortino": 0.0, "calmar": 0.0}
            cum = (1.0 + r).cumprod()
            total_ret = (float(cum.iloc[-1]) - 1.0) * 100.0
            n_days = max(1, len(r))
            cagr = ((float(cum.iloc[-1]) ** (252.0 / n_days)) - 1.0) * 100.0 if float(cum.iloc[-1]) > 0 else -100.0
            peak = cum.cummax().clip(lower=1.0)          # 起始本金也是高點，第一天就虧損也要計入回撤
            mdd = float(((cum - peak) / peak).min() * 100.0)
            std_all = float(r.std())
            sharpe = float((r.mean() / std_all) * np.sqrt(252)) if std_all > 1e-9 else 0.0
            down_std = float(np.sqrt((r.clip(upper=0.0) ** 2).mean()))   # 標準下行波動；只取虧損日的標準差會失真
            sortino = float((r.mean() / down_std) * np.sqrt(252)) if down_std > 1e-9 else 0.0
            calmar = float(cagr / abs(mdd)) if abs(mdd) > 1e-6 else 0.0
            return {
                "cum_ret_pct": round(total_ret, 2),
                "max_drawdown_pct": round(mdd, 2),
                "sharpe": round(sharpe, 2),
                "sortino": round(sortino, 2),
                "calmar": round(calmar, 2),
            }

        is_m = _calc_slice_metrics(is_ret)
        oos_m = _calc_slice_metrics(oos_ret)
        full_m = _calc_slice_metrics(strat_ret.iloc[warm:])
        overfit_warning = bool(is_m["sharpe"] > 0.3 and oos_m["sharpe"] < is_m["sharpe"] * 0.5)

        return {
            "has_data": True,
            "ticker": sym,
            "strategy": f"MA{fast_ma} > MA{slow_ma} 純做多（無前視偏誤｜{cost_note}）",
            "period": f"{str(df.index[0])[:10]} ~ {str(df.index[-1])[:10]}",
            "trade_count": t_cnt,
            "win_rate_pct": round((wins / t_cnt * 100.0), 1) if t_cnt > 0 else 0.0,
            "wilson_ci95_pct": (round(ci_low * 100.0, 1), round(ci_high * 100.0, 1)),
            "in_sample": is_m,
            "out_of_sample": oos_m,
            "full_period": full_m,
            "overfit_warning": overfit_warning,
        }
    except Exception:
        return {"ticker": ticker, "has_data": False, "status": "★待核對"}


# ==============================================================================
# 3. Position Sizer: 14 日 ATR 防插針警示下緣 ＆ 選用式固定風險部位試算
# ==============================================================================
def compute_atr_risk_buffer(
    ticker: str,
    atr_period: int = 14,
    multiplier: float = 2.0,
    df_override: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """計算 14 日 ATR 與 2.0x ATR 防插針警示下緣（預設不涉及個人本金算術）."""
    try:
        sym = resolve_quant_symbol(ticker)
        df = _normalize_yf_df(df_override) if df_override is not None else _fetch_yf_history_cached(sym, "3mo", False)
        if df is not None and {"High", "Low", "Close"}.issubset(set(df.columns)):
            df = df.dropna(subset=["Close", "High", "Low"]).copy()
        else:
            return {"ticker": sym, "has_data": False, "status": "★待核對"}

        if len(df) < atr_period + 2:
            return {"ticker": sym, "has_data": False, "status": "★待核對（日線未滿 16 筆）"}

        high = pd.to_numeric(df["High"], errors="coerce")
        low = pd.to_numeric(df["Low"], errors="coerce")
        close = pd.to_numeric(df["Close"], errors="coerce")
        prev_close = close.shift(1)

        tr = pd.concat([(high - low), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
        atr = float(tr.rolling(atr_period, min_periods=atr_period).mean().iloc[-1])
        last_close = float(close.iloc[-1])
        atr_pct = (atr / last_close * 100.0) if last_close > 0 else 0.0
        buffer_dist = round(atr * multiplier, 2)
        suggested_alert_floor = round(max(0.0, last_close - buffer_dist), 2)

        return {
            "has_data": True,
            "ticker": sym,
            "close": round(last_close, 2),
            "atr_14": round(atr, 2),
            "atr_pct": round(atr_pct, 2),
            "multiplier": multiplier,
            "alert_buffer_2x_atr": buffer_dist,
            "suggested_alert_floor": suggested_alert_floor,
        }
    except Exception:
        return {"ticker": ticker, "has_data": False, "status": "★待核對"}


def compute_fixed_fractional_position(
    account_equity: float,
    risk_pct: float,
    entry_price: float,
    stop_price: float,
    max_position_pct: float = 20.0,
) -> dict[str, Any]:
    """選用式單筆固定風險百分比 (Fixed Fractional) 股數試算工具."""
    if account_equity <= 0 or entry_price <= 0 or stop_price <= 0:
        return {"valid": False, "reason": "請輸入大於 0 之資金、進場價與停損價。"}
    if stop_price >= entry_price:
        return {"valid": False, "reason": "純做多策略下，停損價必須低於進場價。"}

    risk_budget = account_equity * (risk_pct / 100.0)
    per_share_risk = entry_price - stop_price
    raw_shares = int(math.floor(risk_budget / per_share_risk))
    max_cap_shares = int(math.floor((account_equity * (max_position_pct / 100.0)) / entry_price))
    final_shares = max(0, min(raw_shares, max_cap_shares))
    capped_by_weight = raw_shares > max_cap_shares

    pos_value = final_shares * entry_price
    actual_risk = final_shares * per_share_risk
    pos_weight_pct = (pos_value / account_equity * 100.0) if account_equity > 0 else 0.0

    return {
        "valid": True,
        "risk_budget": round(risk_budget, 0),
        "per_share_risk": round(per_share_risk, 2),
        "suggested_shares": final_shares,
        "tw_board_lots": round(final_shares / 1000.0, 3),
        "position_value": round(pos_value, 0),
        "position_weight_pct": round(pos_weight_pct, 2),
        "actual_max_loss": round(actual_risk, 0),
        "capped_by_weight": capped_by_weight,
    }


# ==============================================================================
# 4. DCF Valuation: 5 年顯式 FCF 折現 + Gordon Growth + 3x3 敏感度矩陣
# ==============================================================================
def _currency_gap(info: dict[str, Any]) -> str:
    """財報幣別與股價幣別不同（如 -KY 公司、ADR）時，現金流不能直接除以股數和股價比較。"""
    fin, px = (str(info.get(k) or "").upper() for k in ("financialCurrency", "currency"))
    return f"★待核對（財報幣別 {fin}、股價幣別 {px}，未換算不估值）" if fin and px and fin != px else ""


def compute_dcf_valuation(
    ticker: str,
    wacc: float = 0.09,
    terminal_growth: float = 0.025,
    shared_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """對單一公司執行 5 年 FCF 折現估值，嚴禁捏造缺失財報數據."""
    try:
        sym = resolve_quant_symbol(ticker)
        clean_code = sym.split(".")[0]
        stop_text = _policy.no_diagnosis_text(clean_code) if sym.endswith((".TW", ".TWO")) else ""
        if stop_text:
            return {"has_dcf": False, "is_etf": False, "ticker": sym, "status": stop_text}
        info = shared_info if (isinstance(shared_info, dict) and shared_info) else _fetch_yf_info_cached(sym)

        is_etf = info.get("quoteType") == "ETF" or clean_code.startswith(("00", "01"))
        if is_etf:
            return {
                "has_dcf": False,
                "is_etf": True,
                "ticker": sym,
                "status": "ETF 屬一籃子基金憑證，不適用企業單一自由現金流 (DCF) 折現模型；請參考淨值 (NAV) 折溢價與配息殖利率。",
            }

        fcf = _safe_float(info.get("freeCashflow"))
        total_cash = _safe_float(info.get("totalCash"), 0.0) or 0.0
        total_debt = _safe_float(info.get("totalDebt"), 0.0) or 0.0
        shares = _safe_float(info.get("sharesOutstanding"))
        price = _safe_float(info.get("currentPrice")) or _safe_float(info.get("regularMarketPrice"))
        rev_growth = _safe_float(info.get("revenueGrowth"))
        trailing_pe = _safe_float(info.get("trailingPE"))
        forward_pe = _safe_float(info.get("forwardPE"))
        pb_ratio = _safe_float(info.get("priceToBook"))

        missing: list[str] = []
        if fcf is None:
            missing.append("freeCashflow(無公開自由現金流)")
        elif fcf <= 0:
            missing.append(f"freeCashflow<=0({fcf:,.0f}，高資本支出或自由現金流為負)")
        if shares is None or shares <= 0:
            missing.append("sharesOutstanding")
        if price is None or price <= 0:
            missing.append("currentPrice")
        gap = _currency_gap(info)

        if missing or gap:
            return {
                "has_dcf": False,
                "is_etf": False,
                "ticker": sym,
                "current_price": price,
                "trailing_pe": trailing_pe,
                "forward_pe": forward_pe,
                "pb_ratio": pb_ratio,
                "rev_growth_pct": round(rev_growth * 100.0, 2) if rev_growth is not None else None,
                "status": gap or f"★待核對（DCF 條件未滿足：{', '.join(missing)}）",
            }

        fcf_val = float(fcf)
        shares_val = float(shares)
        price_val = float(price)

        # 遵守 dcf-valuation 規範：顯式預測期年複合成長上限 15%，下限 2%
        base_growth = float(rev_growth) if rev_growth is not None else 0.08
        base_growth = max(0.02, min(0.15, base_growth))

        def _fair_value(r_wacc: float, g_term: float) -> float | None:
            if r_wacc <= g_term + 0.005:
                return None        # 折現率不夠高於成長率，公式沒有意義；留白而不是寫 0 元
            pv_fcf = 0.0
            proj_fcf = fcf_val
            for yr in range(1, 6):
                yr_g = base_growth - (base_growth - g_term) * (yr - 1) / 5.0
                proj_fcf *= 1.0 + yr_g
                pv_fcf += proj_fcf / ((1.0 + r_wacc) ** yr)
            tv = (proj_fcf * (1.0 + g_term)) / (r_wacc - g_term)
            pv_tv = tv / ((1.0 + r_wacc) ** 5)
            eq_val = (pv_fcf + pv_tv) + total_cash - total_debt
            return round(max(0.0, eq_val / shares_val), 2)

        base_fv = _fair_value(wacc, terminal_growth)
        if base_fv is None:
            return {"has_dcf": False, "is_etf": False, "ticker": sym, "current_price": price,
                    "status": "★待核對（折現率需高於終端成長率 0.5 個百分點以上）"}
        upside_pct = round((base_fv - price_val) / price_val * 100.0, 2) if price_val > 0 else None

        wacc_grid = [round(wacc - 0.01, 4), round(wacc, 4), round(wacc + 0.01, 4)]
        tg_grid = [round(terminal_growth - 0.005, 4), round(terminal_growth, 4), round(terminal_growth + 0.005, 4)]

        sens_rows: list[dict[str, Any]] = []
        sensitivity_3x3: dict[str, dict[str, float | None]] = {}
        for w in wacc_grid:
            w_key = f"WACC {w*100:.1f}%"
            row_dict: dict[str, Any] = {"WACC \\ 終端成長率": w_key}
            sensitivity_3x3[w_key] = {}
            for g in tg_grid:
                g_key = f"g={g*100:.1f}%"
                fv_cell = _fair_value(w, g)
                row_dict[g_key] = fv_cell
                sensitivity_3x3[w_key][g_key] = fv_cell
            sens_rows.append(row_dict)

        return {
            "has_dcf": True,
            "is_etf": False,
            "ticker": sym,
            "current_price": round(price_val, 2),
            "base_fcf_growth_pct": round(base_growth * 100.0, 2),
            "wacc_pct": round(wacc * 100.0, 2),
            "terminal_growth_pct": round(terminal_growth * 100.0, 2),
            "fair_value_per_share": base_fv,
            "upside_downside_pct": upside_pct,
            "trailing_pe": trailing_pe,
            "forward_pe": forward_pe,
            "pb_ratio": pb_ratio,
            "sensitivity_3x3": sensitivity_3x3,
            "sensitivity_rows": sens_rows,
            "note": "歷史單年 FCF 易受擴廠資本支出 (CapEx) 週期影響，請搭配 Forward P/E 與營收成長交叉判讀。",
        }
    except Exception:
        return {"has_dcf": False, "ticker": ticker, "status": "★待核對"}


def _compute_single_watchlist_dcf_row(spec: tuple[str, str, str, str, str]) -> dict[str, Any]:
    """純執行緒安全計算單一清單標的之 DCF（基準 9%/2.5%、樂觀 8%/3%、保守 10%/2%）."""
    code, yf_sym, name, group_lbl, asset_type = spec
    if code in RESTRICTED_CODES:
        return {
            "code": code,
            "yf_symbol": yf_sym,
            "name": name,
            "group": group_lbl,
            "type": asset_type,
            "current_price": None,
            "fair_value_base": None,
            "fair_value_bull_w8_tg3": None,
            "fair_value_bear_w10_tg2": None,
            "upside_pct": None,
            "forward_pe": None,
            "price_to_book": None,
            "revenue_growth_pct": None,
            "dcf_status": "🚫 已下市（不估值）",
        }

    kind = asset_type if asset_type in ("可轉債", "興櫃") else "個股"
    if _policy.convertible_text(code):
        return {"code": code, "yf_symbol": yf_sym, "name": name, "group": group_lbl, "type": kind,
                **dict.fromkeys(("current_price", "fair_value_base", "fair_value_bull_w8_tg3", "fair_value_bear_w10_tg2",
                                 "upside_pct", "forward_pe", "price_to_book", "revenue_growth_pct")),
                "dcf_status": "可轉債（不適用 DCF）"}

    resolved_sym, info = _fetch_yf_info_raw(yf_sym)
    price = (
        _safe_float(info.get("currentPrice"))
        or _safe_float(info.get("regularMarketPrice"))
        or _safe_float(info.get("previousClose"))
    )
    fwd_pe = _safe_float(info.get("forwardPE"))
    pb = _safe_float(info.get("priceToBook"))
    rev_g = _safe_float(info.get("revenueGrowth"))
    rev_g_pct = round(rev_g * 100.0, 2) if rev_g is not None else None

    is_etf = asset_type == "ETF" or info.get("quoteType") == "ETF" or code.startswith(("00", "01"))
    if is_etf:
        return {
            "code": code,
            "yf_symbol": resolved_sym,
            "name": name,
            "group": group_lbl,
            "type": "ETF",
            "current_price": round(price, 2) if price else None,
            "fair_value_base": None,
            "fair_value_bull_w8_tg3": None,
            "fair_value_bear_w10_tg2": None,
            "upside_pct": None,
            "forward_pe": round(fwd_pe, 2) if fwd_pe else None,
            "price_to_book": round(pb, 2) if pb else None,
            "revenue_growth_pct": rev_g_pct,
            "dcf_status": "ETF (參考NAV與殖利率)",
        }

    fcf = _safe_float(info.get("freeCashflow"))
    shares = _safe_float(info.get("sharesOutstanding"))
    total_cash = _safe_float(info.get("totalCash"), 0.0) or 0.0
    total_debt = _safe_float(info.get("totalDebt"), 0.0) or 0.0

    gap = _currency_gap(info)
    if not price or price <= 0 or not shares or shares <= 0 or fcf is None or fcf <= 0 or gap:
        reason_tag = gap or "★待核對（無公開報價）" if gap or (not price or price <= 0) else "★待核對（高CapEx/負FCF）"
        return {
            "code": code,
            "yf_symbol": resolved_sym,
            "name": name,
            "group": group_lbl,
            "type": kind,
            "current_price": round(price, 2) if price else None,
            "fair_value_base": None,
            "fair_value_bull_w8_tg3": None,
            "fair_value_bear_w10_tg2": None,
            "upside_pct": None,
            "forward_pe": round(fwd_pe, 2) if fwd_pe else None,
            "price_to_book": round(pb, 2) if pb else None,
            "revenue_growth_pct": rev_g_pct,
            "dcf_status": reason_tag,
        }

    base_g = max(0.02, min(0.15, float(rev_g) if rev_g is not None else 0.08))

    def _fv(r_wacc: float, g_term: float) -> float:
        pv_fcf = 0.0
        proj = float(fcf)
        for yr in range(1, 6):
            yr_g = base_g - (base_g - g_term) * (yr - 1) / 5.0
            proj *= 1.0 + yr_g
            pv_fcf += proj / ((1.0 + r_wacc) ** yr)
        tv = (proj * (1.0 + g_term)) / max(r_wacc - g_term, 0.005)
        pv_tv = tv / ((1.0 + r_wacc) ** 5)
        eq_val = (pv_fcf + pv_tv) + total_cash - total_debt
        return round(max(0.0, eq_val / float(shares)), 2)

    fv_base = _fv(0.09, 0.025)
    fv_bull = _fv(0.08, 0.030)
    fv_bear = _fv(0.10, 0.020)
    upside = round(((fv_base - float(price)) / float(price)) * 100.0, 2)

    return {
        "code": code,
        "yf_symbol": resolved_sym,
        "name": name,
        "group": group_lbl,
        "type": kind,
        "current_price": round(float(price), 2),
        "fair_value_base": fv_base,
        "fair_value_bull_w8_tg3": fv_bull,
        "fair_value_bear_w10_tg2": fv_bear,
        "upside_pct": upside,
        "forward_pe": round(fwd_pe, 2) if fwd_pe else None,
        "price_to_book": round(pb, 2) if pb else None,
        "revenue_growth_pct": rev_g_pct,
        "dcf_status": "OK",
    }


@st.cache_data(ttl=3600, show_spinner=False)
def compute_live_dcf_watchlist_raw() -> dict[str, Any]:
    """免本地 JSON 檔！平行即時計算全 101 檔核心觀察清單之 DCF 估值（快取 1 小時）."""
    with ThreadPoolExecutor(max_workers=8) as ex:
        items = list(ex.map(_compute_single_watchlist_dcf_row, FULL_WATCHLIST_67))
    return {
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M CST（即時平行計算）"),
        "source_mode": "live_parallel",
        "count": len(items),
        "items": items,
    }


def load_dcf_58_summary(force_live: bool = False) -> dict[str, Any]:
    """優先載入本地快取檔，若無快取檔或要求即時刷新則自動執行全 101 檔平行 DCF 估值."""
    data = {"updated_at": None, "count": 0, "items": []}
    if not force_live:
        data = load_dcf_58_raw()
    items = data.get("items", [])
    source_mode = "local_cache"
    if not items:
        data = compute_live_dcf_watchlist_raw()
        items = data.get("items", [])
        source_mode = data.get("source_mode", "live_parallel")

    valued = [it for it in items if it.get("dcf_status") == "OK"]
    etfs = [it for it in items if it.get("type") == "ETF"]
    pending = [it for it in items if it.get("dcf_status") != "OK" and it.get("type") != "ETF"]
    return {
        "has_data": bool(items),
        "source_mode": source_mode,
        "updated_at": data.get("updated_at") or datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M CST"),
        "total_screened": len(items),
        "dcf_computed_count": len(valued),
        "etf_count": len(etfs),
        "pending_verify_count": len(pending),
        "items": items,
    }


# ==============================================================================
# 5. Macro Regime Detector: 6 大跨資產比值與 5 種宏觀體制判讀
# ==============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def compute_macro_regime() -> dict[str, Any]:
    """平行抓取 9 檔美股跨資產基準 ETF，計算 6 項結構指標並分類為 5 大宏觀體制."""
    etfs = ["RSP", "SPY", "SHY", "TLT", "HYG", "LQD", "IWM", "XLY", "XLP"]
    closes: dict[str, pd.Series] = {}

    def _pull_one(sym: str) -> tuple[str, pd.Series | None]:
        try:
            df = yf.Ticker(sym).history(period="6mo", interval="1d", auto_adjust=True)
            norm = _normalize_yf_df(df)
            if norm is not None:
                return sym, norm["Close"].dropna()
        except Exception:
            pass
        return sym, None

    with ThreadPoolExecutor(max_workers=6) as ex:
        for sym, ser in ex.map(_pull_one, etfs):
            if ser is not None and not ser.empty:
                closes[sym] = ser

    def _ratio_chg_20d(num: str, den: str) -> float | None:
        if num not in closes or den not in closes:
            return None
        aligned = pd.concat([closes[num], closes[den]], axis=1).dropna()
        if len(aligned) < 22:
            return None
        ratio = aligned.iloc[:, 0] / aligned.iloc[:, 1]
        base_val = float(ratio.iloc[-21])
        if base_val <= 0:
            return None
        return round((float(ratio.iloc[-1]) / base_val - 1.0) * 100.0, 2)

    rsp_spy = _ratio_chg_20d("RSP", "SPY")
    shy_tlt = _ratio_chg_20d("SHY", "TLT")
    hyg_lqd = _ratio_chg_20d("HYG", "LQD")
    iwm_spy = _ratio_chg_20d("IWM", "SPY")
    xly_xlp = _ratio_chg_20d("XLY", "XLP")

    spy_tlt_corr = None
    if "SPY" in closes and "TLT" in closes:
        ret_df = pd.concat([closes["SPY"].pct_change(), closes["TLT"].pct_change()], axis=1).dropna().tail(60)
        if len(ret_df) >= 20:
            c_val = _safe_float(ret_df.iloc[:, 0].corr(ret_df.iloc[:, 1]))
            if c_val is not None:
                spy_tlt_corr = round(c_val, 2)

    if hyg_lqd is not None and hyg_lqd < -1.0 and xly_xlp is not None and xly_xlp < -1.5:
        regime = "Contraction（信用緊縮防禦期）"
        playbook = "高收益債相對投資級債轉弱且防禦消費領先，建議提高防禦現金水位、嚴控高 Beta 追價。"
    elif spy_tlt_corr is not None and spy_tlt_corr > 0.35:
        regime = "Inflationary（股債正相關／通膨殖利率壓力期）"
        playbook = "股債呈同漲同跌正相關，長天期債券避險效果下降，留意美債殖利率創高對高估值科技股之壓抑。"
    elif rsp_spy is not None and rsp_spy > 0.8 and iwm_spy is not None and iwm_spy > 0.8:
        regime = "Broadening（健康擴散輪動期）"
        playbook = "等權重標普與中小型股同步跑贏巨頭，市場廣度健康擴張，有利 VCP 突破與順勢波段操作。"
    elif rsp_spy is not None and rsp_spy < -0.8:
        regime = "Concentration（權值巨頭集中領漲期）"
        playbook = "資金高度集中於少數 AI / 權值龍頭，中小型股表現分歧，選股宜聚焦具備實質營收支撐之領頭羊。"
    else:
        regime = "Transitional（跨資產風格轉換震盪期）"
        playbook = "跨資產訊號處於多空拉鋸轉換階段，建議採分批布局、買黑不買紅，嚴守 2.0x ATR 防守底線。"

    return {
        "has_data": len(closes) >= 4,
        "regime": regime,
        "playbook": playbook,
        "ratios_20d_chg_pct": {
            "RSP_vs_SPY_市場廣度": rsp_spy,
            "SHY_vs_TLT_殖利率壓力": shy_tlt,
            "HYG_vs_LQD_信用風險偏好": hyg_lqd,
            "IWM_vs_SPY_小型股活絡度": iwm_spy,
            "XLY_vs_XLP_景氣循環偏好": xly_xlp,
        },
        "spy_tlt_60d_corr": spy_tlt_corr,
    }


# ==============================================================================
# 6. Drawdown Circuit Breaker: 帳戶回撤與連虧冷卻熔斷風控閘門
# ==============================================================================
def load_circuit_breaker_state() -> dict[str, Any]:
    """只存在這次瀏覽的 session。網站是多人共用，寫進伺服器檔案會讓別人看到你的損益與熔斷狀態。"""
    if "circuit_breaker_state" in st.session_state and isinstance(st.session_state["circuit_breaker_state"], dict):
        return dict(st.session_state["circuit_breaker_state"])
    return {
        "daily_pnl_pct": 0.0,
        "weekly_pnl_pct": 0.0,
        "monthly_pnl_pct": 0.0,
        "consecutive_losses": 0,
        "last_loss_exit_at": None,
    }


def save_circuit_breaker_state(state: dict[str, Any]) -> None:
    st.session_state["circuit_breaker_state"] = dict(state)


def evaluate_drawdown_circuit_breaker(override_state: dict[str, Any] | None = None) -> dict[str, Any]:
    """檢核單日 (-2%) / 單週 (-5%) / 單月 (-8%) 回撤與連虧 2 筆冷卻規則."""
    st_data = override_state if isinstance(override_state, dict) else load_circuit_breaker_state()
    daily = _safe_float(st_data.get("daily_pnl_pct"), 0.0) or 0.0
    weekly = _safe_float(st_data.get("weekly_pnl_pct"), 0.0) or 0.0
    monthly = _safe_float(st_data.get("monthly_pnl_pct"), 0.0) or 0.0
    losses = int(_safe_float(st_data.get("consecutive_losses"), 0.0) or 0)

    triggered: list[str] = []
    rec = "TRADING_ALLOWED"
    badge = "🟢 TRADING_ALLOWED（個人回撤未觸及熔斷｜部位上限 100%；大盤燈號另建議保留防禦現金，兩者取較保守者）"
    size_mult = 1.0

    if daily <= -2.0:
        triggered.append(f"單日已實現/未實現回撤 {daily:.2f}% 觸及 -2.0% 熔斷線")
        rec = "HALTED"
    if weekly <= -5.0:
        triggered.append(f"單週累計回撤 {weekly:.2f}% 觸及 -5.0% 熔斷線")
        rec = "HALTED"
    if monthly <= -8.0:
        triggered.append(f"單月累計回撤 {monthly:.2f}% 觸及 -8.0% 熔斷線")
        rec = "HALTED"

    if rec == "HALTED":
        badge = "🔴 HALTED（強制熔斷停機｜暫停一切新開倉，僅允許減倉與風控檢討）"
        size_mult = 0.0
    elif losses >= 2:
        triggered.append(f"連續虧損達 {losses} 筆（啟動 24 小時冷卻保護，單筆風險上限減半）")
        rec = "COOLDOWN"
        badge = "🟡 COOLDOWN（連虧冷卻降載模式｜建議休息 24h 或將部位縮減至 50%）"
        size_mult = 0.5
    elif daily <= -1.2 or weekly <= -3.0:
        triggered.append("回撤接近警戒區間（建議縮小試單規模）")
        rec = "WARNING"
        badge = "🟡 WARNING（接近風控警戒｜建議部位縮減至 75%）"
        size_mult = 0.75

    return {
        "recommendation": rec,
        "badge": badge,
        "size_multiplier": size_mult,
        "daily_pnl_pct": round(daily, 2),
        "weekly_pnl_pct": round(weekly, 2),
        "monthly_pnl_pct": round(monthly, 2),
        "consecutive_losses": losses,
        "triggered_rules": triggered,
    }


# ==============================================================================
# 7 & 8. VCP Screener + CANSLIM Screener (單股診斷與批次平行掃描)
# ==============================================================================
def monthly_revenue_yoy() -> dict[str, float]:
    """上市公司最新月營收年增（證交所公開資料）；取不到回傳空字典，畫面標 ★待核對。"""
    try:
        from desk_ui import reader
        out = {}
        for code, row in reader._dataset("revenue").items():
            y = reader.summarize(row, {}, {})["yoy"]
            if y is not None:
                out[code] = round(y, 2)
        return out
    except Exception:
        return {}


def analyze_single_vcp_canslim(
    ticker: str,
    label: str | None = None,
    df_override: pd.DataFrame | None = None,
    dcf_map: dict[str, dict[str, Any]] | None = None,
    revenue_map: dict[str, float] | None = None,
) -> dict[str, Any] | None:
    """計算單一標的之 Minervini Stage 2 VCP 收縮指標與 CANSLIM 評分 (0~100)."""
    sym = resolve_quant_symbol(ticker)
    code = sym.split(".")[0]
    if code in RESTRICTED_CODES:
        return None

    df = _normalize_yf_df(df_override) if df_override is not None else _fetch_yf_history_raw(sym, "6mo", False)
    if df is None or not {"Close", "High", "Low"}.issubset(set(df.columns)):
        return None
    df = df.dropna(subset=["Close", "High", "Low"]).copy()
    if len(df) < 62:
        return None

    c = float(df["Close"].iloc[-1])
    ma20 = float(df["Close"].tail(20).mean())
    ma60 = float(df["Close"].tail(60).mean())
    high_6m = float(df["High"].max())
    dist_from_high_pct = round((c - high_6m) / high_6m * 100.0, 2) if high_6m > 0 else -99.0

    amp = (df["High"] - df["Low"]) / df["Close"].replace(0, np.nan)
    amp = amp.dropna()
    if len(amp) < 40:
        return None
    amp_recent = float(amp.tail(10).mean())
    amp_prior = float(amp.iloc[-40:-10].mean())
    contraction = round(amp_recent / amp_prior, 2) if amp_prior > 1e-9 else 1.0

    vol_dry_ratio = None
    if "Volume" in df.columns:
        v5 = float(df["Volume"].tail(5).mean())
        v20 = float(df["Volume"].tail(20).mean())
        if v20 > 0:
            vol_dry_ratio = round(v5 / v20, 2)

    is_stage2 = bool(c > ma20 > ma60)
    is_vcp_pass = bool(is_stage2 and contraction <= 0.85 and dist_from_high_pct >= -10.0)

    base_60 = float(df["Close"].iloc[-60])
    ret_60d = round((c / base_60 - 1.0) * 100.0, 2) if base_60 > 0 else 0.0

    if dcf_map is None:
        raw_items = load_dcf_58_raw().get("items", [])
        dcf_map = {str(it.get("code")): it for it in raw_items if it.get("code")}

    if revenue_map is None:
        revenue_map = monthly_revenue_yoy() if sym.endswith((".TW", ".TWO")) else {}
    rev_g = _safe_float(revenue_map.get(code))
    if rev_g is None:
        rev_g = _safe_float(dcf_map.get(code, {}).get("revenue_growth_pct"))
    disp_label = label or dcf_map.get(code, {}).get("name") or sym
    if code.isdigit() and code not in str(disp_label):
        disp_label = f"{code} {disp_label}"

    score = 0
    if c > ma20:
        score += 25
    if ma20 > ma60:
        score += 20
    if dist_from_high_pct >= -5.0:
        score += 25
    elif dist_from_high_pct >= -10.0:
        score += 15
    if ret_60d >= 15.0:
        score += 15
    elif ret_60d > 5.0:
        score += 10
    if rev_g is not None:
        if rev_g >= 20.0:
            score += 15
        elif rev_g >= 10.0:
            score += 10

    return {
        "symbol": sym,
        "ticker": disp_label,
        "close": round(c, 2),
        "is_stage2": is_stage2,
        "contraction_ratio": contraction,
        "vol_ratio_5_20": vol_dry_ratio,
        "dist_from_6m_high_pct": dist_from_high_pct,
        "is_vcp_candidate": is_vcp_pass,
        "canslim_score": score,
        "canslim_max": 100 if rev_g is not None else 85,   # 沒有營收資料時滿分只有 85
        "ret_60d_pct": ret_60d,
        "rev_growth_pct": rev_g,
    }


@st.cache_data(ttl=1800, show_spinner=False)
def screen_vcp_and_canslim(extra_symbols: tuple[str, ...] = ()) -> dict[str, Any]:
    """平行掃描合規核心股池（支援附加自訂代碼），輸出 VCP 候選股與 CANSLIM 領先榜."""
    raw_items = load_dcf_58_raw().get("items", [])
    dcf_map = {str(it.get("code")): it for it in raw_items if it.get("code")}

    universe_dict: dict[str, str] = {sym: lbl for sym, lbl in DEFAULT_CORE_UNIVERSE}
    for raw_s in extra_symbols:
        s_clean = resolve_quant_symbol(raw_s)
        c_code = s_clean.split(".")[0]
        if c_code in RESTRICTED_CODES:
            continue
        if s_clean not in universe_dict:
            nm = dcf_map.get(c_code, {}).get("name", s_clean)
            universe_dict[s_clean] = f"{c_code} {nm}" if (c_code.isdigit() and c_code not in nm) else nm

    tasks = list(universe_dict.items())
    revenue_map = monthly_revenue_yoy()      # 先查一次，不要每檔重查
    all_rows: list[dict[str, Any]] = []

    def _worker(pair: tuple[str, str]) -> dict[str, Any] | None:
        return analyze_single_vcp_canslim(pair[0], label=pair[1], dcf_map=dcf_map, revenue_map=revenue_map)

    with ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(_worker, tasks):
            if res is not None:
                all_rows.append(res)

    vcp_pass = [r for r in all_rows if r["is_vcp_candidate"]]
    vcp_pass.sort(key=lambda x: (x["contraction_ratio"], -x["canslim_score"]))

    near_vcp = sorted(all_rows, key=lambda x: (not x["is_stage2"], x["contraction_ratio"]))
    canslim_sorted = sorted(all_rows, key=lambda x: (x["canslim_score"], x["ret_60d_pct"]), reverse=True)

    return {
        "scanned_count": len(all_rows),
        "vcp_candidates": vcp_pass,
        "vcp_watchlist_sorted": near_vcp,
        "canslim_top_leaders": canslim_sorted,
    }


# ==============================================================================
# UI 掛載元件 1：嵌入於單一標的診斷結果頁面的「V10.25 量化強化套件」
# ==============================================================================
def render_single_stock_quant_expander(
    ticker_raw: str,
    mode_type: str,
    df_asset: pd.DataFrame | None,
    shared_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """在台股/美股/ETF/期貨單一標的診斷頁面提供 DCF、ATR 防插針、VCP/CANSLIM 與樣本外回測."""
    sym = resolve_quant_symbol(ticker_raw)
    atr_res = compute_atr_risk_buffer(sym, df_override=df_asset)
    bt_res = compute_ma_crossover_backtest(
        sym,
        is_etf=True if mode_type == "etf" else None,      # 其他頁依代號判斷，ETF 證交稅 0.1%
        df_override=df_asset if (df_asset is not None and len(df_asset) >= 120) else None,
    )
    vcp_res = analyze_single_vcp_canslim(sym, df_override=df_asset) if mode_type != "futures" else None

    summary_payload: dict[str, Any] = {
        "atr_risk_buffer": atr_res,
        "walkforward_ma_backtest": bt_res,
        "vcp_canslim_snapshot": vcp_res,
    }

    with st.expander(f"⚡ 【V10.25 八大核心量化強化套件：{sym} DCF估值 ／ ATR防插針 ／ VCP ／ 樣本外回測】", expanded=False):
        st.caption("整合 `dcf-valuation`、`position-sizer`、`vcp-screener`、`canslim-screener` 與 `backtest-expert` 確定性計算結果。")

        # 區塊 A: 14日 ATR 防插針緩衝 + VCP/CANSLIM
        st.markdown("##### 🛡️ 1. 波動率防插針緩衝（Position Sizer）＆ VCP / CANSLIM 動能體質")
        c1, c2, c3 = st.columns(3)
        if atr_res.get("has_data"):
            c1.metric("14 日真實波幅 (ATR14)", f"{atr_res['atr_14']:.2f}", f"佔股價 {atr_res['atr_pct']:.2f}%")
            c2.metric("2.0x ATR 防插針警示下緣", f"{atr_res['suggested_alert_floor']:.2f}", f"-{atr_res['alert_buffer_2x_atr']:.2f}")
        else:
            c1.metric("14 日 ATR", "★待核對")
            c2.metric("2.0x ATR 下緣", "★待核對")

        if vcp_res:
            vcp_tag = "🟢 符合 VCP 收斂" if vcp_res["is_vcp_candidate"] else (
                f"🟡 收縮比 {vcp_res['contraction_ratio']:.2f}" if vcp_res["is_stage2"] else "⚪ 非 Stage2 多頭"
            )
            c3.metric("CANSLIM 動能評分", f"{vcp_res['canslim_score']} / {vcp_res['canslim_max']}", vcp_tag)
            st.caption(
                f"• Stage 2 均線排列 (`Close > MA20 > MA60`)：**{'是' if vcp_res['is_stage2'] else '否'}** ｜ "
                f"近 10 日/前 30 日振幅收縮比：**{vcp_res['contraction_ratio']:.2f}**（`<=0.85` 為收斂達標） ｜ "
                f"距半年高點：**{vcp_res['dist_from_6m_high_pct']:+.2f}%**"
            )
        else:
            c3.metric("型態評分", "期貨/指數不適用" if mode_type == "futures" else "資料不足")

        st.write("---")

        # 區塊 B: DCF 折現現金流估值 (期貨除外)
        if mode_type != "futures":
            st.markdown("##### 💰 2. DCF 折現現金流估值與 3×3 敏感度矩陣（DCF Valuation）")
            dc1, dc2 = st.columns(2)
            wacc_in = dc1.slider("基準折現率 WACC (%)", 6.0, 14.0, 9.0, 0.5, key=f"single_dcf_wacc_{sym}") / 100.0
            tg_in = dc2.slider("終端成長率 g (%)", 1.0, 4.0, 2.5, 0.5, key=f"single_dcf_tg_{sym}") / 100.0

            dcf_res = compute_dcf_valuation(sym, wacc=wacc_in, terminal_growth=tg_in, shared_info=shared_info)
            summary_payload["dcf_valuation"] = dcf_res

            if dcf_res.get("has_dcf"):
                d_m1, d_m2, d_m3 = st.columns(3)
                d_m1.metric("目前市價", f"{dcf_res['current_price']:,.2f}")
                d_m2.metric("DCF 基準合理價", f"{dcf_res['fair_value_per_share']:,.2f}", f"成長上限假設 {dcf_res['base_fcf_growth_pct']:.1f}%")
                up_v = dcf_res.get("upside_downside_pct") or 0.0
                d_m3.metric("潛在折溢價空間", f"{up_v:+.2f}%", "折價低估區" if up_v > 10 else ("合理區間" if up_v >= -10 else "溢價偏高"))
                st.dataframe(pd.DataFrame(dcf_res["sensitivity_rows"]), use_container_width=True, hide_index=True)
                st.caption(f"📌 {dcf_res['note']}")
            else:
                st.info(dcf_res.get("status", "★待核對"))
                if not dcf_res.get("is_etf"):
                    pe_t = dcf_res.get("trailing_pe")
                    pe_f = dcf_res.get("forward_pe")
                    pb_v = dcf_res.get("pb_ratio")
                    st.caption(
                        f"交叉估值參考：歷史 P/E = **{f'{pe_t:.2f}x' if pe_t else '--'}** ｜ "
                        f"預估 Forward P/E = **{f'{pe_f:.2f}x' if pe_f else '--'}** ｜ "
                        f"股價淨值比 P/B = **{f'{pb_v:.2f}x' if pb_v else '--'}**"
                    )
            st.write("---")

        # 區塊 C: 樣本內 / 樣本外 (IS/OOS) 1.5x 滑價壓測回測
        st.markdown("##### 🧪 3. 樣本內外切分（IS 60% / OOS 40%）＋ 1.5x 滑價壓測回測（Backtest Expert）")
        if bt_res.get("has_data"):
            is_m = bt_res["in_sample"]
            oos_m = bt_res["out_of_sample"]
            ci_lo, ci_hi = bt_res["wilson_ci95_pct"]
            b1, b2, b3 = st.columns(3)
            b1.metric("樣本內 Sharpe / 報酬", f"{is_m['sharpe']:.2f}", f"{is_m['cum_ret_pct']:+.2f}% (MDD {is_m['max_drawdown_pct']:.1f}%)")
            b2.metric("樣本外 Sharpe / 報酬", f"{oos_m['sharpe']:.2f}", f"{oos_m['cum_ret_pct']:+.2f}% (MDD {oos_m['max_drawdown_pct']:.1f}%)")
            b3.metric("勝率 (Wilson 95% CI)", f"{bt_res['win_rate_pct']:.1f}%", f"[{ci_lo:.1f}%, {ci_hi:.1f}%] ({bt_res['trade_count']}筆)")
            if bt_res.get("overfit_warning"):
                st.warning("⚠️ 過擬合警示 (Overfit Warning)：樣本外 Sharpe 顯著低於樣本內一半以下，切勿單憑均線訊號重倉追價。")
            else:
                st.success("✅ 樣本內外表現一致性尚可（已扣除真實稅費與 1.5 倍滑價壓力測試）。")
        else:
            st.info(bt_res.get("status", "歷史資料不足，略過樣本外回測。"))

    return summary_payload


# ==============================================================================
# UI 掛載元件 2：獨立頂部模式「⚡ 八大核心量化引擎與風控中心」
# ==============================================================================
def render_quant_enhancer_hub_mode() -> None:
    """渲染整合八大核心 SKILL 的獨立戰情與選股風控中心."""
    st.subheader("⚡ 八大核心量化選股、101 檔 DCF 估值與熔斷風控中心 (R10)")
    st.caption(
        "完整整合 8 大核心量化模組：全 101 檔即時平行 DCF 估值總表（免外掛 JSON 檔）、VCP 波動收縮選股、CANSLIM 動能排行、"
        "跨資產宏觀體制、FinRL 亂流指數、回撤熔斷閘門、14 日 ATR 防插針緩衝與 IS/OOS 樣本外壓測回測。"
    )

    # 頂部即時風控快覽橫幅 (回撤熔斷狀態)
    cb_now = evaluate_drawdown_circuit_breaker()
    if cb_now["recommendation"] == "HALTED":
        st.error(f"{cb_now['badge']} ｜ 觸發原因：{'；'.join(cb_now['triggered_rules'])}")
    elif cb_now["recommendation"] in {"COOLDOWN", "WARNING"}:
        st.warning(f"{cb_now['badge']} ｜ 提醒：{'；'.join(cb_now['triggered_rules'])}")
    else:
        st.success(f"{cb_now['badge']}（可於第 4 頁籤設定個人帳戶回撤紀錄即時測試熔斷保護）")

    q_tabs = st.tabs([
        "💰 DCF 估值 & 101檔總表",
        "🎯 VCP & CANSLIM 選股",
        "🌍 宏觀體制 & 亂流指數",
        "🛡️ 熔斷閘門 & ATR 部位",
        "🧪 IS/OOS 滑價壓測回測",
    ])

    # --------------------------------------------------------------------------
    # Tab 1: DCF 估值計算機 + 101 檔觀察清單總表
    # --------------------------------------------------------------------------
    with q_tabs[0]:
        st.markdown("#### 💰 1. 單一公司 5 年 FCF 折現估值 ＆ 3×3 敏感度矩陣")
        c_in1, c_in2, c_in3 = st.columns([1.4, 1.0, 1.0])
        dcf_tk = c_in1.text_input("輸入台股或美股代碼（如 2330, 2308, NVDA, AAPL）", value="2330.TW", key="hub_dcf_ticker")
        dcf_wacc = c_in2.slider("基準 WACC (%)", 6.0, 14.0, 9.0, 0.5, key="hub_dcf_wacc") / 100.0
        dcf_tg = c_in3.slider("終端成長率 g (%)", 1.0, 4.0, 2.5, 0.5, key="hub_dcf_tg") / 100.0

        with st.spinner("正在檢索財報自由現金流並執行折現運算..."):
            dcf_out = compute_dcf_valuation(dcf_tk, wacc=dcf_wacc, terminal_growth=dcf_tg)

        if dcf_out.get("has_dcf"):
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("標的代碼", dcf_out["ticker"])
            m2.metric("目前市價", f"{dcf_out['current_price']:,.2f}")
            m3.metric("DCF 基準合理價", f"{dcf_out['fair_value_per_share']:,.2f}", f"FCF成長假設 {dcf_out['base_fcf_growth_pct']:.1f}%")
            up_pct = dcf_out.get("upside_downside_pct") or 0.0
            m4.metric("折溢價空間", f"{up_pct:+.2f}%", "潛在低估" if up_pct > 10 else ("合理評價" if up_pct >= -10 else "溢價偏高"))
            st.markdown("##### 📐 WACC × 終端成長率 3×3 合理價敏感度矩陣")
            try:
                from desk_ui import visual_hub as _vh
                _q_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
                _fig_hm = _vh.plotly_dcf_heatmap_fig(dcf_out["sensitivity_rows"], dcf_out.get("current_price"), dark=_q_dark)
                if _fig_hm is not None:
                    st.plotly_chart(_fig_hm, width="stretch", config={"displayModeBar": False})
            except Exception:
                pass
            st.dataframe(pd.DataFrame(dcf_out["sensitivity_rows"]), use_container_width=True, hide_index=True)
            st.caption(f"📌 {dcf_out['note']}")
        else:
            st.info(f"**{dcf_out.get('ticker', dcf_tk)}**：{dcf_out.get('status', '★待核對')}")

        st.write("---")
        hdr_dcf1, hdr_dcf2 = st.columns([2.2, 1.0])
        with hdr_dcf1:
            st.markdown("#### 📋 2. 核心觀察清單（101 檔自選股）DCF 財務估值模型全表")
        with hdr_dcf2:
            if st.button("🔄 重算全表 DCF", use_container_width=True, key="hub_dcf67_refresh"):
                load_dcf_58_raw.clear()
                compute_live_dcf_watchlist_raw.clear()
                st.session_state["hub_dcf_live"] = True      # 之後都用即時計算，不再讀舊快取檔
                st.rerun()

        with st.spinner("正在平行同步全 101 檔核心觀察清單之即時報價與 DCF 估值（快取 1 小時，首次載入約需數秒）..."):
            dcf_58 = load_dcf_58_summary(force_live=bool(st.session_state.get("hub_dcf_live")))

        if dcf_58.get("has_data"):
            tot_n = dcf_58["total_screened"]
            ok_n = dcf_58["dcf_computed_count"]
            etf_n = dcf_58["etf_count"]
            pend_n = dcf_58["pending_verify_count"]
            st.caption(
                f"更新時間：`{dcf_58['updated_at']}` ｜ 共掃描 **{tot_n}** 檔："
                f"具正向 FCF 已算出 DCF **{ok_n}** 檔、ETF **{etf_n}** 檔、"
                f"高 CapEx／無正向 FCF 或隔離待核對 **{pend_n}** 檔（嚴禁捏造缺失數據）。"
            )

            opt_all = f"全部標的 ({tot_n}檔)"
            opt_ok = f"已算出 DCF 合理價 ({ok_n}檔)"
            opt_under = "折價潛在空間 > 0% 標的"
            opt_tsmc = "🏭 台積電擴廠供應鏈 (6檔)"
            opt_etf = f"僅顯示 ETF ({etf_n}檔)"

            flt_col1, flt_col2 = st.columns([1.25, 1.75])
            view_filter = flt_col1.selectbox(
                "篩選顯示範圍",
                [opt_all, opt_ok, opt_under, opt_tsmc, opt_etf],
                key="hub_dcf58_filter",
            )
            kw_filter = flt_col2.text_input("搜尋代碼、名稱或族群", value="", placeholder="例：台虹、8039、漢唐、台積電...", key="hub_dcf58_kw")

            rows_58 = dcf_58["items"]
            if view_filter == opt_ok:
                rows_58 = [r for r in rows_58 if r.get("dcf_status") == "OK"]
            elif view_filter == opt_under:
                rows_58 = [r for r in rows_58 if r.get("dcf_status") == "OK" and (_safe_float(r.get("upside_pct"), -999) or -999) > 0]
            elif view_filter == opt_tsmc:
                rows_58 = [r for r in rows_58 if "台積電擴廠" in str(r.get("group", ""))]
            elif view_filter == opt_etf:
                rows_58 = [r for r in rows_58 if r.get("type") == "ETF"]

            if kw_filter.strip():
                kw = kw_filter.strip().upper()
                rows_58 = [
                    r for r in rows_58
                    if kw in str(r.get("code", "")).upper()
                    or kw in str(r.get("name", "")).upper()
                    or kw in str(r.get("group", "")).upper()
                ]

            try:
                from desk_ui import visual_hub as _vh
                _q_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
                _fig_dcf12 = _vh.plotly_dcf_upside_fig(rows_58, dark=_q_dark)
                if _fig_dcf12 is not None:
                    st.plotly_chart(_fig_dcf12, width="stretch", config={"displayModeBar": False})
            except Exception:
                pass

            disp_df = pd.DataFrame([
                {
                    "代碼": r.get("code"),
                    "名稱": r.get("name"),
                    "族群分類": r.get("group", r.get("type")),
                    "類別": r.get("type"),
                    "基準現價": r.get("current_price"),
                    "DCF合理價(9%)": r.get("fair_value_base"),
                    "樂觀(8%/3%)": r.get("fair_value_bull_w8_tg3"),
                    "保守(10%/2%)": r.get("fair_value_bear_w10_tg2"),
                    "潛在空間(%)": r.get("upside_pct"),
                    "預估PE": r.get("forward_pe"),
                    "P/B": r.get("price_to_book"),
                    "營收成長(%)": r.get("revenue_growth_pct"),
                    "模型狀態": r.get("dcf_status"),
                }
                for r in rows_58
            ])
            st.dataframe(disp_df, use_container_width=True, hide_index=True)
        else:
            st.warning("★待核對：暫時無法連線取得即時財務數據，請點擊上方「🔄 重算全表 DCF」重試。")

    # --------------------------------------------------------------------------
    # Tab 2: VCP + CANSLIM 雙引擎選股掃描器
    # --------------------------------------------------------------------------
    with q_tabs[1]:
        st.markdown("#### 🎯 Minervini Stage 2 VCP 波動收縮 ＆ CANSLIM 動能領頭羊掃描")
        st.caption(
            "自動排除已下市股（`2314` 台揚），平行檢測 Stage 2 多頭排列（`Close > MA20 > MA60`）、"
            "近 10 日 vs 前 30 日振幅收縮比（`<= 0.85`）與距半年高點強弱度。"
        )
        extra_in = st.text_input(
            "附加自訂掃描代碼（選填，以逗號分隔，如：2303, 2881, NVDA, AVGO）",
            value="",
            key="hub_vcp_extra",
        )
        extra_tuple = tuple(x.strip() for x in extra_in.split(",") if x.strip())

        with st.spinner("正在平行掃描核心股池技術型態與營收動能..."):
            scan_out = screen_vcp_and_canslim(extra_tuple)

        st.markdown(f"##### 🏆 1. 符合嚴格 VCP 收斂條件候選股（共 {len(scan_out['vcp_candidates'])} 檔達標 / 已掃描 {scan_out['scanned_count']} 檔）")
        if scan_out["vcp_candidates"]:
            vcp_df = pd.DataFrame([
                {
                    "標的": r["ticker"],
                    "最新收盤": r["close"],
                    "振幅收縮比(<=0.85)": r["contraction_ratio"],
                    "5日/20日量能比": r["vol_ratio_5_20"],
                    "距半年高點(%)": r["dist_from_6m_high_pct"],
                    "CANSLIM總分": r["canslim_score"],
                }
                for r in scan_out["vcp_candidates"]
            ])
            st.dataframe(vcp_df, use_container_width=True, hide_index=True)
        else:
            st.info("目前盤勢震盪下，暫無同時滿足「Stage 2 多頭 + 收縮比 <= 0.85 + 距高點 10% 內」之嚴格標的；請參考下方最接近收斂之觀察排序。")

        st.markdown("##### 🚀 2. CANSLIM 動能與成長全池排行榜（0～100 分）")
        try:
            from desk_ui import visual_hub as _vh
            _q_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
            _fig_can = _vh.plotly_canslim_top_fig(scan_out["canslim_top_leaders"], dark=_q_dark)
            if _fig_can is not None:
                st.plotly_chart(_fig_can, width="stretch", config={"displayModeBar": False})
        except Exception:
            pass
        can_df = pd.DataFrame([
            {
                "排名": idx + 1,
                "標的": r["ticker"],
                "收盤價": r["close"],
                "CANSLIM分數": r["canslim_score"],
                "Stage2多頭": "✅" if r["is_stage2"] else "—",
                "振幅收縮比": r["contraction_ratio"],
                "60日漲跌(%)": r["ret_60d_pct"],
                "距半年高點(%)": r["dist_from_6m_high_pct"],
                "營收成長(%)": r["rev_growth_pct"] if r["rev_growth_pct"] is not None else np.nan,
            }
            for idx, r in enumerate(scan_out["canslim_top_leaders"])
        ])
        st.dataframe(can_df, use_container_width=True, hide_index=True)

    # --------------------------------------------------------------------------
    # Tab 3: 跨資產宏觀體制 (Macro Regime) & FinRL 市場亂流指數
    # --------------------------------------------------------------------------
    with q_tabs[2]:
        st.markdown("#### 🌍 1. 跨資產宏觀體制偵測器（Macro Regime Detector）")
        with st.spinner("正在計算 6 大跨資產 ETF 強弱比與股債相關性..."):
            macro_res = compute_macro_regime()
            turb_tw = compute_turbulence_index("^TWII")
            turb_us = compute_turbulence_index("SPY")

        st.info(f"🧭 **當前全球跨資產宏觀體制**：**{macro_res['regime']}**\n\n💡 **策略應對指引**：{macro_res['playbook']}")

        ratios = macro_res["ratios_20d_chg_pct"]
        try:
            from desk_ui import visual_hub as _vh
            _q_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
            _fig_mr = _vh.plotly_macro_regime_ratios_fig(ratios, dark=_q_dark)
            if _fig_mr is not None:
                st.plotly_chart(_fig_mr, width="stretch", config={"displayModeBar": False})
        except Exception:
            pass
        mc1, mc2, mc3 = st.columns(3)
        mc1.metric("市場廣度 (RSP/SPY 20d)", f"{ratios['RSP_vs_SPY_市場廣度']:+.2f}%" if ratios["RSP_vs_SPY_市場廣度"] is not None else "--")
        mc2.metric("信用偏好 (HYG/LQD 20d)", f"{ratios['HYG_vs_LQD_信用風險偏好']:+.2f}%" if ratios["HYG_vs_LQD_信用風險偏好"] is not None else "--")
        mc3.metric("股債60日相關性 (SPY/TLT)", f"{macro_res['spy_tlt_60d_corr']:+.2f}" if macro_res["spy_tlt_60d_corr"] is not None else "--")

        mc4, mc5, mc6 = st.columns(3)
        mc4.metric("殖利率壓力 (SHY/TLT 20d)", f"{ratios['SHY_vs_TLT_殖利率壓力']:+.2f}%" if ratios["SHY_vs_TLT_殖利率壓力"] is not None else "--")
        mc5.metric("小型股活絡 (IWM/SPY 20d)", f"{ratios['IWM_vs_SPY_小型股活絡度']:+.2f}%" if ratios["IWM_vs_SPY_小型股活絡度"] is not None else "--")
        mc6.metric("景氣循環 (XLY/XLP 20d)", f"{ratios['XLY_vs_XLP_景氣循環偏好']:+.2f}%" if ratios["XLY_vs_XLP_景氣循環偏好"] is not None else "--")

        st.write("---")
        st.markdown("#### 🌪️ 2. FinRL 市場亂流指數（Turbulence Index）")
        tc1, tc2 = st.columns(2)
        _q_dark_t = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        with tc1:
            try:
                from desk_ui import visual_hub as _vh
                st.markdown(_vh.turbulence_gauge_html("🇹🇼 台股大盤亂流監控 (^TWII)", turb_tw, dark=_q_dark_t), unsafe_allow_html=True)
            except Exception:
                if turb_tw.get("has_data"):
                    st.metric(f"{turb_tw['ticker']} 亂流分數", f"{turb_tw['turbulence_score']:.2f}", turb_tw["regime_label"])
                else:
                    st.write(turb_tw.get("status", "★待核對"))

        with tc2:
            try:
                from desk_ui import visual_hub as _vh
                st.markdown(_vh.turbulence_gauge_html("🇺🇸 美股標普亂流監控 (SPY)", turb_us, dark=_q_dark_t), unsafe_allow_html=True)
            except Exception:
                if turb_us.get("has_data"):
                    st.metric("SPY 亂流分數", f"{turb_us['turbulence_score']:.2f}", turb_us["regime_label"])
                else:
                    st.write(turb_us.get("status", "★待核對"))

    # --------------------------------------------------------------------------
    # Tab 4: 回撤熔斷閘門 (Circuit Breaker) & ATR 防插針緩衝 / 部位計算
    # --------------------------------------------------------------------------
    with q_tabs[3]:
        st.markdown("#### 🛡️ 1. 帳戶回撤熔斷風控閘門（Drawdown Circuit Breaker）")
        st.caption("規則：單日回撤 `<= -2.0%`、單週 `<= -5.0%`、單月 `<= -8.0%` 強制停機 (`HALTED`)；連續虧損 `>= 2` 筆進入 24h 冷卻減半 (`COOLDOWN`)。")

        cur_cb = load_circuit_breaker_state()
        cb_c1, cb_c2, cb_c3, cb_c4 = st.columns(4)
        in_daily = cb_c1.number_input("單日損益回撤 (%)", min_value=-30.0, max_value=30.0, value=float(cur_cb.get("daily_pnl_pct", 0.0)), step=0.5, key="cb_in_daily")
        in_weekly = cb_c2.number_input("單週累計損益 (%)", min_value=-50.0, max_value=50.0, value=float(cur_cb.get("weekly_pnl_pct", 0.0)), step=0.5, key="cb_in_weekly")
        in_monthly = cb_c3.number_input("單月累計損益 (%)", min_value=-60.0, max_value=80.0, value=float(cur_cb.get("monthly_pnl_pct", 0.0)), step=1.0, key="cb_in_monthly")
        in_losses = cb_c4.number_input("近期連續虧損筆數", min_value=0, max_value=20, value=int(cur_cb.get("consecutive_losses", 0)), step=1, key="cb_in_losses")

        live_eval = evaluate_drawdown_circuit_breaker({
            "daily_pnl_pct": in_daily,
            "weekly_pnl_pct": in_weekly,
            "monthly_pnl_pct": in_monthly,
            "consecutive_losses": in_losses,
        })
        try:
            from desk_ui import visual_hub as _vh
            _q_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
            st.markdown(_vh.circuit_breaker_bars_html(in_daily, in_weekly, in_monthly, dark=_q_dark), unsafe_allow_html=True)
        except Exception:
            pass

        btn_cb1, btn_cb2 = st.columns(2)
        if btn_cb1.button("💾 儲存並套用目前風控狀態", type="primary", use_container_width=True, key="btn_save_cb"):
            save_circuit_breaker_state({
                "daily_pnl_pct": in_daily,
                "weekly_pnl_pct": in_weekly,
                "monthly_pnl_pct": in_monthly,
                "consecutive_losses": int(in_losses),
                "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S"),
            })
            st.success("已更新熔斷風控狀態！")
            st.rerun()
        if btn_cb2.button("🔄 重設為健康歸零狀態", use_container_width=True, key="btn_reset_cb"):
            save_circuit_breaker_state({
                "daily_pnl_pct": 0.0,
                "weekly_pnl_pct": 0.0,
                "monthly_pnl_pct": 0.0,
                "consecutive_losses": 0,
            })
            st.rerun()

        st.info(f"閘門即時判定：**{live_eval['badge']}** ｜ 建議部位乘數：**{int(live_eval['size_multiplier']*100)}%**")

        st.write("---")
        st.markdown("#### 📏 2. 核心指標股 14 日 ATR ＆ 2.0x ATR 防插針警示下緣")
        core_atr_syms = ["00631L.TW", "0050.TW", "2330.TW", "2317.TW", "3163.TWO"]
        custom_atr_sym = st.text_input("新增查詢單一標的 ATR 緩衝（選填，如 2454.TW 或 NVDA）", value="", key="hub_atr_extra")
        if custom_atr_sym.strip():
            core_atr_syms.append(resolve_quant_symbol(custom_atr_sym.strip()))

        atr_rows = []
        for s in core_atr_syms:
            r_a = compute_atr_risk_buffer(s)
            if r_a.get("has_data"):
                atr_rows.append({
                    "標的代碼": r_a["ticker"],
                    "最新收盤價": r_a["close"],
                    "14日 ATR": r_a["atr_14"],
                    "ATR 波動佔比(%)": r_a["atr_pct"],
                    "2.0x ATR 緩衝距離": r_a["alert_buffer_2x_atr"],
                    "建議防插針警示下緣": r_a["suggested_alert_floor"],
                })
        if atr_rows:
            try:
                from desk_ui import visual_hub as _vh
                _q_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
                _fig_atr = _vh.plotly_atr_buffer_fig(atr_rows, dark=_q_dark)
                if _fig_atr is not None:
                    st.plotly_chart(_fig_atr, width="stretch", config={"displayModeBar": False})
            except Exception:
                pass
            st.dataframe(pd.DataFrame(atr_rows), use_container_width=True, hide_index=True)

        with st.expander("🧮 【選用工具】Fixed Fractional 單筆固定風險股數／零股試算器", expanded=False):
            st.caption("預設嚴守算術隔離不主動推算個人本金；若您需規劃單筆零股上限，可自行輸入參數試算（已自動連動上方熔斷乘數）：")
            ps1, ps2, ps3, ps4 = st.columns(4)
            eq_in = ps1.number_input("帳戶總資金", min_value=10000.0, value=500000.0, step=50000.0, key="ps_eq")
            rk_in = ps2.number_input("單筆最大承受風險 (%)", min_value=0.2, max_value=5.0, value=1.0, step=0.2, key="ps_rk")
            en_in = ps3.number_input("預計進場價", min_value=1.0, value=1000.0, step=5.0, key="ps_en")
            st_in = ps4.number_input("預設停損價", min_value=0.5, value=950.0, step=5.0, key="ps_st")

            eff_rk = rk_in * live_eval["size_multiplier"]
            ps_out = compute_fixed_fractional_position(eq_in, eff_rk, en_in, st_in)
            if live_eval["size_multiplier"] == 0.0:
                st.error("🔴 目前處於 HALTED 熔斷停機狀態，建議開倉股數為 **0 股**。")
            elif ps_out.get("valid"):
                p_m1, p_m2, p_m3 = st.columns(3)
                p_m1.metric("建議買進上限 (零股/股數)", f"{ps_out['suggested_shares']:,} 股", f"約 {ps_out['tw_board_lots']} 張")
                p_m2.metric("預計投入部位市值", f"{int(ps_out['position_value']):,} 元", f"佔總資金 {ps_out['position_weight_pct']:.1f}%")
                p_m3.metric("觸及停損最大損失", f"-{int(ps_out['actual_max_loss']):,} 元", f"有效風險率 {eff_rk:.2f}%")
            else:
                st.warning(ps_out.get("reason", ""))

    # --------------------------------------------------------------------------
    # Tab 5: 無前視偏誤樣本內/樣本外 (IS/OOS) + 1.5x 滑價壓測回測實驗室
    # --------------------------------------------------------------------------
    with q_tabs[4]:
        st.markdown("#### 🧪 無前視偏誤樣本內外切分（IS 60% / OOS 40%）＋ 滑價壓力測試實驗室")
        b_c1, b_c2, b_c3, b_c4 = st.columns([1.4, 0.8, 0.8, 1.0])
        bt_sym = b_c1.text_input("回測標的代碼", value="0050.TW", key="hub_bt_sym")
        bt_fast = int(b_c2.number_input("短均線 (MA)", min_value=3, max_value=30, value=5, step=1, key="hub_bt_fast"))
        bt_slow = int(b_c3.number_input("長均線 (MA)", min_value=10, max_value=120, value=20, step=5, key="hub_bt_slow"))
        bt_slip = float(b_c4.slider("滑價壓力倍數", 1.0, 3.0, 1.5, 0.5, key="hub_bt_slip"))

        if bt_fast >= bt_slow:
            st.warning("短均線天數必須小於長均線天數。")
        else:
            with st.spinner("正在執行 2 年期樣本內外切分與摩擦成本回測..."):
                bt_lab = compute_ma_crossover_backtest(
                    bt_sym,
                    fast_ma=bt_fast,
                    slow_ma=bt_slow,
                    slippage_mult=bt_slip,
                )

            if bt_lab.get("has_data"):
                st.caption(f"回測區間：`{bt_lab['period']}` ｜ 策略：`{bt_lab['strategy']}`")
                ci_l, ci_h = bt_lab["wilson_ci95_pct"]
                k1, k2, k3 = st.columns(3)
                k1.metric("總交易次數", f"{bt_lab['trade_count']} 筆", "⚠️ 樣本偏少 (<30筆)" if bt_lab["trade_count"] < 30 else "✅ 樣本充足")
                k2.metric("完整波段勝率", f"{bt_lab['win_rate_pct']:.1f}%", f"Wilson 95% CI [{ci_l:.1f}%, {ci_h:.1f}%]")
                k3.metric("全期間 Calmar / Sortino", f"{bt_lab['full_period']['calmar']:.2f}", f"Sortino {bt_lab['full_period']['sortino']:.2f}")

                try:
                    from desk_ui import visual_hub as _vh
                    _q_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
                    _fig_bt = _vh.plotly_is_oos_backtest_fig(bt_lab, dark=_q_dark)
                    if _fig_bt is not None:
                        st.plotly_chart(_fig_bt, width="stretch", config={"displayModeBar": False})
                except Exception:
                    pass

                comp_df = pd.DataFrame([
                    {
                        "檢驗階段": "樣本內訓練期 (前 60% In-Sample)",
                        "累積淨報酬(%)": bt_lab["in_sample"]["cum_ret_pct"],
                        "最大回撤 MDD(%)": bt_lab["in_sample"]["max_drawdown_pct"],
                        "Sharpe Ratio": bt_lab["in_sample"]["sharpe"],
                        "Sortino Ratio": bt_lab["in_sample"]["sortino"],
                        "Calmar Ratio": bt_lab["in_sample"]["calmar"],
                    },
                    {
                        "檢驗階段": "樣本外驗證期 (後 40% Out-of-Sample)",
                        "累積淨報酬(%)": bt_lab["out_of_sample"]["cum_ret_pct"],
                        "最大回撤 MDD(%)": bt_lab["out_of_sample"]["max_drawdown_pct"],
                        "Sharpe Ratio": bt_lab["out_of_sample"]["sharpe"],
                        "Sortino Ratio": bt_lab["out_of_sample"]["sortino"],
                        "Calmar Ratio": bt_lab["out_of_sample"]["calmar"],
                    },
                    {
                        "檢驗階段": "全期間合計 (Full 2Y)",
                        "累積淨報酬(%)": bt_lab["full_period"]["cum_ret_pct"],
                        "最大回撤 MDD(%)": bt_lab["full_period"]["max_drawdown_pct"],
                        "Sharpe Ratio": bt_lab["full_period"]["sharpe"],
                        "Sortino Ratio": bt_lab["full_period"]["sortino"],
                        "Calmar Ratio": bt_lab["full_period"]["calmar"],
                    },
                ])
                st.dataframe(comp_df, use_container_width=True, hide_index=True)

                if bt_lab.get("overfit_warning"):
                    st.warning("⚠️ 過擬合偵測警示：樣本外 Sharpe 低於樣本內一半以下，代表參數在近期盤勢衰退，請搭配 VCP 與宏觀體制過濾。")
                else:
                    st.success("✅ 樣本外穩健度檢驗通過：扣除真實稅費與滑價壓測後未出現嚴重績效崩塌。")
            else:
                st.info(bt_lab.get("status", "★待核對"))
