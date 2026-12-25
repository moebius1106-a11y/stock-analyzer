"""R13.6 即時外電法說情報視覺化 ＋ 動態 Plotly 均線／VIX 儀表單元測試。離線。"""
from __future__ import annotations

from datetime import datetime, timezone
import numpy as np
import pandas as pd

from desk_ui import news_hub as nh


def test_parse_freshness_and_classify_article():
    now = datetime(2026, 12, 24, 5, 0, tzinfo=timezone.utc)
    lbl, hot = nh.parse_freshness("Thu, 24 Dec 2026 04:45:00 GMT", now=now)
    assert lbl == "15 分鐘前" and hot is True

    old_lbl, old_hot = nh.parse_freshness("Wed, 23 Dec 2026 02:00:00 GMT", now=now)
    assert old_lbl == "昨日" and old_hot is False

    c1 = nh.classify_article(
        {"title": "台積電 AI 需求強勁創高，外資連續買超", "source": "Bloomberg", "link": "https://example.com/1", "published_rfc": "Thu, 24 Dec 2026 04:50:00 GMT"},
        now=now,
    )
    assert c1["topic"] == "AI・半導體" and c1["tone"] == "bull" and c1["is_hot"] is True

    c2 = nh.classify_article(
        {"title": "聯準會通膨升溫引發關稅警戒，美債殖利率承壓", "source": "Reuters", "link": "https://example.com/2"},
        now=now,
    )
    assert c2["topic"] == "總經・利率" and c2["tone"] == "risk"


def test_news_pulse_and_card_html_light_and_dark():
    now = datetime(2026, 12, 24, 5, 0, tzinfo=timezone.utc)
    sample = [
        {"title": "台積電 CoWoS 擴產亮眼", "source": "Bloomberg", "link": "https://example.com/a", "published_rfc": "Thu, 24 Dec 2026 04:40:00 GMT"},
        {"title": "聯準會關稅風險承壓", "source": "Reuters", "link": "https://example.com/b", "published_rfc": "Thu, 24 Dec 2026 01:00:00 GMT"},
        {"title": "台股今日法說會焦點整理", "source": "經濟日報", "link": "https://example.com/c"},
    ]
    for dark in (False, True):
        pulse = nh.news_pulse_html(sample, "彭博社", dark=dark, now=now)
        assert "nh-pulse" in pulse and "偏多焦點 1" in pulse and "警戒留意 1" in pulse and "AI・半導體" in pulse
        empty = nh.news_pulse_html([], dark=dark)
        assert "★待核對" in empty
        card = nh.news_card_html(sample[0], 1, dark=dark, now=now)
        assert "nh-card" in card and "cl-enter" in card and "白話連動" in card and "animation-delay:45ms" in card


def test_earnings_timeline_and_vix_visual_panel():
    calls = [{"公司": "台積電 (2330)", "重要性": "極高・全市場風向球", "期間": "1/4/7/10 月中旬", "重點觀測": "資本支出與毛利率"}]
    for dark in (False, True):
        ec = nh.earnings_timeline_html(calls, dark=dark)
        assert "nh-ec-grid" in ec and "台積電 (2330)" in ec
        assert "★待核對" in nh.earnings_timeline_html([], dark=dark)

        v_ok = nh.vix_visual_panel_html({"has_data": True, "vix_price": 16.4, "vix_pct": 28.5, "vix_ma20": 17.1, "status": "平靜安全"}, "12/23", False, dark=dark)
        assert "16.40" in v_ok and "28.5%" in v_ok and "cl-needle" in v_ok
        v_na = nh.vix_visual_panel_html({"has_data": False}, dark=dark)
        assert "★待核對" in v_na


def test_plotly_ma_chart_fig_handles_valid_and_empty_data():
    idx = pd.date_range("2026-10-01", periods=40, freq="B")
    df = pd.DataFrame({"Close": np.linspace(100, 120, 40), "MA5": np.linspace(99, 119, 40), "MA20": np.linspace(98, 115, 40)}, index=idx)
    for dark in (False, True):
        fig = nh.plotly_ma_chart_fig(df, ["Close", "MA5", "MA20"], title="測試走勢", dark=dark)
        assert fig is not None and len(fig.data) == 3
    assert nh.plotly_ma_chart_fig(pd.DataFrame(), ["Close"]) is None
    assert nh.REFRESH_REVISION == "11120-r154"
