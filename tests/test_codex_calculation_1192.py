"""v11.9.1 next round. Synthetic data, no external calls. Keep these cases intact."""
from datetime import date
import warnings

import pandas as pd
import pytest

import chip_research as cr

DAY = date(2026, 12, 11)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))


def bars(dtype="float64"):
    return pd.DataFrame({
        "date": ["26/12/10", "26/12/11"], "open": [99, 92], "high": [102, 95],
        "low": [98, 89], "close": pd.Series([100, 90], dtype=dtype), "volume_lots": [3, 4],
    })


@pytest.mark.parametrize("dtype", ["uint8", "uint32", "uint64", "int64", "float64"])
def test_c1_negative_rolloff_stays_negative(dtype):
    raw = bars(dtype)
    before = raw.copy(deep=True)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        out = cr.rolloff(cr.price_frame(raw), [2])
    assert len(out) == 1
    assert out[0]["收盤與扣抵價差"] == -10.0
    assert out[0]["均價"] == 95 and out[0]["扣抵價"] == 100
    assert out[0]["下期扣抵日"] == "2026-12-10"
    pd.testing.assert_frame_equal(raw, before)


@pytest.mark.parametrize("field", ["close", "volume_lots"])
def test_c1_nullable_missing_is_value_error(field):
    raw = bars().astype({field: "Float64"})
    raw.loc[1, field] = pd.NA
    with pytest.raises(ValueError):
        cr.price_frame(raw)


@pytest.mark.parametrize("name", [True, 123, ["甲"], {"name": "甲"}])
def test_c2_malformed_name_never_reaches_ranking(name):
    data = {"stat": "OK", "date": "20261211",
            "fields": ["證券代號", "證券名稱", *cr.FIELDS],
            "data": [["2330", name, 100, -20, 5, 85], ["0050", "對照", 7, 0, 0, 7]]}
    valid = cr.parse_twse(data, DAY)
    assert list(valid) == ["0050"]
    assert [r["代號"] for r in cr.ranked(valid, "三大法人")] == ["0050"]


@pytest.mark.parametrize("days,top", [(True, 5), (1.0, 5), (1, 5.0)])
def test_c3_interval_and_limit_must_be_int(days, top):
    rows = [("2026-12-11", "甲", 10, 10, None)]
    with pytest.raises(ValueError):
        cr.branch_report(rows, days, top)


def test_c3_valid_integer_control():
    rows = [("2026-12-11", "甲", 10, 10, None)]
    result = cr.branch_report(rows, 1, 5)
    assert result["balanced"] and result["ratio"] == 0.0
    assert not result["distribution"]
