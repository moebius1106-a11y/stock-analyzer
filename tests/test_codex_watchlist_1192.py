"""v11.9.1 next round. Offline Streamlit checks. Do not hit live data."""
from datetime import date

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import chip_research as cr
import chip_views as ui
import mobile_chip_hub as hub


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))


def history():
    return pd.DataFrame([
        dict(date=f"26/12/{day:02d}", open=100.0, close=101.0, low=99.0,
             high=102.0, volume_lots=10.0) for day in (7, 8, 9, 10, 11)
    ])


@pytest.mark.parametrize("resolved", ["2317.TW", "2314.TW", "2330.TW.TWO"])
def test_a1_wrong_history_stops_chart_and_manual_calc(monkeypatch, resolved):
    monkeypatch.setattr(ui, "_qa_payload", {"resolved_ticker": resolved, "df": history()},
                        raising=False)
    app = AppTest.from_string(
        'import chip_views as u\nu.chart_panel("2330", u._qa_payload)'
    ).run(timeout=30)
    assert not app.exception
    assert not app.get("plotly_chart") and not app.dataframe
    assert not any(w.key == "c45_calc" for w in app.checkbox)
    assert any("待核對" in w.value for w in [*app.warning, *app.info, *app.error])


@pytest.mark.parametrize("resolved", ["2330.TW", "2330.TWO", None])
def test_a1_matching_or_legacy_history_control(monkeypatch, resolved):
    data = {"df": history()}
    if resolved:
        data["resolved_ticker"] = resolved
    monkeypatch.setattr(ui, "_qa_payload", data, raising=False)
    app = AppTest.from_string(
        'import chip_views as u\nu.chart_panel("2330", u._qa_payload)'
    ).run(timeout=30)
    assert not app.exception
    assert len(app.get("plotly_chart")) == 1
    assert list(app.dataframe[0].value["週期"]) == [5]
    assert app.checkbox(key="c45_calc") is not None


def cockpit(monkeypatch, prior, selected):
    seen = []
    def fake_history(symbol):
        seen.append(symbol)
        return {"resolved_ticker": symbol, "df": history()}

    monkeypatch.setattr(hub, "_load_symbol_history_pack", fake_history)
    monkeypatch.setattr(ui, "latest", lambda *args: (None, {}))
    app = AppTest.from_string(
        'import mobile_chip_hub as h\nh.render_mobile_chip_hub_mode(lambda s: None, {}, ["2330"])',
        default_timeout=60,
    )
    app.session_state["v11_live_auto"] = False
    app.session_state["c45_open"] = True
    app.session_state["c45_page"] = "均線扣抵"
    app.session_state["mc_selected_code"] = selected
    app.session_state["mc_watchlist"] = prior
    app.run()
    assert not app.exception
    return app, seen


def test_a2_explicit_exchange_corrects_existing_unmapped_symbol(monkeypatch):
    app, seen = cockpit(monkeypatch, [{"code": "6123", "yf_ticker": "6123.TW"}], "6123")
    assert seen[-1] == "6123.TW"
    app.text_input(key="mc_quick_code_input").set_value(" 6123.two ")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    matching = [x for x in app.session_state["mc_watchlist"] if x["code"] == "6123"]
    assert len(matching) == 1
    assert matching[0]["yf_ticker"] == "6123.TWO" and seen[-1] == "6123.TWO"
    assert app.session_state["mc_selected_code"] == "6123"


def test_a3_old_watchlist_deduplicated_before_render(monkeypatch):
    first = {"code": "2330", "yf_ticker": "2330.TW"}
    second = {"code": "0050", "yf_ticker": "0050.TW"}
    prior = [first, second, first.copy(), {"code": "2314", "yf_ticker": "2314.TW"}]
    app, seen = cockpit(monkeypatch, prior, "0050")
    assert [x["code"] for x in app.session_state["mc_watchlist"]] == ["2330", "0050"]
    assert app.session_state["mc_selected_code"] == "0050"
    assert seen and set(seen) == {"0050.TW"}
