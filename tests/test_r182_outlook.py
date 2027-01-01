"""R18.2：大盤漲跌機率與目標價機率。全部用合成資料，不連網。"""
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from desk_ui import daily_levels as dl, outlook as ol
from desk_ui.outlook_params import BUCKETS, PARAMS

D = lambda s: datetime.fromisoformat(s).replace(tzinfo=ol.TPE)


def market(n=200, end="2026-12-30", night_link=.9, seed=1):
    """夜盤帶動隔天台股的合成行情；台股與美股同日期。"""
    r = np.random.default_rng(seed)
    days = pd.bdate_range(end=end, periods=n)
    nv = r.normal(0, .012, n)
    y = night_link * nv + r.normal(0, .006, n)
    tw = pd.Series(30000 * np.cumprod(1 + y), days)
    us = {s: pd.Series(100 * np.cumprod(1 + r.normal(0, .01, n)), days) for s in ol.US_SYMS}
    us["^VIX"] = pd.Series(18 + r.normal(0, 1, n), days)
    return tw, tw / 20, us, pd.Series(nv, days)


def make(now="2026-12-31T07:00:00", quote=None, **kw):
    tw, t1, us, night = market(**kw)
    return ol.build(tw, t1, us, night, date(2026, 12, 31), D(now), quote)


def quote(pct, day="2026-12-30", **kw):
    return {"ok": True, "session": "夜盤", "price": 30000 * (1 + pct), "prev": 30000, "last_date": day} | kw


def test_night_drop_lowers_probability_and_rise_raises_it():
    a, b = make(quote=quote(-.018)), make(quote=quote(.018))
    assert a["mode"] == b["mode"] == "night"
    assert a["p_up"] < .2 < .8 < b["p_up"] and a["p_open"] < .1 and a["mu"] < 0 < b["mu"]
    assert a["c90"][0] < a["c68"][0] < a["mu"] < a["c68"][1] < a["c90"][1]


def test_falls_back_to_us_then_nothing():
    assert make()["mode"] == "us"                                        # 沒有夜盤報價
    assert make(now="2026-12-30T16:00:00") is None                       # 美股還沒開盤，也沒有夜盤：不沿用舊場次
    assert make(now="2026-12-30T23:30:00")["final"] is False             # 美股盤中＝暫定


@pytest.mark.parametrize("q", [quote(-.01, day="2026-12-29"), quote(-.01, session="日盤"), quote(-.01, ok=False),
                               quote(.2), {"ok": True, "session": "夜盤"}, None])
def test_wrong_night_quote_is_ignored(q):
    assert ol.live_night(q, date(2026, 12, 30), D("2026-12-31T07:00:00")) == (None, False)


def test_night_is_provisional_until_five():
    q = quote(-.01)
    assert ol.live_night(q, date(2026, 12, 30), D("2026-12-31T04:59:00"))[1] is False
    assert ol.live_night(q, date(2026, 12, 30), D("2026-12-31T05:00:00"))[1] is True


def test_no_lookahead_features_use_sessions_before_target():
    tw, t1, us, night = market()
    f = ol.features(tw, t1, us, night, date(2026, 12, 31))
    d = tw.index[-1]
    assert f.loc[d, "soxx"] == pytest.approx(us["SOXX"].iloc[-2] / us["SOXX"].iloc[-3] - 1)   # 不含同日期的美股
    assert f["soxx"].iloc[-1] == pytest.approx(us["SOXX"].iloc[-1] / us["SOXX"].iloc[-2] - 1)
    assert f["p_sox"].iloc[-1] == 0 and np.isnan(f["y"].iloc[-1])


def test_holiday_sessions_after_night_are_added():
    tw, t1, us, night = market()
    extra = pd.DatetimeIndex(["2026-12-31"])                            # 台股休市、美股照常
    us = {k: pd.concat([v, pd.Series(v.iloc[-1] * 1.05, extra)]) for k, v in us.items()}
    f = ol.features(tw, t1, us, night, date(2027, 1, 4))
    assert f["p_sox"].iloc[-1] == pytest.approx(.05)
    assert ol.later_us_done(date(2027, 1, 4), date(2026, 12, 30), D("2026-12-31T20:00:00")) is False
    assert ol.later_us_done(date(2027, 1, 4), date(2026, 12, 30), D("2027-01-01T06:00:00")) is True
    assert ol.later_us_done(date(2026, 12, 31), date(2026, 12, 30), D("2026-12-30T20:00:00")) is True


def test_target_session():
    open_ = lambda d: d.weekday() < 5 and d != date(2027, 1, 1)
    assert ol.sessions(D("2027-01-02T09:00:00"), date(2026, 12, 31), open_) == date(2027, 1, 4)
    assert ol.sessions(D("2027-01-04T10:00:00"), date(2026, 12, 31), open_) == date(2027, 1, 4)
    assert ol.sessions(D("2027-01-04T13:30:00"), date(2026, 12, 31), open_) is None      # 已收盤、日線還沒更新
    assert ol.sessions(D("2027-01-05T09:00:00"), date(2026, 12, 31), open_) is None      # 缺一天，不拿舊收盤


