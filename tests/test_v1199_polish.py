"""Regression tests for v11.9.9 accessibility, compatibility, and packaging polish."""
from __future__ import annotations

from pathlib import Path
import ast

import market_live

ROOT = Path(__file__).resolve().parent.parent


def test_breadth_html_has_region_landmark_for_aria_label():
    rows = [
        {"code": "2330", "name": "台積電", "chg_pct": 1.25, "close": 1080.0, "src": "成交 10:15:00", "live": True},
        {"code": "2317", "name": "鴻海", "chg_pct": -0.5, "close": 210.0, "src": "成交 10:15:00", "live": True},
    ]
    idx = {"usable": True, "pct": 0.4}
    html = market_live.breadth_html(rows, idx, dark=False)
    assert 'role="region"' in html
    assert 'aria-label="自選股漲跌分布"' in html


def test_v1199_version_pill_in_header():
    head, _ticker = market_live.header_html({"index": None, "fx": None})
    assert "V11.12.0" in head


def test_market_live_chart_width_handles_modern_streamlit():
    src = (ROOT / "market_live.py").read_text(encoding="utf-8")
    assert '"width": "stretch"' in src
    assert 'inspect.signature(st.plotly_chart)' in src


def test_daily_warroom_and_app_no_known_unused_symbols():
    wr_src = (ROOT / "daily_warroom_report.py").read_text(encoding="utf-8")
    assert "import numpy as np" not in wr_src
    assert "total_chars =" not in wr_src
    app_src = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(app_src)
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "ai_research_agents"
        for alias in node.names
    }
    assert "AI_RESEARCH_AGENT_SPECS" not in imported
    assert "compute_weekly_technicals" not in imported
