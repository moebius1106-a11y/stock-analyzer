"""v11.9.6 即時連線：證交所 mis 回應的 trade 物件、批次查詢、連線狀態。
真實回應樣本（2026-12-16 11:07 台北）存於 tests/data，僅含公開報價欄位；測試不連網。"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import ast
import math

import numpy as np
import pandas as pd

import stock_analysis_v117 as sa
from test_claude_v1193 import _Resp, item

TPE = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 16, 11, 7, 31, tzinfo=TPE)
REAL = json.loads((Path(__file__).parent / "data" / "twse_mis_20261216_1107.json").read_text(encoding="utf8"))


FUNCS = {"twse_quote_status", "twse_display_status", "fetch_twse_realtime", "fetch_twse_realtime_batch",
         "normalize_ticker"}


def ns_with(payload_fn, now=NOW, names=None):
    tree = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf8"))
    nodes = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in FUNCS:
            n.decorator_list = []
            nodes.append(n)
        elif (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Attribute)
              and getattr(n.targets[0].value, "id", "") == "fetch_twse_realtime"):
            nodes.append(n)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now

    ns = {"datetime": Clock, "TAIPEI_TZ": TPE, "pd": pd, "np": np, "math": math,
          "GLOBAL_STOCK_NAMES": {} if names is None else names}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), ns)
    calls = []

    class R:
        @staticmethod
        def get(url, headers=None, timeout=None):
            calls.append(url)
            return payload_fn(url)

    ns["requests"] = R
    return ns, calls


def by_code(url):
    codes = [p.split("_")[1].split(".")[0] for p in url.split("ex_ch=")[1].split("&")[0].split("|")]
    return _Resp({"msgArray": [r for r in REAL["msgArray"] if r["c"] in codes]})


# ── 1. 真實樣本：z 為 "-" 時讀 trade 物件 ──

def test_real_2330_uses_trade_object():
    ns, _ = ns_with(by_code)
    q = ns["fetch_twse_realtime"]("2330.TW")
    assert q["match_price"] == 2015.0 and q["is_trading"] is True
    assert q["time"] == "11:06:00" and q["quote_time"] == "11:06:10"
    assert sa.regular_trade(q, NOW) is True
    assert "盤中即時撮合" in ns["twse_display_status"](q, NOW)


@pytest.mark.parametrize("ticker,price", [("2317.TW", 209.0), ("6488.TWO", 485.5)])
def test_real_rows_with_z_unchanged(ticker, price):
    ns, _ = ns_with(by_code)
    q = ns["fetch_twse_realtime"](ticker)
    assert q["match_price"] == price and q["is_trading"] is True


@pytest.mark.parametrize("trade,price,trading", [
    ({"t": "08:59:30", "z": "1000.0000"}, 999.0, False),   # 試撮時段：不是成交
    ({"t": "13:30:01", "z": "1000.0000"}, 999.0, False),
    ({"t": "10:00:00", "z": "-"}, 999.0, False),
    ({"t": "10:00:00", "z": "abc"}, None, None),            # 格式錯誤整筆拒收
    ({"t": "9:5:0", "z": "1000.0000"}, 999.0, False),
    ({"t": "10:00:00", "z": "1100.0000"}, None, None),      # 區間外（h=1005）拒收
    ("not-a-dict", 999.0, False),
])
def test_trade_object_edges(trade, price, trading):
    ns, _ = ns_with(lambda u: _Resp({"msgArray": [item(z="-", trade=trade)]}))
    q = ns["fetch_twse_realtime"]("2330.TW")
    if price is None:
        assert q is None
    else:
        assert q["match_price"] == price and q["is_trading"] is trading


# ── 2. payload 參數與批次查詢 ──

def test_payload_skips_network():
    ns, calls = ns_with(lambda u: pytest.fail("不應連網"))
    q = ns["fetch_twse_realtime"]("2317.TW", payload=REAL)
    assert q["match_price"] == 209.0 and calls == []


def test_batch_one_request_per_chunk():
    ns, calls = ns_with(by_code)
    got = ns["fetch_twse_realtime_batch"](["2330.TW", "2317.TW", "6488.TWO", "AAPL", "2330.TW"])
    assert len(calls) == 1 and "tse_2330.tw|tse_2317.tw|otc_6488.tw" in calls[0]
    ns["fetch_twse_realtime_batch"](["00631L.TW", "00981A.TW"])
    assert "tse_00631L.tw|tse_00981A.tw" in calls[-1]          # 英文尾碼保持大寫
    assert {k: v["match_price"] for k, v in got.items()} == {"2330.TW": 2015.0, "2317.TW": 209.0, "6488.TWO": 485.5}


def test_batch_chunks_large_lists():
    ns, calls = ns_with(lambda u: _Resp({"msgArray": []}))
    ns["fetch_twse_realtime_batch"]([f"{1101 + i}.TW" for i in range(71)])
    assert len(calls) == 3 and all(c.count("|") <= 29 for c in calls)


# ── 3. 連線狀態 ──

def test_status_records_success_and_failure():
    ns, _ = ns_with(by_code)
    f = ns["fetch_twse_realtime"]
    f("2330.TW")
    assert f.last_status["ok"] is True

    def boom(url):
        raise TimeoutError("read timeout")
    ns2, calls = ns_with(boom)
    f2 = ns2["fetch_twse_realtime"]
    assert f2("2330.TW") is None
    assert f2.last_status["ok"] is False and "逾時" in f2.last_status["reason"]
    assert len(calls) == 2                       # 連線失敗重試一次


def test_status_empty_and_http_error():
    ns, calls = ns_with(lambda u: _Resp({"msgArray": []}))
    f = ns["fetch_twse_realtime"]
    assert f("2330.TW") is None and "查無" in f.last_status["reason"] and len(calls) == 1

    class Bad(_Resp):
        status_code = 503
    ns2, _ = ns_with(lambda u: Bad({}))
    f2 = ns2["fetch_twse_realtime"]
    assert f2("2330.TW") is None and "503" in f2.last_status["reason"]


# ── 4. 行動版：退回日線時說明原因 ──

def test_mobile_link_note():
    import mobile_chip_hub as hub

    def f(t):
        return None
    assert hub.live_link_note(f) == ""
    f.last_status = {"ok": True, "reason": "證交所即時連線正常", "at": "11:07:00"}
    assert hub.live_link_note(f) == ""
    f.last_status = {"ok": False, "reason": "證交所連線逾時", "at": "11:07:31"}
    assert hub.live_link_note(f) == "（證交所連線逾時 11:07:31）"
    f.last_status = {"ok": False, "reason": "<b>x</b>", "at": ""}
    assert "<b>" not in hub.live_link_note(f)


# ── 5. 一鍵戰報：自選股納入、即時覆蓋、動態檔數 ──

import daily_warroom_report as W  # noqa: E402
import quant_enhancer as Q  # noqa: E402


def test_specs_add_favorites_without_duplicates():
    extra = [("2330.TW", "台積電"), ("6488.TWO", "環球晶"), ("3711.TW", "日月光投控"), ("2314.TW", "台揚"),
             ("1101", "台泥"), ("AAPL", "Apple"), ("2059.TW", '<b>川湖</b>'), ("6488.TWO", "重複")]
    specs = W.build_watchlist_specs(extra)
    added = [s for s in specs if s[3] == W.MY_GROUP]
    base = {s[0] for s in Q.FULL_WATCHLIST_67}
    assert [s[0] for s in added] == [c for c in ("6488", "3711", "1101", "2059") if c not in base]
    isolated = [s for s in specs[101:] if s[3] == W.DELISTED_GROUP]      # R10：已下市代號列入已下市組，不查價
    assert [s[0] for s in isolated] == [c for c in ("2314",) if c not in base]
    assert len(specs) == 101 + len(added) + len(isolated) and len({s[0] for s in specs}) == len(specs)
    assert all("<" not in s[2] for s in added)
    assert ("1101", "1101.TW", "台泥", W.MY_GROUP, "個股") in specs or "1101" in base


def test_specs_can_reach_71():
    base = {s[0] for s in Q.FULL_WATCHLIST_67}
    new = [c for c in ("2002", "1216", "2412", "2891", "2882", "1301") if c not in base][:4]
    specs = W.build_watchlist_specs([(f"{c}.TW", c) for c in new])
    assert len(specs) == 101 + len(new)                                 # R11.2：內建清單 101 檔


DAILY = [
    dict(code="2330", yf_sym="2330.TW", name="台積電", group="🏛️核心權值", ok=True, restricted=False,
         close=1990.0, chg_pct=-0.5, vol_lots=30000, above_ma20=True, ma20=1950.0, est_lo=-1.0, est_hi=1.5,
         up_prob=55, tag="守穩月線・拉回限價", bar_date="12/15"),
    dict(code="2317", yf_sym="2317.TW", name="鴻海", group="🏛️核心權值", ok=True, restricted=False,
         close=206.0, chg_pct=0.0, vol_lots=1, above_ma20=False, ma20=210.0, est_lo=-1, est_hi=1,
         up_prob=50, tag="t", bar_date="12/15"),
    dict(code="6488", yf_sym="6488.TWO", name="環球晶", group=W.MY_GROUP, ok=False, restricted=False, note="★待核對"),
    dict(code="3443", yf_sym="3443.TW", name="創意", group="⛔風險隔離", ok=False, restricted=True, note="⛔"),
]


def test_live_overlay_and_counts():
    ns, _ = ns_with(by_code)
    quotes = ns["fetch_twse_realtime_batch"](["2330.TW", "2317.TW", "6488.TWO", "3443.TW"])
    rows = W.apply_live_quotes(DAILY, quotes, NOW)
    r = {x["code"]: x for x in rows}
    assert r["2330"]["live"] and r["2330"]["close"] == 2015.0 and r["2330"]["chg_pct"] == 0.75
    assert r["2330"]["src"] == "成交 11:06:00" and r["2330"]["vol_lots"] == 18442
    assert r["2317"]["above_ma20"] is False and r["2317"]["close"] == 209.0
    assert r["6488"]["ok"] and r["6488"]["live"] and r["6488"]["est_lo"] is None   # 日線缺仍可列即時價
    assert r["3443"]["restricted"] and not r["3443"].get("live")
    assert W.watchlist_counts(rows) == {"total": 4, "live": 3, "daily": 0, "pending": 0, "restricted": 1}
    assert DAILY[0]["close"] == 1990.0                     # 不改動輸入


@pytest.mark.parametrize("q", [
    dict(is_trading=False, date_str="20261216", time="11:00:00", match_price=2010.0, yesterday_close=2000.0),
    dict(is_trading=True, date_str="20261215", time="13:30:00", match_price=2010.0, yesterday_close=2000.0),
    dict(is_trading=True, date_str="20261216", time="11:30:00", match_price=2010.0, yesterday_close=2000.0),
    dict(is_trading=True, date_str="20261216", time="11:00:00", match_price=2010.0, yesterday_close=0),
])
def test_overlay_keeps_daily_when_not_a_trade_now(q):
    rows = W.apply_live_quotes(DAILY[:1], {"2330.TW": q}, NOW)
    assert rows[0]["live"] is False and rows[0]["close"] == 1990.0 and rows[0]["src"] == "日線 12/15"


def _bundle(rows):
    pack = {"ok": False}
    return {"generated_at": "2026/12/16 11:05（CST）", "us_quotes": {}, "tw_pack": pack, "p2330": pack,
            "p8039": pack, "macro_snap": None, "lead_bias_pct": 0.0, "vix_px": 20.0, "spx_px": 7000.0,
            "watchlist_67": rows, "live_at": "11:07:40 取得 3 檔"}


def test_report_text_shows_count_source_and_time():
    rows = W.apply_live_quotes(DAILY, {"2330.TW": dict(is_trading=True, date_str="20261216", time="11:06:00",
                                                       match_price=2015.0, yesterday_close=2000.0, lots=18442)}, NOW)
    built = W.build_warroom_report_parts(bundle=_bundle(rows), twse_dash=None, compact_mode=False)
    text = "\n".join(built["parts"])
    assert "全 4 檔自選股" in text and "全4檔" in text
    assert "（現 2,015.00 / +0.75%｜成交 11:06:00）" in text
    assert "（收 206.00 / +0.00%｜日線 12/15）" in text
    assert "個股即時報價：11:07:40 取得 3 檔" in text
    assert built["counts"]["live"] == 1 and built["total_67_cnt"] == 4


def test_leader_section_shows_live_line():
    pack = dict(ok=True, close=1990.0, pct=-0.5, vol_lots=30000, ma5=1, ma20=1, ma60=1, ma20_gap=0.0,
                v_ratio=1.0, dif=0.0, osc=0.0, last_date="12/15", ew={}, v5_lots=1, v20_lots=1,
                live={"close": 2015.0, "chg_pct": 0.75, "src": "成交 11:06:00"})
    txt = W._format_leader_wave_section("2330", "台積電", pack)
    assert "盤中即時：現 2,015.00 / +0.75%（成交 11:06:00）；以下結構仍以 12/15 日線計算" in txt
    pack.pop("live")
    assert "盤中即時" not in W._format_leader_wave_section("2330", "台積電", pack)
