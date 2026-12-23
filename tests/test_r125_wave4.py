"""R12.5：美股交易時段列、全站大盤目標價列、第四波修正。合成資料、不連網。"""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import backtest as bt
import daily_warroom_report as dw
import market_screener_v1110 as ms
import quant_enhancer as qe
import sim_monitor_panel as sm
from desk_ui import daily_levels as dl
from desk_ui import policy
from desk_ui import us_market as us
from test_r115_daily_levels import _frame
from test_r117_day_levels import EVE, NOON

ROOT = Path(dl.__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))
T = lambda *a: datetime(*a, tzinfo=TPE)


@pytest.mark.parametrize("now,key,end", [
    (T(2026, 12, 23, 7, 44), "post", T(2026, 12, 23, 9)),
    (T(2026, 12, 23, 9, 30), "pause", T(2026, 12, 23, 10)),
    (T(2026, 12, 23, 12), "night", T(2026, 12, 23, 17)),
    (T(2026, 12, 23, 17), "pre", T(2026, 12, 23, 22, 30)),
    (T(2026, 12, 23, 22, 30), "regular", T(2026, 12, 24, 5)),
    (T(2026, 12, 25, 1, 59), "regular", T(2026, 12, 25, 2)),       # 12/24 提早收盤
    (T(2026, 12, 25, 2), "post", T(2026, 12, 25, 6)),
    (T(2026, 12, 25, 10), "closed", T(2026, 12, 28, 10)),          # 聖誕節＋週末
    (T(2027, 1, 18, 12), "closed", T(2027, 1, 19, 10)),            # 馬丁路德金恩日：當晚恢復
    (T(2027, 3, 15, 21, 30), "regular", T(2027, 3, 16, 4)),        # 夏令時間提早一小時
    (T(2026, 12, 6, 12), "closed", T(2026, 12, 7, 10)),            # 上路當天
])
def test_us_status(now, key, end):
    s = us.status(now)
    assert s["key"] == key and s["end"].timestamp() == end.timestamp()


def test_us_segments_total_23_hours_and_never_overlap():
    segs = us.segments(date(2026, 12, 23))
    assert sum((b - a).total_seconds() for _, a, b in segs) == 23 * 3600
    d, prev = date(2026, 1, 2), None
    while d < date(2028, 12, 20):
        for _, a, b in us.segments(d):
            assert a.timestamp() < b.timestamp() and (prev is None or a.timestamp() >= prev)
            prev = b.timestamp()
        d += timedelta(days=1)
    assert not [s for s in us.segments(date(2026, 12, 4)) if s[0] == "night"]


def test_us_bar_text():
    h = us.bar_html(T(2026, 12, 24, 23))
    assert "正規盤交易中" in h and "12/25（五）02:00 收盤" in h and "提早收盤日" in h and "◀ 現在" in h
    assert "★待核對" in us.bar_html(T(2029, 5, 1, 12))
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert app.index("\n_us_session_bar()\n") < app.index("_market_top = st.empty()") < app.index("_market_strip = st.empty()")
    assert "_index_level_line()" in app


def test_index_mini_line():
    a = dl.compute(_frame(start=38000.0), now=NOON, index=True)
    h = dl.mini_html(a)
    assert "大盤今日（12/22）" in h and f"{a['levels']['R1']:,.0f}" in h and f"{a['levels']['S1']:,.0f}" in h and "不是保證" in h
    h = dl.mini_html(dl.compute(_frame(start=38000.0), now=EVE, index=True))
    assert "大盤下一交易日（12/23）" in h and "今日收盤自高點回檔" in h and "觸及" not in h
    assert "★待核對" in dl.mini_html(None)


# ---- 戰報
def test_my_list_keeps_market_and_name_without_readding():
    specs = dw.build_watchlist_specs(None, base_codes=["2330", "4966"], lookup=[("4966.TWO", "譜瑞"), ("9999.TW", "已移除")])
    by = {s[0]: s for s in specs}
    assert set(by) == {"2330", "4966"} and by["4966"][1] == "4966.TWO" and by["4966"][2] == "譜瑞"


