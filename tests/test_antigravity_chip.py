"""Acceptance case for the manual stock switch. Uses tests/conftest.py offline."""
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
import shutil

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import chip_research as cr
import chip_views as ui
import mobile_chip_hub as hub


@pytest.mark.slow
def test_bad_symbol_does_not_mutate_active_or_watchlist(tmp_path, monkeypatch):
    src = Path(__file__).resolve().parents[1]
    dst = tmp_path / "decision"
    dst.mkdir()
    for f in src.glob("*.py"):
        shutil.copyfile(f, dst / f.name)
    monkeypatch.chdir(dst)
    app = AppTest.from_file(str(dst / "app.py"), default_timeout=120)
    app.session_state["main_mode"] = "mobile_chip_live"
    app.session_state["v11_live_auto"] = False
    app.run()
    assert not app.exception
    app.toggle(key="c45_open").set_value(True).run()
    assert not app.exception
    selected = app.session_state["mc_selected_code"]
    before = [r["code"] for r in app.session_state["mc_watchlist"]]
    for token in ["NOT_A_CODE", "2314"]:
        app.text_input(key="mc_quick_code_input").set_value(token)
        app.button(key="v11_btn_switch").click().run()
        assert not app.exception
        assert app.session_state["mc_selected_code"] == selected
        assert [r["code"] for r in app.session_state["mc_watchlist"]] == before
        assert app.warning or app.error
    app.text_input(key="mc_quick_code_input").set_value("2317")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    assert app.session_state["mc_selected_code"] == "2317"


@pytest.fixture(autouse=True)
def _pin_taipei_date_and_clear_caches(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 14))
    ui.report.clear()
    ui.latest.clear()
    ui.holders.clear()
    hub._fetch_twse_t86_latest_map.clear()


def _synthetic_bars(n: int = 25) -> pd.DataFrame:
    days = []
    cur = date(2026, 12, 11)
    while len(days) < n:
        if cur.weekday() < 5:
            days.append(cur)
        cur -= timedelta(days=1)
    days.reverse()
    return pd.DataFrame(
        {
            "date": pd.to_datetime(days),
            "open": [100.0 + i for i in range(n)],
            "high": [102.0 + i for i in range(n)],
            "low": [99.0 + i for i in range(n)],
            "close": [101.0 + i for i in range(n)],
            "volume_lots": [1000.0 for _ in range(n)],
        }
    )


def test_a1_switch_validation_both_modes_and_recovery(monkeypatch):
    """Verify A1 manual switch validation in both c45_open=False and True modes."""
    seen_realtime: list[str] = []

    def spy_rt(code: str):
        seen_realtime.append(code)
        return None

    monkeypatch.setattr(ui, "report", lambda day, kind: {})
    monkeypatch.setattr(ui, "latest", lambda today, kind: (None, {}))
    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "★待核對"))
    monkeypatch.setattr(
        hub,
        "_load_symbol_history_pack",
        lambda sym: {
            "resolved_ticker": sym,
            "df": pd.DataFrame(),
            "stale": False,
            "error": None,
        },
    )
    monkeypatch.setattr(hub, "_test_spy_rt", spy_rt, raising=False)

    app = AppTest.from_string(
        'import mobile_chip_hub as h\n'
        'h.render_mobile_chip_hub_mode(\n'
        '    fetch_twse_realtime_fn=h._test_spy_rt,\n'
        '    stock_names={"2330.TW": "台積電", "2317.TW": "鴻海", "0050.TW": "元大台灣50", "2887Z1.TW": "台新辛特"},\n'
        '    tw_favorites=["2330.TW", "2317.TW"],\n'
        ')\n',
        default_timeout=60,
    )
    app.session_state["v11_live_auto"] = False
    app.run()
    assert not app.exception
    assert app.session_state["mc_selected_code"] == "2330"
    initial_wl = [r["code"] for r in app.session_state["mc_watchlist"]]
    assert initial_wl[:2] == ["2330", "2317"]

    # 1. c45_open=False: invalid / empty / restricted tokens must not mutate state or trigger fetches
    for bad in ["", "   ", "NOT_A_CODE", "2314", "2314.TW"]:
        app.text_input(key="mc_quick_code_input").set_value(bad)
        app.button(key="v11_btn_switch").click().run()
        assert not app.exception
        assert app.session_state["mc_selected_code"] == "2330"
        assert [r["code"] for r in app.session_state["mc_watchlist"]] == initial_wl
        warnings = [w.value for w in app.warning]
        assert any("目前仍檢視 2330" in w for w in warnings), warnings
    assert "NOT_A_CODE" not in seen_realtime
    assert "2314" not in seen_realtime

    # 2. Valid symbols: leading zero, suffix, .TW / .TWO stripping, and no duplicates on repeat click
    for raw, expected in [
        ("0050", "0050"),
        ("2887Z1", "2887Z1"),
        ("2317.TW", "2317"),
        ("2317", "2317"),
        ("6488.TWO", "6488"),
    ]:
        app.text_input(key="mc_quick_code_input").set_value(raw)
        app.button(key="v11_btn_switch").click().run()
        assert not app.exception
        assert app.session_state["mc_selected_code"] == expected
        codes = [r["code"] for r in app.session_state["mc_watchlist"]]
        assert len(codes) == len(set(codes))
        assert expected in codes

    # 3. mc_pending_quick_code handoff + manual switch works without StreamlitWidgetAlreadyInstantiatedError
    app.session_state["mc_selected_code"] = "2330"
    app.session_state["mc_pending_quick_code"] = "2330"
    app.run()
    assert not app.exception
    assert app.text_input(key="mc_quick_code_input").value == "2330"

    # 4. Toggle c45_open=True, reject restricted token, recover to valid, then close c45_open=False
    app.toggle(key="c45_open").set_value(True).run()
    assert not app.exception
    wl_before = [r["code"] for r in app.session_state["mc_watchlist"]]
    app.text_input(key="mc_quick_code_input").set_value("2314")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    assert app.session_state["mc_selected_code"] == "2330"
    assert [r["code"] for r in app.session_state["mc_watchlist"]] == wl_before
    assert any("已下市" in w.value and "2330" in w.value for w in app.warning)   # R10：原隔離提示

    app.text_input(key="mc_quick_code_input").set_value("2317")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    assert app.session_state["mc_selected_code"] == "2317"

    app.toggle(key="c45_open").set_value(False).run()
    assert not app.exception
    assert app.toggle(key="v11_live_auto") is not None