def test_finmind_rows():
    row = lambda **k: dict(date="2026-12-31", contract_date="202701", trading_session="after_market", close=38470, spread=-720, volume=9) | k
    s = ol.night_series([row(), row(contract_date="202702", close=40000, spread=5, volume=2), row(contract_date="202701/202702", volume=99),
                         row(trading_session="position", close=1, volume=99), row(date="2026-12-30", close=0)])
    assert list(s.index) == [pd.Timestamp("2026-12-31")] and s.iloc[0] == pytest.approx(-720 / 39190)
    assert ol.night_series([]).empty and ol.night_series([{"x": 1}]).empty


def test_sigma_widens_after_shock():
    tw, t1, us, night = market()
    calm = ol.build(tw, t1, us, night, date(2026, 12, 31), D("2026-12-31T07:00:00"), quote(0))["sigma"]
    tw2 = tw.copy()
    tw2.iloc[-1] *= 1.05
    assert ol.build(tw2, t1, us, night, date(2026, 12, 31), D("2026-12-31T07:00:00"), quote(0))["sigma"] > calm * 1.5


def frame(n=150, seed=3):
    r = np.random.default_rng(seed)
    days = pd.bdate_range(end="2026-12-30", periods=n)
    move = market()[0].pct_change().reindex(days).fillna(0).to_numpy()      # 連動約 1 倍的個股
    c = 100 * np.cumprod(1 + move + r.normal(0, .004, n))
    o = c * (1 + r.normal(0, .004, n))
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.008, "Low": np.minimum(o, c) * .992, "Close": c}, index=days)


@pytest.mark.parametrize("index", [True, False])
def test_probabilities_move_with_direction_and_stay_ordered(index):
    res = dl.compute(frame(), now=D("2026-12-31T08:00:00").replace(tzinfo=None), index=index)
    down, up = (dl.with_probs(res, make(quote=quote(p))) for p in (-.018, .018))
    for r in (down, up):
        assert r["prob_mode"] == "night" and r["rates"]["R2"] <= r["rates"]["R1"] and r["rates"]["S2"] <= r["rates"]["S1"]
        assert all(0 <= r["rates"][k] <= 100 for k in ol.KEYS) and r["hist_rates"] == res["rates"]
    assert down["rates"]["S1"] > up["rates"]["S1"] and down["rates"]["R1"] < up["rates"]["R1"] and down["up"] < 50 < up["up"]
    assert "估計機率" in dl.strip_html(up) and "台指夜盤" in dl.strip_html(up) and "過去命中" in dl.strip_html(res)
    assert res.get("prob_mode") is None                                   # 原物件不被改動


def test_other_target_day_uses_distance_only():
    res = dl.compute(frame(), now=D("2026-12-31T08:00:00").replace(tzinfo=None))
    r = dl.with_probs(res, make(quote=quote(-.018)) | {"target": date(2027, 1, 4)})
    assert r["prob_mode"] == "none" and r["up"] is None
    assert dl.with_probs(None, None) is None


def test_page_text():
    text = ol.html(make(quote=quote(-.018)))
    for word in ("收跌機率較高", "台指夜盤", "開盤後到收盤的方向命中只有 48%", "不是買賣建議", "大盤收跌"):
        assert word in text
    assert "暫定值" not in text and "暫定值" in ol.html(make(now="2026-12-30T23:30:00", quote=quote(-.01)))
    assert "nan" not in text.lower()


def test_params_are_sane():
    for m in ("night", "us"):
        z = PARAMS[m]["z"]
        assert z == sorted(z) and len(z) == 41 and ol.up_prob(m, 0, .01) == pytest.approx(.5, abs=.06)
    for b in BUCKETS.values():
        assert len(b["rows"]) == len(b["cuts"]) + 1 and sum(r[0] for r in b["rows"]) == 2328


def test_current_never_raises_offline(monkeypatch):
    monkeypatch.setattr(ol, "_STORE", {"at": None, "tried": None, "ctx": None})
    assert ol.current(wait=5) is None


def test_finished_day_is_dropped(monkeypatch):
    ctx = make(quote=quote(-.01))
    now = D("2026-12-31T13:31:00")
    monkeypatch.setattr(ol, "_STORE", {"at": now, "tried": now, "ctx": ctx})
    assert ol.current(now) is None and ol.current(now - timedelta(hours=3)) is ctx


def test_open_probability_never_shows_zero_or_hundred():
    a, b = make(quote=quote(-.05)), make(quote=quote(.05))
    assert (a["p_open"], b["p_open"]) == (.02, .98) and (round(a["p_open"] * 100), round(b["p_open"] * 100)) == (2, 98)
    assert .3 < make(quote=quote(0))["p_open"] < .8                       # 中間的數值不受影響
