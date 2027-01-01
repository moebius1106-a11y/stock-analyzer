import streamlit as st
def next_day_forecast_fragment(*args, **kwargs):
    """R4：延後載入次日預測（scipy／scikit-learn 約 1.3 秒，雲端更久），只在第一次開啟預測時載入，首頁不用等。"""
    from next_day_forecast import next_day_forecast_fragment as _impl
    return _impl(*args, **kwargs)
import yfinance as yf
import pandas as pd
import numpy as np
import altair as alt
import requests
import xml.etree.ElementTree as ET
import html as _html
import math
import csv
import logging
import json
import os
import re
import time
import uuid
import sys
from pathlib import Path

_APP_ROOT = str(Path(__file__).resolve().parent)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

@st.cache_resource(show_spinner=False)
def _release_lock():
    from threading import RLock
    return RLock()


def _align_release():
    """A running Cloud process can retain imports across a source update."""
    import importlib
    with _release_lock():
        for name in ("desk_ui.external_score", "desk_ui.outlook_params", "desk_ui.outlook", "desk_ui.daily_levels", "desk_ui.verdict", "desk_ui.motion", "desk_ui.guide", "desk_ui.pulse", "desk_ui.entry", "desk_ui.policy", "desk_ui.muse", "desk_ui.mylist", "desk_ui.kbar", "market_live", "mobile_chip_hub", "daily_warroom_report",
                     "gemini_client", "taiex_19modules", "ai_research_agents", "tradermonty_suite",
                     "next_day_forecast", "chip_views", "stock_analysis_v117", "market_screener_v1110", "desk_ui",
                     "desk_ui.us_market", "desk_ui.screens28", "quant_enhancer", "sim_monitor_panel",
                     "desk_ui.classic", "desk_ui.classic_job", "desk_ui.classic_guide", "desk_ui.classic_page",
                     "desk_ui.warroom_ai", "desk_ui.paper", "desk_ui.paper_job", "desk_ui.paper_page", "desk_ui.touch_page", "desk_ui.minute_k", "desk_ui.chips_plus", "desk_ui.team", "desk_ui.team_page",
                     "desk_ui.chips", "desk_ui.chips_job", "desk_ui.chips_page", "desk_ui.news"):
            mod = sys.modules.get(name)
            if mod is not None and getattr(mod, "REFRESH_REVISION", None) != "11120-r190":
                importlib.invalidate_caches()
                importlib.reload(mod)


_align_release()

# 本地模組要在 _align_release() 之後匯入，否則會綁到舊版函式
import gemini_client
from taiex_19modules import determine_market_light, calc_available_fund, generate_line_memo
from ai_research_agents import (
    compute_enhanced_backtest_metrics,
    render_stock_ai_agents_expander,
    render_ai_research_hub_mode,
)
from quant_enhancer import (
    render_single_stock_quant_expander,
    render_quant_enhancer_hub_mode,
)
from research_desk import render_research_desk_hub_mode
from desk_ui.daily_levels import excess_text as _excess_text
from desk_ui import outlook as _outlook
from tradermonty_suite import render_tradermonty_suite_hub_mode

_MOBILE_CHIP_IMPORT_ERR = ""
try:
    from mobile_chip_hub import render_mobile_chip_hub_mode, render_elliott_wave_panel
except Exception as _mc_exc:
    _MOBILE_CHIP_IMPORT_ERR = str(_mc_exc)

    def render_mobile_chip_hub_mode(*args, **kwargs):
        st.error(
            "⚠️ V11 行動即時籌碼決策室尚未完整載入，請確認 `mobile_chip_hub.py` 與 `requirements.txt` 已更新至專案根目錄。"
            f"詳細訊息：{_MOBILE_CHIP_IMPORT_ERR}"
        )

    def render_elliott_wave_panel(*args, **kwargs):
        st.warning(
            f"⚠️ V11 艾略特波浪三維度模組尚未載入（請確認 `mobile_chip_hub.py` 位於根目錄）：{_MOBILE_CHIP_IMPORT_ERR}"
        )
try:
    from macro_weekly_radar import render_compact_weekly_radar_strip
except Exception:
    render_compact_weekly_radar_strip = None

_WARROOM_IMPORT_ERR = ""
try:
    from daily_warroom_report import render_daily_warroom_report_mode
except Exception as _wr_exc:
    _WARROOM_IMPORT_ERR = str(_wr_exc)

    def render_daily_warroom_report_mode(*args, **kwargs):
        st.error(f"⚠️ V11.5 一鍵全戰報模組尚未載入，請確認 `daily_warroom_report.py` 位於根目錄：{_WARROOM_IMPORT_ERR}")

try:
    from sim_monitor_panel import render_sim_monitor_panel_mode
except Exception as _sm_exc:
    _SM_IMPORT_ERR = str(_sm_exc)

    def render_sim_monitor_panel_mode(*args, **kwargs):
        st.error(f"⚠️ V11.6 模擬盤唯讀監控面板尚未載入，請確認 `sim_monitor_panel.py` 位於根目錄：{_SM_IMPORT_ERR}")

try:
    from stock_analysis_v117 import render_stock_analysis_v117_mode
except Exception as _sa117_exc:
    _SA117_IMPORT_ERR = str(_sa117_exc)

    def render_stock_analysis_v117_mode(*args, **kwargs):
        st.error(f"⚠️ V11.7 深度個股分析模組尚未載入，請確認 `stock_analysis_v117.py` 位於根目錄：{_SA117_IMPORT_ERR}")



def _run_hidden_script(script_html: str) -> None:
    """V11.7：執行不可見的前端小腳本（自動刷新、保活心跳）。

    `st.components.v1.html` 已標示 2026-06-01 後移除；requirements 允許任何 1.x 版，
    Streamlit Cloud 重新部署時可能裝到已移除的版本，屆時整站無法啟動。
    新版改用同源 srcdoc 的 `st.iframe`（高度最小 1px），舊版才退回 components.html。
    """
    if hasattr(st, "iframe"):
        st.iframe(script_html, width=1, height=1)
    else:  # Streamlit < 1.5x
        import streamlit.components.v1 as _components
        _components.html(script_html, height=0, width=0)

from urllib.parse import quote
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

# 頁面配置
st.set_page_config(
    page_title="次日開市與即時量化決策站",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# V11.3 亮白高質感科技終端・雙平台 (iPhone iOS / Android) 響應式 CSS
st.markdown("""
<style>
    @keyframes v113Pulse {
        0% { box-shadow: 0 0 0 0 rgba(2, 132, 199, 0.72); opacity: 1; }
        70% { box-shadow: 0 0 0 6px rgba(2, 132, 199, 0); opacity: 0.65; }
        100% { box-shadow: 0 0 0 0 rgba(2, 132, 199, 0); opacity: 1; }
    }

    html, body, [data-testid="stAppViewContainer"], [data-testid="stApp"] {
        overflow-x: hidden !important;
        max-width: 100vw !important;
        min-height: 100dvh;
        overscroll-behavior-y: contain;
        -webkit-text-size-adjust: 100%;
        background-color: #F7F7F5 !important;
        color: #14171A !important;
        font-family: "Plus Jakarta Sans", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, sans-serif;
    }
    [data-testid="stHeader"] {
        background-color: rgba(247, 247, 245, 0.90) !important;
        backdrop-filter: blur(10px);
        -webkit-backdrop-filter: blur(10px);
    }
    .block-container {
        padding-top: calc(2.65rem + env(safe-area-inset-top, 0px)) !important;
        padding-bottom: calc(5.0rem + env(safe-area-inset-bottom, 0px)) !important;
        padding-left: max(0.65rem, env(safe-area-inset-left, 0px)) !important;
        padding-right: max(0.65rem, env(safe-area-inset-right, 0px)) !important;
        max-width: 100% !important;
        overflow-x: hidden !important;
    }
    h1 {
        font-size: 1.32rem !important;
        font-weight: 700 !important;
        line-height: 1.25 !important;
        margin-top: 0.1rem !important;
        margin-bottom: 0.35rem !important;
        padding: 0 !important;
        letter-spacing: -0.02em !important;
        color: #14171A;
    }
    h2 {
        font-size: 1.12rem !important;
        font-weight: 700 !important;
        letter-spacing: -0.015em !important;
        margin-top: 0.3rem !important;
        margin-bottom: 0.25rem !important;
    }
    h3 {
        font-size: 1.0rem !important;
        font-weight: 700 !important;
    }

    /* Quiet Precision Terminal — 晨光瓷白極淨頂欄 */
    .v113-topbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        background: #FFFFFF;
        border: 1px solid #E2E5E9;
        border-radius: 12px;
        padding: 9px 16px;
        margin-bottom: 7px;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
    }
    .v113-brand {
        display: flex;
        align-items: center;
        gap: 8px;
        min-width: 0;
    }
    .v113-brand-title {
        font-size: 1.04rem;
        font-weight: 700;
        color: #14171A;
        letter-spacing: -0.02em;
        white-space: nowrap;
    }
    .v113-ver-pill {
        font-size: 0.7rem;
        font-weight: 600;
        font-family: "JetBrains Mono", ui-monospace, monospace;
        color: #525A65;
        background: #F1F2EE;
        border: 1px solid #E2E5E9;
        border-radius: 4px;
        padding: 1px 6px;
        white-space: nowrap;
    }
    .v113-live-tag {
        display: flex;
        align-items: center;
        gap: 5px;
        font-size: 0.72rem;
        font-weight: 600;
        color: #525A65;
        white-space: nowrap;
    }
    .v113-pulse-dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: #0F5C6E;
        animation: v113Pulse 2.4s infinite;
        flex-shrink: 0;
    }
    /* V11.7：行情未連線時改為靜止灰點，不再假裝 Live */
    .v113-pulse-dot.v113-idle { background: #7C8592 !important; animation: none !important; }
    /* V11.7：尊重系統「減少動態效果」設定；鍵盤操作時保留清楚焦點框 */
    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
    }
    button:focus-visible, a:focus-visible, input:focus-visible, textarea:focus-visible,
    [role="tab"]:focus-visible, [role="radio"]:focus-visible {
        outline: 2px solid #0F5C6E !important;
        outline-offset: 2px !important;
    }

    /* 單行戰情脈動條（零捲動首屏重點・Quiet Precision Daylight Porcelain） */
    .v113-ticker-pill {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 4px 10px;
        background: #FFFFFF;
        border: 1px solid #E2E5E9;
        border-radius: 10px;
        padding: 6px 12px;
        margin-bottom: 8px;
        font-size: 0.76rem;
        color: #525A65;
        font-variant-numeric: tabular-nums;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
    }
    .v113-topbar {flex-wrap:wrap;gap:4px;height:auto;}
    .v113-topbar .v113-live-tag {font-size:.72rem;white-space:normal;}
    .v113-ticker-item small {font-size:0.68rem;}
    .v113-ticker-pill .v113-ticker-item {flex-wrap:wrap;white-space:normal;max-width:100%;}
    .v113-ticker-item {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        white-space: nowrap;
    }

    /* 兩層單手拇指導航：支援橫向平滑滑動膠囊列 */
    div[data-testid="stButtonGroup"] {
        width: 100% !important;
        overflow-x: auto !important;
        -webkit-overflow-scrolling: touch !important;
        scrollbar-width: none !important;
        padding-bottom: 2px;
    }
    div[data-testid="stButtonGroup"]::-webkit-scrollbar {
        display: none !important;
    }
    div[data-testid="stButtonGroup"] > div {
        flex-wrap: nowrap !important;
        width: max-content !important;
        min-width: 100% !important;
        gap: 5px !important;
    }
    div[data-testid="stButtonGroup"] button {
        min-height: 42px !important;
        padding: 0.35rem 0.72rem !important;
        font-size: 0.86rem !important;
        font-weight: 700 !important;
        border-radius: 10px !important;
        white-space: nowrap !important;
        flex: 1 0 auto !important;
        touch-action: manipulation !important;
        -webkit-tap-highlight-color: transparent !important;
    }

    /* 允許走勢圖在手機橫向平滑滑動 */
    div[data-testid="stVegaLiteChart"] {
        overflow-x: auto !important;
        overflow-y: hidden !important;
        -webkit-overflow-scrolling: touch !important;
        touch-action: pan-x !important;
        width: 100% !important;
        display: block !important;
        padding-bottom: 4px;
    }

    /* 手機端響應式核心：允許 3/4 欄自動折行成雙欄或單欄，徹底杜絕文字與數字截斷 */
    @media (max-width: 768px) {
        div[data-testid="stHorizontalBlock"] {
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: wrap !important;
            gap: 0.42rem !important;
            width: 100% !important;
            max-width: 100% !important;
            box-sizing: border-box !important;
        }
        div[data-testid="stColumn"], div[data-testid="column"] {
            flex: 1 1 calc(50% - 0.3rem) !important;
            min-width: 138px !important;
            max-width: 100% !important;
            box-sizing: border-box !important;
        }
        div[data-testid="stVerticalBlock"] {
            min-width: 0 !important;
            width: 100% !important;
            max-width: 100% !important;
            box-sizing: border-box !important;
        }
        div[data-testid="stTabs"] [role="tablist"] {
            overflow-x: auto !important;
            flex-wrap: nowrap !important;
            -webkit-overflow-scrolling: touch !important;
            scrollbar-width: none !important;
            padding-bottom: 4px !important;
        }
        div[data-testid="stTabs"] [role="tablist"]::-webkit-scrollbar {
            display: none !important;
        }
        div[data-testid="stTabs"] [role="tab"] {
            flex: 0 0 auto !important;
            white-space: nowrap !important;
            font-size: 0.85rem !important;
            padding: 0.38rem 0.65rem !important;
            min-height: 42px !important;
        }
        div[data-testid="stDataFrame"], div[data-testid="stTable"] {
            width: 100% !important;
            max-width: 100% !important;
            overflow-x: auto !important;
            -webkit-overflow-scrolling: touch !important;
        }
        div[data-testid="stExpander"] summary p {
            white-space: normal !important;
            word-break: break-word !important;
            line-height: 1.38 !important;
        }
    }

    /* 按鈕永不截斷（自動換行＋44px 雙平台觸控熱區） */
    div.stButton, div[data-testid="stLinkButton"] {
        width: 100% !important;
        min-width: 0 !important;
        max-width: 100% !important;
    }
    div.stButton > button,
    div[data-testid="stFormSubmitButton"] > button,
    div[data-testid="stLinkButton"] > a {
        width: 100% !important;
        min-width: 0 !important;
        max-width: 100% !important;
        min-height: 44px !important;
        height: auto !important;
        font-size: 0.9rem !important;
        font-weight: 700 !important;
        border-radius: 10px !important;
        margin: 0 !important;
        margin-bottom: 0.18rem !important;
        padding: 0.42rem 0.58rem !important;
        line-height: 1.3 !important;
        white-space: normal !important;
        word-break: break-word !important;
        overflow: visible !important;
        text-overflow: clip !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
        box-sizing: border-box !important;
        text-decoration: none !important;
        touch-action: manipulation;
        -webkit-tap-highlight-color: transparent;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
    }
    div.stButton > button p,
    div[data-testid="stFormSubmitButton"] > button p,
    div[data-testid="stLinkButton"] > a p {
        white-space: normal !important;
        word-break: break-word !important;
        overflow: visible !important;
        text-overflow: clip !important;
        line-height: 1.3 !important;
        margin: 0 !important;
    }

    /* iPhone Safari 輸入框防自動放大 */
    input, select, textarea, [data-baseweb="input"] input {
        font-size: 16px !important;
    }
    button, [role="button"], [data-baseweb="tab"] {
        touch-action: manipulation;
        -webkit-tap-highlight-color: transparent;
    }
    div.stTextInput > div > div > input {
        height: 2.85rem !important;
        font-size: 16px !important;
        border-radius: 10px !important;
    }

    /* Metric 卡片零省略號截斷（Quiet Precision 純白浮雕） */
    div[data-testid="stMetric"] {
        background: #FFFFFF;
        border: 1px solid #E2E5E9;
        padding: 0.55rem 0.65rem !important;
        border-radius: 12px;
        margin-bottom: 0.25rem;
        min-width: 0 !important;
        overflow: visible !important;
        box-sizing: border-box !important;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
    }
    div[data-testid="stMetricLabel"],
    div[data-testid="stMetricLabel"] * {
        font-size: 0.82rem !important;
        font-weight: 600 !important;
        white-space: normal !important;
        word-break: break-word !important;
        overflow: visible !important;
        text-overflow: clip !important;
        line-height: 1.3 !important;
    }
    div[data-testid="stMetricValue"],
    div[data-testid="stMetricValue"] * {
        font-size: 1.15rem !important;
        font-weight: 800 !important;
        font-family: "JetBrains Mono", ui-monospace, monospace !important;
        white-space: normal !important;
        word-break: break-word !important;
        overflow: visible !important;
        text-overflow: clip !important;
        line-height: 1.25 !important;
        font-variant-numeric: tabular-nums;
    }
    div[data-testid="stMetricDelta"],
    div[data-testid="stMetricDelta"] * {
        font-size: 0.8rem !important;
        white-space: normal !important;
        word-break: break-word !important;
        overflow: visible !important;
        text-overflow: clip !important;
        line-height: 1.28 !important;
        font-variant-numeric: tabular-nums;
    }

    div[data-testid="stExpander"] {
        border: 1px solid #E2E5E9 !important;
        border-radius: 12px !important;
        background: #FFFFFF !important;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
    }
    .streamlit-expanderHeader {
        font-size: 0.94rem !important;
        font-weight: 700 !important;
        border-radius: 12px !important;
        padding: 0.48rem 0.75rem !important;
    }
    /* 嚴格保護摺疊箭頭圖示專用字型，杜絕 _arrow_right / _arrow_down 文字異常 */
    [data-testid="stExpanderToggleIcon"],
    [data-testid="stExpanderToggleIcon"] * {
        font-family: "Material Symbols Rounded", "Material Icons" !important;
        font-style: normal !important;
        font-weight: normal !important;
        text-transform: none !important;
        letter-spacing: normal !important;
        word-wrap: normal !important;
        white-space: nowrap !important;
        direction: ltr !important;
        -webkit-font-smoothing: antialiased !important;
        text-rendering: optimizeLegibility !important;
    }

    /* 行動自適應卡片網格（Quiet Precision 純白浮雕） */
    .m-card-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 0.48rem;
        width: 100%;
        margin: 0.35rem 0 0.55rem 0;
        box-sizing: border-box;
    }
    .m-stat-card {
        background: #FFFFFF;
        border: 1px solid #E2E5E9;
        border-radius: 12px;
        padding: 0.64rem 0.74rem;
        min-width: 0;
        box-sizing: border-box;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
    }
    .m-stat-wide { grid-column: 1 / -1; }
    .m-stat-lbl {
        font-size: 0.78rem;
        color: #525A65;
        font-weight: 600;
        line-height: 1.3;
        word-break: break-word;
    }
    .m-stat-val {
        font-size: 1.15rem;
        font-weight: 800;
        color: #14171A;
        line-height: 1.28;
        margin-top: 0.2rem;
        font-family: "JetBrains Mono", ui-monospace, monospace;
        font-variant-numeric: tabular-nums;
        word-break: break-word;
    }
    .m-stat-sub {
        font-size: 0.78rem;
        font-weight: 700;
        margin-top: 0.2rem;
        line-height: 1.3;
        font-variant-numeric: tabular-nums;
        word-break: break-word;
    }

    /* 大盤統計表：Quiet Precision 卡片＋左右防斷詞對齊 */
    .yahoo-stat-box {
        background: #FFFFFF;
        border: 1px solid #E2E5E9;
        border-radius: 12px;
        padding: 0.65rem 0.85rem;
        font-size: 0.88rem;
        line-height: 1.5;
        color: #14171A;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
    }
    .yahoo-stat-row {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        flex-wrap: wrap;
        gap: 0.25rem 0.6rem;
        border-bottom: 1px dashed #E2E5E9;
        padding: 0.36rem 0;
    }
    .yahoo-stat-row:last-child { border-bottom: none; }
    .yahoo-stat-label {
        flex-shrink: 0;
        white-space: nowrap;
        color: #525A65;
        font-weight: 600;
    }
    .yahoo-stat-val {
        margin-left: auto;
        text-align: right;
        font-family: "JetBrains Mono", ui-monospace, monospace;
        font-variant-numeric: tabular-nums;
        word-break: keep-all;
    }

    .tw-up { color: #C8233F; font-weight: 700; }
    .tw-down { color: #047857; font-weight: 700; }   /* R11.4：對比 5.5:1（台股紅漲綠跌） */
    .tw-flat { color: #525A65; font-weight: 700; }

    .macro-alert-card {
        background: #FDF4F5;
        border: 1px solid rgba(200, 35, 63, 0.28);
        border-radius: 12px;
        padding: 0.72rem 0.88rem;
        margin-bottom: 0.6rem;
        font-size: 0.88rem;
        line-height: 1.55;
        color: #14171A;
        word-break: break-word;
    }

    .inst-report-box {
        background: #F4F9FA;
        border: 1px solid rgba(15, 92, 110, 0.28);
        border-radius: 12px;
        padding: 0.7rem 0.9rem;
        margin-bottom: 0.55rem;
        font-size: 0.9rem;
        line-height: 1.55;
        color: #14171A;
    }

    .daytrade-card {
        background: #FDF8EF;
        border: 1px solid rgba(184, 107, 0, 0.32);
        border-radius: 12px;
        padding: 0.65rem 0.85rem;
        margin-bottom: 0.55rem;
        font-size: 0.9rem;
        line-height: 1.55;
        color: #14171A;
    }
</style>
""", unsafe_allow_html=True)

TAIPEI_TZ = timezone(timedelta(hours=8))

# ----------------- 全市場股票中文名稱對照字典 -----------------
GLOBAL_STOCK_NAMES = {
    "2330.TW": "台積電", "2330": "台積電",
    "2317.TW": "鴻海", "2317": "鴻海",
    "2454.TW": "聯發科", "2454": "聯發科",
    "2382.TW": "廣達", "2382": "廣達",
    "2308.TW": "台達電", "2308": "台達電",
    "6669.TW": "緯穎", "6669": "緯穎",
    "2881.TW": "富邦金", "2881": "富邦金",
    "2882.TW": "國泰金", "2882": "國泰金",
    "2891.TW": "中信金", "2891": "中信金",
    "2886.TW": "兆豐金", "2886": "兆豐金",
    "2884.TW": "玉山金", "2884": "玉山金",
    "2885.TW": "元大金", "2885": "元大金",
    "2603.TW": "長榮", "2603": "長榮",
    "2609.TW": "陽明", "2609": "陽明",
    "2615.TW": "萬海", "2615": "萬海",
    "3008.TW": "大立光", "3008": "大立光",
    "3017.TW": "奇鋐", "3017": "奇鋐",
    "3324.TWO": "雙鴻", "3324": "雙鴻",
    "3231.TW": "緯創", "3231": "緯創",
    "2357.TW": "華碩", "2357": "華碩",
    "2379.TW": "瑞昱", "2379": "瑞昱",
    "3034.TW": "聯詠", "3034": "聯詠",
    "3711.TW": "日月光", "3711": "日月光",
    "2618.TW": "長榮航", "2618": "長榮航",
    "2610.TW": "華航", "2610": "華航",
    "2303.TW": "聯電", "2303": "聯電",
    "2412.TW": "中華電", "2412": "中華電",
    "2002.TW": "中鋼", "2002": "中鋼",
    "1519.TW": "華城", "1519": "華城",
    "1513.TW": "中興電", "1513": "中興電",
    "2345.TW": "智邦", "2345": "智邦",
    "6488.TWO": "環球晶", "6488": "環球晶",
    "3293.TWO": "鈊象", "3293": "鈊象",
    "8299.TWO": "群聯", "8299": "群聯",
    "3529.TWO": "力旺", "3529": "力旺",
    "5274.TWO": "信驊", "5274": "信驊",
    "1815.TWO": "富喬", "1815": "富喬",
    "3016.TW": "嘉晶", "3016": "嘉晶",
    "6182.TWO": "合晶", "6182": "合晶",
    "0050.TW": "元大台灣50", "0050": "元大台灣50",
    "006208.TW": "富邦台50", "006208": "富邦台50",
    "0056.TW": "元大高股息", "0056": "元大高股息",
    "00878.TW": "國泰高股息", "00878": "國泰高股息",
    "00919.TW": "群益高息", "00919": "群益高息",
    "00929.TW": "復華科技優息", "00929": "復華科技優息",
    "00940.TW": "元大價值高息", "00940": "元大價值高息",
    "00713.TW": "元大高息低波", "00713": "元大高息低波",
    "00757.TW": "統一FANG+", "00757": "統一FANG+",
    "00830.TW": "國泰費半", "00830": "國泰費半",
    "00662.TW": "富邦NASDAQ", "00662": "富邦NASDAQ",
    "00679B.TWO": "元大美債20", "00679B": "元大美債20",
    "00687B.TWO": "國泰美債20", "00687B": "國泰美債20",
    "NVDA": "輝達", "AAPL": "蘋果", "MSFT": "微軟", "TSLA": "特斯拉",
    "GOOGL": "谷歌", "GOOG": "谷歌", "AMZN": "亞馬遜", "META": "Meta",
    "AMD": "超微", "TSM": "台積電ADR", "AVGO": "博通", "QCOM": "高通",
    "INTC": "英特爾", "ARM": "安謀", "SMCI": "美超微", "NFLX": "網飛",
    "MU": "美光", "ASML": "艾司摩爾", "PLTR": "Palantir", "COIN": "Coinbase",
    "8039.TW": "台虹", "8039": "台虹",
    "00631L.TW": "元大台灣50正2", "00631L": "元大台灣50正2",
    "2466.TW": "冠西電", "2466": "冠西電",
    "3163.TWO": "波若威", "3163": "波若威",
    "7765.TW": "中華資安", "7765": "中華資安",
    "6690.TWO": "安碁資訊", "6690": "安碁資訊",
    "2404.TW": "漢唐", "2404": "漢唐",
    "6196.TW": "帆宣", "6196": "帆宣",
    "5434.TW": "崇越", "5434": "崇越",
    "3680.TWO": "家登", "3680": "家登",
    "1560.TW": "中砂", "1560": "中砂",
    "3653.TW": "健策", "3653": "健策",
    "2368.TW": "金像電", "2368": "金像電",
    "2449.TW": "京元電子", "2449": "京元電子",
    "6213.TW": "聯茂", "6213": "聯茂",
    "3105.TWO": "穩懋", "3105": "穩懋",
    "8358.TWO": "金居", "8358": "金居",
    "2408.TW": "南亞科", "2408": "南亞科",
    "3260.TWO": "威剛", "3260": "威剛",
    "2344.TW": "華邦電", "2344": "華邦電",
    "00981A.TW": "主動統一台股增長", "00981A": "主動統一台股增長",
    "^TWII": "加權指數", "WTX=F": "台指期貨"
}

def get_stock_display_label(ticker: str, is_fav=False):
    t_upper = ticker.strip().upper()
    clean_code = t_upper.removesuffix(".TWO").removesuffix(".TW")
    name = GLOBAL_STOCK_NAMES.get(t_upper, GLOBAL_STOCK_NAMES.get(clean_code, ""))
    prefix = "⭐ " if is_fav else ""
    if name:
        return f"{prefix}{name} ({clean_code})"
    return f"{prefix}{clean_code}"

# ----------------- 隱私化本機偏好儲存引擎 (完全去識別化) -----------------
SETTINGS_FILE = "user_settings.json"

def get_default_settings():
    return {
        "tw_favorites": ["2330.TW", "2454.TW", "2317.TW", "0050.TW"],
        "tw_recent": ["2330.TW", "2454.TW"],
        "us_favorites": ["NVDA", "AAPL", "MSFT", "TSLA"],
        "us_recent": ["NVDA", "AAPL"],
        "capital_tw": 1000000,
        "capital_us": 50000,
        "capital_fut": 1000000,
        "risk_pct": 1.0,
        "daytrade_fee_discount": 0.28,
        "personal_note": "",
        "font_scale": "標準字體 (100%)",
        "ui_theme": "極淨白・科技終端 (亮白高質感・推薦)",
        "last_active": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")
    }

def validate_and_sanitize_settings(data, default_s=None):
    if default_s is None:
        default_s = get_default_settings()
    if not isinstance(data, dict):
        return default_s.copy()
    sanitized = {}
    
    val_tw = safe_float(data.get("capital_tw"), default=default_s["capital_tw"])
    sanitized["capital_tw"] = max(min(val_tw, 1_000_000_000.0), 10_000.0)
    
    val_us = safe_float(data.get("capital_us"), default=default_s["capital_us"])
    sanitized["capital_us"] = max(min(val_us, 100_000_000.0), 1_000.0)
    
    val_fut = safe_float(data.get("capital_fut"), default=default_s["capital_fut"])
    sanitized["capital_fut"] = max(min(val_fut, 1_000_000_000.0), 10_000.0)
    
    val_risk = safe_float(data.get("risk_pct"), default=default_s["risk_pct"])
    sanitized["risk_pct"] = max(min(val_risk, 5.0), 0.5)   # 與輸入欄範圍一致
    
    val_disc = safe_float(data.get("daytrade_fee_discount"), default=default_s["daytrade_fee_discount"])
    sanitized["daytrade_fee_discount"] = max(min(val_disc, 1.0), 0.10)
    
    sanitized["personal_note"] = str(data.get("personal_note", ""))[:500]
    valid_scales = ["標準字體 (100%)", "舒適護眼大字 (115%・推薦)", "清晰長輩超大字 (130%)"]
    raw_scale = str(data.get("font_scale", default_s.get("font_scale", "標準字體 (100%)")))
    sanitized["font_scale"] = raw_scale if raw_scale in valid_scales else "標準字體 (100%)"

    raw_theme = str(data.get("ui_theme", default_s.get("ui_theme", "極淨白・科技終端 (亮白高質感・推薦)")))
    if "Muse" in raw_theme:
        sanitized["ui_theme"] = "深空曜石・Muse 玻璃流光"
    elif "深空" in raw_theme:
        sanitized["ui_theme"] = "深空曜石 (機構深色)"
    else:
        sanitized["ui_theme"] = "極淨白・科技終端 (亮白高質感・推薦)"
    
    for list_key in ["tw_favorites", "tw_recent", "us_favorites", "us_recent"]:
        raw_list = data.get(list_key, default_s[list_key])
        if isinstance(raw_list, list):
            clean_list = []
            for item in raw_list:
                s_item = str(item).strip().upper()
                if 1 <= len(s_item) <= 15 and re.match(r"^[A-Z0-9\.\^\=]+$", s_item):
                    if s_item not in clean_list:
                        clean_list.append(s_item)
            sanitized[list_key] = clean_list[:20]
        else:
            sanitized[list_key] = default_s[list_key].copy()
            
    sanitized["last_active"] = str(data.get("last_active", datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")))[:25]
    return sanitized

def get_session_settings_path() -> str:
    if "session_uid" not in st.session_state:
        st.session_state.session_uid = uuid.uuid4().hex[:10]
    return f"user_settings_{st.session_state.session_uid}.json"

def get_user_data():
    if "user_data" not in st.session_state:
        default_s = get_default_settings()
        sess_file = get_session_settings_path()
        if os.path.exists(sess_file):
            try:
                with open(sess_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    st.session_state.user_data = validate_and_sanitize_settings(loaded, default_s)
                    return st.session_state.user_data
            except Exception as e:
                logging.warning(f"讀取隔離使用者設定檔異常: {e}")
        st.session_state.user_data = default_s.copy()
    return st.session_state.user_data

def save_user_data():
    if "user_data" in st.session_state:
        try:
            sess_file = get_session_settings_path()
            st.session_state.user_data["last_active"] = datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")
            with open(sess_file, "w", encoding="utf-8") as f:
                json.dump(st.session_state.user_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logging.warning(f"寫入隔離使用者設定檔異常: {e}")

def add_recent_history(market: str, ticker: str):
    data = get_user_data()
    key = f"{market}_recent"
    ticker = ticker.strip().upper()
    if ticker in data[key]:
        data[key].remove(ticker)
    data[key].insert(0, ticker)
    data[key] = data[key][:6]
    save_user_data()

def clear_recent_history(market: str):
    data = get_user_data()
    key = f"{market}_recent"
    data[key] = []
    save_user_data()

def toggle_favorite_stock(market: str, ticker: str):
    data = get_user_data()
    key = f"{market}_favorites"
    ticker = ticker.strip().upper()
    if ticker in data[key]:
        data[key].remove(ticker)
    else:
        data[key].append(ticker)
    save_user_data()

# ----------------- 關鍵市場戰情焦點快訊與即時外電 -----------------
BRIEFING_FILE = "market_briefings.json"

DEFAULT_STRATEGIC_BRIEFING = {
    "title": "🔥 關鍵戰情焦點：台股關鍵整數關卡攻防 vs 總經外資籌碼動向",
    "content": (
        "台股短線正處於關鍵位階劇烈洗盤與技術面修正期，多空交戰核心在於外資籌碼流向與美股科技股財報展望。\n\n"
        "📌 **核心操作應變劇本**：\n"
        "• 指數站穩月線 (20MA) 偏多輪動操作；跌破月線則提高現金水位並嚴守停損。\n"
        "• 開盤 15 分鐘區間與 VWAP 均價線只用來觀察強弱；本站不建議當沖。"
    ),
    "author": "系統策略中心",
    "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M"),
    "level": "critical",
    "is_manual": False
}

def load_market_briefing():
    if "local_pinned_briefing" in st.session_state:
        return st.session_state["local_pinned_briefing"]
    if os.path.exists(BRIEFING_FILE):
        try:
            with open(BRIEFING_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and "content" in data:
                    return data
        except Exception:
            pass
    return DEFAULT_STRATEGIC_BRIEFING.copy()

def save_market_briefing(title: str, content: str, author: str, is_manual: bool = True, provided_pin: str = "", force_local: bool = False):
    new_b = {
        "title": str(title).strip(),
        "content": str(content).strip(),
        "author": str(author).strip() or "系統策略中心",
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M"),
        "level": "critical",
        "is_manual": is_manual
    }
    
    if force_local:
        st.session_state["local_pinned_briefing"] = new_b
        return {"status": "success", "scope": "local"}
        
    admin_pin = None
    try:
        admin_pin = st.secrets.get("ADMIN_PIN")
    except Exception:
        pass
    if not admin_pin:
        admin_pin = os.environ.get("ADMIN_PIN")
        
    if not admin_pin:
        st.session_state["local_pinned_briefing"] = new_b
        return {"status": "success", "scope": "local_fallback"}
        
    if str(provided_pin) == str(admin_pin):
        try:
            with open(BRIEFING_FILE, "w", encoding="utf-8") as f:
                json.dump(new_b, f, ensure_ascii=False, indent=2)
            return {"status": "success", "scope": "global"}
        except Exception as e:
            logging.error(f"寫入全域戰情檔失敗: {e}", exc_info=True)
            return {"status": "error", "message": f"寫入檔案失敗: {e}"}
    else:
        return {"status": "error", "message": "密碼錯誤，拒絕發布"}

# ----------------- 全頻道即時外電情報站核心引擎 (彭博/LINE TODAY/路透/台美股・5分鐘快取隔離) -----------------
GLOBAL_NEWS_CHANNELS = {
    "📰 彭博社 Bloomberg": "彭博 OR Bloomberg 財經 OR 彭博新聞",
    "💬 LINE TODAY 財經": "LINE TODAY 財經 OR LINE TODAY 理財 OR LINE TODAY 股市",
    "🌐 路透社 Reuters": "路透 OR Reuters 財經 OR 路透社",
    "🇹🇼 國內主流權威財經": "鉅亨網 OR 經濟日報 OR 工商時報 台股",
    "🔥 科技與半導體 (AI)": "台積電 OR 輝達 OR 費城半導體 OR NVDA OR TSM OR ASML OR AI伺服器",
    "🏛️ 宏觀總經與利率": "聯準會 OR CPI OR 美債殖利率 OR 降息 OR 非農 OR 國安基金",
    "⚡ 台股與籌碼期指": "台股 OR 加權指數 OR 外資買賣超 OR 台指期 OR 限空令 OR 官股",
    "🇺🇸 華爾街美股焦點": "美股 OR 那斯達克 OR 標普500 OR 科技股財報 OR 特斯拉"
}

@st.cache_data(ttl=300, show_spinner=False)
def fetch_categorized_news(query_str: str, max_items: int = 15):
    """
    極低資源消耗外電聚合引擎：
    - 5 分鐘伺服器快取保護 (TTL=300)
    - 輕量純 XML 解析 (單次小於 40KB，完全免伺服器重度負擔)
    """
    encoded_q = quote(query_str)
    url = f"https://news.google.com/rss/search?q={encoded_q}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    items = []
    try:
        r = requests.get(url, headers=headers, timeout=(2.0, 3.5))
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            # R11.4：Google News 搜尋「Bloomberg」常回傳基金／ETF 報價頁（如「Corgi Bloomberg 3000 ETF 表現記錄」），
            # 不是新聞；先過濾再取前 max_items 則，並依發布時間新到舊排序。
            junk = re.compile(r"(ETF|基金|指數|Index|Fund)[^｜|]*\(|表現記錄|損益表|資產負債表|現金流量表|風險 - Yahoo|歷史資料|走勢圖 -|報價 -")
            for item in [i for i in root.findall("./channel/item") if not junk.search(i.findtext("title", default=""))][:max_items]:
                title = item.findtext("title", default="無標題")
                link = item.findtext("link", default="#")
                pub_date = item.findtext("pubDate", default="")
                source_el = item.find("source")
                source_name = source_el.text if source_el is not None else "外電快訊"
                clean_date = pub_date[:22] if pub_date else "即時"
                items.append({
                    "title": title,
                    "link": link,
                    "source": source_name,
                    "published_rfc": pub_date,
                    "pub_date": clean_date
                })
    except Exception:
        pass
    try:
        from email.utils import parsedate_to_datetime as _p
        items.sort(key=lambda x: _p(x["published_rfc"]).timestamp() if x.get("published_rfc") else 0, reverse=True)
    except Exception:
        pass
    # R11.4：同標題（如每日「彭博新聞午間分享」）只留最新一則
    seen, uniq = set(), []
    for it in items:
        key = re.sub(r"\s+", "", str(it.get("title", "")))
        if key not in seen:
            seen.add(key)
            uniq.append(it)
    return uniq

@st.cache_data(ttl=180, show_spinner=False)
def fetch_live_macro_rss(query_str: str = "台股 OR 美股 OR CPI OR 聯準會 OR 台積電 OR 費半"):
    return fetch_categorized_news(query_str, max_items=8)

def render_news_hub_widget(show_pin_btn: bool = False, key_prefix: str = "hub"):
    """
    全頻道即時外電情報站 UI 渲染器 (R13.6 視覺動態化：3 秒脈動總覽、快速篩選膠囊、白話連動卡片與一鍵置頂)
    """
    from desk_ui import news_hub as _nh

    _dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))

    c_sel, c_refresh = st.columns([3.0, 1.0])
    with c_sel:
        channel_names = list(GLOBAL_NEWS_CHANNELS.keys())
        selected_ch = st.selectbox(
            "選擇即時外電情報頻道",
            channel_names,
            index=0,
            key=f"{key_prefix}_channel_select",
            label_visibility="collapsed"
        )
    with c_refresh:
        if st.button("🔄 刷新外電", key=f"{key_prefix}_btn_refresh_news", use_container_width=True):
            fetch_categorized_news.clear()
            fetch_live_macro_rss.clear()
            st.rerun()

    custom_q = st.text_input(
        "自訂關鍵字速查",
        placeholder="🔍 或輸入自訂關鍵字（例：彭博、LINE TODAY、ASML、美超微、降息...）",
        key=f"{key_prefix}_custom_query_in",
        label_visibility="collapsed"
    )

    active_query = custom_q.strip() if custom_q.strip() else GLOBAL_NEWS_CHANNELS[selected_ch]
    articles = fetch_categorized_news(active_query, max_items=12)

    # 3 秒外電脈動總覽（情緒拔河條＋熱門主題分布條）
    st.markdown(
        _nh.news_pulse_html(articles, channel_label=selected_ch.split(" ", 1)[-1], dark=_dark),
        unsafe_allow_html=True,
    )

    if articles:
        filter_opts = ["全部", "2 小時內即時", "偏多焦點", "警戒留意"]
        if hasattr(st, "segmented_control"):
            picked_filter = st.segmented_control(
                "外電快篩",
                options=filter_opts,
                default="全部",
                key=f"{key_prefix}_news_filter",
                label_visibility="collapsed",
            ) or "全部"
        else:
            picked_filter = st.radio(
                "外電快篩",
                options=filter_opts,
                horizontal=True,
                key=f"{key_prefix}_news_filter",
                label_visibility="collapsed",
            )

        filtered = []
        for a_item in articles:
            info = _nh.classify_article(a_item)
            if picked_filter == "2 小時內即時" and not info["is_hot"]:
                continue
            if picked_filter == "偏多焦點" and info["tone"] != "bull":
                continue
            if picked_filter == "警戒留意" and info["tone"] != "risk":
                continue
            filtered.append(a_item)

        st.caption(f"📡 檢索來源：`{active_query}` ｜ 顯示 {len(filtered)} / {len(articles)} 則即時外電")
        if not filtered:
            st.info(f"目前「{picked_filter}」條件下沒有符合新聞，請點「全部」檢視完整清單。")
            return

        # 2 欄卡片流（手機自動折疊為單欄）
        for row_start in range(0, len(filtered), 2):
            pair = filtered[row_start:row_start + 2]
            cols = st.columns(len(pair))
            for col_i, a_item in enumerate(pair):
                idx_a = row_start + col_i
                with cols[col_i]:
                    st.markdown(_nh.news_card_html(a_item, idx_a, dark=_dark), unsafe_allow_html=True)
                    if show_pin_btn:
                        if st.button("📌 置頂到首頁戰情", key=f"{key_prefix}_pin_{idx_a}", use_container_width=True, help="鎖定此新聞為首頁頂部戰情焦點"):
                            pin_val = st.session_state.get("brief_admin_pass_in", "")
                            res = save_market_briefing(
                                f"🔥 外電快訊：{a_item['title'][:28]}...",
                                f"【外電焦點】{a_item['title']}（來源：{a_item['source']} ｜ {a_item['pub_date']}）\n\n請密切留意該事件對台指期夜盤、美股科技股與次日開盤跳空之連動影響。",
                                "外電戰情中心",
                                is_manual=True,
                                provided_pin=pin_val
                            )
                            if res["status"] == "error":
                                st.error(res["message"])
                            else:
                                msg = "全域發布成功" if res["scope"] == "global" else "僅在個人畫面置頂成功"
                                st.success(msg)
                                time.sleep(0.5)
                                st.rerun()
    else:
        st.info("⚪ 目前暫無該關鍵字或頻道之即時外電，請稍候再試或點擊「🔄 刷新外電」。")

def get_auto_market_briefing(df_market_obj, df_sox_obj, forex_obj, snapshot=None):
    cur_saved = load_market_briefing()
    if cur_saved.get("is_manual", False):
        try:
            up_dt = datetime.strptime(cur_saved.get("updated_at", "2000-01-01 00:00"), "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI_TZ)
            if datetime.now(TAIPEI_TZ) - up_dt < timedelta(hours=2):
                return cur_saved
        except Exception:
            pass

    rss_list = fetch_live_macro_rss("台股 OR 費半 OR 台積電 OR 聯準會 OR 外資")
    top_news = rss_list[0] if rss_list else None

    # V11.7：取不到即時資料時一律顯示 ★待核對，不再以 0 點、0.00% 或 32.00 代入
    tw_txt, ma20_txt, tw_short = "★待核對", "★待核對", "★待核對"
    if df_market_obj is not None and not df_market_obj.empty:
        tw_p = safe_float(df_market_obj.iloc[-1]['Close'])
        if tw_p > 0:
            tw_txt, tw_short = f"{tw_p:,.2f} 點", f"{tw_p:,.0f}"
        if 'MA20' in df_market_obj.columns:
            tw_ma20 = safe_float(df_market_obj['MA20'].iloc[-1])
            if tw_ma20 > 0:
                ma20_txt = f"{tw_ma20:,.2f}"
    sox_txt = "★待核對"
    if df_sox_obj is not None and len(df_sox_obj) >= 2:
        sox_chg = ((df_sox_obj['Close'].iloc[-1] - df_sox_obj['Close'].iloc[-2]) / (df_sox_obj['Close'].iloc[-2] + 1e-9)) * 100.0
        sox_txt = f"{sox_chg:+.2f}%"

    if snapshot is not None:
        index = snapshot.get("index")
        if index and index["usable"]:
            tw_short = f"{index['price']:,.0f}"
            tw_txt = f"{index['price']:,.2f} 點（{index['time']}）"
        elif index and index.get("price"):
            # R11.4：這一輪證交所沒回應時，標明是上一筆報價與時間，不整段改成 ★待核對
            tw_short = f"{index['price']:,.0f}"
            tw_txt = f"{index['price']:,.2f} 點（{index.get('time', '')}・{index.get('status') or '延遲參考'}）"
        elif tw_txt != "★待核對":
            tw_txt = f"{tw_txt}（日線收盤參考）"
    twd_r = forex_obj.get('twd_rate') if isinstance(forex_obj, dict) else None
    twd_txt = f"{twd_r:.2f}" if twd_r else "★待核對"

    if top_news:
        auto_title = f"🔥 即時焦點外電：{top_news['title'][:32]}..."
        auto_content = (
            f"【最新外電】**{top_news['title']}**（來源：{top_news['source']} ｜ {top_news['pub_date']}）\n\n"
            f"📊 **即時盤勢連動**：加權指數報 **{tw_txt}**（月線 20MA 防守點：**{ma20_txt}** 點），"
            f"費半波動 **{sox_txt}**，美元兌新台幣報 **{twd_txt}**。\n\n"
            f"📌 **操作指引**：留意開盤跳空幅度與分時 VWAP 均價線支撐，嚴守停損與部位紀律（不建議追高、放空或當沖）。"
        )
    else:
        auto_title = f"🔥 即時量化戰情：台股現報 {tw_short} 點 vs 費半連動 ({sox_txt})"
        auto_content = (
            f"加權指數目前報 **{tw_txt}**，月線 20MA 生命線位於 **{ma20_txt}** 點。\n\n"
            f"📌 **操作指引**：若守穩月線生命線，震盪後易有反彈；若跌破則嚴格控管曝險與現金水位。"
        )

    return {
        "title": auto_title,
        "content": auto_content,
        "author": "系統即時全自動更新",
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M"),
        "level": "critical",
        "is_manual": False
    }

def safe_float(val, default=0.0):
    try:
        if val is None:
            return default
        if isinstance(val, pd.Series):
            if val.empty:
                return default
            val = val.iloc[0]
        elif isinstance(val, (np.ndarray, list, tuple)):
            if len(val) == 0:
                return default
            val = val[0]
        if val is None or val is pd.NA:
            return default
        if isinstance(val, (float, np.floating)) and np.isnan(val):
            return default
        if isinstance(val, str):
            val = val.strip().replace(",", "")
            if val in ("", "-", "N/A", "nan", "None", "_", "--"):
                return default
        result = float(val)
        if not math.isfinite(result):
            return default
        return result
    except (ValueError, TypeError, IndexError, OverflowError):
        return default


@st.cache_data(ttl=300, show_spinner=False)
def fetch_vix_percentile():
    """抓取 ^VIX 過去 252 個交易日計算歷史百分位 (Percentile)"""
    try:
        obj = yf.Ticker("^VIX")
        df_vix = obj.history(period="1y")
        if df_vix is not None and not df_vix.empty:
            if isinstance(df_vix.columns, pd.MultiIndex):
                df_vix.columns = df_vix.columns.get_level_values(0)
            from stock_analysis_v117 import completed_us_frame
            from stock_analysis_v117 import fill_us_close, us_close_meta
            closes = fill_us_close(completed_us_frame(df_vix), us_close_meta(obj))['Close'].dropna()   # 延長時段的未完成 K 棒不算收盤
            if len(closes) > 20:
                curr_vix = float(closes.iloc[-1])
                pct = (closes < curr_vix).mean() * 100.0
                ma20_vix = float(closes.rolling(20, min_periods=5).mean().iloc[-1])
                return {
                    "has_data": True,
                    "vix_price": curr_vix,
                    "date": closes.index[-1].date().isoformat(),
                    "vix_pct": pct,
                    "vix_ma20": ma20_vix,
                    "status": "🟢 市場平穩無恐慌" if curr_vix < 20 else ("🟡 波動升溫警戒" if curr_vix < 30 else "🔴 市場高度恐慌崩盤區")
                }
    except Exception:
        pass
    return {"has_data": False, "vix_price": 0.0, "vix_pct": 0.0, "vix_ma20": 0.0, "status": "暫無數據"}

def normalize_ticker(ticker: str):
    t = ticker.strip().upper()
    if t.endswith("=F") or t in ("WTX", "MTX", "WMT", "TE", "TF"):
        return t, "futures"
    if t.endswith(".TWO"):
        return t[:-4], "otc"
    if t.endswith(".TW"):
        return t[:-3], "tse"
    return t, "us"

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_yf_shared_info(ticker: str):
    def _worker():
        t = yf.Ticker(ticker)
        info = dict(t.info or {})
        if info:
            info["_desk_fetched_at"] = datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")
        return info

    ex = ThreadPoolExecutor(max_workers=1)
    fut = ex.submit(_worker)
    try:
        data = fut.result(timeout=4.5)
        ex.shutdown(wait=False, cancel_futures=True)
        return data
    except Exception:
        ex.shutdown(wait=False, cancel_futures=True)
        return {}

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_yf_earnings_history_safe(ticker: str):
    def _worker():
        t = yf.Ticker(ticker)
        eh = t.earnings_history
        if eh is not None and not eh.empty:
            return eh.tail(4).copy()
        return None

    ex = ThreadPoolExecutor(max_workers=1)
    fut = ex.submit(_worker)
    try:
        res = fut.result(timeout=2.5)
        ex.shutdown(wait=False, cancel_futures=True)
        return res
    except Exception:
        ex.shutdown(wait=False, cancel_futures=True)
        return None

def twse_quote_status(date_str, time_str, now=None):
    """證交所個股報價的狀態標籤。

    收盤集合競價那筆成交時間是 13:30:00。只看成交時間的話，收盤後整晚都會落在
    09:00～13:35 而被誤標「盤中」。因此「盤中」同時要求：報價日是台北今天、
    現在台北時間在 09:00:00～13:30:00 之間（與大盤 market_phase 相同口徑），
    且成交時間落在正常交易時段。只改標籤，不改價格與 is_trading。
    """
    now = now or datetime.now(TAIPEI_TZ)
    if now.tzinfo is not None:
        now = now.astimezone(TAIPEI_TZ)
    day = str(date_str or "").strip()
    if day != now.strftime("%Y%m%d"):
        # 未來日期或格式錯誤的日期不可被說成「前一交易日」；空值維持既有相容標籤。
        if day:
            try:
                reported = datetime.strptime(day, "%Y%m%d").date()
                if reported.strftime("%Y%m%d") != day or reported > now.date():
                    raise ValueError
            except ValueError:
                return "🟡 報價日期待核對"
        return "🟡 前一交易日資料"
    now_hms = now.strftime("%H:%M:%S")
    if now_hms < "09:00:00":
        return "⚪ 尚未開盤（試撮或參考價）"
    tick = str(time_str or "").strip()
    if now_hms < "13:30:00" and "09:00:00" <= tick:
        try:
            valid = datetime.strptime(tick, "%H:%M:%S").strftime("%H:%M:%S") == tick
        except ValueError:
            valid = False
        if valid and tick <= now_hms and now.weekday() < 5:
            return "🟢 盤中即時撮合"
        return "🟡 報價時間待核對"
    return "⚪ 今日盤後結算"


def twse_display_status(quote, now=None):
    """Recheck cached quotes when rendering. A fallback price is not a trade."""
    from stock_analysis_v117 import TW_CALENDAR_YEARS, _is_tw_trading_day

    if not isinstance(quote, dict):
        return "🟡 報價資料待核對"
    now = now or datetime.now(TAIPEI_TZ)
    if now.tzinfo is not None:
        now = now.astimezone(TAIPEI_TZ)
    day = str(quote.get("date_str") or "").strip()
    tick = str(quote.get("time") or "").strip()
    try:
        reported = datetime.strptime(day, "%Y%m%d").date()
        if reported.strftime("%Y%m%d") != day or reported > now.date():
            raise ValueError
    except ValueError:
        return "🟡 報價日期待核對"
    if reported.year not in TW_CALENDAR_YEARS or not _is_tw_trading_day(reported):
        return "🟡 交易日待核對"
    trade = quote.get("is_trading") is True
    if reported < now.date():
        kind = "歷史報價" if trade else "歷史參考價"
        return f"🟡 {kind}（{reported.isoformat()}）"
    if now.hour < 9:
        return twse_quote_status(day, tick, now)
    if quote.get("_close_proof") and trade:
        from market_live import delayed_close
        if delayed_close(quote, now):
            return "⚪ 延後收盤 · 報價 13:33:00"
    if not trade:
        return "⚪ 參考價（未取得成交價）"
    try:
        clock = datetime.strptime(tick, "%H:%M:%S").strftime("%H:%M:%S")
        if tick != clock or tick > now.strftime("%H:%M:%S") or not "09:00:00" <= tick <= "13:30:00":
            raise ValueError
    except ValueError:
        return "🟡 報價時間待核對"
    return f"{twse_quote_status(day, tick, now)} · 報價 {tick}"


TWSE_MIS_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://mis.twse.com.tw/stock/fibest.jsp",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}
_TWSE_MIS_SESSION = None
_TWSE_MIS_WARMED_TS = 0.0


def _get_twse_mis_session():
    """每個工作執行緒使用自己的 MIS 連線（保持連線），每 10 分鐘重建。

    R4：不再預熱 index.jsp。實測 getStockInfo 不需 cookie；原本每條新執行緒都先打一次首頁，
    行動版一次刷新開 5 條執行緒就對證交所送出 10 個請求，超過「每 5 秒 3 個」而被封鎖。
    """
    from threading import local
    state = globals().setdefault("_mis_local98", local())
    if not hasattr(requests, "Session"):
        return None
    now_m = time.monotonic()
    if not hasattr(state, "session") or (now_m - state.warmed) > 600.0:
        state.session, state.warmed = requests.Session(), now_m
    return state.session


def _twse_getter():
    try:
        sess = _get_twse_mis_session()
    except Exception:
        sess = None
    raw = sess.get if sess is not None else requests.get
    try:
        from market_live import gated_get
    except Exception:
        return raw
    return lambda url, **kw: gated_get(raw, url, **kw)


_MIS_QUOTE_CACHE: dict = {}
_MIS_QUOTE_LOCK = __import__("threading").Lock()


def _quote_cache_get(key, max_age):
    """全程序共用的 MIS 報價快取。報價自帶成交時間，畫面照實標示，不會把舊價說成即時。"""
    with _MIS_QUOTE_LOCK:
        hit = _MIS_QUOTE_CACHE.get(key)
    if hit and time.monotonic() - hit[0] <= max_age:
        return dict(hit[1])
    return None


def _quote_cache_put(key, quote):
    with _MIS_QUOTE_LOCK:
        if len(_MIS_QUOTE_CACHE) > 600:
            _MIS_QUOTE_CACHE.clear()
        _MIS_QUOTE_CACHE[key] = (time.monotonic(), {k: v for k, v in quote.items() if k != "_source_now"})


def fetch_twse_realtime(ticker: str, payload=None):
    """證交所 mis 即時報價。payload 為已取得的回應（批次查詢用），給定時不再連網。

    v11.9.6：成交熱絡時 z 常為 "-"，最新成交改放在 trade 物件（trade.z、trade.t）。
    z 缺值時讀 trade，成交時間須在一般交易時段內才算成交；否則仍是參考價。
    每次呼叫把連線結果記在 fetch_twse_realtime.last_status，畫面可據此說明為何退回日線。
    """
    import re
    from decimal import Decimal
    import unicodedata

    from threading import local
    state = globals().setdefault("_mis_local98", local())
    fetch_twse_realtime.worker = state
    state.status = {"ok": False, "reason": "未通過報價核對", "at": ""}
    def _status(ok, reason):
        try:
            state.status = fetch_twse_realtime.last_status = {
                "ok": ok, "reason": reason, "at": datetime.now(TAIPEI_TZ).strftime("%H:%M:%S")}
        except Exception:
            pass

    code, market = normalize_ticker(ticker)
    if market in ("us", "futures"):
        return None

    ex_ch = f"{market}_{code}.tw"
    url = f"https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={ex_ch}&json=1&delay=0"
    headers = dict(globals().get("TWSE_MIS_HEADERS") or {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})

    def number(value, *, units=False, missing=0.0):
        """Only explicitly empty cells may use a fallback."""
        if value is None or (isinstance(value, str) and value.strip() in ("", "-", "--", "N/A")):
            return missing
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError("報價格式不符")
        token = str(value).strip()
        if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", token):
            raise ValueError("價量格式不符")
        parsed = Decimal(token.replace(",", ""))
        if parsed > 10**12 or (units and parsed != parsed.to_integral_value()):
            raise ValueError("價量範圍不符")
        return int(parsed) if units else float(parsed)

    def levels(key, *, units=False):
        raw = item.get(key)
        if raw is None or raw == "":
            return []
        if not isinstance(raw, str):
            raise ValueError("五檔格式不符")
        # Do not shift a price or volume into an empty slot in the middle.
        return [number(s, units=units, missing=0) for s in raw.rstrip("_").split("_")[:5]]

    cache_key = f"{market}_{code}"
    cache_get = globals().get("_quote_cache_get")
    cache_put = globals().get("_quote_cache_put") if payload is None else None

    def _stale(reason):
        old = cache_get(cache_key, 90.0) if cache_get else None
        _status(False, reason + (f"（沿用 {old.get('time', '')} 報價）" if old else ""))
        return old

    try:
        if payload is None:
            fresh = cache_get(cache_key, 4.0) if cache_get else None
            if fresh:
                return fresh
            resp, err = None, None
            getter = globals()["_twse_getter"]() if "_twse_getter" in globals() else requests.get
            for _ in range(2):  # 雲端主機到證交所偶有逾時，重試一次
                try:
                    resp = getter(url, headers=headers, timeout=(1.2, 2.0))
                    break
                except Exception as exc:
                    err = exc
                    if "額度" in str(exc) or "冷卻" in str(exc):
                        break  # 閘門拒絕：不重試，避免再加重限流
            if resp is None:
                name = type(err).__name__.lower() if err else ""
                text = str(err) if err else ""
                if "額度" in text or "冷卻" in text:
                    return _stale(text)
                try:
                    from market_live import classify_failure
                    reason = classify_failure(err)[0]
                except Exception:
                    reason = "證交所連線逾時" if "timeout" in name else "證交所連線失敗"
                return _stale(reason)
            if resp.status_code != 200:
                return _stale(f"證交所回應 HTTP {resp.status_code}")
            data = resp.json()
        else:
            data = payload
        msg_arr = data.get("msgArray") if isinstance(data, dict) else None
        if not isinstance(msg_arr, list) or not msg_arr:
            _status(False, "證交所查無此代號報價")
        if isinstance(msg_arr, list):
            # 支援混合清單，只接受唯一一筆符合請求代碼和交易市場的報價。
            matches = [row for row in msg_arr if isinstance(row, dict)
                       and isinstance(row.get("c"), str) and row["c"].strip().upper() == code
                       and ("ex" not in row or (isinstance(row["ex"], str)
                            and row["ex"].strip().lower() == market))]
            if len(matches) != 1:
                if msg_arr:
                    _status(False, "證交所回應代號或市場不符")
                return None
            item = matches[0]
            y_close = number(item.get("y"))
            b_prices, a_prices = levels("b"), levels("a")
            b_vols, a_vols = levels("g", units=True), levels("f", units=True)
            actual = number(item.get("z"))
            trade_time = None
            trade = item.get("trade")
            if not actual and isinstance(trade, dict):
                t_price = number(trade.get("z"))
                t_tick = trade.get("t")
                try:
                    t_ok = (isinstance(t_tick, str)
                            and datetime.strptime(t_tick, "%H:%M:%S").strftime("%H:%M:%S") == t_tick
                            and "09:00:00" <= t_tick <= "13:30:00")
                except ValueError:
                    t_ok = False
                if t_price > 0 and t_ok:
                    actual, trade_time = t_price, t_tick
            z_price = actual or (b_prices or [0])[0] or (a_prices or [0])[0] or y_close
            if z_price <= 0:
                return None
            is_trading = actual > 0
            # v11.9.4：明確給出的最高、最低須成立；實際成交價須落在當日區間內。
            day_high, day_low = number(item.get("h")), number(item.get("l"))
            if day_high > 0 and day_low > 0:
                if day_high < day_low or (actual > 0 and not day_low <= actual <= day_high):
                    return None
            raw_lots = number(item.get("v"), units=True, missing=0)
            raw = item.get("n")
            stock_name = raw.strip() if isinstance(raw, str) else ""
            if (not stock_name or len(stock_name) > 64 or
                    any(unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
                        or ch in "<>\"'`" for ch in raw)):
                stock_name = ""
            date_str = item.get("d", "")
            quote_time = item.get("t", "")
            time_str = trade_time or quote_time
            status_label = twse_quote_status(date_str, time_str)

            result = {
                "code": code,
                "market": market,
                "name": stock_name or GLOBAL_STOCK_NAMES.get(code) or code,
                "match_price": z_price,
                "open": number(item.get("o"), missing=z_price),
                "high": number(item.get("h"), missing=z_price),
                "low": number(item.get("l"), missing=z_price),
                "volume": raw_lots * 1000,
                "lots": raw_lots,
                "yesterday_close": y_close,
                "date_str": date_str,
                "time": time_str,
                "status_label": status_label,
                "is_live": True,
                "is_trading": is_trading,
                "bid_prices": b_prices,
                "bid_vols": b_vols,
                "ask_prices": a_prices,
                "ask_vols": a_vols
            }
            if any(item.get(field) in (None, "", "-") for field in ("o","h","l","v")):
                result["_partial_bar"] = True
            if trade_time:
                result["quote_time"] = quote_time
            if (market == "tse" and item.get("ex") == "tse" and item.get("ch") == code + ".tw"
                    and quote_time == "13:33:00" and isinstance(trade, dict)
                    and trade.get("t") == quote_time and raw_lots > 0
                    and 0 < day_low <= actual <= day_high and actual == number(item.get("z"))
                    and number(trade.get("z")) == actual and number(trade.get("v"), units=True) > 0
                    and re.fullmatch(r"[0-9]{13}",str(item.get("tlong","")))):
                result["_close_proof"] = (code, int(item["tlong"]), actual)
            if stock_name and stock_name != code:
                suffix = "TWO" if market == "otc" else "TW"
                GLOBAL_STOCK_NAMES[f"{code}.{suffix}"] = stock_name
                GLOBAL_STOCK_NAMES[code] = stock_name
            if cache_put:
                cache_put(cache_key, result)
            _status(True, "證交所即時連線正常")
            return result
    except Exception:
        _status(False, "證交所回應格式不符")
    return None


fetch_twse_realtime.last_status = {"ok": None, "reason": "尚未連線", "at": ""}
LIVE_BATCH_CHUNK = 55


@st.cache_data(ttl=20, show_spinner=False)
def fetch_taifex_front(cid: str = "TXF"):
    """R11.4：期交所行情網近月期貨報價（唯讀）。回傳 {name, symbol, last, ref, time} 或 None。"""
    body = {"MarketType": "0", "SymbolType": "F", "KindID": "1", "CID": cid, "ExpireMonth": "",
            "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"}
    hdr = {"User-Agent": TWSE_MIS_HEADERS["User-Agent"], "Referer": "https://mis.taifex.com.tw/futures/",
           "Origin": "https://mis.taifex.com.tw", "Content-Type": "application/json"}
    try:
        r = requests.post("https://mis.taifex.com.tw/futures/api/getQuoteList", json=body, headers=hdr, timeout=(2.0, 4.0))
        rows = (r.json().get("RtData") or {}).get("QuoteList") or []
    except Exception:
        return None
    for x in rows:
        sym = str(x.get("SymbolID", ""))
        if sym.endswith("-F") and sym.startswith(cid):
            last = safe_float(x.get("CLastPrice"), 0.0)
            if last <= 0:
                return None
            t = str(x.get("CTime", ""))
            return {"name": str(x.get("DispCName") or sym), "symbol": sym, "last": last,
                    "ref": safe_float(x.get("CRefPrice"), 0.0) or None,
                    "time": f"{t[:2]}:{t[2:4]}:{t[4:6]}" if len(t) == 6 else t}
    return None


def fetch_twse_realtime_batch(tickers, chunk=30):
    """一次查多檔（每批最多 chunk 檔，一個請求），回傳 {ticker: quote}；逐檔解析沿用 fetch_twse_realtime。

    R11.4：讀取等待由 2.2 秒放寬到 4 秒，證交所回應慢時不再整批逾時；
    盤中輪詢的呼叫端改用 LIVE_BATCH_CHUNK（55 檔），101 檔由 4 個請求降為 2 個（實測一個請求可取 101 檔）。"""
    from time import monotonic
    deadline = monotonic() + 8.0
    ordered = []
    for t in tickers or []:
        code, market = normalize_ticker(str(t))
        if market in ("tse", "otc") and t not in ordered:
            ordered.append(t)
    out = {}
    cache_get = globals().get("_quote_cache_get")
    cache_put = globals().get("_quote_cache_put")
    if cache_get:
        for t in list(ordered):
            code, market = normalize_ticker(str(t))
            hit = cache_get(f"{market}_{code}", 4.0)
            if hit:
                out[t] = hit
        ordered = [t for t in ordered if t not in out]
    requested = list(ordered)
    failed = 0
    deferred = 0
    issue = "回應內容待核對"
    headers = dict(globals().get("TWSE_MIS_HEADERS") or {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    headers["Cache-Control"] = "no-cache"
    getter = globals()["_twse_getter"]() if "_twse_getter" in globals() else requests.get
    def _one_chunk(part):
        """取一批；回傳 (資料, 回應, 問題說明, 連線錯誤次數)。"""
        # 代號保留大寫：00631L、00981A 若轉小寫，證交所會回傳空資料
        keys = "|".join(f"{normalize_ticker(t)[1]}_{normalize_ticker(t)[0]}.tw" for t in part)
        url = f"https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={keys}&json=1&delay=0"
        data, resp, problem, transport_errors = None, None, "回應內容待核對", 0
        for _ in range(2):
            try:
                remaining = deadline - monotonic()
                if remaining < 0.3:
                    problem = "批次等待逾時"
                    break
                resp = getter(url, headers=headers, timeout=(min(1.5, remaining*.3), min(4.0, remaining*.7)))
                if resp.status_code != 200:
                    problem = f"HTTP {int(resp.status_code)}"
                    break
                data = resp.json()
                break
            except Exception as exc:
                if "額度" in str(exc) or "冷卻" in str(exc):
                    problem, transport_errors = str(exc), 2
                    break
                problem = {"ReadTimeout": "讀取逾時", "ConnectTimeout": "連線逾時",
                           "SSLError": "TLS 憑證驗證失敗", "ConnectionError": "連線中斷",
                           "JSONDecodeError": "來源未回傳 JSON"}.get(type(exc).__name__, "來源暫時無法連線")
                if type(exc).__name__ in ("ConnectionError", "ConnectTimeout", "SSLError"):
                    transport_errors += 1
                    reason = str(exc).lower()
                    if "nameresolutionerror" in reason or "name resolution" in reason:
                        problem = "主機名稱解析失敗"
                    elif "reset by peer" in reason:
                        problem = "遠端中止連線"
                    elif "connection refused" in reason:
                        problem = "遠端拒絕連線"
                    elif "remote end closed" in reason:
                        problem = "來源提前關閉連線"
                data = None
        return data, resp, problem, transport_errors

    parts = [ordered[i:i + chunk] for i in range(0, len(ordered), chunk)]
    results = []
    if parts:
        # 先送第一批：主機連線失敗（兩次都斷）就停，不再對出問題的主機送其餘批次。
        results.append(_one_chunk(parts[0]))
        if results[0][3] == 2:
            results += [(None, None, results[0][2], 2)] * (len(parts) - 1)
        elif len(parts) > 1:
            # R4：其餘各批同時送出（最多 3 批同時，在證交所每 5 秒 3 個請求內，由 MIS 閘門把關）
            from concurrent.futures import ThreadPoolExecutor as _Pool
            with _Pool(max_workers=min(3, len(parts) - 1)) as _ex:
                results += list(_ex.map(_one_chunk, parts[1:]))
    for part, (data, resp, problem, transport_errors) in zip(parts, results):
        if transport_errors == 2 or not isinstance(data, dict):
            issue = problem
            failed += 1
            if "額度" in str(problem):
                # R5.1：流量閘門暫緩送出（非證交所拒絕），下一輪可直接補查。
                deferred += 1
            continue
        rows = data.get("msgArray")
        if not isinstance(rows, list) or not rows or data.get("rtcode","0000") != "0000":
            issue = "回應無成交列或狀態異常"
            failed += 1
            continue
        from market_live import source_clock
        local_time = datetime.now(TAIPEI_TZ)
        remote = source_clock(getattr(resp, "headers", {}).get("Date"), local_time)
        for t in part:
            code = normalize_ticker(t)[0]
            sub = [r for r in rows if isinstance(r, dict) and str(r.get("c", "")).strip().upper() == code] \
                if isinstance(rows, list) else []
            q = fetch_twse_realtime(t, payload={"msgArray": sub})
            if q:
                # Use only this batch's HTTPS clock. No general future tolerance.
                if cache_put:
                    cache_put(f"{normalize_ticker(t)[1]}_{code}", q)
                if remote != local_time:
                    q["_source_now"] = remote
                out[t] = q
    stale_used = 0
    if cache_get:
        for t in requested:
            if t not in out:
                code, market = normalize_ticker(str(t))
                old = cache_get(f"{market}_{code}", 90.0)
                if old:
                    out[t] = old
                    stale_used += 1
    ordered = requested
    batches = -(-len(ordered) // chunk) if ordered else 0
    from threading import local
    worker = globals().setdefault("_batch_local98", local())
    fetch_twse_realtime_batch.worker = worker
    worker.status = fetch_twse_realtime_batch.last_status = {
        "ok": bool(out), "failed_batches": failed, "deferred_batches": deferred,
        "reason": ((f"證交所連線逾時或失敗 · {issue}" if batches and failed == batches
                    else f"取得 {len(out)} 檔，{failed} 批異常")
                   + (f"（{stale_used} 檔沿用最近報價）" if stale_used else "")),
        "at": datetime.now(TAIPEI_TZ).strftime("%H:%M:%S"),
    }
    return out


fetch_twse_realtime_batch.last_status = {"ok": None, "reason": "尚未連線", "at": ""}


def fetch_twse_realtime_batch_live(tickers):
    """R11.4：盤中輪詢用。每批 LIVE_BATCH_CHUNK 檔，101 檔只需 2 個請求；連線狀態沿用批次函式。"""
    try:
        return fetch_twse_realtime_batch(tickers, chunk=LIVE_BATCH_CHUNK)
    finally:
        fetch_twse_realtime_batch_live.last_status = fetch_twse_realtime_batch.last_status
        fetch_twse_realtime_batch_live.worker = getattr(fetch_twse_realtime_batch, "worker", None)


@st.cache_data(ttl=3600, show_spinner=False)
def resolve_tw_ticker(ticker_input: str) -> str:
    """智慧自動辨識台股上市 (.TW) 或上櫃 (.TWO) 代碼 (含快取與字典秒級映射)"""
    clean = str(ticker_input).strip().upper()
    if not clean:
        return clean
    if clean.endswith(".TW") or clean.endswith(".TWO"):
        return clean
    if clean.endswith("=F") or clean in ("WTX", "MTX", "WMT", "TE", "TF"):
        return clean

    # 若內建字典已明確收錄上市或上櫃後綴，直接秒級回傳
    if f"{clean}.TWO" in GLOBAL_STOCK_NAMES:
        return f"{clean}.TWO"
    if f"{clean}.TW" in GLOBAL_STOCK_NAMES:
        return f"{clean}.TW"

    # 若為純數字或台股債券ETF代碼(如00679B)，進行上市/上櫃即時自動偵測與容錯
    if clean.isdigit() or (clean[:-1].isdigit() and clean[-1].isalpha()):
        try:
            # 1. 優先嘗試 TWSE 即時撮合接口偵測市場
            tse_live = fetch_twse_realtime(f"{clean}.TW")
            if tse_live and tse_live.get("match_price", 0) > 0:
                return f"{clean}.TW"

            otc_live = fetch_twse_realtime(f"{clean}.TWO")
            if otc_live and otc_live.get("match_price", 0) > 0:
                return f"{clean}.TWO"

            # 2. 若處於非交易時段，使用 Yahoo 歷史行情偵測
            df_tw = fetch_and_calc(f"{clean}.TW", period="1mo")
            if df_tw is not None and not df_tw.empty:
                return f"{clean}.TW"

            df_two = fetch_and_calc(f"{clean}.TWO", period="1mo")
            if df_two is not None and not df_two.empty:
                return f"{clean}.TWO"
        except Exception:
            pass

        # 若皆未查得，預設以上市為基礎回傳
        return f"{clean}.TW"

    return clean


def _parse_int_clean(val, default=None):
    if val is None:
        return default
    try:
        s = str(val).replace(",", "").strip()
        if not s:
            return default
        return int(float(s))
    except Exception:
        return default


def _parse_updown_pair(cell_str):
    """解析證交所 MI_INDEX 如 '207(15)' 或 '819(0)' 格式為 (總家數, 漲跌停家數)."""
    if not cell_str:
        return None, 0
    s = str(cell_str).replace(",", "").strip()
    m = re.match(r"^(\d+)(?:\((\d+)\))?", s)
    if not m:
        return None, 0
    main_n = int(m.group(1))
    lim_n = int(m.group(2)) if m.group(2) is not None else 0
    return main_n, lim_n


@st.cache_data(ttl=15, show_spinner=False)
def fetch_twse_market_dashboard():
    result = {
        "twii_price": 0.0, "twii_chg": 0.0, "twii_pct": 0.0,
        "twii_high": 0.0, "twii_low": 0.0, "twii_open": 0.0, "twii_yclose": 0.0,
        "ex_fin_price": 0.0, "ex_fin_chg": 0.0, "ex_fin_pct": 0.0,
        "otc_price": 0.0, "otc_chg": 0.0, "otc_pct": 0.0,
        "turnover_billion": 0.0,
        "intraday_turnover_billion": 0.0,
        "bid_orders": None, "ask_orders": None, "trade_orders": None,
        "bid_lots": None, "ask_lots": None, "trade_lots": None,
        "avg_bid_lots": None, "avg_ask_lots": None,
        "up_count": None, "limit_up": 0,
        "down_count": None, "limit_down": 0,
        "flat_count": None,
        "market_phase": "連線同步中",
        "trade_date_ymd": "",
        "data_time": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }

    session = requests.Session()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Referer": "https://mis.twse.com.tw/stock/index",
    }

    d_str = ""
    t_str = ""

    # 1. 連線證交所即時指數端點 (加權 / 未含金融 / 櫃買)
    try:
        idx_url = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_t00.tw|tse_t001.tw|otc_o00.tw&json=1&delay=0"
        r_idx = __import__("market_live").gated_get(session.get, idx_url, headers=headers, timeout=(2.5, 4.5))
        if r_idx.status_code == 200:
            msg_arr = r_idx.json().get("msgArray", [])
            for item in msg_arr:
                ch = item.get("ch", "")
                y_val = safe_float(item.get("y"))
                z_val = safe_float(item.get("z"), default=y_val)
                if z_val <= 0:
                    z_val = y_val
                chg = z_val - y_val if y_val > 0 else 0.0
                pct = (chg / y_val * 100.0) if y_val > 0 else 0.0

                if "t00.tw" in ch:
                    result["twii_price"] = z_val
                    result["twii_yclose"] = y_val
                    result["twii_chg"] = chg
                    result["twii_pct"] = pct
                    result["twii_open"] = safe_float(item.get("o"), default=z_val)
                    result["twii_high"] = safe_float(item.get("h"), default=z_val)
                    result["twii_low"] = safe_float(item.get("l"), default=z_val)
                    v_million = safe_float(item.get("v"), default=0.0)
                    if v_million > 0:
                        result["turnover_billion"] = v_million / 100.0
                    m_lots = _parse_int_clean(item.get("m"))
                    r_ords = _parse_int_clean(item.get("r"))
                    if m_lots and m_lots > 0:
                        result["trade_lots"] = m_lots
                    if r_ords and r_ords > 0:
                        result["trade_orders"] = r_ords
                    d_str = str(item.get("d", "")).strip()
                    t_str = str(item.get("t", "")).strip()
                    result["trade_date_ymd"] = d_str
                    if len(d_str) == 8 and t_str:
                        result["data_time"] = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]} {t_str}"
                elif "t001.tw" in ch:
                    result["ex_fin_price"] = z_val
                    result["ex_fin_chg"] = chg
                    result["ex_fin_pct"] = pct
                elif "o00.tw" in ch:
                    result["otc_price"] = z_val
                    result["otc_chg"] = chg
                    result["otc_pct"] = pct
    except Exception:
        pass

    # R8.1：指數請求被流量閘門暫緩或失敗時，沿用最近一次成功資料（盤中 90 秒內、收盤後沿用當日定格），並標示沿用時間。
    _m98 = __import__("market_live")
    _idx_ok = result["twii_price"] > 0 and bool(result["trade_date_ymd"])
    _idx_kept = _m98.keep_dash("idx", result, _idx_ok)
    if _idx_kept:
        d_str = str(result["trade_date_ymd"])
        t_str = str(result["data_time"])[11:19]
        result["stale_note"] = f"沿用 {_idx_kept} 指數"

    # 2. 連線證交所官方大盤即時委買委賣與成交統計檔 (mis_ohlc_TSE.txt，盤中每5秒更新、收盤保留當日定格值)
    try:
        ohlc_url = "https://mis.twse.com.tw/stock/data/mis_ohlc_TSE.txt"
        r_ohlc = __import__("market_live").gated_get(session.get, ohlc_url, headers=headers, timeout=(2.5, 4.5))
        if r_ohlc.status_code == 200:
            ohlc_js = r_ohlc.json()
            st_obj = ohlc_js.get("staticObj", {})
            if isinstance(st_obj, dict) and st_obj:
                tz_val = safe_float(st_obj.get("tz"), default=0.0)
                if tz_val > 0:
                    result["intraday_turnover_billion"] = round(tz_val / 1e8, 2)
                    if result["turnover_billion"] <= 0:
                        result["turnover_billion"] = result["intraday_turnover_billion"]

                t1_bv = _parse_int_clean(st_obj.get("t1"))  # 累計委買張數
                t2_sv = _parse_int_clean(st_obj.get("t2"))  # 累計委賣張數
                t3_bw = _parse_int_clean(st_obj.get("t3"))  # 累計委買筆數
                t4_sw = _parse_int_clean(st_obj.get("t4"))  # 累計委賣筆數
                tv_lots = _parse_int_clean(st_obj.get("tv"))  # 累計成交張數
                tr_ords = _parse_int_clean(st_obj.get("tr"))  # 累計成交筆數

                if t3_bw and t3_bw > 0:
                    result["bid_orders"] = t3_bw
                if t4_sw and t4_sw > 0:
                    result["ask_orders"] = t4_sw
                if tr_ords and tr_ords > 0:
                    result["trade_orders"] = tr_ords
                if t1_bv and t1_bv > 0:
                    result["bid_lots"] = t1_bv
                if t2_sv and t2_sv > 0:
                    result["ask_lots"] = t2_sv
                if tv_lots and tv_lots > 0:
                    result["trade_lots"] = tv_lots

                if result["bid_orders"] and result["bid_lots"]:
                    result["avg_bid_lots"] = round(result["bid_lots"] / result["bid_orders"], 1)
                if result["ask_orders"] and result["ask_lots"]:
                    result["avg_ask_lots"] = round(result["ask_lots"] / result["ask_orders"], 1)

            info_arr = ohlc_js.get("infoArray", [])
            if isinstance(info_arr, list) and info_arr:
                last_info = info_arr[-1]
                if result["turnover_billion"] <= 0:
                    v_mil = safe_float(last_info.get("v"), default=0.0)
                    if v_mil > 0:
                        result["turnover_billion"] = round(v_mil / 100.0, 2)
                if not d_str:
                    d_str = str(last_info.get("d", "")).strip()
                    t_str = str(last_info.get("t", "")).strip()
                    result["trade_date_ymd"] = d_str
    except Exception:
        pass

    _ohlc_kept = _m98.keep_dash("ohlc", result, result["bid_lots"] is not None)
    if _ohlc_kept:
        if result["turnover_billion"] <= 0 and result["intraday_turnover_billion"]:
            result["turnover_billion"] = result["intraday_turnover_billion"]
        result["stale_note"] = (result.get("stale_note", "") + "、委買委賣" if result.get("stale_note")
                                else f"沿用 {_ohlc_kept} 委買委賣")

    # 判斷是否處於收盤/盤後時段 (13:30 以後，或當日非開盤時間)
    now_tpe = datetime.now(TAIPEI_TZ)
    now_hm = now_tpe.hour * 100 + now_tpe.minute
    today_ymd = now_tpe.strftime("%Y%m%d")
    is_intraday_open = (d_str == today_ymd) and (900 <= now_hm < 1330) and (not t_str.startswith("13:3"))

    if is_intraday_open:
        result["market_phase"] = "🟢 盤中即時連線證交所撮合中"
    else:
        result["market_phase"] = "🟡 收盤結算中・同步今日證交所收盤數據"

    # 3. 連線證交所官方盤後總結算 MI_INDEX (關盤後同步當日含盤後/零股最終成交統計與官方漲跌停家數)
    if not is_intraday_open:
        try:
            mi_url = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?type=MS&response=json"
            r_mi = session.get(mi_url, headers=headers, timeout=(2.5, 5.0))
            if r_mi.status_code == 200:
                mi_js = r_mi.json()
                mi_date = str(mi_js.get("date", "")).strip()
                if mi_js.get("stat") == "OK" and (not d_str or mi_date == d_str):
                    result["market_phase"] = f"🟣 已關盤・證交所官方盤後結算 ({mi_date[:4]}-{mi_date[4:6]}-{mi_date[6:]})"
                    for tbl in mi_js.get("tables", []):
                        if not isinstance(tbl, dict):
                            continue
                        t_title = str(tbl.get("title", ""))
                        rows = tbl.get("data", [])
                        if "大盤統計資訊" in t_title and rows:
                            for r_row in rows:
                                if len(r_row) >= 4 and "總計" in str(r_row[0]):
                                    tot_amt = _parse_int_clean(r_row[1])
                                    tot_sh = _parse_int_clean(r_row[2])
                                    tot_tr = _parse_int_clean(r_row[3])
                                    if tot_amt and tot_amt > 0:
                                        result["turnover_billion"] = round(tot_amt / 1e8, 2)
                                    if tot_sh and tot_sh > 0:
                                        result["trade_lots"] = int(round(tot_sh / 1000.0))
                                    if tot_tr and tot_tr > 0:
                                        result["trade_orders"] = tot_tr
                        elif "漲跌證券數合計" in t_title and rows:
                            for r_row in rows:
                                if len(r_row) >= 3:
                                    r_label = str(r_row[0])
                                    # 取第 3 欄「股票」(上市普通股家數)，貼合市場看盤慣例
                                    stk_cell = r_row[2]
                                    if "上漲" in r_label:
                                        u_n, lu_n = _parse_updown_pair(stk_cell)
                                        if u_n is not None:
                                            result["up_count"] = u_n
                                            result["limit_up"] = lu_n
                                    elif "下跌" in r_label:
                                        d_n, ld_n = _parse_updown_pair(stk_cell)
                                        if d_n is not None:
                                            result["down_count"] = d_n
                                            result["limit_down"] = ld_n
                                    elif "持平" in r_label:
                                        f_n = _parse_int_clean(stk_cell)
                                        if f_n is not None:
                                            result["flat_count"] = f_n
        except Exception:
            pass

    # 4. 盤中即時或 13:30~14:30 證交所盤後表尚未產出前，自動補齊即時大盤漲跌/漲跌停/平盤家數
    if result["up_count"] is None or result["down_count"] is None:
        try:
            y_res = session.get("https://tw.stock.yahoo.com/quote/%5ETWII", headers=headers, timeout=(2.0, 4.0))
            if y_res.status_code == 200:
                ytxt = y_res.text
                m_up = re.search(r'"upCount":\{"raw":"?(\d+)"?', ytxt)
                m_lu = re.search(r'"limitUpCount":\{"raw":"?(\d+)"?', ytxt)
                m_dn = re.search(r'"downCount":\{"raw":"?(\d+)"?', ytxt)
                m_ld = re.search(r'"limitDownCount":\{"raw":"?(\d+)"?', ytxt)
                m_fl = re.search(r'"unchangeCount":\{"raw":"?(\d+)"?', ytxt)
                if m_up and m_dn:
                    result["up_count"] = int(m_up.group(1))
                    result["limit_up"] = int(m_lu.group(1)) if m_lu else 0
                    result["down_count"] = int(m_dn.group(1))
                    result["limit_down"] = int(m_ld.group(1)) if m_ld else 0
                    if m_fl:
                        result["flat_count"] = int(m_fl.group(1))
        except Exception:
            pass

    return result

# ----------------- 分時走勢與當沖指標核心計算 -----------------
@st.cache_data(ttl=30, show_spinner=False)
def fetch_intraday_series(ticker: str):
    try:
        t = yf.Ticker(ticker)
        df_intra = t.history(period="1d", interval="1m")
        if df_intra is None or df_intra.empty or len(df_intra) < 5:
            df_5d = t.history(period="5d", interval="5m")
            if df_5d is not None and not df_5d.empty:
                last_day = df_5d.index[-1].date()
                df_intra = df_5d[df_5d.index.date == last_day].copy()

        if df_intra is None or df_intra.empty:
            return None, None

        if isinstance(df_intra.columns, pd.MultiIndex):
            df_intra.columns = df_intra.columns.get_level_values(0)

        df_daily = t.history(period="5d", interval="1d")
        y_close = None
        if df_daily is not None and len(df_daily) >= 2:
            if isinstance(df_daily.columns, pd.MultiIndex):
                df_daily.columns = df_daily.columns.get_level_values(0)
            y_close = safe_float(df_daily['Close'].iloc[-2])

        if ticker.upper() == "^TWII":
            dash = fetch_twse_market_dashboard()
            if dash["twii_yclose"] > 0:
                y_close = dash["twii_yclose"]
        elif ".TW" in ticker.upper() or ".TWO" in ticker.upper():
            live = fetch_twse_realtime(ticker)
            if live and live["yesterday_close"] > 0:
                y_close = live["yesterday_close"]

        if y_close is None or y_close <= 0:
            y_close = safe_float(df_intra['Open'].iloc[0])

        df_plot = df_intra[['Open', 'High', 'Low', 'Close', 'Volume']].dropna(subset=['Close']).copy()
        if df_plot.empty:
            return None, None

        if df_plot.index.tz is not None:
            if ".TW" in ticker.upper() or ".TWO" in ticker.upper() or ticker.upper() in ("^TWII", "WTX=F"):
                local_idx = df_plot.index.tz_convert(TAIPEI_TZ)
            else:
                local_idx = df_plot.index
        else:
            local_idx = df_plot.index

        df_plot['TimeStr'] = local_idx.strftime('%H:%M')
        df_plot['YesterdayClose'] = y_close
        df_plot['Diff'] = df_plot['Close'] - y_close
        df_plot['Pct'] = (df_plot['Diff'] / (y_close + 1e-9)) * 100.0
        df_plot['BarColor'] = np.where(df_plot['Close'] >= df_plot['Open'], '漲(紅)', '跌(綠)')
        is_tw_asset = (".TW" in ticker.upper() or ".TWO" in ticker.upper() or ticker.upper() in ("^TWII", "WTX=F"))
        df_plot['VolLots'] = (df_plot['Volume'] / 1000.0) if is_tw_asset else df_plot['Volume']

        tp = (df_plot['High'] + df_plot['Low'] + df_plot['Close']) / 3.0
        cum_tp_vol = (tp * df_plot['Volume']).cumsum()
        cum_vol = df_plot['Volume'].cumsum()
        df_plot['VWAP'] = np.where(cum_vol > 0, cum_tp_vol / (cum_vol + 1e-9), df_plot['Close'])

        return df_plot.reset_index(drop=True), y_close
    except Exception:
        return None, None

def calc_cdp_levels(df_daily):
    if df_daily is None or len(df_daily) < 1:
        return None
    now_date = datetime.now(TAIPEI_TZ).date()
    last_bar_date = df_daily.index[-1].date()
    if last_bar_date >= now_date and len(df_daily) >= 2:
        prev_day = df_daily.iloc[-2]
    else:
        prev_day = df_daily.iloc[-1]

    h = safe_float(prev_day['High'])
    l = safe_float(prev_day['Low'])
    c = safe_float(prev_day['Close'])
    if h <= 0 or l <= 0 or c <= 0:
        return None

    cdp = (h + l + (2.0 * c)) / 4.0
    hl_range = h - l
    ah = cdp + hl_range           # 最高阻力
    nh = (2.0 * cdp) - l          # 次高阻力
    nl = (2.0 * cdp) - h          # 次低支撐
    al = cdp - hl_range           # 最低支撐

    return {
        "CDP": cdp, "AH": ah, "NH": nh, "NL": nl, "AL": al,
        "prev_high": h, "prev_low": l, "prev_close": c
    }

def calc_orb_levels(df_intra):
    if df_intra is None or df_intra.empty:
        return None

    curr_p = safe_float(df_intra.iloc[-1]['Close'])
    curr_vwap = safe_float(df_intra.iloc[-1].get('VWAP', curr_p))

    # 針對台股正規盤嚴格檢驗 09:00 ~ 09:15 區間是否已完整收定
    if 'TimeStr' in df_intra.columns:
        regular_bars = df_intra[df_intra['TimeStr'] >= '09:00']
        if regular_bars.empty:
            return {
                "orb_high": curr_p, "orb_low": curr_p,
                "curr_vwap": curr_vwap,
                "status_label": "⚪ 尚未進入正式交易時段 (09:00前)，暫不建立 ORB",
                "bias": "觀察"
            }

        last_time_str = str(regular_bars['TimeStr'].iloc[-1])
        orb_window = regular_bars[(regular_bars['TimeStr'] >= '09:00') & (regular_bars['TimeStr'] < '09:15')]

        # 1. 在 09:15 K 棒完全收定前（最新時間戳記未推進至 09:15 之後），嚴禁提前觸發突破訊號
        if last_time_str < '09:15':
            return {
                "orb_high": safe_float(orb_window['High'].max(), curr_p) if not orb_window.empty else curr_p,
                "orb_low": safe_float(orb_window['Low'].min(), curr_p) if not orb_window.empty else curr_p,
                "curr_vwap": curr_vwap,
                "status_label": f"⏳ 開盤 15 分 K 區間建立中 (目前最新 {last_time_str}，須待 09:15 收定後才判定突破)",
                "bias": "觀察"
            }

        # 2. 已過 09:15，檢驗 09:00~09:15 區間資料涵蓋度與連續性（涵蓋起點<=09:05、終點>=09:10，且非單根缺漏）
        if orb_window.empty:
            return {
                "orb_high": curr_p, "orb_low": curr_p,
                "curr_vwap": curr_vwap,
                "status_label": "⚪ 缺少 09:00~09:15 開盤區間分時資料，暫不產生突破信號",
                "bias": "觀察"
            }

        first_orb_t = str(orb_window['TimeStr'].iloc[0])
        last_orb_t = str(orb_window['TimeStr'].iloc[-1])
        # 判斷是否為 1 分 K (區間內有非 5 分鐘倍數之時間標籤)
        is_1m_feed = any((int(str(t).split(':')[1]) % 5 != 0) for t in orb_window['TimeStr'] if ':' in str(t))
        min_required_bars = 10 if is_1m_feed else 3

        if first_orb_t > '09:05' or last_orb_t < '09:10' or len(orb_window) < min_required_bars:
            return {
                "orb_high": safe_float(orb_window['High'].max(), curr_p),
                "orb_low": safe_float(orb_window['Low'].min(), curr_p),
                "curr_vwap": curr_vwap,
                "status_label": f"⚪ 開盤 09:00~09:15 資料不完整 ({first_orb_t}~{last_orb_t} 共 {len(orb_window)} 根)，暫不觸發正式訊號",
                "bias": "觀察"
            }
    else:
        if len(df_intra) <= 15:
            return {
                "orb_high": safe_float(df_intra['High'].max(), curr_p),
                "orb_low": safe_float(df_intra['Low'].min(), curr_p),
                "curr_vwap": curr_vwap,
                "status_label": f"⏳ 開盤 15 分 K 建立中 (目前累積 {len(df_intra)} 根，須滿 15 根收定後才觸發信號)",
                "bias": "觀察"
            }
        orb_window = df_intra.iloc[:15]

    orb_high = safe_float(orb_window['High'].max())
    orb_low = safe_float(orb_window['Low'].min())
    if orb_high <= 0 or orb_low <= 0:
        return None

    curr_p = safe_float(df_intra.iloc[-1]['Close'])
    curr_vwap = safe_float(df_intra.iloc[-1].get('VWAP', curr_p))

    if curr_p > orb_high and curr_p > curr_vwap:
        status_label = "🔥 帶量突破 ORB 高點（盤中動能偏多；能否新增部位以主結論為準，不追高）"
        bias = "多"
    elif curr_p < orb_low and curr_p < curr_vwap:
        status_label = "❄️ 跌破 ORB 低點（轉弱：不進場、持股守主防守價）"
        bias = "空"
    else:
        status_label = "🔄 處於開盤區間內整理 (多空拉鋸，等待表態)"
        bias = "盤整"

    return {
        "orb_high": orb_high, "orb_low": orb_low,
        "curr_vwap": curr_vwap, "status_label": status_label, "bias": bias
    }

def get_tw_tick_size(price: float) -> float:
    if price < 10.0:
        return 0.01
    elif price < 50.0:
        return 0.05
    elif price < 100.0:
        return 0.10
    elif price < 500.0:
        return 0.50
    elif price < 1000.0:
        return 1.00
    else:
        return 5.00

def calc_daytrade_breakeven(price: float, fee_discount: float = 0.28):
    if price <= 0:
        return 0, 0.0, 0.0, 0.0
    tick_sz = get_tw_tick_size(price)
    round_trip_fee_rate = (0.001425 * fee_discount * 2.0) + 0.0015
    cost_per_share = price * round_trip_fee_rate
    needed_ticks = max(1, math.ceil(round(cost_per_share / tick_sz, 4)))
    profit_per_tick_1lot = (tick_sz * 1000.0)
    cost_1lot = cost_per_share * 1000.0

    return needed_ticks, tick_sz, cost_1lot, profit_per_tick_1lot

def render_intraday_chart_widget(ticker: str, title_name: str = ""):
    df_intra, y_close = fetch_intraday_series(ticker)
    if df_intra is None or df_intra.empty:
        st.info("⚪ 目前無該標的之分時明細資料（可能處於非交易時段或外部報價源結算中）。")
        return

    last_row = df_intra.iloc[-1]
    curr_p = safe_float(last_row['Close'])
    high_p = safe_float(df_intra['High'].max())
    low_p = safe_float(df_intra['Low'].min())
    curr_vwap = safe_float(last_row.get('VWAP', curr_p))
    chg_val = curr_p - y_close
    chg_pct = (chg_val / (y_close + 1e-9)) * 100.0

    color_cls = "tw-up" if chg_val > 0 else ("tw-down" if chg_val < 0 else "tw-flat")
    sign_str = "+" if chg_val > 0 else ""
    st.markdown(
        f"**{title_name or ticker}** ｜ 時間 `{last_row['TimeStr']}` ｜ "
        f"成交價 <span class='{color_cls}'>{curr_p:,.2f} ({sign_str}{chg_val:,.2f} / {sign_str}{chg_pct:.2f}%)</span> ｜ "
        f"均價 (VWAP) `{curr_vwap:,.2f}` ｜ "
        f"最高 <span class='tw-up'>{high_p:,.2f}</span> ｜ "
        f"最低 <span class='tw-down'>{low_p:,.2f}</span> ｜ "
        f"昨收平盤 `{y_close:,.2f}`",
        unsafe_allow_html=True
    )
    # R11.3：分時資料（Yahoo）盤中約延遲 15–20 分鐘：寫出落後多久，避免把延遲價當現價
    try:
        _now = datetime.now(TAIPEI_TZ)
        _hh, _mm = [int(x) for x in str(last_row['TimeStr'])[:5].split(":")]
        _lag = _now.hour * 60 + _now.minute - (_hh * 60 + _mm)
        if 9 * 60 <= _now.hour * 60 + _now.minute <= 13 * 60 + 30 and _lag >= 10:
            st.caption(f"⚠️ 分時圖最後一筆 {last_row['TimeStr']}，比現在落後約 {_lag} 分鐘（外部報價延遲）。"
                       "現價、五檔與防守判斷請以證交所即時報價為準。")
    except (ValueError, TypeError, KeyError):
        pass

    min_y = min(low_p, y_close)
    max_y = max(high_p, y_close)
    pad = max((max_y - min_y) * 0.15, y_close * 0.002)
    y_domain = [min_y - pad, max_y + pad]

    base = alt.Chart(df_intra).encode(
        x=alt.X('TimeStr:O', title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True, tickCount=6))
    )

    price_line = base.mark_line(color='#1a73e8', strokeWidth=2.2).encode(
        y=alt.Y('Close:Q', title='價格 / 點位', scale=alt.Scale(domain=y_domain, zero=False)),
        tooltip=[
            alt.Tooltip('TimeStr:O', title='時間'),
            alt.Tooltip('Close:Q', title='成交價', format=',.2f'),
            alt.Tooltip('VWAP:Q', title='均價(VWAP)', format=',.2f'),
            alt.Tooltip('Diff:Q', title='漲跌', format='+,.2f'),
            alt.Tooltip('Pct:Q', title='漲跌幅(%)', format='+.2f'),
            alt.Tooltip('High:Q', title='當分最高', format=',.2f'),
            alt.Tooltip('Low:Q', title='當分最低', format=',.2f'),
            alt.Tooltip('VolLots:Q', title='單筆量', format=',.0f')
        ]
    )

    vwap_line = base.mark_line(color='#ff9800', strokeWidth=1.5, strokeDash=[3, 3]).encode(
        y=alt.Y('VWAP:Q', scale=alt.Scale(domain=y_domain, zero=False))
    )

    ref_rule = alt.Chart(pd.DataFrame({'y': [y_close]})).mark_rule(
        strokeDash=[4, 4], color='#777777', strokeWidth=1.2
    ).encode(y='y:Q')

    st.caption("👉 **手機操作提示**：走勢圖支援手指**向左／向右滑動**，完整查看全時段最新 K 線與均價！")

    # 動態計算寬度，確保時間軸完整延展且手機可向右滑動
    chart_w = max(len(df_intra) * 7, 560)
    top_chart = (price_line + vwap_line + ref_rule).properties(height=210, width=chart_w)

    vol_bars = base.mark_bar().encode(
        y=alt.Y('VolLots:Q', title='分時量', axis=alt.Axis(labels=False, ticks=False)),
        color=alt.Color(
            'BarColor:N',
            scale=alt.Scale(domain=['漲(紅)', '跌(綠)'], range=['#e53935', '#43a047']),
            legend=None
        ),
        tooltip=[
            alt.Tooltip('TimeStr:O', title='時間'),
            alt.Tooltip('VolLots:Q', title='成交量', format=',.0f')
        ]
    ).properties(height=65, width=chart_w)

    combined_chart = alt.vconcat(top_chart, vol_bars).resolve_scale(x='shared').configure_view(strokeOpacity=0.15)
    st.altair_chart(combined_chart, use_container_width=False)

# ----------------- 權威 API 2：臺灣銀行官方牌告匯率 -----------------
@st.cache_data(ttl=300, show_spinner=False)
def fetch_bot_forex():
    url = "https://rate.bot.com.tw/xrt/flcsv/0/day"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        r = requests.get(url, headers=headers, timeout=(2.0, 3.0))
        if r.status_code == 200:
            rows = list(csv.reader(r.text.splitlines()))
            if not rows:
                return None
            header = [c.strip() for c in rows[0]]
            buy_idx = header.index("本行即期買入") if "本行即期買入" in header else None
            sell_idx = header.index("本行即期賣出") if "本行即期賣出" in header else None
            if buy_idx is None or sell_idx is None:
                logging.warning("臺銀未提供可解析的即期買賣欄位，改查外匯報價。")
                return None
            for row in rows[1:]:
                if row and row[0].strip().upper() == "USD":
                    b_val = safe_float(row[buy_idx]) if buy_idx < len(row) else 0.0
                    s_val = safe_float(row[sell_idx]) if sell_idx < len(row) else 0.0
                    if b_val > 0 and s_val > 0:
                        mid_val = (b_val + s_val) / 2.0
                        return {"usd_twd": mid_val, "spot_buy": b_val, "spot_sell": s_val, "source": "臺灣銀行官方牌告(即期中間價)", "is_real": True}
                    if s_val > 0:
                        return {"usd_twd": s_val, "source": "臺灣銀行官方牌告(即期賣出)", "is_real": True}
    except Exception:
        logging.warning("fetch_bot_forex 擷取失敗", exc_info=True)
    return None

def wilder_smooth(values, n=14, start=1):
    """Wilder 平滑，與 stock_analysis_v117._wilder 相同定義；不足樣本保留 NaN。"""
    vals = pd.Series(values, dtype="float64").reset_index(drop=True)
    out = pd.Series(np.nan, index=range(len(vals)), dtype="float64")
    if len(vals) < start + n:
        return pd.Series(out.values, index=getattr(values, "index", None))
    cur = float(vals.iloc[start:start + n].mean())
    out.iloc[start + n - 1] = cur
    for i in range(start + n, len(vals)):
        cur = (cur * (n - 1) + float(vals.iloc[i])) / n
        out.iloc[i] = cur
    return pd.Series(out.values, index=getattr(values, "index", None))


INDICATOR_PARAMS = "RSI(14，Wilder 平滑)、MACD(12, 26, 9：DIF／訊號線 DEA／柱狀 OSC)、均線 5／20／60 日、ATR(14，Wilder 平滑)"


def indicator_basis_note(df_asset):
    """揭露指標參數、價格基準與計算基準日，讓不同模組或其他工具的數字可以對照。"""
    try:
        last = pd.Timestamp(df_asset.index[-1]).strftime("%Y-%m-%d")
    except Exception:
        last = "★待核對"
    return (f"📐 指標參數：{INDICATOR_PARAMS}｜價格基準：yfinance 未還原權息日 K，"
            f"台股僅在當日一般交易時段成交經核對後更新當日 K｜計算基準日：{last}")


MAX_STOP_PCT = 10.0  # 本站診斷模型的距離參數，無委託或成交保證


def cap_stop_loss(close, stop_loss, max_pct=MAX_STOP_PCT):
    """回傳 (採用停損, 原始 ATR 停損, 是否觸及上限)。

    跌深、波動放大時 2×ATR 停損可能離現價 20% 以上，對持有者失去防守意義。
    停損距離上限設為 10%，並保留原始值供畫面說明。
    """
    close = safe_float(close)
    stop_loss = safe_float(stop_loss)
    if close <= 0:
        return stop_loss, stop_loss, False
    floor = close * (1.0 - max_pct / 100.0)
    if stop_loss < floor:
        return floor, stop_loss, True
    return stop_loss, stop_loss, False


# ----------------- 權威 API 3：機構分析師評等與目標價 -----------------
ANALYST_SOURCE = "Yahoo Finance 分析師共識（經 yfinance 取得；未提供個別報告日期與券商名單）"


def analyst_note(an_data, is_downtrend=False):
    """分析師目標價的來源、擷取時間與使用限制。目標價是 12 個月預估，不是本系統的進出場價位。"""
    src = an_data.get("source") or ANALYST_SOURCE
    when = an_data.get("fetched_at") or "★待核對"
    note = f"來源：{src}｜本站擷取時間：{when}（台北）｜為 12 個月預估，非本系統進出場價位。"
    if is_downtrend:
        note += " 目前股價跌破月線，正向評等不加分。若兩者方向不同，請分開檢視預估期間。"
    return note


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_analyst_consensus(ticker: str):
    try:
        info = fetch_yf_shared_info(ticker)
        short_n = info.get("shortName")
        if (isinstance(short_n, str) and short_n.strip() and short_n.isprintable()
                and not any(ch in short_n for ch in "<>\"'`") and ticker.upper() not in GLOBAL_STOCK_NAMES):
            GLOBAL_STOCK_NAMES[ticker.upper()] = str(short_n)[:10]

        target_mean = safe_float(info.get('targetMeanPrice'))
        target_high = safe_float(info.get('targetHighPrice'))
        target_low = safe_float(info.get('targetLowPrice'))
        rec_key = str(info.get('recommendationKey', 'none')).lower()
        rec_mean = safe_float(info.get('recommendationMean'), 3.0)
        opinions = int(safe_float(info.get('numberOfAnalystOpinions'), 0))

        rec_map = {
            "strong_buy": ("🔥 強力買進 (Strong Buy)", "來源彙整的評等，未提供個別調升或調降時間"),
            "buy": ("🟢 買進 (Buy)", "機構共識偏多，預期表現優於大盤"),
            "hold": ("🟡 中立持有 (Hold)", "機構看法平穩，區間震盪機率高"),
            "underperform": ("🟠 減碼 (Underperform)", "機構共識偏弱，建議縮減曝險部位"),
            "sell": ("🔴 賣出 (Sell)", "機構看法保守，建議嚴守紀律離場")
        }

        rec_label, rec_desc = rec_map.get(rec_key, ("⚪ 暫無機構評等", "該標的暫無多數券商連續追蹤報告"))
        if rec_key not in rec_map and opinions > 0:
            # 有機構覆蓋但評等類別無法對應：標待核對，不說成「暫無評等」，也不加減分。
            rec_label, rec_desc = "🟡 評等類別待核對", f"來源評等代碼無法對應（{rec_key[:20]}），未計入評分"
        has_target = target_mean > 0

        return {
            "source": ANALYST_SOURCE,
            "fetched_at": info.get("_desk_fetched_at", ""),
            "has_data": has_target or opinions > 0,
            "target_mean": target_mean,
            "target_high": target_high,
            "target_low": target_low,
            "rec_label": rec_label,
            "rec_desc": rec_desc,
            "rec_mean": rec_mean,
            "opinions": opinions
        }
    except Exception:
        return {
            "source": ANALYST_SOURCE,
            "fetched_at": "",
            "has_data": False,
            "target_mean": 0.0,
            "target_high": 0.0,
            "target_low": 0.0,
            "rec_label": "⚪ 暫無數據",
            "rec_desc": "暫無足夠機構報告",
            "rec_mean": 3.0,
            "opinions": 0
        }

# ----------------- 權威 API 4：四大華爾街級機構研究套件 -----------------
@st.cache_data(ttl=3600, show_spinner=False)
def fetch_institutional_research_suite(ticker: str):
    clean_code, market = normalize_ticker(ticker)
    if market == "futures":
        return {"has_suite": False}

    try:
        info = fetch_yf_shared_info(ticker)
        if not info:
            return {"has_suite": False}

        gross_margin = safe_float(info.get("grossMargins"), None)
        op_margin = safe_float(info.get("operatingMargins"), None)
        profit_margin = safe_float(info.get("profitMargins"), None)
        roe = safe_float(info.get("returnOnEquity"), None)
        roa = safe_float(info.get("returnOnAssets"), None)
        current_ratio = safe_float(info.get("currentRatio"), None)
        quick_ratio = safe_float(info.get("quickRatio"), None)
        debt_to_equity = safe_float(info.get("debtToEquity"), None)
        free_cf = safe_float(info.get("freeCashflow"), None)
        op_cf = safe_float(info.get("operatingCashflow"), None)
        total_cash = safe_float(info.get("totalCash"), None)
        total_debt = safe_float(info.get("totalDebt"), None)

        trailing_pe = safe_float(info.get("trailingPE"), None)
        forward_pe = safe_float(info.get("forwardPE"), None)
        pb_ratio = safe_float(info.get("priceToBook"), None)
        ps_ratio = safe_float(info.get("priceToSalesTrailing12Months"), None)
        peg_ratio = safe_float(info.get("pegRatio"), None)
        ev_ebitda = safe_float(info.get("enterpriseToEbitda"), None)
        div_yield = safe_float(info.get("dividendYield"), None)
        payout_ratio = safe_float(info.get("payoutRatio"), None)
        book_val = safe_float(info.get("bookValue"), None)

        rev_growth = safe_float(info.get("revenueGrowth"), None)
        earn_growth = safe_float(info.get("earningsGrowth"), None)
        q_earn_growth = safe_float(info.get("earningsQuarterlyGrowth"), None)
        trailing_eps = safe_float(info.get("trailingEps"), None)
        forward_eps = safe_float(info.get("forwardEps"), None)
        total_rev = safe_float(info.get("totalRevenue"), None)
        ebitda_val = safe_float(info.get("ebitda"), None)

        earnings_surprises = []
        eh_tail = fetch_yf_earnings_history_safe(ticker)
        if eh_tail is not None and not eh_tail.empty:
            for idx_dt, row_e in eh_tail.iterrows():
                dt_str = str(idx_dt)[:10]
                eps_est = safe_float(row_e.get("epsEstimate"), None)
                eps_act = safe_float(row_e.get("epsActual"), None)
                surp_pct = safe_float(row_e.get("surprisePercent"), None)
                if surp_pct is not None and abs(surp_pct) < 2.0:
                    surp_pct = surp_pct * 100.0
                earnings_surprises.append({
                    "季度": dt_str,
                    "預估EPS": f"{eps_est:.2f}" if eps_est is not None else "--",
                    "實際EPS": f"{eps_act:.2f}" if eps_act is not None else "--",
                    "驚奇度(%)": f"{surp_pct:+.1f}%" if surp_pct is not None else "--",
                    "結果": "🟢 超預期 (Beat)" if (surp_pct is not None and surp_pct > 0) else ("🔴 低於預期 (Miss)" if (surp_pct is not None and surp_pct < 0) else "⚪ 符合預期")
                })

        sector = info.get("sector") or info.get("category") or "核心產業"
        industry = info.get("industry") or "指標企業"
        mkt_cap = safe_float(info.get("marketCap"), None)
        beta = safe_float(info.get("beta"), None)
        inst_held = safe_float(info.get("heldPercentInstitutions"), None)
        insider_held = safe_float(info.get("heldPercentInsiders"), None)
        high_52w = safe_float(info.get("fiftyTwoWeekHigh"), None)
        low_52w = safe_float(info.get("fiftyTwoWeekLow"), None)
        avg_vol_10d = safe_float(info.get("averageVolume10days"), None)
        avg_vol_3m = safe_float(info.get("averageVolume"), None)
        summary_text = str(info.get("longBusinessSummary", "")).strip()

        return {
            "has_suite": True,
            "financial_analysis": {
                "gross_margin": gross_margin * 100.0 if gross_margin is not None else None,
                "op_margin": op_margin * 100.0 if op_margin is not None else None,
                "profit_margin": profit_margin * 100.0 if profit_margin is not None else None,
                "roe": roe * 100.0 if roe is not None else None,
                "roa": roa * 100.0 if roa is not None else None,
                "current_ratio": current_ratio,
                "quick_ratio": quick_ratio,
                "debt_to_equity": debt_to_equity,
                "free_cf": free_cf,
                "op_cf": op_cf,
                "total_cash": total_cash,
                "total_debt": total_debt
            },
            "equity_research": {
                "trailing_pe": trailing_pe,
                "forward_pe": forward_pe,
                "pb_ratio": pb_ratio,
                "ps_ratio": ps_ratio,
                "peg_ratio": peg_ratio,
                "ev_ebitda": ev_ebitda,
                "div_yield": div_yield * 100.0 if (div_yield is not None and div_yield < 1.0) else div_yield,
                "payout_ratio": payout_ratio * 100.0 if (payout_ratio is not None and payout_ratio <= 2.0) else payout_ratio,
                "book_val": book_val
            },
            "earnings_reviewer": {
                "rev_growth": rev_growth * 100.0 if rev_growth is not None else None,
                "earn_growth": earn_growth * 100.0 if earn_growth is not None else None,
                "q_earn_growth": q_earn_growth * 100.0 if q_earn_growth is not None else None,
                "trailing_eps": trailing_eps,
                "forward_eps": forward_eps,
                "total_rev": total_rev,
                "ebitda_val": ebitda_val,
                "surprises": earnings_surprises
            },
            "market_researcher": {
                "sector": sector,
                "industry": industry,
                "mkt_cap": mkt_cap,
                "beta": beta,
                "inst_held": inst_held * 100.0 if inst_held is not None else None,
                "insider_held": insider_held * 100.0 if insider_held is not None else None,
                "high_52w": high_52w,
                "low_52w": low_52w,
                "avg_vol_10d": avg_vol_10d,
                "avg_vol_3m": avg_vol_3m,
                "summary_text": summary_text
            }
        }
    except Exception:
        return {"has_suite": False}

def format_large_money(val, currency="NTD"):
    if val is None or val == 0:
        return "未揭露"
    abs_v = abs(val)
    sign = "-" if val < 0 else ""
    if currency == "USD":
        if abs_v >= 1e12:
            return f"{sign}${abs_v/1e12:.2f} 兆 (T)"
        if abs_v >= 1e9:
            return f"{sign}${abs_v/1e9:.2f} 十億 (B)"
        if abs_v >= 1e6:
            return f"{sign}${abs_v/1e6:.2f} 百萬 (M)"
        return f"{sign}${abs_v:,.0f}"
    else:
        if abs_v >= 1e12:
            return f"{sign}{abs_v/1e12:.2f} 兆元"
        if abs_v >= 1e8:
            return f"{sign}{abs_v/1e8:.2f} 億元"
        if abs_v >= 1e4:
            return f"{sign}{abs_v/1e4:.1f} 萬元"
        return f"{sign}{abs_v:,.0f} 元"

def fetch_futures_analyst_consensus(code: str, df_fut: pd.DataFrame, df_mkt: pd.DataFrame):
    if df_fut is None or df_fut.empty:
        return {
            "has_data": False,
            "rec_label": "⚪ 資料不足",
            "rec_desc": "期貨行情資料不足",
            "target_mean": 0.0,
            "target_high": 0.0,
            "target_low": 0.0,
            "opinions": 0
        }

    last_fut = safe_float(df_fut.iloc[-1]['Close'])
    ma5 = safe_float(df_fut['MA5'].iloc[-1], last_fut)
    ma20 = safe_float(df_fut['MA20'].iloc[-1], last_fut)
    ma60 = safe_float(df_fut['MA60'].iloc[-1], ma20)

    basis = 0.0
    if df_mkt is not None and not df_mkt.empty:
        basis = last_fut - df_mkt.iloc[-1]['Close']

    if last_fut > ma5 > ma20 and basis > 20:
        rec_label = "🔥 強力多頭控盤 (Strong Bull)"
        rec_desc = "價格站上 5 日線、5 日線在月線之上，且期貨高於現貨超過 20 點"
    elif last_fut > ma20:
        rec_label = "🟢 偏多震盪格局 (Bullish Hold)"
        rec_desc = "價格在月線之上"
    elif last_fut < ma20 < ma60 and basis < -40:
        rec_label = "🔴 空方壓制防守 (Bearish)"
        rec_desc = "價格低於月線、月線低於季線，且期貨低於現貨超過 40 點"
    else:
        rec_label = "🟡 區間箱型拉鋸 (Neutral)"
        rec_desc = "未符合上述任一條件，方向不明"

    atr = safe_float(df_fut['ATR14'].iloc[-1], default=150.0) if 'ATR14' in df_fut.columns else 150.0
    recent_high = df_fut['High'].tail(20).max()
    recent_low = df_fut['Low'].tail(20).min()

    target_high = max(recent_high, last_fut + 2.0 * atr)
    target_low = min(recent_low, last_fut - 2.0 * atr)
    target_mean = (last_fut + target_high) / 2.0 if last_fut > ma20 else last_fut

    return {
        "has_data": True,
        "rec_label": rec_label,
        "rec_desc": rec_desc,
        "target_mean": target_mean,
        "target_high": target_high,
        "target_low": target_low,
        "rule_based": True,      # R11.7：這是均線與 ATR 規則，不是期顧或分析師意見，家數不得捏造
        "opinions": 0
    }

@st.cache_data(ttl=60, show_spinner=False)
def fetch_and_calc(ticker: str, period: str = "1y"):
    try:
        obj = yf.Ticker(ticker)
        # 未還原權息日 K：與證交所即時成交價、模組 44（十大指標）同一價格基準。
        # 還原權息價再接上未還原的即時價，會在最後一根造成假跳空，RSI/MACD/均線因此與其他模組不一致。
        df = obj.history(period=period, auto_adjust=False, timeout=4)
        if df.empty or len(df) < 15:
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        from stock_analysis_v117 import checked_daily_frame
        if ticker.endswith("=X") or ticker.startswith("^"):
            # R11.4：Yahoo 外匯／指數日線常有個別 K 棒開收超出高低（實測 USDTWD、JPY 整段被拒，外匯頁顯示「檢索中」）。
            # 外匯與指數只剔除不合理的那幾根，不整段捨棄；個股維持嚴格檢查。
            _ok = ((df["Low"] > 0) & (df["Low"] <= df[["Open", "Close"]].min(axis=1) * (1 + 1e-6))
                   & (df[["Open", "Close"]].max(axis=1) <= df["High"] * (1 + 1e-6)))
            df = df[_ok]
            if "Volume" in df.columns:
                df = df.assign(Volume=df["Volume"].fillna(0).clip(lower=0))
            if len(df) < 15:
                return None
        df = checked_daily_frame(df)
        if df is None:
            return None

        official_close = None
        if ticker.upper().endswith((".TW", ".TWO")):     # R14.2：缺最近收盤日時，先用官方日報補，再合併即時價
            from market_live import fill_official
            filled, official_close = fill_official(df, ticker, datetime.now(TAIPEI_TZ))
            filled = checked_daily_frame(filled) if official_close else None
            if filled is not None:
                df = filled
            else:
                official_close = None
        confirmed = df.copy()
        if (".TW" in ticker.upper() or ".TWO" in ticker.upper()) and not ticker.endswith("=F"):
            from stock_analysis_v117 import regular_trade
            twse_live = fetch_twse_realtime(ticker)
            if twse_live:
                now_taipei = datetime.now(TAIPEI_TZ)
                snap = [twse_live.get(k) for k in ("open", "high", "low", "match_price", "volume")]
                try:
                    snap_ok = (all(not isinstance(v, bool) and math.isfinite(float(v)) for v in snap)
                               and float(snap[2]) <= float(snap[3]) <= float(snap[1]) and float(snap[4]) >= 0)
                except (TypeError, ValueError, OverflowError):
                    snap_ok = False
                # 區間倒置、非有限數或成交價在區間外的快照不合併，沿用已確認日 K。
                if snap_ok and regular_trade(twse_live, now_taipei):
                    last_idx = df.index[-1]
                    # 時區化索引一律換成台北日期再比對，UTC 索引不會差一天。
                    last_date = (last_idx.tz_convert(TAIPEI_TZ) if last_idx.tz is not None else last_idx).date()
                    today_date = now_taipei.date()

                    if last_date < today_date:
                        new_ts = pd.Timestamp(today_date, tz=last_idx.tz)
                        new_row = pd.DataFrame([{
                            'Open': twse_live['open'],
                            'High': twse_live['high'],
                            'Low': twse_live['low'],
                            'Close': twse_live['match_price'],
                            'Volume': twse_live['volume']
                        }], index=[new_ts])
                        df = pd.concat([df, new_row])
                    elif last_date == today_date:
                        df.iloc[-1, df.columns.get_loc('Close')] = twse_live["match_price"]
                        if twse_live["open"] > 0 and df.iloc[-1]['Open'] <= 0:
                            df.iloc[-1, df.columns.get_loc('Open')] = twse_live["open"]
                        df.iloc[-1, df.columns.get_loc('High')] = max(df.iloc[-1]['High'], twse_live["high"], twse_live["match_price"])
                        df.iloc[-1, df.columns.get_loc('Low')] = min(v for v in (df.iloc[-1]['Low'], twse_live["low"], twse_live["match_price"]) if v > 0)
                        # 累計成交量只增不減：較早或較小的快照不倒寫已確認的量。
                        if twse_live["volume"] > df.iloc[-1]['Volume']:
                            df.iloc[-1, df.columns.get_loc('Volume')] = twse_live["volume"]

        # 合併即時報價後若檢查不過（區間倒置、非有限數等），退回已確認的日 K，不讓單一快照拿掉整頁分析。
        merged = checked_daily_frame(df)
        df = merged if merged is not None and len(merged) >= len(confirmed) else confirmed

        df['MA5'] = df['Close'].rolling(5, min_periods=5).mean()
        df['MA20'] = df['Close'].rolling(20, min_periods=20).mean()
        df['MA60'] = df['Close'].rolling(60, min_periods=60).mean()
        df['Vol_MA5'] = df['Volume'].rolling(5, min_periods=5).mean()

        from stock_analysis_v117 import momentum_series
        indicators = momentum_series(df["Close"].tolist())
        for key, values in zip(("RSI14", "DIF", "MACD", "OSC"), indicators):
            df[key] = pd.Series(values, index=df.index, dtype="float64")

        hl = df['High'] - df['Low']
        hc = (df['High'] - df['Close'].shift()).abs()
        lc = (df['Low'] - df['Close'].shift()).abs()
        tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
        # Wilder ATR(14)：以第 2～15 根真實波幅平均為種子，之後 (前值×13＋新值)/14。
        # 與模組 44（十大指標）相同定義，兩處停損距離才對得起來。
        df['ATR14'] = wilder_smooth(tr, 14, start=1)

        df = df.copy()
        if official_close:
            df.attrs["official_close"] = official_close.isoformat()
        if ticker in ("TSM", "^SOX"):       # 日線缺最近一場時，頁首用這個正規盤收盤價補
            from stock_analysis_v117 import us_close_meta
            df.attrs["us_close"] = us_close_meta(obj)
        return df
    except Exception:
        return None

@st.cache_data(ttl=7200, show_spinner=False)
def fetch_fundamentals(ticker: str):
    clean_code, market = normalize_ticker(ticker)
    if market == "futures":
        return {"has_data": False, "is_etf": False, "score": None, "reasons": []}

    try:
        info = fetch_yf_shared_info(ticker)
        is_etf = info.get('quoteType') == 'ETF' or clean_code.startswith(('00', '01'))

        if is_etf:
            yield_raw = info.get('yield', info.get('dividendYield', None))
            beta_raw = info.get('beta', None)
            nav_raw = info.get('navPrice', None)

            yield_val = safe_float(yield_raw * 100 if yield_raw is not None else None, default=None)
            # R11.4：Yahoo 對台股 ETF 的 yield 欄位常失真（實測 00830 顯示 13.1%、00878 11.2%）。
            # 改以近 12 個月實際配息 ÷ 現價計算；算不出時才用 Yahoo 值，且超過 30% 視為異常、標 ★待核對（None）。
            try:
                _px = safe_float(info.get("regularMarketPrice") or info.get("previousClose"), None)
                _dv = yf.Ticker(ticker).dividends
                if _px and _dv is not None and len(_dv):
                    _idx = pd.to_datetime(_dv.index)
                    _idx = _idx.tz_localize(None) if getattr(_idx, "tz", None) is not None else _idx
                    _recent = _dv[_idx >= pd.Timestamp.now() - pd.Timedelta(days=365)]
                    if len(_recent):
                        yield_val = float(_recent.sum()) / _px * 100.0
            except Exception:
                pass
            if yield_val is not None and not (0 <= yield_val <= 30):
                yield_val = None
            beta_val = safe_float(beta_raw, default=None)
            nav_val = safe_float(nav_raw, default=None)

            if yield_val is None and beta_val is None:
                return {
                    "has_data": False,
                    "is_etf": True,
                    "score": None,
                    "yield": None,
                    "beta": None,
                    "nav": nav_val,
                    "category": info.get('category', '指數股票型基金 (ETF)'),
                    "reasons": ["⚠️ 查無足夠之配息率與 Beta 數據，未計入基本面評分"]
                }

            fund_score = 0
            reasons = []

            if yield_val is not None:
                if yield_val >= 7.0:
                    fund_score += 25
                    reasons.append(f"預估年化殖利率 {yield_val:.1f}%，高息防禦優勢顯著")
                elif yield_val >= 4.5:
                    fund_score += 20
                    reasons.append(f"預估年化殖利率 {yield_val:.1f}%，配息收益穩定")
                else:
                    fund_score += 15
                    reasons.append(f"年化殖利率 {yield_val:.1f}%，屬成長/海外型 ETF")

            if beta_val is not None:
                if beta_val <= 0.8:
                    fund_score += 15
                    reasons.append(f"Beta 係數 {beta_val:.2f}，抗跌防禦性佳")
                elif beta_val <= 1.2:
                    fund_score += 12
                    reasons.append(f"Beta 係數 {beta_val:.2f}，走勢貼近大盤指數")
                else:
                    fund_score += 8
                    reasons.append(f"Beta 係數 {beta_val:.2f}，波動幅度相對較大")

            reasons.append("屬一籃子分散配置標的 (註：未評估費用率、折溢價與配息來源)")

            return {
                "has_data": True,
                "is_etf": True,
                "score": fund_score,
                "yield": yield_val,
                "beta": beta_val,
                "nav": nav_val,
                "category": info.get('category', '指數股票型基金 (ETF)'),
                "reasons": reasons
            }
        else:
            roe_raw = info.get('returnOnEquity', None)
            op_raw = info.get('operatingMargins', None)
            pe_raw = info.get('trailingPE', None)
            de_raw = info.get('debtToEquity', None)

            if roe_raw is None and op_raw is None and pe_raw is None and de_raw is None:
                return {
                    "has_data": False,
                    "is_etf": False,
                    "score": None,
                    "roe": None,
                    "op_margin": None,
                    "pe": None,
                    "debt_ratio": None,
                    "reasons": ["⚠️ 查無足夠之財報數據，未計入基本面評分"]
                }

            roe_val = safe_float(roe_raw * 100 if roe_raw is not None else None, default=None)
            op_margin_val = safe_float(op_raw * 100 if op_raw is not None else None, default=None)
            pe_val = safe_float(pe_raw, default=None)
            de_val = safe_float(de_raw, default=None)

            fund_score = 0
            reasons = []

            if roe_val is not None:
                if roe_val >= 15:
                    fund_score += 15
                    reasons.append(f"ROE 達 {roe_val:.1f}%，資本回報效率極佳")
                elif roe_val >= 10:
                    fund_score += 10
                    reasons.append(f"ROE 達 {roe_val:.1f}%，維持穩健水準")
                else:
                    reasons.append(f"ROE 偏低 ({roe_val:.1f}%)")

            if op_margin_val is not None:
                if op_margin_val >= 15:
                    fund_score += 15
                    reasons.append(f"營業利益率 {op_margin_val:.1f}%，本業競爭優勢顯著")
                elif op_margin_val >= 8:
                    fund_score += 10
                    reasons.append(f"營業利益率 {op_margin_val:.1f}%，本業獲利扎實")
                else:
                    reasons.append(f"營業利益率偏低 ({op_margin_val:.1f}%)")

            if pe_val is not None:
                if pe_val <= 0:
                    reasons.append("本益比不適用（近四季處於虧損狀態）")
                elif 8 <= pe_val <= 25:
                    fund_score += 10
                    reasons.append(f"本益比 {pe_val:.1f}x，估值處合理區間")
                elif 0 < pe_val < 8:
                    fund_score += 7
                    reasons.append(f"本益比低估 ({pe_val:.1f}x)")
                else:
                    fund_score += 4
                    reasons.append(f"本益比偏高 ({pe_val:.1f}x)")

            if de_val is not None:
                if de_val <= 80:
                    fund_score += 10
                    reasons.append(f"負債權益比 (D/E) 適度 ({de_val:.1f}%)，財務結構穩健 (註：各產業基準差異大)")
                elif de_val <= 150:
                    fund_score += 6
                    reasons.append(f"負債權益比 (D/E) 常態 ({de_val:.1f}%) (註：各產業基準差異大)")
                else:
                    reasons.append(f"負債權益比 (D/E) 偏高 ({de_val:.1f}%) (註：各產業基準差異大)")

            return {
                "has_data": True,
                "is_etf": False,
                "score": fund_score,
                "roe": roe_val,
                "op_margin": op_margin_val,
                "pe": pe_val,
                "debt_ratio": de_val,
                "reasons": reasons
            }
    except Exception:
        return {
            "has_data": False,
            "is_etf": False,
            "score": None,
            "roe": None,
            "op_margin": None,
            "pe": None,
            "debt_ratio": None,
            "reasons": ["⚠️ 基本面連線逾時，未計入基本面評分"]
        }

def analyze_opening_and_ma(df_stock, live_info=None):
    if df_stock is None or len(df_stock) == 0:
        return {}, "資料不足", 0, 0.0, 0.0, "⚪ 無資料", ["資料不足"]

    last = df_stock.iloc[-1]
    prev = df_stock.iloc[-2] if len(df_stock) >= 2 else last
    close = safe_float(last['Close'])
    has_ma5 = pd.notna(last.get('MA5'))
    has_ma20 = pd.notna(last.get('MA20'))
    has_ma60 = pd.notna(last.get('MA60'))
    ma5 = safe_float(last.get('MA5'), close)
    ma20 = safe_float(last.get('MA20'), close)
    ma60 = safe_float(last.get('MA60'), ma20)

    ma_status = {
        "ma5_diff": ((close - ma5) / (ma5 + 1e-9)) * 100 if has_ma5 else 0.0,
        "ma20_diff": ((close - ma20) / (ma20 + 1e-9)) * 100 if has_ma20 else 0.0,
        "ma60_diff": ((close - ma60) / (ma60 + 1e-9)) * 100 if has_ma60 else 0.0,
        "ma5_val": ma5,
        "ma20_val": ma20,
        "ma60_val": ma60,
        "has_ma5": has_ma5,
        "has_ma20": has_ma20,
        "has_ma60": has_ma60
    }

    if not has_ma20:
        ma_alignment = "⏳ 歷史樣本未滿 20 日 (均線暖機未完成，系統阻斷買進)"
        ma_score = 0
    elif has_ma60 and close > ma5 > ma20 > ma60:
        ma_alignment = "🔥 完美多頭排列 (價格 > 日線 > 月線 > 季線)"
        ma_score = 25
    elif has_ma60 and close > ma20 and ma20 > ma60:
        ma_alignment = "📈 中長線偏多架構 (守穩月線與季線)"
        ma_score = 18
    elif not has_ma60 and close > ma5 > ma20:
        ma_alignment = "📈 短中期偏多架構 (站上日線與月線，季線暖機中)"
        ma_score = 18
    elif has_ma60 and close < ma5 < ma20 < ma60:
        ma_alignment = "❄️ 完全空頭排列 (價格被所有均線下壓)"
        ma_score = 0
    else:
        ma_alignment = "🔄 均線震盪糾結 (多空方向待表態)"
        ma_score = 10

    open_p = safe_float(last['Open'], close)
    prev_close = safe_float(prev['Close'], close)
    gap_pct = ((open_p - prev_close) / (prev_close + 1e-9)) * 100
    intraday_pct = ((close - open_p) / (open_p + 1e-9)) * 100

    opening_diag = []
    if gap_pct >= 1.0:
        opening_diag.append(f"強勢跳空開高 (+{gap_pct:.2f}%)，多方意圖明確。")
    elif gap_pct <= -1.0:
        opening_diag.append(f"弱勢跳空開低 ({gap_pct:.2f}%)，下檔承接力道待觀察。")
    else:
        opening_diag.append(f"平盤附近開出 ({gap_pct:+.2f}%)，由盤中量能決定方向。")

    if close > open_p:
        k_type = "🔴 盤中實體紅 K (開低走高或強開強走)"
        opening_diag.append("多方持續推進，買盤居主導地位。")
    elif close < open_p:
        k_type = "🟢 盤中實體黑 K (開高走低或弱勢下殺)"
        opening_diag.append("需留意盤中逢高調節或避險賣壓。")
    else:
        k_type = "⚪ 盤中十字星 (多空平手拉鋸)"

    return ma_status, ma_alignment, ma_score, gap_pct, intraday_pct, k_type, opening_diag


@st.cache_data(ttl=300, show_spinner=False)
def analyze_forex_data():
    res = {
        "twd_rate": None,
        "twd_change": 0.0,
        "twd_status": "資料檢索中",
        "twd_trend": "平穩",
        "dxy_rate": None,
        "dxy_trend": "中立",
        "jpy_rate": None,
        "jpy_risk": "正常",
        "source": "Yahoo 即時外匯",
        "has_real_twd": False
    }

    bot_data = fetch_bot_forex()
    if bot_data:
        res["twd_rate"] = bot_data["usd_twd"]
        res["source"] = bot_data["source"]
        res["has_real_twd"] = True

    df_usdtwd = fetch_and_calc("USDTWD=X")
    if df_usdtwd is None:
        df_usdtwd = fetch_and_calc("TWD=X")
    df_dxy = fetch_and_calc("DX-Y.NYB")
    df_jpy = fetch_and_calc("JPY=X")

    try:
        if df_usdtwd is not None and len(df_usdtwd) >= 2:
            last_twd = safe_float(df_usdtwd.iloc[-1]['Close'])
            prev_twd = safe_float(df_usdtwd.iloc[-2]['Close'])
            ma20_twd = safe_float(df_usdtwd['MA20'].iloc[-1], last_twd)

            if not res["has_real_twd"] and last_twd > 0:
                res["twd_rate"] = last_twd
                res["has_real_twd"] = True

            if last_twd > 0 and prev_twd > 0:
                diff = last_twd - prev_twd
                res["twd_change"] = diff
                if diff < -0.05:
                    res["twd_status"] = "🟢 今日強勢升值 (外資熱錢湧入)"
                elif diff > 0.05:
                    res["twd_status"] = "🔴 今日明顯貶值 (外資匯出壓力)"
                else:
                    res["twd_status"] = "⚪ 今日窄幅震盪整理"

                if res["twd_rate"] and res["twd_rate"] < ma20_twd:
                    res["twd_trend"] = "波段升值格局 (有利權值股與台指)"
                else:
                    res["twd_trend"] = "波段貶值格局 (權值承壓，有利外銷)"

        if df_dxy is not None and len(df_dxy) >= 2:
            last_dxy = safe_float(df_dxy.iloc[-1]['Close'])
            ma20_dxy = safe_float(df_dxy['MA20'].iloc[-1], last_dxy)
            res["dxy_rate"] = last_dxy
            if last_dxy > 0:
                res["dxy_trend"] = "偏強 (美元強勢，新興市場資金保守)" if last_dxy > ma20_dxy else "偏弱 (美元回落，熱錢回流)"

        if df_jpy is not None and len(df_jpy) >= 5:
            last_jpy = safe_float(df_jpy.iloc[-1]['Close'])
            ma5_jpy = safe_float(df_jpy['MA5'].iloc[-1], last_jpy)
            res["jpy_rate"] = last_jpy
            if last_jpy > 0 and ma5_jpy > 0 and (last_jpy - ma5_jpy) / (ma5_jpy + 1e-9) < -0.015:
                res["jpy_risk"] = "⚠️ 警示：日圓近期急升，提防日圓套利平倉賣壓！"
            else:
                res["jpy_risk"] = "✅ 正常：日圓匯率平穩，無顯著平倉風險"
    except Exception:
        pass

    return res

# ----------------- 美股夜盤與核心指標即時監控模組 -----------------
@st.cache_data(ttl=60, show_spinner=False)
def fetch_us_live_indicators():
    """抓取美股最新完整收盤或盤中 K 線報價（含 K 棒時間戳）"""
    targets = [
        ("台積電 ADR", "TSM", "$"),
        ("費半 ETF", "SOXX", "$"),
        ("輝達 NVDA", "NVDA", "$"),
        ("那指期貨", "NQ=F", "點"),
        ("10年美債", "^TNX", "bps")  # 修改為 bp
    ]
    data = []
    for label, sym, unit in targets:
        try:
            t = yf.Ticker(sym)
            hist = t.history(period="5d", interval="1d")
            
            if hist is not None and not hist.empty:
                if isinstance(hist.columns, pd.MultiIndex):
                    hist.columns = hist.columns.get_level_values(0)
                
                # 取最後一筆有效報價
                last_idx = hist.index[-1]
                cur = safe_float(hist['Close'].iloc[-1])
                prev = safe_float(hist['Close'].iloc[-2]) if len(hist) >= 2 else cur
                
                diff = cur - prev
                # ^TNX 特殊處理：改為基點 (bps) 變動
                if sym == "^TNX":
                    diff_bps = diff * 100.0
                    pct = 0.0
                    data.append({
                        "label": label, "symbol": sym, "unit": "%",
                        "price": cur, "diff": diff_bps, "pct": pct,
                        "bar_time": last_idx.strftime("%Y-%m-%d %H:%M") if hasattr(last_idx, "strftime") else str(last_idx)
                    })
                else:
                    pct = (diff / (prev + 1e-9)) * 100.0
                    if sym.endswith("=F"):
                        try:
                            from next_day_forecast import futures_roll_window
                            if futures_roll_window():
                                # R11.4：季月換月週，連續月期貨前後兩根分屬不同合約
                                label = f"{label}（換月週，漲跌含價差★待核對）"
                        except Exception:
                            pass
                    data.append({
                        "label": label, "symbol": sym, "unit": unit,
                        "price": cur, "diff": diff, "pct": pct,
                        "bar_time": last_idx.strftime("%Y-%m-%d %H:%M") if hasattr(last_idx, "strftime") else str(last_idx)
                    })
        except Exception as e:
            logging.warning(f"fetch_us_live_indicators failed for {sym}: {e}")
            continue
    return data
def render_next_day_forecast_panel(us_data, tw_base_index: float = 0.0):
    # Deprecated: A/B/C/D hardcoded prediction is removed.
    # The live dashboard now exclusively uses `next_day_forecast_fragment` with the trained Ridge model.
    pass

def render_us_live_dashboard(use_expander: bool = True):
    """渲染美股夜盤與即時指標卡片看板（支援外層收斂防巢狀 Expander 異常）"""
    ctx = st.expander("🌐 【美股大盤、ADR 與三大關鍵指標即時監控】", expanded=False) if use_expander else st.container()
    with ctx:
        col_hdr1, col_hdr2 = st.columns([2.4, 1.4])
        with col_hdr1:
            st.caption("即時連線：台積電 ADR、費半、輝達、那指期貨與 10 年美債殖利率")
        with col_hdr2:
            if st.button("🔄 刷新美股", key="btn_refresh_us_live", use_container_width=True):
                fetch_us_live_indicators.clear()
                st.rerun()

        us_data = fetch_us_live_indicators()
        
        # 動態取得最新加權指數點位與時間作為換算基準（優先 TWSE MIS，其次 Yahoo ^TWII）
        live_tw_base = 0.0
        tw_quote_meta = "Yahoo Finance 延遲報價"
        try:
            dash_snap = fetch_twse_market_dashboard()
            if dash_snap and safe_float(dash_snap.get("twii_price")) > 1000.0:
                live_tw_base = safe_float(dash_snap["twii_price"])
                tw_quote_meta = f"TWSE 證交所 ({dash_snap.get('data_time', '即時/收盤')})"
            elif "df_market" in globals() and df_market is not None and not df_market.empty:
                live_tw_base = safe_float(df_market.iloc[-1]["Close"], 0.0)
                last_dt_s = str(df_market.index[-1])[:10]
                tw_quote_meta = f"Yahoo Finance ({last_dt_s} 收盤・延遲行情)"
        except Exception as e:
            logging.warning(f"取得加權指數基準異常: {e}")
            
        if us_data:
            us_cards_html = []
            for idx_u, item in enumerate(us_data):
                sym_u = item["symbol"]
                diff_v = float(item["diff"])
                pct_v = float(item["pct"])
                sign = "+" if diff_v >= 0 else ""
                c_cls = "tw-up" if diff_v > 0 else ("tw-down" if diff_v < 0 else "tw-flat")
                arrow = "▲" if diff_v > 0 else ("▼" if diff_v < 0 else "—")

                if sym_u == "^TNX" or item["unit"] == "%":
                    val_str = f"{item['price']:.2f}%"
                    delta_str = f"{arrow} {sign}{diff_v:.1f} bps"
                elif item["unit"] == "點":
                    val_str = f"{item['price']:,.1f} 點"
                    delta_str = f"{arrow} {sign}{diff_v:,.1f} ({sign}{pct_v:.2f}%)"
                else:
                    val_str = f"{item['unit']}{item['price']:,.2f}"
                    delta_str = f"{arrow} {sign}{diff_v:.2f} ({sign}{pct_v:.2f}%)"

                wide_cls = "m-stat-wide" if (len(us_data) % 2 == 1 and idx_u == len(us_data) - 1) else ""
                us_cards_html.append(
                    f'<div class="m-stat-card {wide_cls}">'
                    f'  <div class="m-stat-lbl">{item["label"]} ({sym_u})</div>'
                    f'  <div class="m-stat-val">{val_str}</div>'
                    f'  <div class="m-stat-sub {c_cls}">{delta_str}</div>'
                    f'</div>'
                )
            st.markdown(f'<div class="m-card-grid">{"".join(us_cards_html)}</div>', unsafe_allow_html=True)

            st.caption(f"🕒 **行情基準來源**：{tw_quote_meta} ｜ 美股數據：Yahoo Finance 跨市場報價（含盤前/盤後延遲提示）")
        else:
            st.info("⚪ 目前外部美股撮合連線中，或遇限流，請稍候點擊右上角刷新。")
            
        # [FIX] 預測模組獨立掛載於外層，無論 Yahoo 是否限流，預測面板都不會消失
        next_day_forecast_fragment(us_data=us_data, tw_base_index=live_tw_base)
def preload_global_benchmarks():
    from concurrent.futures import wait
    tickers = ["^TWII", "WTX=F", "TSM", "^SOX", "^GSPC"]
    results = {}
    ex = ThreadPoolExecutor(max_workers=5)
    try:
        futs = {t: ex.submit(fetch_and_calc, t) for t in tickers}
        wait(futs.values(), timeout=5)
        for t, f in futs.items():
            try:
                results[t] = f.result(timeout=0)
            except Exception:
                results[t] = None
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return results

def analyze_full_stock(ticker, df_stock, df_market, df_futures, df_tsm, df_sox, forex_info, asset_type="tw", include_inst_suite=True):
    live_twse = fetch_twse_realtime(ticker) if asset_type == "tw" else None
    ma_status, ma_alignment, ma_score, gap_pct, intraday_pct, k_type, opening_diag = analyze_opening_and_ma(df_stock, live_twse)

    last_stk = df_stock.iloc[-1]
    prev_stk = df_stock.iloc[-2] if len(df_stock) >= 2 else last_stk
    
    close = safe_float(last_stk['Close'])
    if close <= 0:
        pos_closes = df_stock['Close'][df_stock['Close'] > 0]
        close = safe_float(pos_closes.iloc[-1]) if not pos_closes.empty else 1.0

    atr_val = safe_float(last_stk['ATR14'], default=close * 0.02)

    global_score = 0
    global_reasons = []

    if asset_type == "futures":
        analyst_data = fetch_futures_analyst_consensus(ticker, df_stock, df_market)
        fund_data = {"has_data": False, "score": None, "reasons": []}
        inst_suite = {"has_suite": False}
        global_score = 12
    elif asset_type == "us":
        analyst_data = fetch_analyst_consensus(ticker)
        fund_data = fetch_fundamentals(ticker)
        inst_suite = fetch_institutional_research_suite(ticker) if include_inst_suite else {"has_suite": False}
        global_score = 10
    else:
        analyst_data = fetch_analyst_consensus(ticker)
        fund_data = fetch_fundamentals(ticker)
        inst_suite = fetch_institutional_research_suite(ticker) if include_inst_suite else {"has_suite": False}
        try:
            if df_tsm is not None and len(df_tsm) >= 2:
                tsm_change = ((df_tsm['Close'].iloc[-1] - df_tsm['Close'].iloc[-2]) / (df_tsm['Close'].iloc[-2] + 1e-9)) * 100
                if tsm_change >= 1.5:
                    global_score += 15
                    global_reasons.append(f"TSM ADR 大漲 ({tsm_change:+.1f}%)，國際連動強勁")
                elif tsm_change > 0:
                    global_score += 10
                    global_reasons.append(f"TSM ADR 小漲 ({tsm_change:+.1f}%)，美股平穩偏多")
                else:
                    global_score += 6
            else:
                global_score += 8
        except Exception:
            global_score += 8

    # R13.3：缺大盤資料或日期對不上時為 None（★待核對），不當成 0；美股大盤是標普，不用證交所補
    from desk_ui.daily_levels import excess_return
    _official = None if asset_type == "us" else market98.index_daily
    rel_alpha_20d, rel_alpha_60d = (excess_return(df_stock, df_market, n, _official) for n in (20, 60))

    mkt_score = 0
    mkt_reasons = []
    if df_market is not None and not df_market.empty:
        last_mkt = df_market.iloc[-1]
        if pd.notna(last_mkt.get('MA20')) and last_mkt['Close'] > last_mkt['MA20']:
            mkt_score += 12
            mkt_reasons.append("大盤站上月線 (20MA)，多方主導發球權")
        elif pd.notna(last_mkt.get('MA20')):
            mkt_reasons.append("大盤跌破月線，系統性拉回風險偏高")
        if pd.notna(last_mkt.get('MA20')) and pd.notna(last_mkt.get('MA60')) and last_mkt['MA20'] > last_mkt['MA60']:
            mkt_score += 8
            mkt_reasons.append("大盤季線多頭架構 (20MA > 60MA)")

    tech_score = 0
    tech_reasons = []
    has_vol_ma5 = pd.notna(last_stk.get('Vol_MA5')) and safe_float(last_stk.get('Vol_MA5')) > 0
    vol_ratio = (safe_float(last_stk['Volume']) / (safe_float(last_stk['Vol_MA5']) + 1e-9)) if has_vol_ma5 else 0.0
    if close > prev_stk['Close'] and has_vol_ma5 and vol_ratio >= 1.2:
        tech_score += 10
        tech_reasons.append(f"量增價漲 (爆量比: {vol_ratio:.1f}x)")
    elif close > prev_stk['Close']:
        tech_score += 5
        tech_reasons.append("價漲但量能平淡")

    osc_curr = safe_float(last_stk.get('OSC'), default=None) if pd.notna(last_stk.get('OSC')) else None
    osc_prev = safe_float(prev_stk.get('OSC'), default=None) if pd.notna(prev_stk.get('OSC')) else None
    if osc_curr is not None and osc_curr > 0 and osc_prev is not None and osc_curr > osc_prev:
        tech_score += 8
        tech_reasons.append("MACD 紅柱放大，攻擊動能足")
    elif osc_curr is not None and osc_curr > 0:
        tech_score += 4
        tech_reasons.append("MACD 維持多頭")

    rsi_curr = safe_float(last_stk.get('RSI14'), default=None) if pd.notna(last_stk.get('RSI14')) else None
    if rsi_curr is not None:
        if 50 <= rsi_curr <= 70:
            tech_score += 7
            tech_reasons.append(f"RSI 處健康攻擊區 ({rsi_curr:.1f})")
    else:
        tech_reasons.append("RSI14 暖機資料不足 (N/A)")

    analyst_bonus = 0
    if analyst_data["has_data"]:
        if "強力" in analyst_data["rec_label"] or "Strong" in analyst_data["rec_label"]:
            analyst_bonus = 5
        elif "偏多" in analyst_data["rec_label"] or "Buy" in analyst_data["rec_label"]:
            analyst_bonus = 3
        elif "空" in analyst_data["rec_label"] or "Sell" in analyst_data["rec_label"]:
            analyst_bonus = -5

    # 跌破月線時，機構「買進」評等不加分：避免同一畫面出現「禁止做多」又因 Strong Buy 加分
    analyst_bonus_blocked = pd.notna(last_stk.get('MA20')) and close < safe_float(last_stk.get('MA20'), close)
    if analyst_bonus_blocked and analyst_bonus > 0:
        analyst_bonus = 0

    tech_subtotal = global_score + mkt_score + ma_score + tech_score
    if fund_data.get("has_data") and fund_data.get("score") is not None:
        tech_part = tech_subtotal * (60.0 / 85.0)
        fund_part = fund_data['score'] * 0.70
        total_score = int(tech_part + fund_part + analyst_bonus)
    else:
        tech_part = tech_subtotal * (95.0 / 85.0)
        total_score = int(tech_part + analyst_bonus)

    has_stk_ma20 = pd.notna(last_stk.get('MA20'))
    if not has_stk_ma20:
        total_score = min(max(total_score, 0), 49)
    else:
        total_score = min(max(total_score, 0), 100)
    ma20_val = safe_float(last_stk.get('MA20'), close * 0.96) if has_stk_ma20 else (close * 0.96)
    if (not has_stk_ma20) or (close >= ma20_val):
        raw_stop = max(close - 2.0 * atr_val, ma20_val - 0.5 * atr_val)
        stop_loss = min(raw_stop, close * 0.985)
        is_breakdown = False
    else:
        stop_loss = min(close - 2.0 * atr_val, close * 0.985)
        is_breakdown = True
    stop_loss, atr_stop, stop_capped = cap_stop_loss(close, stop_loss)

    # 波段目標只用本身價格結構（近 60 日高點或 ATR 推算）。
    # 分析師目標價是 12 個月預估、且來源未揭露報告日期，不可當 60 日波段目標。
    recent_60d_high = safe_float(df_stock['High'].tail(60).max(), close * 1.08)
    if recent_60d_high > close:
        target_60d = recent_60d_high
    else:
        target_60d = max(close + 2.5 * atr_val, close * 1.08)

    return {
        "total_score": total_score,
        "fund_score": fund_data.get('score'),
        "close": close,
        "stop_loss": stop_loss,
        "atr_stop": atr_stop,
        "stop_capped": stop_capped,
        "target_60d": target_60d,
        "is_breakdown": is_breakdown,
        "ma_status": ma_status,
        "ma_alignment": ma_alignment,
        "gap_pct": gap_pct,
        "intraday_pct": intraday_pct,
        "k_type": k_type,
        "opening_diag": opening_diag,
        "global_reasons": global_reasons,
        "mkt_reasons": mkt_reasons,
        "tech_reasons": tech_reasons,
        "fund_data": fund_data,
        "analyst_data": analyst_data,
        "inst_suite": inst_suite,
        "rel_alpha_20d": rel_alpha_20d,
        "rel_alpha_60d": rel_alpha_60d,
        "forex_info": forex_info,
        "live_info": live_twse,
        "asset_type": asset_type
    }

# 期貨保證金集中管理與基準日期標示（期交所可能動態調整，請以最新公告為準）
FUTURES_MARGIN_SOURCE = "臺灣期貨交易所 (TAIFEX) 基準參數（人工定期校驗）"

# ----------------- Gemini 輕量按鈕觸發・質化操盤劇本模組 -----------------
def get_gemini_api_key() -> str:
    """使用者在本次連線填的金鑰優先，其次才是 st.secrets 與環境變數。"""
    own = str(st.session_state.get("session_gemini_api_key", "")).strip()
    if own:
        return own
    try:
        if "GEMINI_API_KEY" in st.secrets and str(st.secrets["GEMINI_API_KEY"]).strip():
            return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass
    return os.environ.get("GEMINI_API_KEY", "").strip()


@st.cache_data(ttl=86400, show_spinner=False)
def get_available_gemini_models(api_key: str):
    """帳號可用的文字模型；查詢失敗會丟例外，不快取失敗結果。"""
    return gemini_client.list_models(api_key)


@st.cache_data(ttl=1800, show_spinner=False)
def _gemini_playbook_cached(api_key: str, model_name: str, prompt: str, discovered: tuple):
    return gemini_client.generate(prompt, api_key, requested=model_name, discovered=discovered, max_tokens=4096, timeout=(3.5, 20.0))


def fetch_gemini_qualitative_playbook(
    api_key: str,
    model_name: str,
    ticker_label: str,
    asset_type: str,
    close_p: float,
    total_score: int,
    ma_alignment: str,
    ma20_diff: float,
    is_breakdown: bool,
    k_type: str,
    gap_pct: float,
    vix_line: str,
    vix_ok: bool,
    rel_alpha_20d: float | None,
    rec_label: str,
    news_titles_tuple: tuple
):
    """
    輕量級 Gemini API 質化劇本解讀（成功結果快取 30 分鐘，失敗不快取）
    """
    if not api_key:
        return False, "⚠️ 尚未設定 Gemini API Key。請展開頁面頂部「⚙️ 個人風控本金、當沖折讓與看盤備忘錄」填入金鑰，或於 Streamlit Secrets 設定 `GEMINI_API_KEY`。"

    from desk_ui.daily_levels import excess_text
    news_str = "；".join(news_titles_tuple[:3]) if news_titles_tuple else "★待核對（沒有取得外電標題，不代表沒有消息）"
    trend_state = "跌破月線(20MA)空方防守格局" if is_breakdown else "站穩月線(20MA)之上多方控盤格局"

    prompt_text = (
        f"你是一位資深機構級量化操盤手與風險控管專家。請針對標的【{ticker_label}】（資產類別：{asset_type}）"
        f"進行「純質化（Qualitative）盤勢氛圍與次日應變劇本解讀」。\n\n"
        f"【嚴格紀律限制】：\n"
        f"1. 系統的停損價、目標價與可買張數/口數皆已由 Python 確定性演算法精確算出，請勿在文字中自行捏造、重算或篡改任何具體進出場價位與下單張數/口數。\n"
        f"2. 請專注於「多空發球權定調、指標共振或背離解讀、總經 VIX 避險情緒連動、盤中應變劇本」。\n"
        f"3. 總字數控制在 320 字以內，條列分明、直指要害。\n\n"
        f"【系統已算出之客觀量化狀態】：\n"
        f"- 最新報價：{close_p:,.2f} ｜ 綜合量化總分：{total_score} / 100\n"
        f"- 均線結構：{ma_alignment}（月線 20MA 乖離率：{ma20_diff:+.2f}% ｜ 位階：{trend_state}）\n"
        f"- 開盤型態：{k_type}（跳空幅度：{gap_pct:+.2f}%）\n"
        f"- 近 20 日相對大盤超額報酬 (Alpha)：{excess_text(rel_alpha_20d)}\n"
        f"- 評等（個股為 Yahoo 共識；期貨為本站均線規則）：{rec_label}\n"
        f"- 全市場 VIX 恐慌指數：{vix_line}\n"
        f"{'' if vix_ok else '  （VIX 沒有資料：不得填入、推測或引用任何 VIX 數值與高低判斷；第 3 點請寫明「VIX ★待核對」。）' + chr(10)}"
        f"- 近期焦點外電標題：{news_str}\n\n"
        f"請嚴格依以下三個小標題輸出 Markdown：\n"
        f"1. 🎯 **多空結構與籌碼定調**（判讀技術位階與相對大盤強弱）\n"
        f"2. ⚡ **盤中實戰應變劇本**（結合開盤型態、均線乖離與防守價紀律；不得建議當沖、放空）\n"
        f"3. 🚨 **VIX 宏觀波動與極限風控提醒**（點出當前最需提防的系統性風險）"
    )

    discovered = ()
    if not model_name or "自動" in str(model_name):
        try:
            discovered = tuple(get_available_gemini_models(api_key))
        except gemini_client.GeminiError:
            pass   # 查不到清單就用預設模型
    try:
        used, text = _gemini_playbook_cached(api_key, str(model_name or ""), prompt_text, discovered)
    except gemini_client.GeminiError as exc:
        return False, f"⚠️ Gemini AI 暫時無法回應（{exc}）。系統量化指標與風控計算均維持正常運作。"
    return True, f"*(由 `{used}` 產出・30 分鐘內重複使用同一結果)*\n\n{text}"

FUTURES_MARGIN_UPDATED_AT = "2026-11-01"  # 基準日：請以期交所最新公告為準

TW_FUTURES_SPECS = {
    "WTX": {
        "name": "台指期貨 (大台)",
        "point_value": 200,
        "tick_size": 1.0,
        "tick_value": 200,
        "initial_margin": 338000,
        "maintenance_margin": 269000,
        "settlement_margin": 259000,
        "desc": "全市場主力大額籌碼風向核心，每點 200 元（基準日 2026-11-01，待期交所最新公告確認）"
    },
    "MTX": {
        "name": "小型台指 (小台)",
        "point_value": 50,
        "tick_size": 1.0,
        "tick_value": 50,
        "initial_margin": 84500,
        "maintenance_margin": 67250,
        "settlement_margin": 64750,
        "desc": "散戶與短線波段核心，每點 50 元（基準日 2026-11-01，待期交所最新公告確認）"
    },
    "WMT": {
        "name": "微型台指 (微台)",
        "point_value": 10,
        "tick_size": 1.0,
        "tick_value": 10,
        "initial_margin": 16900,
        "maintenance_margin": 13450,
        "settlement_margin": 12950,
        "desc": "小資量化避險首選，每點 10 元（基準日 2026-11-01，待期交所最新公告確認）"
    },
    "TE": {
        "name": "電子期貨",
        "point_value": 4000,
        "tick_size": 0.05,
        "tick_value": 200,
        "initial_margin": 368000,
        "maintenance_margin": 293000,
        "settlement_margin": 282000,
        "desc": "追蹤電子類股，每點 4,000 元（每跳 0.05 點 = 200 元；基準日 2026-11-01，待期交所最新公告確認）"
    },
    "TF": {
        "name": "金融期貨",
        "point_value": 1000,
        "tick_size": 0.2,
        "tick_value": 200,
        "initial_margin": 146000,
        "maintenance_margin": 116000,
        "settlement_margin": 112000,
        "desc": "大型金控資產指標，每點 1,000 元（每跳 0.2 點 = 200 元；基準日 2026-11-01，待期交所最新公告確認）"
    }
}

@st.cache_data(ttl=600, show_spinner=False)
def fetch_stock_news(ticker: str):
    try:
        t = yf.Ticker(ticker)
        news_list = t.news
        if not news_list:
            return []
        formatted = []
        for n in news_list[:6]:
            content = n.get('content', {}) if isinstance(n.get('content'), dict) else {}
            title = content.get('title') or n.get('title') or '市場焦點快訊'

            provider_dict = content.get('provider', {}) if isinstance(content.get('provider'), dict) else {}
            publisher = provider_dict.get('displayName') or n.get('publisher') or '財經即時訊'

            canon_dict = content.get('canonicalUrl', {}) if isinstance(content.get('canonicalUrl'), dict) else {}
            click_dict = content.get('clickThroughUrl', {}) if isinstance(content.get('clickThroughUrl'), dict) else {}
            link = canon_dict.get('url') or click_dict.get('url') or n.get('link') or '#'

            pub_ts = safe_float(n.get('providerPublishTime'))
            pub_date_str = content.get('pubDate', '')
            if pub_ts > 0:
                pub_time = datetime.fromtimestamp(pub_ts, tz=TAIPEI_TZ).strftime("%m/%d %H:%M")
            elif pub_date_str:
                try:
                    published = datetime.fromisoformat(str(pub_date_str).replace("Z", "+00:00"))
                    pub_time = published.astimezone(TAIPEI_TZ).strftime("%m/%d %H:%M") if published.tzinfo else "時間待核對"
                except ValueError:
                    pub_time = "時間待核對"
            else:
                pub_time = "時間待核對"

            formatted.append({
                "title": title,
                "publisher": publisher,
                "link": link,
                "time": pub_time
            })
        return formatted
    except Exception:
        return []


MARKET_QUALITY_UNIVERSE = [
    ("台積電", "2330.TW", "半導體先進製程龍頭"),
    ("聯發科", "2454.TW", "IC設計領航者"),
    ("鴻海", "2317.TW", "全球電子代工/AI伺服器"),
    ("廣達", "2382.TW", "AI伺服器領導大廠"),
    ("緯穎", "6669.TW", "雲端資料中心伺服器"),
    ("台達電", "2308.TW", "電源管理與綠能永續"),
    ("富邦金", "2881.TW", "金控獲利龍頭"),
    ("國泰金", "2882.TW", "全方位金控旗艦"),
    ("中信金", "2891.TW", "消費金融與財富管理龍頭"),
    ("兆豐金", "2886.TW", "官股外匯獲利模範生"),
    ("長榮", "2603.TW", "全球貨櫃航運龍頭"),
    ("奇鋐", "3017.TW", "散熱模組領導大廠"),
    ("雙鴻", "3324.TWO", "水冷散熱關鍵大廠"),
    ("大立光", "3008.TW", "光學鏡頭專利領先者"),
    ("元大台灣50", "0050.TW", "台股核心藍籌組合")
]

ETF_UNIVERSE = [
    ("元大台灣50", "0050.TW", "市值型", "台股市值前50大權值龍頭"),
    ("富邦台50", "006208.TW", "市值型", "低經理費追蹤台股前50大龍頭"),
    ("元大高股息", "0056.TW", "高股息", "預測未來高現金殖利率"),
    ("國泰永續高股息", "00878.TW", "高股息", "ESG+過去3年平均高殖利率/季配"),
    ("群益台灣精選高息", "00919.TW", "高股息", "宣告股利精準篩選/高配息率"),
    ("復華台灣科技優息", "00929.TW", "高股息", "全科技股高股息/月配息代表"),
    ("元大台灣價值高息", "00940.TW", "高股息", "巴菲特價值投資/自由現金流"),
    ("統一FANG+", "00757.TW", "海外科技", "美國科技巨頭/高成長高動能"),
    ("國泰費城半導體", "00830.TW", "海外半導體", "全球半導體硬體/AI上游核心"),
    ("富邦NASDAQ", "00662.TW", "海外美股", "追蹤美國那斯達克100科技成長"),
    ("元大美債20年", "00679B.TWO", "債券避險", "長天期美債/降息受惠"),
    ("國泰20年美債", "00687B.TWO", "債券避險", "長天期美債/穩定債息")
]

EARNINGS_CALLS = [
    {"公司": "台積電 (2330)", "重要性": "⭐⭐⭐⭐⭐", "期間": "每季第 1 個月中旬 (1/4/7/10月)", "重點觀測": "資本支出、CoWoS產能、AI半導體展望、N2量產節奏"},
    {"公司": "聯發科 (2454)", "重要性": "⭐⭐⭐⭐", "期間": "每季底至次月首週 (1/4/7/10月)", "重點觀測": "天璣旗艦晶片出貨、車用與邊緣AI ASIC設計案營收佔比"},
    {"公司": "鴻海 (2317)", "重要性": "⭐⭐⭐⭐", "期間": "每季中旬 (3/5/8/11月)", "重點觀測": "GB200/NVL72 伺服器量產交期、電動車與毛利率"},
    {"公司": "廣達 (2382)", "重要性": "⭐⭐⭐⭐", "期間": "每季中旬 (3/5/8/11月)", "重點觀測": "AI伺服器機櫃出貨比重、車用電子獲利動能"},
    {"公司": "富邦金 (2881)", "重要性": "⭐⭐⭐", "期間": "每季下旬 (3/5/8/11月)", "重點觀測": "海外債券投資評價、壽險避險成本與股利配發能力"}
]

US_FUT_LIST = [
    ("微那斯達克期 (NQ)", "NQ=F", "全球科技龍頭風向球"),
    ("小標普500期 (ES)", "ES=F", "美股大盤流動性與宏觀資產"),
    ("道瓊期貨 (YM)", "YM=F", "傳統價值龍頭與金融防禦"),
    ("羅素2000期 (RTY)", "RTY=F", "中小型股景氣復甦動能")
]

# ================= 四大權威機構研究報告渲染器 =================
def render_institutional_research_panel(res, ticker_raw, mode_type="tw"):
    suite = res.get("inst_suite", {})
    if not suite or not suite.get("has_suite"):
        return

    fin = suite["financial_analysis"]
    eq = suite["equity_research"]
    earn = suite["earnings_reviewer"]
    mkt = suite["market_researcher"]
    an_data = res["analyst_data"]
    curr_code = "USD" if mode_type == "us" else "NTD"
    curr_sym = "USD" if mode_type == "us" else "元"
    disp_name = get_stock_display_label(ticker_raw, is_fav=False)

    with st.expander("🏛️ 【四大權威機構深度研究報告】Financial / Equity / Earnings / Market", expanded=True):
        st.caption("整合華爾街與法人機構四大核心投研維度：財務分析、股票估值研究、財報盈餘檢視、市場籌碼與相對強度。")
        tab_fa, tab_eq, tab_er, tab_mr, tab_export = st.tabs([
            "📊 財務分析", "📑 股票研究", "📈 財報分析", "🌐 市場研究", "📥 完整報告"
        ])

        with tab_fa:
            st.markdown("#### 📊 Financial Analysis（企業財務結構與現金流護城河）")
            fa_c1, fa_c2, fa_c3 = st.columns(3)
            fa_c1.metric("毛利率 (Gross)", f"{fin['gross_margin']:.1f}%" if fin['gross_margin'] is not None else "未揭露")
            fa_c2.metric("營益率 (Operating)", f"{fin['op_margin']:.1f}%" if fin['op_margin'] is not None else "未揭露")
            fa_c3.metric("淨利率 (Net)", f"{fin['profit_margin']:.1f}%" if fin['profit_margin'] is not None else "未揭露")

            fa_c4, fa_c5, fa_c6 = st.columns(3)
            fa_c4.metric("股東權益報酬 (ROE)", f"{fin['roe']:.1f}%" if fin['roe'] is not None else "未揭露")
            fa_c5.metric("資產報酬率 (ROA)", f"{fin['roa']:.1f}%" if fin['roa'] is not None else "未揭露")
            fa_c6.metric("負債權益比 (D/E)", f"{fin['debt_to_equity']:.1f}%" if fin['debt_to_equity'] is not None else "未揭露")

            fa_c7, fa_c8 = st.columns(2)
            cr_str = f"{fin['current_ratio']:.2f}" if fin['current_ratio'] is not None else "--"
            qr_str = f"{fin['quick_ratio']:.2f}" if fin['quick_ratio'] is not None else "--"
            fa_c7.metric("流動比率 / 速動比率", f"{cr_str} / {qr_str}")
            fa_c8.metric("自由現金流 (FCF)", format_large_money(fin['free_cf'], curr_code))

            st.markdown(f"""
            <div class="inst-report-box">
                <b>💡 首席財務分析師診斷：</b><br>
                • <b>帳上現金部位</b>：{format_large_money(fin['total_cash'], curr_code)} ｜ <b>總負債規模</b>：{format_large_money(fin['total_debt'], curr_code)}<br>
                • <b>營業現金流 (OCF)</b>：{format_large_money(fin['op_cf'], curr_code)}（{'🟢 現金流充沛，具備強大資本支出與配息底氣' if (fin['op_cf'] and fin['op_cf'] > 0) else '⚪ 現金流資料待更新或屬金融/ETF資產'}）
            </div>
            """, unsafe_allow_html=True)

        with tab_eq:
            st.markdown("#### 📑 Equity Research（機構估值模型與目標位階研究）")
            eq_c1, eq_c2, eq_c3 = st.columns(3)
            eq_c1.metric("歷史本益比 (Trailing PE)", f"{eq['trailing_pe']:.1f}x" if (eq['trailing_pe'] and eq['trailing_pe'] > 0) else "不適用")
            eq_c2.metric("預估本益比 (Forward PE)", f"{eq['forward_pe']:.1f}x" if (eq['forward_pe'] and eq['forward_pe'] > 0) else "未揭露")
            eq_c3.metric("股價淨值比 (P/B)", f"{eq['pb_ratio']:.2f}x" if eq['pb_ratio'] is not None else "未揭露")

            eq_c4, eq_c5, eq_c6 = st.columns(3)
            eq_c4.metric("PEG 成長估值比", f"{eq['peg_ratio']:.2f}" if eq['peg_ratio'] is not None else "未揭露")
            eq_c5.metric("EV / EBITDA", f"{eq['ev_ebitda']:.1f}x" if eq['ev_ebitda'] is not None else "未揭露")
            eq_c6.metric("現金殖利率", f"{eq['div_yield']:.2f}%" if eq['div_yield'] is not None else "未揭露")

            upside_str = "暫無目標均價"
            c_price = safe_float(res.get('close', 0.0))
            if an_data.get("target_mean", 0) > 0 and c_price > 0:
                up_val = ((an_data["target_mean"] - c_price) / c_price) * 100.0
                upside_str = f"目標均價 {an_data['target_mean']:.2f} {curr_sym}（潛在空間 {up_val:+.1f}%，區間 {an_data['target_low']:.1f} ~ {an_data['target_high']:.1f}）"
            elif an_data.get("target_mean", 0) > 0:
                upside_str = f"目標均價 {an_data['target_mean']:.2f} {curr_sym}"

            val_verdict = "合理估值區間"
            if eq['forward_pe'] and eq['trailing_pe'] and eq['forward_pe'] < eq['trailing_pe']:
                val_verdict = "🟢 未來盈餘成長帶動 Forward PE 收斂，具備估值擴張潛力"
            elif eq['trailing_pe'] and eq['trailing_pe'] > 35:
                val_verdict = "🟡 高本益比成長溢價區，需高度仰賴後續財報高成長支撐"

            st.markdown(f"""
            <div class="inst-report-box">
                <b>💡 機構股票研究評等摘要：</b><br>
                • <b>華爾街/法人共識評等</b>：{an_data.get('rec_label', '⚪ 中立')}（共 {an_data.get('opinions', 0)} 家機構覆蓋）<br>
                • <b>法人目標價位階</b>：{upside_str}<br>
                • <b>估值模型結論</b>：{val_verdict}（每股淨值 Book Value：{f"{eq['book_val']:.2f} {curr_sym}" if eq['book_val'] else "未揭露"}）
            </div>
            """, unsafe_allow_html=True)
            if an_data.get("target_mean", 0) > 0 or an_data.get("opinions", 0):
                st.caption("📎 " + analyst_note(an_data, bool(res.get("is_breakdown"))))

        with tab_er:
            st.markdown("#### 📈 Earnings Reviewer（季度財報成長動能與盈餘驚奇度）")
            er_c1, er_c2, er_c3 = st.columns(3)
            er_c1.metric("營收年增率 (Rev YoY)", f"{earn['rev_growth']:+.1f}%" if earn['rev_growth'] is not None else "未揭露")
            er_c2.metric("盈餘年增率 (Earn YoY)", f"{earn['earn_growth']:+.1f}%" if earn['earn_growth'] is not None else "未揭露")
            er_c3.metric("季度盈餘成長 (QoQ/YoY)", f"{earn['q_earn_growth']:+.1f}%" if earn['q_earn_growth'] is not None else "未揭露")

            er_c4, er_c5 = st.columns(2)
            er_c4.metric("近四季累計 EPS (Trailing)", f"{earn['trailing_eps']:.2f} {curr_sym}" if earn['trailing_eps'] is not None else "未揭露")
            er_c5.metric("法人預估未來 EPS (Forward)", f"{earn['forward_eps']:.2f} {curr_sym}" if earn['forward_eps'] is not None else "未揭露")

            st.caption(f"📌 近四季總營收規模：**{format_large_money(earn['total_rev'], curr_code)}** ｜ EBITDA 獲利規模：**{format_large_money(earn['ebitda_val'], curr_code)}**")

            if earn["surprises"]:
                st.markdown("##### 📋 近四季財報實際 EPS vs 法人預估驚奇度 (Earnings Surprise)")
                st.dataframe(pd.DataFrame(earn["surprises"]), use_container_width=True, hide_index=True)
            else:
                st.info("💡 該標的目前無歷史季度 EPS Surprise 明細表，請參考上方營收與盈餘年增率指標。")

        with tab_mr:
            st.markdown("#### 🌐 Market Researcher（產業地位、機構籌碼與市場相對強度）")
            mr_c1, mr_c2, mr_c3 = st.columns(3)
            mr_c1.metric("總市值規模", format_large_money(mkt['mkt_cap'], curr_code))
            mr_c2.metric("外資/機構持股比", f"{mkt['inst_held']:.1f}%" if mkt['inst_held'] is not None else "未揭露")
            mr_c3.metric("Beta 波動風險", f"{mkt['beta']:.2f}" if mkt['beta'] is not None else "未揭露")

            mr_c4, mr_c5 = st.columns(2)
            _a20, _a60 = res.get('rel_alpha_20d'), res.get('rel_alpha_60d')
            mr_c4.metric("近 20 日相對大盤超額報酬 (Alpha)", _excess_text(_a20),
                         None if _a20 is None else "強於大盤" if _a20 > 0 else "弱於大盤")
            mr_c5.metric("近 60 日相對大盤超額報酬 (Alpha)", _excess_text(_a60),
                         None if _a60 is None else "波段領頭羊" if _a60 > 0 else "波段落後大盤")

            pos_52w_str = "未揭露"
            if mkt['high_52w'] and mkt['low_52w'] and (mkt['high_52w'] - mkt['low_52w']) > 0:
                pos_pct = ((c_price - mkt['low_52w']) / (mkt['high_52w'] - mkt['low_52w'])) * 100.0
                pos_52w_str = f"位於 52 週區間之 {pos_pct:.1f}% 位階（低點 {mkt['low_52w']:.2f} ～ 高點 {mkt['high_52w']:.2f}）"

            st.markdown(f"""
            <div class="inst-report-box">
                <b>💡 市場與籌碼研究員觀點：</b><br>
                • <b>所屬產業板塊</b>：{mkt['sector']} — {mkt['industry']}<br>
                • <b>52 週價格位階</b>：{pos_52w_str}<br>
                • <b>籌碼穩定度</b>：內部人/大股東持股 {f"{mkt['insider_held']:.1f}%" if mkt['insider_held'] is not None else "--"} ｜ 10日均量 vs 3月均量比：{f"{(mkt['avg_vol_10d']/(mkt['avg_vol_3m']+1e-9)):.2f}x" if (mkt['avg_vol_10d'] and mkt['avg_vol_3m']) else "--"}
            </div>
            """, unsafe_allow_html=True)

            if mkt["summary_text"]:
                st.markdown("##### 📖 企業核心業務與全球競爭護城河簡介")
                st.info(mkt["summary_text"])

        with tab_export:
            st.markdown("#### 📥 完整機構級四維度投研報告（可直接複製或下載存檔）")
            report_md = f"""# 🏛️ 【{disp_name}】機構級四維度深度研究報告
- **報告生成時間**：{datetime.now(TAIPEI_TZ).strftime('%Y-%m-%d %H:%M')}
- **當前最新報價**：{res['close']:.2f} {curr_sym} ｜ **量化綜合總分**：{res['total_score']} / 100
- **建議波段停損價**：{f"{res['stop_loss']:.2f} {curr_sym}" if res.get('stop_loss') else '★待核對'} ｜ **波段目標價**：{res['target_60d']:.2f} {curr_sym}

---
## 1. 📊 Financial Analysis（財務分析）
- **三率表現**：毛利率 `{f"{fin['gross_margin']:.1f}%" if fin['gross_margin'] is not None else "N/A"}` ｜ 營益率 `{f"{fin['op_margin']:.1f}%" if fin['op_margin'] is not None else "N/A"}` ｜ 淨利率 `{f"{fin['profit_margin']:.1f}%" if fin['profit_margin'] is not None else "N/A"}`
- **資本報酬**：ROE `{f"{fin['roe']:.1f}%" if fin['roe'] is not None else "N/A"}` ｜ ROA `{f"{fin['roa']:.1f}%" if fin['roa'] is not None else "N/A"}`
- **償債與現金流**：負債權益比 `{f"{fin['debt_to_equity']:.1f}%" if fin['debt_to_equity'] is not None else "N/A"}` ｜ 自由現金流 `{format_large_money(fin['free_cf'], curr_code)}`

## 2. 📑 Equity Research（股票估值研究）
- **機構共識評等**：{an_data.get('rec_label', 'N/A')}（共 {an_data.get('opinions', 0)} 家機構追蹤，目標均價 `{an_data.get('target_mean', 0):.2f} {curr_sym}`）
- **核心估值倍數**：Trailing PE `{f"{eq['trailing_pe']:.1f}x" if eq['trailing_pe'] else "N/A"}` ｜ Forward PE `{f"{eq['forward_pe']:.1f}x" if eq['forward_pe'] else "N/A"}` ｜ P/B `{f"{eq['pb_ratio']:.2f}x" if eq['pb_ratio'] else "N/A"}` ｜ EV/EBITDA `{f"{eq['ev_ebitda']:.1f}x" if eq['ev_ebitda'] else "N/A"}`

## 3. 📈 Earnings Reviewer（財報與盈餘分析）
- **成長動能**：營收年增率 `{f"{earn['rev_growth']:+.1f}%" if earn['rev_growth'] is not None else "N/A"}` ｜ 盈餘年增率 `{f"{earn['earn_growth']:+.1f}%" if earn['earn_growth'] is not None else "N/A"}`
- **每股盈餘**：Trailing EPS `{f"{earn['trailing_eps']:.2f}" if earn['trailing_eps'] is not None else "N/A"}` ｜ Forward EPS `{f"{earn['forward_eps']:.2f}" if earn['forward_eps'] is not None else "N/A"}`

## 4. 🌐 Market Researcher（市場與籌碼研究）
- **產業板塊**：{mkt['sector']} / {mkt['industry']} ｜ **總市值**：{format_large_money(mkt['mkt_cap'], curr_code)}
- **機構籌碼與相對強度**：外資/機構持股 `{f"{mkt['inst_held']:.1f}%" if mkt['inst_held'] is not None else "N/A"}` ｜ 近20日相對大盤 Alpha `{_excess_text(res.get('rel_alpha_20d'))}` ｜ 近60日相對大盤 Alpha `{_excess_text(res.get('rel_alpha_60d'))}`
- **技術均線結構**：{res['ma_alignment']}
"""
            st.code(report_md, language="markdown")
            st.download_button(
                label="💾 下載完整機構研究報告 (.md)",
                data=report_md.encode("utf-8"),
                file_name=f"Research_Report_{ticker_raw}_{datetime.now(TAIPEI_TZ).strftime('%Y%m%d')}.md",
                mime="text/markdown",
                use_container_width=True,
                key=f"dl_rep_{ticker_raw}_{mode_type}"
            )

# ================= 模組共用渲染器 =================
def sanitize_analyst_targets(an_data, close):
    """R11.3：分析師目標價合理性檢查。Yahoo 共識不提供券商與報告日期；
    若目標均價與現價差距過大（> +80% 或 < -45%），或上緣超過現價 2.5 倍，
    多半是未調整除權、減資或過時資料：不顯示數字，改標 ★待核對。"""
    an = dict(an_data or {})
    c = safe_float(close)
    tm, th = safe_float(an.get("target_mean")), safe_float(an.get("target_high"))
    if c > 0 and tm > 0 and (tm / c > 1.8 or tm / c < 0.55 or (th > 0 and th / c > 2.5)):
        an["target_flag"] = (f"★待核對：分析師目標價 {tm:,.1f}（上緣 {th:,.1f}）與現價 {c:,.2f} 差距過大，"
                             "來源未揭露券商與報告日期，疑似未調整除權／減資或過時資料，本站不採用。")
        an["target_mean"] = an["target_high"] = an["target_low"] = 0.0
    return an


def _main_verdict(res, df_asset, mode_type):
    """R11.3：診斷頁與個股頁共用主結論與主防守價（desk_ui.verdict）。期貨不適用。"""
    if mode_type == "futures":
        return res, None
    res = dict(res, analyst_data=sanitize_analyst_targets(res.get("analyst_data") or {}, res.get("close")))
    try:
        from desk_ui import entry as _entry, verdict as _verdict
        v = _verdict.unify(_entry.analyze(_verdict.frame_from_ohlc(df_asset)), res.get("close"))
    except Exception:
        v = None
    # 沒有主防守價時 stop_loss 為 None（畫面標 ★待核對），不用 2×ATR 試算值頂替
    return dict(res, model_stop=res.get("stop_loss"), stop_loss=(v or {}).get("stop"), stop_capped=False), v


def scan_badge(tone, score, labels):
    """掃描頁燈號：主結論不是「符合」時最多給黃燈；不新增或待核對給紅燈。"""
    good, mid, low = labels
    if tone in ("bad", "na") or score < 60:
        return low
    return good if tone == "ok" and score >= 75 else mid


def tw_diagnosis_gate(ticker, df_asset=None, today=None):
    """台股診斷前的標的檢查，回傳要顯示的原因；可以診斷時回傳空字串。

    已下市與可轉債不診斷；日線缺漏太多交易日（停牌或來源中斷）時也不拿舊 K 線給買賣點。"""
    from desk_ui import policy as _policy
    text = _policy.no_diagnosis_text(ticker)
    if text or df_asset is None or df_asset.empty:
        return text
    from stock_analysis_v117 import is_date_stale
    last = df_asset.index[-1]
    last = (last.tz_convert(TAIPEI_TZ) if getattr(last, "tzinfo", None) is not None else last).strftime("%Y-%m-%d")
    stale, _ = is_date_stale(last, today=today)
    if stale:
        return (f"★待核對：{_policy.bare(ticker)} 的日線停在 {last}，可能停牌或行情來源中斷。"
                "資料恢復前暫停判讀，不顯示買賣點、防守價與部位試算。")
    return ""


def missing_close_text(ticker, df_asset, now=None):
    """R14.2：缺最近一個收盤日、官方日報也補不到時，回傳要顯示的原因；資料齊全回傳空字串。"""
    if df_asset is None or not str(ticker).upper().endswith((".TW", ".TWO")):
        return ""
    from market_live import missing_close
    day = missing_close(df_asset, now or datetime.now(TAIPEI_TZ))
    if day is None:
        return ""
    last = df_asset.index[-1]
    last = last.tz_convert(TAIPEI_TZ) if getattr(last, "tzinfo", None) is not None else last
    return (f"★待核對：{str(ticker).split('.')[0]} 缺 {day:%m/%d} 收盤資料（目前日線到 {last:%m/%d}），官方日報也還對不上，"
            "可能是資料延遲、除權息或停牌。已停止計算，不顯示現價、買賣點與防守價；請稍後再按一次診斷。")


def render_analysis_view(res, df_asset, mode_type="tw", custom_spec=None, fallback_warning=None, ticker_raw=None, is_spot_fallback=False):
    res, main_v = _main_verdict(res, df_asset, mode_type)
    if mode_type != "futures":
        from desk_ui import verdict as _verdict
        _code = str(ticker_raw or "").split(".")[0]
        _dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        _name = re.sub(r"\s*[（(]\s*" + re.escape(_code) + r"\s*[)）]\s*", "", get_stock_display_label(ticker_raw, is_fav=False)) if ticker_raw else _code
        st.markdown(_verdict.banner_html(main_v, _name or _code, _code, dark=_dark), unsafe_allow_html=True)
        if (res.get("analyst_data") or {}).get("target_flag"):
            st.warning(res["analyst_data"]["target_flag"])
        if res.get("model_stop"):
            st.caption(f"本頁的 2×ATR 模型停損 {safe_float(res['model_stop']):.2f} 只用來對照波動，不是停損；"
                       + (f"停損、風險與可買張數一律以主防守價 {res['stop_loss']:.2f} 計算（與個股頁相同）。" if res.get("stop_loss")
                          else "目前沒有低於現價的主防守價（★待核對），停損、風險與可買張數暫停計算。"))
        # R11.5／R11.7：當日目標價與回檔（台股與 ETF；美股無漲跌停與台股升降單位，不套用）
        if mode_type in ("tw", "etf") and df_asset is not None:
            try:
                from desk_ui import daily_levels as _dl, policy as _policy
                _now = datetime.now(TAIPEI_TZ)
                _dl_res = _dl.compute(df_asset, now=_now, live_price=res.get("close"),
                                      is_etf=(mode_type == "etf" or _code.startswith("00")),
                                      limit=_policy.price_limit(_code),
                                      prev_ref=_dl.reference_price(fetch_twse_realtime(ticker_raw), _now))
                _dl_res = _dl.with_probs(_dl_res, _outlook.current())
                st.markdown(_dl.strip_html(_dl_res, dark=_dark), unsafe_allow_html=True)
                with st.expander("📏 每日目標價與回檔數據（命中率與近 10 日）", expanded=False):
                    st.markdown(_dl.html(_dl_res, dark=_dark, main_stop=(main_v or {}).get("stop")),
                                unsafe_allow_html=True)
            except Exception:
                st.caption("當日目標價與回檔：★待核對（日線格式無法解析）")
        # R12.6：28 種選股法命中（收盤資料，不影響主結論與主防守價）
        if mode_type == "tw":
            from desk_ui import screens28 as _s28
            _s28_pack, _ = _s28.ready(timeout=6)
            if _s28_pack:
                st.markdown(_s28.stock_html(_s28_pack, ticker_raw, datetime.now(TAIPEI_TZ), dark=_dark), unsafe_allow_html=True)
        # R14.1：六種經典策略現況（收盤資料，不影響主結論與主防守價）
        if mode_type in ("tw", "etf"):
            from desk_ui import classic_page as _cp
            try:
                _cp_d, _cp_now = _cp.ready(timeout=4), datetime.now(TAIPEI_TZ)
                _cp_html = _cp.stock_html(_cp_d, _cp.stock_status(_cp_d, ticker_raw, df_asset, _cp_now), _cp_now)
            except Exception:
                _cp_html = '<p>六種經典策略：★待核對（日線格式無法解析）</p>'
            if _cp_html:
                st.markdown(_cp_html, unsafe_allow_html=True)
            # R15.0：籌碼與財報重點（公開資料，不影響主結論與主防守價）
            from desk_ui import chips_page as _chips
            _chips.summary(ticker_raw, _chips.from_frame(df_asset), f"chips_open_{mode_type}", timeout=4)
    has_ma20_flag = res.get('ma_status', {}).get('has_ma20', True)
    is_downtrend = bool(has_ma20_flag and (res.get('is_breakdown', False) or (res['close'] < res['ma_status']['ma20_val'])))
    close = safe_float(res.get('close', 0.0))
    if close <= 0:
        close = 1.0

    raw_stop = safe_float(res.get('stop_loss', 0.0))
    if close > 0 and 0 < raw_stop < close:
        risk_unit = close - raw_stop
    else:
        risk_unit = max(close * 0.015, 1.0)
    target_1 = (close + (1.5 * risk_unit)) if (not is_downtrend and not is_spot_fallback) else None
    no_stop = mode_type != "futures" and not (0 < raw_stop < close)   # 沒有主防守價就不試算風險與張數
    if no_stop:
        target_1 = None
    an_data = res['analyst_data']
    stable_key_suffix = f"{mode_type}_{ticker_raw or 'default'}"

    if mode_type == "futures":
        currency_sym = "點"
        unit_name = "口 (Lots)"
        spec = custom_spec or TW_FUTURES_SPECS.get("WTX", {"tick_value": 200, "initial_margin": 250000, "maintenance_margin": 192000, "name": "台指期貨", "desc": "台指契約"})
    elif mode_type == "us":
        currency_sym = "USD"
        unit_name = "股 (Shares)"
    else:
        currency_sym = "元"
        unit_name = "張 (Lots)"

    stop_txt = "★待核對" if no_stop else f"{raw_stop:.2f} {currency_sym}"

    if fallback_warning:
        st.info(fallback_warning)

    disp_header = get_stock_display_label(ticker_raw, is_fav=False) if ticker_raw else ""
    if disp_header:
        st.markdown(f"**📌 當前診斷標的：`{disp_header}`**")

    if res.get("live_info"):
        status_badge = twse_display_status(res["live_info"])
        st.caption(f"⚡ **TWSE 撮合系統** ｜ {status_badge}")
    elif mode_type == "futures":
        st.caption(f"⚡ **期貨專屬規格載入** ｜ 單位：指數點 ｜ {spec['name']} 保證金參數就位")
    elif mode_type == "us":
        st.caption(f"⚡ **美股即時行情連線** ｜ 幣別：USD ｜ 資料更新時序完整")

    if mode_type in ("tw", "us") and ticker_raw:
        m_key = "tw" if mode_type == "tw" else "us"
        cur_favs = user_memory.get(f"{m_key}_favorites", [])
        is_fav = ticker_raw in cur_favs
        fav_label = "⭐ 已加入常用清單 (點此移出)" if is_fav else "☆ 收藏至常用清單"
        if st.button(fav_label, use_container_width=True, key=f"btn_fav_toggle_{stable_key_suffix}"):
            toggle_favorite_stock(m_key, ticker_raw)
            st.rerun()

    try:
        from desk_ui import visual_hub as _vh
        _sc_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        _ma20_val = (res.get("ma_status") or {}).get("ma20_val") if has_ma20_flag else None
        st.markdown(
            _vh.stock_scorecard_html(
                label=disp_header or str(ticker_raw or ""),
                score=res.get("total_score"),
                close=close,
                stop_loss=None if (no_stop or is_spot_fallback) else raw_stop,
                target_price=target_1,
                currency=currency_sym,
                ma20=_ma20_val,
                is_downtrend=is_downtrend,
                no_stop=no_stop or is_spot_fallback,
                dark=_sc_dark,
            ),
            unsafe_allow_html=True,
        )
    except Exception:
        pass

    c1, c2 = st.columns(2)
    c1.metric("綜合決策總分", f"{res['total_score']} / 100")
    c2.metric("最新點位/現價", f"{close:.2f} {currency_sym}")

    c3, c4 = st.columns(2)
    risk_pct = (risk_unit / close * 100.0) if close > 0 else 0.0
    if is_spot_fallback:
        # R11.4：現貨參考模式已停用停損試算，這裡不再顯示由現貨算出的期貨停損數字
        c3.metric("建議防守價 (停損)", "停用")
        c4.metric("最大預期風險", "停用")
    else:
        c3.metric("建議防守價 (停損)", f"{stop_txt}")
        c4.metric("最大預期風險", "★待核對" if no_stop else f"{risk_pct:.2f}%")
    if res.get("stop_capped"):
        atr_gap = (close - safe_float(res.get("atr_stop"))) / close * 100.0 if close > 0 else 0.0
        st.caption(
            f"⚠️ 依 2×ATR 計算的停損 {safe_float(res.get('atr_stop')):.2f} {currency_sym} 距現價 {atr_gap:.1f}%，"
            f"超過本站模型設定的 {MAX_STOP_PCT:.0f}% 距離，畫面已套用此參數。僅供試算，實際損失可能更高。"
        )

    # 0. 即時分時走勢圖 & 台股五檔委買賣明細 (雙向深度能量條看板)
    with st.expander("📺 【即時分時走勢圖 (含昨收平盤線 & VWAP均價) ＆ 五檔委買賣明細】", expanded=True):
        chart_ticker = "WTX=F" if mode_type == "futures" else (ticker_raw or "2330.TW")
        if mode_type == "futures" and df_futures_bench is None:
            chart_ticker = "^TWII"
        render_intraday_chart_widget(chart_ticker, title_name=disp_header or chart_ticker)

        live_info = res.get("live_info")
        if (live_info and "盤中即時撮合" in status_badge
                and live_info.get("bid_prices") and live_info.get("ask_prices")):
            st.markdown("#### 📋 證交所即時五檔委買賣盤口深度")
            b_p = live_info["bid_prices"]
            b_v = live_info["bid_vols"]
            a_p = live_info["ask_prices"]
            a_v = live_info["ask_vols"]

            total_bid_v = sum(b_v)
            total_ask_v = sum(a_v)
            total_depth = total_bid_v + total_ask_v
            bid_ratio = (total_bid_v / total_depth * 100.0) if total_depth > 0 else 50.0

            st.caption(f"🔥 **委買總量：{total_bid_v:,} 張 ({bid_ratio:.1f}%)** ｜ ❄️ **委賣總量：{total_ask_v:,} 張 ({100.0-bid_ratio:.1f}%)**")
            st.progress(min(max(bid_ratio / 100.0, 0.0), 1.0))

            max_vol = max(max(b_v, default=1), max(a_v, default=1), 1)

            rows_list = []
            for i in range(max(len(b_p), len(a_p))):
                bp = b_p[i] if i < len(b_p) and b_p[i] > 0 else None
                bv = b_v[i] if i < len(b_v) and b_v[i] > 0 else 0
                ap = a_p[i] if i < len(a_p) and a_p[i] > 0 else None
                av = a_v[i] if i < len(a_v) and a_v[i] > 0 else 0

                bp_str = f"{bp:,.2f}" if bp else "--"
                bv_str = f"{bv:,}" if bv else "--"
                ap_str = f"{ap:,.2f}" if ap else "--"
                av_str = f"{av:,}" if av else "--"

                b_bar_pct = min((bv / max_vol) * 100.0, 100.0) if bv else 0.0
                a_bar_pct = min((av / max_vol) * 100.0, 100.0) if av else 0.0

                row_html = (
                    f"<div style='display:flex; align-items:center; justify-content:space-between; margin-bottom:4px; font-size:0.92rem; height:28px;'>"
                    f"<div style='flex:1; display:flex; align-items:center; justify-content:flex-end; position:relative; background:rgba(229,57,53,0.06); border-radius:4px 0 0 4px; height:100%; padding-right:8px; overflow:hidden;'>"
                    f"<div style='position:absolute; right:0; top:0; bottom:0; width:{b_bar_pct:.1f}%; background:rgba(229,57,53,0.22); z-index:1;'></div>"
                    f"<span style='position:relative; z-index:2; margin-right:8px; opacity:0.78;'>{bv_str}張</span>"
                    f"<b style='position:relative; z-index:2; color:#e53935; font-size:0.96rem;'>{bp_str}</b>"
                    f"</div>"
                    f"<div style='width:36px; text-align:center; font-size:0.75rem; color:var(--qt-ink-2); font-weight:700;'>{i+1}</div>"
                    f"<div style='flex:1; display:flex; align-items:center; justify-content:flex-start; position:relative; background:rgba(67,160,71,0.06); border-radius:0 4px 4px 0; height:100%; padding-left:8px; overflow:hidden;'>"
                    f"<div style='position:absolute; left:0; top:0; bottom:0; width:{a_bar_pct:.1f}%; background:rgba(67,160,71,0.22); z-index:1;'></div>"
                    f"<b style='position:relative; z-index:2; color:#43a047; font-size:0.96rem;'>{ap_str}</b>"
                    f"<span style='position:relative; z-index:2; margin-left:8px; opacity:0.78;'>{av_str}張</span>"
                    f"</div>"
                    f"</div>"
                )
                rows_list.append(row_html)

            depth_board_html = (
                f"<div style='background:rgba(128,128,128,0.04); border:1px solid rgba(128,128,128,0.18); border-radius:10px; padding:8px 10px; margin-top:6px;'>"
                f"<div style='display:flex; justify-content:space-between; font-size:0.78rem; opacity:0.75; margin-bottom:6px; padding:0 6px;'>"
                f"<span>買進掛單 (張數 / 委買價)</span>"
                f"<span>委賣價 / 張數 (賣出掛單)</span>"
                f"</div>"
                f"{''.join(rows_list)}"
                f"</div>"
            )
            st.markdown(depth_board_html, unsafe_allow_html=True)

    # R11.7：分時結構參考（本站不建議當沖，已移除平倉指令與相關話術）
    if mode_type == "tw":
        with st.expander("📐 分時結構參考（VWAP・開盤 15 分區間・CDP）", expanded=False):
            df_intra, _ = fetch_intraday_series(ticker_raw or "2330.TW")
            cdp_info = calc_cdp_levels(df_asset)
            orb_info = calc_orb_levels(df_intra)

            st.caption("只用來看當天價格在均價線與區間的哪個位置。本站不建議當沖；"
                       "CDP 與上方的當日目標價是兩種不同算法，數字會略有差異，進出場以主結論與主防守價為準。")

            if orb_info:
                vwap_val = orb_info["curr_vwap"]
                vwap_diff = ((close - vwap_val) / (vwap_val + 1e-9)) * 100.0
                st.markdown(f"""
                <div class="daytrade-card">
                    <b>🎯 分時結構：</b><br>
                    • <b>型態診斷</b>：{orb_info['status_label']}<br>
                    • <b>開盤 15 分 K 區間</b>：高點 <b class="tw-up">{orb_info['orb_high']:.2f}</b> ｜ 低點 <b class="tw-down">{orb_info['orb_low']:.2f}</b><br>
                    • <b>VWAP 均價線</b>：<b>{vwap_val:.2f}</b>（現價乖離：<span class="{('tw-up' if vwap_diff > 0 else 'tw-down')}">{vwap_diff:+.2f}%</span>）
                </div>
                """, unsafe_allow_html=True)

            if cdp_info:
                st.markdown("##### 📏 今日 CDP 五個參考價")
                st.markdown(f"""
                <div style="background: rgba(128, 128, 128, 0.05); border: 1px solid rgba(128, 128, 128, 0.2); border-radius: 10px; padding: 0.6rem 0.8rem; margin-bottom: 0.6rem; font-size: 0.92rem;">
                    <div style="display:flex; justify-content:space-between; align-items:center; padding: 0.25rem 0; border-bottom: 1px dashed rgba(128,128,128,0.2);">
                        <span>🚨 <b>最高阻力 (AH)</b> <span style="font-size:0.78rem; color:var(--qt-ink-2);">極限超買警戒</span></span>
                        <b class="tw-up" style="font-size:1.05rem;">{cdp_info['AH']:,.2f}</b>
                    </div>
                    <div style="display:flex; justify-content:space-between; align-items:center; padding: 0.25rem 0; border-bottom: 1px dashed rgba(128,128,128,0.2);">
                        <span>🎯 <b>次高阻力 (NH)</b> <span style="font-size:0.78rem; color:var(--qt-ink-2);">第一停利目標</span></span>
                        <b class="tw-up" style="font-size:1.05rem;">{cdp_info['NH']:,.2f}</b>
                    </div>
                    <div style="display:flex; justify-content:space-between; align-items:center; padding: 0.35rem 0; background: rgba(26,115,232,0.08); border-radius: 6px; margin: 0.2rem 0; padding-left: 0.4rem; padding-right: 0.4rem;">
                        <span>⚖️ <b>多空平衡 (CDP)</b> <span style="font-size:0.78rem; color:var(--qt-accent);">強弱分水嶺軸心</span></span>
                        <b style="font-size:1.15rem; color:var(--qt-accent);">{cdp_info['CDP']:,.2f}</b>
                    </div>
                    <div style="display:flex; justify-content:space-between; align-items:center; padding: 0.25rem 0; border-bottom: 1px dashed rgba(128,128,128,0.2);">
                        <span>🛡️ <b>次低支撐 (NL)</b> <span style="font-size:0.78rem; color:var(--qt-ink-2);">短線拉回承接</span></span>
                        <b class="tw-down" style="font-size:1.05rem;">{cdp_info['NL']:,.2f}</b>
                    </div>
                    <div style="display:flex; justify-content:space-between; align-items:center; padding: 0.25rem 0;">
                        <span>❄️ <b>最低支撐 (AL)</b> <span style="font-size:0.78rem; color:var(--qt-ink-2);">超跌極限防守</span></span>
                        <b class="tw-down" style="font-size:1.05rem;">{cdp_info['AL']:,.2f}</b>
                    </div>
                </div>
                """, unsafe_allow_html=True)

            st.markdown("##### 🧮 買賣成本試算（同日買賣稅率；本站不建議當沖）")
            calc_c1, calc_c2 = st.columns(2)
            with calc_c1:
                dt_shares_lot = st.number_input("試算張數", min_value=1, max_value=500, value=1, step=1, key=f"dt_lots_{stable_key_suffix}")
            with calc_c2:
                saved_disc = float(user_memory.get("daytrade_fee_discount", 0.28))
                dt_discount = st.number_input("手續費折讓係數", min_value=0.10, max_value=1.00, value=saved_disc, step=0.01, key=f"dt_disc_{stable_key_suffix}")

            needed_ticks, tick_sz, cost_1lot, profit_1tick = calc_daytrade_breakeven(close, dt_discount)
            total_cost_lots = cost_1lot * dt_shares_lot
            total_1tick_profit = profit_1tick * dt_shares_lot
            net_profit_1tick = total_1tick_profit - total_cost_lots

            grid_r1_c1, grid_r1_c2 = st.columns(2)
            grid_r1_c1.metric("每檔跳動金額", f"{tick_sz:.2f} 元", f"1檔={int(total_1tick_profit):,}元")
            grid_r1_c2.metric("損益兩平需跳動", f"{needed_ticks} 檔", f"跳 {needed_ticks} 檔即保本")

            grid_r2_c1, grid_r2_c2 = st.columns(2)
            grid_r2_c1.metric("買賣總稅費成本", f"{int(total_cost_lots):,} 元", help="已含 0.15% 減半證交稅與折讓手續費")
            net_sign = "+" if net_profit_1tick > 0 else ""
            grid_r2_c2.metric("跳 1 檔淨盈虧", f"{net_sign}{int(net_profit_1tick):,} 元", "實質獲利" if net_profit_1tick > 0 else "未打平稅費")

            st.caption(f"📌 **成本說明**：目前股價為 `{close:.2f}` 元，跳動單位為 `{tick_sz:.2f}` 元。股價要上漲 **{needed_ticks} 檔** 才夠付買賣稅費。這是成本試算，不是進場建議。")

    if mode_type in ("tw", "us"):
        render_institutional_research_panel(res, ticker_raw, mode_type=mode_type)

    guide_title = "🎯 【均線規則判讀 ＆ 期貨下單卡】" if mode_type == "futures" else "🎯 【權威分析師共識 ＆ 精確下單指引】"
    with st.expander(guide_title, expanded=True):
        if an_data.get("rule_based"):
            st.markdown(f"**均線規則判讀：** `{an_data['rec_label']}`")
            st.caption(f"📌 {an_data['rec_desc']}")
            st.caption(f"📊 波動參考區間：**{an_data['target_low']:.1f}** ～ **{an_data['target_high']:.1f} {currency_sym}**"
                       "（近 20 日高低點與 2×ATR 取較寬者）")
            st.caption("📎 以上由本站均線、價差與 ATR 規則推算，不是期顧、法人或分析師意見；目前沒有接入期貨分析師報告來源。")
        elif an_data.get("has_data"):
            st.markdown(f"**機構綜合多空評等：** `{an_data['rec_label']}`")
            st.caption(f"📌 {an_data['rec_desc']}（共計 **{an_data['opinions']} 家** 機構追蹤）")

            a_c1, a_c2 = st.columns(2)
            if an_data['target_mean'] > 0 and close > 0:
                upside_pct = ((an_data['target_mean'] - close) / close) * 100.0
                a_c1.metric("法人目標點位", f"{an_data['target_mean']:.1f} {currency_sym}", f"{upside_pct:+.1f}% 空間")
            elif an_data['target_mean'] > 0:
                a_c1.metric("法人目標點位", f"{an_data['target_mean']:.1f} {currency_sym}")
            else:
                a_c1.metric("法人目標點位", "波段推算")
            a_c2.metric("追蹤覆蓋機構", f"{an_data['opinions']} 家")

            if an_data.get('target_high', 0) > 0:
                st.caption(f"📊 法人區間分歧度：下檔支撐 **{an_data['target_low']:.1f}** ～ 上檔壓力 **{an_data['target_high']:.1f} {currency_sym}**")
            st.caption("📎 " + analyst_note(an_data, is_downtrend))
        else:
            st.info("💡 該標的暫無多數機構公開報告，波段目標依近 60 日高點或 ATR 推算。")

        st.write("---")
        st.markdown(f"### 📋 【精確{unit_name}下單執行卡】")
        if not has_ma20_flag:
            st.warning("⏳ **【MA20 指標暖機中・阻斷買進建議】**：歷史樣本未滿 20 個交易日，月線生命線尚未建立。系統已自動阻斷進場點位與買進建議，請維持空手觀察（建議部位：0）。")
        elif is_spot_fallback:
            st.error("🚨 **【現貨參考模式・停用期貨下單建議】**：外部行情庫暫無此期貨即時撮合數據，目前點位走勢引自加權指數現貨。為防範實盤風控風險，**已停用本卡片之期貨下單點位、停損停利試算與建議口數**！請俟取得真實期貨撮合後再行下單。")
        elif main_v is not None and main_v.get("tone") in ("bad", "warn") and not is_downtrend:
            # R11.4：主結論不是「符合」時不給進場區間，避免同頁一邊「不新增」一邊「分批布局」
            st.warning(f"⏸️ **主結論：{main_v['title']}**　{main_v['reason']}"
                       f"　本卡暫不提供進場區間；持有者依主防守價 `{stop_txt}` 控管。")
        elif is_downtrend:
            _ma20v = safe_float(res['ma_status']['ma20_val'])
            st.error(f"🚫 **月線之下不新增部位**：現價 {close:.2f} {currency_sym} 低於月線 {_ma20v:.2f} {currency_sym}（差 {_ma20v - close:.2f} {currency_sym}，{(close / _ma20v - 1) * 100 if _ma20v else 0:+.2f}%）。差距再小也依同一規則，站回月線後再評估。持有者依主防守價 `{stop_txt}` 控管。")
        elif no_stop:
            st.warning("⏸️ **沒有主防守價（★待核對）**：日線不足，或現價已在近 20 日低點之下。沒有防守價就不給進場區間與目標價。")
        else:
            t1_str = f"{target_1:.2f}" if target_1 is not None else "--"
            st.markdown(f"""
            1. **建議進場區間**：**`{close:.2f} {currency_sym}`**（回測 5MA 不破分批布局）。
            2. **波段防守點位**：**`{stop_txt}`**（跌破點位立即退場，絕不凹單）。
            3. **第一獲利目標**：**`{t1_str} {currency_sym}`**（達成 1.5R 盈虧比，平倉 1/2 入袋並上移防守至成本）。
            4. **波段獲利目標**：**`{res['target_60d']:.2f} {currency_sym}`**（近 60 日高點；已在高點之上時以 2.5×ATR 推算，不採用分析師目標價）。
            """)

    with st.expander("📝 【決策結論與多空架構】", expanded=False):
        if not has_ma20_flag:
            st.warning("### ⏳ 觀察（MA20 暖機未滿 20 筆）：均線資料累積中，阻斷買進建議，部位維持 0")
            st.write("- 由於歷史 K 線樣本尚未達 20 筆，月線（20MA）生命線無法精確計算，為避免訊號失真，請先觀望待資料充足。")
        elif is_spot_fallback:
            st.info("### ⚪ 現貨參考模式：不提供期貨結論\n目前點位取自加權指數現貨，沒有真實期貨報價，暫停多空結論與防守價。")
        elif is_downtrend:
            st.error(f"### 🔴 空方架構：現價（{close:.2f} {currency_sym}）跌破月線生命線（{res['ma_status']['ma20_val']:.2f} {currency_sym}），嚴禁追價摸底！")
            st.write(f"- 當前價位位於月線（20MA）之下，短中期均線蓋頭下壓，等待止跌築底翻揚再行介入。建議防守價位：**{stop_txt}**。")
        elif main_v is not None and main_v.get("tone") in ("bad", "warn"):
            st.warning(f"### 🟡 以主結論為準：{main_v['title']}")
            st.write(f"- {main_v['reason']}")
            st.write(f"- 綜合決策總分 {res['total_score']} 分只描述指標強弱；能否新增部位以主結論為準，持有者依主防守價 **{stop_txt}** 控管。")
        elif no_stop:
            st.warning("### ⏸️ 沒有主防守價（★待核對）：不新增部位")
        elif res['total_score'] >= 75:
            st.success(f"### 🟢 積極偏多：技術量價動能同步翻多，適合進場 (防守: {stop_txt})")
        elif 60 <= res['total_score'] < 75:
            st.warning("### 🟡 穩健觀察：指標整理或分歧，僅限輕倉試單")
        else:
            st.error("### 🔴 暫緩進場：評價過高或短期均線下壓，空手觀望為上")


    # ★ 輕量按鈕觸發：Gemini AI 質化操盤劇本解讀
    with st.expander("🤖 【Gemini 首席操盤手・質化劇本解讀 (輕量按需觸發)】", expanded=False):
        st.caption("⚡ **零記憶體負擔・不干預確定性算術**：點擊下方按鈕後才呼叫雲端模型，針對當前技術位階、VIX 恐慌分位與外電進行質化劇本推演（內建 30 分鐘快取保護，不重複消耗 API 額度）。")
        ai_cache_key = f"ai_playbook_res_{stable_key_suffix}"
        if st.button("🚀 呼叫 Gemini 生成即時多空應變劇本", type="primary", use_container_width=True, key=f"btn_gemini_{stable_key_suffix}"):
            with st.spinner("連線 Gemini AI 進行跨維度質化劇本推演中…"):
                vix_d = fetch_vix_percentile()
                from desk_ui.us_market import vix_text as _vix_text
                vix_line, vix_ok = _vix_text(vix_d, datetime.now(timezone.utc))
                n_items = fetch_stock_news(ticker_raw) if (ticker_raw and mode_type != "futures") else []
                n_titles = tuple( item["title"] for item in n_items[:3] ) if n_items else ()
                sel_model = str(st.session_state.get("gemini_model_choice", ""))
                ok_flag, ai_text = fetch_gemini_qualitative_playbook(
                    api_key=get_gemini_api_key(),
                    model_name=sel_model,
                    ticker_label=disp_header or str(ticker_raw),
                    asset_type=mode_type,
                    close_p=close,
                    total_score=int(res.get("total_score", 0)),
                    ma_alignment=str(res.get("ma_alignment", "")),
                    ma20_diff=safe_float(res.get("ma_status", {}).get("ma20_diff", 0.0)),
                    is_breakdown=bool(is_downtrend),
                    k_type=str(res.get("k_type", "")),
                    gap_pct=safe_float(res.get("gap_pct", 0.0)),
                    vix_line=vix_line,
                    vix_ok=vix_ok,
                    rel_alpha_20d=res.get("rel_alpha_20d"),
                    rec_label=str(an_data.get("rec_label", "中立")),
                    news_titles_tuple=n_titles
                )
                if ok_flag:
                    ai_text += f"\n\n本次採用的 VIX：{vix_line}"
                st.session_state[ai_cache_key] = (ok_flag, ai_text)

        if ai_cache_key in st.session_state:
            ok_flag, ai_text = st.session_state[ai_cache_key]
            if ok_flag:
                st.info(ai_text)
            else:
                st.warning(ai_text)

    # ★ 掛載 V10.25 八大核心量化強化套件 (DCF 估值 / 14日 ATR 防插針 / VCP & CANSLIM / 樣本外壓測回測)
    _shared_yf_info = fetch_yf_shared_info(ticker_raw) if (ticker_raw and mode_type != "futures") else None
    _quant_suite_snap = render_single_stock_quant_expander(
        ticker_raw=str(ticker_raw or "2330.TW"),
        mode_type=mode_type,
        df_asset=df_asset,
        shared_info=_shared_yf_info,
    )
    if isinstance(res, dict):
        res["quant_enhancer_suite"] = _quant_suite_snap

    # ★ 掛載八大機構級 AI 研究員工作站 (交易點子 / 日週線技術 / 回測審計 / 財報追問 / 反方審查)
    _vix_snap = fetch_vix_percentile()
    _news_snap = fetch_stock_news(ticker_raw) if (ticker_raw and mode_type != "futures") else []
    render_stock_ai_agents_expander(
        res=res,
        df_asset=df_asset,
        ticker_raw=str(ticker_raw or "MARKET"),
        mode_type=mode_type,
        api_key=get_gemini_api_key(),
        model_name=str(st.session_state.get("gemini_model_choice", "")),
        vix_info=_vix_snap,
        news_items=_news_snap,
    )

    # ★ 十大技術指標 Check-list 計分儀表板
    with st.expander("📊 【十大技術指標 Check-list 儀表板】量化多空逐項檢視", expanded=False):
        st.caption("透過 10 項嚴格量化規則進行多空體質逐項檢核，暖機資料不足時明確標示 N/A：")
        st.caption(indicator_basis_note(df_asset))
        
        closes_s = df_asset['Close']
        ma5_s = df_asset['MA5'] if 'MA5' in df_asset.columns else closes_s.rolling(5, min_periods=5).mean()
        ma20_s = df_asset['MA20'] if 'MA20' in df_asset.columns else closes_s.rolling(20, min_periods=20).mean()
        ma60_s = df_asset['MA60'] if 'MA60' in df_asset.columns else closes_s.rolling(60, min_periods=60).mean()
        rsi_s = df_asset['RSI14'] if 'RSI14' in df_asset.columns else pd.Series([np.nan]*len(df_asset))
        osc_s = df_asset['OSC'] if 'OSC' in df_asset.columns else pd.Series([np.nan]*len(df_asset))
        vol_s = df_asset['Volume'] if 'Volume' in df_asset.columns else pd.Series([0]*len(df_asset))
        vol_ma5_s = df_asset['Vol_MA5'] if 'Vol_MA5' in df_asset.columns else vol_s.rolling(5, min_periods=5).mean()
        
        c_val = safe_float(closes_s.iloc[-1])
        has_m5 = pd.notna(ma5_s.iloc[-1])
        has_m20 = pd.notna(ma20_s.iloc[-1])
        has_m60 = pd.notna(ma60_s.iloc[-1])
        has_rsi = pd.notna(rsi_s.iloc[-1])
        has_osc = pd.notna(osc_s.iloc[-1])
        has_vol_m5 = pd.notna(vol_ma5_s.iloc[-1]) and safe_float(vol_ma5_s.iloc[-1]) > 0
        has_atr = ('ATR14' in df_asset.columns) and pd.notna(df_asset['ATR14'].iloc[-1])

        m5_v = safe_float(ma5_s.iloc[-1], c_val)
        m20_v = safe_float(ma20_s.iloc[-1], c_val)
        m60_v = safe_float(ma60_s.iloc[-1], c_val)
        rsi_v = safe_float(rsi_s.iloc[-1], default=None) if has_rsi else None
        osc_v = safe_float(osc_s.iloc[-1], default=None) if has_osc else None
        vol_v = safe_float(vol_s.iloc[-1], 0.0)
        vol_m5_v = safe_float(vol_ma5_s.iloc[-1], 1.0)
        
        # 1. 均線排列 (需滿 60 日暖機)
        chk_ma_align = bool(has_m5 and has_m20 and has_m60 and (c_val > m5_v > m20_v > m60_v))
        # 2. 月線生命線 (需滿 20 日暖機)
        chk_ma20 = bool(has_m20 and (c_val > m20_v))
        # 3. 季線多頭 (需滿 60 日暖機)
        chk_ma60 = bool(has_m20 and has_m60 and (m20_v > m60_v))
        # 4. 成交量能爆量 (需滿 5 日均量)
        chk_vol = bool(has_vol_m5 and ((vol_v / (vol_m5_v + 1e-9)) >= 1.2))
        # 5. MACD 多頭攻擊
        chk_macd = bool(has_osc and osc_v is not None and osc_v > 0 and (len(osc_s) >= 2 and pd.notna(osc_s.iloc[-2]) and osc_v > safe_float(osc_s.iloc[-2])))
        # 6. RSI 動能區間 (需滿 14 日暖機，絕不將 NaN 偽裝為 50)
        chk_rsi = bool(has_rsi and rsi_v is not None and (50.0 <= rsi_v <= 70.0))
        # 7. 價格高於開盤價
        o_val = safe_float(df_asset.iloc[-1].get('Open'), c_val)
        chk_k = bool(c_val >= o_val)
        # 8. 波動率防守 (ATR 需滿 14 日暖機)
        atr_v = safe_float(df_asset.iloc[-1].get('ATR14'), default=None) if has_atr else None
        chk_atr = bool(has_atr and atr_v is not None and c_val > 0 and ((atr_v / c_val) < 0.04))
        # 9. 綜合評分門檻
        chk_score = bool(res.get('total_score', 0) >= 70)
        # 10. 相對大盤強度
        alpha_v = res.get('rel_alpha_20d')
        chk_alpha = alpha_v is not None and alpha_v >= 0.0
        
        rsi_disp_note = f"{rsi_v:.1f}" if rsi_v is not None else "N/A 暖機不足"
        atr_disp_note = f"{(atr_v / c_val * 100):.2f}%" if (atr_v is not None and c_val > 0) else "N/A 暖機不足"

        check_items = [
            ("1. 均線完美多頭排列 (P>5MA>20MA>60MA)", chk_ma_align, has_m60, "+15分"),
            ("2. 站穩月線生命線 (Price > 20MA)", chk_ma20, has_m20, "+12分"),
            ("3. 中長線季線多頭架構 (20MA > 60MA)", chk_ma60, has_m60, "+10分"),
            ("4. 盤中帶量攻擊 (成交量 >= 1.2x 5日均量)", chk_vol, has_vol_m5, "+10分"),
            ("5. MACD 動能紅柱放大 (OSC > 0 且擴增)", chk_macd, has_osc, "+10分"),
            (f"6. RSI14 處健康攻擊區 50~70 (當前: {rsi_disp_note})", chk_rsi, has_rsi, "+8分"),
            ("7. 實體 K 棒開低走高或收紅 (Close >= Open)", chk_k, True, "+5分"),
            (f"8. 波動率 ATR14 風控適度 <4% (當前: {atr_disp_note})", chk_atr, has_atr, "+5分"),
            ("9. 總合量化決策評分達標 (Score >= 70分)", chk_score, True, "+15分"),
            (f"10. 近 20 日相對大盤超額報酬 (Alpha >= 0%，當前: {_excess_text(alpha_v)})", chk_alpha, alpha_v is not None, "+10分"),
        ]
        
        ready_items = [x for x in check_items if x[2]]          # 缺資料的項目不算通過，也不算未通過
        passed_count = sum(1 for x in ready_items if x[1])
        pending_note = f"，另有 {len(check_items) - len(ready_items)} 項缺資料不計" if len(ready_items) < len(check_items) else ""
        st.markdown(f"**💡 檢核通過項目：`{passed_count} / {len(ready_items)} 項`**{pending_note}（綜合評分：`{res.get('total_score', 0)} 分`）")
        
        for desc, passed, is_ready, score_val in check_items:
            icon = "★待核對（缺資料，不計）" if not is_ready else "🟢 符合" if passed else "⚪ 未符"
            st.markdown(f"- `{icon}` **{desc}**（權重：{score_val}）")

    with st.expander("⚡ 【開盤即時撮合動態】", expanded=False):
        st.markdown(f"**當前 K 棒型態：** `{res['k_type']}`")
        k1, k2 = st.columns(2)
        k1.metric("開盤跳空幅度", f"{res['gap_pct']:+.2f}%")
        k2.metric("開盤至今漲跌", f"{res['intraday_pct']:+.2f}%")
        st.write("---")
        for d in res['opening_diag']:
            st.write(f"• {d}")

    with st.expander("📏 【日 / 月 / 季線 位階矩陣】", expanded=False):
        st.markdown(f"**均線排列結構：** `{res['ma_alignment']}`")
        m1, m2, m3 = st.columns(3)
        m_stat = res['ma_status']
        m1.metric("日線 (5MA)", f"{m_stat['ma5_val']:.2f}" if m_stat.get('has_ma5', True) else "N/A (未滿5日)", f"{m_stat['ma5_diff']:+.1f}%" if m_stat.get('has_ma5', True) else "暖機中")
        m2.metric("月線 (20MA)", f"{m_stat['ma20_val']:.2f}" if m_stat.get('has_ma20', True) else "N/A (未滿20日)", f"{m_stat['ma20_diff']:+.1f}%" if m_stat.get('has_ma20', True) else "暖機中")
        m3.metric("季線 (60MA)", f"{m_stat['ma60_val']:.2f}" if m_stat.get('has_ma60', True) else "N/A (未滿60日)", f"{m_stat['ma60_diff']:+.1f}%" if m_stat.get('has_ma60', True) else "暖機中")

    if mode_type == "futures":
        with st.expander("💎 【期貨契約規格與保證金護城河】", expanded=False):
            st.markdown(f"**標的商品**：`{spec['name']}` ｜ {spec['desc']}")
            st.caption(f"📌 保證金資料基準日：`{FUTURES_MARGIN_UPDATED_AT}` ｜ 來源：{FUTURES_MARGIN_SOURCE}（期交所可能隨市場波動動態調整，實盤請以期貨商最新公告為準）")
            sp1, sp2 = st.columns(2)
            sp1.metric("每一跳動點價值", f"NT$ {spec['tick_value']:,} 元")
            sp2.metric("原始保證金門檻", f"NT$ {spec['initial_margin']:,} 元")

            sp3, sp4 = st.columns(2)
            sp3.metric("維持保證金警戒線", f"NT$ {spec['maintenance_margin']:,} 元")
            pt_val = spec.get('point_value', spec.get('tick_value', 200))
            contract_nominal_val = close * pt_val
            leverage = (contract_nominal_val / spec['initial_margin']) if spec['initial_margin'] > 0 else 0.0
            sp4.metric("實質契約槓桿倍數", f"{leverage:.1f} 倍")
    else:
        fund_title = "💎 【ETF 專屬體質與配息分析】" if res['fund_data'].get('is_etf') else "💎 【企業基本面體質護城河】"
        with st.expander(fund_title, expanded=False):
            f_data = res['fund_data']
            if not f_data.get("has_data", False):
                st.warning("⚠️ 該標的未揭露足夠之財報/配息數據，系統已將基本面評分排除，並自動重新權衡動能指標。")
            elif f_data.get('is_etf'):
                f1, f2 = st.columns(2)
                f1.metric("預估年化殖利率", f"{f_data['yield']:.1f}%" if f_data['yield'] is not None else "未揭露")
                f2.metric("Beta 波動係數", f"{f_data['beta']:.2f}" if f_data['beta'] is not None else "未揭露")
            else:
                f1, f2 = st.columns(2)
                f1.metric("ROE 股東權益報酬率", f"{f_data['roe']:.1f}%" if f_data['roe'] is not None else "無數據")
                f2.metric("營業利益率", f"{f_data['op_margin']:.1f}%" if f_data['op_margin'] is not None else "無數據")
                f3, f4 = st.columns(2)
                f3.metric("本益比 (PE)", f"{f_data['pe']:.1f}x" if (f_data['pe'] is not None and f_data['pe'] > 0) else "不適用/虧損")
                f4.metric("負債權益比 (D/E)", f"{f_data['debt_ratio']:.1f}%" if f_data['debt_ratio'] is not None else "無數據", help="負債／股東權益比率 (Debt-to-Equity Ratio)，各產業資本結構差異大")
            st.write("---")
            for r in f_data.get('reasons', []):
                st.write(f"• {r}")

    with st.expander("🚪 【階梯式分階出場 SOP】", expanded=False):
        if not has_ma20_flag:
            st.info("⏳ 目前處於 MA20 指標暖機階段（資料未滿 20 筆），暫不提供波段進出場目標價位，建議部位為 0。")
        elif is_spot_fallback:
            st.info("⚪ 目前處於現貨參考模式，請俟取得真實期貨合約撮合點位後再行規劃進出場目標。")
        elif is_downtrend:
            st.warning(f"🚫 空方弱勢架構：現價已跌破月線（20MA），系統暫停提供多單目標，嚴禁逆勢摸底做多！持有部位請嚴格以防守點位 **`{stop_txt}`** 退場止血。")
        elif no_stop:
            st.info("★待核對：目前沒有主防守價，暫不提供分階出場價位。")
        else:
            t1_val_str = f"{target_1:.2f}" if target_1 is not None else "--"
            st.markdown(f"""
            - **初始防守停損**：跌破 **`{stop_txt}`** 嚴格離場，絕不凹單。
            - **第一階段目標（減碼 1/2）**：達 **`{t1_val_str}` {currency_sym}**（1.5R 盈虧比），平倉半數部位入袋並上移防守至成本價（鎖定保本）。
            - **第二階段目標（波段收割）**：達 **`{res['target_60d']:.2f}` {currency_sym}** 分批落袋。
            - **移動停利（Trailing Stop）**：其餘部位收盤跌破 5 日線全數獲利了結。
            """)

    with st.expander(f"💰 【部位風控與建議{unit_name}計算機】", expanded=False):
        col_cap, col_risk = st.columns(2)
        with col_cap:
            if mode_type == "futures":
                default_cap = int(user_memory.get("capital_fut", 1000000))
                cap_step = 100000
                cap_label = "期貨專戶保證金餘額 (NTD)"
            elif mode_type == "us":
                default_cap = int(user_memory.get("capital_us", 50000))
                cap_step = 5000
                cap_label = "總操作資金 (USD)"
            else:
                default_cap = int(user_memory.get("capital_tw", 1000000))
                cap_step = 100000
                cap_label = "總操作資金 (NTD)"
            total_capital = st.number_input(cap_label, value=default_cap, step=cap_step, min_value=0, key=f"calc_cap_{stable_key_suffix}")
        with col_risk:
            default_r = float(user_memory.get("risk_pct", 1.0))
            risk_tolerance = st.slider("單筆最大承受損失比率 (%)", min_value=0.5, max_value=5.0, value=min(max(default_r, 0.5), 5.0), step=0.1, key=f"calc_risk_{stable_key_suffix}")

        max_risk_dollar = total_capital * (risk_tolerance / 100.0)

        if mode_type == "futures":
            pt_val = spec.get('point_value', spec.get('tick_value', 200))
            loss_per_unit = risk_unit * pt_val
            risk_based_pos = int(max_risk_dollar // loss_per_unit) if loss_per_unit > 0 else 0
            margin_max_pos = int(total_capital // spec['initial_margin']) if spec['initial_margin'] > 0 else 0
            suggested_pos = min(risk_based_pos, margin_max_pos)
        elif mode_type == "us":
            loss_per_unit = risk_unit * 1.0
            risk_based_pos = int(max_risk_dollar // loss_per_unit) if loss_per_unit > 0 else 0
            capital_max_pos = int(total_capital // close) if close > 0 else 0
            suggested_pos = min(risk_based_pos, capital_max_pos)
        else:
            loss_per_unit = risk_unit * 1000.0
            risk_based_pos = int(max_risk_dollar // loss_per_unit) if loss_per_unit > 0 else 0
            capital_max_lots = int(total_capital // (close * 1000.0)) if close > 0 else 0
            suggested_pos = min(risk_based_pos, capital_max_lots)

        potential_reward = max(res['target_60d'] - close, 0)
        rr_ratio = potential_reward / risk_unit if risk_unit > 0 else 0

        if not has_ma20_flag:
            suggested_pos = 0
            st.error("🚫 **MA20 暖機未滿 20 筆**：均線生命線尚未建立，系統已全面阻斷買進建議，建議進場部位強制歸 **0**。")
            b1, b2 = st.columns(2)
            b1.metric("單筆最大容許虧損", f"{int(max_risk_dollar):,} 元" if mode_type != "us" else f"{int(max_risk_dollar):,} USD")
            b2.metric("建議進場數量", f"0 {unit_name}")
            b3, b4 = st.columns(2)
            b3.metric("多方目標獲利區", "--")
            b4.metric("預期盈虧比 (R/R)", "--")
        elif is_spot_fallback:
            st.warning("⚪ **現貨參考模式**：由於未能取得真實期貨合約撮合報價，已停用自動可下口數試算與保證金槓桿建議。")
        elif no_stop:
            st.warning(f"⏸️ **沒有主防守價（★待核對）**：無法計算每{unit_name}的停損金額，建議進場數量為 **0 {unit_name}**。")
        elif is_downtrend:
            st.warning(f"⚠️ **空方弱勢警示**：目前處於跌破月線格局，系統建議進場數量為 **0 {unit_name}**（觀望為宜）。若依個人風控上限計算，最多承受規模為 **{suggested_pos} {unit_name}**。")
            b1, b2 = st.columns(2)
            b1.metric("單筆最大容許虧損", f"{int(max_risk_dollar):,} 元" if mode_type != "us" else f"{int(max_risk_dollar):,} USD")
            b2.metric("建議多單進場數量", f"0 {unit_name}")
            b3, b4 = st.columns(2)
            b3.metric("多方目標獲利區", "--")
            b4.metric("多方預期風報比", "--")
        else:
            if main_v is not None and main_v.get("tone") in ("bad", "warn"):
                st.caption(f"主結論為「{main_v['title']}」：以下只是部位大小的風控試算，不代表現在可以進場。")
            b1, b2 = st.columns(2)
            b1.metric("單筆最大容許虧損", f"{int(max_risk_dollar):,} 元" if mode_type != "us" else f"{int(max_risk_dollar):,} USD")
            b2.metric("建議最大進場數量", f"{suggested_pos} {unit_name}", help="同時受限於風險停損額與保證金/現金購買力")
            if mode_type == "tw" and suggested_pos == 0 and risk_unit > 0 and close > 0:
                # R11.4：一張的停損金額超過單筆可承受虧損時，改算零股股數（本站限現股零股 ROD 限價）
                odd = int(min(max_risk_dollar // risk_unit, total_capital // close))
                st.caption(f"一張的停損金額 {risk_unit * 1000:,.0f} 元超過單筆可承受虧損 {max_risk_dollar:,.0f} 元，"
                           f"改用零股：最多約 {odd:,} 股（停損 {risk_unit:,.2f} 元／股）。")
            b3, b4 = st.columns(2)
            b3.metric("目標獲利區", f"{res['target_60d']:.1f} {currency_sym}")
            b4.metric("預期盈虧比 (R/R)", f"{rr_ratio:.2f} : 1")

    with st.expander(f"📊 【過去 1 年{unit_name}策略回測數據 (無前視偏誤模擬)】", expanded=False):
        bt_adv = compute_enhanced_backtest_metrics(df_asset, market_type=mode_type, hold_days=5)
        if bt_adv.get("has_data"):
            bt1, bt2, bt3 = st.columns(3)
            bt1.metric("訊號交易次數", f"{bt_adv['trade_count']} 次")
            bt2.metric("持有 5 日勝率", f"{bt_adv['win_rate_pct']:.1f}%")
            bt3.metric("獲利因子 (PF)", f"{bt_adv['profit_factor']:.2f}")
            bt4, bt5 = st.columns(2)
            bt4.metric("平均淨報酬率", f"{bt_adv['avg_return_pct']:+.2f}%", help=bt_adv["cost_assumption"])
            bt5.metric("簡化交易回撤 (MDD)", f"{bt_adv['max_drawdown_pct']:.2f}%", help="依固定持有期交易序列計算之最大峰谷回撤，未含保證金追繳路徑")
            st.caption(f"📌 {bt_adv['sample_warning']}（單次最佳：`{bt_adv['best_trade_pct']:+.2f}%` ｜ 單次最差：`{bt_adv['worst_trade_pct']:+.2f}%`）")
        else:
            st.info(bt_adv.get("reason", "該標的歷史數據樣本不足以計算有效回測。"))

    with st.expander("🌊 【V11 艾略特波浪三大鐵律 × 費波那契與修正波測距 × 均線／量能／MACD 三維度】", expanded=False):
        if df_asset is not None and not df_asset.empty:
            _ew_df = pd.DataFrame({
                "date": [idx.strftime("%y/%m/%d") if hasattr(idx, "strftime") else str(idx)[:10] for idx in df_asset.index],
                "open": pd.to_numeric(df_asset["Open"], errors="coerce").values,
                "high": pd.to_numeric(df_asset["High"], errors="coerce").values,
                "low": pd.to_numeric(df_asset["Low"], errors="coerce").values,
                "close": pd.to_numeric(df_asset["Close"], errors="coerce").values,
                "volume": pd.to_numeric(df_asset["Volume"], errors="coerce").fillna(0.0).values,
                "ma5": df_asset["MA5"].values if "MA5" in df_asset.columns else np.nan,
                "ma20": df_asset["MA20"].values if "MA20" in df_asset.columns else np.nan,
                "ma60": df_asset["MA60"].values if "MA60" in df_asset.columns else np.nan,
                "dif": df_asset["DIF"].values if "DIF" in df_asset.columns else np.nan,
                "osc": df_asset["OSC"].values if "OSC" in df_asset.columns else np.nan,
            })
            render_elliott_wave_panel(history_df=_ew_df, key_prefix=f"std_ew_{stable_key_suffix}")
        else:
            st.info("★待核對：無足夠歷史日線可供波浪拆解。")

    with st.expander("📈 【近 60 日均線 (5/20/60MA) 互動動態走勢圖】", expanded=False):
        valid_cols = ['Close']
        for c in ['MA5', 'MA20', 'MA60']:
            if c in df_asset.columns and df_asset[c].notna().sum() > 5:
                valid_cols.append(c)
        from desk_ui import news_hub as _nh_chart
        _dark_chart = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
        _fig_ma = _nh_chart.plotly_ma_chart_fig(df_asset, valid_cols, dark=_dark_chart)
        if _fig_ma is not None:
            st.plotly_chart(_fig_ma, width="stretch", key=f"dyn_ma_{stable_key_suffix}")
        else:
            st.line_chart(df_asset[valid_cols].dropna().tail(60))

# ----------------- 全域頂層初始化與數據載入 (順序嚴格位於定義後) -----------------
import market_live as market98
_mis_local98 = market98.mis_sessions
from concurrent.futures import wait as _wait_daily

_fast_screen = st.session_state.get("main_mode", "mobile_chip_live") in (
    "mobile_chip_live", "live_watch", "daily_warroom_report")


def _prefetch_selected_stock():
    """R4：頁首資料還在抓時，先在背景抓目前選股的日線與即時報價。

    日線用與自選清單相同的工作鍵 ("history", 代號, 是否鎖定市場)，稍後自選清單送出同一工作時會直接共用，
    不會重複抓；報價寫入全程序報價快取，稍後的批次查詢直接取用。只讀公開行情。
    """
    if st.session_state.get("main_mode", "mobile_chip_live") != "mobile_chip_live":
        return
    try:
        import mobile_chip_hub as _hub
        rows = st.session_state.get("mc_watchlist") or []
        sel = st.session_state.get("mc_selected_code")
        row = next((r for r in rows if isinstance(r, dict) and r.get("code") == sel), None)
        if row is None:
            favs = (st.session_state.get("user_data") or {}).get("tw_favorites") or get_user_data().get("tw_favorites", [])
            first = _hub._build_initial_watchlist(favs, GLOBAL_STOCK_NAMES)
            row = first[0] if first else None
        if not row:
            return
        sym = row.get("yf_ticker") or _hub._to_yf_ticker(row["code"], GLOBAL_STOCK_NAMES)
        pin = bool(row.get("market_pinned"))
        market98.background_jobs().submit(("history", sym, pin), _hub._checked_history, sym, pin)
        market98.batch_pool().submit(fetch_twse_realtime_batch, [sym])
    except Exception as exc:  # 預取失敗不影響正常流程
        logging.debug("prefetch skipped: %s", exc)


_prefetch_selected_stock()
_manual_tick = bool(st.session_state.get("v11_manual_ref"))
if _fast_screen:
    # Non-blocking daily context. Keep the live feed on its own worker pool.
    _daily_jobs = {s: market98.background_jobs().submit(("bench", s), fetch_and_calc, s)
                   for s in ("^TWII", "TSM", "^SOX")}
    _first_market = market98.snapshot(st.session_state, refresh=_manual_tick)
    _wait_daily(_daily_jobs.values(), timeout=0.45)
    bench_dict = {s: market98._ready(job) for s, job in _daily_jobs.items()}
    global_forex = {}
else:
    bench_dict = preload_global_benchmarks()
    global_forex = dict(analyze_forex_data())
    _first_market = market98.snapshot(st.session_state)
df_market = bench_dict.get("^TWII")
df_futures_bench = bench_dict.get("WTX=F")
# 標示為「日線」的美股資料只用已收盤的交易日；美股盤中的未完成 K 棒不算
from stock_analysis_v117 import completed_us_frame, fill_us_close
df_tsm, df_sox, df_spx = (completed_us_frame(bench_dict.get(s)) for s in ("TSM", "^SOX", "^GSPC"))
# R12.7：Yahoo 當天日線是空值時，補同一來源的正規盤收盤價（只補收盤）
df_tsm, df_sox = (fill_us_close(d, getattr(bench_dict.get(s), "attrs", {}).get("us_close")) for d, s in ((df_tsm, "TSM"), (df_sox, "^SOX")))
if _first_market["fx"]:
    _f = _first_market["fx"]
    global_forex.update(twd_rate=_f["price"], source=market98.view_meta(_f),
                        has_real_twd=_f["usable"], twd_status=_f["status"],
                        twd_change=_f["price"]-_f["prev"] if _f["prev"] else None)

if "main_mode" not in st.session_state:
    st.session_state.main_mode = "mobile_chip_live"

if "selected_tw_ticker" not in st.session_state:
    st.session_state.selected_tw_ticker = "2330.TW"
if "tw_ticker_field" not in st.session_state:
    st.session_state.tw_ticker_field = "2330.TW"

if "selected_us_ticker" not in st.session_state:
    st.session_state.selected_us_ticker = "NVDA"
if "us_ticker_field" not in st.session_state:
    st.session_state.us_ticker_field = "NVDA"

if "selected_fut_contract" not in st.session_state:
    st.session_state.selected_fut_contract = "WTX"
if "tw_fut_field" not in st.session_state:
    st.session_state.tw_fut_field = "WTX"

if "auto_run_tw" not in st.session_state:
    st.session_state.auto_run_tw = False
if "auto_run_us" not in st.session_state:
    st.session_state.auto_run_us = False
if "auto_run_fut" not in st.session_state:
    st.session_state.auto_run_fut = False

if "analysis_cache_tw" not in st.session_state:
    st.session_state.analysis_cache_tw = None
if "analysis_cache_us" not in st.session_state:
    st.session_state.analysis_cache_us = None
if "analysis_cache_fut" not in st.session_state:
    st.session_state.analysis_cache_fut = None
if "etf_category_filter" not in st.session_state:
    st.session_state.etf_category_filter = "全部"

user_memory = get_user_data()

# ★ 雙系統手機專用字體縮放與護眼引擎 (已徹底修復圖示文字化異常，iOS / Android 完美相容)
curr_font_scale = user_memory.get("font_scale", "標準字體 (100%)")

# 核心防護：嚴禁任何樣式覆寫 Streamlit 摺疊選單圖示字型，確保箭頭永遠正確顯示為圖示
st.markdown("""
<style>
    /* 保障 Streamlit 摺疊圖示與所有系統圖示永遠正常顯示，杜絕 _arrow_right / _arrow_down 跑版 */
    [data-testid="stExpanderToggleIcon"],
    [data-testid="stExpanderToggleIcon"] span,
    [data-testid="stExpanderToggleIcon"] i,
    .material-symbols-rounded,
    .material-symbols-sharp,
    .material-symbols-outlined,
    [class*="material-symbols"] {
        font-family: "Material Symbols Rounded", "Material Icons", sans-serif !important;
        font-weight: normal !important;
        font-style: normal !important;
        line-height: 1 !important;
        letter-spacing: normal !important;
        text-transform: none !important;
        display: inline-block !important;
        white-space: nowrap !important;
        word-wrap: normal !important;
        direction: ltr !important;
        -webkit-font-feature-settings: 'liga' 1 !important;
        font-feature-settings: 'liga' 1 !important;
    }
</style>
""", unsafe_allow_html=True)

if "130%" in curr_font_scale:
    st.markdown("""
    <style>
        html, body {
            -webkit-text-size-adjust: 100% !important;
            text-size-adjust: 100% !important;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif !important;
        }
        p, li, [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li, .stCaption, small {
            font-size: 1.14rem !important;
            line-height: 1.64 !important;
        }
        h1 { font-size: 1.56rem !important; }
        h2 { font-size: 1.38rem !important; }
        h3 { font-size: 1.24rem !important; }
        div[data-testid="stMetricValue"], div[data-testid="stMetricValue"] * { font-size: 1.34rem !important; font-weight: 800 !important; }
        div[data-testid="stMetricLabel"], div[data-testid="stMetricLabel"] * { font-size: 0.98rem !important; font-weight: 700 !important; }
        div[data-testid="stMetricDelta"], div[data-testid="stMetricDelta"] * { font-size: 0.92rem !important; }
        div.stButton > button, div[data-testid="stFormSubmitButton"] > button {
            font-size: 1.06rem !important;
            min-height: 3.05rem !important;
        }
        .streamlit-expanderHeader, .streamlit-expanderHeader p {
            font-size: 1.08rem !important;
        }
        .yahoo-stat-box, .macro-alert-card, .daytrade-card, .inst-report-box {
            font-size: 1.04rem !important;
            line-height: 1.65 !important;
        }
        .m-stat-lbl { font-size: 0.94rem !important; }
        .m-stat-val { font-size: 1.32rem !important; }
        .m-stat-sub { font-size: 0.92rem !important; }
        /* 超大字體下於窄手機自動切為單欄卡片，徹底杜絕字太大被擠壓或截斷 */
        @media (max-width: 480px) {
            .m-card-grid { grid-template-columns: 1fr !important; }
            div[data-testid="stColumn"], div[data-testid="column"] {
                flex: 1 1 100% !important;
                min-width: 100% !important;
            }
            .yahoo-stat-row {
                flex-direction: column !important;
                align-items: flex-start !important;
            }
            .yahoo-stat-val {
                margin-left: 0 !important;
                text-align: left !important;
            }
        }
    </style>
    """, unsafe_allow_html=True)
elif "115%" in curr_font_scale:
    st.markdown("""
    <style>
        html, body {
            -webkit-text-size-adjust: 100% !important;
            text-size-adjust: 100% !important;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif !important;
        }
        p, li, [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li, .stCaption, small {
            font-size: 1.04rem !important;
            line-height: 1.56 !important;
        }
        h1 { font-size: 1.46rem !important; }
        h2 { font-size: 1.28rem !important; }
        h3 { font-size: 1.14rem !important; }
        div[data-testid="stMetricValue"], div[data-testid="stMetricValue"] * { font-size: 1.24rem !important; font-weight: 800 !important; }
        div[data-testid="stMetricLabel"], div[data-testid="stMetricLabel"] * { font-size: 0.92rem !important; font-weight: 700 !important; }
        div[data-testid="stMetricDelta"], div[data-testid="stMetricDelta"] * { font-size: 0.86rem !important; }
        div.stButton > button, div[data-testid="stFormSubmitButton"] > button {
            font-size: 0.98rem !important;
            min-height: 2.85rem !important;
        }
        .streamlit-expanderHeader, .streamlit-expanderHeader p {
            font-size: 1.02rem !important;
        }
        .yahoo-stat-box, .macro-alert-card, .daytrade-card, .inst-report-box {
            font-size: 0.96rem !important;
            line-height: 1.62 !important;
        }
        .m-stat-lbl { font-size: 0.86rem !important; }
        .m-stat-val { font-size: 1.22rem !important; }
        .m-stat-sub { font-size: 0.84rem !important; }
        @media (max-width: 420px) {
            div[data-testid="stColumn"], div[data-testid="column"] {
                min-width: 145px !important;
            }
        }
    </style>
    """, unsafe_allow_html=True)

# ★ V11.3 雙主題即時切換（預設極淨白科技終端；若於系統中心選用深空曜石則即時切換為深色模式）
curr_ui_theme = user_memory.get("ui_theme", "極淨白・科技終端 (亮白高質感・推薦)")
if "深空曜石" in curr_ui_theme:
    st.markdown("""
    <style>
        html, body, [data-testid="stAppViewContainer"], [data-testid="stApp"] {
            background-color: #0E1217 !important;
            color: #F0F3F6 !important;
        }
        [data-testid="stHeader"] {
            background-color: rgba(14, 18, 23, 0.90) !important;
        }
        h1, h2, h3, p, li, label, .stCaption { color: #F0F3F6; }
        .v113-topbar {
            background: #151B23 !important;
            border-color: #252F3D !important;
        }
        .v113-brand-title { color: #F0F3F6 !important; }
        .v113-ver-pill { color: #8CD6E4 !important; background: rgba(86, 180, 198, 0.14) !important; border-color: #252F3D !important; }
        .v113-live-tag { color: #9AA5B4 !important; }
        .v113-pulse-dot { background: #56B4C6 !important; }
        .v113-ticker-pill { background: #151B23 !important; border-color: #252F3D !important; color: #9AA5B4 !important; }
        div[data-testid="stExpander"] { background: #151B23 !important; border-color: #252F3D !important; }
        div[data-testid="stMetric"], .m-stat-card, .yahoo-stat-box {
            background: #151B23 !important;
            border-color: #252F3D !important;
            color: #F0F3F6 !important;
        }
        .m-stat-val { color: #F0F3F6 !important; }
        .m-stat-lbl, .yahoo-stat-label { color: #9AA5B4 !important; }
        .macro-alert-card { background: rgba(242, 107, 126, 0.12) !important; color: #F0F3F6 !important; }
        .inst-report-box { background: rgba(86, 180, 198, 0.10) !important; color: #F0F3F6 !important; }
        .daytrade-card { background: rgba(232, 168, 73, 0.12) !important; color: #F0F3F6 !important; }
        .tw-up { color: #F26B7E !important; }
        .tw-down { color: #36C999 !important; }
    </style>
    """, unsafe_allow_html=True)

# ★ 自動更新置頂戰情焦點（免手動釘選）
current_briefing = None
if st.session_state.main_mode == "events":
    current_briefing = get_auto_market_briefing(df_market, df_sox, global_forex, _first_market)

# ----------------- V11.3 零捲動極簡頂欄・脈動條・兩層單手導航與系統中心 -----------------
# USD ADR 與費半為日線背景，與台股盤中分開。
_us_pill = "費半 ★待核對"
if df_sox is not None and len(df_sox) >= 2:
    _s1 = safe_float(df_sox["Close"].iloc[-1])
    _s0 = safe_float(df_sox["Close"].iloc[-2])
    _sp = ((_s1 - _s0) / (_s0 + 1e-9)) * 100.0
    _sc = "tw-up" if _sp > 0 else ("tw-down" if _sp < 0 else "tw-flat")
    _us_pill = f"費半日線 {df_sox.index[-1]:%m/%d} <span class='{_sc}'>{_sp:+.2f}%</span>"

_tsm_pill = ""
if df_tsm is not None and len(df_tsm) >= 2:
    _t1 = safe_float(df_tsm["Close"].iloc[-1])
    _t0 = safe_float(df_tsm["Close"].iloc[-2])
    _tp = ((_t1 - _t0) / (_t0 + 1e-9)) * 100.0
    _tc = "tw-up" if _tp > 0 else ("tw-down" if _tp < 0 else "tw-flat")
    _tsm_pill = f"<span class='v113-ticker-item'>TSM 日線 {df_tsm.index[-1]:%m/%d} <span class='{_tc}'>{_tp:+.2f}%</span></span>"

from desk_ui import install as _install_desk
_install_desk()
from desk_ui import motion as _motion
st.markdown(_motion.motion_css("深空曜石" in curr_ui_theme) + _motion.surface_css("深空曜石" in curr_ui_theme),
            unsafe_allow_html=True)
# ★ R10 Muse 視覺：主題選 Muse 時疊加玻璃流光；提示列與導覽卡樣式各主題共用
from desk_ui import muse as _muse, mylist as _mylist, news as _news
_is_muse = _muse.is_muse(curr_ui_theme)
st.markdown((_muse.muse_css() if _is_muse else "") + _muse.common_css("深空曜石" in curr_ui_theme),
            unsafe_allow_html=True)
_store_cmd = st.session_state.pop("mqd_store_cmd", None) or {}
if st.session_state.get("mqd_guide_done") and not st.session_state.get("_mqd_guide_saved"):
    st.session_state["_mqd_guide_saved"] = True
    _store_cmd["guide_done"] = True          # 完成或跳過後的下一次重繪就存，不必再多點一次
if st.session_state.pop("_mqd_news_save", False):
    _store_cmd["seen_news"] = _news.NEWS_ID
_mqd_stored = _muse.store(**_store_cmd)
_mylist.restore_from_browser(_mqd_stored)
from desk_ui import team_page as _team_page
_team_page.restore(_mqd_stored)
# R12.5：最上層的美股即時時段（23 小時交易），全站每頁都有；純時間推算，不連網
@st.fragment(run_every=20)
def _us_session_bar():
    from desk_ui import us_market as _usm
    st.markdown(_usm.bar_html(datetime.now(TAIPEI_TZ), dark="深空曜石" in str(user_memory.get("ui_theme", ""))),
                unsafe_allow_html=True)


_us_session_bar()
_market_top = st.empty()
_market_strip = st.empty()


def _refresh_market(force=False, initial=None):
    data = initial or market98.snapshot(st.session_state, refresh=force)
    head, strip = market98.header_html(data, _tsm_pill, _us_pill, state=st.session_state)
    _market_top.markdown(head, unsafe_allow_html=True)
    _market_strip.markdown(strip, unsafe_allow_html=True)
    return data


# These screens refresh their header and content in the same fragment.
_owns_market = (st.session_state.main_mode in ("daily_warroom_report", "live_watch") or
                (st.session_state.main_mode == "mobile_chip_live" and
                 ((st.session_state.get("pf_open") and st.session_state.get("pf_table") is not None)
                  or (not st.session_state.get("pf_open") and not st.session_state.get("c45_open")
                      and st.session_state.get("reader_view", "個股") in ("個股", "分時五檔", "自選股")))))
if _owns_market:
    _refresh_market(initial=_first_market)
else:
    @st.fragment(run_every=10)
    def _header_quote():
        _refresh_market()
    _header_quote()

# R11.8：進站第一眼——大盤目標價與回檔機率（只放首頁；詳細數據在「大盤分時」）
def _index_levels():
    """加權指數的當日目標價與回檔（首頁大卡與各頁精簡列共用）。"""
    from desk_ui import daily_levels as _dl
    _job = market98.background_jobs().submit(("bench", "^TWII"), fetch_and_calc, "^TWII")
    _off = market98.background_jobs().submit("index_daily", market98.index_daily)
    _wait_daily([_job, _off], timeout=0.8)
    _df = market98._ready(_job)
    _df = df_market if _df is None else _df
    _idx = st.session_state.get("market98_index")
    _idx = market98.classify(_idx, datetime.now(TAIPEI_TZ)) if _idx else None
    try:
        _res = _dl.index_result(_df, _idx, datetime.now(TAIPEI_TZ), market98._ready(_off)) if _df is not None else None
        _res = _dl.with_probs(_res, _outlook.current())
    except Exception:
        _res = None
    return _dl, _res, _idx, _res is None and not (_job.done() and _off.done())


if st.session_state.main_mode == "mobile_chip_live":
    @st.fragment(run_every=15)
    def _home_index_hero():
        _dl, _res, _idx, _loading = _index_levels()
        st.markdown(_dl.hero_html(_res, _idx, dark="深空曜石" in str(user_memory.get("ui_theme", "")),
                                  loading=_loading), unsafe_allow_html=True)
    _home_index_hero()
else:
    @st.fragment(run_every=30)
    def _index_level_line():
        _dl, _res, _idx, _ = _index_levels()
        st.markdown(_dl.mini_html(_res, _idx, dark="深空曜石" in str(user_memory.get("ui_theme", ""))),
                    unsafe_allow_html=True)
    _index_level_line()


# === V11.5 置頂單手直達導航列（『⚡ 一鍵戰報』緊鄰『📡 即時』置頂，按下去立即產出全 67 檔戰報） ===
_NAV_GROUPS = {
    "📡 即時": [
        ("📱 行動籌碼室", "mobile_chip_live"),
        ("📺 大盤分時", "live_watch"),
        ("⏱️ 個股1分K", "minute_k"),
        ("📢 外電法說", "events"),
    ],
    "⚡ 一鍵戰報": [
        ("📋 全101檔LINE戰報", "daily_warroom_report"),
        ("⭐ 我的清單", "my_list"),
    ],
    "🔍 診斷": [
        ("🇹🇼 台股診斷", "tw_stock"),
        ("📊 籌碼財報", "chips"),
        ("🔬 十大指標×葛蘭碧", "stock_analysis_v117"),
        ("🇺🇸 美股診斷", "us_stock"),
        ("📊 ETF 專區", "etf"),
        ("⚡ 台灣期貨", "tw_futures"),
        ("📈 美股期貨", "us_futures"),
    ],
    "🧠 量化": [
        ("⚡ 101檔DCF", "quant_suite"),
        ("🔎 全市場選股", "twse_screener"),
        ("🏛️ 跨市研究台", "research_desk"),
        ("🧑‍🔬 AI選股團隊", "ai_team"),
        ("🧠 AI研究總部", "ai_agents"),
        ("💎 體質雷達", "market"),
        ("🧪 經典策略", "classic_strategies"),
        ("🤖 微台模擬", "paper_futures"),
        ("📏 均線盯盤", "ma_touch"),
    ],
    "🛡️ 風控": [
        ("🧭 交易員風控", "tradermonty_suite"),
        ("💱 外匯與VIX", "forex"),
        ("🤖 模擬盤監控", "sim_monitor"),
    ],
}

_MODE_TO_GROUP = {
    mode_key: grp_name
    for grp_name, items in _NAV_GROUPS.items()
    for _, mode_key in items
}
_cur_mode = st.session_state.main_mode
_synced_grp = _MODE_TO_GROUP.get(_cur_mode, "📡 即時")

if st.session_state.get("_v113_synced_mode") != _cur_mode:
    st.session_state["v113_nav_grp"] = _synced_grp
    st.session_state["_v113_synced_mode"] = _cur_mode
elif "v113_nav_grp" not in st.session_state or st.session_state["v113_nav_grp"] not in _NAV_GROUPS:
    st.session_state["v113_nav_grp"] = _synced_grp

_grp_opts = list(_NAV_GROUPS.keys())
if hasattr(st, "segmented_control"):
    _raw_grp = st.segmented_control(
        "主域分類",
        options=_grp_opts,
        format_func=lambda name:name.split(" ",1)[-1],
        key="v113_nav_grp",
        label_visibility="collapsed",
    )
    _picked_grp = _raw_grp if _raw_grp in _NAV_GROUPS else _synced_grp
else:
    _picked_grp = st.radio(
        "主域分類",
        options=_grp_opts,
        horizontal=True,
        key="v113_nav_grp",
        label_visibility="collapsed",
    )

# 點擊置頂『⚡ 一鍵戰報』即直達 101 檔戰報；R10 起同組多一頁「⭐ 我的清單」，已在組內時不再強制跳轉
if _picked_grp == "⚡ 一鍵戰報" and st.session_state.main_mode not in ("daily_warroom_report", "my_list"):
    st.session_state.main_mode = "daily_warroom_report"
    st.session_state["_v113_synced_mode"] = "daily_warroom_report"
    st.rerun()
else:
    _sub_items = _NAV_GROUPS.get(_picked_grp, _NAV_GROUPS["📡 即時"])
    _sub_labels = [lbl for lbl, _ in _sub_items]
    _label_to_mode = {lbl: mk for lbl, mk in _sub_items}
    _cur_sub_lbl = next((lbl for lbl, mk in _sub_items if mk == _cur_mode), None)

    if hasattr(st, "segmented_control"):
        _sub_key = f"v113_sub_{_picked_grp}"
        _sub_sync_key = f"_v113_sub_sync_{_picked_grp}"
        if st.session_state.get(_sub_sync_key) != _cur_mode:
            st.session_state[_sub_key] = _cur_sub_lbl
            st.session_state[_sub_sync_key] = _cur_mode
        elif _sub_key not in st.session_state:
            st.session_state[_sub_key] = _cur_sub_lbl

        _picked_sub = st.segmented_control(
            "子功能切換",
            options=_sub_labels,
            format_func=lambda name:name.split(" ",1)[-1],
            key=_sub_key,
            label_visibility="collapsed",
        )
        if _picked_sub in _label_to_mode and _label_to_mode[_picked_sub] != _cur_mode:
            st.session_state.main_mode = _label_to_mode[_picked_sub]
            st.rerun()
    else:
        for _i in range(0, len(_sub_items), 2):
            _pair = _sub_items[_i:_i + 2]
            _cols = st.columns(len(_pair))
            for _col, (_lbl, _mkey) in zip(_cols, _pair):
                with _col:
                    if st.button(
                        _lbl,
                        type="primary" if st.session_state.main_mode == _mkey else "secondary",
                        use_container_width=True,
                        key=f"m_nav_{_mkey}",
                    ):
                        st.session_state.main_mode = _mkey
                        st.rerun()

# ★ R10 導覽列：三路徑導覽、名詞白話、粒子特效（Muse 主題；檔位存在瀏覽器 mqd_fx，預設低）
_fx_level = st.session_state.get("mqd_fx_select") if st.session_state.get("_mqd_fx_user") else None
_fx_reported = _muse.particles(_fx_level, muse=_is_muse)
if _fx_reported is not None and not st.session_state.get("_mqd_fx_user"):
    st.session_state["mqd_fx_select"] = max(0, min(3, int(_fx_reported)))
    st.session_state["_mqd_fx_user"] = True
_tool_row = st.container(key="mqd_toolrow")
_tool_cols = _tool_row.columns([1, 1, 1.2] if _is_muse else [1, 1])
if _tool_cols[0].button("🧭 導覽・更新", key="mqd_tour_open", use_container_width=True):
    st.session_state["mqd_welcome"] = "menu"
with _tool_cols[1]:
    _muse.glossary_popover()
if _is_muse:
    st.session_state.setdefault("mqd_fx_select", 1)
    with _tool_cols[2].popover(f"✨ 粒子：{_muse.FX_LEVELS[int(st.session_state['mqd_fx_select'])]}",
                               use_container_width=True):
        st.radio("粒子特效", range(4), format_func=lambda i: _muse.FX_LEVELS[i], key="mqd_fx_select",
                 horizontal=True, on_change=lambda: st.session_state.update(_mqd_fx_user=True))
        st.caption("紅綠粒子只是背景氛圍，不代表行情；選擇存在這台瀏覽器，覺得干擾可關閉。")
# ★ V2.0 易讀易懂白話好讀模式：一鍵切換＋4 大任務直達＋每頁 3 秒閱讀提示＋10 秒白話圖解詞典
try:
    from desk_ui import clarity as _clarity
    _clarity.render_clarity_bar(
        st.session_state.main_mode,
        dark="深空曜石" in str(user_memory.get("ui_theme", "")),
    )
except Exception as _cl_exc:
    logging.debug("clarity bar skipped: %s", _cl_exc)
# R13.1：第一次來先選路徑；看過導覽的人只在有新功能時提醒一次
_news_kind = _news.should_open(_mqd_stored, already=bool(st.session_state.get("_mqd_welcomed")))
if _news_kind:
    st.session_state["_mqd_welcomed"] = True
    st.session_state["mqd_welcome"] = st.session_state.get("mqd_welcome") or _news_kind
_open_kind = st.session_state.get("mqd_welcome")          # 使用者關閉前保持開啟
if _open_kind:
    _news.open_dialog(_open_kind, _NAV_GROUPS)
_muse.render_tour()

# ★ R7 看盤 SOP：每頁一條 6 步驟進度列（新手多一行「這頁先看什麼」），以及可展開的捲動式導覽
from desk_ui import guide as _guide
_sop_dark = "深空曜石" in curr_ui_theme
st.session_state.setdefault("sop_novice", True)
st.markdown(_guide.stepper_html(st.session_state.main_mode, novice=st.session_state["sop_novice"], dark=_sop_dark),
            unsafe_allow_html=True)
if st.session_state.get("sop_novice", True):
    st.markdown(_muse.hint_html(st.session_state.main_mode), unsafe_allow_html=True)
with st.expander("看盤 SOP　新手從這裡開始：六個步驟由淺入深", expanded=False, key="sop_guide_panel",
                 on_change="rerun") as _sop_panel:
    if _sop_panel.open:
        st.toggle("顯示新手提示（老手可關閉，只保留進度列）", key="sop_novice")
        st.markdown(_guide.guide_html(_sop_dark), unsafe_allow_html=True)
        st.markdown(_guide.lessons_html(_sop_dark), unsafe_allow_html=True)
        # 逐列排三顆，手機折行時仍維持 1→6 的順序
        for _row in range(0, len(_guide.STEPS), 3):
            for _col, (_i, _s) in zip(st.columns(3), list(enumerate(_guide.STEPS))[_row:_row + 3]):
                with _col:
                    if st.button(f"{_i + 1}. {_s['go']}", key=f"sop_go_{_s['key']}", use_container_width=True):
                        st.session_state.main_mode = _s["mode"]
                        st.rerun()

_primary_workspace = st.container(key="desk_workspace")
# 單一美股與焦點外電抽屜（預設收合，釋放首屏空間且絕不巢狀 Expander）
with st.expander("全球市場　美股夜盤與次日預測", expanded=False, key="market_panel_111", on_change="rerun") as market_panel:
    if market_panel.open or not _fast_screen:
        if current_briefing is None:
            current_briefing = get_auto_market_briefing(df_market, df_sox, global_forex, _first_market)
        # V11.7：外電標題等外來文字一律先跳脫，再套用 **粗體**，避免外部 HTML 混入頁面
        _brief_html_body = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _html.escape(str(current_briefing['content']))).replace(chr(10), "<br>")
        _brief_title_safe = _html.escape(str(current_briefing['title']))
        _brief_author_safe = _html.escape(str(current_briefing.get('author', '')))
        _brief_time_safe = _html.escape(str(current_briefing.get('updated_at', '')))
        st.markdown(
            f"""
            <div class="macro-alert-card">
                <div style="margin-bottom:0.28rem;">
                    <b style="color:var(--qt-up); font-size:0.95rem;">{_brief_title_safe}</b>
                </div>
                <div style="font-size:0.86rem; opacity:0.95;">{_brief_html_body}</div>
                <div style="font-size:0.74rem; opacity:0.72; margin-top:0.35rem; text-align:right;">
                    {_brief_author_safe} ｜ {_brief_time_safe}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if render_compact_weekly_radar_strip is not None:
            render_compact_weekly_radar_strip()
        if market_panel.open:
            render_us_live_dashboard(use_expander=False)

# 單一系統中心抽屜（整併原本 5 個獨立折疊盒，首屏潔淨如原生 App）
with st.expander("系統設定　主題、備份與風控", expanded=False):
    sys_tab_cfg, sys_tab_risk, sys_tab_bak, sys_tab_log, sys_tab_ext = st.tabs([
        "🎨 主題與設定", "🛡️ 風控/LINE", "📦 備份還原", "📘 更新日誌", "🌐 外部站"
    ])

    with sys_tab_cfg:
        st.caption(f"📌 本機參數檔：`{SETTINGS_FILE}`（雲端建議搭配「備份還原」保存個人設定）")
        theme_opts = ["極淨白・科技終端 (亮白高質感・推薦)", "深空曜石 (機構深色)", "深空曜石・Muse 玻璃流光"]
        saved_theme = user_memory.get("ui_theme", "極淨白・科技終端 (亮白高質感・推薦)")
        def_theme_idx = theme_opts.index(saved_theme) if saved_theme in theme_opts else 0
        u_theme = st.selectbox("🎨 終端顯示主題", options=theme_opts, index=def_theme_idx, key="prof_ui_theme_choice")

        font_scale_opts = ["標準字體 (100%)", "舒適護眼大字 (115%・推薦)", "清晰長輩超大字 (130%)"]
        saved_font_scale = user_memory.get("font_scale", "標準字體 (100%)")
        def_font_idx = font_scale_opts.index(saved_font_scale) if saved_font_scale in font_scale_opts else 0
        u_font = st.selectbox("👀 雙平台手機字體縮放 (iOS / Android)", options=font_scale_opts, index=def_font_idx, key="prof_font_scale_choice")

        p_c1, p_c2 = st.columns(2)
        with p_c1:
            u_cap_tw = st.number_input("台股預設本金(NTD)", value=int(user_memory.get("capital_tw", 1000000)), step=100000, min_value=0, key="prof_cap_tw")
            u_cap_us = st.number_input("美股預設本金(USD)", value=int(user_memory.get("capital_us", 50000)), step=5000, min_value=0, key="prof_cap_us")
        with p_c2:
            u_cap_fut = st.number_input("期貨預設本金(NTD)", value=int(user_memory.get("capital_fut", 1000000)), step=100000, min_value=0, key="prof_cap_fut")
            u_risk = st.number_input("單筆風險(%)", min_value=0.5, max_value=5.0, value=min(max(safe_float(user_memory.get("risk_pct"), 1.0), 0.5), 5.0), step=0.1, key="prof_risk")

        u_disc = st.slider("券商手續費折讓（2.8 折輸入 0.28）", min_value=0.10, max_value=1.00, value=float(user_memory.get("daytrade_fee_discount", 0.28)), step=0.01, key="prof_disc")
        u_note = st.text_area("📝 個人看盤備忘錄", value=user_memory.get("personal_note", ""), height=68, key="prof_note")

        st.write("---")
        st.caption("🤖 **Gemini AI 操盤劇本設定（僅保存於當前 Session 記憶體）**：")
        ai_c1, ai_c2 = st.columns([1.4, 1.0])
        with ai_c1:
            u_gemini_key = st.text_input(
                "Gemini API Key (若已設於 Secrets 可留空)",
                value=st.session_state.get("session_gemini_api_key", ""),
                type="password",
                placeholder="AIzaSy...",
                key="prof_gemini_key_in"
            )
        with ai_c2:
            u_gemini_model = st.selectbox(
                "首選推演模型",
                options=["自動最佳模型 (推薦)", *gemini_client.DEFAULT_MODELS],
                index=0,
                key="gemini_model_choice",
            )

        if st.button("💾 儲存並套用主題／偏好設定", type="primary", use_container_width=True, key="btn_save_profile"):
            user_memory["ui_theme"] = u_theme
            user_memory["capital_tw"] = u_cap_tw
            user_memory["capital_fut"] = u_cap_fut
            user_memory["capital_us"] = u_cap_us
            user_memory["risk_pct"] = u_risk
            user_memory["daytrade_fee_discount"] = u_disc
            user_memory["font_scale"] = u_font
            user_memory["personal_note"] = u_note
            # 清空欄位並儲存＝移除本次連線的金鑰
            st.session_state["session_gemini_api_key"] = u_gemini_key.strip()
            save_user_data()
            st.success("已儲存並套用偏好設定！")
            st.rerun()

    with sys_tab_risk:
        st.caption("動態計算紅黃綠燈可動用額度，並產生無 HTML 標籤之純文字 LINE 記事本戰情。")
        c_tw1, c_tw2, c_tw3 = st.columns(3)
        idx_chg = c_tw1.number_input("大盤預估漲跌幅 (%)", value=0.0, step=0.1, key="sys_idx_chg")
        is_break = c_tw2.checkbox("是否跌破前低/支撐", value=False, key="sys_is_break")
        is_stand = c_tw3.checkbox("是否站穩 5MA", value=False, key="sys_is_stand")

        vol_ratio = 1.0
        if "df_market" in globals() and df_market is not None and not df_market.empty:
            last_vol = df_market['Volume'].iloc[-1]
            vol_ma5 = df_market['Vol_MA5'].iloc[-1] if 'Vol_MA5' in df_market.columns else df_market['Volume'].rolling(5).mean().iloc[-1]
            if vol_ma5 > 0:
                vol_ratio = last_vol / vol_ma5
        light_res = determine_market_light(idx_chg, is_break, is_stand, vol_ratio)
        st.info(f"**目前推演燈號**：{light_res['light']} ｜ **建議防禦現金**：{light_res['cash_target_range']} ｜ **動用上限**：{light_res['max_action_limit_pct']*100:.1f}%")

        c_f1, c_f2, c_f3 = st.columns(3)
        u_tot = c_f1.number_input("台股總資金 (NTD)", value=int(user_memory.get("capital_tw", 1000000)), step=100000, min_value=0, key="sys_u_tot")
        u_csh = c_f2.number_input("目前帳戶現金 (NTD)", value=300000, step=50000, min_value=0, key="sys_u_csh")
        u_t2 = c_f3.number_input("T+2 已買未交割款", value=0, step=10000, min_value=0, key="sys_u_t2")

        floor_pct = float(light_res['cash_target_range'].split("%")[0])/100.0 if "紅燈" not in light_res['light'] else 0.35
        fund_res = calc_available_fund(u_tot, u_csh, u_t2, light_res['max_action_limit_pct'], floor_pct)

        st.metric("✅ 今日淨可動用額度", f"{fund_res['available_ntd']:,} 元", f"佔比 {fund_res['available_pct']:.1f}%")

        if st.button("📝 產生 LINE 記事本純文字戰情", use_container_width=True, key="btn_gen_line_memo"):
            memo_str = generate_line_memo(light_res, fund_res, "依據目前美股連動與均線推演", ["2330 台積電", "2317 鴻海", "2454 聯發科"])
            st.code(memo_str, language="markdown")

    with sys_tab_bak:
        backup_str = json.dumps(user_memory, ensure_ascii=False)
        st.code(backup_str, language="json")
        restore_str = st.text_input("貼上備份碼一鍵還原", placeholder='{"tw_favorites": ...}', key="restore_json_in")
        if st.button("📥 確認還原設定", use_container_width=True, key="btn_restore_json"):
            try:
                restored = json.loads(restore_str)
                if isinstance(restored, dict):
                    st.session_state.user_data = validate_and_sanitize_settings(restored)
                    save_user_data()
                    st.success("設定資料已通過完整 Schema 驗證並成功還原！")
                    st.rerun()
                else:
                    st.error("備份碼非合法的 JSON 物件格式。")
            except Exception as e:
                logging.warning(f"還原備份碼解析失敗: {e}")
                st.error(f"備份碼格式錯誤：{str(e)}")

    with sys_tab_log:
        st.markdown(_news.log_markdown())
        st.markdown("""
        > ⚠️ **最高安全與免責宣告**：本系統**純粹提供量化分析與紀律檢核建議，非投資建議**；全面遵守**「不建議做空、不建議放空、不建議當沖、零融資融券槓桿」**原則，僅供現股零股（ROD 限價）波段研究參考，最終決策由使用者自行負責。

        ### V11.12.0　亮白看盤（初版）
        - 頁首直達外部風險站。行動籌碼室可直接切換個股、自選、分時、庫存、籌碼、財務和新聞。
        - 點選日 K 讀懂當天走勢，展開多空對照與法人明細。庫存可比較持股表現與法人動向。

        ### V11.11.0 更新
        - 新增可逐點解讀的日 K、走勢、波浪、量價指標與轉折導航。行情快照和歷史日線各自標示時間。
        - 導覽與圖表適應手機寬度。遇到超出可視區的選項，可依提示左右滑動。
        ### V11.10.1 更新
        - 行情動態比較提供加權、匯率與持股各自的時間和走勢。選「近 15 分」或「近 60 分」可放大觀察。
        - 校正季線統計、選股跳轉與法人缺日處理，配息來源缺漏時提示核對。

        ### V11.10.0 更新
        - **模組 46｜📅 ETF 配息行事曆**：於「📊 ETF 專區」與「💼 庫存動態」整合證交所 ETF e添富與除權息預告表，顯示除息日、每單位配息、發放日與「待公告」狀態。
        - **自選股季線（60MA）標籤與篩選**：於「📱 行動籌碼室」與「⚡ 一鍵戰報」零額外連線呈現 `站上季線`／`跌破季線` 標籤與家數統計。
        - **模組 47｜🔎 全市場上市條件選股器**：於 `🧠 量化 → 🔎 全市場選股` 串接證交所 `BWIBBU_d` 與 `T86`，支援殖利率／本益比／PBR／外資連買天數篩選、高殖利率異常警示、CSV 匯出與一鍵跳轉台股診斷。
        ### V11.9.9 更新
        - 無障礙補強：`market_live.py` 自選股漲跌分布區塊加上 `role="region"`，完整配合 `aria-label` 供螢幕閱讀器識別。
        - 相容性與整潔精修：`market_live.py` Plotly 圖表寬度自動相容新版 `width="stretch"` 與舊版 `use_container_width=True`；清除 `daily_warroom_report.py` 與 `app.py` 未使用匯入與變數。
        ### V11.9.8 更新
        - 頁首、一鍵戰報、庫存與大盤分時採用證交所同筆指數與昨收。美元兌台幣另標 Yahoo 報價時間。
        - 新增加權分時、持股與個股相對表現、自選股漲跌分布。盤中依頁面自動輪詢，斷線留存明確標示。
        ### V11.9.7 更新

        - 整合 Antigravity 修正：證交所連線先預熱並帶瀏覽器標頭；一鍵戰報可併入行動自選卡、庫存持股與手動追加代號；戰報日線改用未還原價，與即時價口徑一致。
        - 庫存動態：新增檢視焦點（影響排行、集中度含 HHI、未實現賺賠）、合成示範與清空按鈕；股數或成本填成勾選值、或成交時間超過 13:30 時不採用。
        - 比對時修正 Antigravity 版本的錯誤：成交熱絡股票批次抓不到、無日線個股讓戰報當掉、接受未來時間成交、把即時價標成昨日收盤。

        ### V11.9.6 更新

        - 修正盤中即時報價：證交所在成交熱絡時把最新成交放在 trade 欄位，原本誤判為參考價（實測 67 檔中 64 檔受影響），現在正確顯示成交價與成交時間。
        - 證交所連線失敗時標明原因（逾時、無資料、HTTP 錯誤），不再只顯示「日線收盤參考」。
        - 一鍵戰報：納入你的自選股，檔數依實際清單顯示；盤中以證交所成交價覆蓋日線並逐檔標示來源與時間，即時報價每 20 秒更新。

        ### V11.9.5 更新

        - 行動籌碼室新增「💼 庫存動態」：自行輸入持股後，第一屏顯示今日損益、漲跌檔數環圖、持股市值、未實現損益與比大盤，下方是摘要、影響排行和集中度。持股只留在這次瀏覽，不連券商、不寫帳本。
        - 自選卡長名稱截斷並可滑過看全名；K 線圖文字顏色跟隨主題；末根即時價多一道區間檢查。

        ### V11.9.4 更新

        - 個股報價的最高、最低價互相矛盾，或成交價落在當日區間外時，整筆不採用。含亂碼字元的名稱不寫入名稱表。
        - 盤中快照有誤時保留已確認的日 K，不再讓整頁分析消失。當日成交量只增不減。評等類別無法對應時標為待核對。
        - 行動籌碼室：五檔只有價格、沒有張數時標「量能待核對」。指定市場時名稱只查該市場。重複點選同一檔不再重抓整份自選。

        ### V11.9.3 更新

        - 行動籌碼室分列介面更新與來源時間。指定市場、跨日成交量、資料回退與圖表同步檢核。
        - 診斷與模組 44 統一 RSI、MACD、ATR 起算。分析師共識與價格模型分列，標示取得時間及模型限制。

        ### V11.9.2 更新
        個股卡片與診斷頁於畫面更新時，依台北時間重新判斷報價狀態，分開顯示參考價和歷史資料。修正均線扣抵價差與自選清單的市場尾碼，行情代號不符時暫停繪圖和試算。

        ### V11.9.1 更新
        籌碼研究會列出法人缺報日期，並在集保股數或占比不符時暫停繪圖、說明原因。換股遇到無效或禁查代號時，保留目前標的與自選清單。

        ### V11.9.0 更新
        行動籌碼室新增「籌碼研究」。可查看法人日報、融資融券、集保股權、均線扣抵，或匯入自有分點資料分析成交分布。研究結果不會觸發下單。

        ### V11.8.3 更新
        修正行動籌碼室點選自選籌碼卡時的錯誤（StreamlitWidgetAlreadyInstantiatedError）。資料時效改以證交所交易日計算，春節連假不再誤報過期。深色主題 K 線圖改為深色底，RSI 線改用兩種主題皆清楚的紫色。

        ### V11.8.2 更新
        個股分析會拒絕異常價量。過期、未來日期、隔離標的及缺失的已啟用 VIX 濾網會暫停進出場訊號。模擬監控檢查帳戶及心跳狀態。

        ### 📝 V11.6 歷史公告（2026/12/13 雙軌隔離・本機模擬自動交易唯讀監控面板）
        - **🆕 新增第 16 模式「🤖 模擬盤監控」（`sim_monitor_panel.py`｜模組 43｜位於 `🛡️ 風控` 分類下）**：
          1. 嚴格遵守雙軌隔離安全紅線，純唯讀檢視 `TWQuantAutoTrader` 本機模擬引擎匯出之 `state/live_status.json` 與 `daily_rounds_reconcile.csv`，絕不存放任何券商憑證。
          2. 支援本機自動偵測與雲端手機上傳檢視，一眼掌握累計扣費淨損益、進行中虛擬籃子倉位、最近 20 局勝率並提供一鍵下載對帳 CSV。

        ### 📝 V11.5 更新日誌（2026/12/13 置頂『⚡ 一鍵戰報』直達 × 全日 54 時段 5 分鐘預測 × 全 67 檔 LINE 自動切篇）
        - **🆕 頂部『📡 即時』旁新增置頂直達按鈕「⚡ 一鍵戰報」（`daily_warroom_report.py`｜模組 41 & 42）**：
          1. **模組 41｜⚡ 一鍵跨市連線與全日 54 時段（09:00–13:30）5 分鐘預測引擎**：按下即可免點次選單，平行即時連線最新華爾街終盤（費半、博通、美光、輝達、超微、谷哥、TSM ADR、那指期、VIX、美債、美元、日圓、油金、BTC）與台股基準，整合台灣時間 10:00 關鍵確認點、60 日波浪費波防線、四版本條件機率矩陣與全 54 時段每 5 分鐘漲跌機率表。
          2. **模組 42｜📋 2330 & ★8039 波浪三維度 ＋ 全 67 檔自選股 LINE 純文字自動切篇**：同步動態執行 2330 台積電與 ★8039 台虹之艾略特波浪三大鐵律、費波測距與三維度硬驗證，並平行掃描全 67 檔（含台積電擴廠 6 檔與禁區隔離攔截），自動切分為多篇純文字複製框（每篇嚴格 ≤ 5,000 字元、每篇附免責聲明），右上角 1 秒一鍵複製貼上 LINE 記事本。

        ### 📝 V11.4 更新日誌（2026/12/12 全球五維度週報雷達 × 資金流向 × 超級央行日曆）
        - **🆕 新增全球跨市場週報總經分析引擎（`macro_weekly_radar.py`｜模組 39 & 40）**：
          1. **模組 39｜📅 五維度跨市場週報分析（內嵌於「🏛️ 跨市研究台」第 0 頁）**：自動診斷標普 500 單日衝擊集中度（如週跌 `-3.2%` 中週四單日 `-2.91%` 之事件急殺結構）、偵測「升息（`4.00%–4.25%`）vs 長債殖利率（`4.88%`）與油價（`-6%`）背離」、追蹤資金避險流向（美元指數連漲 7 週、美債反彈、日圓 `161.4`、黃金與 BTC 流動性回吐）。
          2. **模組 40｜🎯 全球雙防線監控 ＆ 超級央行週日曆（同步顯示於首頁戰情抽屜）**：即時對照 12/11 全球 9 大資產收盤基準表、監控「標普 `7,000 / 7,037`」與「BTC `46,000 / 46,400`」守位狀態，並追蹤下週三大高波動時點（`12/16` 美零售、`12/17` 台英歐央行、`12/18` 日本央行 BOJ `1.25%→估1.5%`），自動轉譯台股防禦燈號與操作紀律。

        ### 📝 V11.3 更新日誌（2026/12/12 極淨白科技終端 UI/UX × 首屏零捲動雙層導航）
        - **🎨 極淨白高質感科技終端視覺升級（預設亮白科技・支援一鍵切換深空曜石深色）**：
          1. 全站預設升級為 `#F4F7FB` 霜白鈦金屬底色 ＋ 純白浮雕玻璃卡片 ＋ 電光冰藍（`#0284C7`）科技線條 ＋ 高辨識台股紅漲綠跌，無論室內或戶外強光下皆清晰銳利；於「⚙️ 系統中心 → 🎨 主題與設定」可隨時一鍵切換深色模式。
          2. 行動籌碼室全面升級亮白科技動態 Plotly 圖表，並導入 **Live 脈衝呼吸燈**、**雷射防線光點進度條**、**費波那契 `0.382～0.618` 黃金色帶**，以及**盤口五檔漸層能量條與委買賣失衡高亮**。
        - **📱 首屏零捲動架構 × 兩層單手拇指導航（iPhone iOS / Android 雙平台優化）**：
          1. 將首頁原本並列佔位的 5 個頂部折疊盒收斂進單一 **「⚙️ 系統中心」**，美股監控與焦點外電收斂至 **單行跨市脈動條＋可展開抽屜**，開啟瞬間 0 秒捲動直達主功能。
          2. 14 大功能升級為 **4 大域短標籤（📡 即時 / 🔍 診斷 / 🧠 量化 / 🛡️ 風控）＋ 橫向平滑滑動子功能膠囊列**，全面移除重複按鈕並消除 Session State 狀態衝突警告，在 `100% / 115% / 130%` 三段字體與 `375px～430px` 雙平台螢幕皆零截字。

        ### 📝 V11.2 更新日誌（2026/12/12 雙平台零截斷修正）
        - 解除手機端多欄強制不換行擠壓與省略號截斷，重構美股與次日機率預測為響應式卡片網格，修正戰情廣播粗體渲染與大盤統計斷詞。

        ### 📝 V11.1 更新日誌（2026/12/12 67 檔即時平行 DCF 估值）
        - `quant_enhancer.py` 內建完整 **67 檔核心觀察清單**（含 `★8039 台虹` 與台積電擴廠 6 檔），免外掛 `dcf_58_cache.json` 自動執行平行即時 DCF 折現估值；修補 AI 預設模型名稱與多執行緒上下文安全。

        ### 📝 V11 更新日誌（2026/12/12 單檔扁平架構 × 艾略特波浪三維度）
        - 單檔扁平化 `mobile_chip_hub.py` 根除雲端部署缺檔錯誤，整合 **艾略特波浪三大鐵律 × 費波那契與修正波測距 × 均線／量能／MACD 三維度共振**。

        ### 🌟 系統定位與 V11.12.0 核心架構（19 大主導覽介面・模組編號至 47）
        - **📡 即時域**：`📱 行動籌碼室`（預設首頁・含季線標籤與持股 ETF 配息行事曆）、`📺 大盤分時`、`⏱️ 個股1分K`、`📢 外電法說`
        - **⚡ 置頂直達**：`⚡ 一鍵戰報`（緊鄰即時置頂，1 鍵產出華爾街終盤＋54 時段 5 分鐘表＋2330/★8039 波浪三維度＋全自選股季線統計＋LINE 自動切篇）
        - **🔍 診斷域**：`🔬 十大指標×葛蘭碧`、`🇹🇼 台股診斷`、`🇺🇸 美股診斷`、`📊 ETF 專區`（含模組 46 配息行事曆）、`⚡ 台灣期貨`、`📈 美股期貨`
        - **🧠 量化域**：`⚡ 67檔DCF`（V11.1 強化）、`🔎 全市場選股`（V11.10 模組 47｜TWSE `BWIBBU_d`＋`T86`）、`🏛️ 跨市研究台`（V11.4 升級 10 頁含全球週報雷達）、`🧠 AI研究總部`、`💎 體質雷達`
        - **🛡️ 風控域**：`🧭 交易員風控`（V10.27）、`💱 外匯與VIX`、`🤖 模擬盤監控`（V11.6 模組 43｜雙軌唯讀）
        - **🔥 全天候保活**：GitHub Actions 雲端喚醒 ＋ `@st.fragment` 無感心跳。
        """)

    with sys_tab_ext:
        st.link_button(
            "🌐 開啟外部量化風險中心 (Vercel)",
            url="https://stocks-two-omega.vercel.app/?openExternalBrowser=1",
            type="primary",
            use_container_width=True,
        )
        st.caption(
            "💡 LINE 內建瀏覽器若無法開啟外部連結，請點右上角或右下角「⋮」→「以預設瀏覽器開啟」，"
            "或直接複製網址：`https://stocks-two-omega.vercel.app/`"
        )
        st.caption("「診斷 → 十大指標×葛蘭碧」已改用與外部站相同的評分公式；外部站的估值與法人資料有時落後一個交易日，本站以證交所最新公告為準。")

with _primary_workspace:
    auto_refresh = False
    if st.session_state.main_mode == "live_watch":
        auto_refresh = st.checkbox("⏱️ 大盤分時 30 秒自動刷新", value=False, key="global_auto_refresh")

    if st.session_state.main_mode != "mobile_chip_live":
        st.caption("僅供研究，非投資建議。請核對來源、時間與風險。")

    # ================= 模式 0：📺 大盤即時分時看盤室 =================
    if st.session_state.main_mode == "live_watch":
        dash = fetch_twse_market_dashboard()

        st.subheader("📺 台股加權指數・即時分時走勢與大盤統計看盤室")
        st.caption("指數與昨收取自同一筆證交所資料，每 10 秒檢查更新。下方委買賣統計另行更新。")

        if st.button("🔄 立即刷新即時走勢與大盤統計", use_container_width=True, key="btn_refresh_live_watch"):
            fetch_twse_market_dashboard.clear()
            _refresh_market(force=True)
            fetch_intraday_series.clear()
            fetch_live_macro_rss.clear()
            st.rerun()

        @st.fragment(run_every=10)
        def _live_chart():
            market98.market_chart(_refresh_market(), dark="深空曜石" in str(user_memory.get("ui_theme","")))
        _live_chart()

        # R11.6：大盤目標價與回檔（日 K＋證交所當日開高低，每 30 秒更新）
        @st.fragment(run_every=30)
        def _market_levels():
            from desk_ui import daily_levels as _dl
            _job = market98.background_jobs().submit(("bench", "^TWII"), fetch_and_calc, "^TWII")
            _off = market98.background_jobs().submit("index_daily", market98.index_daily)
            _wait_daily([_job, _off], timeout=1.5)
            _df = market98._ready(_job)
            _df = df_market if _df is None else _df
            st.markdown("#### 📏 大盤目標價與回檔數據")
            if _df is None and not _job.done():
                st.caption("加權日線載入中…")
                return
            try:
                _res = _dl.index_result(_df, market98.snapshot(st.session_state)["index"], datetime.now(TAIPEI_TZ),
                                        market98._ready(_off))
                _res = _dl.with_probs(_res, _outlook.current())
            except Exception:
                _res = None
            st.markdown(_dl.html(_res, dark="深空曜石" in curr_ui_theme), unsafe_allow_html=True)
        _market_levels()

        # ★ R8 盤勢脈動：每一格回答一個看盤問題，每 15 秒（與大盤統計快取同步）更新，數字變動時滾動閃色
        @st.fragment(run_every=15)
        def _market_pulse():
            from desk_ui import pulse as _pulse
            _now = datetime.now(TAIPEI_TZ)
            st.markdown(
                '<div style="font-size:1.15rem;font-weight:800;margin:14px 0 2px">盤勢脈動　'
                '<span style="font-size:.82rem;font-weight:500;opacity:.75">一眼看懂現在的盤面</span></div>',
                unsafe_allow_html=True)
            st.markdown(_pulse.pulse_html(st.session_state, fetch_twse_market_dashboard(),
                                          minutes_since_open=_now.hour * 60 + _now.minute - 540,
                                          dark="深空曜石" in curr_ui_theme,
                                          header_index=st.session_state.get("market98_index")),
                        unsafe_allow_html=True)
        _market_pulse()

        st.markdown("#### 完整統計數字")
        st.caption(f"📡 證交所數據同步狀態：**{dash.get('market_phase', '即時同步')}** ｜ 資料時間：`{dash['data_time']}`")

        tw_cls = "tw-up" if dash["twii_chg"] > 0 else ("tw-down" if dash["twii_chg"] < 0 else "tw-flat")
        tw_sign = "+" if dash["twii_chg"] > 0 else ""

        ex_cls = "tw-up" if dash["ex_fin_chg"] > 0 else ("tw-down" if dash["ex_fin_chg"] < 0 else "tw-flat")
        ex_sign = "+" if dash["ex_fin_chg"] > 0 else ""
        ex_fin_str = (
            f"<span class='{ex_cls}'>{dash['ex_fin_price']:,.2f} ({ex_sign}{dash['ex_fin_chg']:,.2f} / {ex_sign}{dash['ex_fin_pct']:.2f}%)</span>"
            if dash["ex_fin_price"] > 0 else "<span>收盤結算中</span>"
        )

        otc_cls = "tw-up" if dash["otc_chg"] > 0 else ("tw-down" if dash["otc_chg"] < 0 else "tw-flat")
        otc_sign = "+" if dash["otc_chg"] > 0 else ""
        otc_str = (
            f"<span class='{otc_cls}'>{dash['otc_price']:,.2f} ({otc_sign}{dash['otc_chg']:,.2f} / {otc_sign}{dash['otc_pct']:.2f}%)</span>"
            if dash["otc_price"] > 0 else "<span>收盤結算中</span>"
        )

        intra_b = dash.get("intraday_turnover_billion") or 0.0
        if dash["turnover_billion"] > 0:
            if "已關盤" in str(dash.get("market_phase", "")) and intra_b > 0 and abs(dash["turnover_billion"] - intra_b) > 1.0:
                turn_str = f"<b>{dash['turnover_billion']:,.2f} 億</b> <span style='font-size:0.86em;color:#64748b;'>(含盤後/零股｜一般盤 {intra_b:,.2f} 億)</span>"
            elif "結算中" in str(dash.get("market_phase", "")):
                turn_str = f"<b>{dash['turnover_billion']:,.2f} 億</b> <span style='font-size:0.86em;color:#b45309;'>(盤後結算中)</span>"
            else:
                turn_str = f"<b>{dash['turnover_billion']:,.2f} 億</b>"
        else:
            turn_str = "<b>證交所結算中</b>"

        bid_ord_str = f"<b>{dash['bid_orders']:,} 筆</b>" if dash["bid_orders"] else "結算同步中"
        ask_ord_str = f"<b>{dash['ask_orders']:,} 筆</b>" if dash["ask_orders"] else "結算同步中"
        trd_ord_str = f"<b>{dash['trade_orders']:,} 筆</b>" if dash["trade_orders"] else "結算同步中"

        bid_lot_str = (
            f"<b>{dash['bid_lots']:,} 張</b> <span class='tw-up'>({dash['avg_bid_lots']} 張/筆)</span>"
            if dash["bid_lots"] else "結算同步中"
        )
        ask_lot_str = (
            f"<b>{dash['ask_lots']:,} 張</b> <span class='tw-down'>({dash['avg_ask_lots']} 張/筆)</span>"
            if dash["ask_lots"] else "結算同步中"
        )
        trd_lot_str = f"<b>{dash['trade_lots']:,} 張</b>" if dash["trade_lots"] else "結算同步中"

        up_str = (
            f"<span class='tw-up'><b>{dash['up_count']:,} 家</b> (漲停 {dash['limit_up']} 家)</span>"
            if dash["up_count"] is not None else "證交所結算同步中"
        )
        dn_str = (
            f"<span class='tw-down'><b>{dash['down_count']:,} 家</b> (跌停 {dash['limit_down']} 家)</span>"
            if dash["down_count"] is not None else "證交所結算同步中"
        )
        fl_str = f"<b>{dash['flat_count']:,} 家</b>" if dash["flat_count"] is not None else "證交所結算同步中"

        st.markdown(f"""
    <div class="yahoo-stat-box">
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">加權 (未含金融)</span>
            <span class="yahoo-stat-val">{ex_fin_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">櫃買指數 (OTC)</span>
            <span class="yahoo-stat-val">{otc_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">大盤成交金額</span>
            <span class="yahoo-stat-val">{turn_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">委買 / 委賣筆數</span>
            <span class="yahoo-stat-val">{bid_ord_str} / {ask_ord_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">大盤成交筆數</span>
            <span class="yahoo-stat-val">{trd_ord_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">委買張數 (均買)</span>
            <span class="yahoo-stat-val">{bid_lot_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">委賣張數 (均賣)</span>
            <span class="yahoo-stat-val">{ask_lot_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">大盤成交張數</span>
            <span class="yahoo-stat-val">{trd_lot_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">上漲 (含漲停)</span>
            <span class="yahoo-stat-val">{up_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">下跌 (含跌停)</span>
            <span class="yahoo-stat-val">{dn_str}</span>
        </div>
        <div class="yahoo-stat-row">
            <span class="yahoo-stat-label">平盤家數</span>
            <span class="yahoo-stat-val">{fl_str}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

        st.write("---")
        with st.expander("📰 【全頻道即時外電情報站】(支援彭博／LINE TODAY／路透／台美股)", expanded=True):
            st.caption("即時匯流彭博社 (Bloomberg)、LINE TODAY 財經、路透社 (Reuters) 與國內權威財經外電")
            render_news_hub_widget(show_pin_btn=False, key_prefix="live_m0")

    # ================= 模式 1：🔍 台股診斷 =================
    elif st.session_state.main_mode == "tw_stock":
        st.subheader("🔍 台股全維度深度體檢")

        def set_and_jump_tw_ticker(target_code: str):
            clean_code = resolve_tw_ticker(target_code)
            st.session_state.tw_ticker_field = clean_code
            st.session_state.selected_tw_ticker = clean_code
            st.session_state.analysis_cache_tw = None
            st.session_state.auto_run_tw = True

        tw_favs = user_memory.get("tw_favorites", ["2330.TW", "2454.TW", "2317.TW", "0050.TW"])
        st.caption("⭐ **常用股票清單**（點選一秒自動診斷）：")

        fav_cols = st.columns(2)
        for idx, fav_code in enumerate(tw_favs[:6]):
            col_target = fav_cols[idx % 2]
            display_label = get_stock_display_label(fav_code, is_fav=True)
            if col_target.button(display_label, use_container_width=True, key=f"tw_fav_{fav_code}"):
                set_and_jump_tw_ticker(fav_code)
                st.rerun()

        tw_recents = [r for r in user_memory.get("tw_recent", []) if r not in tw_favs][:4]
        if tw_recents:
            rh_c1, rh_c2 = st.columns([3.2, 0.8])
            with rh_c1:
                st.caption("🕒 **最近查詢紀錄**：")
            with rh_c2:
                if st.button("🗑️ 清除", key="btn_clear_tw_rec", use_container_width=True, help="點此清空最近查詢歷史"):
                    clear_recent_history("tw")
                    st.rerun()

            rec_cols = st.columns(2)
            for r_idx, r_code in enumerate(tw_recents):
                col_rec_target = rec_cols[r_idx % 2]
                rec_display = get_stock_display_label(r_code, is_fav=False)
                if col_rec_target.button(rec_display, use_container_width=True, key=f"tw_rec_{r_code}"):
                    set_and_jump_tw_ticker(r_code)
                    st.rerun()

        st.caption("💡 **台股輸入格式指引**：上市請輸入 `代碼.TW`（如 `2330.TW`，亦支援純數字如 `2330` 自動轉上市）｜ 上櫃請輸入 `代碼.TWO`（如 `6488.TWO`）")

        with st.form("tw_search_form", clear_on_submit=False):
            col_input, col_btn = st.columns([2.4, 1.6])
            with col_input:
                raw_tw_input = st.text_input(
                    "輸入台股代碼",
                    label_visibility="collapsed",
                    placeholder="例：2330.TW 或 6488.TWO",
                    key="tw_ticker_field"
                )
            with col_btn:
                exec_clicked = st.form_submit_button("🚀 診斷台股", type="primary", use_container_width=True)

        with st.expander("⚙️ 管理台股常用清單", expanded=False):
            col_m1, col_m2 = st.columns([2.4, 1.6])
            new_fav_in = col_m1.text_input("新增常用代碼", placeholder="例：2603.TW", key="new_tw_fav_in")
            if col_m2.button("➕ 新增至常用", use_container_width=True, key="btn_add_tw_fav"):
                clean_new_fav = resolve_tw_ticker(new_fav_in)
                if clean_new_fav and clean_new_fav not in user_memory["tw_favorites"]:
                    user_memory["tw_favorites"].append(clean_new_fav)
                    save_user_data()
                    st.success(f"已加入 {clean_new_fav}！")
                    st.rerun()

            st.caption("點擊下方按鈕可從常用清單中移出：")
            del_cols = st.columns(2)
            for d_idx, d_code in enumerate(user_memory["tw_favorites"]):
                del_label = f"❌ {get_stock_display_label(d_code, is_fav=False)}"
                if del_cols[d_idx % 2].button(del_label, key=f"del_tw_fav_{d_code}", use_container_width=True):
                    user_memory["tw_favorites"].remove(d_code)
                    save_user_data()
                    st.rerun()

        cleaned_tw_ticker = resolve_tw_ticker(raw_tw_input)

        gate_text = tw_diagnosis_gate(cleaned_tw_ticker)
        if gate_text:
            st.session_state.auto_run_tw = False
            st.session_state.analysis_cache_tw = None
            st.warning(gate_text)
        elif exec_clicked or st.session_state.auto_run_tw:
            st.session_state.auto_run_tw = False
            st.session_state.selected_tw_ticker = cleaned_tw_ticker
            with st.spinner("連線 TWSE 撮合主機與四大權威機構資料庫計算中…"):
                df_stk = fetch_and_calc(cleaned_tw_ticker)
                if df_stk is not None:
                    r = analyze_full_stock(
                        cleaned_tw_ticker,
                        df_stk,
                        df_market,
                        df_futures_bench,
                        df_tsm,
                        df_sox,
                        global_forex,
                        asset_type="tw",
                        include_inst_suite=True
                    )
                    st.session_state.analysis_cache_tw = (r, df_stk, cleaned_tw_ticker)
                    add_recent_history("tw", cleaned_tw_ticker)
                else:
                    st.session_state.analysis_cache_tw = None
                    st.error("無法取得該標的行情數據。請檢查是否為上櫃股票並補上 `.TWO`（例如 `6488.TWO`）。")

        if st.session_state.analysis_cache_tw is not None:
            r, df_stk, cur_t = st.session_state.analysis_cache_tw
            stale_text = tw_diagnosis_gate(cur_t, df_stk) or missing_close_text(cur_t, df_stk)
            if stale_text:
                st.warning(stale_text)
            else:
                from desk_ui import policy as _policy
                if _policy.leverage_text(cur_t):
                    st.info(_policy.leverage_text(cur_t))
                if df_stk.attrs.get("official_close"):
                    st.caption(f"{df_stk.attrs['official_close'][5:].replace('-', '/')} 收盤取自{'櫃買中心' if cur_t.upper().endswith('.TWO') else '證交所'}日報（Yahoo 尚未提供）。")
                render_analysis_view(r, df_stk, mode_type="tw", ticker_raw=cur_t)

    # ================= 模式 2：🇺🇸 美股診斷 =================
    elif st.session_state.main_mode == "us_stock":
        st.subheader("🇺🇸 美股全維度深度體檢")

        def set_and_jump_us_ticker(target_code: str):
            clean_code = target_code.strip().upper()
            st.session_state.us_ticker_field = clean_code
            st.session_state.selected_us_ticker = clean_code
            st.session_state.analysis_cache_us = None
            st.session_state.auto_run_us = True

        us_favs = user_memory.get("us_favorites", ["NVDA", "AAPL", "MSFT", "TSLA"])
        st.caption("⭐ **常用美股清單**（點選一秒自動診斷）：")

        fav_u_cols = st.columns(2)
        for idx, fav_u_code in enumerate(us_favs[:6]):
            col_u_target = fav_u_cols[idx % 2]
            display_u_label = get_stock_display_label(fav_u_code, is_fav=True)
            if col_u_target.button(display_u_label, use_container_width=True, key=f"us_fav_{fav_u_code}"):
                set_and_jump_us_ticker(fav_u_code)
                st.rerun()

        us_recents = [r for r in user_memory.get("us_recent", []) if r not in us_favs][:4]
        if us_recents:
            urh_c1, urh_c2 = st.columns([3.2, 0.8])
            with urh_c1:
                st.caption("🕒 **最近查詢紀錄**：")
            with urh_c2:
                if st.button("🗑️ 清除", key="btn_clear_us_rec", use_container_width=True, help="點此清空美股最近查詢歷史"):
                    clear_recent_history("us")
                    st.rerun()

            rec_u_cols = st.columns(2)
            for ru_idx, ru_code in enumerate(us_recents):
                col_rec_u = rec_u_cols[ru_idx % 2]
                rec_u_label = get_stock_display_label(ru_code, is_fav=False)
                if col_rec_u.button(rec_u_label, use_container_width=True, key=f"us_rec_{ru_code}"):
                    set_and_jump_us_ticker(ru_code)
                    st.rerun()

        st.caption("💡 **美股輸入格式指引**：請輸入美股英文代號（如 `NVDA`、`AAPL`、`TSLA`、`MSFT`、`TSM`），大小寫皆可自動識別轉換。")

        with st.form("us_search_form", clear_on_submit=False):
            col_u_in, col_u_btn = st.columns([2.4, 1.6])
            with col_u_in:
                raw_us_input = st.text_input(
                    "輸入美股代碼",
                    value=st.session_state.us_ticker_field,
                    label_visibility="collapsed",
                    placeholder="例：NVDA、AAPL、TSM",
                    key="us_ticker_field"
                )
            with col_u_btn:
                exec_us_btn = st.form_submit_button("🚀 診斷美股", type="primary", use_container_width=True)

        cleaned_us_ticker = raw_us_input.strip().upper()

        with st.expander("⚙️ 管理美股常用清單", expanded=False):
            col_mu1, col_mu2 = st.columns([2.4, 1.6])
            new_u_fav_in = col_mu1.text_input("新增美股代碼", placeholder="例：AMD", key="new_us_fav_in")
            if col_mu2.button("➕ 新增至常用", use_container_width=True, key="btn_add_us_fav"):
                clean_u_new = new_u_fav_in.strip().upper()
                if clean_u_new and clean_u_new not in user_memory["us_favorites"]:
                    user_memory["us_favorites"].append(clean_u_new)
                    save_user_data()
                    st.success(f"已加入 {clean_u_new}！")
                    st.rerun()

            del_u_cols = st.columns(2)
            for du_idx, du_code in enumerate(user_memory["us_favorites"]):
                del_u_label = f"❌ {get_stock_display_label(du_code, is_fav=False)}"
                if del_u_cols[du_idx % 2].button(del_u_label, key=f"del_us_fav_{du_code}", use_container_width=True):
                    user_memory["us_favorites"].remove(du_code)
                    save_user_data()
                    st.rerun()

        if exec_us_btn or st.session_state.auto_run_us:
            st.session_state.auto_run_us = False
            st.session_state.selected_us_ticker = cleaned_us_ticker
            with st.spinner("連線美股即時行情與華爾街四大研究資料庫中…"):
                df_stk_us = fetch_and_calc(cleaned_us_ticker)
                if df_stk_us is not None:
                    r_us = analyze_full_stock(
                        cleaned_us_ticker,
                        df_stk_us,
                        df_spx,
                        None,
                        None,
                        df_sox,
                        global_forex,
                        asset_type="us",
                        include_inst_suite=True
                    )
                    st.session_state.analysis_cache_us = (r_us, df_stk_us, cleaned_us_ticker)
                    add_recent_history("us", cleaned_us_ticker)
                else:
                    st.session_state.analysis_cache_us = None
                    st.error("無法取得該美股行情，請確認英文代碼（如 NVDA, AAPL, TSM, AMD）。")

        if st.session_state.analysis_cache_us is not None:
            r_us, df_stk_us, cur_ut = st.session_state.analysis_cache_us
            render_analysis_view(r_us, df_stk_us, mode_type="us", ticker_raw=cur_ut)

    # ================= 模式 3：⚡ 台灣期貨 =================
    elif st.session_state.main_mode == "tw_futures":
        st.subheader("⚡ 台灣期貨全維度專區 (優質契約・均線規則・基差診斷)")
        st.caption("內建熱門台期契約池・自選查詢・多空目標壓力與保證金風控")

        def set_and_jump_fut_contract(contract_key: str):
            c_code = contract_key.strip().upper()
            st.session_state.tw_fut_field = c_code
            st.session_state.selected_fut_contract = c_code
            st.session_state.analysis_cache_fut = None
            st.session_state.auto_run_fut = True

        fq1, fq2 = st.columns(2)
        with fq1:
            if st.button("台指期 (大台)", use_container_width=True, key="fq_wtx"):
                set_and_jump_fut_contract("WTX")
                st.rerun()
            if st.button("微型台指 (微台)", use_container_width=True, key="fq_wmt"):
                set_and_jump_fut_contract("WMT")
                st.rerun()
        with fq2:
            if st.button("小型台指 (小台)", use_container_width=True, key="fq_mtx"):
                set_and_jump_fut_contract("MTX")
                st.rerun()
            if st.button("電子期貨 (TE)", use_container_width=True, key="fq_te"):
                set_and_jump_fut_contract("TE")
                st.rerun()

        st.caption("💡 **期貨輸入格式指引**：可點選上方按鈕或輸入契約簡稱（`WTX` 大台、`MTX` 小台、`WMT` 微台、`TE` 電子期、`TF` 金融期）。")

        with st.form("fut_search_form", clear_on_submit=False):
            col_f_in, col_f_btn = st.columns([2.4, 1.6])
            with col_f_in:
                raw_fut_input = st.text_input(
                    "輸入契約代碼",
                    value=st.session_state.tw_fut_field,
                    label_visibility="collapsed",
                    placeholder="例：WTX、MTX、WMT",
                    key="tw_fut_field"
                )
            with col_f_btn:
                exec_fut_btn = st.form_submit_button("🚀 診斷期貨", type="primary", use_container_width=True)

        if df_market is not None and df_futures_bench is not None:
            twii_close = df_market.iloc[-1]['Close']
            bench_fut_close = df_futures_bench.iloc[-1]['Close']
            date_twii = df_market.index[-1].date()
            date_fut = df_futures_bench.index[-1].date()

            if date_twii == date_fut:
                basis_val = bench_fut_close - twii_close
                b_c1, b_c2, b_c3 = st.columns(3)
                b_c1.metric("加權現貨點位", f"{twii_close:.1f}")
                b_c2.metric("台指期貨點位", f"{bench_fut_close:.1f}")
                basis_tag = "🔥 實質正價差" if basis_val > 25 else ("⚠️ 避險逆價差" if basis_val < -50 else "⚪ 平價區間")
                b_c3.metric("即時基差 (期-現)", f"{basis_val:+.1f} 點", basis_tag)
            else:
                st.caption(f"⚪ 跨市場連線：加權現貨最新收盤為 `{twii_close:.1f}` 點（期現貨日期不同步，暫停計算基差避免失真）。")
        else:
            # R11.4：改向期交所行情網（mis.taifex.com.tw）取臺指期近月；取不到才維持停用基差
            _tx = fetch_taifex_front("TXF")
            try:
                _spot = __import__("market_live").index_tick()
                _spot = _spot if isinstance(_spot, dict) else None
            except Exception:
                _spot = None
            if _tx and _spot and _spot.get("price"):
                _basis = _tx["last"] - _spot["price"]
                b_c1, b_c2, b_c3 = st.columns(3)
                b_c1.metric("加權現貨（證交所）", f"{_spot['price']:,.2f}")
                b_c2.metric(f"臺指期近月 {_tx['name']}（期交所）", f"{_tx['last']:,.0f}",
                            f"{_tx['last'] - _tx['ref']:+,.0f}" if _tx.get("ref") else None, delta_color="normal")
                b_c3.metric("基差（期－現）", f"{_basis:+,.0f} 點",
                            "正價差" if _basis > 25 else ("逆價差" if _basis < -50 else "平價區間"), delta_color="off")
                st.caption(f"期交所 {_tx['time']}・證交所 {_spot.get('time', '')}；兩邊時間不同步時基差僅供參考。"
                           "下方診斷卡的走勢仍以加權現貨為位階參考，期貨下單建議維持停用。")
            else:
                st.caption("⚪ 基差提示：這一輪沒有取得期交所即時報價，已停用基差計算（不以現貨代替）。")

        clean_key = raw_fut_input.strip().upper().replace("=F", "")
        spec_info = TW_FUTURES_SPECS.get(clean_key, TW_FUTURES_SPECS["WTX"])
        FUTURES_YAHOO_MAP = {
            "WTX": "WTX=F",
            "MTX": "MTX=F",
            "WMT": "WMT=F",
            "TE": "TE=F",
            "TF": "TF=F"
        }
        target_fut_ticker = FUTURES_YAHOO_MAP.get(clean_key, f"{clean_key}=F")

        if exec_fut_btn or st.session_state.auto_run_fut or st.session_state.analysis_cache_fut is None:
            st.session_state.auto_run_fut = False
            st.session_state.selected_fut_contract = clean_key
            with st.spinner(f"連線【{spec_info['name']} ({target_fut_ticker})】行情中…"):
                df_target_fut = fetch_and_calc(target_fut_ticker)
                fallback_note = None
                is_spot_fb = False

                if df_target_fut is None or df_target_fut.empty:
                    df_target_fut = df_market
                    is_spot_fb = True
                    pt_v = spec_info.get('point_value', spec_info.get('tick_value', 200))
                    fallback_note = (
                        f"🚨 **【行情來源警示・現貨參考模式】**：外部資料庫目前未提供【{spec_info['name']} ({target_fut_ticker})】之獨立即時撮合行情！"
                        f"走勢圖暫以「加權指數現貨」作為位階參考，**現價與指標均非真實期貨點位**；"
                        f"為嚴守實盤風控，**已全面停用期貨下單建議、停損停利試算與可開口數**，嚴禁以現貨點位作為期貨實盤委託依據！"
                    )

                if df_target_fut is not None:
                    r_fut = analyze_full_stock(
                        clean_key,
                        df_target_fut,
                        df_market,
                        None,
                        None,
                        None,
                        global_forex,
                        asset_type="futures",
                        include_inst_suite=False
                    )
                    st.session_state.analysis_cache_fut = (r_fut, df_target_fut, spec_info, fallback_note, clean_key, is_spot_fb)
                else:
                    st.session_state.analysis_cache_fut = None
                    st.error(f"暫時無法取得【{spec_info['name']}】或大盤基準行情，請稍後再試。")

        if st.session_state.analysis_cache_fut is not None:
            r_fut, df_fut_obj, spec_obj, fb_msg, fut_k, is_spot_fb = st.session_state.analysis_cache_fut
            render_analysis_view(r_fut, df_fut_obj, mode_type="futures", custom_spec=spec_obj, fallback_warning=fb_msg, ticker_raw=fut_k, is_spot_fallback=is_spot_fb)

    elif st.session_state.main_mode == "us_futures":
        st.subheader("📈 美股期貨獨立專區")
        st.caption("四大美指期貨即時動能・微那斯達克 / 微標普 / 道瓊 / 羅素2000")
        try:
            from next_day_forecast import futures_roll_window
            if futures_roll_window():
                st.warning("⚠️ 本週為季月期貨換月週：連續月報價的前後兩根分屬不同合約，下方漲跌幅含遠近月價差，"
                           "不是當日真實漲跌，★待核對。請以現貨指數漲跌為準。")
        except Exception:
            pass

        US_FUT_LIST = [
            ("微那斯達克期 (NQ)", "NQ=F", "全球科技龍頭風向球"),
            ("小標普500期 (ES)", "ES=F", "美股大盤流動性與宏觀資產"),
            ("道瓊期貨 (YM)", "YM=F", "傳統價值龍頭與金融防禦"),
            ("羅素2000期 (RTY)", "RTY=F", "中小型股景氣復甦動能")
        ]

        for name, code, desc in US_FUT_LIST:
            df_g = fetch_and_calc(code)
            if df_g is not None and len(df_g) >= 2:
                last_p = safe_float(df_g.iloc[-1]['Close'])
                prev_p = safe_float(df_g.iloc[-2]['Close'], last_p)
                chg_pct = ((last_p - prev_p) / (prev_p + 1e-9)) * 100
                ma5_g = safe_float(df_g['MA5'].iloc[-1], last_p)
                status = "🔥 站上 5MA 攻擊" if last_p > ma5_g else "❄️ 跌破 5MA 防守"

                c_f1, c_f2 = st.columns([2, 1])
                c_f1.markdown(f"**{name}** ｜ {desc}")
                c_f2.metric("點位", f"{last_p:.2f}", f"{chg_pct:+.2f}%")
                st.caption(f"結構位階：`{status}`")
                st.write("---")

    # ================= 模式 5：📊 ETF 專區 =================
    elif st.session_state.main_mode == "etf":
        st.subheader("📊 ETF 旗艦量化策略雷達")
        with st.expander("📅 模組 46｜自選／熱門 ETF 配息行事曆（證交所公開資料）", expanded=True):
            from market_screener_v1110 import render_etf_dividend_calendar_section

            _pf_codes = [str(r.get("code", "")) for r in (st.session_state.get("pf_holdings") or []) if isinstance(r, dict)]
            render_etf_dividend_calendar_section(
                watchlist_codes=user_memory.get("tw_favorites", []),
                portfolio_codes=_pf_codes,
                stock_names=GLOBAL_STOCK_NAMES,
                compact=False,
                key_prefix="etf_zone_div",
            )
        f_r1_c1, f_r1_c2 = st.columns(2)
        with f_r1_c1:
            if st.button("🔥 全部熱門", type="primary" if st.session_state.etf_category_filter == "全部" else "secondary", use_container_width=True, key="filter_etf_all"):
                st.session_state.etf_category_filter = "全部"
                st.rerun()
        with f_r1_c2:
            if st.button("📈 市值型", type="primary" if st.session_state.etf_category_filter == "市值型" else "secondary", use_container_width=True, key="filter_etf_cap"):
                st.session_state.etf_category_filter = "市值型"
                st.rerun()

        f_r2_c1, f_r2_c2 = st.columns(2)
        with f_r2_c1:
            if st.button("💰 高股息", type="primary" if st.session_state.etf_category_filter == "高股息" else "secondary", use_container_width=True, key="filter_etf_div"):
                st.session_state.etf_category_filter = "高股息"
                st.rerun()
        with f_r2_c2:
            if st.button("🌐 海外/債券", type="primary" if st.session_state.etf_category_filter == "海外/債券" else "secondary", use_container_width=True, key="filter_etf_overseas"):
                st.session_state.etf_category_filter = "海外/債券"
                st.rerun()

        if st.button("⚡ 開始全維度即時掃描排行", type="primary", use_container_width=True, key="etf_scan_exec_btn"):
            if st.session_state.etf_category_filter == "市值型":
                target_etfs = [item for item in ETF_UNIVERSE if item[2] == "市值型"]
            elif st.session_state.etf_category_filter == "高股息":
                target_etfs = [item for item in ETF_UNIVERSE if item[2] == "高股息"]
            elif st.session_state.etf_category_filter == "海外/債券":
                target_etfs = [item for item in ETF_UNIVERSE if "海外" in item[2] or "債券" in item[2]]
            else:
                target_etfs = ETF_UNIVERSE

            progress_bar = st.progress(0)
            status_text = st.empty()
            etf_results = []
            failed_etfs = []

            def etf_worker(item):
                try:
                    name, code, cat, desc = item
                    df_stk = fetch_and_calc(code)
                    if missing_close_text(code, df_stk):
                        return ("FAIL", name, code, "★待核對：缺最近一日收盤")
                    if df_stk is not None:
                        r = analyze_full_stock(
                            code,
                            df_stk,
                            df_market,
                            df_futures_bench,
                            df_tsm,
                            df_sox,
                            global_forex,
                            asset_type="tw",
                            include_inst_suite=False
                        )
                        r, _v = _main_verdict(r, df_stk, "etf")   # 與個股頁同一個主結論與防守價
                        return {
                            "主結論": (_v or {}).get("tone", "na"), "結論說明": (_v or {}).get("title", "★待核對（日線不足）"),
                            "名稱": name,
                            "代碼": code,
                            "類別": cat,
                            "特色": desc,
                            "總評分": r['total_score'],
                            "現價": r['close'],
                            "建議防守": r['stop_loss'],
                            "殖利率": r['fund_data'].get('yield'),
                            "ma20_diff": r['ma_status']['ma20_diff'],
                            "ma60_diff": r['ma_status']['ma60_diff']
                        }
                    else:
                        return ("FAIL", name, code, "行情資料不足")
                except Exception as e:
                    return ("FAIL", item[0], item[1], str(e))

            executor = ThreadPoolExecutor(max_workers=5)
            try:
                total_items = len(target_etfs)
                futures = [executor.submit(etf_worker, item) for item in target_etfs]
                for idx, f in enumerate(futures):
                    status_text.text(f"連線撮合中 ({idx+1}/{total_items})...")
                    try:
                        res_item = f.result(timeout=8.0)
                        if isinstance(res_item, tuple) and res_item[0] == "FAIL":
                            failed_etfs.append(f"{res_item[1]} ({res_item[2]}): {res_item[3]}")
                        elif res_item:
                            etf_results.append(res_item)
                    except Exception as ex:
                        failed_etfs.append(f"執行逾時或例外: {str(ex)}")
                    progress_bar.progress((idx + 1) / total_items)
            finally:
                executor.shutdown(wait=False, cancel_futures=True)

            status_text.empty()
            progress_bar.empty()

            if etf_results:
                df_etf = pd.DataFrame(etf_results).sort_values(by="總評分", ascending=False).reset_index(drop=True)
                for rank, row in df_etf.iterrows():
                    badge = scan_badge(row["主結論"], row["總評分"], ("🟢 偏多", "🟡 定額區", "🔴 觀望"))
                    with st.container():
                        c1, c2, c3 = st.columns([2, 1, 1])
                        c1.markdown(f"**#{rank+1} {row['名稱']} ({row['代碼']})**")
                        c2.markdown(f"**{row['總評分']}** 分")
                        c3.caption(badge)

                        st.caption(f"📌 `{row['類別']}` ｜ {row['特色']}")
                        c_m1, c_m2, c_m3 = st.columns(3)
                        c_m1.caption(f"現價: **{row['現價']:.2f}**")
                        yield_disp = f"{row['殖利率']:.1f}%" if row['殖利率'] is not None else "--"
                        c_m2.caption(f"殖利率: **{yield_disp}**")
                        c_m3.caption(f"主防守價: **{row['建議防守']:.2f}**" if pd.notna(row["建議防守"]) else "主防守價: ★待核對")
                        st.caption(f"主結論：{row['結論說明']}")
                        st.write("---")

            if failed_etfs:
                with st.expander("⚠️ 部分 ETF 連線未成功清單", expanded=False):
                    for err in failed_etfs:
                        st.write(f"• {err}")

        with st.expander("🧮 定期定額「微笑曲線」扣款計算機", expanded=False):
            etf_cap = st.number_input("每月預算 (NTD)", value=20000, step=5000, key="etf_monthly_budget")
            etf_state = st.radio("當前位階：", ["常態整理（月線與季線之間）", "大幅拉回（低於季線 5% 以上）", "高檔大漲（高於月線 6% 以上）"], key="etf_state_radio")
            if "大幅拉回" in etf_state:
                st.success(f"🎯 建議扣款 **{int(etf_cap * 1.5):,} 元**（1.5 倍加碼）")
            elif "高檔大漲" in etf_state:
                st.warning(f"🎯 建議扣款 **{int(etf_cap * 0.7):,} 元**（0.7 倍扣款保留現金）")
            else:
                st.info(f"🎯 維持標準扣款 **{int(etf_cap):,} 元**")

    # ================= 模式 6：💎 體質雷達 =================
    elif st.session_state.main_mode == "market":
        st.subheader("💎 市場穩健優質標的・即時連線掃描")

        if st.button("⚡ 開始全市場即時連線篩選", type="primary", use_container_width=True, key="market_scan_exec_btn"):
            progress_bar = st.progress(0)
            status_text = st.empty()
            scan_results = []
            failed_stocks = []

            def worker(item):
                try:
                    name, code, desc = item
                    df_stk = fetch_and_calc(code)
                    if missing_close_text(code, df_stk):
                        return ("FAIL", name, code, "★待核對：缺最近一日收盤")
                    if df_stk is not None:
                        r = analyze_full_stock(
                            code,
                            df_stk,
                            df_market,
                            df_futures_bench,
                            df_tsm,
                            df_sox,
                            global_forex,
                            asset_type="tw",
                            include_inst_suite=False
                        )
                        r, _v = _main_verdict(r, df_stk, "etf")   # 與個股頁同一個主結論與防守價
                        return {
                            "主結論": (_v or {}).get("tone", "na"), "結論說明": (_v or {}).get("title", "★待核對（日線不足）"),
                            "名稱": name,
                            "代碼": code,
                            "產業地位": desc,
                            "總評分": r['total_score'],
                            "現價": r['close'],
                            "建議防守": r['stop_loss'],
                            "ROE": r['fund_data'].get('roe'),
                            "本益比": r['fund_data'].get('pe')
                        }
                    else:
                        return ("FAIL", name, code, "行情資料不足")
                except Exception as e:
                    return ("FAIL", item[0], item[1], str(e))

            executor = ThreadPoolExecutor(max_workers=5)
            try:
                total_items = len(MARKET_QUALITY_UNIVERSE)
                futures = [executor.submit(worker, item) for item in MARKET_QUALITY_UNIVERSE]
                for idx, f in enumerate(futures):
                    status_text.text(f"連線更新中 ({idx+1}/{total_items})...")
                    try:
                        res_item = f.result(timeout=8.0)
                        if isinstance(res_item, tuple) and res_item[0] == "FAIL":
                            failed_stocks.append(f"{res_item[1]} ({res_item[2]}): {res_item[3]}")
                        elif res_item:
                            scan_results.append(res_item)
                    except Exception as ex:
                        failed_stocks.append(f"執行逾時或例外: {str(ex)}")
                    progress_bar.progress((idx + 1) / total_items)
            finally:
                executor.shutdown(wait=False, cancel_futures=True)

            status_text.empty()
            progress_bar.empty()

            if scan_results:
                df_res = pd.DataFrame(scan_results).sort_values(by="總評分", ascending=False).reset_index(drop=True)
                for rank, row in df_res.iterrows():
                    badge = scan_badge(row["主結論"], row["總評分"], ("🟢 優選", "🟡 觀察", "🔴 暫緩"))
                    with st.container():
                        c1, c2, c3 = st.columns([2, 1, 1])
                        c1.markdown(f"**#{rank+1} {row['名稱']} ({row['代碼']})**")
                        c2.markdown(f"**{row['總評分']}** 分")
                        c3.caption(badge)

                        st.caption(f"📌 {row['產業地位']}")
                        c_m1, c_m2, c_m3 = st.columns(3)
                        c_m1.caption(f"現價: **{row['現價']:.2f}**")
                        _roe = row['ROE']
                        c_m2.caption(f"ROE: **{_roe:.1f}%**" if (_roe is not None and pd.notna(_roe)) else "ROE: --（ETF／未揭露）")
                        c_m3.caption(f"PE: **{row['本益比']:.1f}x**" if (row['本益比'] is not None and row['本益比'] > 0) else "PE: --")
                        st.caption(f"主結論：{row['結論說明']}　主防守價：" + (f"**{row['建議防守']:.2f} 元**" if pd.notna(row["建議防守"]) else "★待核對"))
                        st.write("---")

            if failed_stocks:
                with st.expander("⚠️ 部分標的連線未成功清單", expanded=False):
                    for err in failed_stocks:
                        st.write(f"• {err}")

    # ================= 模式 7：📢 戰情訊息導入 ＆ 法說會與即時外電 =================
    elif st.session_state.main_mode == "events":
        from desk_ui import news_hub as _nh_ev
        _dark_ev = "深空曜石" in str(user_memory.get("ui_theme", ""))

        st.subheader("📢 即時外電情報站 ＆ 台股龍頭法說會速覽")
        st.caption("3 秒掌握全頻道外電情緒與焦點主題；支援一鍵快篩「2 小時內即時 / 偏多焦點 / 警戒留意」與鎖定置頂")
        render_news_hub_widget(show_pin_btn=True, key_prefix="events_m7")

        st.write("---")
        st.markdown("### 🗓️ 台股指標龍頭・法說會常態時程與看點")
        st.markdown(_nh_ev.earnings_timeline_html(EARNINGS_CALLS, dark=_dark_ev), unsafe_allow_html=True)

        st.write("---")
        st.markdown("### 🔍 個股最新重大訊息速查")
        col_n_input, col_n_btn = st.columns([2.4, 1.6])
        with col_n_input:
            news_ticker = st.text_input("輸入查詢標的代碼", value="2330.TW", label_visibility="collapsed", key="news_search_input")
        with col_n_btn:
            news_clicked = st.button("📰 查個股新聞", type="primary", use_container_width=True, key="fetch_news_btn")

        if news_clicked:
            clean_news_t = resolve_tw_ticker(news_ticker)
            with st.spinner("連線即時新聞庫檢索中…"):
                news_items = fetch_stock_news(clean_news_t)
                if news_items:
                    st.success(f"{get_stock_display_label(clean_news_t)} 最新重大訊息（共 {len(news_items)} 則）：")
                    for idx_sn, item in enumerate(news_items):
                        st.markdown(_nh_ev.news_card_html(item, idx_sn, dark=_dark_ev), unsafe_allow_html=True)
                else:
                    st.warning("暫查無該標的之即時重大訊息。")

        st.write("---")
        with st.expander("✍️ 【管理員：導入／更新置頂關鍵市場戰情分析訊息】", expanded=False):
            st.caption("系統現已預設**全自動同步最新即時外電戰情**；若您需要發布特定分析，可填寫下方欄位後點擊發布，系統將以手動戰情優先置頂。")
            b_title_in = st.text_input("戰情標題", value=current_briefing["title"], key="brief_title_in")
            b_content_in = st.text_area("戰情詳細分析內容", value=current_briefing["content"], height=140, key="brief_content_in")
            b_author_in = st.text_input("發布者署名", value=current_briefing.get("author", "系統策略中心"), key="brief_author_in")

            admin_env_key = ""
            try:
                admin_env_key = str(st.secrets.get("ADMIN_PIN", "")).strip()
            except Exception:
                admin_env_key = ""
            if not admin_env_key:
                admin_env_key = os.environ.get("ADMIN_PIN", "").strip()

            b_admin_in = st.text_input(
                "管理員發布通行碼（若部署環境有設定 ADMIN_PIN 則為必填）",
                type="password",
                placeholder="請輸入管理員驗證碼",
                key="brief_admin_pass_in"
            )

            b_btn1, b_btn2, b_btn3 = st.columns(3)
            with b_btn1:
                if st.button("🚀 發布自訂戰情", type="primary", use_container_width=True, key="btn_pub_brief"):
                    res = save_market_briefing(b_title_in, b_content_in, b_author_in, is_manual=True, provided_pin=b_admin_in.strip())
                    if res["status"] == "error":
                        st.error("🚫 " + res["message"])
                    else:
                        st.success("全域發布成功！" if res["scope"] == "global" else "本機個人發布成功！")
                        time.sleep(0.5)
                        st.rerun()
            with b_btn2:
                if st.button("🤖 結合即時指標生成草稿", use_container_width=True, key="btn_auto_synth_brief"):
                    # V11.7：草稿同樣不以 0 點或 32.00 代入缺失資料，並移除當沖劇本（與全站「不建議當沖」紅線一致）
                    _has_tw = df_market is not None and not df_market.empty and safe_float(df_market.iloc[-1]['Close']) > 0
                    tw_txt = f"{safe_float(df_market.iloc[-1]['Close']):,.2f}" if _has_tw else "★待核對"
                    ma20_txt = (f"{safe_float(df_market['MA20'].iloc[-1]):,.2f}" if _has_tw and 'MA20' in df_market.columns and safe_float(df_market['MA20'].iloc[-1]) > 0 else "★待核對")
                    sox_txt = (f"{((safe_float(df_sox['Close'].iloc[-1]) - safe_float(df_sox['Close'].iloc[-2])) / (safe_float(df_sox['Close'].iloc[-2]) + 1e-9) * 100.0):+.2f}%" if (df_sox is not None and len(df_sox) >= 2) else "★待核對")
                    _twd = global_forex.get('twd_rate') if isinstance(global_forex, dict) else None
                    twd_txt = f"{_twd:.2f}" if _twd else "★待核對"
                    synth_title = f"🔥 即時量化戰情：台股現報 {tw_txt} 點 vs 費半連動 ({sox_txt}) 關鍵位階解析"
                    synth_body = (
                        f"台股加權指數目前位於 {tw_txt} 點（月線 20MA 支撐/壓力位階：{ma20_txt} 點），"
                        f"美股費城半導體指數近期變動 {sox_txt}，新台幣匯率現報 {twd_txt}。\n\n"
                        f"📌 **關鍵總經與操作劇本**：\n"
                        f"• 緊盯外資買賣超與台指期夜盤動態，若守穩月線生命線（{ma20_txt}），洗盤後易有反彈。\n"
                        f"• 嚴守停損與部位紀律，不追高、不放空、不當沖，缺失數據一律以 ★待核對 處理。"
                    )
                    save_market_briefing(synth_title, synth_body, "系統策略中心", is_manual=True, force_local=True)
                    st.success("已產生預覽草稿（僅供個人畫面觀看，尚未發布至全域）")
                    time.sleep(0.5)
                    st.rerun()
            with b_btn3:
                if st.button("🔄 恢復全自動同步外電", use_container_width=True, key="btn_reset_auto_brief"):
                    # V11.7：刪除全站置頂戰情與發布相同，部署環境設有 ADMIN_PIN 時必須驗證
                    if admin_env_key and b_admin_in.strip() != admin_env_key:
                        st.error("🚫 需輸入正確的管理員發布通行碼，才能清除全站置頂戰情。")
                        st.stop()
                    if os.path.exists(BRIEFING_FILE):
                        try:
                            os.remove(BRIEFING_FILE)
                        except Exception:
                            pass
                    st.success("已重設為全自動同步外電模式！")
                    st.rerun()

    # ================= 模式 8：💱 全球外匯大盤 =================
    elif st.session_state.main_mode == "forex":
        from desk_ui import news_hub as _nh_fx
        _dark_fx = "深空曜石" in str(user_memory.get("ui_theme", ""))

        st.subheader("💱 全球外匯與熱錢資金即時儀表板")
        st.caption("美元兌台幣採用標示來源的參考價，與銀行牌告可能不同。")

        fx_info = global_forex

        col_f1, col_f2, col_f3 = st.columns(3)
        col_f1.metric("USD/TWD", f"{fx_info['twd_rate']:.3f}" if fx_info['twd_rate'] else "★待核對", f"{fx_info['twd_change']:+.3f}" if fx_info.get("twd_change") is not None else None)
        col_f2.metric("美元 (DXY)", f"{fx_info['dxy_rate']:.2f}" if fx_info['dxy_rate'] else "★待核對")
        col_f3.metric("日圓 (JPY)", f"{fx_info['jpy_rate']:.2f}" if fx_info['jpy_rate'] else "★待核對")

        st.caption(f"基準來源：**{fx_info['source']}**")
        st.write("---")
        st.info(f"**台幣狀態**：{fx_info['twd_status']}\n\n**趨勢**：{fx_info['twd_trend']}")
        st.caption(f"• 美元結構：{fx_info['dxy_trend']}")
        st.caption(f"• 日圓平倉風險：{fx_info['jpy_risk']}")

        # 🌟 VIX 動態半圓儀表 ＋ 252 日歷史百分位溫度計
        st.write("---")
        st.markdown("### ⚠️ VIX 恐慌指數 ＆ 252 日歷史百分位動態儀表板")
        vix_info = fetch_vix_percentile()
        if vix_info["has_data"]:
            from desk_ui.us_market import close_note
            vix_day, vix_late = close_note(vix_info.get("date"), datetime.now(timezone.utc))
            st.markdown(_nh_fx.vix_visual_panel_html(vix_info, vix_day, vix_late, dark=_dark_fx), unsafe_allow_html=True)
            v_c1, v_c2, v_c3 = st.columns(3)
            v_c1.metric("VIX 恐慌指數（收盤）", f"{vix_info['vix_price']:.2f}", vix_info["status"])
            v_c2.metric("252 日歷史百分位 (Percentile)", f"{vix_info['vix_pct']:.1f}%", "極端恐慌區" if vix_info['vix_pct'] > 80 else ("偏高警戒" if vix_info['vix_pct'] > 60 else "常態平穩"))
            v_c3.metric("20日均價 (MA20)", f"{vix_info['vix_ma20']:.2f}")
            st.caption("📌 **VIX 百分位解讀**：若百分位高於 80%，代表市場波動極度劇烈、避險情緒高漲；若低於 30%，通常代表市場流動性佳、風險偏好穩定。")
        else:
            st.markdown(_nh_fx.vix_visual_panel_html(vix_info, dark=_dark_fx), unsafe_allow_html=True)

        st.write("---")
        st.markdown("### 📈 美元兌新台幣互動走勢與月線 (20MA)")
        df_usdtwd = fetch_and_calc("USDTWD=X")
        if df_usdtwd is None:
            df_usdtwd = fetch_and_calc("TWD=X")

        if df_usdtwd is not None:
            _fig_fx = _nh_fx.plotly_ma_chart_fig(df_usdtwd, ["Close", "MA20"], title="USD/TWD 近 60 日動態走勢（紅線＝收盤・虛線＝月線 MA20）", dark=_dark_fx)
            if _fig_fx is not None:
                st.plotly_chart(_fig_fx, width="stretch", key="dyn_usdtwd_ma20")
            else:
                st.line_chart(df_usdtwd[['Close', 'MA20']].dropna().tail(60))
        else:
            st.write("★待核對：這一輪沒有取得可用的美元兌台幣日線（來源 Yahoo），稍後重新整理再試。")

    # ================= 模式 9：🧠 八大機構級 AI 研究員工作總部 =================
    elif st.session_state.main_mode == "ai_agents":
        _fx_rate = safe_float(global_forex.get("twd_rate"), 32.0) if isinstance(global_forex, dict) else 32.0
        _latest_rss = fetch_live_macro_rss("台股 OR 美股 OR CPI OR 聯準會 OR 台積電 OR 費半")
        render_ai_research_hub_mode(
            api_key=get_gemini_api_key(),
            model_name=str(st.session_state.get("gemini_model_choice", "")),
            usd_twd_rate=_fx_rate,
            latest_news_list=_latest_rss,
        )

    # ================= 模式 10：⚡ 八大核心量化選股、DCF 估值與熔斷風控中心 =================
    elif st.session_state.main_mode == "quant_suite":
        render_quant_enhancer_hub_mode()

    # ================= 模式 11：🏛️ 彭博平替 9 頁跨市場研究台 (V10.26) =================
    elif st.session_state.main_mode == "research_desk":
        render_research_desk_hub_mode()

    # ================= 模式 12：🧭 V10.27 交易員風控與出場工具鏈 =================
    elif st.session_state.main_mode == "tradermonty_suite":
        render_tradermonty_suite_hub_mode()

    # ================= 模式 13：📱 V11 行動即時籌碼決策室 (即時量價×盤口五檔×艾略特波浪三維度) =================
    elif st.session_state.main_mode == "mobile_chip_live":
        render_mobile_chip_hub_mode(
            news_fn=fetch_stock_news,
            local_news_fn=fetch_categorized_news,
            market_fn=_refresh_market,
            batch_fn=fetch_twse_realtime_batch_live,
            fetch_twse_realtime_fn=fetch_twse_realtime,
            quote_status_fn=twse_display_status,
            stock_names=GLOBAL_STOCK_NAMES,
            tw_favorites=user_memory.get("tw_favorites", []),
        )

    # ================= 模式 14：⚡ V11.5 一鍵全 67 檔跨市即時戰報 (54時段預測×LINE自動切篇) =================
    elif st.session_state.main_mode == "daily_warroom_report":
        render_daily_warroom_report_mode(
            market_fn=_refresh_market,
            fetch_live_batch_fn=fetch_twse_realtime_batch_live,
            extra_symbols=[(s, GLOBAL_STOCK_NAMES.get(s, s.split(".")[0]))
                           for s in user_memory.get("tw_favorites", []) if isinstance(s, str)],
            stock_names=GLOBAL_STOCK_NAMES,
            ai_key_fn=get_gemini_api_key,
        )

    # ================= 模式 15：🤖 V11.6 本機模擬自動交易唯讀監控面板 =================
    elif st.session_state.main_mode == "sim_monitor":
        render_sim_monitor_panel_mode()

    # ================= 模式 19：⭐ R10 我的清單（瀏覽器保存，一鍵戰報連動） =================
    elif st.session_state.main_mode == "my_list":
        _mylist.render(stock_names=GLOBAL_STOCK_NAMES)

    # ================= 模式 16：🔬 V11.7 深度個股技術分析 × 葛蘭碧八大法則 =================
    elif st.session_state.main_mode == "stock_analysis_v117":
        render_stock_analysis_v117_mode(stock_names=GLOBAL_STOCK_NAMES)

    # ================= 模式 21：📊 R15.0 籌碼與財報全覽 =================
    elif st.session_state.main_mode == "chips":
        from desk_ui.chips_page import render as _render_chips
        _render_chips()

    # ================= 模式 23：🧑‍🔬 R17.4 AI 選股團隊（白話選股、分工研究、多空辯論；不給買賣建議） =================
    elif st.session_state.main_mode == "ai_team":
        def _team_to_diag(code: str) -> None:
            from desk_ui import policy as _pol
            _sym = next((s for c, s, *_ in _pol.WATCHLIST if c == code), f"{code}.TW")
            st.session_state.update(tw_ticker_field=_sym, selected_tw_ticker=_sym, analysis_cache_tw=None, auto_run_tw=True, main_mode="tw_stock")

        _team_page.render(key_fn=get_gemini_api_key, news_fn=lambda q: fetch_categorized_news(q, max_items=5), on_diag=_team_to_diag)

    # ================= 模式 22：🤖 R17.0 微台自動交易模擬（只模擬、沒有券商連線） =================
    elif st.session_state.main_mode == "paper_futures":
        from desk_ui.paper_page import render as _render_paper
        _render_paper()

    # ================= 模式 24：📏 R18.0 均線盯盤（只觀察、不下單，不接自動模擬） =================
    elif st.session_state.main_mode == "ma_touch":
        from desk_ui.touch_page import render as _render_touch
        _render_touch()

    # ================= 模式 25：⏱️ R19.0 個股1分K（Yahoo 1 分 K＋證交所即時報價；只呈現行情） =================
    elif st.session_state.main_mode == "minute_k":
        from desk_ui.minute_k import render as _render_minute
        _render_minute(fetch_twse_realtime, resolve_tw_ticker, GLOBAL_STOCK_NAMES)

    # ================= 模式 20：🧪 R14.0 六種經典策略（讀取每日排程結果；只模擬、不下單） =================
    elif st.session_state.main_mode == "classic_strategies":
        from desk_ui.classic_page import render as _render_classic
        _render_classic()

    # ================= 模式 17：🔎 V11.10 全市場上市條件選股器（TWSE BWIBBU_d ＋ T86） =================
    elif st.session_state.main_mode == "twse_screener":
        from market_screener_v1110 import render_twse_market_screener_mode

        def _jump_to_tw_diag(code: str) -> None:
            ticker = code if "." in str(code) else f"{code}.TW"
            st.session_state.update(tw_ticker_field=ticker, selected_tw_ticker=ticker,
                                    analysis_cache_tw=None, auto_run_tw=True)
            st.session_state["main_mode"] = "tw_stock"
            st.rerun()

        # R12.6：同一頁提供兩種選股——28 種型態／強度選股法，以及證交所估值與外資連買
        _scr_tool = st.radio("選股工具", ["28 種選股法（型態與強度）", "證交所估值與外資連買"], horizontal=True, key="scr_tool")
        if _scr_tool.startswith("28"):
            from desk_ui import screens28 as _s28
            _my = st.session_state.get("mqd_watch_codes")
            _s28.render(stock_names=GLOBAL_STOCK_NAMES, on_pick=_jump_to_tw_diag,
                        my_codes=_my if isinstance(_my, list) and _my else None)
        else:
            render_twse_market_screener_mode(
                stock_names=GLOBAL_STOCK_NAMES,
                on_pick_stock_fn=_jump_to_tw_diag,
            )

# 盤中 30 秒非阻塞式自動刷新控制器 (僅在即時看盤室且勾選時啟動前端計時，不阻塞 Python 執行緒)
if auto_refresh and st.session_state.get("main_mode") == "live_watch":
    _run_hidden_script(
        """
        <script>
        (function() {
            const timerId = setTimeout(function() {
                try {
                    const buttons = window.parent.document.querySelectorAll('button');
                    for (let i = 0; i < buttons.length; i++) {
                        if (buttons[i].innerText && buttons[i].innerText.includes('立即刷新即時走勢與大盤統計')) {
                            buttons[i].click();
                            return;
                        }
                    }
                } catch (e) {}
            }, 30000);
        })();
        </script>
        """
    )


# ================= 全天候雙重防休眠保活引擎 (Session WebSocket + Health Ping) =================
def _render_keep_alive_heartbeat() -> None:
    st.session_state["_keep_alive_ts"] = datetime.now(TAIPEI_TZ).strftime("%H:%M:%S")
    _run_hidden_script(
        """
        <script>
        (function() {
            if (!window.__stKeepAliveStarted) {
                window.__stKeepAliveStarted = true;
                setInterval(function() {
                    try {
                        fetch('./_stcore/health', { method: 'GET', cache: 'no-store', credentials: 'same-origin' }).catch(function(){});
                    } catch (e) {}
                }, 180000);
            }
        })();
        </script>
        """
    )


if hasattr(st, "fragment"):
    @st.fragment(run_every=timedelta(minutes=4))
    def _auto_session_keep_alive_fragment() -> None:
        _render_keep_alive_heartbeat()

    _auto_session_keep_alive_fragment()
else:
    _render_keep_alive_heartbeat()


# R4：首頁畫完後在背景預備共用的一鍵戰報資料包（只用 Yahoo 公開行情，不佔證交所 MIS 額度；
# 5 分鐘快取、所有使用者共用）。每個工作階段每 5 分鐘最多送出一次，送出即返回，不影響畫面。
if st.session_state.get("main_mode", "mobile_chip_live") == "mobile_chip_live":
    _wr_last = st.session_state.get("_wr_prefetch_at", 0.0)
    if time.monotonic() - _wr_last > 300:
        st.session_state["_wr_prefetch_at"] = time.monotonic()
        try:
            from daily_warroom_report import prefetch_shared_bundle
            prefetch_shared_bundle()
        except Exception as _wr_exc:
            logging.debug("warroom prefetch skipped: %s", _wr_exc)
