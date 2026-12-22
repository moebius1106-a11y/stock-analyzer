"""New acceptance cases for module 45. Keep existing tests intact."""
from datetime import date
import pytest
import chip_research as cr

DAY = date(2026, 12, 11)


@pytest.fixture(autouse=True)
def frozen_today(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 14))


def make_tdcc():
    # Synthetic rows for validating the contract, not reported market data.
    return [
        {"證券代號": "2330  ", "\ufeff資料日期": "20261211", "持股分級": str(i),
         "人數": "1" if i < 16 else ("0" if i == 16 else "15"),
         "股數": str(v), "占集保庫存數比例%": str(v)}
        for i, v in enumerate([1] * 14 + [86, 0, 100], 1)
    ]


def test_tdcc_control():
    day, levels, total = cr.holder_snapshot(make_tdcc(), "2330")
    assert (day, len(levels), total["占比%"]) == (DAY, 15, 100)


def test_bad_total_percentage_is_not_publishable():
    rows = make_tdcc()
    rows[-1]["占集保庫存數比例%"] = "15"
    with pytest.raises(ValueError):
        cr.holder_snapshot(rows, "2330")


@pytest.mark.parametrize("short_first", [False, True])
def test_known_code_duplicate_even_if_one_row_is_short(short_first):
    valid = ["2330", "甲", "100", "-20", "5", "85"]
    truncated = ["2330", "乙"]
    rows = [valid, truncated]
    if short_first:
        rows.reverse()
    payload = {"date": "20261211", "stat": "OK",
               "fields": ["證券代號", "證券名稱", *cr.FIELDS],
               "data": [*rows, ["0050", "丙", "100", "0", "0", "100"]]}
    assert set(cr.parse_twse(payload, DAY)) == {"0050"}


# ────────── 以下為 Claude 追加的驗收案例（原始案例保留在上方）──────────
import copy
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
HEAD = ["證券代號", "證券名稱", *cr.FIELDS]


def t86(rows, fields=HEAD):
    return {"date": "20261211", "stat": "OK", "fields": list(fields), "data": rows}


GOOD = ["2330", "甲", "100", "-20", "5", "85"]
ETF = ["0050", "丙", "100", "0", "0", "100"]


# ── C1　代號重複隔離 ──

@pytest.mark.parametrize("extra", [["2330"], ["2330", "乙", "1"], ["2330", "乙", "x", "y", "z", "w"],
                                   ["2330", "乙", "100", "-20", "5", "999"], GOOD])
@pytest.mark.parametrize("first", [True, False])
def test_c1_any_second_row_with_same_code_isolates(extra, first):
    rows = [list(extra), list(GOOD)] if first else [list(GOOD), list(extra)]
    assert set(cr.parse_twse(t86(rows + [list(ETF)]), DAY)) == {"0050"}


def test_c1_reordered_columns_use_actual_code_column():
    order = [5, 3, 0, 4, 1, 2]
    fields = [HEAD[i] for i in order]
    pick = lambda r: [r[i] for i in order]  # noqa: E731
    rows = [pick(GOOD), [None, None, "2330"], pick(ETF)]
    assert set(cr.parse_twse(t86(rows, fields), DAY)) == {"0050"}
    # 代號只在 0 號欄位才會出現的舊寫法：把 2330 放在第 0 欄不是代號欄，不應被當成代號
    rows2 = [pick(GOOD), ["2330"], pick(ETF)]
    r = cr.parse_twse(t86(rows2, fields), DAY)
    assert set(r) == {"2330", "0050"} and r["2330"]["三大法人"] == 85


def test_c1_three_times_and_suffix_codes():
    z = ["2887Z1", "丁", "1", "1", "1", "3"]
    rows = [list(GOOD), list(GOOD), ["2330", "乙"], list(z), list(ETF)]
    assert set(cr.parse_twse(t86(rows), DAY)) == {"2887Z1", "0050"}
    rows = [list(z), ["2887Z1 "], list(GOOD), list(ETF)]
    assert set(cr.parse_twse(t86(rows), DAY)) == {"2330", "0050"}
    assert set(cr.parse_twse(t86([list(z), ["2887Z"], list(ETF)]), DAY)) == {"2887Z1", "0050"}


