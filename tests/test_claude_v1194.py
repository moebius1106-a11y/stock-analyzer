"""v11.9.4 review seeds. No network or credentials."""
from datetime import datetime, timezone, timedelta

import pandas as pd
import pytest

import stock_analysis_v117 as sa
from test_claude_v1193 import fetch, item

TZ = timezone(timedelta(hours=8))


@pytest.mark.parametrize("day,clock,expected", [
    ("20261216", "09:00:00", True),
    ("20261216", "13:30:00", True),
    ("20261216", "13:30:01", False),
    ("20261213", "11:30:10", False),
])
def test_dual_clock(day, clock, expected):
    q = dict(date_str=day, time=clock, match_price=60.25, is_trading=True)
    now = datetime.strptime(day, "%Y%m%d").replace(hour=18, tzinfo=TZ)
    assert sa.regular_trade(q, now) is expected
    assert sa.regular_trade(q, now.astimezone(timezone.utc)) is expected


@pytest.mark.parametrize("rows", [
    [item(), item(z="1001")],
    [item(v="17.1")],
    [item(ex="otc")],
])
def test_no_ambiguous_name_cache(rows):
    result, names, _ = fetch("2330.TW", {"msgArray": rows}, {"0050": "保留原值"})
    assert result is None and names == {"0050": "保留原值"}


@pytest.mark.parametrize("n,accepted", [(19, False), (20, True)])
def test_one_missing_row(n, accepted):
    df = pd.DataFrame(dict(Open=20.0, High=21.0, Low=19.0, Close=20.0, Volume=2000.0),
                      index=pd.date_range("2026-09-01", periods=n, freq="B"))
    df.loc[df.index[5], "Volume"] = float("nan")
    got = sa.checked_daily_frame(df)
    assert (got is not None) is accepted
    if accepted:
        assert len(got) == n - 1 and df.index[5] not in got.index


# ───────────── Claude v11.9.4 獨立案例（以上 9 項為種子對照，保留不改）─────────────
# 只用合成資料；不連網、不讀憑證、不碰帳本。
import ast
import math
from pathlib import Path

import numpy as np

import mobile_chip_hub as hub
from test_claude_v1193 import _quote_ns, _Resp, tpe

ROOT = Path(__file__).resolve().parents[1]
APP = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))


def _app_ns(*names, extra=None):
    nodes = []
    for n in APP.body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            n.decorator_list = []
            nodes.append(n)
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in names for t in n.targets):
            nodes.append(n)
    ns = {"pd": pd, "np": np, "math": math, "datetime": datetime, "TAIPEI_TZ": TZ,
          "GLOBAL_STOCK_NAMES": {}}
    ns.update(extra or {})
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), ns)
    return ns


# ── C1 價格、量、名稱互不污染：每一列獨立回應 ──

KEEP = {"0050": "保留原值", "2330.TW": "保留舊名"}


def run(rows, names=None):
    names = dict(KEEP if names is None else names)
    out, after, _ = fetch("2330.TW", {"msgArray": rows}, names)
    return out, after


@pytest.mark.parametrize("rows", [
    [item(c="2317", n="鴻海"), item()],                        # 多餘非目標列
    [item(c="2330", ex="otc", n="錯市場"), item()],             # 另一市場同代號
    [{k: v for k, v in item().items() if k != "ex"}],          # 缺 ex：舊格式相容
])
def test_c1_unique_match_accepted(rows):
    out, names = run(rows)
    assert out["code"] == "2330" and out["market"] == "tse" and out["name"] == "台積電"
    assert names["2330"] == "台積電" and names["0050"] == "保留原值"


@pytest.mark.parametrize("rows", [
    [item(), item()],                    # 重複匹配
    [item(ex="")],                       # 空 ex
    [item(ex=None)],
    [item(v="-5")],                      # 負成交量
    [item(v="3.5")],                     # 小數張數
    [item(z="-", b="", a="", y="")],     # 沒有任何有效價格
    [item(z="0", b="0_", a="0_", y="0")],
    [item(h="990.0000", l="1005.0000")],                  # 本版新增：最高低於最低
    [item(z="1010.0000", h="1005.0000", l="990.0000")],   # 本版新增：成交價在當日區間外
    [item(z="980.0000", h="1005.0000", l="990.0000")],
])
def test_c1_rejected_quote_leaves_name_table(rows):
    out, names = run(rows)
    assert out is None and names == KEEP


