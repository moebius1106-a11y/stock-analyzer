"""Independent regression checks for Claude. Synthetic data only."""
import ast
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

import chip_research as cr


@pytest.fixture(scope="module")
def label():
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf8")
    names = {"twse_display_status", "twse_quote_status"}
    functions = [n for n in ast.parse(source).body
                 if isinstance(n, ast.FunctionDef) and n.name in names]
    scope = {"datetime": datetime, "TAIPEI_TZ": timezone(timedelta(hours=8))}
    exec(compile(ast.Module(body=functions, type_ignores=[]), "app.py", "exec"), scope)
    return scope["twse_display_status"]


@pytest.mark.parametrize("utc,expected", [
    ("2026-12-15T00:55:00+00:00", "尚未開盤"),
    ("2026-12-15T05:29:59+00:00", "盤中即時撮合"),
    ("2026-12-15T05:30:00+00:00", "今日盤後結算"),
    ("2026-12-15T12:49:27+00:00", "今日盤後結算"),
    ("2026-12-15T16:00:01+00:00", "歷史報價"),
])
def test_c1_taipei_repaint(label, utc, expected):
    q = dict(date_str="20261215", time="13:29:58", status_label="舊標籤", is_trading=True)
    if "尚未開盤" in expected:
        q.update(time="08:50:00", is_trading=False)
    assert expected in label(q, datetime.fromisoformat(utc))
    assert q["status_label"] == "舊標籤"


def test_c2_day_change_does_not_reuse_last_session(label):
    q = dict(date_str="20261215", time="09:01:03", is_trading=False)
    result = label(q, datetime.fromisoformat("2026-12-15T09:02:00+08:00"))
    assert "參考價" in result and "盤中即時撮合" not in result


@pytest.mark.parametrize("dtype", ["uint8", "uint64", "float64"])
def test_c3_moving_window_reference(monkeypatch, dtype):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))
    prices = [93, 97, 94, 95, 99, 86]
    raw = pd.DataFrame({
        "date": ["26/12/08", "26/12/09", "26/12/10", "26/12/11", "26/12/14", "26/12/15"],
        "open": prices, "close": pd.Series(prices, dtype=dtype),
        "low": [80]*6, "high": [100]*6, "volume_lots": [2]*6,
    })
    result = cr.rolloff(cr.price_frame(raw), [2, 5, 6, 7])
    assert [r["週期"] for r in result] == [2, 5, 6]
    for row in result:
        values = prices[-row["週期"]:]
        assert row["收盤與扣抵價差"] == values[-1] - values[0]
        assert row["均價"] == pytest.approx(round(sum(values) / len(values), 3))


# ───────────── Claude v11.9.3 獨立案例（以上為種子對照，保留不改）─────────────
import json
import math

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))
QUOTE_FUNCS = {"twse_quote_status", "twse_display_status", "fetch_twse_realtime", "normalize_ticker", "safe_float"}


def _quote_ns(now=None, names=None):
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    defs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in QUOTE_FUNCS]
    for d in defs:
        d.decorator_list = []
    assert {d.name for d in defs} == QUOTE_FUNCS

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            base = now or datetime(2026, 12, 15, 10, 0, tzinfo=TPE)
            return base.astimezone(tz) if tz else base

    ns = {"datetime": Clock, "TAIPEI_TZ": TPE, "pd": pd, "np": np, "math": math,
          "GLOBAL_STOCK_NAMES": {} if names is None else names, "requests": None}
    exec(compile(ast.Module(body=defs, type_ignores=[]), "app.py", "exec"), ns)
    return ns


def tpe(s):
    return datetime.fromisoformat(f"{s}+08:00")


# C1 狀態表：同一筆報價在不同台北時間重繪（2026-12-15 為週二交易日）

def q(day="20261215", tick="13:29:58", trade=True):
    return dict(date_str=day, time=tick, is_trading=trade, status_label="🟢 盤中即時撮合")


