"""R11.4 第二輪線上全站檢查的修正：只用合成資料，不連網、不寫 data/。"""
from pathlib import Path

import stock_analysis_v117 as sa

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf-8")


def _timing():
    return {
        "summary": "x",
        "entry": [
            {"name": "法人籌碼連續買超", "triggered": False, "note": "★待核對"},
            {"name": "營收年增成長", "triggered": False, "note": "★待核對"},
        ],
        "exit": [{"name": "營收年增衰退", "triggered": False, "note": "★待核對"}],
    }


def test_enrich_timing_uses_public_revenue_and_t86(monkeypatch):
    from desk_ui import reader
    import chip_research as cr

    monkeypatch.setattr(reader, "_dataset", lambda name: {"2330": {"rev": 1}})
    monkeypatch.setattr(reader, "summarize", lambda rev, a, b: {"yoy": 12.5})
    monkeypatch.setattr(sa, "_t86_last_days", lambda end, n=5: {"d": {"2330": {}}})
    monkeypatch.setattr(cr, "institution_series", lambda s, c: ([], [{"類別": "三大法人", "連續同向筆數": 4}]))
    t = sa.enrich_timing_with_public_data(_timing(), "2330")
    ent = {r["name"]: r for r in t["entry"]}
    assert ent["營收年增成長"]["triggered"] and "+12.50%" in ent["營收年增成長"]["note"]
    assert not t["exit"][0]["triggered"]
    assert ent["法人籌碼連續買超"]["triggered"] and "連續買超 4 日" in ent["法人籌碼連續買超"]["note"]
    assert "★待核對" not in ent["法人籌碼連續買超"]["note"]


def test_enrich_timing_keeps_pending_when_data_missing(monkeypatch):
    from desk_ui import reader

    def boom(name):
        raise RuntimeError("offline")

    monkeypatch.setattr(reader, "_dataset", boom)
    monkeypatch.setattr(sa, "_t86_last_days", lambda end, n=5: {})
    t = sa.enrich_timing_with_public_data(_timing(), "9999")
    assert all("★待核對" in r["note"] for r in t["entry"] + t["exit"])
    assert not any(r["triggered"] for r in t["entry"] + t["exit"])


def test_short_streak_below_three_not_triggered(monkeypatch):
    from desk_ui import reader
    import chip_research as cr

    monkeypatch.setattr(reader, "_dataset", lambda name: {})
    monkeypatch.setattr(sa, "_t86_last_days", lambda end, n=5: {"d": {"2330": {}}})
    monkeypatch.setattr(cr, "institution_series", lambda s, c: ([], [{"類別": "三大法人", "連續同向筆數": -2}]))
    t = sa.enrich_timing_with_public_data(_timing(), "2330")
    r = t["entry"][0]
    assert not r["triggered"] and "連續賣超 2 日" in r["note"]


def test_news_dedupes_same_title():
    assert "同標題" in APP and "seen.add(key)" in APP


def test_live_link_unit_before_time():
    assert "加權指數報 **{tw_txt}**（月線" in APP
    assert "點（{index['time']}）" in APP
    assert "**{tw_txt}** 點" not in APP


def test_taifex_basis_and_fallback_wiring():
    assert "def fetch_taifex_front" in APP and "getQuoteList" in APP
    assert "日線收盤參考" in APP


def test_chip_missing_codes_explain_otc():
    src = (ROOT / "chip_views.py").read_text(encoding="utf-8")
    assert "上櫃股不在證交所報表內" in src


def test_vol60_not_copied_from_vol20():
    src = (ROOT / "tradermonty_suite.py").read_text(encoding="utf-8")
    assert "if len(rets) >= 60 else None" in src
