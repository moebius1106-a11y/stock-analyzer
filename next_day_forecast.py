import time
import logging
import yfinance as yf
import numpy as np
import pandas as pd
try:
    import streamlit as st
except ImportError:
    class _DummySt:
        session_state = {}
        @staticmethod
        def cache_data(*args, **kwargs):
            def _dec(fn):
                fn.clear = lambda: None
                return fn
            return _dec
        @staticmethod
        def fragment(*args, **kwargs):
            def _dec(fn):
                return fn
            return _dec
    st = _DummySt()
from scipy.stats import norm
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import pytz
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

TAIPEI_TZ = timezone(timedelta(hours=8))
NY_TZ = pytz.timezone('America/New_York')


EDGE_R2 = 0.02            # 樣本外 R² 至少 2% 才稱為有解釋力
EDGE_MIN_COUNT = 100
FEATURES = ("tsm_ret", "soxx_ret", "nq_ret", "tnx_bp")
REFRESH_REVISION = "11120-r182"
# R12.3 重驗（2017～2026，標準先寫定、最後 20% 只看一次）
VALIDATION_NOTE = ("歷史重驗（2025/6～2026/12，369 日）：樣本外 R² 0.28、方向命中 71%；"
                   "其中多數漲跌在開盤跳空時就已反映，開盤後的 R² 只剩約 0.09。")


def align_us_to_tw(tw_df: pd.DataFrame, us_df: pd.DataFrame) -> pd.DataFrame:
    """Align US market features to TW trading dates strictly backward without lookahead bias.
    US features must be available *before* the Taiwan market opens."""
    if tw_df is None or tw_df.empty or us_df is None or us_df.empty:
        return pd.DataFrame()
        
    left = tw_df.copy()
    right = us_df.copy()
    
    # 確保兩邊都有 datetime
    left["tw_date"] = pd.to_datetime(left["tw_date"])
    right["us_date"] = pd.to_datetime(right["us_date"])
    
    # P0: Extract session date strictly in local market timezone
    # TW: Asia/Taipei
    if left["tw_date"].dt.tz is None:
        left_local = left["tw_date"].dt.tz_localize("Asia/Taipei")
    else:
        left_local = left["tw_date"].dt.tz_convert("Asia/Taipei")
        
    # US: America/New_York
    if right["us_date"].dt.tz is None:
        right_local = right["us_date"].dt.tz_localize("America/New_York")
    else:
        right_local = right["us_date"].dt.tz_convert("America/New_York")
        
    left["tw_session_date"] = left_local.dt.date
    right["us_session_date"] = right_local.dt.date

    # Define strict cutoff and publish times in local timezones, then convert to UTC for merge
    # TW cutoff: 08:50 AM Taipei time of the TW session date
    left["tw_cutoff_ts"] = (left_local.dt.normalize() + pd.Timedelta(hours=8, minutes=50)).dt.tz_convert("UTC")
    
    # US publish: 16:30 PM NY time of the US session date
    right["us_available_ts"] = (right_local.dt.normalize() + pd.Timedelta(hours=16, minutes=30)).dt.tz_convert("UTC")
        
    left = left.dropna(subset=["tw_cutoff_ts"]).sort_values("tw_cutoff_ts").reset_index(drop=True)
    right = right.dropna(subset=["us_available_ts"]).sort_values("us_available_ts").reset_index(drop=True)
    
    # Merge backward: strictly no lookahead
    merged = pd.merge_asof(
        left,
        right,
        left_on="tw_cutoff_ts",
        right_on="us_available_ts",
        direction="backward",
        allow_exact_matches=False,
    )
    
    if not merged.empty:
        invalid_rows = merged["us_available_ts"] >= merged["tw_cutoff_ts"]
        merged = merged[~invalid_rows]
        
    return merged