def test_c1_unidentifiable_fragments_are_not_guessed():
    rows = [[], [None], ["  "], ["23 30"], [2330, "乙"], "2330", None, {"證券代號": "2330"}, list(GOOD), list(ETF)]
    r = cr.parse_twse(t86(rows), DAY)
    assert set(r) == {"2330", "0050"} and r["2330"]["外陸資"] == 100


def test_c1_all_rows_invalid_still_reports_no_valid_data():
    with pytest.raises(ValueError, match="沒有可核對的有效資料列"):
        cr.parse_twse(t86([list(GOOD), ["2330", "乙"]]), DAY)
    with pytest.raises(ValueError, match="沒有可核對的有效資料列"):
        cr.parse_twse(t86([["2330"], ["x"]]), DAY)


def test_c1_missing_or_duplicate_code_column():
    for fields in (["代號", *HEAD[1:]], ["證券代號", "證券代號", *HEAD[2:]], HEAD[1:]):
        with pytest.raises(ValueError, match="T86"):
            cr.parse_twse(t86([list(GOOD)], fields), DAY)


def margin(rows):
    return {"date": "20261211", "stat": "OK", "tables": [{"fields": ["項目"], "data": []},
                                                        {"fields": list(cr.MARGIN_FIELDS), "data": rows}]}


M2330 = ["2330", "甲", "100", "0", "0", "10", "110", "0", "0", "5", "0", "0", "5", "6", "0", ""]
M0050 = ["0050", "乙", "1", "0", "0", "1", "2", "0", "0", "0", "0", "0", "0", "6", "0", ""]


@pytest.mark.parametrize("first", [True, False])
def test_c1_margin_short_duplicate(first):
    rows = [["2330", "甲"], list(M2330)] if first else [list(M2330), ["2330", "甲"]]
    assert set(cr.parse_twse(margin(rows + [list(M0050)]), DAY, "MARGIN")) == {"0050"}
    assert set(cr.parse_twse(margin([list(M2330), list(M0050)]), DAY, "MARGIN")) == {"2330", "0050"}


def test_c1_margin_tables_not_list_uses_value_error():
    for bad in (None, "x", {"fields": list(cr.MARGIN_FIELDS)}):
        with pytest.raises(ValueError):
            cr.parse_twse({"date": "20261211", "stat": "OK", "tables": bad}, DAY, "MARGIN")


def test_c1_does_not_mutate_payload():
    p = t86([list(GOOD), ["2330"], list(ETF)])
    before = copy.deepcopy(p)
    cr.parse_twse(p, DAY)
    assert p == before


# ── C2　集保合計與明細一致 ──

def tdcc_rows(shares, pcts, people=None):
    return [{"證券代號": "2330  ", "﻿資料日期": "20261211", "持股分級": str(i),
             "人數": str((people or {}).get(i, 1)), "股數": str(s), "占集保庫存數比例%": str(p)}
            for i, (s, p) in enumerate(zip(shares, pcts), 1)]


@pytest.mark.parametrize("pct", ["100", "100.00", "99.99", "99.989", " 100.0 "])
def test_c2_total_within_rounding(pct):
    rows = make_tdcc()
    rows[-1]["占集保庫存數比例%"] = pct
    assert cr.holder_snapshot(rows, "2330")[2]["占比%"] == pytest.approx(float(pct))


@pytest.mark.parametrize("pct", ["15", "0", "99.98", "100.01", "100.02", "101", "-100", "nan", "inf", "-inf", "1e2", "", "百",
                                 True, None, 100.5])
def test_c2_total_percentage_contradiction_rejected(pct):
    rows = make_tdcc()
    rows[-1]["占集保庫存數比例%"] = pct
    with pytest.raises(ValueError):
        cr.holder_snapshot(rows, "2330")


def test_c2_real_rounding_and_legal_adjustment():
    # 300 股：1~14 級各 1 股（0.33%）、15 級 285 股（95.00%）、16 級調整 +1 股（0.33%）
    shares = [1] * 14 + [285, 1, 300]
    pcts = ["0.33"] * 14 + ["95.00", "0.33", "100.00"]
    day, levels, total = cr.holder_snapshot(tdcc_rows(shares, pcts), "2330")
    assert len(levels) == 15 and [r["持股分級"] for r in levels] == list(range(1, 16))
    assert total["股數"] == 300 and sum(r["股數"] for r in levels) == 299  # 第 16 級不畫、仍在分母
    neg = [1] * 14 + [287, -1, 300]
    pneg = ["0.33"] * 14 + ["95.67", "-0.33", "100.00"]
    assert cr.holder_snapshot(tdcc_rows(neg, pneg), "2330")[2]["股數"] == 300


