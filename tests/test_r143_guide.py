"""R14.3：策略解說。示意圖與文字的數字必須和正式引擎一致。"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from desk_ui import clarity, classic as C, classic_guide as G, classic_page as P
from tests.test_r140_classic import _page, _text, result  # noqa: F401

APP = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf8")


def test_every_strategy_is_explained():
    assert set(G.GUIDE) == set(C.STRATEGIES) == set(G._PATHS)
    for g in G.GUIDE.values():
        assert set(g) == {"kind", "one", "idea", "read", "good", "bad", "myth"} and all(g.values()) and g["kind"] in ("順勢", "逆勢")
    terms = {t for t, *_ in clarity.PLAIN_GLOSSARY}
    assert {v["name"] for v in C.STRATEGIES.values()} <= terms


@pytest.mark.parametrize("key", C.STRATEGIES)
def test_example_follows_the_real_rules(key):
    x = G.example(key)
    f, a, b, t = x["frame"], x["a"], x["b"], x["trade"]
    s = C.signals(f, key)
    assert C.prepare(f).equals(f.astype(float)) or len(C.prepare(f)) == len(f)
    assert s["entry"].iloc[a - 1] and t["entry_px"] == pytest.approx(f.Open.iloc[a] * (1 + C.SLIP))
    assert t["pct"] > 0 and b > a and len(x["stops"]) == b - a + 1
    assert all(q >= p for p, q in zip(x["stops"], x["stops"][1:])) and x["stops"][0] < t["entry_px"]
    if key == "trailing":
        assert t["exit_px"] == pytest.approx(min(f.Open.iloc[b], x["stops"][-1]) * (1 - C.SLIP)) and x["stops"][-1] > t["entry_px"]
    else:
        assert all(f.Low.iloc[i] > x["stops"][0] for i in range(a + 1, b))
    text = "".join(q for _, q in G.steps(key))
    assert f'{t["entry_px"]:.1f}' in text and f'{t["exit_px"]:.1f}' in text and f'{t["pct"] * 100:+.1f}%' in text
    svg = re.search(r"<svg.*</svg>", G.chart(key), re.S)[0]
    ET.fromstring(svg)
    assert "nan" not in svg and "inf" not in svg


def test_record_is_live_and_honest(result):
    for k in C.STRATEGIES:
        h = G.html(k, result)
        ok = result["strategies"][k]["verdict"]["ok"]
        assert ("四個驗證條件全部通過" in h) == ok and "走對的樣子" in h and "nan" not in h
        assert "★待核對" in G.html(k, None)


def test_page_tab(monkeypatch, result):
    at = _page(monkeypatch, result).run()
    assert not at.exception and "策略解說" in [t.label for t in at.tabs]
    assert any('class="cs-wrap cs-guide"' in m.value and 'cs-rules' not in m.value for m in at.markdown)      # 不吃規則頁的欄寬，手機不切字
    for s in C.STRATEGIES.values():
        at.radio(key="classic_guide").set_value(s["name"]).run()
        assert not at.exception and any(f'{s["name"]}（' in m.value and "<svg" in m.value for m in at.markdown)
    at = _page(monkeypatch, None).run()             # 讀不到回測時，解說仍可看
    assert not at.exception and "常見誤會" in _text(at)


def test_wording_and_release_order():
    text = G.BASICS + str(G.GUIDE)
    for bad in ("放空", "融資", "融券", "當沖", "必漲", "穩賺", "保證獲利"):
        assert bad not in text
    assert "策略解說" in P.stock_html(None, {"day": "2026-12-24", "start": "2024-12-24", "rows": {k: dict(state="flat", level="x", stop=None, n=0, win=None, avg=None) for k in C.STRATEGIES}},
                                   __import__("datetime").datetime(2026, 12, 25, tzinfo=P.TAIPEI))
    assert '"desk_ui.classic_guide", "desk_ui.classic_page"' in APP
