"""v11.9.7 整合檢查：Claude v11.9.6 × Antigravity v11.9.5-realtime-71。
Antigravity 測試的檢查目的改寫到整合後介面；另把比對時重現的錯誤固定為回歸案例。離線、不連網。"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

import daily_warroom_report as W
import quant_enhancer as Q
from test_claude_v1193 import _Resp
from test_live_v1196 import ns_with

TPE = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 16, 11, 7, 31, tzinfo=TPE)
REAL = json.loads((Path(__file__).parent / "data" / "twse_mis_20261216_1107.json").read_text(encoding="utf8"))


def real_get(url):
    codes = [c.split("_")[1].split(".")[0] for c in url.split("ex_ch=")[1].split("&")[0].split("|")]
    return _Resp({"msgArray": [r for r in REAL["msgArray"] if r["c"] in codes]})


# ── 比對發現的 Antigravity 錯誤，整合版不得再現 ──

def test_batch_keeps_busy_stocks_when_z_is_dash():
    ns, _ = ns_with(real_get)
    got = ns["fetch_twse_realtime_batch"](["2330.TW", "2317.TW", "6488.TWO"])
    assert {k: v["match_price"] for k, v in got.items()} == {"2330.TW": 2015.0, "2317.TW": 209.0, "6488.TWO": 485.5}


def _bundle(rows, **extra):
    base = {"generated_at": "2026/12/16 11:05（CST）", "us_quotes": {}, "tw_pack": {"ok": False},
            "p2330": {"ok": False}, "p8039": {"ok": False}, "macro_snap": None, "lead_bias_pct": 0.0,
            "vix_px": 18.0, "spx_px": 6000.0, "watchlist_67": rows}
    base.update(extra)
    return base


def test_live_only_row_does_not_crash_report():
    rows = [{"code": "2881", "yf_sym": "2881.TW", "name": "富邦金", "group": W.MY_GROUP, "ok": False,
             "restricted": False, "note": "★待核對"}]
    live = {"2881.TW": {"is_trading": True, "date_str": "20261216", "time": "11:06:00", "match_price": 95.0,
                        "yesterday_close": 90.0, "lots": 9}}
    built = W.build_warroom_report_parts(bundle=_bundle(W.apply_live_quotes(rows, live, NOW)), twse_dash=None,
                                         compact_mode=False)
    assert "2881 富邦金（現 95.00 / +5.56%｜成交 11:06:00）｜均線資料不足・僅列即時價" in "\n".join(built["parts"])


@pytest.mark.parametrize("tick", ["12:45:00", "11:07:32", "13:30:01", "08:59:59"])
def test_future_or_off_session_trade_not_live(tick):
    row = {"code": "2330", "yf_sym": "2330.TW", "name": "台積電", "group": "🏛️核心權值", "ok": True,
           "restricted": False, "close": 1990.0, "chg_pct": -0.5, "bar_date": "12/15"}
    q = {"2330.TW": {"is_trading": True, "date_str": "20261216", "time": tick, "match_price": 2100.0,
                     "yesterday_close": 2000.0}}
    r = W.apply_live_quotes([row], q, NOW)[0]
    assert r["live"] is False and r["close"] == 1990.0


def test_leader_header_keeps_daily_close_and_adds_live_line():
    p = {"ok": True, "close": 1990.0, "pct": -0.5, "vol_lots": 30000, "ma5": 1, "ma20": 1, "ma60": 1,
         "ma20_gap": 0.0, "v_ratio": 1.0, "dif": 0.0, "osc": 0.0, "last_date": "12/15", "ew": {},
         "v5_lots": 1, "v20_lots": 1, "live": {"close": 2015.0, "chg_pct": 0.75, "src": "成交 11:06:00"}}
    lines = W._format_leader_wave_section("2330", "台積電", p).splitlines()
    assert "12/15 收 1,990.00" in lines[0] and "2,015" not in lines[0]
    assert lines[1].startswith("- 盤中即時：現 2,015.00")


def test_report_keeps_separate_timestamps():
    text = "\n".join(W.build_warroom_report_parts(
        bundle=_bundle([], live_at="11:07:40 取得 0 檔"), twse_dash=None, compact_mode=False)["parts"])
    assert "盤勢更新：2026/12/16 11:05（CST）｜個股即時報價：11:07:40 取得 0 檔" in text


def test_display_status_and_regular_trade_agree_on_future_tick():
    import stock_analysis_v117 as sa
    ns, _ = ns_with(real_get)
    q = {"date_str": "20261216", "time": "11:07:34", "is_trading": True, "match_price": 2015.0}
    assert "盤中即時撮合" not in ns["twse_display_status"](q, NOW)
    assert sa.regular_trade(q, NOW) is False


# ── Antigravity 測試目的（改寫到整合版介面） ──

def test_batch_71_in_three_requests_and_rejects_inverted_range():
    def fake(url):
        items = []
        for ch in url.split("ex_ch=")[1].split("&")[0].split("|"):
            mkt, rest = ch.split("_")
            code = rest.replace(".tw", "")
            hi, lo = ("95", "105") if code == "9999" else ("106.0", "101.0")
            items.append({"c": code, "ex": mkt, "n": f"股{code}", "z": "105.5", "y": "100.0", "h": hi, "l": lo,
                          "v": "500", "d": "20261216", "t": "10:14:55"})
        return _Resp({"msgArray": items})
    ns, calls = ns_with(fake, now=datetime(2026, 12, 16, 10, 15, tzinfo=TPE))
    out = ns["fetch_twse_realtime_batch"]([f"{1100 + i}.TW" for i in range(70)] + ["9999.TW"])
    assert len(calls) == 3 and len(out) == 70 and "9999.TW" not in out
    assert out["1100.TW"]["match_price"] == 105.5 and out["1100.TW"]["is_trading"] is True


def test_specs_expand_67_to_71_from_all_sources():
    sess = {"mc_watchlist": [{"code": "2882", "yf_ticker": "2882.TW"}],
            "pf_table": pd.DataFrame({"代號": ["00878", None], "股數": [1000, None], "成本均價": [None, None]})}
    extra = W.collect_extra_symbols(tw_favorites=["2330.TW", "2881.TW"], session=sess, typed="00919、2330",
                                    stock_names={"2881.TW": "富邦金", "00878.TW": "國泰永續高股息"})
    specs = W.build_watchlist_specs(extra)
    codes = [s[0] for s in specs]
    assert len(specs) == 105 and len(set(codes)) == 105            # R11.2：101 檔＋4 檔自選
    assert {"2881", "2882", "00878", "00919"} <= set(codes)
    assert ("2881", "2881.TW", "富邦金", W.MY_GROUP, "個股") in specs


def test_restricted_favorite_listed_under_isolation():
    base = {s[0] for s in Q.FULL_WATCHLIST_67}
    code = next(c for c in sorted(W.RESTRICTED_CODES) if c not in base) if set(W.RESTRICTED_CODES) - base else None
    if code is None:
        pytest.skip("所有隔離代號已在內建清單")
    spec = [s for s in W.build_watchlist_specs([(f"{code}.TW", code)]) if s[0] == code][0]
    assert spec[3] == W.DELISTED_GROUP


def test_previous_day_quote_not_live():
    row = {"code": "2881", "yf_sym": "2881.TW", "name": "富邦金", "group": W.MY_GROUP, "ok": True,
           "restricted": False, "close": 90.0, "chg_pct": 0.0, "bar_date": "12/15"}
    q = {"2881.TW": {"is_trading": True, "date_str": "20261215", "time": "13:30:00", "match_price": 95.0,
                     "yesterday_close": 90.0}}
    assert W.apply_live_quotes([row], q, NOW)[0]["live"] is False


def test_headers_and_session_used_when_available():
    seen = {}

    class Sess:
        def get(self, url, headers=None, timeout=None):
            seen.setdefault("urls", []).append(url)
            seen["headers"] = headers
            return real_get(url) if "getStockInfo" in url else _Resp({})

    ns, _ = ns_with(real_get)
    ns["requests"].Session = Sess
    ns["TWSE_MIS_HEADERS"] = {"Referer": "https://mis.twse.com.tw/stock/fibest.jsp", "User-Agent": "x"}
    ns["_TWSE_MIS_SESSION"], ns["_TWSE_MIS_WARMED_TS"] = None, 0.0
    import time as _t
    ns["time"] = _t
    import ast as _ast
    tree = _ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf8"))
    nodes = [n for n in tree.body if isinstance(n, _ast.FunctionDef) and n.name in ("_get_twse_mis_session", "_twse_getter")]
    exec(compile(_ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), ns)
    q = ns["fetch_twse_realtime"]("2330.TW")
    assert q["match_price"] == 2015.0
    # R4：不再預熱 index.jsp（每條執行緒預熱會超過證交所每 5 秒 3 個請求的上限），直接查報價並帶 Referer。
    assert "getStockInfo.jsp" in seen["urls"][0] and not any(u.endswith("/stock/index.jsp") for u in seen["urls"])
    assert "Referer" in seen["headers"]