def test_line_split_keeps_comparisons_and_budget():
    parts = dw.split_line_memo_parts("標題", "說明", ["VIX < 20 且量比 > 1.5<br><b>粗體</b>", "長" * 20000], max_chars=3000)
    text = "".join(parts)
    assert "VIX < 20 且量比 > 1.5" in text and "<b>" not in text
    assert max(map(len, parts)) <= 3000 and text.count("長") == 20000
    parts = dw.split_line_memo_parts("標" * 60, "說" * 900, ["行" * 300 + "\n"] * 60)
    assert max(map(len, parts)) <= 4950


def _q(sym, last):
    return {"SymbolID": sym, "CLastPrice": last, "CRefPrice": "28000.00", "CTime": "100000", "CDate": "20261223"}


def test_taifex_skips_spread_and_untraded_month():
    base = {"RtCode": "0", "RtData": {"QuoteList": [_q("TXFA7/B7-F", "120.00"), _q("TXFL6-F", ""), _q("TXFA7-F", "28100.00")]}}
    q = dw.parse_taifex(base, "0")
    assert q["ok"] and q["price"] == 28100
    assert dw.taifex_session(datetime(2026, 12, 23, 2, 0, tzinfo=timezone.utc)) == "0"        # 台灣 10:00
    assert dw.taifex_session(T(2027, 1, 1, 10)) == "1"                                       # 元旦


def test_ma_tag():
    assert "站穩月線" in dw.ma_tag("2330", True, 1.2, 1) and "防禦" in dw.ma_tag("2330", False, 1.2, 1)
    assert "槓桿" in dw.ma_tag("00631L", True, 1.2, 1)


def test_compact_groups_include_core_names():
    src = (ROOT / "daily_warroom_report.py").read_text(encoding="utf8")
    assert "GROUP_DISPLAY_ORDER[:4]" not in src
    keep = {policy.G_SPECIAL, policy.G_STAR, policy.G_FIVE, policy.G_CORE}
    codes = {c for c, _, _, g, _ in policy.WATCHLIST if g in keep}
    assert {"2330", "8039", "00631L"} <= codes


# ---- 量化
def _px(opens, closes):
    i = pd.bdate_range("2025-01-01", periods=len(closes))
    return pd.DataFrame({"Open": opens, "Close": closes, "High": closes, "Low": closes, "Volume": 1}, index=i)


def test_overnight_gaps_only_pay_when_already_held():
    """每次訊號隔天都跳空大漲、盤中跌回：真實交易在開盤買進，不可能賺到跳空。"""
    n, c = 200, [100.0]
    rng = np.random.default_rng(3)
    for _ in range(n - 1):
        c.append(c[-1] * (1 + rng.normal(0, .02)))
    close = np.array(c)
    a = qe.compute_ma_crossover_backtest("2330.TW", df_override=_px(close, close))
    sig = pd.Series(close).pipe(lambda s: (s.rolling(5).mean() > s.rolling(20).mean())).shift(1, fill_value=False)
    opens = close.copy()
    entry = sig & ~sig.shift(1, fill_value=False)
    opens[entry.to_numpy()] *= 1.05
    b = qe.compute_ma_crossover_backtest("2330.TW", df_override=_px(opens, close))
    assert b["full_period"]["cum_ret_pct"] < a["full_period"]["cum_ret_pct"]      # 買貴了，績效只能變差


def test_dcf_guards():
    info = {"currentPrice": 100.0, "sharesOutstanding": 1e9, "freeCashflow": 5e9, "totalCash": 0, "totalDebt": 0,
            "currency": "TWD", "financialCurrency": "USD", "revenueGrowth": 0.05}
    assert "財報幣別 USD" in qe._currency_gap(info) and qe._currency_gap({**info, "financialCurrency": "TWD"}) == ""
    assert not qe.compute_dcf_valuation("2314.TW")["has_dcf"]


def test_circuit_breaker_never_touches_disk():
    src = (ROOT / "quant_enhancer.py").read_text(encoding="utf8")
    assert "circuit_breaker.json" not in src and "write_text" not in src


def test_canslim_revenue_score_uses_monthly_revenue():
    src = (ROOT / "quant_enhancer.py").read_text(encoding="utf8")
    assert "revenue_map=revenue_map" in src and "canslim_max" in src


def test_universe_matches_policy():
    listed = {s: f"{c} {n}" for c, s, n, _, _ in policy.WATCHLIST}
    for sym, label in qe.DEFAULT_CORE_UNIVERSE:
        assert listed.get(sym, label) == label


