"""Cross-branch tests. Synthetic inputs only. Use conftest's network guards."""

from datetime import date

import chip_research as cr
import chip_views as ui
import mobile_chip_hub as hub
import pytest
from streamlit.testing.v1 import AppTest

DAY = date(2026, 12, 11)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 14))


def snapshot(adjustment=3, total=1000):
    shares = [1] * 14 + [986 + adjustment, adjustment, total]
    return [
        {
            "資料日期": "20261211",
            "證券代號": "0050  ",
            "持股分級": str(i),
            "人數": "1",
            "股數": str(n),
            "占集保庫存數比例%": f"{n / 10:.2f}",
        }
        for i, n in enumerate(shares, 1)
    ]


def show_holders(monkeypatch, rows):
    monkeypatch.setattr(ui, "holders", lambda: rows)
    app = AppTest.from_string('import chip_views as ui\nui.holder_panel("0050")')
    app.run(timeout=30)
    assert not app.exception
    return app


@pytest.mark.parametrize("adjustment", [0, 3])
def test_raw_tdcc_deduct_once_and_display_only_bands(monkeypatch, adjustment):
    rows = snapshot(adjustment)
    app = show_holders(monkeypatch, rows)
    assert not app.warning
    assert len(app.get("plotly_chart")) == 1
    assert list(app.dataframe[0].value["持股分級"]) == list(range(1, 16))
    assert rows[15]["股數"] == str(adjustment)
    assert "第 16 級" in " ".join(c.value for c in app.caption)


@pytest.mark.parametrize(
    "issue,reason",
    [
        ("addition", "股數未對平"),
        ("negative", "調整"),
        ("bad_pct", "占比"),
        ("total_pct", "占比"),
        ("mixed", "跨期"),
    ],
)
def test_tdcc_publish_gate_is_specific_and_strict(monkeypatch, issue, reason):
    rows = snapshot()
    if issue == "addition":  # Only the legacy signed addition would reconcile.
        rows[14].update({"股數": "983", "占集保庫存數比例%": "98.3"})
    if issue == "negative":
        rows[15].update({"股數": "-3", "占集保庫存數比例%": "-0.30"})
    if issue == "bad_pct":
        rows[15]["占集保庫存數比例%"] = "0.4"
    if issue == "total_pct":
        rows[16]["占集保庫存數比例%"] = "15"
    if issue == "mixed":
        rows[2]["資料日期"] = "20261204"
    app = show_holders(monkeypatch, rows)
    assert any("待核對" in w.value and reason in w.value for w in app.warning)
    assert not app.dataframe and not app.metric and not app.get("plotly_chart")


def test_no_untrusted_error_details(monkeypatch):
    def unavailable():
        raise ValueError("REMOTE_PRIVATE_DETAILS")

    monkeypatch.setattr(ui, "holders", unavailable)
    app = AppTest.from_string('import chip_views as ui\nui.holder_panel("0050")').run()
    assert not app.exception and app.warning
    assert "REMOTE_PRIVATE_DETAILS" not in app.warning[0].value


def test_duplicate_quarantine_reaches_both_rank_and_missing_day(monkeypatch):
    def daily(day, kind):
        rows = [
            ["2330", "甲", "100", "-20", "5", "85"],
            ["0050", "乙", "7", "0", "0", "7"],
        ]
        if day in (DAY, date(2026, 12, 9)):
            rows.append(["2330"])
        return cr.parse_twse(
            {
                "stat": "OK",
                "date": day.strftime("%Y%m%d"),
                "data": rows,
                "fields": ["證券代號", "證券名稱", *cr.FIELDS],
            },
            day,
            kind,
        )

    monkeypatch.setattr(ui, "latest", lambda today, kind: (today, daily(today, kind)))
    monkeypatch.setattr(ui, "report", daily)
    assert [r["代號"] for r in cr.ranked(daily(DAY, "T86"), "三大法人")] == ["0050"]
    app = AppTest.from_string(
        'import chip_views as u\nu.public_panel("2330", ["2330", "0050"], "T86", set())'
    ).run(timeout=30)
    app.checkbox(key="c45_show5").check().run()
    assert not app.exception
    warning = " ".join(w.value for w in app.warning)
    assert "2026-12-11" in warning and "2026-12-09" in warning
    assert app.dataframe[0].value["合計股數"].isna().all()
    assert app.dataframe[1].value["外陸資"].isna().sum() == 2


def test_t86_does_not_add_foreign_dealer_again():
    report = {
        "date": "20261211",
        "stat": "OK",
        "fields": ["證券代號", "證券名稱", *cr.FIELDS, "外資自營商買賣超股數"],
        "data": [
            ["2330", "甲", 100, -20, 5, 85, 2],
            ["0050", "乙", 100, -20, 5, 87, 2],
        ],
    }
    assert list(cr.parse_twse(report, DAY)) == ["2330"]


@pytest.mark.parametrize("value", ["2330.TW.TWO", "2INVALID", "2314.TWO", "[x](abc)"])
def test_watchlist_and_switch_share_validation(value):
    code, message = hub._validate_switch_code(value, "2330")
    assert code is None and message and "[X]" not in message
    items = hub._build_initial_watchlist([value, " 0050.tw ", "0050"], {})
    assert items[0]["code"] == "0050" and items[0]["yf_ticker"] == "0050.TW"
    assert len({r["code"] for r in items}) == len(items)
    assert all(
        cr.SYMBOL.fullmatch(r["code"]) and r["code"] not in hub.RESTRICTED_CODES
        for r in items
    )


def test_research_keeps_otc_suffix_and_removes_invalid_old_entries(monkeypatch):
    seen = []
    monkeypatch.setattr(
        hub, "_load_symbol_history_pack", lambda symbol: seen.append(symbol) or {}
    )
    monkeypatch.setattr(ui, "latest", lambda *a: (None, {}))
    app = AppTest.from_string(
        'import mobile_chip_hub as h\nh.render_mobile_chip_hub_mode(lambda s: None, {}, ["2330"])'
    )
    app.session_state["c45_open"] = True
    app.session_state["c45_page"] = "均線扣抵"
    app.session_state["mc_selected_code"] = "2314"
    app.session_state["mc_watchlist"] = [
        {"code": "2314", "yf_ticker": "2314.TW"},
        {"code": "2330", "yf_ticker": "2314.TW"},
    ]
    app.run(timeout=30)
    assert not app.exception and app.session_state["mc_selected_code"] == "2330"
    assert not any(
        r["yf_ticker"] == "2314.TW" for r in app.session_state["mc_watchlist"]
    )
    app.text_input(key="mc_quick_code_input").set_value(" 6123.two ")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    assert seen[-1] == "6123.TWO" and "2314.TW" not in seen
    assert app.session_state["mc_watchlist"][0]["yf_ticker"] == "6123.TWO"
