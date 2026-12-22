"""Offline feature, parsing, and navigation coverage for module 45."""

import ast
import shutil
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import chip_research as c
import chip_views as ui

D = date(2026, 12, 11)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(c, "taipei_today", lambda: date(2026, 12, 14))
    ui.latest.clear()
    ui.report.clear()
    ui.holders.clear()


def t86():
    return dict(
        stat="OK",
        date="20261211",
        fields=["證券代號", "證券名稱", *c.FIELDS],
        data=[
            ["2330", "甲", "1,200", "-500", "-200", "500"],
            ["0050", "乙", "-100", "-50", "10", "-140"],
            ["2887Z1", "丙", "0", "0", "0", "0"],
        ],
    )


def margin():
    return dict(
        stat="OK",
        date="20261211",
        tables=[
            {},
            dict(
                fields=list(c.MARGIN_FIELDS),
                data=[
                    [
                        "2330",
                        "甲",
                        "100",
                        "0",
                        "0",
                        "10",
                        "110",
                        "0",
                        "0",
                        "5",
                        "0",
                        "0",
                        "5",
                        "6",
                        "0",
                        "",
                    ]
                ],
            ),
        ],
    )


def tdcc():
    return [
        {
            "證券代號": "2330  ",
            "\ufeff資料日期": "20261211",
            "持股分級": str(i),
            "人數": "1",
            "股數": str(v),
            "占集保庫存數比例%": str(v),
        }
        for i, v in enumerate([1] * 14 + [86, 0, 100], 1)
    ]


def bars():
    return pd.DataFrame(
        [
            dict(
                date=f"26/11/{d:02d}",
                open=100 + d,
                close=101 + d,
                low=99 + d,
                high=103 + d,
                volume_lots=1020,
            )
            for d in range(1, 23)
        ]
    )


def test_report_reordered_header_and_units():
    obj = t86()
    obj["fields"].reverse()
    for row in obj["data"]:
        row.reverse()
    r = c.parse_twse(obj, D)
    assert r["2330"]["投信"] == -500 and r["2330"]["三大法人"] == 500
    assert r["2887Z1"]["三大法人"] == 0 and "0050" in r
    assert c.ranked(r, "三大法人", "負值")[0]["代號"] == "0050"
    assert not c.ranked(r, "三大法人", "正值", ["0050"])
    assert c.ranked(r, "三大法人", scope=[]) == []


@pytest.mark.parametrize(
    "bad", ["", "--", None, "1,2", "1.5", "NaN", "inf", True, "1e2", "9999999999999"]
)
def test_missing_not_zero(bad):
    d = t86()
    d["data"][0][2] = bad
    assert "2330" not in c.parse_twse(d, D)


def test_source_mismatch_duplicate_and_future():
    d = t86()
    d["data"][0][-1] = "800"
    d["data"].append(d["data"][1])
    assert set(c.parse_twse(d, D)) == {"2887Z1"}
    with pytest.raises(ValueError):
        c.parse_twse(d, D + timedelta(days=1))
    with pytest.raises(ValueError):
        c.parse_twse(dict(d, date="20300101"), date(2030, 1, 1))
    d["fields"][1] = "代號"
    with pytest.raises(ValueError):
        c.parse_twse(d, D)


def test_margin_correct_group_and_zero():
    d = margin()
    r = c.parse_twse(d, D, "MARGIN")["2330"]
    assert (r["融資增減"], r["融券增減"], r["券資比%"]) == (100, 5, 4.545)
    d["tables"][1]["data"][0][6] = "0"
    assert c.parse_twse(d, D, "MARGIN")["2330"]["券資比%"] is None
    d["tables"][1]["fields"][6] = "前日餘額"
    with pytest.raises(ValueError):
        c.parse_twse(d, D, "MARGIN")


