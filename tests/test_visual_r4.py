"""R4 載入狀態視覺：骨架與戰報進度。只檢查結構、無障礙與減少動態效果，離線。"""
import re

import daily_warroom_report as W
import mobile_chip_hub as hub


def test_chart_skeleton_matches_card_and_respects_reduced_motion():
    html = hub.chart_skeleton_html("台積電", "2330")
    assert 'role="status"' in html and 'aria-busy="true"' in html
    assert "border-radius:16px" in html and "min-height:560px" in html
    assert "prefers-reduced-motion:reduce" in html and "transform:translateX" in html
    assert "transition: all" not in html and "will-change:all" not in html
    assert "台積電 2330" in html


def test_skeleton_escapes_names():
    html = hub.chart_skeleton_html('<img src=x onerror=1>', "2330", dark=True)
    assert "<img" not in html and "&lt;img" in html


def test_report_progress_steps():
    html = W.report_progress_html(True, 64, False, 3, True)
    assert html.count('role="listitem"') == 3 and 'aria-label="戰報載入進度 2/3"' in html
    assert re.search(r'class="done".*證交所成交.*當日 64 檔', html, re.S)
    assert re.search(r'class="run".*海外與 101 檔日線.*整理中', html, re.S)
    assert "prefers-reduced-motion:reduce" in html
    zero = W.report_progress_html(True, 0, False, 0, True)
    assert zero.count('role="listitem"') == 2 and "當日 0 檔" in zero and "查詢中" not in zero


def test_release_revision_consistent():
    """app.py 依 REFRESH_REVISION 判斷是否重新載入模組；不一致會每次重跑都重載，連帶清掉證交所閘門狀態。"""
    import re as _re
    from pathlib import Path
    import market_live
    root = Path(__file__).resolve().parents[1]
    want = _re.search(r'!= "(11120-r\d+)"', (root / "app.py").read_text(encoding="utf8")).group(1)
    assert market_live.REFRESH_REVISION == hub.REFRESH_REVISION == W.REFRESH_REVISION == want
