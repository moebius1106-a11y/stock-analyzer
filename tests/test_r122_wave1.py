"""R12.2 第一波：下市／可轉債／停牌攔截、缺值不給額度、Gemini 用戶端、風控頁防呆。"""
import ast
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import ai_research_agents as ai
import gemini_client as gc
import taiex_19modules as tx
import tradermonty_suite as tm
from desk_ui import policy

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf8")


def app_func(name, **extra):
    node = next(n for n in ast.parse(APP).body if isinstance(n, ast.FunctionDef) and n.name == name)
    node.decorator_list = []
    ns = {"math": math, "TAIPEI_TZ": timezone(timedelta(hours=8)), **extra}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), ns)
    return ns[name]


# ---- 標的規則
@pytest.mark.parametrize("t", ["2314", "2314.TW", "2314.tw", " 2314.TW "])
def test_delisted_text_ignores_suffix(t):
    assert "終止上市" in policy.blocked_text(t)


def test_price_limit_and_leverage():
    assert policy.price_limit("7974.TWO") is None
    assert policy.price_limit("00631L.TW") == 0.20 and policy.price_limit("2330") == 0.10
    assert "槓桿" in policy.leverage_text("00631L") and "下市" not in policy.leverage_text("00631L")
    assert policy.leverage_text("0050") == ""


def test_tw_diagnosis_gate():
    gate = app_func("tw_diagnosis_gate")
    assert "終止上市" in gate("2314.TW") and "7610" in gate("76101") and gate("2330.TW") == ""
    df = pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.to_datetime(["2026-12-04", "2026-12-07"]).tz_localize("Asia/Taipei"))
    assert "2026-12-07" in gate("2330.TW", df, today=date(2026, 12, 22))
    assert gate("2330.TW", df, today=date(2026, 12, 8)) == ""


def test_app_gate_runs_before_fetch_and_render():
    body = APP[APP.index("gate_text = tw_diagnosis_gate"):]
    assert body.index("tw_diagnosis_gate") < body.index("fetch_and_calc(cleaned_tw_ticker)")
    assert body.index("stale_text = tw_diagnosis_gate") < body.index('render_analysis_view(r, df_stk, mode_type="tw"')


def test_home_does_not_call_leveraged_etf_delisted():
    src = (ROOT / "mobile_chip_hub.py").read_text(encoding="utf8")
    assert 'restricted or sel_code == "00631L"' not in src
    i = src.index('st.warning("已下市標的')
    assert src[:i].rstrip().endswith("if restricted:")


# ---- 設定還原
@pytest.mark.parametrize("raw,want", [(0.2, 0.5), (8.0, 5.0), (1.5, 1.5)])
def test_risk_pct_matches_widget_range(raw, want):
    tree = ast.parse(APP)
    names = {"validate_and_sanitize_settings", "safe_float", "get_default_settings"}
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    src = "\n".join(ast.get_source_segment(APP, n) for n in funcs)
    i = src.index('val_risk = '); line = src[i:src.index("\n\n", i) if "\n\n" in src[i:] else None]
    ns = {"data": {"risk_pct": raw}, "default_s": {"risk_pct": 1.0}, "sanitized": {},
          "safe_float": lambda v, default=0.0: float(v) if v is not None else default}
    exec("\n".join(x.strip() for x in line.splitlines()[:2]), ns)
    assert ns["sanitized"]["risk_pct"] == want


# ---- 資金與燈號
BAD = [float("nan"), float("inf"), None, True, "x"]


@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize("pos", range(5))
def test_fund_never_grants_on_bad_input(bad, pos):
    args = [1_000_000, 500_000, 0, 0.1, 0.3]
    args[pos] = bad
    r = tx.calc_available_fund(*args)
    assert r["available_ntd"] == 0 and r["available_pct"] == 0


def test_fund_normal_and_nonpositive_capital():
    assert tx.calc_available_fund(1_000_000, 500_000, 0, 0.1, 0.3)["available_ntd"] == 100_000
    assert tx.calc_available_fund(0, 1, 0, 0.1, 0.3)["available_ntd"] == 0
    assert tx.calc_available_fund(-1, 1, 0, 0.1, 0.3)["available_ntd"] == 0


