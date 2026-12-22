"""R5.1：戰報自動補齊被流量閘門延後的證交所批次、熱力磚動態、走勢線描繪。離線、合成資料。"""
from __future__ import annotations

import re
from pathlib import Path

from desk_ui import motion as lm
from tests.test_mis_gate_r4 import ROW, _fresh_ns, _Resp

ROOT = Path(__file__).resolve().parents[1]
CODES = ("2330", "2317", "2454", "2382", "2308", "2303")
ROWS = {c: dict(ROW, c=c, n=f"股{c}") for c in CODES}


def _payload(url):
    codes = [c.split("_")[1].split(".")[0] for c in url.split("ex_ch=")[1].split("&")[0].split("|")]
    return _Resp({"msgArray": [ROWS[c] for c in codes if c in ROWS]})


def test_quota_deferral_is_reported_and_next_round_requests_only_missing():
    import market_live
    ns, log = _fresh_ns(_payload)
    tickers = [f"{c}.TW" for c in CODES]
    first = ns["fetch_twse_realtime_batch"](tickers, chunk=1)
    status = ns["fetch_twse_realtime_batch"].last_status
    assert len(log) <= 3                                   # 不超過證交所每 5 秒 3 個請求
    assert status["deferred_batches"] >= 1
    assert status["deferred_batches"] == status["failed_batches"] == len(CODES) - len(first)
    market_live.MIS_GATE.reset()                           # 模擬額度恢復
    sent = len(log)
    second = ns["fetch_twse_realtime_batch"](tickers, chunk=6)
    assert set(second) == set(tickers)
    assert len(log) == sent + 1
    asked = log[-1].split("ex_ch=")[1]
    assert all(c not in asked for c in (t.split(".")[0] for t in first))
    assert ns["fetch_twse_realtime_batch"].last_status["deferred_batches"] == 0


def test_transport_failure_is_not_counted_as_deferred():
    import requests
    def boom(url):
        raise requests.ConnectionError("connection reset by peer")
    ns, _ = _fresh_ns(boom)
    ns["fetch_twse_realtime_batch"](["2330.TW", "2317.TW"], chunk=1)
    st = ns["fetch_twse_realtime_batch"].last_status
    assert st["failed_batches"] == 2 and st["deferred_batches"] == 0


def test_fill_progress_bar_is_accessible_and_clamped():
    import daily_warroom_report as wr
    s = {}
    html = wr.fill_progress_html(s, 30, 66, 1)
    assert 'role="progressbar"' in html and 'aria-valuenow="30"' in html and 'aria-valuemax="66"' in html
    assert "transform:scaleX(0.4545)" in html and "第 1 輪" in html
    nxt = wr.fill_progress_html(s, 66, 66, 2)
    assert "scaleX(1.0000)" in nxt and "lm-up-b" in nxt     # 數字滾動
    assert "scaleX(1.0000)" in wr.fill_progress_html({}, 99, 66, 1)
    assert "scaleX(0.0000)" in wr.fill_progress_html({}, 0, 0, 1)


def test_report_wires_bounded_auto_fill():
    src = (ROOT / "daily_warroom_report.py").read_text(encoding="utf8")
    import daily_warroom_report as wr
    assert wr.FILL_TRIES == 3 and wr.FILL_EVERY == 4
    assert 'filling = bool(deferred and not gate.get("cooling") and fill["tries"] < FILL_TRIES)' in src
    assert 'if filling:\n                pass' in src.replace('\r', '')
    assert "_cached_live_quotes.clear(fetch_live_batch_fn, symbols)" in src
    assert "@st.fragment(run_every=FILL_EVERY)" in src


def _rows(p1=1.25, p2=-0.5):
    return [{"code": "2330", "name": "台積電", "chg_pct": p1, "close": 1080.0, "src": "成交 10:15:00", "live": True},
            {"code": "2317", "name": "鴻海", "chg_pct": p2, "close": 210.0, "src": "成交 10:15:00", "live": True}]


def test_breadth_motion_only_with_state():
    import market_live
    idx = {"usable": True, "pct": 0.4}
    plain = market_live.breadth_html(_rows(), idx)
    assert "lm-" not in plain and "成交 2 檔" in plain
    s = {}
    first = market_live.breadth_html(_rows(), idx, state=s)
    assert first.count('class="lm-in"') == 2 and "lm-flash" not in first
    again = market_live.breadth_html(_rows(), idx, state=s)
    assert again == first                                  # 同筆資料不重播
    moved = market_live.breadth_html(_rows(1.75, 0.2), idx, state=s)
    assert "lm-flash-up-b" in moved and "transition:flex-grow" in moved
    assert re.sub(r"<[^>]+>", "", moved).count("+1.75%") == 1


def test_breadth_summary_can_hide_tiles():
    import market_live
    html = market_live.breadth_html(_rows(), {"usable": True, "pct": 0.4}, state={}, show_tiles=False)
    assert "tiles98\">" not in html and "bar98" in html and 'aria-label="自選股漲跌分布"' in html


def test_sparkline_draws_in_and_reduced_motion_keeps_it_static():
    import mobile_chip_hub as hub
    svg = hub._build_sparkline_svg([1, 2, 3, 2.5], 1.0)
    assert 'class="lm-draw" pathLength="1"' in svg
    css = lm.motion_css()
    head, motion_block = css.split("@media (prefers-reduced-motion:no-preference){", 1)
    assert ".lm-draw" not in head and ".lm-draw" in motion_block and ".lm-in" in motion_block
