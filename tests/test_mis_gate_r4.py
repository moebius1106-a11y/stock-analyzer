"""R4：證交所 MIS 流量閘門。上限為每 5 秒 3 個請求（超過會被暫時封鎖），全程序共用。離線、不連網。"""
import ast
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))


def _app_ns(fake_requests, now):
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    want = {"twse_quote_status", "twse_display_status", "fetch_twse_realtime", "fetch_twse_realtime_batch",
            "normalize_ticker", "_get_twse_mis_session", "_twse_getter"}
    nodes = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in want:
            n.decorator_list = []
            nodes.append(n)
        elif isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("TWSE_MIS_HEADERS",) for t in n.targets):
            nodes.append(n)
        elif (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Attribute)
              and getattr(n.targets[0].value, "id", "").startswith("fetch_twse_realtime")):
            nodes.append(n)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now

    ns = {"datetime": Clock, "TAIPEI_TZ": TPE, "pd": pd, "np": np, "math": math, "time": time,
          "requests": fake_requests, "GLOBAL_STOCK_NAMES": {}}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), ns)
    return ns


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload
        self.headers = {}

    def json(self):
        return self.payload


def _recorder():
    log = []
    lock = threading.Lock()

    def get(url, headers=None, timeout=None):
        with lock:
            log.append((time.monotonic(), url))
        return _Resp({"msgArray": []})

    class Session:
        def get(self, url, headers=None, timeout=None):
            return get(url, headers, timeout)

    class R:
        pass

    R.get = staticmethod(get)
    R.Session = Session
    return R, log


def _max_in_window(stamps, window=5.0):
    stamps = sorted(stamps)
    return max((sum(1 for s in stamps if t <= s < t + window) for t in stamps), default=0)


def test_burst_from_threads_stays_within_mis_limit():
    """一次刷新 5 條新執行緒各查一檔：原本每條先預熱再查價，5 秒內會打出 10 次。"""
    import market_live
    market_live.MIS_GATE.reset()
    fake, log = _recorder()
    ns = _app_ns(fake, datetime(2026, 12, 18, 10, 0, tzinfo=TPE))
    with ThreadPoolExecutor(max_workers=5) as ex:
        list(ex.map(ns["fetch_twse_realtime"], ["2330.TW", "2317.TW", "2454.TW", "2382.TW", "2308.TW"]))
    mis = [t for t, u in log if "mis.twse.com.tw" in u]
    assert _max_in_window(mis) <= 3, f"5 秒內打了 {_max_in_window(mis)} 次 MIS"


ROW = {"c": "2330", "ex": "tse", "n": "台積電", "d": "20261218", "t": "10:00:00", "z": "2100.0000",
       "y": "2090.0000", "o": "2095.0000", "h": "2110.0000", "l": "2080.0000", "v": "1000",
       "a": "2105.0000_", "b": "2100.0000_", "f": "1_", "g": "1_"}


def _counting(payload_fn):
    log = []

    def get(url, headers=None, timeout=None):
        log.append(url)
        return payload_fn(url)

    class Session:
        def get(self, url, headers=None, timeout=None):
            return get(url, headers, timeout)

    class R:
        pass

    R.get = staticmethod(get)
    R.Session = Session
    return R, log