@pytest.mark.parametrize("bad", BAD)
def test_light_needs_numbers(bad):
    for args in ((bad, False, True, 1.3), (1.5, False, True, bad)):
        r = tx.determine_market_light(*args)
        assert r["light"] == "★待核對" and r["max_action_limit_pct"] == 0
        assert float(r["cash_target_range"].split("%")[0]) == 35   # app.py 會解析這個欄位
    assert "綠燈" in tx.determine_market_light(1.5, False, True, 1.3)["light"]


# ---- Gemini
class Resp:
    def __init__(self, code=200, data=None, text=""):
        self.status_code, self._d, self.text = code, data or {}, text

    def json(self):
        return self._d


def reply(*parts, **kw):
    return Resp(200, {"candidates": [{"content": {"parts": list(parts)}, **kw}]})


def test_extract_skips_thoughts_and_null_text():
    ok = reply({"text": "內部思考", "thought": True}, {"text": None}, {"inlineData": {}}, {"text": "正"}, {"text": "文"})
    assert gc.extract_text(ok.json()) == "正文"
    assert gc.extract_text(reply({"text": "想", "thought": True}, finishReason="MAX_TOKENS").json()) == ""
    assert "不完整" in gc.extract_text(reply({"text": "半"}, finishReason="MAX_TOKENS").json())
    assert gc.extract_text({}) == ""


def test_model_filter_and_candidates():
    for bad in ("gemini-2.0-flash", "gemini-2.5-flash-preview-tts", "gemini-3-pro-image", "gemini-1.5-pro",
                "gemini-embedding-001", "gemini-robotics-er", "imagen-4", "gemma-3", ""):
        assert not gc.is_text_generation_model(bad), bad
    assert all(gc.is_text_generation_model(m) for m in gc.DEFAULT_MODELS)
    assert gc.candidate_models("gemini-2.0-flash")[0] == gc.DEFAULT_MODELS[0]
    assert gc.candidate_models("自動最佳模型 (推薦)", ["gemini-9-flash"]) == ["gemini-9-flash"]
    assert len(gc.candidate_models("", [f"gemini-9.{i}-flash" for i in range(20)])) <= gc.MAX_CANDIDATES


def test_generate_falls_through_and_sends_compliance(monkeypatch):
    seen = []

    def post(url, headers, json, timeout):
        seen.append((url, json))
        return Resp(404) if len(seen) == 1 else reply({"text": "好"})
    monkeypatch.setattr(gc.requests, "post", post)
    model, text = gc.generate("問題", "k", system="角色")
    assert text == "好" and model == gc.DEFAULT_MODELS[1]
    sys_text = seen[0][1]["systemInstruction"]["parts"][0]["text"]
    assert "不得建議做空" in sys_text and "角色" in sys_text


@pytest.mark.parametrize("resp", [Resp(400, text="API_KEY_INVALID"), Resp(401), Resp(429)])
def test_generate_stops_on_key_or_quota(monkeypatch, resp):
    calls = []
    monkeypatch.setattr(gc.requests, "post", lambda *a, **k: calls.append(1) or resp)
    with pytest.raises(gc.GeminiError):
        gc.generate("x", "k")
    assert len(calls) == 1


def test_failure_is_not_cached(monkeypatch):
    ai._research_cached.clear()
    answers = [Resp(429), reply({"text": "第二次成功"})]
    monkeypatch.setattr(gc.requests, "post", lambda *a, **k: answers.pop(0))
    args = dict(api_key="k-test", model_name=gc.DEFAULT_MODELS[0], agent_key="trade_idea", context_json_str="{}")
    assert ai.run_gemini_research_agent(**args)[0] is False
    ok, text = ai.run_gemini_research_agent(**args)
    assert ok and "第二次成功" in text


def test_user_key_beats_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env")

    class St:
        session_state, secrets = {"session_gemini_api_key": " mine "}, {}
    import os
    f = app_func("get_gemini_api_key", st=St, os=os)
    assert f() == "mine"
    St.session_state = {}
    assert f() == "env"


def test_no_retired_model_or_short_examples():
    src = (ROOT / "ai_research_agents.py").read_text(encoding="utf8")
    assert "gemini-2.0" not in APP + src
    assert '"方向": "做空"' not in src and "ORB" not in src and "多空與區間皆可" not in src