def test_a2_public_panel_different_dates_and_no_fallback(monkeypatch):
    """T86 and MARGIN show independent report dates/sources/units; custom date with no data does not fall back."""
    t86_row = {
        "代號": "2330",
        "名稱": "台積電",
        "外陸資": 5_000_000,
        "投信": 1_000_000,
        "自營商": -500_000,
        "三大法人": 5_500_000,
    }
    margin_row = {
        "代號": "2330",
        "名稱": "台積電",
        "融資餘額": 20000,
        "融資增減": 300,
        "融券餘額": 1000,
        "融券增減": -50,
        "資券互抵": 120,
        "券資比%": 5.0,
    }

    def fake_report(day, kind):
        if kind == "T86" and day == date(2026, 12, 11):
            return {"2330": t86_row}
        if kind == "MARGIN" and day == date(2026, 12, 10):
            return {"2330": margin_row}
        return {}

    monkeypatch.setattr(ui, "report", fake_report)

    app = AppTest.from_string(
        'import chip_views as u\nu.render("2330", ["2330"], lambda: {}, {"2314"})\n',
        default_timeout=60,
    )
    app.run()
    assert not app.exception
    caps_t86 = " ".join(c.value for c in app.caption)
    assert "2026-12-11" in caps_t86
    assert "三大法人買賣超日報" in caps_t86
    assert "張" in caps_t86

    # Specify 2026-12-14 (no data) -> must NOT fall back to 2026-12-11
    app.checkbox(key="c45_custom_T86").set_value(True).run()
    assert not app.exception
    warns = " ".join(w.value for w in app.warning)
    assert "★待核對" in warns and "2026-12-14" in warns and "不自動回退" in warns
    assert not any("2026-12-11" in c.value for c in app.caption)

    # Switch to MARGIN page -> shows its own latest date 2026-12-10
    app.radio(key="c45_page").set_value("資券變化").run()
    assert not app.exception
    caps_m = " ".join(c.value for c in app.caption)
    assert "2026-12-10" in caps_m
    assert "融資融券餘額" in caps_m
    assert "報表交易單位" in caps_m


def test_a2_five_day_missing_day_lists_date_and_keeps_nulls(monkeypatch):
    """Missing day in 5-day T86 view lists the exact missing date and never zero-fills totals."""

    def make_row(v: int):
        return {
            "代號": "2330",
            "名稱": "台積電",
            "外陸資": v,
            "投信": 1000,
            "自營商": -1000,
            "三大法人": v,
        }

    data = {
        date(2026, 12, 11): {"2330": make_row(2000)},
        date(2026, 12, 10): {"2330": make_row(3000)},
        # 2026-12-09 intentionally missing
        date(2026, 12, 8): {"2330": make_row(1000)},
        date(2026, 12, 7): {"2330": make_row(4000)},
    }
    monkeypatch.setattr(ui, "report", lambda day, kind: data.get(day, {}) if kind == "T86" else {})

    app = AppTest.from_string(
        'import chip_views as u\nu.render("2330", ["2330"], lambda: {}, {"2314"})\n',
        default_timeout=60,
    )
    app.run()
    assert not app.exception
    app.checkbox(key="c45_show5").set_value(True).run()
    assert not app.exception
    warns = " ".join(w.value for w in app.warning)
    assert "2026-12-09" in warns
    assert "不補零" in warns
    agg_df = app.dataframe[0].value
    detail_df = app.dataframe[1].value
    assert agg_df["合計股數"].isna().all()
    row_missing = detail_df[detail_df["日期"] == "2026-12-09"]
    assert len(row_missing) == 1
    assert row_missing["外陸資"].isna().all()


