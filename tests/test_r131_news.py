"""R13.1：進站提醒、各功能指引、最新更新。離線。"""
import ast
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import muse, news

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf8")
NAV = next(ast.literal_eval(n.value) for n in ast.parse(APP).body
           if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "_NAV_GROUPS")
MODES = {m for items in NAV.values() for _, m in items}


@pytest.mark.parametrize("stored,already,want", [
    (None, False, None), ({}, True, None),                                   # 瀏覽器未回報、這次已提醒過
    ({"guide_done": False}, False, "first"), ({"guide_done": False, "seen_news": news.NEWS_ID}, False, "first"),
    ({"guide_done": True}, False, "news"), ({"guide_done": True, "seen_news": "R1"}, False, "news"),
    ({"guide_done": True, "seen_news": news.NEWS_ID}, False, None),
])
def test_when_to_remind(stored, already, want):
    assert news.should_open(stored, already=already) == want


def test_updates_are_complete_and_point_to_real_pages():
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf8")
    for u in news.UPDATES:
        assert all(u[k].strip() for k in ("ver", "date", "title", "new", "pro")) and u["kind"] in ("新功能", "改版", "修正")
        assert u["mode"] is None or u["mode"] in MODES
        assert re.search(rf"{re.escape(u['ver'])}\b", log), u["ver"]
    assert news.NEWS_ID == news.UPDATES[0]["ver"]
    for _, _, steps in muse.TOURS.values():
        assert all(s[0] in MODES for s in steps)


def test_no_advice_language():
    text = news.log_markdown() + " ".join(a + b for a, b in news.EVERYWHERE)
    text += " ".join(s[2] + s[3] for s in muse.TOURS["news"][2])
    for banned in ("必漲", "穩賺", "明牌", "建議買進", "建議賣出", "放空", "融券賣出"):
        assert banned not in text


def test_tour_targets_exist_in_source():
    src = "".join((ROOT / "desk_ui" / f).read_text(encoding="utf8") for f in ("us_market.py", "daily_levels.py"))
    for _, sel, *_ in muse.TOURS["news"][2]:
        m = re.search(r'aria-label="([^"]+)"', sel or "")
        assert not m or f'aria-label="{m[1]}"' in src


def _open(kind):
    at = AppTest.from_string(
        "import streamlit as st\nfrom desk_ui import news\n"
        f"G = {NAV!r}\n"
        "st.session_state.setdefault('main_mode', 'mobile_chip_live')\n"
        f"st.session_state.setdefault('mqd_welcome', {kind!r})\n"
        "k = st.session_state['mqd_welcome']\n"
        "if k:\n    news.open_dialog(k, G)\n", default_timeout=20).run()
    assert not at.exception
    return at


@pytest.mark.parametrize("kind", ["first", "news", "menu"])
def test_dialog_has_all_three_parts(kind):
    at = _open(kind)
    keys = {b.key for b in at.button}
    assert {f"mqd_path_{k}" for k in ("new", "mid", "pro", "news", "skip")} <= keys and "news_tour" in keys
    at.run()                                      # 其他元件造成的重繪不可以把視窗關掉，也不算看過
    assert "news_tour" in {b.key for b in at.button} and "_mqd_news_save" not in at.session_state
    at.button(key="mqd_path_skip").click().run()
    assert not at.button and at.session_state["_mqd_news_save"] is True and at.session_state["mqd_guide_done"] is True


def test_every_page_is_in_the_feature_guide():
    for grp, items in NAV.items():
        at = _open("menu")
        at.session_state["news_group"] = grp
        at.run()
        assert not at.exception and {f"news_go_{m}" for _, m in items} <= {b.key for b in at.button}


def test_go_button_changes_page_and_tour_starts():
    at = _open("menu")
    at.button(key="news_go_live_watch").click().run()
    assert at.session_state["main_mode"] == "live_watch" and at.session_state["mqd_welcome"] is None
    at = _open("news")
    at.button(key="news_tour").click().run()
    assert at.session_state["mqd_tour"] == {"path": "news", "i": 0}


def test_wiring():
    assert 'pop("mqd_welcome"' not in APP and (ROOT / "desk_ui" / "news.py").read_text(encoding="utf8").count("on_dismiss=close") == 3
    assert "_news.open_dialog(_open_kind, _NAV_GROUPS)" in APP and "_news.log_markdown()" in APP and '"desk_ui.news")' in APP
    assert "mqd_seenNews" in muse.STORE_JS and "seen_news: news" in muse.STORE_JS
