"""v11.9.5 庫存動態：手動持股、只存工作階段。合成資料、離線，不連券商。"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import mobile_chip_hub as hub

TPE = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=TPE)


def frame(rows):
    return pd.DataFrame(rows, columns=["代號", "股數", "成本均價"])


# ── 輸入解析 ──

def test_parse_merges_duplicates_and_weights_cost():
    got, problems = hub.parse_portfolio_rows(frame([["2330", 1000, 600.0], ["2330", 1000, 800.0], ["0050", 500, None]]))
    assert problems == []
    assert got == [{"code": "2330", "shares": 2000, "cost": 700.0}, {"code": "0050", "shares": 500, "cost": None}]


def test_partial_cost_is_not_guessed():
    got, _ = hub.parse_portfolio_rows(frame([["2330", 1000, 600.0], ["2330", 500, None]]))
    assert got == [{"code": "2330", "shares": 1500, "cost": None}]


@pytest.mark.parametrize("row,hint", [
    (["2314", 1000, None], "已下市"),      # R10：已下市標的（原隔離／禁區範例）
    (["ABC", 1000, None], "無效"),
    (["2330", 0, None], "正整數"),
    (["2330", 10.5, None], "正整數"),
    (["2330", -5, None], "正整數"),
    (["2330", float("inf"), None], "正整數"),
    (["2330", 1000, -1.0], "成本均價無效"),
])
def test_parse_rejects_bad_rows(row, hint):
    got, problems = hub.parse_portfolio_rows(frame([row]))
    assert any(hint in p for p in problems)
    if "成本" in hint:
        assert got == [{"code": "2330", "shares": 1000, "cost": None}]
    else:
        assert got == []


def test_blank_rows_ignored_and_row_cap():
    assert hub.parse_portfolio_rows(frame([[None, None, None], ["", float("nan"), None]])) == ([], [])
    got, problems = hub.parse_portfolio_rows(frame([[f"{1101 + i}", 1000, None] for i in range(35)]))
    assert len(got) == hub.PF_MAX_ROWS and any("前 30 列" in p for p in problems)


# ── 價格來源：只用實際成交或日線收盤 ──

def live(**over):
    base = dict(code="2330", market="tse", name="台積電", match_price=1975.0, yesterday_close=2000.0,
                is_trading=True, date_str="20261216", time="09:59:58")
    base.update(over)
    return base


def hist_pack(sym, last=1990.0, prev=2005.0):
    df = pd.DataFrame({"date": ["26/12/14", "26/12/15"], "close": [prev, last]})
    return {"resolved_ticker": sym, "df": df, "last_close": last, "prev_close": prev}


def test_quote_uses_today_trade(monkeypatch):
    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda s: pytest.fail("不應讀日線"))
    q = hub.portfolio_quote("2330", lambda s: live(), {}, NOW)
    assert (q["price"], q["prev"], q["source"]) == (1975.0, 2000.0, "成交 09:59:58")


@pytest.mark.parametrize("quote", [
    live(is_trading=False),            # 只有參考價（買一／賣一／昨收）
    live(date_str="20261215"),         # 昨天的報價
    None,                              # 拒收或取價失敗
])
def test_quote_falls_back_to_daily_close(monkeypatch, quote):
    monkeypatch.setattr(hub, "_load_symbol_history_pack", hist_pack)
    q = hub.portfolio_quote("2330", lambda s: quote, {}, NOW)
    assert (q["price"], q["prev"], q["source"], q["day"]) == (1990.0, 2005.0, "日線 26/12/15", "2026-12-15")


def test_quote_pending_when_nothing(monkeypatch):
    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda s: {"resolved_ticker": s})
    q = hub.portfolio_quote("2330", lambda s: None, {"2330.TW": "台積電"}, NOW)
    assert q["price"] is None and q["source"] == "★待核對" and q["name"] == "台積電"


# ── 彙總 ──

ROWS = [
    dict(code="2330", name="台積電", shares=10000, cost=None, price=1975.0, prev=2005.0, day="2026-12-16"),
    dict(code="2317", name="鴻海", shares=10000, cost=180.0, price=203.5, prev=206.0, day="2026-12-16"),
    dict(code="2353", name="宏碁", shares=10000, cost=None, price=26.35, prev=26.70, day="2026-12-16"),
]


def test_pulse_totals_and_ratios():
    p = hub.compute_portfolio_pulse(ROWS, bench_pct=-2.9)
    assert p["day_pnl"] == pytest.approx(-300_000 - 25_000 - 3_500)
    prev_value = 2005 * 1e4 + 206 * 1e4 + 26.7 * 1e4
    assert p["day_pct"] == pytest.approx(-328_500 / prev_value * 100)
    assert p["value"] == pytest.approx(1975e4 + 203.5e4 + 26.35e4)
    assert (p["up"], p["flat"], p["down"], p["down_ratio"]) == (0, 0, 3, 100.0)
    assert [r["code"] for r in p["rows"]] == ["2330", "2317", "2353"]
    assert p["rows"][0]["share"] == pytest.approx(300_000 / 328_500 * 100)
    assert sum(r["weight"] for r in p["rows"]) == pytest.approx(100.0)
    assert p["vs_bench"] == pytest.approx(p["day_pct"] + 2.9)
    assert p["unreal"] == pytest.approx((203.5 - 180) * 1e4)


def test_pending_rows_excluded_from_totals():
    rows = ROWS[:1] + [dict(code="6488", name="環球晶", shares=1000, price=None, prev=None)]
    p = hub.compute_portfolio_pulse(rows)
    assert p["count"] == 1 and len(p["pending"]) == 1 and p["day_pnl"] == pytest.approx(-300_000)
    assert p["vs_bench"] is None


def test_summary_is_descriptive_not_advice():
    p = hub.compute_portfolio_pulse(ROWS, bench_pct=-2.9)
    text = "".join(hub.portfolio_summary_text(p))
    assert "減少 328,500 元" in text and "台積電" in text and "占持股市值" in text and "優於大盤" in text
    for banned in ("買進", "賣出", "加碼", "減碼", "停損", "先別急", "建議"):
        assert banned not in text


def test_summary_flags_mixed_dates_and_pending():
    rows = [dict(ROWS[0]), dict(ROWS[1], day="2026-12-15"), dict(code="6488", name="環球晶", shares=1, price=None, prev=None)]
    text = "".join(hub.portfolio_summary_text(hub.compute_portfolio_pulse(rows)))
    assert "日期不同" in text and "★待核對" in text


def test_empty_pulse():
    p = hub.compute_portfolio_pulse([])
    assert p["count"] == 0 and p["down_ratio"] is None
    assert "★待核對" in hub.portfolio_summary_text(p)[0]


def test_names_escaped_in_render(monkeypatch):
    shown = []
    monkeypatch.setattr(hub.st, "markdown", lambda h, **k: shown.append(h))
    rows = [dict(ROWS[0], name='<img src=x onerror=1>')]
    hub._render_portfolio_pulse(hub.compute_portfolio_pulse(rows), {"pct": None, "day": None})
    html = "".join(shown)
    assert "<img" not in html and "&lt;img" in html


# ── 整頁：AppTest，網路全部以假函式取代 ──

def test_page_end_to_end(monkeypatch):
    monkeypatch.setattr(hub, "_load_symbol_history_pack", hist_pack)
    monkeypatch.setattr(hub, "_fetch_benchmark", lambda: {"pct": -2.9, "day": "2026-12-16"})
    monkeypatch.setattr(hub, "_pf_fetch", lambda s: None, raising=False)
    app = AppTest.from_string(
        "import pandas as pd\nimport streamlit as st\nimport mobile_chip_hub as h\n"
        "st.session_state.setdefault('pf_table', pd.DataFrame({'代號':['2330','2314'],'股數':[1000.0,1000.0],'成本均價':[1500.0,None]}))\n"
        "h.render_portfolio_page(h._pf_fetch, {'2330.TW': '台積電'})\n", default_timeout=60)
    app.run()
    assert not app.exception
    html = "".join(m.value for m in app.markdown)
    assert "今天帳上發生了什麼" in html and "-15,000" in html and "比大盤" in html
    assert any("已下市" in w.value for w in app.warning)


def test_parse_rejects_boolean_shares_and_cost():
    got, problems = hub.parse_portfolio_rows(frame([["2330", True, None], ["0050", 1000, True]]))
    assert any("正整數" in p for p in problems)
    assert any("成本均價無效" in p for p in problems)
    assert got == [{"code": "0050", "shares": 1000, "cost": None}]


def test_quote_rejects_out_of_session_time_via_regular_trade(monkeypatch):
    monkeypatch.setattr(hub, "_load_symbol_history_pack", hist_pack)
    q = hub.portfolio_quote("2330", lambda s: live(time="13:30:01"), {}, NOW)
    assert (q["price"], q["source"]) == (1990.0, "日線 26/12/15")


def test_pulse_hhi_and_unrealized_pct():
    p = hub.compute_portfolio_pulse(ROWS, bench_pct=-2.9)
    expected_hhi = sum(r["weight"] ** 2 for r in p["rows"])
    assert p["hhi"] == pytest.approx(expected_hhi) and p["hhi"] > 2500
    assert p["cost_total"] == pytest.approx(180.0 * 10000)
    assert p["unreal_pct"] == pytest.approx((203.5 - 180.0) / 180.0 * 100.0)


def test_render_wcag_aria_hhi_and_unrealized_focus(monkeypatch):
    shown = []
    monkeypatch.setattr(hub.st, "markdown", lambda h, **k: shown.append(h))
    p = hub.compute_portfolio_pulse(ROWS, bench_pct=-2.9)
    hub._render_portfolio_pulse(p, {"pct": -2.9, "day": "2026-12-16"}, focus="全部總覽")
    html_all = "".join(shown)
    assert 'role="region"' in html_all and 'aria-live="polite"' in html_all
    assert 'role="progressbar"' in html_all and "HHI" in html_all and "高度集中" in html_all

    shown.clear()
    hub._render_portfolio_pulse(p, {"pct": -2.9, "day": "2026-12-16"}, focus="未實現賺賠")
    html_u = "".join(shown)
    assert "未實現賺賠（未計稅費與股利）" in html_u and "成本 180.00" in html_u