def test_c2_adjustment_percentage_must_match_shares():
    shares = [1] * 14 + [285, 1, 300]
    pcts = ["0.33"] * 14 + ["95.00", "5.00", "100.00"]
    with pytest.raises(ValueError):
        cr.holder_snapshot(tdcc_rows(shares, pcts), "2330")


def test_c2_people_not_forced_to_add_up():
    rows = make_tdcc()  # 合計人數 15，明細加總 16：來源口徑未確認，不強加方程式
    assert cr.holder_snapshot(rows, "2330")[2]["人數"] == 15


@pytest.mark.parametrize("field,value", [("人數", True), ("股數", True), ("持股分級", True), ("股數", "1.0"),
                                         ("人數", "-1"), ("股數", float("nan"))])
def test_c2_non_integer_or_boolean_counts(field, value):
    rows = make_tdcc()
    rows[3][field] = value
    with pytest.raises(ValueError):
        cr.holder_snapshot(rows, "2330")


@pytest.mark.parametrize("value", ["2026121", "20261332", "2026-12-11", " ", "", 20261211, None, "20261215", "２０２６１２１１"])
def test_c2_abnormal_dates(value):
    rows = make_tdcc()
    for r in rows:
        r["﻿資料日期"] = value
    with pytest.raises(ValueError):
        cr.holder_snapshot(rows, "2330")


def test_c2_missing_column_uses_value_error_and_other_codes_ignored():
    rows = make_tdcc()
    del rows[5]["占集保庫存數比例%"]
    with pytest.raises(ValueError):
        cr.holder_snapshot(rows, "2330")
    rows = make_tdcc() + [{"證券代號": "0050", "資料日期": "bad"}, "junk", None]
    assert cr.holder_snapshot(rows, "2330")[0] == DAY
    plain = [{**{k: v for k, v in r.items() if k != "﻿資料日期"}, "資料日期": "20261211"} for r in make_tdcc()]
    assert cr.holder_snapshot(plain, "2330")[0] == DAY


# ── C3　計算與輸入邊界覆核 ──

def test_c3_ranked_stable_ties_signs_and_scope():
    rec = {c: {"代號": c, "v": v} for c, v in
           [("2330", 5), ("0050", 5), ("2317", -9), ("1101", -9), ("2412", 0), ("2603", None), ("2887Z1", -1)]}
    assert [r["代號"] for r in cr.ranked(rec, "v")] == ["0050", "2330", "2412", "2887Z1", "1101", "2317"]
    assert [r["代號"] for r in cr.ranked(rec, "v", "正值")] == ["0050", "2330"]
    assert [r["代號"] for r in cr.ranked(rec, "v", "負值")] == ["1101", "2317", "2887Z1"]
    assert cr.ranked(rec, "v", scope=[]) == [] and cr.ranked(rec, "v", "負值", scope=()) == []
    assert [r["代號"] for r in cr.ranked(rec, "v", scope=["2603", "2412"])] == ["2412"]
    assert len(cr.ranked(rec, "v", limit=2)) == 2
    shuffled = dict(reversed(list(rec.items())))
    assert cr.ranked(shuffled, "v") == cr.ranked(rec, "v")


def test_c3_institution_series_zero_missing_reverse():
    days = cr.market_days(date(2026, 12, 14), 4)
    vals = {days[0]: 10, days[1]: 5, days[2]: -3, days[3]: 7}
    series = {d: {"2330": {k: v for k in cr.SIDES}} for d, v in vals.items()}
    rows, agg = cr.institution_series(series, "2330")
    assert [r["日期"] for r in rows] == [d.isoformat() for d in days]
    assert agg[0] == {"類別": "外陸資", "合計股數": 19, "連續同向筆數": 2}
    series[days[1]]["2330"]["投信"] = 0
    series[days[2]]["2330"]["自營商"] = None
    _, agg = cr.institution_series(series, "2330")
    assert agg[1]["連續同向筆數"] == 1 and agg[1]["合計股數"] == 14
    assert agg[2]["連續同向筆數"] == 2 and agg[2]["合計股數"] is None
    series[days[0]]["2330"]["外陸資"] = -1
    assert cr.institution_series(series, "2330")[1][0]["連續同向筆數"] == -1
    assert cr.institution_series({}, "2330") == ([], [{"類別": k, "合計股數": None, "連續同向筆數": None} for k in cr.SIDES])


