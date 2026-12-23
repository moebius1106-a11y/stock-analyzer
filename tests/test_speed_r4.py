"""R4 速度：戰報資料包與證交所批次查詢的平行化。以固定延遲的假函式計時，離線。"""
import time

import numpy as np
import pandas as pd
import pytest

import daily_warroom_report as W
from test_mis_gate_r4 import _app_ns, _Resp, TPE
from datetime import datetime


def _hist(n=130):
    idx = pd.date_range(end="2026-12-17", periods=n, freq="B", tz="Asia/Taipei")
    c = np.linspace(90, 110, n)
    return pd.DataFrame(dict(Open=c, High=c + 1, Low=c - 1, Close=c, Volume=1e6), index=idx)


def test_bundle_downloads_watchlist_alongside_overseas_quotes(monkeypatch):
    lat = 0.3
    monkeypatch.setattr(W, "_fetch_single_quote_raw", lambda s: (time.sleep(lat), {"ok": True, "pct": 0.5, "price": 100.0})[1])
    monkeypatch.setattr(W, "_fetch_taifex_quote", lambda *a, **kw: (time.sleep(lat), {"ok": True, "pct": 0.5, "price": 23000.0, "session": "夜盤"})[1])
    monkeypatch.setattr(W, "_fetch_leader_deep_pack", lambda s: (time.sleep(lat), {"ok": False})[1])
    monkeypatch.setattr(W, "fetch_global_weekly_radar_snapshot", None)

    def fake_download(tickers, **kw):
        time.sleep(0.6)
        cols = pd.MultiIndex.from_product([tickers, ["Open", "High", "Low", "Close", "Volume"]])
        h = _hist()
        return pd.DataFrame(np.tile(h.values, len(tickers)), index=h.index, columns=cols)
    monkeypatch.setattr(W.yf, "download", fake_download)
    W.fetch_full_warroom_bundle.clear()
    t = time.perf_counter()
    b = W.fetch_full_warroom_bundle(())
    took = time.perf_counter() - t
    ok = [r for r in b["watchlist_67"] if r.get("ok")]
    assert len(ok) >= 60
    # 原本：海外 3 波（0.9 秒）之後才下載 2 批 67 檔（1.2 秒）≈ 2.1 秒；並行後應約 0.6～0.9 秒
    assert took < 1.3, f"戰報資料包耗時 {took:.2f} 秒"


def test_watchlist_metrics_unchanged_by_split(monkeypatch):
    specs = W.build_watchlist_specs([])[:6]
    hist = {s[1]: _hist() for s in specs}
    a = W._fetch_67_watchlist_metrics(0.8, specs=specs, hist_map=hist)
    monkeypatch.setattr(W, "_fetch_watchlist_histories", lambda sp: hist)
    b = W._fetch_67_watchlist_metrics(0.8, specs=specs)
    assert a == b and any(r.get("ok") for r in a)


def test_mis_batches_run_concurrently_within_limit():
    import market_live
    market_live.MIS_GATE.reset()
    calls = []

    class R:
        @staticmethod
        def get(url, headers=None, timeout=None):
            calls.append(time.monotonic())
            time.sleep(0.4)
            return _Resp({"msgArray": []})

        class Session:
            def get(self, url, headers=None, timeout=None):
                return R.get(url, headers, timeout)

    ns = _app_ns(R, datetime(2026, 12, 18, 10, 0, tzinfo=TPE))
    t = time.perf_counter()
    ns["fetch_twse_realtime_batch"]([f"{1101 + i}.TW" for i in range(71)])
    took = time.perf_counter() - t
    # 先送第一批（0.4 秒），其餘兩批同時送（0.4 秒）；原本 3 批串行約 1.2 秒
    assert len(calls) == 3 and took < 1.0, f"3 批耗時 {took:.2f} 秒（串行約 1.2 秒）"
    assert abs(calls[1] - calls[2]) < 0.15


def _stub_bundle(monkeypatch, calls):
    def fake_bundle(extra_symbols=()):
        calls.append(extra_symbols)
        time.sleep(0.2)
        rows = W._fetch_67_watchlist_metrics(0.5, specs=W.build_watchlist_specs(()),
                                             hist_map={s[1]: _hist() for s in W.build_watchlist_specs(())})
        return {"generated_at": "2026/12/18 09:00（CST）", "us_quotes": {}, "tw_pack": {"ok": False},
                "p2330": {"ok": False}, "p8039": {"ok": False}, "macro_snap": None, "lead_bias_pct": 0.5,
                "vix_px": 18.0, "spx_px": 6000.0, "watchlist_67": rows}
    monkeypatch.setattr(W, "fetch_full_warroom_bundle", fake_bundle)
    monkeypatch.setattr(W, "_fetch_watchlist_histories", lambda specs: {s[1]: _hist() for s in specs})


def test_users_with_different_favorites_share_one_base_bundle(monkeypatch):
    calls = []
    _stub_bundle(monkeypatch, calls)
    W._report_jobs.clear()
    W._cached_extra_histories.clear()
    a = W.warroom_bundle_job(W.build_watchlist_specs([("2881.TW", "富邦金")]))
    b = W.warroom_bundle_job(W.build_watchlist_specs([("2882.TW", "國泰金"), ("00878.TW", "國泰永續高股息")]))
    for _ in range(40):
        if a.done() and b.done():
            break
        time.sleep(0.05)
    assert calls == [()]                                      # 共用資料包只算一次、只含內建清單
    ra, rb = a.result(), b.result()
    ca = {r["code"] for r in ra["watchlist_67"]}
    cb = {r["code"] for r in rb["watchlist_67"]}
    assert "2881" in ca and "2881" not in cb and {"2882", "00878"} <= cb
    assert len(ra["watchlist_67"]) == 102 and len(rb["watchlist_67"]) == 103
    extra = next(r for r in rb["watchlist_67"] if r["code"] == "00878")
    assert extra["ok"] and extra["group"] == W.MY_GROUP


def test_finish_watcher_checks_every_second():
    src = (Path(W.__file__)).read_text(encoding="utf8")
    assert "@st.fragment(run_every=1)\n        def _finish_report" in src


from pathlib import Path  # noqa: E402


def test_fallback_storm_is_time_boxed(monkeypatch):
    monkeypatch.setattr(W, "FALLBACK_BUDGET_SEC", 0.6)
    monkeypatch.setattr(W.yf, "download", lambda *a, **k: pd.DataFrame())

    class T:
        def __init__(self, sym):
            self.sym = sym

        def history(self, *a, **k):
            time.sleep(0.4)
            return _hist()
    monkeypatch.setattr(W.yf, "Ticker", T)
    specs = W.build_watchlist_specs([])
    t = time.perf_counter()
    got = W._fetch_watchlist_histories(specs)
    took = time.perf_counter() - t
    assert took < 1.2, f"備援耗時 {took:.2f} 秒"
    assert 0 < len(got) < 67                                 # 時間內拿到的先用，其餘待核對
    rows = W._fetch_67_watchlist_metrics(0.0, specs=specs, hist_map=got)
    assert any(r.get("note") == "★待核對" for r in rows) and any(r.get("ok") for r in rows)