# ---- 選股器
def test_roc_dates():
    f = ms.parse_roc_date
    assert f("1151220") == f("20261220") == f("115/12/20") and f("1151220") is not None
    assert f("26/12/20") is None and f("9991399") is None


def test_sessions_missing_outside_calendar():
    assert ms._sessions_missing(date(2029, 3, 1), date(2029, 3, 2)) == 0
    assert ms._sessions_missing(date(2029, 3, 1), date(2029, 3, 20)) == 1
    assert ms._sessions_missing(date(2026, 12, 21), date(2026, 12, 23)) != 0


def test_failed_screener_is_not_cached(monkeypatch):
    calls = []

    class S:
        headers = {}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url, **k):
            calls.append(url)
            raise OSError("down")
    monkeypatch.setattr(ms.requests, "Session", S)
    monkeypatch.setattr(ms, "REQUEST_GAP_SEC", 0)
    ms._screener_cached.clear()
    a = ms.fetch_twse_screener_data()
    n = len(calls)
    assert not a["bwibbu_map"] and a["errors"]
    ms.fetch_twse_screener_data()
    assert len(calls) == 2 * n and any("selectType=ALL" in u for u in calls)


def test_wilson_and_drawdown_limits():
    r = bt.evaluate_trade_sample_adequacy(10, 12)
    assert all(0 <= v <= 100 for v in r.values() if isinstance(v, (int, float)))
    assert bt.compute_mark_to_market_mdd(pd.Series([100, 50, -20, np.inf, np.nan])) == 100.0


# ---- 模擬盤
def _v28(**fut):
    return {"time": "2026-12-22T12:16:53+08:00", "simulation": True, "futures": fut, "recent": [],
            "books": {"x": {"label": "x", "track": "dt", "cash": 100, "net_realized": 0, "unrealized": 0,
                            "positions": 0, "fills": 0, "rejects": 0}}}


def test_missing_futures_fields_are_not_zero():
    v = sm.parse_auto_status_v28(_v28())
    assert v["fut_equity"] is None and v["fut_net"] is None and v["fut_halt"] is None
    v = sm.parse_auto_status_v28(_v28(equity=0, net_realized=-10, halt_new=False))
    assert v["fut_equity"] == 0 and v["fut_net"] == -.1 and v["fut_halt"] is False


def test_heartbeat_naive_now_and_date_only():
    ts = "2026-12-22T12:16:53+08:00"
    assert sm.classify_heartbeat(ts, now_dt=datetime(2026, 12, 22, 12, 17))["age_s"] == 7
    assert sm.classify_heartbeat("2026-12-22", now_dt=T(2026, 12, 22, 12))["stale"]


def test_no_developer_folder_names():
    assert "TWQuant-v2.7-claude" not in (ROOT / "sim_monitor_panel.py").read_text(encoding="utf8")


# ---- 大盤日線缺日：以證交所官方資料補齊
def test_official_rows_fill_missing_index_day():
    import market_live as ml
    raw = {"stat": "OK", "fields": ["日期", "開盤指數", "最高指數", "最低指數", "收盤指數"],
           "data": [["115/12/21", "38,879.71", "39,621.20", "38,759.42", "39,520.69"],
                    ["115/12/22", "39,500.00", "39,100.00", "38,600.00", "38,667.49"],      # 最高低於開盤：不採用
                    ["115/12/24", "1", "2", "1", "2"]]}
    rows = ml.decode_index_month(raw, date(2026, 12, 23))
    assert rows == {"2026-12-21": (38879.71, 39621.20, 38759.42, 39520.69)}
    assert ml.decode_index_month({"stat": "查無資料"}, date(2026, 12, 23)) == {}
    f, now = _frame(start=38000.0), T(2026, 12, 23, 7, 50)
    full = dl.index_result(f, None, now)
    gap = f.iloc[:-1]
    last = f.iloc[-1]
    assert dl.index_result(gap, None, now) is None
    fixed = dl.index_result(gap, None, now, {"2026-12-22": tuple(float(last[k]) for k in ("open", "high", "low", "close"))})
    assert fixed["levels"] == full["levels"] and fixed["rates"] == full["rates"] and fixed["samples"] == full["samples"]
