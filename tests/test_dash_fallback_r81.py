"""R8.1：大盤統計被流量閘門暫緩時沿用最近一次成功資料；盤勢脈動以頁首資料補加權。離線、合成資料。"""
from __future__ import annotations

import ast
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

import market_live
from desk_ui import pulse

ROOT = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))


@pytest.fixture(autouse=True)
def _clean():
    market_live.DASH_LAST.clear()
    yield
    market_live.DASH_LAST.clear()


# ---------- keep_dash ----------

def _r(**kw):
    base = {k: 0.0 for k in market_live.DASH_IDX_KEYS + market_live.DASH_OHLC_KEYS}
    base.update(trade_date_ymd="", data_time="2026-12-18 10:00:00", bid_lots=None)
    base.update(kw)
    return base


def test_keep_dash_restores_recent_intraday_data_only():
    good = _r(twii_price=38400.0, twii_high=38500.0, twii_low=38200.0, trade_date_ymd="20261218",
              data_time="2026-12-18 10:15:00")
    assert market_live.keep_dash("idx", good, True, now_mono=100.0) == ""
    fresh = _r()
    assert market_live.keep_dash("idx", fresh, False, now_mono=150.0) == "10:15:00"
    assert fresh["twii_price"] == 38400.0 and fresh["twii_high"] == 38500.0
    old = _r()
    assert market_live.keep_dash("idx", old, False, now_mono=100.0 + 91) == ""
    assert old["twii_price"] == 0.0                                   # 盤中超過 90 秒不沿用


def test_keep_dash_after_close_keeps_final_values():
    final = _r(twii_price=38437.38, trade_date_ymd="20261218", data_time="2026-12-18 13:33:00")
    market_live.keep_dash("idx", final, True, now_mono=0.0)
    later = _r()
    assert market_live.keep_dash("idx", later, False, now_mono=36000.0) == "13:33:00"
    assert later["twii_price"] == 38437.38


def test_keep_dash_never_overwrites_with_empty_values():
    market_live.keep_dash("ohlc", _r(bid_lots=500000, ask_lots=None), True, now_mono=0.0)
    cur = _r(ask_lots=410000)
    market_live.keep_dash("ohlc", cur, False, now_mono=10.0)
    assert cur["bid_lots"] == 500000 and cur["ask_lots"] == 410000


def test_nothing_remembered_means_nothing_restored():
    cur = _r()
    assert market_live.keep_dash("idx", cur, False, now_mono=1.0) == ""
    assert cur["twii_price"] == 0.0


# ---------- 大盤統計函式整合 ----------

def _dash_fn(get):
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    want = {"fetch_twse_market_dashboard", "_parse_int_clean", "_parse_updown_pair", "safe_float"}
    nodes = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in want:
            n.decorator_list = []
            nodes.append(n)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 18, 10, 15, 30, tzinfo=TPE)

    class FakeSession:
        def get(self, url, headers=None, timeout=None):
            return get(url)

    Req = type("Req", (), {"Session": FakeSession, "ConnectionError": requests.ConnectionError})

    import numpy as np
    import pandas as pd
    ns = {"datetime": Clock, "TAIPEI_TZ": TPE, "re": re, "math": math, "requests": Req, "pd": pd, "np": np}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), ns)  # noqa: S102  只執行本專案 app.py 的指定函式
    return ns["fetch_twse_market_dashboard"]


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload
        self.headers = {}
        self.text = ""

    def json(self):
        return self.payload


IDX = {"msgArray": [{"ch": "t00.tw", "z": "38400", "y": "38267.23", "o": "38300", "h": "38500", "l": "38200",
                     "v": "180000", "d": "20261218", "t": "10:15:00"},
                    {"ch": "t001.tw", "z": "31100", "y": "31000"}, {"ch": "o00.tw", "z": "262", "y": "260"}]}
OHLC = {"staticObj": {"tz": "180000000000", "t1": "600000", "t2": "400000", "t3": "200000", "t4": "150000"}}


def test_dashboard_reuses_last_good_index_when_gate_defers(monkeypatch):
    market_live.MIS_GATE.reset()
    calls = {"fail": False}

    def get(url):
        if calls["fail"]:
            raise requests.ConnectionError("證交所請求額度已滿，稍後自動重試")
        if "getStockInfo" in url:
            return _Resp(IDX)
        if "mis_ohlc" in url:
            return _Resp(OHLC)
        return _Resp({})

    fn = _dash_fn(get)
    first = fn()
    assert first["twii_high"] == 38500.0 and first["bid_lots"] == 600000 and "stale_note" not in first
    calls["fail"] = True
    second = fn()
    assert second["twii_price"] == 38400.0 and second["twii_high"] == 38500.0 and second["otc_price"] == 262.0
    assert second["bid_lots"] == 600000
    assert second["stale_note"] == "沿用 10:15:00 指數、委買委賣"
    assert second["data_time"] == "2026-12-18 10:15:00"              # 標示資料本身的時間，不是現在
    assert "盤中" in second["market_phase"]


# ---------- 盤勢脈動以頁首資料補加權 ----------

def test_pulse_fills_index_from_header_and_says_so():
    header = {"price": 38437.38, "prev": 38267.23, "change": 170.15, "pct": 0.44, "time": "13:33:00",
              "source": "證交所 MIS"}
    dash = {"twii_price": 0.0, "up_count": 600, "down_count": 411, "flat_count": 69, "otc_price": 0,
            "market_phase": "🟣 已關盤", "data_time": "2026-12-18 23:26:01", "stale_note": "沿用 13:33:00 指數"}
    html = pulse.pulse_html({}, dash, header_index=header)
    assert "加權取自頁首即時資料（證交所 MIS 13:33:00）" in html and "沿用 13:33:00 指數" in html
    assert "+0.44%" in html and "今日高低區間：★待核對" in html     # 沒有開高低就不畫區間
    filled, note = pulse.with_header_index({"twii_price": 38000.0}, header)
    assert note == "" and filled["twii_price"] == 38000.0             # 大盤統計已有資料時不覆蓋


def test_app_passes_header_index_to_pulse():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    assert 'header_index=st.session_state.get("market98_index")' in src
    assert src.count("_m98.keep_dash(") == 2