@pytest.mark.parametrize(
    "issue", ["duplicate", "cross", "future", "bad_count", "bad_pct", "missing", "zero"]
)
def test_tdcc_bad(issue):
    ds = tdcc()
    if issue == "duplicate":
        ds.append(ds[0])
    if issue == "missing":
        ds.pop(4)
    if issue == "bad_pct":
        ds[0]["占集保庫存數比例%"] = "nan"
    if issue == "bad_count":
        ds[4]["股數"] = "7"
    if issue == "zero":
        ds[-1]["股數"] = "0"
    if issue in ("future", "cross"):
        ds[0]["\ufeff資料日期"] = "20261231" if issue == "future" else "20261210"
    with pytest.raises(ValueError):
        c.holder_snapshot(ds, "2330")


def test_tdcc_no_double_count():
    day, groups, total = c.holder_snapshot(tdcc(), "2330")
    assert (day, len(groups), groups[-1]["占比%"], total["股數"]) == (D, 15, 86, 100)


def test_missing_breaks_streak():
    data = c.parse_twse(t86(), D)
    dates = c.market_days(date(2026, 12, 14), 5)
    assert dates[1] == D
    _, a = c.institution_series(
        {d: data if i != 2 else {} for i, d in enumerate(dates)}, "2330"
    )
    assert [r["連續同向筆數"] for r in a] == [2, -2, -2, 2]
    assert all(r["合計股數"] is None for r in a)
    assert c.institution_series({D: {}}, "2330")[1][0]["連續同向筆數"] is None


def test_rolloff_price_and_no_mutation():
    frame = bars()
    df = c.price_frame(frame)
    rec = c.rolloff(df, [5, 20, 60])
    assert len(rec) == 2 and rec[0]["扣抵價"] == 119 and rec[0]["均價"] == 121
    assert rec[1]["下期扣抵日"] == "2026-11-03"
    assert isinstance(frame.date.iloc[-1], str)


@pytest.mark.parametrize(
    "column,value",
    [
        ("date", "26/11/02"),
        ("date", "27/10/30"),
        ("close", float("nan")),
        ("high", 1),
        ("volume_lots", -1),
        ("low", 0),
    ],
)
def test_invalid_k(column, value):
    d = bars()
    d.loc[3, column] = value
    with pytest.raises(ValueError):
        c.price_frame(d)


def csv_rows(price=True):
    h = ",".join(c.BRANCH_FIELDS) + (",成交價" if price else "")
    return (
        h
        + "\n"
        + "\n".join(
            f"2026-12-11,2330,{v}" + (",100" if price else "")
            for v in ["甲,90,10", "乙,10,90"]
        )
    )


@pytest.mark.parametrize(
    "old,new",
    [
        ("2330", "2317"),
        ("甲", "=SUM(1)"),
        ("甲", "乙"),
        ("2026", "2028"),
        ("90", "-9"),
        (",100", ",NaN"),
        ("日期", "date"),
        ("90", "1.5"),
    ],
)
def test_csv_rejected(old, new):
    with pytest.raises(ValueError):
        c.load_branches(csv_rows().replace(old, new).encode(), "2330")


def test_csv_size_and_encoding():
    for data in (b"\xff", b"", b"0" * (c.MAX_BYTES + 1)):
        with pytest.raises(ValueError):
            c.load_branches(data, "2330")


def test_broker_balance_and_price():
    report = c.branch_report(
        c.load_branches(csv_rows().encode("utf-8-sig"), "2330"), 1, 5
    )
    assert report["ratio"] == 80
    assert report["rows"][0]["買均價"] == 100
    assert report["distribution"] == [
        {"成交價": 100.0, "成交股數": 100, "占比%": 100.0}
    ]
    t = c.load_branches(csv_rows(False).encode(), "2330")
    assert not c.branch_report(t, 1, 5)["distribution"]
    with pytest.raises(ValueError):
        c.branch_report(t, 5, 5)


def test_imbalanced_by_price():
    text = csv_rows().replace("甲,90,10,100", "甲,90,10,105")
    r = c.branch_report(c.load_branches(text.encode(), "2330"), 1, 5)
    assert not r["balanced"] and r["ratio"] is None and r["distribution"] == []


