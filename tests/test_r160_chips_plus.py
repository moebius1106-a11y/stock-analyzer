"""R16.0：籌碼與財報全模組進階拆解（desk_ui/chips_plus.py & desk_ui/chips_page.py）完整離線測試。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from desk_ui import chips as C, chips_job as J, chips_page as P, chips_plus as CP
from tests.test_r150_chips import TODAY, make_index, page, price, stock, text

ROOT = Path(__file__).resolve().parents[1]


def test_smart_tags_health_and_style_profile():
    st = stock(shares=25_932_364_970, fill=[["2026-07-01", 5.0, 2]] * 5)
    # Set synchronous institutional buying on last 5 bars
    st["d"]["f"][-5:] = [500.0] * 5
    st["d"]["t"][-5:] = [120.0] * 5
    st["d"]["s"][-5:] = [30.0] * 5
    px = price()
    x = C.facts(st, px, TODAY)
    x["peer_pe"] = 35.0

    tags = CP.smart_tags(st, px, x, etf=False)
    labels = [t["label"] for t in tags]
    assert any("三大法人同步買超" in lb for lb in labels)
    assert any("連續配息" in lb for lb in labels)
    assert any("高填息率" in lb for lb in labels)

    hc = CP.health_check(st, px, x, etf=False)
    assert len(hc["trends"]) == 3
    assert all(t["word"] in ("偏強", "偏弱") for t in hc["trends"])
    assert hc["quality_badge"][0] in ("優良", "普通")
    assert hc["scan_clean"] is True

    prof = CP.style_profile(st, px, x, etf=False)
    assert set(prof["scores"]) == {"波段價值", "長期存股", "短線價差"}
    assert all(0 <= v <= 100 for v in prof["scores"].values() if v is not None)
    assert prof["best"] in ("波段價值", "長期存股", "短線價差")


def test_red_flags_and_missing_data_fail_closed():
    bad_st = stock()
    # Force loss-making, high non-operating share, high debt, and falling price + rising margin
    for r in bad_st["fin"]:
        r[5] = 350.0   # nonop / pretax (400) = 87.5%
        r[6] = -100.0
        r[7] = -1.5    # negative EPS
        r[8] = 1000.0
        r[9] = 4000.0  # debt / (debt+equity) = 80%
    bad_st["d"]["mg"][-21] = 10000.0
    bad_st["d"]["mg"][-1] = 13000.0  # +30% margin
    px = price()
    px["close"][-1] = px["close"][-21] * 0.85  # -15% price
    x = C.facts(bad_st, px, TODAY)
    hc = CP.health_check(bad_st, px, x, etf=False)
    assert hc["scan_clean"] is False
    assert len(hc["red_flags"]) >= 3
    assert hc["quality_badge"] == ("留意", "dn")

    # Empty bare stock must never crash or produce NaN
    bare = J.new_stock("2330", "")
    xb = C.facts(bare, None, TODAY)
    hc_b = CP.health_check(bare, None, xb)
    prof_b = CP.style_profile(bare, None, xb)
    assert hc_b["val_badge"][0] == "★待核對"
    assert prof_b["best"] == "★待核對"


def test_chip_daily_report_and_tuyang_battle():
    st = stock(shares=1_000_000_000)
    st["d"]["f"][-5:] = [800.0] * 5
    st["d"]["t"][-5:] = [-300.0] * 5
    st["d"]["s"][-5:] = [20.0] * 5
    rep = CP.chip_daily_report(st, price(), window=5)
    assert rep["window"] == 5
    assert "土洋對作" in rep["regime"]["title"]
    assert rep["conc_pct"] == pytest.approx((4000 - 1500 + 100) / 50000 * 100)
    assert rep["conc5"][-1] == pytest.approx(rep["conc_pct"])
    for w in (1, 3, 10, 20, 60):
        rw = CP.chip_daily_report(st, price(), window=w)
        assert rw["window"] == w


def test_margin_tdcc_revenue_matrix_kline_vbp_and_portfolio():
    st = stock(shares=2_000_000_000)
    px = price()
    ma = CP.margin_analytics(st, px)
    assert ma["est_cost"] is not None and ma["est_maint_pct"] is not None and ma["mg_share_pct"] is not None

    tiers = CP.tdcc_15_tiers(st)
    assert len(tiers) == 15 and tiers[0]["level"] == 1 and tiers[-1]["level"] == 15
    assert tiers[-1]["diff_pct"] == 0.0

    seas = CP.revenue_seasonal(st, max_years=4)
    assert len(seas) == 4 and all(len(v) == 12 for v in seas.values())

    for mode in ("金額", "季增率", "年增率"):
        head, rows = CP.statement_matrix(st, mode=mode)
        assert head[0] == "科目" and len(rows) == 12

    for tf in ("日", "週", "月"):
        rp = CP.resample_price(px, tf=tf)
        assert rp and len(rp["days"]) > 0
    for sub in CP.SUBPANEL_OPTIONS:
        title, kind, ys, unit = CP.kline_subpanel(st, px, px["days"][-30:], sub)
        assert title and kind in ("bar", "vbar", "line") and len(ys) == 30 and unit

    vbp = CP.volume_by_price(px, n_days=60, bins=12)
    assert vbp and len(vbp["volumes"]) == 12 and vbp["va_low"] <= vbp["poc_price"] <= vbp["va_high"]

    idx = make_index()
    for i, r in enumerate(idx["rows"].values()):
        r.update(px=100.0 + i, fill=85.0, vola=24.0, div_years=8, roe=18.0, rev3=22.0, pe_rank=28)
    suite = CP.portfolio_suite(idx["rows"], list(idx["rows"])[:6], pref="波段價值")
    assert suite["count"] == 6 and 0.0 <= suite["match_pct"] <= 100.0


@pytest.mark.parametrize("theme", ["極淨白", "深色"])
def test_interactive_submodes_and_invariants(monkeypatch, theme):
    idx = make_index()
    for r in idx["rows"].values():
        r.update(px=120.0, f5=500.0, t5=100.0, fill=90.0, vola=25.0)
    st = stock(shares=1_000_000_000, fill=[["2026-07-01", 5.0, 2]] * 4)
    at = page(monkeypatch, st, idx, theme=theme).run()

    # Exercise new interactive switches across sections
    at.radio(key="chips_section").set_value("體質與屬性").run()
    at.radio(key="chips_style_dim").set_value("長期存股").run()
    assert not at.exception

    at.radio(key="chips_section").set_value("法人").run()
    at.radio(key="chips_win").set_value(20).run()
    assert not at.exception

    at.radio(key="chips_section").set_value("資券當沖").run()
    for sub in ("融資", "融券", "券資比", "借券賣出", "當沖"):
        at.radio(key="chips_margin_sub").set_value(sub).run()
        assert not at.exception

    at.radio(key="chips_section").set_value("大戶與外資").run()
    at.radio(key="chips_holder_mode").set_value("持股人數").run()
    assert not at.exception

    at.radio(key="chips_section").set_value("營收").run()
    at.radio(key="chips_rev_mode").set_value("歷年 1～12 月同月季節性比較").run()
    assert not at.exception

    at.radio(key="chips_section").set_value("獲利").run()
    at.radio(key="chips_fin_mode").set_value("損益與財務矩陣（年增率）").run()
    assert not at.exception

    at.radio(key="chips_section").set_value("K 線與事件").run()
    at.radio(key="chips_tf").set_value("週").run()
    at.selectbox(key="chips_sub2").set_value("MACD 柱狀").run()
    assert not at.exception

    at.radio(key="chips_section").set_value("清單選股").run()
    at.radio(key="chips_list").set_value("持股體檢").run()
    assert not at.exception and "風格速配程度" in text(at)

    # Wording & Quiet Precision design invariants
    combined_src = (ROOT / "desk_ui/chips_plus.py").read_text(encoding="utf8") + (ROOT / "desk_ui/chips_page.py").read_text(encoding="utf8")
    for bad in ("放空", "做空", "必漲", "穩賺", "建議買進", "籌碼K線", "下單"):
        assert bad not in combined_src
    assert not re.search(r"border-left\s*:\s*[2-9](?:\.\d+)?px\s+solid", combined_src)
    assert CP.REFRESH_REVISION == P.REFRESH_REVISION == "11120-r160"
