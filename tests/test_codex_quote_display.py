"""Offline stock card acceptance checks covering the fetch and render boundaries."""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import mobile_chip_hub as hub

TPE = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def quotes():
    ns = {"datetime": datetime, "TAIPEI_TZ": TPE, "GLOBAL_STOCK_NAMES": {}}
    functions = {"twse_quote_status", "twse_display_status", "fetch_twse_realtime",
                 "normalize_ticker", "safe_float"}
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    defs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in functions]
    assert len(defs) == len(functions)
    exec(compile(ast.Module(body=defs, type_ignores=[]), "app.py", "exec"), ns)
    return ns


def at(hms):
    return datetime.fromisoformat(f"2026-12-14T{hms}+08:00")


def quote(tick="13:29:58", day="20261214", trade=True):
    return dict(date_str=day, time=tick, is_trading=trade, status_label="🟢 盤中即時撮合")


@pytest.mark.parametrize("now,tick,day,trade,label", [
    ("08:56:00", "", "20261214", False, "尚未開盤"),
    ("09:00:00", "09:00:00", "20261214", True, "盤中即時撮合"),
    ("10:00:00", "09:59:59", "20261214", False, "參考價"),
    ("10:00:00", "10:05:00", "20261214", True, "時間待核對"),
    ("10:00:00", "09:88:00", "20261214", True, "時間待核對"),
    ("10:00:00", None, "20261214", True, "時間待核對"),
    ("10:00:00", "09:56:00", "", True, "日期待核對"),
    ("10:00:00", "09:56:00", "20261215", True, "日期待核對"),
    ("10:00:00", "09:56:00", "20261213", True, "交易日待核對"),
    ("10:00:00", "13:30:00", "20261211", True, "歷史報價（2026-12-11）"),
    ("13:30:00", "13:30:00", "20261214", True, "今日盤後結算"),
    ("20:49:27", "13:30:00", "20261214", True, "今日盤後結算"),
])
def test_quote_card_at_render_time(quotes, now, tick, day, trade, label):
    q = quote(tick, day, trade)
    before = q.copy()
    out = quotes["twse_display_status"](q, at(now))
    assert label in out
    assert ("盤中即時撮合" in out) == ("盤中即時撮合" in label)
    assert q == before


def test_cached_quote_and_explicit_utc_clock(quotes):
    q = quote()
    display = quotes["twse_display_status"]
    assert "盤中即時撮合" in display(q, at("13:29:59"))
    for clock in ("13:30:00", "20:49:27"):
        utc = at(clock).astimezone(timezone.utc)
        assert "今日盤後結算" in display(q, utc)
        assert "今日盤後結算" in quotes["twse_quote_status"](q["date_str"], q["time"], utc)


def test_other_symbol_response_is_discarded(quotes, monkeypatch):
    resp = SimpleNamespace(status_code=200, json=lambda: {
        "msgArray": [{"c": "2317", "z": "99", "n": "異檔", "d": "20261214", "t": "09:01:00"}]
    })
    monkeypatch.setitem(quotes, "requests", SimpleNamespace(get=lambda *a, **k: resp))
    assert quotes["fetch_twse_realtime"]("2330.TW") is None
    assert quotes["GLOBAL_STOCK_NAMES"] == {}


def test_mobile_rechecks_cached_badge_and_clears_failed_refresh(monkeypatch, quotes):
    def synthetic(code):
        return {**quote(), "match_price": 100, "yesterday_close": 99,
                "lots": 500, "name": "合成測試", "code": code.split(".")[0]}

    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda s: {"df": None})
    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "待核對"))
    monkeypatch.setattr(hub, "_fixture_feed", synthetic, raising=False)
    monkeypatch.setattr(hub, "_fixture_badge",
                        lambda q: quotes["twse_display_status"](q, at("20:49:27")), raising=False)
    app = AppTest.from_string(
        'import mobile_chip_hub as h\n'
        'h.render_mobile_chip_hub_mode(h._fixture_feed, {}, ["2330.TW"], h._fixture_badge)',
        default_timeout=60,
    )
    app.session_state["v11_live_auto"] = False
    app.run()
    assert not app.exception
    assert any("今日盤後結算" in s.value and "13:29:58" in s.value for s in app.markdown)
    monkeypatch.setattr(hub, "_fixture_feed", lambda code: None)
    app.session_state["mc_last_tick_pull_ts"] = 0.0
    app.run()
    assert not app.exception
    row = app.session_state["mc_watchlist"][0]
    assert row["twse_live"] is None and row["price"] is None
    assert any("行情待核對" in s.value for s in app.markdown)
