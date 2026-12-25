"""V2.0 易讀易懂白話版（desk_ui.clarity + verdict 緩衝視覺條）單元測試。離線。"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from desk_ui import clarity, entry, verdict

ROOT = Path(__file__).resolve().parents[1]


def _nav_modes():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    nav = next(
        ast.literal_eval(n.value)
        for n in tree.body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "_NAV_GROUPS"
    )
    return {mode for items in nav.values() for _, mode in items}


def test_every_nav_mode_has_plain_guide():
    modes = _nav_modes()
    assert modes <= set(clarity.PAGE_GUIDES), f"Missing plain guide for: {modes - set(clarity.PAGE_GUIDES)}"
    for mode in modes:
        for dark in (False, True):
            html = clarity.clarity_guide_html(mode, dark=dark)
            assert "3 秒看懂這頁" in html
            assert "cl-guide" in html


def test_clarity_css_safe_motion_and_no_thick_border_left():
    css = (ROOT / "desk_ui" / "clarity.css").read_text(encoding="utf8")
    assert css.count("{") == css.count("}")
    assert "prefers-reduced-motion: no-preference" in css
    assert "transition: all" not in css.replace(" ", "")
    assert not re.search(r"border-left:\s*[2-9]px solid", css)


def test_buffer_meter_and_speedometer_fail_closed_with_star_wait():
    for dark in (False, True):
        ok_html = clarity.buffer_meter_html(1065.0, 1015.0, dark=dark)
        assert "cl-meter-fill" in ok_html and "4.7%" in ok_html
        bad_html = clarity.buffer_meter_html(100.0, 105.0, dark=dark)
        assert "★待核對" in bad_html
        none_html = clarity.buffer_meter_html(None, None, dark=dark)
        assert "★待核對" in none_html

        svg_ok = clarity.speedometer_svg(16.4, 10, 40, label="VIX", dark=dark)
        assert "16.4" in svg_ok and "cl-needle" in svg_ok
        svg_na = clarity.speedometer_svg(None, 10, 40, label="VIX", dark=dark)
        assert "★待核對" in svg_na and "cl-needle" not in svg_na


def test_glossary_cards_and_revision_alignment():
    assert clarity.REFRESH_REVISION == "11120-r155"
    for dark in (False, True):
        html = clarity.glossary_cards_html(dark=dark)
        assert "主防守價" in html and "VIX" in html and "MA20" in html and "★待核對" in html
        assert "不做空" in html and "不當沖" in html and "零槓桿" in html


def test_verdict_banner_includes_visual_buffer_meter():
    import pandas as pd
    closes = [100 * (1.003 ** i) for i in range(120)]
    df = pd.DataFrame({
        "open": closes,
        "high": [c * 1.005 for c in closes],
        "low": [c * 0.995 for c in closes],
        "close": closes,
        "volume_lots": [1200.0] * len(closes),
    })
    v = verdict.unify(entry.analyze(df))
    html = verdict.banner_html(v, "台積電", "2330")
    assert "cl-meter-fill" in html and "主防守價" in html and "以這裡為準" in html
    assert not re.search(r"border-left:\s*[2-9]px solid", html)
