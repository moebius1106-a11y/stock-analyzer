"""R12.6 28 種選股法：合成資料、不連網。"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from desk_ui import policy
from desk_ui import screens28 as s

ROOT = Path(s.__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))


def _row(sym, **k):
    base = dict(symbol=sym, company_name="CO", current_price=100.0, price_change_1d=1.0, rs_rating=50, stage=1, volume=5e7,
                ma_alignment=False, minervini_score=40, week_52_high_distance=30.0, volume_surge=1.0, ipo_score=80,
                action_state="watch", ibd_industry_group="Semiconductor", ibd_group_rank=29, eps_growth_qq=None,
                se_pattern_primary="cup_with_handle")
    return {**base, **k}


def _p(pid, *conds):
    return {"id": pid, "name": pid, "filter_expression": {"group_join": "any", "groups": [], "required": {"match": "all", "conditions": list(conds)}}}


R = lambda f, lo=None, hi=None: {"field": f, "kind": "range", "min": lo, "max": hi}
PRESETS = [_p("minervini", R("minervini_score", 70), R("rs_rating", 70), {"field": "ma_alignment", "kind": "boolean", "value": True}, R("stage", 2, 2)),
           _p("canslim", R("rs_rating", 80), R("eps_growth_qq", 25)),
           _p("new_highs", R("rs_rating", 70), R("week_52_high_distance", -5)),
           _p("ipo", R("ipo_score", 50)),
           _p("se_cup_handle", {"field": "se_pattern_primary", "kind": "categorical", "mode": "include", "values": ["cup_with_handle"]})]
BOARD = {"cohorts": [{"preset": i, "origin": "live", "retired": False, "horizons": [
    {"horizon_sessions": 20, "sample_size": 98, "thin": False, "beat_benchmark_rate": .39, "median_return_pct": -14.2,
     "median_excess_return_pct": -3.8}]} for i in ("minervini", "new_highs")]}


def _pack(extra=(), n=600, **scan):
    rows = [_row(f"{1101 + i}.TW") for i in range(n)]
    rows = [r for r in rows if r["symbol"] not in {e["symbol"] for e in extra}] + list(extra)
    return s.build({"as_of_date": "2026-12-22", "rows_total": len(rows), "initial_rows": rows[:50], "preset_screens": PRESETS, **scan},
                   [{"rows": rows[50:]}], BOARD)


LEAD = _row("2330.TW", minervini_score=90, rs_rating=95, ma_alignment=True, stage=2, week_52_high_distance=3.0)


def test_conditions_and_counts():
    p = _pack([LEAD, _row("6488.TWO", rs_rating=90, week_52_high_distance=40.0)])
    by = {x["id"]: x for x in p["presets"]}
    assert by["minervini"]["count"] == 1 and p["hits"]["2330.TW"] == ["minervini", "new_highs", "se_cup_handle"]
    assert by["new_highs"]["count"] == 1                 # 離高點 40% 的不算近高點（原條件 ≥ −5 會誤收）
    assert by["canslim"]["count"] is None and "每股盈餘季增" in by["canslim"]["why"]     # 全市場缺值：無法判定，不寫 0
    assert by["ipo"]["count"] is None and "不採用" in by["ipo"]["why"]
    assert by["minervini"]["record"]["median"] == -14.2 and by["new_highs"]["record"] is None


def test_null_never_matches_and_unknown_condition_is_false():
    assert not s._condition({"rs_rating": None}, R("rs_rating", 0))
    assert not s._condition({"rs_rating": True}, R("rs_rating", 0)) and not s._condition({"x": 1}, {"field": "x", "kind": "new"})


def test_incomplete_or_malformed_scan_is_rejected():
    with pytest.raises(ValueError):
        _pack(n=100)
    with pytest.raises(ValueError):
        _pack(rows_total=2000)


def test_delisted_is_removed_and_symbols_checked():
    p = _pack([_row("2314.TW"), _row("<b>.TW")])
    assert s.find(p, "2314") is None and not any("<" in k for k in p["rows"])


def test_stock_line():
    p = _pack([LEAD])
    now = datetime(2026, 12, 23, 10, tzinfo=TPE)
    h = s.stock_html(p, "2330", now)
    assert "命中 3 種" in h and "趨勢樣板" in h and "上升階段" in h and "不改變上方主結論" in h and "落後" not in h
    assert "半導體 29／1" in h and "落後 1 個交易日" in s.stock_html(p, "2330.TW", now.replace(hour=15))
    assert s.stock_html(p, "0050", now) == "" and s.stock_html(p, "2314.TW", now) == ""


def test_behind_counts_trading_days():
    at = lambda d, h: datetime(2026, 12, d, h, tzinfo=TPE)
    assert s.behind(date(2026, 12, 22), at(23, 9)) == 0 and s.behind(date(2026, 12, 21), at(23, 9)) == 1
    assert s.behind(date(2026, 12, 21), at(23, 15)) == 2


def test_only_expected_paths(monkeypatch):
    def entry(root, path):
        m = {"data_root": root, "markets": {"TW": {"pages": {"scan": {"path": path}}, "assets": {}}}}
        monkeypatch.setattr(s, "_json", lambda p: m)
        s._entry.clear()
        return s._entry()
    assert entry("g/20261223T023653Z-55c4c00c/", "markets/tw/scan/manifest.json")[0].startswith("g/")
    for bad in (("https://x.com/", "markets/tw/a.json"), ("g/a/", "../../x.json"), ("g/a/", "markets/us/a.json")):
        with pytest.raises(ValueError):
            entry(*bad)
    s._entry.clear()


def test_failure_waits_before_retry(monkeypatch):
    calls = []
    def boom():
        calls.append(1)
        raise ValueError
    monkeypatch.setattr(s, "_entry", boom)
    s._state()["failed"] = 0.0
    assert s.load() is None and s.load() is None and len(calls) == 1
    s._state()["failed"] = 0.0


def test_info_covers_28_and_red_lines():
    assert len(s.INFO) == 28 and all(len(v) == 3 for v in s.INFO.values())
    src = Path(s.__file__).read_text(encoding="utf8")
    for bad in ("Strong Buy", "放空", "做空", "當沖", "融券"):
        assert bad not in src
    assert "Apache License 2.0" in src and "防守價" in s.NOTE


def _page():
    from desk_ui import screens28 as m
    import streamlit as st
    m.render(on_pick=lambda c: st.write("PICK " + c), my_codes=["2330", "2317", "0050"])


@pytest.mark.parametrize("view", ["選股結果", "我的清單健檢", "28 種方法與績效", "族群強弱"])
def test_page_views(view, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(s, "ready", lambda timeout=0: (_pack([LEAD]), False))
    monkeypatch.setattr(s, "_names", lambda n: (lambda x: "名稱"))
    at = AppTest.from_function(_page, default_timeout=30)
    at.session_state["s28_view"] = view
    at.run()
    assert not at.exception and len(at.dataframe) == 1
    if view == "選股結果":
        assert list(at.dataframe[0].value["代號"]) == ["2330"]
        at.button(key="s28_go_btn").click().run()
        assert any("PICK 2330.TW" in m.value for m in at.markdown)
    if view == "我的清單健檢":
        assert any("0050" in c.value for c in at.caption)


def test_page_without_data(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(s, "ready", lambda timeout=0: (None, False))
    at = AppTest.from_function(_page, default_timeout=30).run()
    assert not at.exception and any("待核對" in w.value for w in at.warning)


def test_wired_in_pages():
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert '"desk_ui.screens28"' in app and "_s28.render(" in app and "_s28.stock_html(" in app
    assert "_s28.stock_html(" in (ROOT / "mobile_chip_hub.py").read_text(encoding="utf8")
