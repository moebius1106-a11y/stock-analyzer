"""R13.0：VIX 標示收盤日期，資料落後時提醒。合成資料、不連網。"""
from datetime import datetime, timezone

import pytest

import stock_analysis_v117 as sa
from desk_ui import us_market as um
from tests.test_r124_wave3 import bars, page, vix
from tests.test_r129_overnight_dates import IND, feed  # noqa: F401

U = lambda *a: datetime(*a, tzinfo=timezone.utc)


@pytest.mark.parametrize("day,now,lag", [
    ("2026-12-22", U(2026, 12, 23, 8), 0), ("2026-12-21", U(2026, 12, 23, 8), 1), ("2026-12-18", U(2026, 12, 23, 8), 2),
    ("2026-12-22", U(2026, 12, 23, 21, 10), 0), ("2026-12-22", U(2026, 12, 23, 21, 20), 1),      # 收盤後 20 分鐘才算
    ("2026-12-24", U(2026, 12, 28, 8), 0),                                                        # 聖誕節＋週末不算落後
    ("2026-12-23", U(2026, 12, 24, 18, 30), 1),                                                   # 提早收盤日
    ("2026-07-02", U(2026, 7, 6, 12), 0),
    ("", U(2026, 12, 23, 8), None), (None, U(2026, 12, 23, 8), None), ("bad", U(2026, 12, 23, 8), None),
    ("2026-12-24", U(2026, 12, 23, 8), None), ("2025-12-30", U(2026, 1, 5, 8), None),
])
def test_close_lag(day, now, lag):
    assert um.close_lag(day, now) == lag


def test_close_note():
    now = U(2026, 12, 23, 8)
    assert um.close_note("2026-12-22", now) == ("12/22 收盤", False)
    assert um.close_note("2026-12-21", now) == ("12/21 收盤・資料慢 1 個交易日", True)
    assert um.close_note(None, now) == ("", False)


def test_fetch_carries_vix_date(feed):  # noqa: F811
    assert sa._fetch_overnight_and_vix(IND, False, True)[1]["date"] == "2026-12-22"
    feed["slow"].add("^VIX")
    assert sa._fetch_overnight_and_vix(IND, False, True)[1]["date"] == "2026-12-21"
    assert sa._fetch_overnight_and_vix(IND, True, False)[1] is None


@pytest.mark.parametrize("late", [True, False])
def test_page_shows_date_and_warning(monkeypatch, late):
    note = ("12/21 收盤・資料慢 1 個交易日", True) if late else ("12/22 收盤", False)
    monkeypatch.setattr(um, "close_note", lambda *a: note)
    at, t = page(monkeypatch, bars(), ov=(1.0, dict(vix("normal"), date="2026-12-21")))
    m = next(x for x in at.metric if x.label == "VIX 風險狀態")
    assert m.delta == note[0] and f"〔{note[0]}〕" in t
    assert ("沿用這個舊數值" in t) is late


def test_page_without_vix_date_still_renders(monkeypatch):
    at, t = page(monkeypatch, bars(), ov=(1.0, vix("normal")))
    assert "沿用這個舊數值" not in t and "〔〕" not in t