def _fresh_ns(payload_fn):
    import market_live
    market_live.MIS_GATE.reset()
    fake, log = _counting(payload_fn)
    ns = _app_ns(fake, datetime(2026, 12, 18, 10, 0, 5, tzinfo=TPE))
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    extra = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("_quote_cache_get", "_quote_cache_put")]
    names = ("_MIS_QUOTE_CACHE", "_MIS_QUOTE_LOCK")
    extra += [n for n in tree.body if (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in names for t in n.targets))
              or (isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") in names)]
    ns["threading"] = threading
    exec(compile(ast.Module(body=extra, type_ignores=[]), "app.py", "exec"), ns)
    return ns, log


def test_quote_cache_serves_repeat_requests_without_network():
    ns, log = _fresh_ns(lambda u: _Resp({"msgArray": [ROW]}))
    a = ns["fetch_twse_realtime"]("2330.TW")
    b = ns["fetch_twse_realtime"]("2330.TW")
    c = ns["fetch_twse_realtime_batch"](["2330.TW"])
    assert a["match_price"] == b["match_price"] == c["2330.TW"]["match_price"] == 2100.0
    assert len(log) == 1


def test_batch_only_requests_missing_symbols():
    rows = {"2330": ROW, "2317": dict(ROW, c="2317", n="鴻海", z="210.0000", y="208.0000", h="212.0000",
                                       l="205.0000", o="209.0000", a="210.5000_", b="210.0000_")}

    def payload(url):
        codes = [c.split("_")[1].split(".")[0] for c in url.split("ex_ch=")[1].split("&")[0].split("|")]
        return _Resp({"msgArray": [rows[c] for c in codes if c in rows]})
    ns, log = _fresh_ns(payload)
    ns["fetch_twse_realtime"]("2330.TW")
    got = ns["fetch_twse_realtime_batch"](["2330.TW", "2317.TW"])
    assert set(got) == {"2330.TW", "2317.TW"} and len(log) == 2
    assert "2330" not in log[1].split("ex_ch=")[1]


def test_stale_quote_used_when_blocked_and_cooldown_stops_traffic():
    import market_live
    state = {"fail": False}

    def payload(url):
        if state["fail"]:
            raise ConnectionResetError("Connection reset by peer")
        return _Resp({"msgArray": [ROW]})
    ns, log = _fresh_ns(payload)
    first = ns["fetch_twse_realtime"]("2330.TW")
    state["fail"] = True
    with ns["_MIS_QUOTE_LOCK"]:
        for k, (t, q) in list(ns["_MIS_QUOTE_CACHE"].items()):
            ns["_MIS_QUOTE_CACHE"][k] = (t - 10, q)          # 讓快取過了新鮮期
    again = ns["fetch_twse_realtime"]("2330.TW")
    assert again["match_price"] == first["match_price"] and again["time"] == "10:00:00"
    assert market_live.MIS_GATE.state()["cooling"] is True    # 連線被重置兩次 → 冷卻
    n = len(log)
    ns["fetch_twse_realtime_batch"](["2330.TW", "2454.TW"])
    assert len(log) == n                                        # 冷卻中不再打證交所
    assert "限流" in ns["fetch_twse_realtime"].last_status["reason"] or "冷卻" in ns["fetch_twse_realtime"].last_status["reason"]


@pytest.mark.parametrize("exc,blocked,word", [
    (ConnectionResetError("Connection reset by peer"), True, "中斷"),
    (ConnectionRefusedError("Connection refused"), True, "中斷"),
    (TimeoutError("read timed out"), False, "逾時"),
    (OSError("getaddrinfo failed NameResolution"), False, "DNS"),
])
def test_failure_classification(exc, blocked, word):
    import market_live
    reason, is_blocked = market_live.classify_failure(exc)
    assert is_blocked is blocked and word in reason


@pytest.mark.parametrize("status,blocked", [(403, True), (429, True), (503, True), (404, False)])
def test_http_status_classification(status, blocked):
    import market_live
    reason, is_blocked = market_live.classify_failure(status=status)
    assert is_blocked is blocked and str(status) in reason


def test_cooldown_grows_and_success_resets():
    import market_live
    g = market_live.MisGate()
    g.report(False, "x", blocked=True)
    first = g.state()["cool_left"]
    g.cool_until = 0
    g.report(False, "x", blocked=True)
    assert g.state()["cool_left"] > first
    g.cool_until = 0
    g.report(True)
    assert g.strikes == 0 and g.acquire(0)


def test_gate_denies_instead_of_queueing_forever():
    import market_live
    g = market_live.MisGate(limit=3, window=5.5)
    assert all(g.acquire(0) for _ in range(3))
    t = time.monotonic()
    assert g.acquire(0.3) is False and time.monotonic() - t < 0.6


def test_link_note_explains_cooldown():
    import market_live
    import mobile_chip_hub as hub

    def f(t):
        return None
    f.last_status = {"ok": True}
    assert hub.live_link_note(f) == ""
    market_live.MIS_GATE.report(False, "x", blocked=True)
    note = hub.live_link_note(f)
    assert "限流冷卻中" in note and "沿用最近報價" in note
    market_live.MIS_GATE.reset()
    assert hub.live_link_note(f) == ""
