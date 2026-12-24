"""R13.4：深色主題不可出現白底白字；小字對比要達 4.5:1。只讀樣式檔，不連網。"""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import desk_ui
from desk_ui import guide

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "desk_ui"


def _vars(*names):
    text = "".join((UI / n).read_text(encoding="utf8") for n in names)
    return dict(re.findall(r"(--qt-[\w-]+):\s*(#[0-9A-Fa-f]{6})\b", text))


def _lum(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def ratio(a, b):
    a, b = sorted((_lum(a), _lum(b)), reverse=True)
    return (a + .05) / (b + .05)


LIGHT, DARK = _vars("tokens.css"), _vars("tokens.css", "tokens_dark.css")


def _installed(monkeypatch, theme):
    out = []
    fake = SimpleNamespace(session_state={"user_data": {"ui_theme": theme}}, html=out.append)
    monkeypatch.setattr(desk_ui, "st", fake)
    monkeypatch.setattr(desk_ui, "_component", lambda kind: lambda **k: None)
    desk_ui.install()
    return out[0]


@pytest.mark.parametrize("theme", ["深空曜石 (機構深色)", "深空曜石・Muse 玻璃流光"])
def test_dark_themes_load_dark_tokens_last(monkeypatch, theme):
    css = _installed(monkeypatch, theme)
    assert re.findall(r"--qt-surface:\s*(#\w{6})", css)[-1] == DARK["--qt-surface"] == "#151B23"


def test_light_theme_does_not_load_dark_tokens(monkeypatch):
    css = _installed(monkeypatch, "極淨白・科技終端 (亮白高質感・推薦)")
    assert re.findall(r"--qt-surface:\s*(#\w{6})", css) == ["#FFFFFF"]


def test_every_light_colour_has_a_dark_value():
    assert set(_vars("tokens_dark.css")) == set(LIGHT)


@pytest.mark.parametrize("t", [LIGHT, DARK], ids=["light", "dark"])
@pytest.mark.parametrize("ink", ["ink", "ink-2", "ink-3", "accent", "up", "dn", "warn"])
def test_text_contrast(t, ink):
    for bg in ("bg", "surface", "subtle"):
        assert ratio(t[f"--qt-{ink}"], t[f"--qt-{bg}"]) >= 4.5, (ink, bg)


def test_floating_layers_are_covered():
    css = (UI / "tokens_dark.css").read_text(encoding="utf8")
    for sel in ('[data-testid="stDialog"] [role="dialog"]', '[data-testid="stPopoverBody"]', '[data-testid="stPopoverButton"]', '[role="listbox"]',
                '[data-testid="stMetricDelta"]'):
        assert sel in css


def test_white_surface_is_only_set_through_the_token():
    """tokens.css 不可再把底色寫死，否則深色主題蓋不過去。"""
    rules = (UI / "tokens.css").read_text(encoding="utf8").split("}", 1)[1]
    assert not re.search(r"background[\w-]*:\s*#", rules)


def test_small_text_colours():
    small = r"ticker-item small\{[^}]*?color:(#\w{6})"
    assert ratio(re.search(small, (UI / "day.css").read_text(encoding="utf8"))[1], "#FFFFFF") >= 4.5
    assert ratio(re.search(small, (UI / "shell.css").read_text(encoding="utf8"))[1], "#151B23") >= 4.5
    for dark in (False, True):
        p = guide._pal(dark)
        assert ratio(p["mut"], p["card"]) >= 4.5
    assert "color:#0E1217" in guide.stepper_html("live_watch", dark=True)
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert "color:#888" not in app and "color:#FF4D4F; font-size:0.95rem" not in app


def test_checksums_cover_the_new_files():
    listed = {x.split()[-1] for x in (ROOT / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines() if x.strip()}
    assert {"desk_ui/tokens.css", "desk_ui/tokens_dark.css"} <= listed


def test_light_theme_does_not_inherit_the_dark_card_border():
    """shell.css 兩種主題都會載入，展開區塊與指標卡的框線要跟著色票走。"""
    lines = (UI / "shell.css").read_text(encoding="utf8").splitlines()
    for part in ("[data-testid=stExpander] details{", "[data-testid=stMetric]{"):
        rule = next(x for x in lines if part in x)
        assert "var(--qt-line)" in rule and "#252F3D" not in rule


def test_no_web_font_for_chinese():
    """線上中文字型會切成上百個小檔；切換主題時整批重載，實測會讓分頁當掉。"""
    css = "".join(p.read_text(encoding="utf8") for p in UI.glob("*.css"))
    imports = re.findall(r"@import url\([^)]*\)", css)
    assert len(imports) <= 1 and not re.search(r"Noto|TC|CJK", "".join(imports))
