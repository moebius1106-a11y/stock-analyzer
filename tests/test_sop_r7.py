"""R7：看盤 SOP 進度列與捲動式導覽。離線。"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from desk_ui import guide

ROOT = Path(__file__).resolve().parents[1]


def _nav_modes():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    nav = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
               and getattr(n.targets[0], "id", None) == "_NAV_GROUPS")
    return {mode for items in nav.values() for _, mode in items}


def test_every_page_belongs_to_a_step_and_every_step_links_to_a_real_page():
    modes = _nav_modes()
    assert set(guide.MODE_STEP) == modes                       # 18 個功能頁都有對應步驟與提示
    assert {s["mode"] for s in guide.STEPS} <= modes
    assert [s["title"] for s in guide.STEPS] == ["大盤溫度", "跨市判讀", "個股位置", "籌碼", "深入研究", "風控與檢討"]
    for s in guide.STEPS:
        for k in ("when", "look", "read", "pro", "where", "go"):
            assert s[k].strip(), (s["key"], k)


def test_steps_keep_red_lines_and_no_advice_language():
    text = " ".join(" ".join(str(v) for v in s.values()) for s in guide.STEPS)
    text += " ".join(h for _, h in guide.MODE_STEP.values())
    assert "不做空、不當沖、不使用融資融券槓桿" in text
    for banned in ("保證", "必漲", "穩賺", "明牌", "建議買進", "建議賣出", "放空", "融券賣出"):
        assert banned not in text
    assert "不構成投資建議" in guide.guide_html() and "★待核對" in guide.guide_html()


def test_stepper_marks_current_done_and_next():
    html = guide.stepper_html("mobile_chip_live")
    assert html.count('aria-current="step"') == 1
    assert html.count('class="sp-done"') == 2 and html.count('class="sp-todo"') == 3
    assert "第 3 步 · 個股位置" in html and "下一步：籌碼" in html
    veteran = guide.stepper_html("mobile_chip_live", novice=False)
    assert "sp-tip" not in veteran.split("</style>")[1] and 'aria-current="step"' in veteran
    last = guide.stepper_html("sim_monitor")
    assert "第 6 步" in last and "下一步" not in last.split("</style>")[1]
    assert 'aria-current' not in guide.stepper_html("unknown_mode")


def test_guide_scroll_motion_is_progressive_and_optional():
    html = guide.guide_html()
    assert "@supports (animation-timeline: view())" in html
    motion = html.split("@supports (animation-timeline: view())", 1)[1]
    assert "@media (prefers-reduced-motion:no-preference)" in motion.split("}")[0] + motion
    assert "animation-timeline:view()" not in html.split("@supports", 1)[0]   # 不支援時直接顯示完成狀態
    assert html.count('class="st"') == 6 and html.count("<svg") == 6
    assert "<script" not in html


def test_guide_dark_and_light_are_both_readable_tokens():
    light, dark = guide.guide_html(False), guide.guide_html(True)
    assert "#10233D" in light and "#EEF6FF" in dark and light != dark


def test_app_wires_stepper_and_lazy_guide():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    assert "_guide.stepper_html(st.session_state.main_mode" in src
    assert 'key="sop_guide_panel"' in src and "if _sop_panel.open:" in src
    assert 'st.toggle("顯示新手提示' in src and 'key="sop_novice"' in src
    assert src.index("_guide.stepper_html") < src.index('_primary_workspace = st.container(key="desk_workspace")')


def test_texts_are_escaped():
    html = guide.stepper_html("live_watch")
    assert not re.search(r"<(?!/?(style|nav|ol|li|i|span|div|b|em)\b)", html)
