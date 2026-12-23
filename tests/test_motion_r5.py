"""R5 即時動態視覺：數字滾動、閃色、已更新小勾、風險儀表、法人雙向長條。離線、合成資料。"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from desk_ui import motion as lm

TPE = ZoneInfo("Asia/Taipei")
ROOT = Path(__file__).resolve().parents[1]


def _snap(price, time="10:15:05", pct=0.5, status="盤中", fx=32.105):
    idx = {"source": "證交所 MIS", "day": "2026-12-18", "time": time, "status": status,
           "price": price, "pct": pct, "prev": 38000.0, "usable": True, "change": 1.0,
           "stamp": datetime(2026, 12, 18, 10, 15, 5, tzinfo=TPE)}
    fxq = {"source": "Yahoo USD/TWD", "day": "2026-12-18", "time": "10:15:00", "status": "近期報價",
           "price": fx, "usable": True}
    return {"index": idx, "fx": fxq}


# ---------- 狀態與相位 ----------

def test_step_is_stable_until_value_changes():
    s = {}
    assert lm.step(s, "x", "1") == (None, "a")
    assert lm.step(s, "x", "1") == (None, "a")
    assert lm.step(s, "x", "2") == ("1", "b")
    assert lm.step(s, "x", "2") == ("1", "b")
    assert lm.step(s, "x", "3") == ("2", "a")


def test_roll_animates_only_changed_digits_and_keeps_text():
    html = lm.roll("38,437.38", "38,441.05", "b")
    plain = re.sub(r"<[^>]+>", "", html)
    assert plain == "38,441.05"
    assert html.count("lm-up-b") == 4          # 3→4, 7→1, 3→0, 8→5
    assert "lm-dn" not in html
    down = lm.roll("100.50", "99.80", "a")
    assert re.sub(r"<[^>]+>", "", down) == "99.80" and "lm-dn-a" in down


def test_roll_without_previous_value_has_no_animation():
    assert "lm-d" not in lm.roll(None, "1,234.00", "a")
    assert "lm-d" not in lm.roll("1,234.00", "1,234.00", "b")


def test_flash_direction_follows_taiwan_colours():
    s = {}
    first = lm.live_value(s, "p", "100.00")
    assert "lm-flash" not in first
    up = lm.live_value(s, "p", "101.00")
    assert "lm-flash-up-b" in up
    assert lm.live_value(s, "p", "101.00") == up    # 重跑輸出相同，不重播
    dn = lm.live_value(s, "p", "99.00")
    assert "lm-flash-dn-a" in dn


def test_values_are_escaped():
    assert "<script>" not in lm.roll("1", "<script>", "a")
    chip = lm.done_chip({}, "d", 1, "<b>x</b>")
    assert "<b>x</b>" not in chip and "&lt;b&gt;" in chip


# ---------- CSS 規則 ----------

def test_motion_css_respects_reduced_motion_and_animates_cheap_properties():
    for dark in (False, True):
        css = lm.motion_css(dark)
        motion_part = css.split("@media (prefers-reduced-motion:no-preference){", 1)
        assert len(motion_part) == 2
        before = motion_part[0]
        # 位移與縮放動畫只出現在 no-preference 區塊內；區塊外只有透明度閃色。
        assert "translateY" not in before and "scale(" not in before and "rotate(" not in before
        assert "transition:all" not in css.replace(" ", "")
        for dur in re.findall(r"animation:[^;}]*?([\d.]+)s", css):
            assert float(dur) <= 1.2
        assert "ease-in " not in css


def test_motion_css_has_both_phases_for_every_animation():
    css = lm.motion_css()
    for name in ("lm-up", "lm-dn", "lm-glow", "lm-pop", "lm-needle", "lm-grow", "lm-done"):
        assert f"@keyframes {name}-a" in css and f"@keyframes {name}-b" in css


# ---------- 頁首 ----------

def test_header_without_state_is_unchanged_behaviour():
    import market_live
    head, strip = market_live.header_html(_snap(38437.38))
    assert "lm-" not in head + strip
    assert "38,437.38" in strip and "V11.12.0 R12.5" in head


def test_header_with_state_rolls_only_on_new_data():
    import market_live
    state = {}
    h1, s1 = market_live.header_html(_snap(38437.38), state=state)
    assert "lm-d " not in s1 and "lm-ok" not in h1         # 首次載入不播放
    h2, s2 = market_live.header_html(_snap(38441.05, time="10:15:10", pct=0.52), state=state)
    assert "lm-up-b" in s2 and "lm-flash-up-b" in s2
    assert "lm-ok lm-ok-b" in h2                            # 資料時間更新的小勾
    assert re.sub(r"<[^>]+>", "", s2).count("38,441.05") == 1
    h3, s3 = market_live.header_html(_snap(38441.05, time="10:15:10", pct=0.52), state=state)
    assert (h3, s3) == (h2, s2)                             # 同筆資料重跑，畫面標記一致
    h4, s4 = market_live.header_html(_snap(38430.00, time="10:15:20", pct=0.49), state=state)
    assert "lm-dn-a" in s4 and "lm-flash-dn-a" in s4 and "lm-ok-a" in h4


def test_header_new_day_does_not_roll_clock():
    import market_live
    state = {}
    market_live.header_html(_snap(38437.38, time="13:30:00"), state=state)
    nxt = _snap(38437.38, time="09:00:05")
    nxt["index"]["day"] = "2026-12-19"
    head, _ = market_live.header_html(nxt, state=state)
    clock = head.split("12-19", 1)[1].split("·", 1)[0]
    assert "lm-d" not in clock


def test_header_keeps_pending_marker_when_index_missing():
    import market_live
    head, strip = market_live.header_html({"index": None, "fx": None}, state={})
    assert "★待核對" in head + strip


# ---------- 風險儀表 ----------

@pytest.mark.parametrize("vix,angle", [(10, -90.0), (25, 0.0), (40, 90.0), (55, 90.0), (17.5, -45.0)])
def test_gauge_needle_angle(vix, angle):
    html = lm.vix_gauge_html({}, vix, "🟢 綠燈穩健")
    assert f"--lm-to:{angle:.1f}deg" in html
    assert "--lm-from:-90.0deg" in html                      # 第一次由最左側轉入


def test_gauge_moves_from_previous_value_and_marks_missing_data():
    s = {}
    lm.vix_gauge_html(s, 18.0, "🟢 綠燈穩健")
    nxt = lm.vix_gauge_html(s, 26.0, "🔴 紅燈高防禦")
    assert "--lm-from:-42.0deg" in nxt and "lm-needle-b" in nxt
    miss = lm.vix_gauge_html({}, None, "跨市資料不足")
    assert "★待核對" in miss and "lm-needle" not in miss
    assert 'role="img"' in miss and "aria-label" in miss


def test_gauge_thresholds_match_report_light_rules():
    src = (ROOT / "daily_warroom_report.py").read_text(encoding="utf8")
    assert "vix_px >= 25.0" in src and "vix_px >= 20.0" in src
    html = lm.vix_gauge_html({}, 21.0, "🟡 黃燈警戒")
    assert ">20<" in html and ">25<" in html


# ---------- 三大法人 ----------

def test_institutional_bars_diverge_from_centre():
    rec = {"foreign_lots": 6480.117, "trust_lots": -2788.631, "dealer_lots": 881.056, "total_lots": 4572.542}
    html = lm.institutional_html({}, "i", rec, "2026/12/18")
    rows = re.findall(r'<i class="ib-b[^"]*" style="([^"]+)"', html)
    assert len(rows) == 4
    assert rows[0].startswith("left:50%") and "width:50.00%" in rows[0]   # 最大值佔半邊
    assert rows[1].startswith("right:50%") and "width:21.52%" in rows[1]
    assert "#c8233f" in rows[0] and "#037d58" in rows[1]                  # 買超紅、賣超綠
    assert "外陸資買超 6,480.117 張" in html and "投信賣超 2,788.631 張" in html
    assert 'title="+6,480.117 張"' in html and 'role="list"' in html


def test_institutional_handles_all_zero():
    rec = {"foreign_lots": 0.0, "trust_lots": 0.0, "dealer_lots": 0.0, "total_lots": 0.0}
    html = lm.institutional_html({}, "z", rec, "2026/12/18")
    assert "width:0.00%" in html and "持平" in html


# ---------- 個股報價補間 ----------

def test_desk_price_tween_respects_reduced_motion():
    js = (ROOT / "desk_ui" / "chart.js").read_text(encoding="utf8")
    assert "prefers-reduced-motion: reduce" in js and "requestAnimationFrame(tick)" in js
    assert "qb.textContent=fmt(k<1?from+(q-from)*ease(k):q)" in js     # 最後一定停在真實價格
    css = (ROOT / "desk_ui" / "chart.css").read_text(encoding="utf8")
    assert ".quote.changed.rise b::before" in css and ".quote.changed.fall b::before" in css


# ---------- 版本一致 ----------

def test_release_revision_includes_motion_module():
    import daily_warroom_report
    import market_live
    import mobile_chip_hub
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert '"desk_ui.motion", "desk_ui.guide", "desk_ui.pulse", "desk_ui.entry", "desk_ui.policy", "desk_ui.muse", "desk_ui.mylist", "desk_ui.kbar", "market_live", "mobile_chip_hub", "daily_warroom_report"' in app
    assert {m.REFRESH_REVISION for m in (lm, market_live, mobile_chip_hub, daily_warroom_report)} == {"11120-r125b"}
