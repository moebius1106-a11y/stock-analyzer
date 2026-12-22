"""R12.3 第二波：防守價與月線規則、每日價位假日、次日預測配對、美股日線標示。"""
import ast
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import next_day_forecast as nd
from desk_ui import daily_levels as dl, entry, verdict

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf8")
TPE = timezone(timedelta(hours=8))
BASE = dict(verdict=("ok", "條件多數符合", "r"), defense=90.0, defense_raw=80.0, price=100.0, ma20=99.0, score=(5, 7))


def app_func(name, **ns):
    node = next(n for n in ast.parse(APP).body if isinstance(n, ast.FunctionDef) and n.name == name)
    node.decorator_list = []
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), ns)
    return ns[name]


def bars(n=80, seed=1, base=100.0):
    r = np.random.default_rng(seed)
    c = base * np.exp(np.cumsum(r.normal(0, .01, n)))
    o = c * (1 + r.normal(0, .003, n))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) * 1.005, low=np.minimum(o, c) * .995, close=c,
                             volume=np.full(n, 1e6)), index=pd.bdate_range(end="2026-12-22", periods=n))


# ---- 主結論
def test_stop_cap_follows_live_price():
    v = verdict.unify(BASE, 108)
    assert (108 - v["stop"]) / 108 <= 0.10 + 1e-9 and v["tone"] == "ok"


def test_live_price_below_ma20_is_not_ok():
    v = verdict.unify(BASE, 96)
    assert v["tone"] == "warn" and "低於月線" in v["title"]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), "x", -5])
def test_bad_live_price_falls_back_to_daily(bad):
    assert verdict.unify(BASE, bad)["price"] == 100.0


def test_stop_floor_never_exceeds_ten_percent():
    for cents in range(100, 60000, 7):
        px = cents / 100
        assert (px - entry.stop_floor(px)) / px <= 0.10 + 1e-9, px
    assert entry.stop_floor(24.16) == 21.75     # 線上實例：舊版 21.74 是 10.02%


def test_checklist_uses_main_stop():
    r = verdict.with_main_stop(dict(BASE, items=[]), verdict.unify(BASE, 108))
    assert r["defense"] == verdict.unify(BASE, 108)["stop"] and r["risk"] <= 0.10 + 1e-9


def test_multiindex_columns():
    df = bars().rename(columns=str.capitalize)
    df.columns = pd.MultiIndex.from_product([df.columns, ["2330.TW"]])
    assert list(verdict.frame_from_ohlc(df).columns) == ["open", "high", "low", "close", "volume"]


# ---- 檢核
def test_nan_rows_never_pass_as_ok():
    df = bars()
    df.iloc[-1, df.columns.get_loc("close")] = np.nan
    r = entry.analyze(df)
    assert np.isfinite(r["price"]) and r["price"] == pytest.approx(df["close"].iloc[-2])
    assert entry.analyze(df.assign(close=np.nan)) is None


def test_macd_without_cross_is_not_today():
    c = 100 * 1.01 ** np.arange(60) * (1 + np.arange(60) ** 2 / 9e4)
    df = pd.DataFrame(dict(open=c, high=c * 1.001, low=c * .999, close=c, volume=1e6))
    m = next(i for i in entry.analyze(df)["items"] if i["key"] == "macd")
    assert "今天" not in m["value"] and "沒有交叉" in m["value"]


# ---- 每日價位
def test_holiday_is_not_called_today():
    df = bars(60).set_axis(pd.bdate_range(end="2026-12-31", periods=60))
    r = dl.compute(df, now=datetime(2027, 1, 1, 10, 0, tzinfo=TPE))
    assert r is None or r["target_day"] != "今日"


def test_emerging_support_stays_positive():
    lv = dl._levels_vec(np.array([300.0]), np.array([20.0]), np.array([25.0]), False, None)
    assert float(lv["S2"][0]) > 0 and float(lv["S1"][0]) > 0


def test_flat_summary_has_no_numbers():
    df = bars(60)
    df.iloc[-1, :4] = 110.0
    r = dl.compute(df, now=datetime(2026, 12, 22, 20, 0, tzinfo=TPE))
    assert r["flat"] and "R1 " not in dl.summary_lines(r)[0] and "不適用" in dl.summary_lines(r)[0]


