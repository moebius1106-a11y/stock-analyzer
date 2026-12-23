"""R12.8：進出場與量能確認門檻，依 2026/12/23 與外部站逐檔核對的結果校正。合成資料、不連網。"""
import pytest

from desk_ui import external_score as xs


def _s(close=105.0, prev=100.0, low=101.0, high=None, open_=None, top=110.0, vol=1.0, ma20=90.0, ma60=80.0):
    n = 80
    c = [95.0] * (n - 2) + [prev, close]
    h = [96.0] * (n - 6) + [top] + [100.0] * 4 + [high or max(close, open_ or 0)]
    v = [100.0] * (n - 1)
    x = vol * sum(v[-19:]) / (20 - vol)            # 讓「當日量 ÷ 含當日的 20 日均量」剛好等於 vol
    return {"close": c, "open": [95.0] * (n - 1) + [open_ or prev], "high": h, "low": [90.0] * (n - 1) + [low],
            "volume": v + [x], "sma20": [ma20] * n, "sma60": [ma60] * n}


def _hit(name, **k):
    r = xs.entry_exit(_s(**k))
    return next(x["triggered"] for x in r["entry"] + r["exit"] if x["name"] == name)


@pytest.mark.parametrize("k,want", [
    (dict(low=110.0), True), (dict(low=110.5, close=115.0), False),       # 整天都在前高之上：沒有回檔
    (dict(low=85.0), True),                                               # 拉回很深但收盤守住月線
    (dict(close=99.0), False),                                            # 沒有收高
    (dict(ma20=79.0), False), (dict(ma20=106.0), False),                  # 月線在季線下、收盤在月線下
    (dict(prev=110.0, close=118.0, low=108.0), True),                     # 前一日就收在前高
])
def test_pullback(k, want):
    assert _hit("回檔支撐反彈", **k) is want


@pytest.mark.parametrize("k,want", [
    (dict(close=100.28, vol=4.1), True), (dict(close=100.53, vol=2.7), False), (dict(close=97.0, vol=3.0), True),
    (dict(close=100.28, vol=1.9), False),
    (dict(close=100.28, high=130.0, vol=4.1), True),                      # 盤中創高但收盤沒過前高，仍算未創新高
    (dict(prev=120.0, close=120.2, vol=3.0), False),                      # 收盤已過前高
    (dict(open_=106.0, close=100.6, vol=1.6), True),                      # 放量長黑不變
])
def test_climax(k, want):
    assert _hit("爆量不漲或長黑K", **k) is want


@pytest.mark.parametrize("ratio,ok", [(1.145, True), (1.264, False), (0.8, True)])
def test_fake_breakdown_volume(ratio, ok):
    c = [100 + i * .5 for i in range(39)] + [112.0]                       # 月線上升、當日跌破
    v = [100.0] * 39
    g = xs.granville(c, v + [ratio * 1900 / (20 - ratio)], 20, 8.0)
    assert abs(g["vol_ratio"] - ratio) < 1e-9 and 2 in g["hits"] and (2 in g["volume_ok"]) is ok


def test_missing_low_is_pending():
    s = _s()
    s["low"][-1] = None
    assert all(x["note"] == "★待核對" for x in xs.entry_exit(s)["entry"])
