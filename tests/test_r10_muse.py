"""R10：Muse 視覺、三路徑導覽、我的清單。離線、不寫檔。"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from desk_ui import muse, mylist, policy

ROOT = Path(__file__).resolve().parents[1]


def _nav_modes():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    nav = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
               and getattr(n.targets[0], "id", None) == "_NAV_GROUPS")
    return {mode for items in nav.values() for _, mode in items}


def test_every_page_has_three_part_hint_and_tour_targets_real_pages():
    modes = _nav_modes()
    assert set(muse.HINTS3) == modes
    for mode in modes:
        html = muse.hint_html(mode)
        assert "👀" in html and "👉" in html and "⚡" in html
    assert [len(p[2]) for p in muse.PATHS.values()] == [6, 4, 3]
    for _, _, steps in muse.PATHS.values():
        assert all(step[0] in modes for step in steps)


def test_glossary_has_twelve_terms_and_keeps_red_lines():
    assert len(muse.GLOSSARY) == 12
    rod = dict(muse.GLOSSARY)["ROD"]
    assert "不做空" in rod and "不當沖" in rod and "零槓桿" in rod


def test_muse_theme_is_opt_in_and_counts_as_dark():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    assert '"深空曜石・Muse 玻璃流光"' in src
    assert 'sanitized["ui_theme"] = "極淨白・科技終端 (亮白高質感・推薦)"' in src  # 預設仍亮白
    assert "深空曜石" in muse.THEME and muse.is_muse(muse.THEME) and not muse.is_muse("深空曜石 (機構深色)")


def test_muse_css_red_up_green_down_and_reduced_motion():
    css = muse.muse_css()
    assert "--mq-red:#ff3b4e" in css and "--mq-grn:#16c784" in css
    assert "prefers-reduced-motion" in css and "transition:all" not in css.replace(" ", "")


def test_particles_default_low_and_four_levels():
    assert muse.FX_LEVELS == ["關閉", "低", "中", "高"]
    js = muse.PARTICLES_JS
    assert "[0, 80, 190, 320]" in js and ": 1;" in js and "mqd_fx" in js and "document.hidden" in js


def test_clean_codes_and_import_validation():
    assert mylist.clean_codes([" 2330 ", "2330.TW", "6223.two", "abc", "00631L", "", None]) == ["2330", "6223", "00631L"]
    assert mylist.clean_codes([str(1000 + i) for i in range(500)]).__len__() == mylist.MAX_CODES
    data = mylist.export_json(["2330", "2317"])
    assert json.loads(data) == {"app": "stock-analyzer", "version": 1, "watch": ["2330", "2317"]}
    assert mylist.parse_import(data.encode()) == ["2330", "2317"]
    assert mylist.parse_import('["2454"]') == ["2454"]
    for bad in (b"not json", b'{"watch": "2330"}', b'{"watch": ["<script>"]}', b"x" * (mylist.MAX_IMPORT_BYTES + 1)):
        with pytest.raises(ValueError):
            mylist.parse_import(bad)


def test_default_list_is_the_101():
    assert mylist.default_codes() == [s[0] for s in policy.WATCHLIST_78] and len(mylist.default_codes()) == 101


def test_warroom_follows_my_list_order_and_adds_outside_codes():
    import daily_warroom_report as W
    specs = W.build_watchlist_specs([], base_codes=["2454", "2330", "9999", "2314"])
    assert [s[0] for s in specs] == ["2454", "2330", "9999", "2314"]   # 清單外代號依清單順序附在後面
    assert specs[2][3] == W.MY_GROUP and specs[3][3] == W.DELISTED_GROUP
    assert len(W.build_watchlist_specs([])) == 101


def test_merged_job_keeps_only_my_list_rows():
    import daily_warroom_report as W

    class Done:
        def __init__(self, v):
            self.v = v

        def done(self):
            return True

        def exception(self):
            return None

        def result(self):
            return self.v

    base = Done({"watchlist_67": [{"code": c} for c in ("2330", "2317", "2454")], "lead_bias_pct": 0.0})
    job = W._MergedJob(base, None, (), keep=["2454", "2330"])
    assert [r["code"] for r in job.result()["watchlist_67"]] == ["2454", "2330"]
    assert len(W._MergedJob(base, None, ()).result()["watchlist_67"]) == 3


def test_new_modules_join_release_alignment():
    from desk_ui import muse as m, mylist as ml, policy as pol
    assert m.REFRESH_REVISION == ml.REFRESH_REVISION == pol.REFRESH_REVISION == "11120-r125b"


# ---------------------------------------------------------------- R10 一鍵戰報規格（claude_v11_12_0_r9_1.md）
def _row(**kw):
    base = dict(code="2330", name="台積電", ok=True, restricted=False, close=1000.0, ma20=980.0, atr=20.0,
                low20=950.0, vk_low=None, up_prob=60, chg_pct=0.5, type="股票", tag="t")
    base.update(kw)
    return base


def test_disclaimer_opens_and_closes_every_report():
    import daily_warroom_report as W
    assert W.DISCLAIMER_LINE.endswith("不做空、不當沖、零槓桿。")
    parts = W.split_line_memo_parts("t", "m", ["a" * 3000, "b" * 3000])
    assert all(p.startswith(W.DISCLAIMER_LINE) for p in parts)
    assert parts[-1].rstrip().endswith(W.DISCLAIMER_LINE)


def test_slot_table_uses_spec_format_and_red_up_green_down():
    import daily_warroom_report as W
    up = W._build_54_slots_5min_table(38000.0, 1.0, 66)
    dn = W._build_54_slots_5min_table(38000.0, -1.5, 33)
    assert len(up) == len(dn) == 54
    assert all(line.count("｜") == 4 for line in up)
    assert up[0].split("｜")[1] == "🔴" and dn[0].split("｜")[1] == "🟢"
    assert up[0].endswith("S1 鎖定成本線・不進場") and "10點確認" in up[12]
    assert (W.prob_light(55), W.prob_light(45), W.prob_light(50), W.prob_light(None)) == ("🔴", "🟢", "⚪", "⚪")


def test_trade_plan_defense_follows_spec_formula():
    import daily_warroom_report as W
    plan = W.trade_plan(_row(vk_low=965.0))                    # 大量 K 低點高於 20 日低 → 取較高者
    assert plan["state"] == "buy" and plan["defense"] == 965.0
    lo, hi = plan["buy"]
    assert lo <= hi < 1000 and lo >= 980                       # 買點在月線上、現價下
    t1, t2 = plan["take"]
    assert t1 - (lo + hi) / 2 >= 20 - 1e-9 and t2 > t1          # 停利至少 1 ATR
    assert W.trade_plan(_row(vk_low=1005.0))["defense"] == 950.0   # 高於現價的大量 K 不算


def test_trade_plan_states():
    import daily_warroom_report as W
    assert W.trade_plan(_row(close=940.0))["state"] == "broken"
    assert W.trade_plan(_row(close=970.0, low20=900.0))["state"] == "below"
    stretched = W.trade_plan(_row(close=1200.0, low20=1100.0))
    assert stretched["state"] == "stretched" and stretched["buy"][0] > stretched["defense"]
    assert W.trade_plan(_row(ok=False))["state"] == "pending"
    assert "★待核對" in W.trade_plan(_row(atr=None))["text"]


def test_ticks_follow_twse_rules():
    import daily_warroom_report as W
    assert W._to_tick(123.47) == 123.0 and W._to_tick(123.47, up=True) == 123.5
    assert W._to_tick(1234.0) == 1230.0 and W._to_tick(45.03, "0050") == 45.03


def test_top6_excludes_leverage_convertible_and_tight_stops():
    import daily_warroom_report as W
    rows = [_row(code=str(1000 + i), up_prob=60 + i) for i in range(10)]
    rows += [_row(code="00631L", up_prob=90), _row(code="76101", type="可轉債", up_prob=90),
             _row(code="7974", type="興櫃", up_prob=90), _row(code="9999", up_prob=95, low20=995.0)]
    picks = W.top6_candidates(rows)
    codes = [r["code"] for r, _ in picks]
    assert len(codes) == 8 and codes[0] == "1009"            # R11.2：Top 8
    assert not {"00631L", "76101", "7974", "9999"} & set(codes)


def test_calendar_hides_past_events_and_lists_taiwan_holiday():
    from datetime import datetime
    import daily_warroom_report as W
    tz = W.TAIPEI_TZ
    names = [e["event"] for e in W.upcoming_events(datetime(2026, 12, 19, 21, 0, tzinfo=tz))]
    assert any("行憲紀念日" in n for n in names) and any("PCE" in n for n in names)
    assert not any("日本央行" in n for n in names)               # 12/18 已過
    later = [e["event"] for e in W.upcoming_events(datetime(2026, 12, 26, 9, 0, tzinfo=tz))]
    assert not any("PCE" in n for n in later) and any("元旦" in n for n in later)


# ---------- R11.2：101 檔（資安防禦應變專區 23 檔） ----------
def test_watchlist_101_with_cyber_groups_and_verified_markets():
    groups = [g for g, _ in policy.GROUP_TITLES]
    assert policy.COUNT == 101 and len(set(policy.codes())) == 101 and policy.WATCHLIST_78 is policy.WATCHLIST
    assert groups[:4] == [policy.G_CY_A, policy.G_CY_B, policy.G_CY_C, policy.G_CY_D]
    by = {c: (sym, g, k) for c, sym, _, g, k in policy.WATCHLIST}
    cyber = [c for c, (_, g, _) in by.items() if g in groups[:4]]
    assert len(cyber) == 23 and by["2412"][1] == policy.G_CY_D
    for otc in ("6811", "7714", "6752", "6561", "3529", "8272", "6245", "6865", "7767", "6163"):
        assert by[otc][0].endswith(".TWO"), otc
    for twse in ("6214", "2471", "6416", "2480", "3029", "6183", "7823", "6112", "6614", "2468", "2412"):
        assert by[twse][0].endswith(".TW"), twse
    assert by["7974"][2] == "興櫃" and policy.EMERGING == {"7974"}


def test_report_index_kbar_lines_always_present():
    import daily_warroom_report as W
    assert "★待核對" in W.index_kbar_lines({"ok": False})[0]
    lines = W.index_kbar_lines({"ok": True, "kbar": {"ok": True, "summary": {
        "title": "K 棒中性", "next": "下一步：等", "lines": ["① 方向", "② 結構（日 K）：盤整", "③ 最新 K 棒：十字", "④ 圖表型態：無",
                                                           "⑤ 回測區", "⑥ SMC 聰明錢：盤整"]}}})
    assert "模組 47" in lines[0] and len(lines) == 6 and not any("① 方向" in ln or "⑤ 回測區" in ln for ln in lines)