def test_public_fallback_uses_real_date(monkeypatch):
    def provider(day, kind):
        if day != D:
            raise ValueError()
        return c.parse_twse(t86(), D)

    monkeypatch.setattr(c, "fetch", provider)
    d, r = ui.latest(date(2026, 12, 14), "T86")
    assert d == D and len(r) == 3


def test_no_broker_or_private_transport():
    for name in ["chip_views.py", "chip_research.py"]:
        tree = ast.parse((ROOT / name).read_text(encoding="utf8"))
        assert not any(
            isinstance(n, ast.Attribute)
            and n.attr
            in ("post", "put", "place_order", "cancel_order", "activate_ca", "login")
            for n in ast.walk(tree)
        )
        assert all(
            "shioaji" not in n.name for n in ast.walk(tree) if isinstance(n, ast.alias)
        )


def test_all_panels_offline(monkeypatch):
    monkeypatch.setattr(
        ui,
        "latest",
        lambda today, kind: (
            D,
            c.parse_twse(t86() if kind == "T86" else margin(), D, kind),
        ),
    )
    monkeypatch.setattr(ui, "holders", tdcc)
    monkeypatch.setattr(ui, "get_day", lambda d, k: c.parse_twse(t86(), D))
    monkeypatch.setattr(ui, "test_fixture", bars, raising=False)
    app = AppTest.from_string(
        'import chip_views as u\nu.render("2330",["0050","1234"],lambda:{"df":u.test_fixture()},set())'
    ).run(timeout=30)
    assert not app.exception and len(app.metric) == 3
    app.checkbox(key="c45_show5").check().run()
    assert not app.exception and len(app.dataframe) == 3
    for page in ui.PAGES[1:]:
        app.radio(key="c45_page").set_value(page).run()
        assert not app.exception, [e.message for e in app.exception]
        if page == "分點與分價量":
            assert len(app.get("file_uploader")) == 1
        if page in ("股權分散", "均線扣抵"):
            assert len(app.get("plotly_chart")) == 1
    app.checkbox(key="c45_calc").check().run()
    app.number_input(key="c45_cost_2330").set_value(110.0)
    app.number_input(key="c45_qty_2330").set_value(1000).run()
    assert not app.exception and "+13,000" in app.metric[0].value


def test_broker_panel_uploaded(monkeypatch):
    upload = BytesIO(csv_rows().encode())
    upload.size = len(upload.getvalue())
    monkeypatch.setattr(ui.st, "file_uploader", lambda *a, **kw: upload)
    app = AppTest.from_string('import chip_views as u\nu.broker_panel("2330")').run(
        timeout=30
    )
    assert not app.exception and len(app.dataframe) == 2
    assert app.metric[-1].value == "80.000%"


def test_restricted_blocked():
    app = AppTest.from_string(
        'import chip_views as u\nu.render("3443",[],lambda:1/0,{"3443"})'
    ).run(timeout=30)
    assert not app.exception and len(app.warning) == 1 and not app.radio


@pytest.mark.slow
def test_app_switch_and_back(tmp_path, monkeypatch):
    dest = tmp_path / "app"
    dest.mkdir()
    for src in ROOT.glob("*.py"):
        shutil.copyfile(src, dest / src.name)
    monkeypatch.chdir(dest)
    app = AppTest.from_file(str(dest / "app.py"), default_timeout=100)
    app.session_state["main_mode"] = "mobile_chip_live"
    app.session_state["v11_live_auto"] = False
    app.run()
    assert not app.exception
    app.toggle(key="c45_open").set_value(True).run()
    assert not app.exception and app.radio(key="c45_page").value == ui.PAGES[0]
    app.radio(key="c45_page").set_value(ui.PAGES[3]).run()
    app.text_input(key="mc_quick_code_input").set_value("2317")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception and app.session_state["mc_selected_code"] == "2317"
    app.toggle(key="c45_open").set_value(False).run()
    assert not app.exception and app.toggle(key="v11_live_auto")
