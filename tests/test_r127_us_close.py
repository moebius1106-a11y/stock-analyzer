"""R12.7：Yahoo 美股日線缺最近一場時，以同一來源的正規盤收盤價補上。合成資料、不連網。"""
import pickle
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import stock_analysis_v117 as sa

U = lambda *a: datetime(*a, tzinfo=timezone.utc)
NOW = U(2026, 12, 23, 7, 40)            # 台灣 15:40，12/22 美股已收盤


def _f(days=("2026-12-18", "2026-12-21"), closes=(355.06, 358.04)):
    ix = pd.DatetimeIndex(days).tz_localize("America/New_York")
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": 1.0}, index=ix)


class T:
    def __init__(self, px=347.09, ts=U(2026, 12, 22, 21, 0, 2).timestamp(), sym="TSM"):
        self.m = {"symbol": sym, "regularMarketPrice": px, "regularMarketTime": ts}

    def get_history_metadata(self):
        return self.m


M = lambda **k: sa.us_close_meta(T(**k))


@pytest.mark.parametrize("frame", [_f(), _f(("2026-12-18", "2026-12-21", "2026-12-22"), (355.06, 358.04, np.nan))])
def test_missing_or_null_session_is_filled(frame):
    g = sa.fill_us_close(frame, M(), NOW)
    assert [str(i.date()) for i in g.index][-2:] == ["2026-12-21", "2026-12-22"] and len(g) == 3
    assert g["Close"].iloc[-1] == 347.09 and np.isnan(g["Open"].iloc[-1])          # 只補收盤，不推算開高低
    assert round((g["Close"].iloc[-1] / g["Close"].iloc[-2] - 1) * 100, 2) == -3.06


def test_timestamp_metadata_also_works():
    assert M(ts=pd.Timestamp("2026-12-22 16:00:02", tz="America/New_York"))["at"] == M()["at"].replace(microsecond=0)


@pytest.mark.parametrize("meta,now,frame", [
    (dict(ts=U(2026, 12, 22, 20, 59).timestamp()), NOW, _f()),                      # 收盤前的價格
    (dict(), U(2026, 12, 22, 21, 5), _f()),                                          # 剛收盤，尚未定案
    (dict(ts=U(2026, 12, 23, 7, 30).timestamp()), NOW, _f()),                        # 夜盤時間的價格
    (dict(), U(2026, 12, 23, 21, 30), _f()),                                         # 又過了一場，不是最近一場
    (dict(), NOW, _f(("2026-12-17", "2026-12-18"), (357.0, 355.0))),                 # 中間還缺 12/21
    (dict(sym="NQ=F"), NOW, _f()),
    (dict(px=float("nan")), NOW, _f()), (dict(px=0), NOW, _f()), (dict(ts=None), NOW, _f()),
])
def test_not_filled(meta, now, frame):
    pd.testing.assert_frame_equal(sa.fill_us_close(frame, M(**meta), now), frame)


def test_existing_close_is_never_replaced():
    f = _f(("2026-12-18", "2026-12-21", "2026-12-22"), (355.06, 358.04, 340.0))
    assert sa.fill_us_close(f, M(), NOW)["Close"].iloc[-1] == 340.0
    assert sa.fill_us_close(None, M(), NOW) is None


def test_early_close_day():
    f = _f(("2026-12-22", "2026-12-23"), (347.0, 350.0))
    m = M(px=351.0, ts=U(2026, 12, 24, 18, 0, 1).timestamp())
    assert sa.fill_us_close(f, m, U(2026, 12, 25, 1))["Close"].iloc[-1] == 351.0


def test_attrs_survive_cache_and_header_uses_it():
    f = _f()
    f.attrs["us_close"] = M()
    assert pickle.loads(pickle.dumps(f)).attrs["us_close"]["price"] == 347.09
    app = (Path(sa.__file__).parent / "app.py").read_text(encoding="utf8")
    assert 'df.attrs["us_close"] = us_close_meta(obj)' in app and "df_tsm, df_sox = (fill_us_close(" in app