def k_bars(n=25):
    return pd.DataFrame([dict(date=f"26/11/{d:02d}", open=100 + d, close=101 + d, low=99 + d, high=103 + d,
                              volume_lots=1000) for d in range(1, n + 1)])


@pytest.mark.parametrize("mutate", ["high_low", "desc", "dup", "future", "inf", "bool", "none", "string_price", "low_zero"])
def test_c3_price_frame_rejects_and_does_not_mutate(mutate):
    d = k_bars()
    if mutate == "high_low":
        d.loc[5, "high"] = 90
    if mutate == "desc":
        d = d.iloc[::-1].reset_index(drop=True)
    if mutate == "dup":
        d.loc[6, "date"] = d.loc[5, "date"]
    if mutate == "future":
        d.loc[24, "date"] = "26/12/15"
    if mutate == "inf":
        d["volume_lots"] = d["volume_lots"].astype(float)
        d.loc[3, "volume_lots"] = float("inf")
    if mutate == "bool":
        d["volume_lots"] = d["volume_lots"].astype(object)
        d.loc[3, "volume_lots"] = True
    if mutate == "none":
        d.loc[3, "close"] = None
    if mutate == "string_price":
        d["close"] = d["close"].astype(object)
        d.loc[3, "close"] = "abc"
    if mutate == "low_zero":
        d.loc[3, "low"] = 0
    before = d.copy(deep=True)
    with pytest.raises(ValueError):
        cr.price_frame(d)
    pd.testing.assert_frame_equal(d, before)


def test_c3_price_frame_today_ok_and_rolloff_semantics():
    d = k_bars(14)
    d.loc[13, "date"] = "26/12/14"  # 今天的日 K 可收
    before = d.copy(deep=True)
    df = cr.price_frame(d)
    pd.testing.assert_frame_equal(d, before)
    df_before = df.copy(deep=True)
    out = cr.rolloff(df, [5, 10, 20])
    pd.testing.assert_frame_equal(df, df_before)
    assert [r["週期"] for r in out] == [5, 10]  # 不足 20 根不產生
    five = df.tail(5)
    assert out[0]["扣抵價"] == float(five.close.iloc[0]) and out[0]["下期扣抵日"] == five.date.iloc[0].date().isoformat()
    assert out[0]["均價"] == round(float(five.close.mean()), 3)
    for bad in ([True], [1], [121], [5.0], ["5"]):
        with pytest.raises(ValueError):
            cr.rolloff(df, bad)


def branch_csv(rows, header=(*cr.BRANCH_FIELDS, "成交價"), bom=False):
    text = ",".join(header) + "\n" + "\n".join(",".join(map(str, r)) for r in rows) + "\n"
    return text.encode("utf-8-sig" if bom else "utf-8")


