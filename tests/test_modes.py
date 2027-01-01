"""Run each landing page in a disposable tree with offline providers."""
import ast
import json
from pathlib import Path
import shutil

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
MODES = ("mobile_chip_live", "live_watch", "events", "daily_warroom_report",
         "tw_stock", "stock_analysis_v117", "us_stock", "etf", "tw_futures",
         "us_futures", "quant_suite", "twse_screener", "research_desk", "ai_agents",
         "market", "tradermonty_suite", "forex", "sim_monitor", "my_list",
         "classic_strategies", "chips", "paper_futures", "ai_team", "ma_touch", "minute_k")  # R10 新增我的清單


def test_navigation_inventory():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))
    nav = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
               and getattr(n.targets[0], "id", None) == "_NAV_GROUPS")
    modes = [mode for group in nav.values() for label, mode in group]
    assert len(modes) == len(set(modes)) == 25
    assert set(MODES) == set(modes)


@pytest.mark.slow
@pytest.mark.parametrize("mode", MODES)
def test_landing_page(mode, tmp_path, monkeypatch):
    dest = tmp_path / "app"
    dest.mkdir()
    for p in ROOT.glob("*.py"):
        shutil.copyfile(p, dest / p.name)
    shutil.copytree(ROOT / "desk_ui", dest / "desk_ui", ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.chdir(dest)
    app = AppTest.from_file(str(dest / "app.py"), default_timeout=90)
    app.session_state["main_mode"] = mode
    app.run()
    assert not app.exception
    assert app.session_state["main_mode"] == mode
    assert not any("尚未完整載入" in str(e.value) or "尚未載入" in str(e.value) for e in app.error)


def test_bad_account_isolated_readonly(tmp_path, monkeypatch):
    import sim_monitor_panel as panel
    data = tmp_path / "TWQuant/data"
    data.mkdir(parents=True)
    monkeypatch.setattr(panel, "BASE_DIR", tmp_path / "decision")
    (data / "A.json").write_text("[]")
    state = dict(plan="B", time="2026-11-12T09:00:10+08:00", gate="OK",
                 event="<demo>", day_net=0, week_net=42, today={}, locked=False)
    (data / "B.json").write_text(json.dumps(state), encoding="utf8")
    (data / "B.csv").write_text("day,closed,net\n2026-11-12,,0\n", encoding="utf8")
    def snapshot():
        return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in data.iterdir()}
    before = snapshot()
    app = AppTest.from_string("import sim_monitor_panel as m\nm.render_sim_monitor_panel_mode()")
    app.run(timeout=30)
    assert not app.exception
    assert any("A.json" in item.value for item in app.error)
    html = "\n".join(m.value for m in app.markdown)
    assert "&lt;demo&gt;" in html and "<demo>" not in html and "風控正常" not in html
    assert before == snapshot()