# ---- 籌碼連假
def test_latest_crosses_long_holiday(monkeypatch):
    import chip_views as ui
    import stock_analysis_v117 as sa
    ui.latest.clear()
    last = date(2026, 2, 11)
    monkeypatch.setattr(sa, "_is_tw_trading_day", lambda d: d <= last or d >= date(2026, 2, 23))
    monkeypatch.setattr(ui, "get_day", lambda d, k: {"2330": 1} if d == last else {})
    assert ui.latest(date(2026, 2, 22), "T86")[0] == last
    ui.latest.clear()


# ---- 次日預測
def tw(days, closes):
    return pd.DataFrame({"tw_date": pd.to_datetime(days), "tw_close": closes})


def test_training_pairs_us_session_with_next_tw_day():
    # 週一美股 +5% → 週二台股 +2%；週三持平
    f = nd.build_training_frame(tw(["2026-12-14", "2026-12-15", "2026-12-16"], [20000, 20400, 20400]),
                                pd.DataFrame({"us_date": pd.to_datetime(["2026-12-11", "2026-12-14", "2026-12-15"]),
                                              "tsm_ret": [0.0, 0.05, 0.01]}), ["tsm_ret"])
    row = f[f["tsm_ret"] == 0.05]
    assert len(row) == 1 and row["target_next_ret"].iloc[0] == pytest.approx(0.02)


def test_one_us_session_is_used_once():
    f = nd.build_training_frame(tw(["2026-12-14", "2026-12-15", "2026-12-16"], [100, 101, 103]),
                                pd.DataFrame({"us_date": pd.to_datetime(["2026-12-14"]), "x": [0.01]}), ["x"])
    assert len(f) == 1 and f["target_next_ret"].iloc[0] == pytest.approx(0.01)


def test_walkforward_detects_signal_and_rejects_noise():
    r = np.random.default_rng(3)
    x = r.normal(0, .02, (480, 4))
    good = pd.DataFrame(x, columns=list(nd.FEATURES)).assign(target_next_ret=x[:, 0] * .4 + r.normal(0, .008, 480))
    noise = good.assign(target_next_ret=r.normal(0, .01, 480))
    a, b = nd.fit_ridge_walkforward(good, list(nd.FEATURES)), nd.fit_ridge_walkforward(noise, list(nd.FEATURES))
    assert a["has_edge"] and a["oos_r2"] > 0.2 and a["oos_hit"] > .6
    assert not b["has_edge"]


def test_target_and_finish():
    assert nd.target_session(date(2026, 12, 21)) == date(2026, 12, 22)
    assert nd.target_session(date(2026, 12, 18)) == date(2026, 12, 21)
    assert nd.target_session(date(2028, 5, 1)) is None
    t = date(2026, 12, 22)
    assert not nd.target_finished(t, datetime(2026, 12, 22, 9, 0, tzinfo=TPE))
    assert nd.target_finished(t, datetime(2026, 12, 22, 13, 30, tzinfo=TPE))
    assert not nd.us_session_closed(t, datetime(2026, 12, 23, 5, 0, tzinfo=TPE))
    assert nd.us_session_closed(t, datetime(2026, 12, 23, 5, 30, tzinfo=TPE))


def test_features_share_one_session():
    ix = pd.to_datetime(["2026-12-09", "2026-12-10", "2026-12-11"])
    s = lambda *v, extra=False: pd.Series(v, index=ix.append(pd.to_datetime(["2026-12-14"])) if extra else ix, dtype=float)
    f = nd._us_features({"TSM": s(1, 2, 3), "SOXX": s(1, 2, 3), "NQ=F": s(100, 101, 102, 150, extra=True),
                         "^NDX": s(1, 1, 1), "^TNX": s(4.0, 4.1, 4.2)})
    assert f.index[-1] == ix[-1] and f["nq_ret"].iloc[-1] == pytest.approx(102 / 101 - 1)


@pytest.mark.parametrize("bad", [None, float("nan"), True, "1"])
def test_predict_blocks_bad_feature(bad):
    x = {k: 0.01 for k in nd.FEATURES} | {"soxx_ret": bad}
    assert nd.predict_next_day({"model": object()}, x)["status"] == "blocked"