def build_training_frame(tw_df: pd.DataFrame, us_df: pd.DataFrame, feature_cols: list[str]) -> pd.DataFrame:
    """R12.3：每一列＝開盤前已收盤的美股場次 → 同一天台股的收盤報酬。

    舊版再往後移一天，等於拿週一美股去預測週三台股，樣本外解釋力因此是 0。
    同一個美股場次對到多個台股日（美股休市）時只留第一天，與推論時的目標日一致。"""
    merged = align_us_to_tw(tw_df, us_df)
    if merged.empty or "tw_close" not in merged.columns:
        return pd.DataFrame()
        
    merged["target_next_ret"] = merged["tw_close"].pct_change(fill_method=None)
    merged = merged.drop_duplicates(subset=["us_available_ts"], keep="first")
    
    for c in feature_cols:
        if c not in merged.columns:
             return pd.DataFrame() 
             
    required = feature_cols + ["target_next_ret", "tw_cutoff_ts", "us_available_ts"]
    return merged.dropna(subset=required).reset_index(drop=True)

def fit_ridge_walkforward(
    train_df: pd.DataFrame,
    feature_cols: list[str],
    shrinkage: float = 0.75,
    default_sigma: float = 0.012,
) -> dict:
    """Fit standardized RidgeCV model and estimate out-of-sample residual volatility sigma."""
    if train_df is None or train_df.empty:
        return {
            "model": None,
            "feature_cols": feature_cols,
            "shrinkage": shrinkage,
            "sigma": default_sigma,
            "oos_r2": None,
            "oos_count": 0,
            "has_edge": False,
        }
        
    available_cols = [c for c in feature_cols if c in train_df.columns]
    if len(available_cols) != len(feature_cols) or "target_next_ret" not in train_df.columns:
        return {
            "model": None,
            "feature_cols": feature_cols,
            "shrinkage": shrinkage,
            "sigma": default_sigma,
            "oos_r2": None,
            "oos_count": 0,
            "has_edge": False,
        }

    clean_df = train_df.dropna(subset=available_cols + ["target_next_ret"]).copy()
    clean_df = clean_df[np.isfinite(clean_df[available_cols]).all(axis=1)]
    clean_df = clean_df[np.isfinite(clean_df["target_next_ret"])]

    n_samples = len(clean_df)
    if n_samples < 20: # Require at least 20 samples total for CV
        return {
            "model": None,
            "feature_cols": available_cols,
            "shrinkage": shrinkage,
            "sigma": default_sigma,
            "oos_r2": None,
            "oos_count": 0,
            "has_edge": False,
        }

    X = clean_df[available_cols].astype(float).values
    y = clean_df["target_next_ret"].astype(float).values
    
    n_splits = min(5, max(2, n_samples // 10))
    tscv = TimeSeriesSplit(n_splits=n_splits)

    alphas = np.logspace(-2, 3, 25)
    pipe = make_pipeline(StandardScaler(), RidgeCV(alphas=alphas))
    pipe.fit(X, y)

    oos_preds = []
    oos_actuals = []
    oos_base = []      # 基準：只用訓練段平均，不偷看測試段
    for train_idx, test_idx in tscv.split(X):
        fold_pipe = make_pipeline(StandardScaler(), RidgeCV(alphas=alphas))
        fold_pipe.fit(X[train_idx], y[train_idx])
        preds = fold_pipe.predict(X[test_idx]) * shrinkage   # 與實際推論相同的收縮
        oos_base.extend([float(np.mean(y[train_idx]))] * len(test_idx))
        oos_preds.extend(preds)
        oos_actuals.extend(y[test_idx])

    oos_count = len(oos_preds)
    if oos_count >= 10:
        residuals = np.array(oos_actuals) - np.array(oos_preds)
        sigma = float(np.nanstd(residuals, ddof=1)) if len(residuals) > 1 else default_sigma
        sigma = max(sigma, 1e-4)
        ss_res = float(np.sum(residuals ** 2))
        ss_tot = float(np.sum((np.array(oos_actuals) - np.array(oos_base)) ** 2))
        oos_r2 = (1.0 - ss_res / ss_tot) if ss_tot > 1e-12 else 0.0
        hit = float(np.mean(np.sign(oos_preds) == np.sign(oos_actuals)))
    else:
        hit = None
        sigma = default_sigma
        oos_r2 = None

    # P1: Strictly require minimum sample and strict baseline beat
    has_edge = bool(oos_r2 is not None and oos_r2 >= EDGE_R2 and oos_count >= EDGE_MIN_COUNT)
    return {
        "model": pipe,
        "feature_cols": available_cols,
        "shrinkage": float(shrinkage),
        "sigma": sigma,
        "oos_r2": oos_r2,
        "oos_hit": hit,
        "oos_count": oos_count,
        "has_edge": has_edge,
    }

def predict_next_day(bundle: dict, features: dict[str, float | None], tw_base_index: float = 0.0) -> dict:
    """Continuous prediction from mu and sigma; blocks if >= 1 core feature is missing."""
    core_cols = bundle.get("feature_cols") or ["tsm_ret", "soxx_ret", "nq_ret", "tnx_bp"]
    missing = []
    vec = []
    for col in core_cols:
        val = features.get(col)
        if val is None or isinstance(val, (bool, str)) or not np.isfinite(val):
            missing.append(col)
            vec.append(0.0)
        else:
            vec.append(float(val))

    if len(missing) >= 1:
        return {
            "status": "blocked",
            "reason": f"核心特徵缺漏（{', '.join(missing)}），已暫停預測",
            "missing": missing,
        }

    model = bundle.get("model")
    if tw_base_index is None or not np.isfinite(tw_base_index):
        tw_base_index = 0.0
    if model is None:
        return {
            "status": "untrained",
            "reason": "尚無足夠歷史訓練樣本，無法產出統計估計",
            "missing": missing,
        }


    shrinkage = float(bundle.get("shrinkage", 0.75))
    sigma = float(bundle.get("sigma", 0.012))
    sigma = sigma if np.isfinite(sigma) and sigma > 0 else 1e-4
    raw_mu = float(model.predict(np.array([vec], dtype=float))[0])
    mu = raw_mu * shrinkage
    p_up = float(norm.cdf(mu / max(sigma, 1e-4)))

    q05 = float(norm.ppf(0.05, loc=mu, scale=sigma))
    q25 = float(norm.ppf(0.25, loc=mu, scale=sigma))
    q50 = float(norm.ppf(0.50, loc=mu, scale=sigma))
    q75 = float(norm.ppf(0.75, loc=mu, scale=sigma))
    q95 = float(norm.ppf(0.95, loc=mu, scale=sigma))

    ci68_low, ci68_high = mu - sigma, mu + sigma
    ci90_low, ci90_high = q05, q95

    pts_est = (tw_base_index * mu) if (tw_base_index and tw_base_index > 0) else None
    return {
        "status": "ok",
        "mu": mu,
        "sigma": sigma,
        "p_up": p_up,
        "pts_est": pts_est,
        "ci68": (ci68_low, ci68_high),
        "ci90": (ci90_low, ci90_high),
        "quantiles": {"q05": q05, "q25": q25, "q50": q50, "q75": q75, "q95": q95},
        "missing": missing,
        "oos_r2": bundle.get("oos_r2"),
        "has_edge": bundle.get("has_edge", False),
    }

def evaluate_oos(log_df: pd.DataFrame) -> dict:
    """Evaluate realized direction hit rate, MAE, and OOS R2 from logged predictions with realized returns."""
    if log_df is None or log_df.empty:
        return {"count": 0, "hit_rate": None, "mae": None, "oos_r2": None, "has_edge": False}
    valid = log_df.dropna(subset=["mu", "actual_ret"]).copy()
    if valid.empty:
        return {"count": 0, "hit_rate": None, "mae": None, "oos_r2": None, "has_edge": False}

    pred_sign = np.sign(valid["mu"].astype(float))
    act_sign = np.sign(valid["actual_ret"].astype(float))
    non_zero = act_sign != 0
    hit_rate = float((pred_sign[non_zero] == act_sign[non_zero]).mean()) if non_zero.any() else None
    mae = float(np.mean(np.abs(valid["mu"].astype(float) - valid["actual_ret"].astype(float))))

    y_true = valid["actual_ret"].astype(float).values
    y_pred = valid["mu"].astype(float).values
    ss_res = float(np.sum((y_true - y_pred) ** 2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    oos_r2 = (1.0 - ss_res / ss_tot) if ss_tot > 1e-12 else None
    has_edge = bool(oos_r2 is not None and oos_r2 > 0.0 and len(valid) >= 20)

    return {
        "count": int(len(valid)),
        "hit_rate": hit_rate,
        "mae": mae,
        "oos_r2": oos_r2,
        "has_edge": has_edge,
    }

def _extract_us_daily_close(hist: pd.DataFrame | None) -> pd.Series:
    """正規化 yfinance 歷史資料為純美東交易日 (naive YYYY-MM-DD) 之 Close Series，避免不同時區 join 變全 NaN."""
    if hist is None or hist.empty:
        return pd.Series(dtype=float)
    df = hist.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    if "Close" not in df.columns:
        return pd.Series(dtype=float)
    idx = pd.to_datetime(df.index)
    if idx.tz is not None:
        idx = idx.tz_convert("America/New_York").normalize().tz_localize(None)
    else:
        idx = idx.normalize()
    s = pd.Series(pd.to_numeric(df["Close"], errors="coerce").values, index=idx).dropna()
    # 同一日期若有多筆，保留最後一筆收盤價
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s


def _fetch_single_feature_fallback(sym: str, is_bp: bool = False) -> tuple[float | None, str]:
    """當前端 us_data 缺少特定特徵時，以輕量 5 日資料即時補齊."""
    try:
        h = yf.Ticker(sym).history(period="5d", interval="1d", auto_adjust=False)
        s = _extract_us_daily_close(h)
        if len(s) >= 2:
            c1, c0 = float(s.iloc[-1]), float(s.iloc[-2])
            val = (c1 - c0) * 100.0 if is_bp else ((c1 - c0) / (c0 + 1e-9))
            return float(val), str(s.index[-1])[:10]
    except Exception:
        pass
    return None, "未知"


def futures_roll_window(day=None) -> bool:
    """R11.4：美股指數期貨季月（3/6/9/12 月）第三個週五到期換月；到期日起 4 個日曆日內，
    連續月（如 NQ=F）的前後兩根日線分屬不同合約，漲跌幅含遠近月價差，不是真實漲跌。"""
    from datetime import date as _d, timedelta as _td
    d = day or datetime.now(TAIPEI_TZ).date()
    for y, m in ((d.year, d.month), (d.year - (d.month == 1), 12 if d.month == 1 else d.month - 1)):
        if m not in (3, 6, 9, 12):
            continue
        first = _d(y, m, 1)
        third_fri = first + _td(days=(4 - first.weekday()) % 7 + 14)
        if third_fri <= d <= third_fri + _td(days=4):
            return True
    return False


def _us_close_series(hist_map: dict) -> dict[str, pd.Series]:
    return {k: _extract_us_daily_close(hist_map.get(k)) for k in ("TSM", "SOXX", "NQ=F", "^NDX", "^TNX")}


def _us_features(closes: dict[str, pd.Series]) -> pd.DataFrame:
    """每個美股場次的四個特徵；訓練與推論共用，換月日的 NQ=F 改用 ^NDX。"""
    f = pd.DataFrame(index=closes["TSM"].index)
    f["tsm_ret"] = closes["TSM"].pct_change(fill_method=None)
    f["soxx_ret"] = closes["SOXX"].pct_change(fill_method=None)
    f["nq_ret"] = closes["NQ=F"].pct_change(fill_method=None)
    f["tnx_bp"] = closes["^TNX"].diff() * 100.0
    if not closes["^NDX"].empty:
        ndx = closes["^NDX"].pct_change(fill_method=None)
        roll = [d for d in f.index if futures_roll_window(d.date())]
        f.loc[roll, "nq_ret"] = ndx.reindex(roll).to_numpy()
    return f


def us_session_closed(day, now=None) -> bool:
    ny = (now or datetime.now(TAIPEI_TZ)).astimezone(ZoneInfo("America/New_York"))
    return day < ny.date() or (day == ny.date() and (ny.hour, ny.minute) >= (16, 20))


def target_session(us_day):
    """美股場次之後的第一個台股交易日；日曆未涵蓋的年份回傳 None。"""
    from stock_analysis_v117 import TW_CALENDAR_YEARS, _is_tw_trading_day
    d = us_day + timedelta(days=1)
    for _ in range(20):
        if d.year not in TW_CALENDAR_YEARS:
            return None
        if _is_tw_trading_day(d):
            return d
        d += timedelta(days=1)
    return None


def target_finished(target, now=None) -> bool:
    now = now or datetime.now(TAIPEI_TZ)
    return target < now.date() or (target == now.date() and (now.hour, now.minute) >= (13, 30))


@st.cache_data(ttl=600, show_spinner=False)
def _fetch_session_features(bucket: int) -> dict:
    """最近一個美股場次的特徵。四項都取同一場次：NQ=F 晚上會先開出下一場的 K 棒，不能直接拿最後一根。"""
    _ = bucket
    hist = {s: yf.Ticker(s).history(period="1mo", interval="1d", auto_adjust=False)
            for s in ("TSM", "SOXX", "NQ=F", "^NDX", "^TNX")}
    feats = _us_features(_us_close_series(hist))
    # 23 小時交易後，夜盤與盤前就可能出現當天的 K 棒；正規盤開盤前只用上一場收盤
    ny = datetime.now(TAIPEI_TZ).astimezone(ZoneInfo("America/New_York"))
    opened = ny.date() if (ny.hour, ny.minute) >= (9, 30) else ny.date() - timedelta(days=1)
    feats = feats[[d.date() <= opened for d in feats.index]]
    if feats.empty:
        raise RuntimeError("美股日線暫無資料")
    last = feats.iloc[-1]
    return {"us_day": feats.index[-1].date(), "fetched_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S"),
            "features": {k: (float(last[k]) if np.isfinite(last[k]) else None) for k in FEATURES}}


@st.cache_data(ttl=600, show_spinner=False)
def _fetch_forecast_snapshot(bucket: int, us_data: list[dict] | None) -> dict:
    _ = bucket
    by_sym = {d.get("symbol"): d for d in (us_data or []) if isinstance(d, dict) and d.get("symbol")}

    feats: dict[str, float | None] = {}
    timestamps: dict[str, str] = {}

    mapping = [
        ("tsm_ret", "TSM", False),
        ("soxx_ret", "SOXX", False),
        ("nq_ret", "NQ=F", False),
        ("tnx_bp", "^TNX", True),
    ]
    for f_key, sym, is_bp in mapping:
        val = None
        ts_s = "未知"
        if sym in by_sym:
            item = by_sym[sym]
            ts_s = str(item.get("bar_time") or "").strip() or "未知"
            if is_bp:
                raw_diff = item.get("diff")
                if raw_diff is not None and np.isfinite(float(raw_diff)):
                    # R11.4：fetch_us_live_indicators 給的 ^TNX diff 已經是基點（bps），不可再乘 100。
                    # 舊版再乘一次，模型收到 +310 bp（實際 +3.1 bp），次日機率被嚴重扭曲。
                    val = float(raw_diff) if str(item.get("unit", "")) == "%" else float(raw_diff) * 100.0
            else:
                raw_pct = item.get("pct")
                if raw_pct is not None and np.isfinite(float(raw_pct)):
                    val = float(raw_pct) / 100.0

        if sym == "NQ=F" and futures_roll_window():
            # 換月週：改用那斯達克 100 現貨指數的日報酬，避免把遠近月價差當成漲跌
            val, ts_s = _fetch_single_feature_fallback("^NDX", is_bp=False)
            ts_s = f"{ts_s}（換月週改用 ^NDX）"
        if val is None:
            fb_val, fb_ts = _fetch_single_feature_fallback(sym, is_bp=is_bp)
            if fb_val is not None:
                val = fb_val
                ts_s = fb_ts

        feats[f_key] = val
        timestamps[sym] = ts_s

    return {
        "features": feats,
        "timestamps": timestamps,
        "fetched_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }


@st.cache_data(ttl=21600, show_spinner=False)
def _fetch_and_train_ridge_model() -> dict:
    """抓取 2 年期跨市場歷史日線並訓練 Walk-Forward RidgeCV 模型（快取 6 小時，極致低負擔）."""
    from concurrent.futures import ThreadPoolExecutor

    symbols = ["^TWII", "TSM", "SOXX", "NQ=F", "^NDX", "^TNX"]
    hist_map: dict[str, pd.DataFrame] = {}

    def _pull(sym: str) -> tuple[str, pd.DataFrame]:
        h = yf.Ticker(sym).history(period="2y", interval="1d", auto_adjust=False)
        return sym, h

    try:
        with ThreadPoolExecutor(max_workers=5) as ex:
            for sym, h in ex.map(_pull, symbols):
                hist_map[sym] = h
    except Exception as e:
        raise RuntimeError(f"Yahoo API 歷史行情抓取失敗: {e}")

    tw_hist = hist_map.get("^TWII")
    if tw_hist is None or tw_hist.empty:
        raise RuntimeError("加權指數 (^TWII) 歷史資料為空，無法建立訓練管線。")
    if isinstance(tw_hist.columns, pd.MultiIndex):
        tw_hist.columns = tw_hist.columns.get_level_values(0)

    tw_idx = pd.to_datetime(tw_hist.index)
    if tw_idx.tz is not None:
        tw_idx = tw_idx.tz_convert("Asia/Taipei").normalize().tz_localize(None)
    else:
        tw_idx = tw_idx.normalize()

    tw_df = pd.DataFrame({
        "tw_date": tw_idx,
        "tw_close": pd.to_numeric(tw_hist["Close"], errors="coerce").values,
    }).dropna(subset=["tw_close"])
    tw_df = tw_df.drop_duplicates(subset=["tw_date"], keep="last").sort_values("tw_date").reset_index(drop=True)

    now = datetime.now(TAIPEI_TZ)
    if (now.hour, now.minute) < (14, 0):   # 今天還沒收盤的 K 棒不進訓練
        tw_df = tw_df[tw_df["tw_date"].dt.date < now.date()].reset_index(drop=True)
    closes = _us_close_series(hist_map)
    if any(closes[k].empty for k in ("TSM", "SOXX", "NQ=F", "^TNX")):
        raise RuntimeError("部份美股基準歷史資料為空，無法建立訓練管線。")
    us_raw = _us_features(closes).dropna()
    us_raw = us_raw[[us_session_closed(d.date(), now) for d in us_raw.index]].copy()

    us_df = us_raw.reset_index().rename(columns={"index": "us_date", "Date": "us_date", "Datetime": "us_date"})
    if "us_date" not in us_df.columns:
        us_df = us_df.rename(columns={us_df.columns[0]: "us_date"})

    train_df = build_training_frame(tw_df, us_df, ["tsm_ret", "soxx_ret", "nq_ret", "tnx_bp"])
    bundle = fit_ridge_walkforward(train_df, ["tsm_ret", "soxx_ret", "nq_ret", "tnx_bp"])

    bundle["metadata"] = {
        "train_samples": len(train_df),
        "last_tw_date": str(train_df["tw_cutoff_ts"].max())[:10] if not train_df.empty else "N/A",
        "last_us_date": str(train_df["us_available_ts"].max())[:10] if not train_df.empty else "N/A",
        "tw_day": tw_df["tw_date"].iloc[-1].date() if len(tw_df) else None,
        "tw_close": float(tw_df["tw_close"].iloc[-1]) if len(tw_df) else None,
        "cached_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }
    return bundle


@st.fragment(run_every=600)
def next_day_forecast_fragment(us_data: list[dict] | None = None, tw_base_index: float = 0.0) -> None:
    st.markdown("#### 📊 台股下一個交易日漲跌機率估計")
    if st.button("🔄 立即更新次日預測", key="btn_refresh_next_day_forecast", use_container_width=True):
        _fetch_session_features.clear()
        _fetch_and_train_ridge_model.clear()
        st.session_state["forecast_manual_tick"] = st.session_state.get("forecast_manual_tick", 0) + 1

        from desk_ui import outlook as _ol0
        _ol0._STORE.update(at=None, tried=None)

    # R18.2：先用台指夜盤＋美股的新模型；資料不齊才退回原本四項美股的舊模型
    try:
        from desk_ui import outlook as _ol
        ctx = _ol.current(wait=12)
    except Exception as exc:
        logging.warning(f"outlook: {exc}")
        ctx = None
    if ctx:
        st.markdown(_ol.html(ctx, dark="深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))),
                    unsafe_allow_html=True)
        st.caption(f"更新：{ctx['at']:%m/%d %H:%M}（每 10 分鐘更新）")
        return

    bucket = int(time.time() // 600) + int(st.session_state.get("forecast_manual_tick", 0))

    # 1. 載入/訓練 Walk-Forward Ridge 模型 (每 6 小時才重訓一次，平時 0ms 快取重用)
    bundle = None
    try:
        bundle = _fetch_and_train_ridge_model()
    except Exception as data_err:
        logging.warning(f"Failed to fetch and train model: {data_err}")
        st.warning("歷史行情不足或無法對齊，本次暫停次日預測（★待核對）。")
        return

    if not bundle or not bundle.get("model"):
        st.warning("⚠️ 模型尚未完成歷史資料學習（有效跨市場訓練樣本不足）。")
        return

    # 2. 最近一個美股場次的特徵與對應的台股目標日
    try:
        snap = _fetch_session_features(bucket)
    except Exception as exc:
        logging.warning(f"forecast features: {exc}")
        st.info("⚪ 美股日線暫時取不到，本次暫停估計（★待核對）。")
        return
    us_day, target = snap["us_day"], target_session(snap["us_day"])
    if target is None:
        st.info("⚪ 交易日曆未涵蓋下一個台股交易日，暫停估計（★待核對）。")
        return
    if target_finished(target):
        st.info(f"⚪ 最近的美股場次（{us_day:%m/%d}）對應的台股交易日 {target:%m/%d} 已經收盤。"
                "下一場美股開盤後才有新的估計，這裡不重複顯示舊結果。")
        return
    closed = us_session_closed(us_day)
    feats = snap["features"]
    # 點數以目標日前一個交易日的收盤為基準；盤中現價已含今天的漲跌，不能再乘一次
    meta0 = bundle.get("metadata", {})
    if target == datetime.now(TAIPEI_TZ).date():
        tw_base_index = meta0.get("tw_close") if meta0.get("tw_day") and target_session(meta0["tw_day"]) == target else 0.0

    # 3. 產生連續機率分布估計
    res = predict_next_day(bundle, feats, tw_base_index)
    if res.get("status") == "blocked":
        st.warning(res.get("reason", "資料不足，暫停預測。"))
        return
    elif res.get("status") == "untrained":
        st.info("⚪ " + res.get("reason", "模型尚未完成歷史資料學習。"))
        return

    mu = res["mu"]
    sigma = res["sigma"]
    p_up = res["p_up"]
    p_down = 1.0 - p_up
    ci68 = res["ci68"]
    ci90 = res["ci90"]

    pts_delta = f"約 {res['pts_est']:+.0f} 點" if res.get("pts_est") is not None else "點位基準待同步"
    mu_cls = "tw-up" if mu > 0 else ("tw-down" if mu < 0 else "tw-flat")
    if tw_base_index and tw_base_index > 0:
        lo68_pt = tw_base_index * (1.0 + ci68[0])
        hi68_pt = tw_base_index * (1.0 + ci68[1])
        ci_title = "68% 信心點位區間"
        ci_val = f"{lo68_pt:,.0f} ～ {hi68_pt:,.0f} 點"
        ci_sub = f"幅度 {ci68[0]*100:+.2f}% ～ {ci68[1]*100:+.2f}%"
    else:
        ci_title = "68% / 90% 預期區間"
        ci_val = f"{ci68[0]*100:+.2f}% ～ {ci68[1]*100:+.2f}%"
        ci_sub = f"90% 區間：{ci90[0]*100:+.2f}% ～ {ci90[1]*100:+.2f}%"

    st.markdown(
        f"""
        <div class="m-card-grid">
            <div class="m-stat-card">
                <div class="m-stat-lbl">{target:%m/%d} 預期漲跌幅 (μ)</div>
                <div class="m-stat-val {mu_cls}">{mu * 100:+.2f}%</div>
                <div class="m-stat-sub">{pts_delta}</div>
            </div>
            <div class="m-stat-card">
                <div class="m-stat-lbl">上漲 / 下跌機率</div>
                <div class="m-stat-val">{p_up * 100:.1f}% / {p_down * 100:.1f}%</div>
                <div class="m-stat-sub">波動 σ = {sigma * 100:.2f}%</div>
            </div>
            <div class="m-stat-card m-stat-wide">
                <div class="m-stat-lbl">{ci_title}</div>
                <div class="m-stat-val">{ci_val}</div>
                <div class="m-stat-sub">{ci_sub}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 視覺化機率條與常態鐘形機率分布圖
    st.progress(
        max(0.0, min(1.0, p_up)),
        text=f"📈 收漲 {p_up*100:.1f}% ｜ 📉 下跌 {p_down*100:.1f}%（90%：{ci90[0]*100:+.2f}%～{ci90[1]*100:+.2f}%）",
    )
    try:
        from desk_ui import visual_hub as _vh
        _nd_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        _fig_bell = _vh.plotly_next_day_bell_fig(mu, sigma, ci68, dark=_nd_dark)
        if _fig_bell is not None:
            st.plotly_chart(_fig_bell, width="stretch", config={"displayModeBar": False})
    except Exception:
        pass

    meta = bundle.get("metadata", {})
    next_sec = 600 - int(time.time() % 600)
    oos_r2 = res.get("oos_r2")
    r2_str = f"{oos_r2:.4f}" if oos_r2 is not None else "N/A"
    st.caption(f"🕒 更新：{snap['fetched_at']}（約 {next_sec} 秒後局部更新）｜樣本：{meta.get('train_samples', 0)} 日｜樣本外 R²：{r2_str}"
               + (f"｜樣本外方向命中 {bundle['oos_hit'] * 100:.0f}%" if bundle.get("oos_hit") is not None else ""))
    if not closed:
        st.warning(f"⚠️ 美股 {us_day:%m/%d} 還在交易，以下是暫定值；模型只用收盤資料驗證過，請等美股收盤後（台灣清晨）再看。")
    if oos_r2 is not None and not res.get("has_edge"):
        # R11.4：樣本外 R² ≤ 0 代表模型在沒看過的資料上不比「猜平均」好，機率不能當成預測
        st.warning(f"⚠️ 本模型樣本外解釋力 R² = {oos_r2:.4f}，未達 0.02 的標準，對漲跌沒有可驗證的預測力；"
                   "上方機率只是模型輸出，請勿據以判斷方向。")

    st.caption(
        f"📡 使用美股 {us_day:%m/%d} 場次：TSM `{feats['tsm_ret']*100:+.2f}%` ｜ SOXX `{feats['soxx_ret']*100:+.2f}%` ｜ "
        f"NQ=F `{feats['nq_ret']*100:+.2f}%` ｜ ^TNX `{feats['tnx_bp']:+.1f} bp`"
    )
    st.warning(f"⚠️ 僅供研究，不是買賣訊號。{VALIDATION_NOTE}美股收盤後的突發消息不在模型內；進出場仍以個股主結論與主防守價為準。")
