"""R11.7 當日目標價與結果、期交所台指期、期貨判讀不得捏造家數：合成資料、不連網。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import daily_warroom_report as dw
from desk_ui import daily_levels as dl
from test_r115_daily_levels import _frame

TPE = timezone(timedelta(hours=8))
NOON = datetime(2026, 12, 22, 12, 0, tzinfo=TPE)
EVE = NOON.replace(hour=15)
ROOT = Path(dl.__file__).resolve().parents[1]


def test_after_close_keeps_today_levels_and_outcome():
    f = _frame()
    mid, end = dl.compute(f, now=NOON), dl.compute(f, now=EVE)
    assert end["day"]["final"] and not mid["day"]["final"]
    assert end["day"]["levels"] == mid["levels"] == mid["day"]["levels"]      # 收盤後看到的今日價位與盤中相同
    assert end["levels"] != end["day"]["levels"] and end["target_day"] == "下一交易日"
    t = f.iloc[-1]
    assert end["day"]["hit_R1"] == (t["high"] >= mid["levels"]["R1"])
    assert abs(end["day"]["pull"] - (1 - t["close"] / t["high"]) * 100) < 1e-9
    s = dl.strip_html(end)
    assert "今日目標價與回檔" in s and "收盤結果" in s and "下一交易日：" in s and "不是買賣建議" in s
    assert "今日結果" not in dl.html(end) and "今日目標價與回檔" in dl.html(end)


def test_after_close_ex_dividend_matches_intraday():
    f = _frame()
    ref = f["close"].iloc[-2] * 0.96
    a, b = (dl.compute(f, now=n, prev_ref=ref) for n in (NOON, EVE))
    assert a["levels"] == b["day"]["levels"] and not b["adjusted"]


def test_preopen_and_weekend():
    f = _frame().iloc[:-1]
    r = dl.compute(f, now=NOON.replace(hour=8))
    assert r["day"]["price"] is None and "開盤前" in dl.strip_html(r) and "觸及" not in dl.strip_html(r)
    w = dl.compute(_frame(), now=datetime(2026, 12, 26, 12, 0, tzinfo=TPE)) or dl.compute(_frame(), now=EVE)
    assert w["target_day"] == "下一交易日"
    assert "★待核對" in dl.strip_html(None)


def test_locked_limit_day_is_not_applicable():
    f = _frame()
    f.loc[f.index[-1], ["open", "high", "low", "close"]] = 121.0
    f.loc[f.index[-2], ["open", "high", "low", "close"]] = [109.0, 111.0, 108.0, 110.0]
    r = dl.compute(f, now=EVE)
    assert r["flat"] and "不適用" in dl.brief(r) and not r["day"]["flat"]
    row = dict(code="7823", name="x", ok=True, close=121.0)
    t = dl.table([row], {"7823": r})
    assert t["R1"].isna().all() and t["今日R1"].notna().all() and "不適用" in t["狀態"].iloc[0]
    assert dl.FLAT_NOTE in dl.html(r) and dl.FLAT_NOTE in dl.strip_html(r)


def test_table_hides_duplicate_today_columns_intraday():
    r = dl.compute(_frame(), now=NOON)
    t = dl.table([dict(code="1", name="x", ok=True, close=1.0)], {"1": r})
    assert "今日R1" not in t.columns and t["今日最高"].notna().all()


def test_reference_price_only_from_today():
    q = {"yesterday_close": 100, "date_str": "20261222"}
    assert dl.reference_price(q, NOON) == 100
    assert dl.reference_price({**q, "date_str": "20261221"}, NOON) is None and dl.reference_price(None, NOON) is None


def _tx(sfx, last, ref="38926.00"):
    return {"RtData": {"QuoteList": [{"SymbolID": "TXF-S", "CLastPrice": "1", "CRefPrice": "1"},
            {"SymbolID": "TXFA7" + sfx, "CLastPrice": last, "CRefPrice": ref, "CDate": "20261222", "CTime": "150328"}]}}


def test_taifex_sessions_and_parse():
    s = lambda d, h, m: dw.taifex_session(datetime(2026, 12, d, h, m, tzinfo=TPE))
    assert (s(22, 8, 44), s(22, 8, 45), s(22, 14, 59), s(22, 15, 0), s(26, 10, 0)) == ("1", "0", "0", "1", "1")
    q = dw.parse_taifex(_tx("-M", "38689.00"), "1")
    assert q["ok"] and q["price"] == 38689 and q["pct"] == -0.61 and q["session"] == "夜盤" and q["time"] == "15:03"
    assert not dw.parse_taifex(_tx("-M", ""), "1")["ok"] and not dw.parse_taifex(_tx("-F", "1"), "1")["ok"]
    assert not dw.parse_taifex({}, "0")["ok"]


def test_preopen_line_day_vs_night():
    q = dw.parse_taifex(_tx("-F", "38952"), "0")
    assert "日盤" in dw.preopen_line({"WTX": q}) and "夜盤收" not in dw.preopen_line({"WTX": q})
    assert "夜盤收黑" in dw.preopen_line({"WTX": dw.parse_taifex(_tx("-M", "38689"), "1")})


def test_no_fabricated_consensus_or_daytrade_push():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert '"opinions": 8' not in app and "期顧共識" not in app and "權威期顧" not in app and '"rule_based": True' in app
    for bad in ("當沖實戰決策室", "市價清倉", "當沖進場後", "當沖強制平倉"):
        assert bad not in app
    assert "本頁所有數據均經即時" not in (ROOT / "research_desk.py").read_text(encoding="utf-8")


def test_strip_wired_above_chart():
    hub = (ROOT / "mobile_chip_hub.py").read_text(encoding="utf-8")
    assert hub.index("_dl.strip_html(") < hub.index("shown = not restricted and render_desk(")
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "_dl.strip_html(" in app and app.index("        _market_levels()\n") < app.index("        _market_pulse()\n")
