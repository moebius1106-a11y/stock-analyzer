"""Claude 直接修改版：行動版 K 線不得用參考價或他日報價改寫最後一根。合成資料、離線。"""
import base64
import json
import struct

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import mobile_chip_hub as hub


def hist(last="26/12/14"):
    return pd.DataFrame({"date": ["26/12/10", "26/12/11", last], "open": [100.0, 101, 102],
                         "high": [101.0, 102, 103], "low": [99.0, 100, 101], "close": [100.0, 101, 102],
                         "volume_lots": [10, 10, 10]})


def live(day="20261214", trade=True, px=88.0):
    return {"date_str": day, "is_trading": trade, "match_price": px}


@pytest.mark.parametrize("df,quote,expected", [
    (hist(), live(), 88.0),                                   # 同日實際成交：可覆蓋
    (hist(), live(day="20261215"), None),                     # 報價是今天、K 棒停在昨天：不可改寫昨天
    (hist(), live(trade=False), None),                        # 參考價
    (hist(), live(px=0.0), None),
    (hist(), None, None),
    (hist(), live(day=""), None),
    (hist(last="bad"), live(), None),
    (hist().assign(date=pd.to_datetime(["2026-12-10", "2026-12-11", "2026-12-14"])), live(), 88.0),
    (hist().iloc[:0], live(), None),
])
def test_live_price_gate(df, quote, expected):
    assert hub._live_price_for_last_bar(df, quote) == expected


def _closes(at):
    spec = json.loads(at.get("plotly_chart")[0].proto.spec)
    c = next(t for t in spec["data"] if t.get("type") == "candlestick")["close"]
    return list(struct.unpack(f"<{len(base64.b64decode(c['bdata'])) // 8}d", base64.b64decode(c["bdata"])))


@pytest.mark.parametrize("quote,last_close", [(live(day="20261215"), 102.0), (live(trade=False), 102.0), (live(), 88.0)])
def test_chart_keeps_previous_day_bar(quote, last_close):
    script = (
        "import pandas as pd, mobile_chip_hub as h\n"
        "df = pd.DataFrame({'date': pd.to_datetime(['2026-12-10','2026-12-11','2026-12-14']), 'open': [100.0,101,102],"
        " 'high': [101.0,102,103], 'low': [99.0,100,101], 'close': [100.0,101,102], 'volume_lots': [10,10,10]})\n"
        f"h._render_aligned_chip_chart(df, None, h._live_price_for_last_bar(df, {quote!r}), key_prefix='t')\n"
    )
    at = AppTest.from_string(script, default_timeout=30).run()
    assert not at.exception
    assert _closes(at)[-1] == last_close