STATUS_TABLE = [
    # now(台北),            date,       time,       成交,  呈現標籤需包含,            不得包含
    ("2026-12-15T08:59:59", "20261215", "08:59:50", False, "尚未開盤", "盤中即時"),
    ("2026-12-15T09:00:00", "20261215", "09:00:00", True, "盤中即時撮合", None),
    ("2026-12-15T13:29:59", "20261215", "13:29:58", True, "盤中即時撮合", None),
    ("2026-12-15T13:30:00", "20261215", "13:30:00", True, "今日盤後結算", "盤中即時"),
    ("2026-12-15T20:49:27", "20261215", "13:30:00", True, "今日盤後結算", "盤中即時"),
    ("2026-12-16T00:00:01", "20261215", "13:30:00", True, "歷史報價（2026-12-15）", "盤中即時"),
    ("2026-12-16T09:30:00", "20261215", "13:30:00", True, "歷史報價", "盤中即時"),
    ("2026-12-15T10:00:00", "20261216", "09:00:00", True, "報價日期待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "", "10:00:00", True, "報價日期待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "2026121", "10:00:00", True, "報價日期待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "20261315", "10:00:00", True, "報價日期待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "20261213", "10:00:00", True, "交易日待核對", "盤中即時"),  # 週日
    ("2026-12-15T10:00:00", "20260101", "10:00:00", True, "交易日待核對", "盤中即時"),  # 元旦休市
    ("2026-12-15T10:00:00", "20251215", "10:00:00", True, "交易日待核對", "盤中即時"),  # 曆外年份
    ("2026-12-15T10:00:00", "20261215", "10:05:00", True, "報價時間待核對", "盤中即時"),  # 未來時刻
    ("2026-12-15T10:00:00", "20261215", "25:00:00", True, "報價時間待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "20261215", "9:5:1", True, "報價時間待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "20261215", "", True, "報價時間待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "20261215", "08:59:00", True, "報價時間待核對", "盤中即時"),
    ("2026-12-15T10:00:00", "20261215", "09:59:59", False, "參考價", "盤中即時"),  # z 缺值
    ("2026-12-15T14:00:00", "20261215", "13:30:00", False, "參考價", "盤中即時"),
    ("2026-12-19T10:00:00", "20261218", "13:30:00", True, "歷史報價", "盤中即時"),  # 週六看週五
]


@pytest.mark.parametrize("now,day,tick,trade,want,banned", STATUS_TABLE)
def test_c1_status_table(now, day, tick, trade, want, banned):
    ns = _quote_ns()
    quote = q(day, tick, trade)
    before = dict(quote)
    for clock in (tpe(now), tpe(now).astimezone(timezone.utc)):
        label = ns["twse_display_status"](quote, clock)
        assert want in label, (now, label)
        if banned:
            assert banned not in label
    assert quote == before  # 重繪不改寫快取的報價


def test_c1_same_cached_quote_repaints_by_clock():
    ns = _quote_ns()
    quote = q("20261215", "13:29:58", True)
    seen = [ns["twse_display_status"](quote, tpe(t)) for t in
            ("2026-12-15T13:29:59", "2026-12-15T13:30:00", "2026-12-16T00:00:00")]
    assert "盤中即時撮合" in seen[0] and "今日盤後結算" in seen[1] and "歷史報價" in seen[2]


@pytest.mark.parametrize("now,day,tick,want", [
    ("2026-12-15T10:00:00", "20261216", "09:00:00", "報價日期待核對"),   # 來源日期晚於現在
    ("2026-12-15T10:00:00", "2026121", "10:00:00", "報價日期待核對"),
    ("2026-12-15T10:00:00", "20261315", "10:00:00", "報價日期待核對"),
    ("2026-12-15T10:00:00", "20261214", "13:30:00", "前一交易日資料"),
    ("2026-12-15T10:00:00", "", "10:00:00", "前一交易日資料"),            # 既有相容：空日期
    ("2026-12-15T10:00:00", None, None, "前一交易日資料"),
    ("2026-12-15T10:00:00", "20261215", "09:59:00", "盤中即時撮合"),
])
def test_c1_compat_label_never_reuses_future_or_malformed_dates(now, day, tick, want):
    ns = _quote_ns()
    for clock in (tpe(now), tpe(now).astimezone(timezone.utc)):
        assert want in ns["twse_quote_status"](day, tick, clock)


# C2 假回應：fetch_twse_realtime

class _Resp:
    status_code = 200

    def __init__(self, payload):
        self._p = payload

    def json(self):
        if isinstance(self._p, Exception):
            raise self._p
        return self._p


def item(**over):
    base = {"c": "2330", "ex": "tse", "n": "台積電", "d": "20261215", "t": "10:00:00", "z": "1000.0000",
            "y": "990.0000", "o": "995.0000", "h": "1005.0000", "l": "990.0000", "v": "12345",
            "b": "999.0000_998.0000_", "g": "10_20_", "a": "1000.0000_1001.0000_", "f": "5_6_"}
    base.update(over)
    return base


def fetch(ticker, payload, names=None, now=None):
    ns = _quote_ns(now or tpe("2026-12-15T10:00:01"), names)
    urls = []

    class R:
        @staticmethod
        def get(url, headers=None, timeout=None):
            urls.append(url)
            return _Resp(payload)

    ns["requests"] = R
    return ns["fetch_twse_realtime"](ticker), ns["GLOBAL_STOCK_NAMES"], urls


def test_c2_valid_quote_keeps_contract_keys():
    out, names, urls = fetch("2330.TW", {"msgArray": [item()]})
    assert urls == ["https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_2330.tw&json=1&delay=0"]
    assert set(out) == {"code", "market", "name", "match_price", "open", "high", "low", "volume", "lots",
                        "yesterday_close", "date_str", "time", "status_label", "is_live", "is_trading",
                        "bid_prices", "bid_vols", "ask_prices", "ask_vols"}
    assert (out["match_price"], out["is_trading"], out["lots"], out["volume"]) == (1000.0, True, 12345, 12345000.0)
    assert out["bid_prices"] == [999.0, 998.0] and out["ask_vols"] == [5, 6]
    assert names == {"2330.TW": "台積電", "2330": "台積電"}


@pytest.mark.parametrize("payload", [
    {"msgArray": [item(c="2317", n="鴻海")]},              # 明確錯股
    {"msgArray": [item(c=None, n="鴻海")]},                # 代號缺漏
    {"msgArray": [item(c="", n="鴻海")]},
    {"msgArray": []}, {"msgArray": None}, {"msgArray": {}}, {"msgArray": "x"}, {}, [], None,
    {"msgArray": [None]}, {"msgArray": ["2330"]},
    {"msgArray": [item(ex="otc", n="錯市場")]},           # 同代號不同市場：明確衝突
    ValueError("not json"),
])
def test_c2_wrong_or_malformed_responses_return_none_and_keep_names(payload):
    names = {"2330": "原名"}
    out, names_after, _ = fetch("2330.TW", payload, names)
    assert out is None
    assert names_after == {"2330": "原名"}


def test_c2_market_field_missing_keeps_compat_and_matching_item_is_chosen():
    no_ex = item()
    del no_ex["ex"]
    assert fetch("2330.TW", {"msgArray": [no_ex]})[0]["match_price"] == 1000.0
    out, names, _ = fetch("2330.TW", {"msgArray": [item(c="2317", n="鴻海"), item()]})
    assert out["code"] == "2330" and "2317" not in names
    out, _, urls = fetch("6488.TWO", {"msgArray": [item(c="6488", ex="otc", n="環球晶")]})
    assert out["market"] == "otc" and "ex_ch=otc_6488.tw" in urls[0]


@pytest.mark.parametrize("ticker,code", [("0050.TW", "0050"), ("2887Z1.TW", "2887Z1"), ("2887z1.tw", "2887Z1"),
                                         (" 00632R.TW ", "00632R")])
def test_c2_leading_zero_and_suffix_codes(ticker, code):
    out, names, _ = fetch(ticker, {"msgArray": [item(c=code, n="示範")]})
    assert out["code"] == code and names[code] == "示範"
    assert fetch(ticker, {"msgArray": [item(c=code.lstrip("0") or "0")]})[0] is None or code[0] != "0"


@pytest.mark.parametrize("bad_name", [None, "", "   ", "\x07壞名", "名" * 65, 123])
def test_c2_bad_names_are_not_written(bad_name):
    out, names, _ = fetch("2330.TW", {"msgArray": [item(n=bad_name)]}, {"2330": "原名"})
    assert out is not None and out["name"] == "原名"
    assert names == {"2330": "原名"}
    assert "None" not in json.dumps(out, ensure_ascii=False)


@pytest.mark.parametrize("over,price,trade", [
    (dict(z="-"), 999.0, False),                                   # 買一回退
    (dict(z="-", b="-"), 1000.0, False),                           # 賣一回退
    (dict(z="-", b="", a="_"), 990.0, False),                      # 僅有昨收
    (dict(z="0.0000", b="", a=""), 990.0, False),
    (dict(z="nan", b="inf", a="-1"), 990.0, False),
    (dict(z="-5", b="", a=""), 990.0, False),
    (dict(z="-", b="", a="", y="-"), 0.0, False),                 # 全無：不可產生價格
    (dict(z="-", b="", a="", y="-3"), 0.0, False),                # 負昨收不可當參考價
])
def test_c2_reference_price_is_never_a_trade(over, price, trade):
    out, names, _ = fetch("2330.TW", {"msgArray": [item(**over)]})
    # v11.9.3 整合契約：非有限數、負價及無任何有效價格，整筆拒收，不快取。
    if price == 0 or over.get("z") in ("nan", "-5"):
        assert out is None and names == {}
        return
    assert out["match_price"] == price and out["is_trading"] is trade
    assert out["yesterday_close"] >= 0


@pytest.mark.parametrize("v,lots", [("-5", None), ("nan", None), ("inf", None), ("12.9", None), ("", 0), (None, 0)])
def test_c2_invalid_volume_is_not_negative(v, lots):
    out, names, _ = fetch("2330.TW", {"msgArray": [item(v=v)]})
    if lots is None:
        assert out is None and names == {}
        return
    assert out["lots"] == lots and out["volume"] == lots * 1000.0


def test_c2_quote_label_and_display_for_reference_price():
    out = fetch("2330.TW", {"msgArray": [item(z="-")]})[0]
    ns = _quote_ns()
    assert "參考價" in ns["twse_display_status"](out, tpe("2026-12-15T10:00:01"))


# C3 價量計算：以一般 Python 數字重算

def k_frame(closes, dtype=None, volume=None):
    n = len(closes)
    days = pd.bdate_range("2026-10-01", periods=n)
    closes_s = pd.Series(closes, dtype=dtype) if dtype else pd.Series(closes)
    return pd.DataFrame({
        "date": [d.strftime("%y/%m/%d") for d in days], "open": closes_s, "close": closes_s,
        "low": closes_s, "high": closes_s, "volume_lots": volume if volume is not None else [0] * n,
    })


ROLL_SERIES = [
    [10 + i for i in range(30)],            # 上漲
    [100 - 2 * i for i in range(30)],       # 下跌
    [50] * 30,                              # 平盤
    [10, 200, 3, 150, 7] * 6,               # 劇烈震盪
    [1.05, 1.15, 2.35, 9.99, 0.01] * 6,     # 小數精度（只配浮點型別）
]
ROLL_CASES = [(c, t) for c in ROLL_SERIES for t in (None, "uint8", "Int64", "Float64", "float32", "uint64")
              if t in (None, "Float64", "float32") or all(x == int(x) for x in c)]


@pytest.mark.parametrize("closes,dtype", ROLL_CASES)
def test_c3_rolloff_matches_plain_python(monkeypatch, closes, dtype):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))
    df = cr.price_frame(k_frame(closes, dtype))
    got = cr.rolloff(df, [2, 3, 5, 10, 20, 30, 31])
    assert [r["週期"] for r in got] == [2, 3, 5, 10, 20, 30]
    for r in got:
        seg = [float(c) for c in closes[-r["週期"]:]]
        if dtype == "float32":
            seg = [float(np.float32(c)) for c in seg]
        assert r["均價"] == pytest.approx(round(sum(seg) / len(seg), 3), abs=1e-3)
        assert r["扣抵價"] == pytest.approx(seg[0])
        assert r["收盤與扣抵價差"] == pytest.approx(round(seg[-1] - seg[0], 3), abs=1e-3)
        diff = seg[-1] - seg[0]
        assert (r["收盤與扣抵價差"] > 0) == (diff > 0) and (r["收盤與扣抵價差"] < 0) == (diff < 0)


