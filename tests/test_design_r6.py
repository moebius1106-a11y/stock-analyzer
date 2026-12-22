"""R6：戰報判讀主視覺、深色主題元件對比、去除單側色條與表情符號圖示、瀏覽器原生細節。離線。"""
from __future__ import annotations

import itertools
import re
from pathlib import Path

from desk_ui import motion as lm

ROOT = Path(__file__).resolve().parents[1]


def _v(state=None, **kw):
    args = {"light_tag": "🟡 黃燈警戒", "cash_band": "30%～35%", "vix": 20.69, "open_prob": 95, "close_prob": 41,
                "target": "週一", "momentum": "跨市動能 +5.19% · 非大盤漲跌", "ready": True}
    args.update(kw)
    return lm.verdict_html({} if state is None else state, **args)


def test_verdict_shows_status_gauge_and_two_meters():
    html = _v()
    assert "黃燈警戒" in html and "🟡" not in html                 # 表情符號改為繪製的圓點
    assert "參考現金 <b>30%～35%</b>" in html
    assert html.count('role="meter"') == 2
    assert 'aria-valuenow="95"' in html and "週一開盤收紅 95%，偏多" in html
    assert 'aria-valuenow="41"' in html and "終場收紅 41%，偏空" in html
    assert "transform:scaleX(0.950)" in html and "transform:scaleX(0.410)" in html
    assert 'title="50%"' in html                                     # 五五波基準刻度
    assert "VIX 20.69" in html and "--lm-to:" in html


def test_verdict_tone_follows_light():
    assert "rgba(200,35,63,.32)" in _v(light_tag="🔴 紅燈高防禦")
    assert "rgba(29,138,78,.32)" in _v(light_tag="🟢 綠燈穩健")
    assert "rgba(184,107,0,.32)" in _v()
    assert lm.light_tone("跨市資料不足") == "muted"


def test_verdict_without_model_does_not_estimate():
    html = _v(ready=False, light_tag="跨市資料不足", cash_band="暫停", vix=None)
    assert 'role="meter"' not in html and "暫停估算" in html and "★待核對" in html


def test_verdict_meters_animate_only_on_change():
    s = {}
    a = _v(s)
    assert a == _v(s)
    b = _v(s, open_prob=60)
    opened, closed = b.split("終場收紅", 1)
    assert "lm-meter-b" in opened and "lm-dn-b" in opened          # 95 → 60：量尺重播、數字下滾
    assert "lm-meter-a" in closed and "lm-d " not in closed        # 終場機率沒變：不重播
    head, motion_block = b.split("@media (prefers-reduced-motion:no-preference){", 1)
    assert "@keyframes lm-meter" not in head and "@keyframes lm-meter-a" in motion_block


def test_verdict_has_mobile_layouts_and_escapes():
    html = _v(cash_band="<b>x</b>", momentum="<i>m</i>")
    assert "@media (max-width:720px)" in html and "@media (max-width:480px)" in html
    assert "<b>x</b>" not in html and "&lt;i&gt;m&lt;/i&gt;" in html


def test_report_uses_verdict_instead_of_separate_cards():
    src = (ROOT / "daily_warroom_report.py").read_text(encoding="utf8")
    assert "live_motion.verdict_html(" in src and "{verdict}" in src
    assert "vix_gauge_html(" not in src
    assert "跨市風險模型 · 非加權方向" not in src
    for icon in ("⚡ 一鍵全", "📋 LINE", "✅ 符合", "⚠️ 略逾"):
        assert icon not in src


def test_dark_surface_fixes_unreadable_widgets():
    dark, light = lm.surface_css(True), lm.surface_css(False)
    for sel in ("stBaseButton-secondary", "stTextInputRootElement", "stCheckbox", "stCode",
                'html body .block-container [class*="st-key-v113_sub_"] button[aria-checked=true]'):
        assert sel in dark and sel not in light
    assert "#0F1A2C" in dark and "color:#E2E8F0" in dark          # 「刷新」不再白底白字
    for css in (dark, light):
        assert "::selection" in css and "scrollbar-color" in css and ":focus-visible" in css


def test_app_injects_surface_css():
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert '_motion.surface_css("深空曜石" in curr_ui_theme)' in app


def test_no_one_sided_accent_bars_left():
    """圓角卡片加單側粗色條已全數改為整圈淡色邊框。"""
    for name in ("app.py", "mobile_chip_hub.py", "daily_warroom_report.py", "market_live.py"):
        src = (ROOT / name).read_text(encoding="utf8")
        assert not re.search(r"border-left:\s*[2-9]px solid", src), name


def test_body_text_not_below_12_8px_in_touched_notes():
    hub = (ROOT / "mobile_chip_hub.py").read_text(encoding="utf8")
    for cls in (".v11-3d-desc", ".v11-ew-note", ".v11-rule-item", ".v11-ext-alert"):
        block = hub.split(cls + " {{", 1)[1].split("}}", 1)[0]
        size = float(re.search(r"font-size:\s*([\d.]+)rem", block).group(1))
        assert size >= 0.8, (cls, size)


def test_tile_stagger_within_guideline():
    import market_live
    rows = [{"code": str(1000 + i), "name": "x", "chg_pct": 0.1 * i, "close": 10.0, "src": "成交", "live": True}
            for i in range(30)]
    html = market_live.breadth_html(rows, {"usable": True, "pct": 0.1}, state={})
    delays = [int(x) for x in re.findall(r"animation-delay:(\d+)ms", html)]
    gaps = {b - a for a, b in itertools.pairwise(delays) if b != a}
    assert gaps == {36} and max(delays) == 432                     # 30～80ms 間隔、總長受限