def forecast_page(us_day, now):
    return AppTest.from_string(f'''
import datetime as D, numpy as np, pandas as pd
import next_day_forecast as nd
class Clock(D.datetime):
    @classmethod
    def now(cls, tz=None):
        x = D.datetime.fromisoformat("{now}+08:00"); return x.astimezone(tz) if tz else x
nd.datetime = Clock
r = np.random.default_rng(3); x = r.normal(0, .02, (480, 4))
b = nd.fit_ridge_walkforward(pd.DataFrame(x, columns=list(nd.FEATURES)).assign(target_next_ret=x[:, 0]*.4+r.normal(0,.008,480)), list(nd.FEATURES))
b["metadata"] = dict(train_samples=480, tw_day=D.date(2026,12,22), tw_close=38000.0)
nd._fetch_and_train_ridge_model = lambda: b
def f(bucket): return dict(us_day=D.date.fromisoformat("{us_day}"), fetched_at="t", features={{k: .01 for k in nd.FEATURES}})
nd._fetch_session_features = f
nd.next_day_forecast_fragment(tw_base_index=99999.0)
''', default_timeout=30).run()


def test_page_hides_finished_day_and_marks_provisional(monkeypatch):
    for name in ("datetime", "_fetch_and_train_ridge_model", "_fetch_session_features"):
        monkeypatch.setattr(nd, name, getattr(nd, name))   # 頁面腳本會換掉，測完還原
    text = lambda at: "".join(x.value for g in (at.info, at.warning, at.markdown, at.caption) for x in g)
    done = forecast_page("2026-12-21", "2026-12-22T15:00:00")
    assert not done.exception and "已經收盤" in text(done) and "m-stat-val" not in text(done)
    live = forecast_page("2026-12-22", "2026-12-23T00:30:00")
    assert not live.exception and "暫定值" in text(live) and "12/23" in text(live) and "不是買賣訊號" in text(live)
    morning = forecast_page("2026-12-22", "2026-12-23T08:00:00")
    assert "暫定值" not in text(morning) and "R² 0.28" in text(morning) and "99,999" not in text(morning)


# ---- 掃描頁、診斷頁、美股日線
def test_scan_badge_follows_main_verdict():
    f, L = app_func("scan_badge"), ("綠", "黃", "紅")
    assert f("ok", 90, L) == "綠" and f("warn", 95, L) == "黃" and f("bad", 95, L) == "紅" and f("na", 95, L) == "紅"


def test_no_atr_fallback_as_main_stop():
    hub = (ROOT / "mobile_chip_hub.py").read_text(encoding="utf8")
    assert '.get("stop") or hp.get("defense_price")' not in hub

    def safe(res, close):
        return res
    f = app_func("_main_verdict", sanitize_analyst_targets=safe)
    df = bars()
    low = df["low"].min() * .8                       # 跌破近 20 日低點
    res, v = f({"stop_loss": 88.0, "close": low}, df.rename(columns=str.capitalize), "tw")
    assert res["stop_loss"] is None and v["stop"] is None and res["model_stop"] == 88.0
    res, v = f({"stop_loss": 88.0, "close": 100}, df.head(10).rename(columns=str.capitalize), "tw")
    assert res["stop_loss"] is None and v is None


def test_us_daily_context_uses_completed_sessions():
    assert 'completed_us_frame(bench_dict.get(s))' in APP
    from stock_analysis_v117 import completed_us_frame
    ix = pd.date_range("2026-12-18", periods=5, freq="B", tz="America/New_York")[:3]
    df = pd.DataFrame({"Close": [1., 2., 3.]}, index=ix)          # 18、21、22
    live = datetime(2026, 12, 22, 23, 40, tzinfo=TPE)
    assert completed_us_frame(df, live).index[-1].date() == date(2026, 12, 21)
    assert completed_us_frame(None) is None


def test_trader_page_shows_same_main_stop(monkeypatch):
    import tradermonty_suite as tm
    df = bars().rename(columns=str.capitalize)
    monkeypatch.setattr(tm, "_fetch_daily", lambda *a, **k: df)
    getattr(tm.compute_exit_and_vol_plan, "clear", lambda: None)()
    p = tm.compute_exit_and_vol_plan("2330.TW", 15.0)
    v = verdict.unify(entry.analyze(verdict.frame_from_ohlc(df)), df["Close"].iloc[-1])
    assert p["main_stop"] == v["stop"] and p["main_title"] == v["title"]
    getattr(tm.compute_exit_and_vol_plan, "clear", lambda: None)()
