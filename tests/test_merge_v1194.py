"""v11.9.4 合併後檢查：Antigravity 行動版四處修正（由 Claude 依其報告重做）。合成資料、離線。"""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

import mobile_chip_hub as hub

SRC = (Path(__file__).resolve().parents[1] / "mobile_chip_hub.py").read_text(encoding="utf8")


@pytest.fixture
def shown(monkeypatch):
    out = []
    monkeypatch.setattr(hub, "st", SimpleNamespace(markdown=lambda html, **kw: out.append(html)))
    monkeypatch.setattr(hub, "_is_dark_theme", lambda: False)
    return out


@pytest.mark.parametrize("bids,asks", [
    ([(100.0, 0)], []),
    ([(100.0, 0), (99.5, 0)], [(100.5, 0)]),
    ([], [(100.5, 0)]),
])
def test_zero_volume_book_is_not_called_sell_pressure(shown, bids, asks):
    hub._render_orderbook_depth(bids, asks)
    html = shown[-1]
    assert "量能待核對" in html
    assert "賣壓偏重" not in html and "買盤強勢" not in html
    assert "width:50.0%" in html


@pytest.mark.parametrize("bids,asks,want", [
    ([(100.0, 90)], [(100.5, 10)], "買盤強勢 90.0%"),
    ([(100.0, 10)], [(100.5, 90)], "賣壓偏重 90.0%"),
    ([(100.0, 50)], [(100.5, 50)], "買 50.0% / 賣 50.0%"),
    ([(100.0, 7)], [], "買盤強勢 100.0%"),       # 單邊有量照常判斷
])
def test_book_with_volume_unchanged(shown, bids, asks, want):
    hub._render_orderbook_depth(bids, asks)
    assert want in shown[-1] and "量能待核對" not in shown[-1]


def test_every_history_call_passes_market_pin():
    calls = [n for n in ast.walk(ast.parse(SRC))
             if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_checked_history"]
    assert len(calls) >= 3 and all(len(c.args) == 2 for c in calls)


@pytest.mark.parametrize("pinned,resolved,ok", [
    (False, "6488.TWO", True),    # 未鎖定：.TW → .TWO 備援保留
    (True, "6488.TWO", False),    # 鎖定：不得換市場
    (False, "6488.TW", True),
])
def test_unpinned_fallback(monkeypatch, pinned, resolved, ok):
    monkeypatch.setattr(hub, "_load_symbol_history_pack",
                        lambda s: {"resolved_ticker": resolved, "defense_price": 330.0})
    got = hub._checked_history("6488.TW", pinned)
    assert (got.get("defense_price") == 330.0) is ok


def test_switch_guards_name_and_refresh():
    assert "stock_names.get(yf_tk, new_c) if explicit" in SRC
    block = SRC[SRC.index("needs_pull = ("):SRC.index("if switch_err:")]
    assert "if needs_pull:\n                    st.session_state[\"mc_last_tick_pull_ts\"] = 0.0" in block


def test_watchlist_name_wraps():
    line = next(l for l in SRC.splitlines() if ".v11-wl-name {{" in l)
    assert "overflow-wrap: anywhere" in line