def test_backtest_hold_days_and_numpy_json():
    n = 80
    c = np.linspace(100, 140, n)
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": np.arange(n) * 100 + 1000.0})
    assert isinstance(ai.compute_enhanced_backtest_metrics(df, hold_days=-1), dict)   # 舊版不會結束
    assert "default=str" in (ROOT / "ai_research_agents.py").read_text(encoding="utf8")
    json.dumps({"a": np.int64(3)}, default=str)


# ---- 交易員風控
def daily(n=60, vol=1000.0, close=None):
    c = np.full(n, 100.0) if close is None else np.asarray(close, float)
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": np.full(len(c), vol)},
                        index=pd.date_range("2026-09-01", periods=len(c), freq="B"))


def exposure(monkeypatch, tw, sp, vix):
    tm.compute_exposure_and_top_risk.clear()
    monkeypatch.setattr(tm, "_fetch_daily", lambda s, p="6mo": {"^TWII": tw, "^GSPC": sp, "^VIX": vix}[s])
    return tm.compute_exposure_and_top_risk()


def test_missing_data_is_never_green(monkeypatch):
    d = daily()
    for tw, sp, vix in ((None, None, None), (d, None, d), (None, d, d), (d, d, None)):
        r = exposure(monkeypatch, tw, sp, vix)
        assert r["light"] == "★待核對" and r["risk_score"] is None
    assert exposure(monkeypatch, d, d, daily(close=np.full(60, 15.0)))["light"] == "🟢 綠燈穩健"


@pytest.mark.parametrize("vol,hit", [(2000.0, True), (500.0, False)])
def test_ftd_counts_day_four_and_needs_volume(monkeypatch, vol, hit):
    c = [100.0] * 55 + [90.0, 91.0, 91.5, 92.0, 94.0]   # 低點後第 4 日 +2.2%
    d = daily(close=c)
    d.iloc[-1, d.columns.get_loc("Volume")] = vol
    assert ("放量強彈" in exposure(monkeypatch, d, daily(), daily())["tw_ftd"]) is hit


def test_ftd_handles_missing_lows(monkeypatch):
    d = daily()
    d["Low"] = np.nan
    assert exposure(monkeypatch, d, daily(), daily())["tw_ftd"] == "★待核對"


def test_low_yield_is_not_multiplied(monkeypatch):
    tm.compute_dividend_defense_ranking.clear()

    class T:
        info = {"dividendYield": 0.35}

        def __init__(self, s): pass
    monkeypatch.setattr(tm.yf, "Ticker", T)
    monkeypatch.setattr(tm, "_fetch_daily", lambda *a, **k: daily())
    assert set(tm.compute_dividend_defense_ranking()["殖利率%"].dropna()) <= {0.35, 0.3, 0.4}


@pytest.mark.parametrize("sym,want", [("2314.TW", "終止上市"), ("76101", "可轉債")])
def test_suite_tabs_block_symbol(monkeypatch, sym, want):
    for name in ("compute_exit_and_vol_plan", "compute_vcp_intraday_check", "compute_exposure_and_top_risk",
                 "compute_dividend_defense_ranking"):
        monkeypatch.setattr(tm, name, getattr(tm, name))   # 頁面腳本會換掉，測完還原
    at = AppTest.from_string(f'''
import streamlit as st, pandas as pd
import tradermonty_suite as tm
def boom(*a, **k): raise AssertionError("不應試算")
tm.compute_exit_and_vol_plan = tm.compute_vcp_intraday_check = boom
tm.compute_exposure_and_top_risk = lambda: dict(light="★待核對", posture="", cash_band="", tw_ftd="", updated_at="", risk_score=None, tw_dist=None, sp_dist=None, vix_last=None)
tm.compute_dividend_defense_ranking = lambda: pd.DataFrame()
st.session_state.setdefault("tm_sym", {sym!r})
tm.render_tradermonty_suite_hub_mode()
''', default_timeout=30).run()
    assert not at.exception
    assert sum(want in w.value for w in at.warning) == 3   # 出場、波動、VCP 三頁都攔下
    assert not any("★待核對 / 100" in m.value for m in at.markdown)


def test_nested_expander_is_supported():
    """診斷頁波浪面板是展開區內再放展開區；升級或降級 Streamlit 時由這個測試把關。"""
    at = AppTest.from_string("import streamlit as st\nwith st.expander('a'):\n  with st.expander('b'):\n    st.write('x')").run()
    assert not at.exception