@pytest.mark.parametrize("bad", [
    "台\ud800積電",      # 孤立代理字元：寫進 HTML／JSON 時會編碼失敗
    "台積電",      # 私用區
    "台積電\U0010ffff",  # 非字元
    "͸",           # 未指派
])
def test_c1_untrusted_name_not_cached(bad):
    out, names = run([item(n=bad)])
    assert out is not None and out["name"] == "2330"     # 不採用可疑名稱，也不寫入名稱表
    assert names == KEEP


def test_c1_fallback_order_and_book_slots():
    out, _ = run([item(z="-", b="_998.0000_997.0000_", g="_20_30_", a="1001.0000_", f="6_")])
    assert out["match_price"] == 1001.0 and out["is_trading"] is False   # 買一空位 → 賣一
    assert out["bid_prices"] == [0, 998.0, 997.0] and out["bid_vols"] == [0, 20, 30]
    out, _ = run([item(z="-", b="", a="", g="", f="")])
    assert out["match_price"] == 990.0 and out["is_trading"] is False    # → 昨收
    out, _ = run([item(z="-", b="999.0000_", a="1001.0000_")])
    assert out["match_price"] == 999.0                                     # 買一優先


def test_c1_display_status_reads_each_quote_alone():
    ns = _quote_ns()
    show = ns["twse_display_status"]
    now = tpe("2026-12-15T10:00:01")
    a = dict(date_str="20261215", time="09:59:00", is_trading=True)
    b = dict(date_str="20261215", time="09:59:00", is_trading=False)
    assert "盤中即時撮合" in show(a, now)
    assert "參考價" in show(b, now) and "盤中即時撮合" not in show(b, now)
    assert "盤中即時撮合" in show(a, now)                                  # b 不影響 a


# ── C2 暖機、日界線、日 K 檢查與末根更新 ──

def _ref_wilder(x, n, start):
    out = [None] * len(x)
    cur = sum(x[start:start + n]) / n
    out[start + n - 1] = cur
    for i in range(start + n, len(x)):
        cur = (cur * (n - 1) + x[i]) / n
        out[i] = cur
    return out


def _ref_ema(x, n):
    out, k = [None] * len(x), 2 / (n + 1)
    cur = sum(x[:n]) / n
    out[n - 1] = cur
    for i in range(n, len(x)):
        cur = x[i] * k + cur * (1 - k)
        out[i] = cur
    return out


def _bars(n=60, seed=3):
    rng = np.random.default_rng(seed)
    c = list(100 * np.exp(np.cumsum(rng.normal(0, 0.02, n))))
    return [dict(open=v * 0.998, high=v * 1.01, low=v * 0.99, close=v, volume=1000.0) for v in c]


def test_c2_warmup_rows_match_independent_formula():
    bars = _bars()
    s = sa.compute_series(bars)
    c = [b["close"] for b in bars]
    d = [0.0] + [c[i] - c[i - 1] for i in range(1, len(c))]
    ag = _ref_wilder([max(x, 0) for x in d], 14, 1)
    al = _ref_wilder([max(-x, 0) for x in d], 14, 1)
    tr = [0.0] + [max(bars[i]["high"] - bars[i]["low"], abs(bars[i]["high"] - c[i - 1]),
                      abs(bars[i]["low"] - c[i - 1])) for i in range(1, len(c))]
    atr = _ref_wilder(tr, 14, 1)
    dif = [a - b if a is not None and b is not None else None
           for a, b in zip(_ref_ema(c, 12), _ref_ema(c, 26))]
    sig = [None] * 25 + _ref_ema(dif[25:], 9)
    assert s["rsi"][13] is None and s["atr"][13] is None
    assert s["rsi"][14] == pytest.approx(100 - 100 / (1 + ag[14] / al[14]), abs=1e-9)   # 第 15 根
    assert s["atr"][14] == pytest.approx(atr[14], abs=1e-9)
    assert s["macd"][24] is None and s["macd"][25] == pytest.approx(dif[25], abs=1e-9)  # 第 26 根
    assert s["macd_sig"][32] is None and s["macd_sig"][33] == pytest.approx(sig[33], abs=1e-9)  # 第 34 根
    for i in range(34, len(c)):
        assert s["rsi"][i] == pytest.approx(100 - 100 / (1 + ag[i] / al[i]), abs=1e-9)
        assert s["macd_hist"][i] == pytest.approx(dif[i] - sig[i], abs=1e-9)


def test_c2_zero_volatility():
    bars = [dict(open=50.0, high=50.0, low=50.0, close=50.0, volume=0.0)] * 40
    s = sa.compute_series(bars)
    assert s["rsi"][14] == 50.0 and s["atr"][14] == 0.0
    assert s["macd"][25] == 0.0 and s["macd_sig"][33] == 0.0


