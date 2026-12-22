"""R11.9 外部站交叉比對修正：合成資料、不連網。"""
from datetime import datetime, timezone

import pandas as pd

import stock_analysis_v117 as sa


def _vix():
    i = pd.DatetimeIndex(["2026-12-18", "2026-12-21", "2026-12-22"], tz="America/Chicago")
    return pd.DataFrame({"Close": [17.39, 17.0, 17.7]}, index=i)


def test_unfinished_us_session_is_dropped():
    f = lambda *a: list(sa.completed_us_frame(_vix(), datetime(*a, tzinfo=timezone.utc))["Close"])
    assert f(2026, 12, 22, 10, 30) == [17.39, 17.0]          # 台灣 18:30，美股尚未開盤
    assert f(2026, 12, 22, 20, 59) == [17.39, 17.0]          # 美東 15:59
    assert f(2026, 12, 22, 21, 30)[-1] == 17.7               # 收盤後
    assert sa.completed_us_frame(None) is None


def _patch(monkeypatch, day, table):
    def f(d):
        if table is None:
            raise ValueError("offline")
        return day, table
    monkeypatch.setattr(sa, "_twse_valuation_table", f)


VAL = dict(pe=11.96, pb=1.35, bps=94.59, yield_pct=3.3, eps_ttm=10.7, bar_day="2026-12-22")
ROW = {"2881": dict(pe=12.7, pbr=1.49, yield_pct=3.32)}


def test_official_valuation(monkeypatch):
    _patch(monkeypatch, "2026-12-22", ROW)
    v = sa.official_valuation(VAL, "2881", 128.0)
    assert (v["pe"], v["pb"], v["yield_pct"], v["bps"]) == (12.7, 1.49, 3.32, 85.91)
    assert v["source"] == "證交所公告" and v["val_day"] == "2026-12-22" and v["eps_ttm"] == 10.7
    _patch(monkeypatch, "2026-12-21", ROW)
    assert sa.official_valuation(VAL, "2881", 128.0)["bps"] is None      # 不同日不回推


def test_official_valuation_falls_back(monkeypatch):
    for t in (None, ROW):
        _patch(monkeypatch, "2026-12-22", t)
        v = sa.official_valuation(VAL, "6488", 550.0)
        assert v["source"] == "Yahoo Finance" and v["pb"] == 1.35 and v["val_day"] == ""


def test_valuation_table_steps_back_until_published(monkeypatch):
    import requests
    f = ["證券代號", "證券名稱", "收盤價", "殖利率(%)", "股利年度", "本益比", "股價淨值比", "財報年/季"]
    asked = []

    class R:
        def __init__(self, url):
            self.d = url.split("date=")[1][:8]
            asked.append(self.d)

        def raise_for_status(self):
            pass

        def json(self):
            if self.d == "20261222":
                return {"stat": "很抱歉，沒有符合條件的資料!"}
            return {"stat": "OK", "date": self.d, "fields": f,
                    "data": [["2330", "台積電", "2,195.00", "1.00", 114, "22.34", "8.13", "115/3"]]}

    monkeypatch.setattr(requests, "get", lambda url, **k: R(url))
    fn = getattr(sa._twse_valuation_table, "__wrapped__", sa._twse_valuation_table)
    day, t = fn("2026-12-22")
    assert day == "2026-12-21" and t["2330"]["pe"] == 22.34 and asked == ["20261222", "20261221"]


def test_summary_does_not_call_revenue_a_price_signal():
    r = lambda n, t=True: {"name": n, "triggered": t}
    assert "尚未出現進場訊號" in sa.timing_summary([r("營收年增成長")], [])
    assert sa.timing_summary([r("回檔支撐反彈")], []).startswith("價量出現進場")
    assert "矛盾" in sa.timing_summary([r("營收年增成長")], [r("跌破關鍵均線")])
    assert "未觸發" in sa.timing_summary([r("營收年增成長", False)], [])