def test_c3_price_frame_rejects_nullable_missing_and_duplicated_columns(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))
    base = k_frame([10, 11, 12], "Int64")
    na = base.copy()
    na.loc[1, "close"] = pd.NA
    with pytest.raises(ValueError):
        cr.price_frame(na)
    fna = k_frame([10.0, 11.0, 12.0], "Float64")
    fna.loc[2, "close"] = pd.NA
    with pytest.raises(ValueError):
        cr.price_frame(fna)
    dup = pd.concat([base, base[["close"]]], axis=1)
    with pytest.raises(ValueError):
        cr.price_frame(dup)
    dup_date = pd.concat([base, base[["date"]]], axis=1)
    with pytest.raises(ValueError):
        cr.price_frame(dup_date)
    zero_vol = k_frame([10, 11, 12], volume=[0, 0, 0])
    assert cr.price_frame(zero_vol).volume_lots.tolist() == [0, 0, 0]
    assert cr.rolloff(cr.price_frame(zero_vol), [5]) == []  # 缺樣本不補


@pytest.mark.parametrize("name,ok", [
    ("台積電", True), ("元大台灣50", True), ("聯發科-KY", True), ("凱基金ＡＢＣ", True), ("A B", True),
    ("=1+1", False), ("+1", False), ("-1", False), ("@x", False), ("\t=1", False), ("名\x00", False),
    ("名\u202e", False), ("\u200b", False), ("名\u2028稱", False), ("名\x85稱", False), ("名\x85", True), ("", False), (" ", False),
])
def test_c3_safe_name(name, ok):
    if ok:
        assert cr.safe_name(name) == name.strip() and cr.safe_name(name)
    else:
        with pytest.raises(ValueError):
            cr.safe_name(name)