@pytest.mark.parametrize("utc,day,tick,expected", [
    ("2026-12-15T15:59:59+00:00", "20261215", "13:30:00", True),   # 台北 23:59:59
    ("2026-12-15T16:00:00+00:00", "20261215", "13:30:00", False),  # 台北跨日
    ("2026-12-16T01:00:00+00:00", "20261216", "09:00:00", True),
    ("2026-12-16T00:59:59+00:00", "20261216", "09:00:00", False),  # 早於成交時刻
])
def test_c2_taipei_day_boundary(utc, day, tick, expected):
    q = dict(date_str=day, time=tick, match_price=60.0, is_trading=True)
    now = datetime.fromisoformat(utc)
    assert sa.regular_trade(q, now) is expected
    assert sa.regular_trade(q, now.astimezone(TZ).replace(tzinfo=None)) is expected


def _frame(n=40, start="2026-10-01"):
    idx = pd.date_range(start, periods=n, freq="B", tz=TZ)
    return pd.DataFrame(dict(Open=20.0, High=21.0, Low=19.0, Close=20.0, Volume=2000.0), index=idx)


@pytest.mark.parametrize("edit,ok", [
    ("none", True),
    ("nan2", True), ("nan3", False), ("inf", False), ("ninf", False),
    ("dupday", False), ("dupcol", False), ("unsorted", False),
])
def test_c2_checked_daily_frame_edges(edit, ok):
    df = _frame()
    if edit == "nan2":
        df.iloc[[3, 9], 3] = np.nan                       # 2/40 = 5%
    elif edit == "nan3":
        df.iloc[[3, 9, 12], 3] = np.nan                   # 7.5%
    elif edit == "inf":
        df.iloc[5, 1] = np.inf
    elif edit == "ninf":
        df.iloc[5, 4] = -np.inf
    elif edit == "dupday":
        df.index = df.index[:-1].append(pd.DatetimeIndex([df.index[-2] + pd.Timedelta(hours=13)]))
    elif edit == "dupcol":
        df = pd.concat([df, df[["Close"]]], axis=1)
    elif edit == "unsorted":
        df = df.iloc[::-1]
    assert (sa.checked_daily_frame(df) is not None) is ok


class _Ticker:
    def __init__(self, df):
        self.df = df

    def history(self, period="1y", auto_adjust=True, **kw):
        assert auto_adjust is False
        return self.df.copy()


def _calc(df, live, now):
    class YF:
        @staticmethod
        def Ticker(t):
            return _Ticker(df)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now

    ns = _app_ns("fetch_and_calc", "wilder_smooth",
                 extra={"yf": YF, "datetime": Clock, "fetch_twse_realtime": lambda t: live})
    return ns["fetch_and_calc"]("2330.TW")


def _hist(last="2026-12-14", n=60):
    idx = pd.date_range(end=last, periods=n, freq="B", tz=TZ)
    c = np.linspace(90, 100, n)
    return pd.DataFrame(dict(Open=c, High=c + 1, Low=c - 1, Close=c, Volume=5_000_000.0), index=idx)


def _live(**over):
    base = dict(code="2330", market="tse", date_str="20261215", time="10:00:00", is_trading=True,
                match_price=101.5, open=100.5, high=102.0, low=100.0, volume=3_000_000)
    base.update(over)
    return base


NOW = tpe("2026-12-15T10:00:05")


def test_c2_next_day_adds_one_bar_from_quote():
    df = _calc(_hist(), _live(), NOW)
    assert len(df) == 61 and df.index[-1].date().isoformat() == "2026-12-15"
    assert list(df.iloc[-1][["Open", "High", "Low", "Close", "Volume"]]) == [100.5, 102.0, 100.0, 101.5, 3_000_000]


def test_c2_same_day_updates_last_bar_only():
    h = _hist(last="2026-12-15")
    h.iloc[-1] = [100.0, 101.0, 99.5, 100.2, 2_000_000.0]
    before = h.iloc[:-1].copy()
    df = _calc(h, _live(), NOW)
    assert len(df) == 60
    pd.testing.assert_frame_equal(df.iloc[:-1][before.columns], before, check_freq=False)
    assert list(df.iloc[-1][["Open", "High", "Low", "Close", "Volume"]]) == [100.0, 102.0, 99.5, 101.5, 3_000_000]


