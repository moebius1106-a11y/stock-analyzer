"""個股報價狀態標籤。收盤後不得再顯示「盤中即時撮合」。

不匯入整個 app.py（會執行整個 Streamlit 頁面），改用 AST 取出相關函式，
在受控命名空間執行。時間固定、網路以假回應取代，不連網。
"""
from __future__ import annotations

import ast
import math
from datetime import datetime as real_datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))
NAMES = ("twse_quote_status", "fetch_twse_realtime", "normalize_ticker", "safe_float")
LIVE = "🟢 盤中即時撮合"
AFTER = "⚪ 今日盤後結算"
PREV = "🟡 前一交易日資料"
PRE = "⚪ 尚未開盤（試撮或參考價）"


def _load(now, require_helper=True):
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    found = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in NAMES:
            node.decorator_list = []
            found[node.name] = node
    need = set(NAMES) if require_helper else set(NAMES) - {"twse_quote_status"}
    assert need <= set(found)

    class FixedDatetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now

    ns = {"datetime": FixedDatetime, "TAIPEI_TZ": TPE, "pd": pd, "np": np,
          "GLOBAL_STOCK_NAMES": {}, "requests": None, "math": math}
    exec(compile(ast.Module(body=list(found.values()), type_ignores=[]), "app.py", "exec"), ns)
    return ns


def at(hms, day="2026-12-14"):
    return real_datetime.fromisoformat(f"{day}T{hms}+08:00")


@pytest.mark.parametrize("now,d,t,expected", [
    # 使用者在線上看到的情境：20:49 看到收盤那筆 13:30:00 成交
    (at("20:49:27"), "20261214", "13:30:00", AFTER),
    (at("13:30:00"), "20261214", "13:30:00", AFTER),
    (at("14:30:00"), "20261214", "13:35:00", AFTER),
    (at("23:59:59"), "20261214", "13:30:00", AFTER),
    # 盤中
    (at("09:00:00"), "20261214", "09:00:00", LIVE),
    (at("10:15:03"), "20261214", "10:15:00", LIVE),
    (at("13:25:10"), "20261214", "13:24:58", LIVE),
    (at("13:29:59"), "20261214", "13:29:55", LIVE),
    # 盤中但成交時間異常：不標盤中
    (at("10:00:00"), "20261214", "08:59:00", AFTER),
    (at("10:00:00"), "20261214", "", AFTER),
    (at("10:00:00"), "20261214", None, AFTER),
    # 開盤前
    (at("08:45:00"), "20261214", "08:45:00", PRE),
    (at("08:59:59"), "20261214", "", PRE),
    # 非今天的報價（假日、昨天、空值）
    (at("10:00:00"), "20261211", "13:30:00", PREV),
    (at("20:00:00"), "", "13:30:00", PREV),
    (at("20:00:00"), None, None, PREV),
    (at("10:00:00", "2026-12-15"), "20261214", "13:30:00", PREV),
])
def test_status_label(now, d, t, expected):
    assert _load(now)["twse_quote_status"](d, t, now) == expected


def test_default_now_is_taipei_time():
    # 主機是 UTC 12:49 時，台北已是 20:49，應判為盤後
    ns = _load(real_datetime(2026, 12, 14, 12, 49, tzinfo=timezone.utc))
    assert ns["twse_quote_status"]("20261214", "13:30:00") == AFTER
    ns = _load(real_datetime(2026, 12, 14, 2, 0, tzinfo=timezone.utc))  # 台北 10:00
    assert ns["twse_quote_status"]("20261214", "09:59:58") == LIVE


class _Resp:
    status_code = 200

    def __init__(self, item):
        self._item = item

    def json(self):
        return {"msgArray": [self._item]}


def _quote(d="20261214", t="13:30:00", z="2050.0000"):
    return {"c": "2330", "n": "台積電", "d": d, "t": t, "z": z, "y": "2010.0000", "o": "2015.0000",
            "h": "2055.0000", "l": "2010.0000", "v": "31234", "b": "2045.0000_2040.0000_", "g": "10_20_",
            "a": "2050.0000_2055.0000_", "f": "5_6_"}


@pytest.mark.parametrize("now,item,label,trading", [
    (at("20:49:27"), _quote(), AFTER, True),  # 原本錯誤：收盤後整晚標成盤中
    (at("10:30:00"), _quote(t="10:29:58"), LIVE, True),
    (at("10:30:00"), _quote(t="10:29:58", z="-"), LIVE, False),
    (at("09:30:00", "2026-12-15"), _quote(), PREV, True),
])
def test_fetch_twse_realtime_uses_label_and_keeps_price(monkeypatch, now, item, label, trading):
    ns = _load(now, require_helper=False)  # 也能直接跑在修正前的 app.py，重現原錯誤

    class FakeRequests:
        @staticmethod
        def get(url, headers=None, timeout=None):
            assert "ex_ch=tse_2330.tw" in url
            return _Resp(item)

    ns["requests"] = FakeRequests
    out = ns["fetch_twse_realtime"]("2330.TW")
    assert out is not None
    assert out["status_label"] == label
    assert out["is_trading"] is trading  # is_trading 語意不變（今天有實際成交價）
    if trading:
        assert out["match_price"] == 2050.0
    assert out["date_str"] == item["d"] and out["time"] == item["t"]


def test_fetch_function_has_no_hardcoded_live_label():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "fetch_twse_realtime")
    literals = {c.value for c in ast.walk(fn) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
    assert LIVE not in literals and AFTER not in literals
    calls = [c for c in ast.walk(fn) if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "twse_quote_status"]
    assert len(calls) == 1
