"""R13.2：查無 VIX 時標★待核對，不把預設值送給 AI。離線、不呼叫任何模型。"""
import ast
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from desk_ui import us_market as um

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf8")
NOW = datetime(2026, 12, 23, 9, tzinfo=timezone.utc)
GOOD = {"has_data": True, "vix_price": 17.0, "vix_pct": 41.9, "date": "2026-12-21"}


@pytest.mark.parametrize("info", [
    None, {}, {"has_data": False, "vix_price": 0.0, "vix_pct": 0.0}, {**GOOD, "vix_price": float("nan")}, {**GOOD, "vix_price": 0},
    {**GOOD, "vix_pct": None}, {**GOOD, "vix_pct": float("nan")}, {**GOOD, "vix_pct": 120}, {"has_data": True}, "x",
])
def test_missing_vix_is_pending(info):
    text, ok = um.vix_text(info, NOW)
    assert not ok and text.startswith("★待核對") and not any(c.isdigit() for c in text)


def test_good_vix_carries_date_and_lag():
    assert um.vix_text(GOOD, NOW) == ("17.00（12/21 收盤・資料慢 1 個交易日；過去 252 日的 41.9% 百分位）", True)
    assert um.vix_text({**GOOD, "date": None}, NOW) == ("17.00（過去 252 日的 41.9% 百分位）", True)


def _prompt(vix, news=()):
    fn = next(n for n in ast.parse(APP).body if getattr(n, "name", "") == "fetch_gemini_qualitative_playbook")
    seen = {}

    def fake(key, model, prompt, discovered):
        seen["p"] = prompt
        return "m", "ok"

    ns = {"_gemini_playbook_cached": fake, "gemini_client": SimpleNamespace(GeminiError=RuntimeError)}
    exec(compile(ast.Module([fn], []), "app", "exec"), ns)
    line, ok = um.vix_text(vix, NOW)
    assert ns[fn.name]("k", "fixed", "T", "tse", 100.0, 60, "多頭", 1.0, False, "平盤", 0.0, line, ok, 0.0, "中立", news)[0]
    return seen["p"]


def test_prompt_without_vix_has_no_number_and_forbids_guessing():
    p = _prompt(None)
    line = next(x for x in p.splitlines() if "VIX 恐慌指數" in x)
    assert "★待核對" in line and "18" not in line and "50" not in line
    assert "不得填入、推測或引用任何 VIX 數值" in p and "沒有取得外電標題" in p and "無重大異常外電" not in p


def test_prompt_with_vix():
    p = _prompt(GOOD, ("標題一",))
    assert "17.00（12/21 收盤・資料慢 1 個交易日" in p and "不得填入、推測" not in p and "標題一" in p


def test_no_vix_defaults_left():
    assert 'get("vix_price"), 18.0' not in APP and 'get("vix_pct"), 50.0' not in APP
    src = (ROOT / "ai_research_agents.py").read_text(encoding="utf8")
    expr = next(v for d in ast.walk(ast.parse(src)) if isinstance(d, ast.Dict)
                for k, v in zip(d.keys, d.values) if getattr(k, "value", None) == "vix_environment")
    run = lambda v: eval(compile(ast.Expression(expr), "a", "eval"), {"vix_info": v})
    assert run(GOOD) is GOOD
    assert all("★待核對" in run(v)["status"] and "vix_price" not in run(v) for v in (None, {"has_data": False, "vix_price": 0.0}))