def test_c2_smaller_cumulative_volume_not_written_back():
    h = _hist(last="2026-12-15")
    h.iloc[-1, 4] = 4_000_000.0
    df = _calc(h, _live(volume=3_000_000), NOW)
    assert df.iloc[-1]["Volume"] == 4_000_000.0


@pytest.mark.parametrize("bad", [
    dict(high=99.0, low=103.0),          # 區間倒置
    dict(open=float("nan")),
    dict(high=float("inf")),
])
def test_c2_bad_snapshot_keeps_confirmed_history(bad):
    h = _hist()
    df = _calc(h, _live(**bad), NOW)
    assert df is not None and len(df) == 60 and df.index[-1] == h.index[-1]
    assert df["Close"].iloc[-1] == h["Close"].iloc[-1]


def test_c2_reference_or_offday_quote_never_touches_history():
    h = _hist()
    for live in (_live(is_trading=False), _live(date_str="20261214"), _live(time="13:30:01")):
        df = _calc(h, live, NOW)
        assert len(df) == 60 and df["Close"].iloc[-1] == h["Close"].iloc[-1]


# ── C3 來源說明與模型隔離 ──

def _consensus(info):
    ns = _app_ns("fetch_analyst_consensus", "ANALYST_SOURCE",
                 extra={"fetch_yf_shared_info": lambda t: info,
                        "safe_float": lambda v, d=0.0: d if v is None or (isinstance(v, float) and not math.isfinite(v)) else float(v)})
    return ns["fetch_analyst_consensus"]("2330.TW")


@pytest.mark.parametrize("info,label,has", [
    ({}, "暫無", False),
    ({"recommendationKey": "buy", "numberOfAnalystOpinions": 8, "_desk_fetched_at": "2026-12-15 09:00"}, "Buy", True),
    ({"recommendationKey": "sell", "numberOfAnalystOpinions": 3}, "Sell", True),
    ({"recommendationKey": "strong_sell", "numberOfAnalystOpinions": 4}, "待核對", True),  # 有覆蓋卻是未知類別
    ({"targetMeanPrice": 1200.0}, "暫無", True),                                         # 只有目標價，無評等
])
def test_c3_consensus_labels(info, label, has):
    got = _consensus(info)
    assert label in got["rec_label"] and got["has_data"] is has
    assert got["fetched_at"] == info.get("_desk_fetched_at", "")


def test_c3_note_separates_fetch_time_from_report_date():
    ns = _app_ns("analyst_note", "ANALYST_SOURCE")
    note = ns["analyst_note"]({"fetched_at": "2026-12-15 09:00"})
    assert "本站擷取時間：2026-12-15 09:00" in note and "未提供個別報告日期" in note
    assert "★待核對" in ns["analyst_note"]({"fetched_at": ""})


def test_c3_model_wording_has_no_guarantee():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    for banned in ("保證獲利", "保證損失", "最大損失保證", "保證停損"):
        assert banned not in src


# ── 行動版交叉抽查：同一筆快取在四個時間重繪 ──

@pytest.mark.parametrize("clock,trade_ok,label", [
    ("2026-12-15T13:29:59", True, "盤中即時撮合"),
    ("2026-12-15T13:30:00", True, "今日盤後結算"),
    ("2026-12-15T20:49:27", True, "今日盤後結算"),
    ("2026-12-16T09:30:00", False, "歷史報價"),
])
def test_mobile_repaint_same_cache(clock, trade_ok, label):
    cache = dict(code="2330", market="tse", date_str="20261215", time="13:29:00",
                 is_trading=True, match_price=1001.0)
    history = pd.DataFrame({"date": ["26/12/14", "26/12/15"], "close": [990.0, 995.0]})
    now = tpe(clock)
    show = _quote_ns(now)["twse_display_status"]
    assert label in show(cache, now)
    assert sa.regular_trade(cache, now) is trade_ok
    assert hub._live_price_for_last_bar(history, cache) == 1001.0   # 只比對報價日與末根日
    # 隔日：regular_trade 為 False，行動版會清掉分時增量並不覆蓋末根（見 render 的守門條件）


def test_c2_utc_index_uses_taipei_day():
    h = _hist(last="2026-12-15")
    h.iloc[-1] = [100.0, 101.0, 99.5, 100.2, 2_000_000.0]
    h.index = h.index.tz_convert("UTC")          # 12/15 00:00 台北 = 12/14 16:00 UTC
    df = _calc(h, _live(), NOW)
    assert len(df) == 60 and df["Close"].iloc[-1] == 101.5
