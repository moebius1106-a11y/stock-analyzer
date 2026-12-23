"""R12.9：美股三大指數最後交易日不同時，隔夜分數標★待核對，不混算。合成資料、不連網。"""
from datetime import datetime, timezone

import pandas as pd
import pytest

import stock_analysis_v117 as sa
from desk_ui import us_market as um

IND = "半導體/電子/科技"
NOW = datetime(2026, 12, 23, 8, 15, tzinfo=timezone.utc)
CLOSE = datetime(2026, 12, 22, 21, 0, 2, tzinfo=timezone.utc).timestamp()
OLD = datetime(2026, 12, 21, 21, 0, 0, tzinfo=timezone.utc).timestamp()


@pytest.fixture
def feed(monkeypatch):
    """fail：抓取失敗；slow：報價與日線都停在 12/21；其餘 12/22 日線是空值、但報價已有收盤。"""
    state = {"slow": set(), "fail": set()}
    days = [d for d in pd.bdate_range("2025-10-01", "2026-12-22") if um.is_trading_day(d.date()) or d.year == 2025]

    class T:
        def __init__(self, sym):
            self.sym = sym

        def history(self, **k):
            if self.sym in state["fail"]:
                raise RuntimeError("offline")
            c = [100 + i * .1 for i in range(len(days) - 1)] + [None]
            ix = pd.DatetimeIndex(days).tz_localize("America/New_York")
            return pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0}, index=ix).astype(float)

        def get_history_metadata(self):
            slow = self.sym in state["slow"]
            return {"symbol": self.sym, "regularMarketPrice": 131.0, "regularMarketTime": OLD if slow else CLOSE}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

    monkeypatch.setattr(sa, "yf", type("Y", (), {"Ticker": T}))
    monkeypatch.setattr(sa, "datetime", Clock)
    return state


def test_same_day_is_scored_and_dated(feed):
    score, vix = sa._fetch_overnight_and_vix(IND, True, True)
    assert score is not None and vix is not None
    d = sa._us_index_details(IND)
    assert len(d) == 3 and all(x.endswith("〔12/22 收盤〕") for x in d)


@pytest.mark.parametrize("slow", [{"^GSPC"}, {"^NDX", "^SOX"}])
def test_mixed_dates_are_pending(feed, slow):
    feed["slow"] |= slow
    score, vix = sa._fetch_overnight_and_vix(IND, True, True)
    assert score is None and vix is not None          # VIX 不受影響
    d = sa._us_index_details(IND)
    assert sum("〔12/21 收盤〕" in x for x in d) == len(slow) and "★待核對" in d[-1] and len(d) == 4


def test_all_one_day_behind_still_scored(feed):
    feed["slow"] |= {"^GSPC", "^NDX", "^SOX"}
    assert sa._fetch_overnight_and_vix(IND, True, False)[0] is not None
    assert all(x.endswith("〔12/21 收盤〕") for x in sa._us_index_details(IND))


def test_missing_index_is_pending_without_date_warning(feed):
    feed["fail"].add("^GSPC")
    assert sa._fetch_overnight_and_vix(IND, True, False) == (None, None)
    d = sa._us_index_details(IND)
    assert len(d) == 3 and sum("收盤〕" in x for x in d) == 2
