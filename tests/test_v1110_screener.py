"""Offline unit and safety tests for v11.10.0 (MA60 badge, Module 46 ETF Calendar, Module 47 TWSE Screener)."""
from __future__ import annotations

from datetime import date
from pathlib import Path
import math

import market_screener_v1110 as ms

ROOT = Path(__file__).resolve().parent.parent


def test_parse_roc_date_formats():
    assert ms.parse_roc_date("115/12/20") == "2026-12-20"
    assert ms.parse_roc_date("115年01月05日") == "2026-01-05"
    assert ms.parse_roc_date("2026-12-16") == "2026-12-16"
    assert ms.parse_roc_date("20261216") == "2026-12-16"
    assert ms.parse_roc_date("待公告") is None
    assert ms.parse_roc_date("115/02/30") is None


def test_compute_ma60_badge_and_breadth():
    above = ms.compute_ma60_badge(105.0, 100.0)
    assert above["status"] == "above"
    assert above["label"] == "站上季線"
    assert above["gap_pct"] == 5.0

    below = ms.compute_ma60_badge(95.0, 100.0)
    assert below["status"] == "below"
    assert below["label"] == "跌破季線"
    assert below["gap_pct"] == -5.0

    for bad_px, bad_ma in [(None, 100), (100, 0), (True, 100), (math.nan, 100), (-1, 100)]:
        u = ms.compute_ma60_badge(bad_px, bad_ma)
        assert u["status"] == "unknown"
        assert u["gap_pct"] is None

    rows = [
        {"code": "2330", "price": 1080, "ma60": 1000},
        {"code": "2317", "price": 180, "ma60": 200},
        {"code": "2454", "price": None, "ma60": 1200},
        {"code": "2314", "price": 1500, "ma60": 1000, "restricted": True},
    ]
    stat = ms.summarize_ma60_breadth(rows)
    assert stat == {"above": 1, "below": 1, "unknown": 1, "total": 3}
    assert [r["code"] for r in ms.filter_rows_by_ma60(rows, "站上季線")] == ["2330"]
    assert [r["code"] for r in ms.filter_rows_by_ma60(rows, "跌破季線")] == ["2317"]


def test_etf_dividend_parser_and_calendar_builder():
    etf_payload = {
        "date": "20261216",
        "fields": ["證券代號", "證券簡稱", "除息交易日", "收益分配發放日", "收益分配金額"],
        "data": [
            ["0056", "元大高股息", "115/12/20", "116/01/15", "0.866"],
            ["00878", "國泰永續高股息", "115/12/10", "115/12/28", "0.55"],
            ["0050", "元大台灣50", "115/07/18", "115/08/15", "1.00"],
            ["2314", "禁查測試", "115/12/18", "116/01/10", "5.00"],
        ],
    }
    exright_payload = {
        "date": "20261216",
        "fields": ["除權息日期", "股票代號", "名稱", "現金股利"],
        "data": [
            ["115年12月16日", "00919", "群益台灣精選高息", "0.72"],
        ],
    }
    recs = ms.parse_twse_etf_div_payload(etf_payload) + ms.parse_twse_exright_payload(exright_payload)
    assert all(r["code"] != "2314" for r in recs)

    rows = ms.build_etf_dividend_rows(
        target_codes=["00929.TW", "0056", "00878", "00919", "0050", "2314"],
        div_records=recs,
        stock_names={"00929.TW": "復華台灣科技優息"},
        today=date(2026, 12, 16),
    )
    codes = [r["code"] for r in rows]
    assert "2314" not in codes
    # Upcoming / today first: 00919 (D-0), 0056 (D-4), then pending pay 00878, then past 0050, then unannounced 00929
    assert codes == ["00919", "0056", "00878", "0050", "00929"]
    by_c = {r["code"]: r for r in rows}
    assert by_c["00919"]["status"] == "🔔 今日除息"
    assert by_c["0056"]["status"] == "📅 即將除息 (D-4)"
    assert by_c["00878"]["status"] == "💰 已除息・待發放"
    assert by_c["00929"]["ex_date"] == "待公告"
    assert by_c["00929"]["cash_div_str"] == "待公告"


def test_twse_screener_parsers_streak_and_filters():
    bwibbu_payload = {
        "date": "20261216",
        "fields": ["證券代號", "證券名稱", "殖利率(%)", "本益比", "股價淨值比"],
        "data": [
            ["2330", "台積電", "2.1", "22.5", "6.2"],
            ["2317", "鴻海", "4.8", "14.2", "1.6"],
            ["2603", "長榮", "12.5", "6.8", "0.9"],
            ["2412", "中華電", "4.2", "24.0", "2.5"],
            ["2314", "台揚", "5.5", "10.0", "1.2"],
            ["9999", "虧損股", "6.0", "-", "1.1"],
        ],
    }
    dd, bmap = ms.parse_twse_bwibbu_payload(bwibbu_payload)
    assert dd == "2026-12-16"
    assert "2314" not in bmap

    t86_d1 = {
        "date": "20261216",
        "fields": ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "三大法人買賣超股數"],
        "data": [
            ["2317", "5,000,000", "1,000,000", "6,000,000"],
            ["2603", "-2,000,000", "0", "-2,000,000"],
        ],
    }
    t86_d2 = {
        "date": "20261215",
        "fields": ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "三大法人買賣超股數"],
        "data": [
            ["2317", "3,000,000", "0", "3,000,000"],
            ["2603", "4,000,000", "0", "4,000,000"],
        ],
    }
    t86_d3 = {
        "date": "20261214",
        "fields": ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "三大法人買賣超股數"],
        "data": [
            ["2317", "2,000,000", "0", "2,000,000"],
        ],
    }
    fstats = ms.compute_foreign_buy_streak([
        ms.parse_twse_t86_payload(t86_d1),
        ms.parse_twse_t86_payload(t86_d2),
        ms.parse_twse_t86_payload(t86_d3),
    ])
    assert fstats["2317"]["foreign_buy_streak"] == 3
    assert fstats["2317"]["available_days"] == 3
    assert fstats["2317"]["foreign_5d_lots"] is None
    assert fstats["2603"]["foreign_buy_streak"] == 0

    matched = ms.screen_twse_market(bmap, fstats, min_yield=4.0, max_pe=15.0)
    assert [r["code"] for r in matched] == ["2603", "2317"]
    assert "⚠️" in matched[0]["yield_alert"]
    assert matched[1]["yield_alert"] == "正常"

    matched_streak = ms.screen_twse_market(bmap, fstats, min_yield=4.0, max_pe=15.0, min_foreign_streak=3)
    assert [r["code"] for r in matched_streak] == ["2317"]


def test_v1110_module_respects_readonly_safety_redlines():
    src = (ROOT / "market_screener_v1110.py").read_text(encoding="utf-8")
    for forbidden in ("place_order", "cancel_order", "activate_ca", "shioaji"):
        assert forbidden not in src
