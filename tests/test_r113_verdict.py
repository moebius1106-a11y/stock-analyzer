"""R11.3：使用者 12/21 盤中實測（南亞科 2408、國巨 2327）的修正。合成日線、離線。

- 主結論單一來源：月線之下不會出現「條件多數符合」。
- 主防守價只有一個，其他模組價位標成參考線。
- 切換代號先換骨架、主結論列帶代號。
- 分析師目標價差距過大標 ★待核對、不顯示數字。
- 分時圖延遲寫出落後幾分鐘。
"""
from __future__ import annotations

import ast
from pathlib import Path

import pandas as pd

from desk_ui import entry, verdict

ROOT = Path(__file__).resolve().parents[1]


def _df(closes, vol=1000.0):
    rows, prev = [], closes[0]
    for i, c in enumerate(closes):
        rows.append({"open": prev, "high": max(prev, c) * 1.004, "low": min(prev, c) * 0.996, "close": c,
                     "volume_lots": vol})
        prev = c
    return pd.DataFrame(rows)


def test_below_ma20_never_says_ok():
    # 長多後最後幾天小幅回落到月線下 0.1%：舊版可能「條件多數符合」，同時診斷頁「禁止做多」
    closes = [100 * (1.004 ** i) for i in range(240)]
    closes[-1] = sum(closes[-20:-1]) / 19 * 0.999        # 剛好落在月線之下
    res = entry.analyze(_df(closes))
    assert res["ma20"] and res["price"] < res["ma20"]
    assert res["verdict"][0] != entry.OK
    assert "低於月線" in res["verdict"][1] or res["verdict"][0] == entry.BAD
    if "低於月線" in res["verdict"][1]:
        assert f"{res['ma20'] - res['price']:,.2f}" in res["verdict"][1]


def test_unify_single_stop_below_price():
    res = entry.analyze(_df([100 * (1.003 ** i) for i in range(240)]))
    v = verdict.unify(res)
    assert v["stop"] is None or v["stop"] < res["price"]
    assert verdict.unify(None) is None
    fake = dict(res, defense=res["price"] * 1.01)
    assert verdict.unify(fake)["stop"] is None           # 不在現價之下就不給數字


def test_banner_names_the_code_and_says_it_wins():
    res = entry.analyze(_df([300 * (0.995 ** i) for i in range(260)]))
    html = verdict.banner_html(verdict.unify(res), "南亞科", "2408")
    assert "2408" in html and "南亞科" in html and "主防守價" in html and "以這裡為準" in html
    assert "★待核對" in verdict.banner_html(None, "國巨", "2327")


def test_frame_from_ohlc_accepts_capitalised_columns():
    d = _df([100 + i * 0.1 for i in range(80)]).rename(columns={"open": "Open", "high": "High", "low": "Low",
                                                                "close": "Close", "volume_lots": "Volume"})
    f = verdict.frame_from_ohlc(d)
    assert list(f.columns)[:4] == ["open", "high", "low", "close"] and entry.analyze(f) is not None


def _app_fn(name):
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = {"safe_float": lambda x, d=0.0: float(x) if x not in (None, "") else d}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "app.py", "exec"), ns)
    return ns[name]


def test_stale_analyst_target_is_hidden():
    san = _app_fn("sanitize_analyst_targets")
    bad = san({"target_mean": 853.5, "target_high": 1310, "target_low": 600, "opinions": 9}, 352.5)
    assert bad["target_mean"] == 0 and "★待核對" in bad["target_flag"] and "853.5" in bad["target_flag"]
    ok = san({"target_mean": 400, "target_high": 450, "target_low": 330}, 352.5)
    assert ok["target_mean"] == 400 and "target_flag" not in ok


def test_wiring_one_stop_and_skeleton_on_code_change():
    hub = (ROOT / "mobile_chip_hub.py").read_text(encoding="utf8")
    assert 'code_changed = st.session_state.get("mc_rendered_code") not in (None, sel_code)' in hub
    assert 'box = st.container(key=f"mc_cockpit_slot{i}")' in hub and 'parity = 1 - parity' in hub   # 兩位置輪流：同檔原地、換股清空
    assert 'main_verdict=main_v' in hub and '"仍以主結論為準"' in hub
    assert "defense=main_stop" in hub and "defense_price=main_stop" in hub
    assert 'role = "參考線（非停損）" if role == "防守" else role' in hub
    assert "嚴守防守線操作" not in hub and "順勢做多" not in (ROOT / "app.py").read_text(encoding="utf8")
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert "res, main_v = _main_verdict(res, df_asset, mode_type)" in app
    assert "月線之下不新增部位" in app


def test_intraday_lag_is_stated():
    src = (ROOT / "desk_ui" / "minutes.py").read_text(encoding="utf8")
    assert "比現在落後約" in src and "以頁首證交所即時報價為準" in src


def test_defense_capped_at_ten_percent():
    # 國巨 12/21：近 20 日低點 288.50、現價 352.50（−18%），舊版診斷頁風險變 18%
    closes = [360.0] * 60 + [300.0, 290.0] + [345.0] * 17 + [352.5]
    res = entry.analyze(_df(closes))
    assert res["defense"] >= round(res["price"] * 0.90, 2) - 0.01
    assert res["risk"] <= 0.1001
    assert res["defense_raw"] < res["defense"]
    assert "10% 上限" in entry.checklist_html({}, "x", res)