def test_a2_holder_panel_value_error_stops_chart(monkeypatch):
    """ValueError from holder data layer shows ★待核對 and stops chart/table rendering."""
    monkeypatch.setattr(ui, "holders", lambda: (_ for _ in ()).throw(ValueError("tdcc broken")))

    app = AppTest.from_string(
        'import chip_views as u\nu.render("2330", ["2330"], lambda: {}, {"2314"})\n',
        default_timeout=60,
    )
    app.session_state["c45_page"] = "股權分散"
    app.run()
    assert not app.exception
    assert any("★待核對" in w.value for w in app.warning)
    assert len(app.get("plotly_chart")) == 0
    assert len(app.dataframe) == 0


def test_a2_broker_panel_unbalanced_missing_price_and_synthetic_csv(monkeypatch):
    """Verify broker_panel for unbalanced CSV, balanced CSV without price, and synthetic_2330.csv."""
    synth_path = Path(__file__).resolve().parents[1] / "review" / "chipk" / "synthetic_2330.csv"
    synth_bytes = synth_path.read_bytes()
    unbalanced_csv = (
        "日期,代號,分點,買進股數,賣出股數,成交價\n"
        "2026-12-11,2330,超長測試券商分點名稱台北旗艦營業部,5000,1000,100\n"
    ).encode("utf-8")
    no_price_csv = (
        "日期,代號,分點,買進股數,賣出股數\n"
        "2026-12-11,2330,甲,4000,0\n"
        "2026-12-11,2330,乙,0,4000\n"
    ).encode("utf-8")

    def run_broker(raw: bytes, days_val: int = 5):
        upload = BytesIO(raw)
        upload.size = len(raw)
        monkeypatch.setattr(ui.st, "file_uploader", lambda *a, **kw: upload)
        app = AppTest.from_string(
            'import chip_views as u\nu.broker_panel("2330")\n',
            default_timeout=60,
        )
        app.session_state["c45_days"] = days_val
        app.session_state["c45_top"] = 5
        app.run()
        assert not app.exception
        return app

    # 1. Unbalanced CSV -> no ratio, no distribution
    app_unbal = run_broker(unbalanced_csv, days_val=1)
    assert any("未對平" in w.value for w in app_unbal.warning)
    assert any(m.value == "待核對" for m in app_unbal.metric)
    assert not any(s.value == "分價量" for s in app_unbal.subheader)

    # 2. Balanced CSV without 成交價 -> shows guidance on how to add 6th column
    app_noprice = run_broker(no_price_csv, days_val=1)
    assert not app_noprice.warning
    assert any("成交價" in i.value and "第 6 欄" in i.value for i in app_noprice.info)
    assert not any(s.value == "分價量" for s in app_noprice.subheader)

    # 3. Shared synthetic_2330.csv: 5d/top5 = 80.000%, 20d -> insufficient days warning
    app_synth = run_broker(synth_bytes, days_val=5)
    assert not app_synth.warning
    assert any(m.value == "80.000%" for m in app_synth.metric)
    assert any(s.value == "分價量" for s in app_synth.subheader)
    dist_df = app_synth.dataframe[1].value
    assert list(dist_df["成交股數"]) == [5000, 5000, 5000]

    app_synth_20 = run_broker(synth_bytes, days_val=20)
    assert len(app_synth_20.warning) >= 1


def test_a2_chart_panel_insufficient_ma_and_ticker_isolation(monkeypatch):
    """Chart panel identifies insufficient MA periods, keeps tax reminder, and isolates cost/qty per ticker."""
    monkeypatch.setattr(ui, "_test_bars_25", _synthetic_bars, raising=False)

    app = AppTest.from_string(
        'import streamlit as st\n'
        'import chip_views as u\n'
        'code = st.session_state.get("_test_code", "2330")\n'
        'u.chart_panel(code, {"resolved_ticker": f"{code}.TW", "df": u._test_bars_25(25)})\n',
        default_timeout=60,
    )
    app.session_state["_test_code"] = "2330"
    app.session_state["c45_periods"] = [5, 20, 60, 120]
    app.run()
    assert not app.exception
    infos = " ".join(i.value for i in app.info)
    assert "樣本不足" in infos and "MA60" in infos and "MA120" in infos
    roll_df = app.dataframe[0].value
    assert list(roll_df["週期"]) == [5, 20]

    # Enable manual calc for 2330
    app.checkbox(key="c45_calc").set_value(True).run()
    app.number_input(key="c45_cost_2330").set_value(100.0).run()
    app.number_input(key="c45_qty_2330").set_value(1000).run()
    assert not app.exception
    assert any("未計稅費" in c.value for c in app.caption)

    # Switch to 2317 -> cost/qty must be isolated (reset to 0)
    app.session_state["_test_code"] = "2317"
    app.run()
    assert not app.exception
    assert app.number_input(key="c45_cost_2317").value == 0.0
    assert app.number_input(key="c45_qty_2317").value == 0