def test_c3_parse_twse_units_and_valid_rows_kept():
    head = ["證券代號", "證券名稱", *cr.FIELDS]
    payload = {"stat": "OK", "date": "20261215", "fields": head, "data": [
        ["2330", "台積電", "1,000", "-2,000", "0", "-1,000"],
        ["0050", "元大台灣50", "5", "0", "0", "5"],
        ["2317", "\u202e鴻海", "1", "1", "1", "3"],
    ]}
    out = cr.parse_twse(payload, date(2026, 12, 15))
    assert set(out) == {"2330", "0050"}
    assert out["2330"]["外陸資"] == 1000 and out["2330"]["投信"] == -2000 and out["2330"]["三大法人"] == -1000


def test_c3_branch_report_direction_and_units():
    from decimal import Decimal
    rows = [("2026-12-15", "甲", 3000, 1000, Decimal(100)), ("2026-12-15", "乙", 1000, 3000, Decimal(100))]
    r = cr.branch_report(rows, 1, 5)
    by = {x["分點"]: x for x in r["rows"]}
    assert by["甲"]["淨買股數"] == 2000 and by["乙"]["淨買股數"] == -2000
    assert r["balanced"] and r["ratio"] == pytest.approx(50.0)
    assert sum(x["成交股數"] for x in r["distribution"]) == 4000