def _fit_rows(n, target):
    """n 筆有效且鍵唯一的資料列，以中文字（UTF-8 每字 3 bytes）與 x 補長分點名稱，湊出剛好 target bytes。"""
    rows = [["2026-12-11", "2330", f"分點{i:05d}", 1, 1, 100] for i in range(n)]
    gap = target - len(branch_csv(rows))
    per, rest = divmod(gap, n)
    for i, r in enumerate(rows):
        extra = per + (1 if i < rest else 0)
        r[2] += "國" * (extra // 3) + "x" * (extra % 3)
        assert len(r[2]) <= 64
    return rows


def test_c3_branch_byte_and_row_boundaries():
    raw = branch_csv(_fit_rows(20_000, cr.MAX_BYTES))
    assert len(raw) == cr.MAX_BYTES and len(cr.load_branches(raw, "2330")) == 20_000
    with pytest.raises(ValueError, match="2 MB"):
        cr.load_branches(raw + b"\n", "2330")
    small = branch_csv([["2026-12-11", "2330", f"分{i}", 1, 1, 100] for i in range(20_001)])
    with pytest.raises(ValueError, match="20,000"):
        cr.load_branches(small, "2330")


def test_c3_branch_bom_mixed_duplicates_and_leaks():
    ok = [["2026-12-11", "2330", "甲", 90, 10, 100], ["2026-12-11", "2330", "乙", 10, 90, 100]]
    assert len(cr.load_branches(branch_csv(ok, bom=True), "2330")) == 2
    secret = "機密分點ZZZ"
    cases = [ok + [["2026-12-11", "2317", secret, 1, 1, 100]],
             ok + [["2026-12-11", "2330", "甲", 5, 5, "100.0"]],
             ok + [["2026-12-11", "2330", "=" + secret, 1, 1, 100]],
             ok + [["2026-12-11", "2330", secret, 1, 1, "1e2"]]]
    for rows in cases:
        with pytest.raises(ValueError) as e:
            cr.load_branches(branch_csv(rows), "2330")
        assert "第 4 列" in str(e.value) and secret not in str(e.value) and "2317" not in str(e.value)
    for header in (("=日期", *cr.BRANCH_FIELDS[1:]), (*cr.BRANCH_FIELDS[:-1], "買進股數"), cr.BRANCH_FIELDS[::-1]):
        with pytest.raises(ValueError, match="欄位"):
            cr.load_branches(branch_csv([r[:5] for r in ok], header=header), "2330")


def test_c3_branch_report_balance_per_day_and_price():
    rows = [("2026-12-11", "甲", 100, 0, None), ("2026-12-10", "乙", 0, 100, None)]
    r = cr.branch_report(rows, 5 if False else 1, 5)
    assert not r["balanced"] and r["ratio"] is None and r["distribution"] == []
    two_days = [("2026-12-11", "甲", 100, 0, None), ("2026-12-11", "乙", 0, 100, None),
                ("2026-12-10", "甲", 100, 0, None), ("2026-12-09", "乙", 0, 100, None)]
    with pytest.raises(ValueError):
        cr.branch_report(two_days, 5, 5)
    from decimal import Decimal
    mixed = [("2026-12-11", "甲", 100, 0, Decimal(100)), ("2026-12-11", "乙", 0, 100, Decimal(101))]
    r = cr.branch_report(mixed, 1, 5)
    assert not r["balanced"] and r["ratio"] is None and r["distribution"] == []
    assert r["rows"][0]["淨買股數"] == 100  # 明細仍顯示


def test_c3_shared_synthetic_file_expectations():
    raw = (ROOT / "review/chipk/synthetic_2330.csv").read_bytes()
    rows = cr.load_branches(raw, "2330")
    r = cr.branch_report(rows, 5, 5)
    by = {x["分點"]: x for x in r["rows"]}
    a, b = by["模擬分點甲"], by["模擬分點乙"]
    assert (a["淨買股數"], b["淨買股數"]) == (12_000, -12_000)
    assert a["買均價"] == a["賣均價"] == b["買均價"] == b["賣均價"] == 100
    assert r["distribution"] == [{"成交價": p, "成交股數": 5_000, "占比%": pytest.approx(100 / 3, abs=1e-3)}
                                 for p in (101.0, 100.0, 99.0)]
    total = sum(x["成交股數"] for x in r["distribution"])
    assert total == 15_000 and r["ratio"] == 80  # 單邊成交量，不是買賣相加
    assert r["balanced"] and r["buyers"] == 1 and r["sellers"] == 1
    with pytest.raises(ValueError, match="未滿 20 日"):
        cr.branch_report(rows, 20, 5)


class _Resp:
    def __init__(self, status=200, payload=None, err=None):
        self.status_code, self._p, self._e = status, payload, err

    def json(self):
        if self._e:
            raise self._e
        return self._p


@pytest.mark.parametrize("resp", [
    _Resp(500), _Resp(200, None, json.JSONDecodeError("x", "", 0)), _Resp(200, {}),
    _Resp(200, {"stat": "OK", "date": "20261210", "fields": HEAD, "data": [GOOD]}),
    _Resp(200, {"stat": "很抱歉，沒有符合條件的資料!", "date": "20261211"}),
    _Resp(200, {"stat": "OK", "date": "20261211", "fields": HEAD, "data": []}),
    _Resp(200, {"stat": "OK", "date": "20261211", "fields": HEAD[:-1], "data": [GOOD]}),
])
def test_c3_source_never_yields_rankable_zeroes(monkeypatch, resp):
    monkeypatch.setattr(cr.requests, "get", lambda *a, **k: resp)
    with pytest.raises(ValueError):
        cr.fetch(DAY, "T86")


def test_c3_fetch_future_day_no_request(monkeypatch):
    called = []
    monkeypatch.setattr(cr.requests, "get", lambda *a, **k: called.append(1))
    with pytest.raises(ValueError):
        cr.fetch(date(2026, 12, 15), "T86")
    assert called == []


# ── 邊界值（由變異測試補齊：等號邊界不可誤判）──

def test_boundary_dates_equal_today_are_accepted():
    rows = make_tdcc()
    for r in rows:
        r["﻿資料日期"] = "20261214"
    assert cr.holder_snapshot(rows, "2330")[0] == date(2026, 12, 14)
    p = {"date": "20261214", "stat": "OK", "fields": HEAD, "data": [list(GOOD)]}
    assert "2330" in cr.parse_twse(p, date(2026, 12, 14))
    raw = branch_csv([["2026-12-14", "2330", "甲", 1, 1, 100]])
    assert cr.load_branches(raw, "2330")[0][0] == "2026-12-14"


def test_boundary_zero_and_full_percent_levels():
    shares = [0] * 14 + [100, 0, 100]
    pcts = ["0"] * 14 + ["100", "0", "100"]
    levels = cr.holder_snapshot(tdcc_rows(shares, pcts), "2330")[1]
    assert levels[0]["占比%"] == 0 and levels[-1]["占比%"] == 100
    zero = tdcc_rows([0] * 17, ["0"] * 17)
    with pytest.raises(ValueError, match="未對平"):
        cr.holder_snapshot(zero, "2330")


def test_boundary_integer_and_name_limits():
    assert cr.integer(str(10**12)) == 10**12 and cr.integer("-" + str(10**12)) == -(10**12)
    with pytest.raises(ValueError):
        cr.integer(str(10**12 + 1))
    assert cr.integer("0", True) == 0
    assert cr.safe_name("名" * 64) == "名" * 64
    with pytest.raises(ValueError):
        cr.safe_name("名" * 65)


def test_boundary_rows_messages_and_exact_short_row():
    with pytest.raises(ValueError, match="查無報表"):
        cr.parse_twse(t86([]), DAY)
    with pytest.raises(ValueError, match="查無報表"):
        cr.parse_twse(dict(t86([]), data="2330"), DAY)
    rows = [["2317", "乙", "1", "1", "1"], list(GOOD)]  # 長度剛好等於最後一欄索引
    assert set(cr.parse_twse(t86(rows), DAY)) == {"2330"}


def test_boundary_price_frame_equalities_and_type():
    d = k_bars(3)
    d.loc[0, "low"] = min(d.loc[0, "open"], d.loc[0, "close"])
    d.loc[0, "high"] = max(d.loc[0, "open"], d.loc[0, "close"])
    d.loc[1, "volume_lots"] = 0
    assert len(cr.price_frame(d)) == 3
    for bad in (None, [], d.to_dict("records"), pd.DataFrame()):
        with pytest.raises(ValueError):
            cr.price_frame(bad)


def test_boundary_rolloff_periods():
    df = cr.price_frame(k_bars(25))
    assert [r["週期"] for r in cr.rolloff(df, [2, 25, 26, 120])] == [2, 25]
    with pytest.raises(ValueError):
        cr.rolloff(df, [121])


@pytest.mark.parametrize("price", ["0", "0.0000", "00"])
def test_boundary_zero_price_rejected(price):
    with pytest.raises(ValueError, match="第 2 列"):
        cr.load_branches(branch_csv([["2026-12-11", "2330", "甲", 1, 1, price]]), "2330")


def test_boundary_report_arguments_and_counts():
    from decimal import Decimal
    rows = [("2026-12-11", "甲", 100, 0, Decimal(100)), ("2026-12-11", "乙", 0, 100, Decimal(100)),
            ("2026-12-11", "丙", 50, 50, Decimal(100))]
    for days, top in ((2, 5), (1, 3), (0, 0)):
        with pytest.raises(ValueError):
            cr.branch_report(rows, days, top)
    r = cr.branch_report(rows, 1, 5)
    assert (r["buyers"], r["sellers"], r["balanced"]) == (1, 1, True)
    assert r["ratio"] == pytest.approx(100 * 100 / 150, abs=1e-3)
    empty = [("2026-12-11", "甲", 0, 0, None)]
    r = cr.branch_report(empty, 1, 5)
    assert not r["balanced"] and r["ratio"] is None and r["distribution"] == []
