"""V11.7 回歸測試：離線（不連任何行情來源），只用合成資料與暫存資料夾。

執行：python -m pytest -q tests/test_v117.py
"""
from __future__ import annotations

import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TPE = timezone(timedelta(hours=8))


# ---------------------------------------------------------------- 時區
def test_line_memo_time_is_taipei_even_on_utc_server(monkeypatch):
    import taiex_19modules as T

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            utc = datetime(2026, 12, 13, 19, 5, tzinfo=timezone.utc)
            return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)

    monkeypatch.setattr(T, "datetime", Clock)
    memo = T.generate_line_memo(
        {"light": "黃燈", "reason": "測試", "cash_target_range": "30%"},
        {"available_ntd": 1000, "available_pct": 1.0},
        "測試",
        [],
    )
    assert memo.split("更新時間：")[1].splitlines()[0] == "2026-12-14 03:05"


# ---------------------------------------------------------------- 全球週報雷達
@pytest.fixture
def radar(monkeypatch):
    import macro_weekly_radar as M

    M.fetch_global_weekly_radar_snapshot.clear()
    yield M
    M.fetch_global_weekly_radar_snapshot.clear()


def test_radar_offline_marks_every_derived_conclusion(radar, monkeypatch):
    monkeypatch.setattr(radar, "_fetch_asset_window_raw", lambda sym: {"ok": False, "symbol": sym})
    snap = radar.fetch_global_weekly_radar_snapshot()
    assert snap["all_live"] is False
    for key in ("shock_diag", "div_signal", "flow_diag", "tw_light"):
        assert "★待核對" in snap[key], key
    assert "★待核對" in snap["spx_guard"][0] and "🟢" not in snap["spx_guard"][0]
    assert "★待核對" in snap["btc_guard"][0] and "🟢" not in snap["btc_guard"][0]


def test_radar_live_has_no_pending_tags(radar, monkeypatch):
    def live(sym):
        return {"ok": True, "symbol": sym, "price": 7100.0 if sym == "^GSPC" else 50000.0 if sym == "BTC-USD" else 20.0,
                "day_pct": 0.1, "week_pct": -2.0, "daily_rets": [-0.5, 0.2, -1.6, 0.1, -0.2],
                "daily_dates": ["12/07"] * 5, "week_streak": 1, "last_date": "2026-12-12"}
    monkeypatch.setattr(radar, "_fetch_asset_window_raw", live)
    snap = radar.fetch_global_weekly_radar_snapshot()
    assert snap["all_live"] is True
    for key in ("shock_diag", "div_signal", "flow_diag", "tw_light"):
        assert "★待核對" not in snap[key], key
    assert snap["spx_guard"][0].startswith("🟢")


def test_event_calendar_expires(radar):
    assert radar.events_calendar_expired(datetime(2026, 12, 13, 15, tzinfo=TPE)) is False
    assert radar.events_calendar_expired(datetime(2026, 12, 20, 9, tzinfo=TPE)) is True
    assert "過期" in radar.calendar_status_note(datetime(2026, 12, 20, 9, tzinfo=TPE))


# ---------------------------------------------------------------- 模擬盤監控（TWQuant v2.x 對帳表）
def test_round_stats_ignores_untraded_sessions_and_counts_ties():
    import sim_monitor_panel as P

    # 與 TWQuant v2.4 ledger.report 相同欄位：未交易／被鎖時段 closed 空白、net=0
    df = pd.DataFrame([
        dict(day="2026-12-14", closed="2026-12-14T10:00:00+08:00", net=1200.5),
        dict(day="2026-12-15", closed="2026-12-15T10:00:00+08:00", net=-300.0),
        dict(day="2026-12-15N", closed="2026-12-16T01:00:00+08:00", net=0.0),
        dict(day="2026-12-16", closed=None, net=0.0),
        dict(day="2026-12-17N", closed="", net=0.0),
        dict(day="2026-12-17", closed="2026-12-17T11:00:00+08:00", net="abc"),
    ])
    rs = P.round_stats(df, "net")
    assert (rs["total"], rs["wins"], rs["losses"], rs["ties"]) == (3, 1, 1, 1)
    assert rs["net"] == pytest.approx(900.5)
    assert rs["skipped"] == 3


def test_round_stats_localsim_rows_all_count():
    import sim_monitor_panel as P

    df = pd.DataFrame({"net_pnl_ntd": [100, -50, 0, float("inf")]})
    rs = P.round_stats(df, "net_pnl_ntd")
    assert (rs["total"], rs["wins"], rs["losses"], rs["ties"], rs["skipped"]) == (3, 1, 1, 1, 1)


def test_unreadable_status_file_does_not_crash(tmp_path):
    import sim_monitor_panel as P

    bad = tmp_path / "A.json"
    bad.write_bytes(b"\xff\xfe\x00bad")
    text, err = P._read_text_or_error(bad)
    assert text is None and err.startswith("UNREADABLE")
    assert P._read_text_or_error(tmp_path / "missing.json") == (None, None)


# ---------------------------------------------------------------- 一鍵戰報
def test_54_slots_still_54_and_labelled_as_rule_based():
    import daily_warroom_report as W

    lines = W._build_54_slots_5min_table(22000.0, 0.4, 56)
    assert len(lines) == 54
    assert lines[0].startswith("09:00-09:05") and lines[-1].startswith("13:25-13:30")
    src = (ROOT / "daily_warroom_report.py").read_text(encoding="utf8")
    assert "精準漲跌機率表" not in src and "漲跌機率精準預測" not in src


@pytest.mark.parametrize("seed", range(30))
def test_line_split_every_part_within_5000(seed):
    import daily_warroom_report as W

    r = random.Random(seed)
    sections = ["\n".join("行" * r.randint(5, 400) for _ in range(r.randint(1, 60))) for _ in range(r.randint(3, 12))]
    meta = "📅 " + "說明" * r.randint(10, 120)
    parts = W.split_line_memo_parts("測試戰報", meta, sections)
    assert parts
    assert max(len(p) for p in parts) <= 5000, [len(p) for p in parts]
    assert all("<" not in p or ">" not in p for p in parts)


# ---------------------------------------------------------------- 深色主題多空色（dataviz 驗證結果固定下來）
def _oklab(hexs):
    h = hexs.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return c


def _contrast(a, b):
    def lum(x):
        r, g, bb = _oklab(x)
        return 0.2126 * r + 0.7152 * g + 0.0722 * bb
    la, lb = sorted([lum(a), lum(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_dark_bull_bear_text_colors_updated_and_readable():
    hub = (ROOT / "mobile_chip_hub.py").read_text(encoding="utf8")
    panel = (ROOT / "sim_monitor_panel.py").read_text(encoding="utf8")
    assert '"bull_txt": "#F87171"' in hub and '"bear_txt": "#34D399"' in hub
    assert '"up": "#F87171", "dn": "#34D399"' in panel
    for c in ("#F87171", "#34D399"):
        assert _contrast(c, "#1E293B") >= 4.5


# ---------------------------------------------------------------- 設定與靜態檢查
def test_no_direct_deprecated_components_html_calls():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    body = src.replace("_components.html(script_html, height=0, width=0)", "")
    assert "components.html(" not in body
    assert src.count("_run_hidden_script(") == 3  # 定義 + 自動刷新 + 保活


def test_xsrf_protection_enabled():
    cfg = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf8")
    assert "enableXsrfProtection = true" in cfg
    assert "enableXsrfProtection false" not in (ROOT / ".devcontainer" / "devcontainer.json").read_text(encoding="utf8")


# ---------------------------------------------------------------- 整站 AppTest（離線）
def _app(tmp_path, monkeypatch, mode="etf"):
    from streamlit.testing.v1 import AppTest
    import shutil

    work = tmp_path / "app"
    work.mkdir()
    for script in ROOT.glob("*.py"):
        shutil.copyfile(script, work / script.name)
    monkeypatch.chdir(work)
    at = AppTest.from_file(str(work / "app.py"), default_timeout=240)
    at.session_state["main_mode"] = mode
    return at, work


@pytest.mark.slow
def test_offline_home_is_honest(tmp_path, monkeypatch):
    at, _ = _app(tmp_path, monkeypatch)
    at.run()
    assert not at.exception
    md = [m.value for m in at.markdown]
    ticker = [m for m in md if m.lstrip().startswith('<div class="v113-ticker-pill">')]
    assert ticker and all("\n" not in m for m in ticker)          # 單行 HTML，不會被當成程式碼區塊
    top = [m for m in md if '<div class="v113-topbar">' in m]
    assert top and "v113-idle" in top[0] and "行情★待核對" in top[0]  # 離線不閃 Live
    brief = [m for m in md if '<div class="macro-alert-card">' in m]
    assert brief and "現報 0 點" not in brief[0] and " 0.00</b> 點" not in brief[0] and "32.00" not in brief[0]
    radar = [m for m in md if "全球關鍵防線" in m and "mw-card" in m and "<style" not in m]
    assert radar and radar[0].count('<div class="mw-val">★待核對</div>') == 2   # 標普、BTC 數值格
    assert "🟢 暫守" not in radar[0] and "VIX ★待核對 · 日圓 ★待核對" in radar[0]


@pytest.mark.slow
def test_reset_global_briefing_requires_pin(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_PIN", "4321")
    at, work = _app(tmp_path, monkeypatch, mode="events")
    now = datetime.now(TPE).strftime("%Y-%m-%d %H:%M")
    (work / "market_briefings.json").write_text(json.dumps(
        {"title": "管理員置頂", "content": "內容", "author": "admin", "updated_at": now, "level": "critical", "is_manual": True},
        ensure_ascii=False), encoding="utf8")
    at.run()
    btn = [b for b in at.button if b.key == "btn_reset_auto_brief"]
    if not btn:
        pytest.skip("此模式未顯示戰情編輯區")
    btn[0].click().run()
    assert (work / "market_briefings.json").exists(), "未輸入 PIN 卻清除了全站置頂戰情"
    assert any("管理員發布通行碼" in e.value for e in at.error)
