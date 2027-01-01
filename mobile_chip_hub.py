"""V11.3 亮白科技終端・行動即時籌碼 × 盤口五檔 × 艾略特波浪三維度旗艦中心（預設極淨白科技主題・支援深色切換）.

核心分析技能模組（V11 強化版）：
1. 艾略特波浪三大鐵律（三大定律引擎）：
   - 支援多頭 5-3 推動／修正循環（1-2-3-4-5 與 A-B-C）與空頭 5 浪下跌推動識別。
   - 嚴格檢核多空三大鐵律、浪 2 / 浪 4 回檔比例準則、延伸浪（第 3 浪 >= 1.618×浪 1）與末段反轉高風險警戒（第 5 浪延伸／背離偵測）。
   - 修正波自動判讀標準 A-B-C 與擴大平台修正（B 浪越過 A 浪起點之誘多風險）。
2. 費波那契與修正波測距引擎：
   - 依波浪位階條件式精算黃金分割回檔（0.236 / 0.382 / 0.500 / 0.618 / 0.786）與延伸滿足點（1.000 / 1.272 / 1.382 / 1.618 / 2.618）。
   - 修正段自動計算 B 浪反彈測距與 C 浪 0.618×A / 1.000×A / 1.382×A / 1.618×A 測距並直繪於動態圖表。
3. 均線 × 量能 × MACD 三維度共振校驗：
   - 結合 5/20/60MA 多空排列、5D/20D 均量比（含波段量價背離檢核）與 MACD 紅綠柱／頂底背離偵測，附備選數法與主觀數浪防呆。
4. 手機潔淨行動版面（iPhone iOS / Android 雙平台適配）：
   - 首屏防線雷達、雙模式動態 Plotly 圖表、盤口五檔量能與委買賣比、逐筆／分時大單高亮、雙排緊湊自選股卡片（SVG 走勢）與 8 大族群熱力格。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import escape
import time
from typing import Any, Callable, Sequence

import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

from chip_research import SYMBOL
from stock_analysis_v117 import regular_trade

try:
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    HAS_PLOTLY = True
except Exception:
    HAS_PLOTLY = False

# ----------------- 全域常數與台股紅漲綠跌色彩規範 -----------------
TAIPEI_TZ = timezone(timedelta(hours=8))

COLOR_UP = "#EF4444"       # 台股紅漲
COLOR_DOWN = "#10B981"     # 台股綠跌
COLOR_FLAT = "#94A3B8"     # 平盤中性
COLOR_DEFENSE = "#F59E0B"  # 防守線／費波警示琥珀色
COLOR_ACCENT = "#38BDF8"   # 科技藍高亮

from desk_ui import policy as _policy

# R10：解禁 3443／3037／3374／5274／76101／00631L；只剩已下市代號不給買賣點
# 行動籌碼室：已下市代號不切換、不查即時行情（原禁區檢查沿用於已下市）
RESTRICTED_CODES = set(_policy.BLOCKED_CODES)
ISOLATED_CODES = set(_policy.BLOCKED_CODES)

DEFAULT_MOBILE_UNIVERSE: list[tuple[str, str]] = [
    ("2330.TW", "台積電"),
    ("8039.TW", "★台虹"),
    ("2404.TW", "漢唐"),
    ("6196.TW", "帆宣"),
    ("6488.TWO", "環球晶"),
    ("3163.TWO", "波若威"),
    ("7765.TW", "中華資安"),
    ("6690.TWO", "安碁資訊"),
    ("2454.TW", "聯發科"),
    ("0050.TW", "元大台灣50"),
]

SECTOR_GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    ("晶圓代工", [("2330.TW", "2330 台積電"), ("2303.TW", "2303 聯電")]),
    ("AI 伺服器", [("2317.TW", "2317 鴻海"), ("2382.TW", "2382 廣達"), ("3231.TW", "3231 緯創")]),
    ("IC 設計", [("2454.TW", "2454 聯發科"), ("2379.TW", "2379 瑞昱"), ("3034.TW", "3034 聯詠")]),
    ("散熱電源", [("2308.TW", "2308 台達電"), ("3017.TW", "3017 奇鋐"), ("3324.TWO", "3324 雙鴻")]),
    ("重電能源", [("1519.TW", "1519 華城"), ("1513.TW", "1513 中興電")]),
    ("航運族群", [("2603.TW", "2603 長榮"), ("2609.TW", "2609 陽明"), ("2615.TW", "2615 萬海")]),
    ("金控權值", [("2881.TW", "2881 富邦金"), ("2882.TW", "2882 國泰金"), ("2891.TW", "2891 中信金")]),
    ("高息／市值 ETF", [("0050.TW", "0050 台50"), ("0056.TW", "0056 高股息"), ("00878.TW", "00878 國泰高息")]),
]


# ==============================================================================
# 一、 雙平台（iPhone iOS / Android）潔淨行動樣式與狀態工具
# ==============================================================================
def _is_dark_theme() -> bool:
    """檢查使用者是否於系統中心切換至深空曜石深色主題（V11.3 預設為極淨白高質感科技主題）."""
    try:
        ud = st.session_state.get("user_data", {})
        if isinstance(ud, dict):
            return "深空曜石" in str(ud.get("ui_theme", ""))
    except Exception:
        pass
    return False


def inject_mobile_v11_css() -> None:
    """注入 V11.3 極淨白高質感科技感主題 CSS（預設亮白科技，亦支援深空曜石深色切換，雙平台 iOS/Android 適配）."""
    is_dark = _is_dark_theme()

    if is_dark:
        t = {
            "hero_top_bg": "#151B23",
            "hero_body_bg": "#151B23",
            "hero_border": "#252F3D",
            "hero_sep": "#252F3D",
            "card_bg": "#151B23",
            "card_border": "#252F3D",
            "card_shadow": "0 1px 2px rgba(0, 0, 0, 0.25)",
            "sub_bg": "#1B232E",
            "sub_border": "#252F3D",
            "txt_pri": "#F0F3F6",
            "txt_sec": "#CBD5E1",
            "txt_mut": "#8E99A8",
            "track_bg": "#252F3D",
            "accent": "#56B4C6",
            "accent_soft": "rgba(86, 180, 198, 0.14)",
            "accent_border": "rgba(86, 180, 198, 0.34)",
            "accent_txt": "#8CD6E4",
            "bull_bg": "rgba(242, 107, 126, 0.14)",
            "bull_border": "rgba(242, 107, 126, 0.32)",
            "bull_txt": "#F87171",  # V11.7：紅綠色盲 ΔE 3.5→6.5（多／空文字輔助辨識）
            "bear_bg": "rgba(54, 201, 153, 0.13)",
            "bear_border": "rgba(54, 201, 153, 0.30)",
            "bear_txt": "#34D399",
            "warn_bg": "rgba(232, 168, 73, 0.14)",
            "warn_border": "rgba(232, 168, 73, 0.32)",
            "warn_txt": "#E8A849",
            "banner_bg": "rgba(86, 180, 198, 0.10)",
            "banner_border": "rgba(86, 180, 198, 0.28)",
            "banner_txt": "#E8A849",
            "note_bg": "rgba(232, 168, 73, 0.10)",
            "note_txt": "#CBD5E1",
            "ext_bg": "rgba(242, 107, 126, 0.14)",
            "ext_txt": "#F87171",
            "row_sep": "#252F3D",
            "bar_bg": "#1B232E",
            "wl_bg": "#151B23",
            "wl_border": "#252F3D",
            "dot_bg": "#F0F3F6",
            "disc_bg": "rgba(232, 168, 73, 0.10)",
            "ban_txt": "#F87171",
        }
    else:
        # Quiet Precision Terminal — Daylight Porcelain（暖瓷白 × 深海青灰）
        t = {
            "hero_top_bg": "#FFFFFF",
            "hero_body_bg": "#FFFFFF",
            "hero_border": "#E2E5E9",
            "hero_sep": "#E2E5E9",
            "card_bg": "#FFFFFF",
            "card_border": "#E2E5E9",
            "card_shadow": "0 1px 2px rgba(20, 23, 26, 0.04)",
            "sub_bg": "#F7F7F5",
            "sub_border": "#E2E5E9",
            "txt_pri": "#14171A",
            "txt_sec": "#334155",
            "txt_mut": "#57606A",
            "track_bg": "#E2E5E9",
            "accent": "#0F5C6E",
            "accent_soft": "#E5F1F4",
            "accent_border": "rgba(15, 92, 110, 0.30)",
            "accent_txt": "#0B4350",
            "bull_bg": "#FDF0F2",
            "bull_border": "rgba(196, 36, 61, 0.28)",
            "bull_txt": "#C4243D",
            "bear_bg": "#EAF7F2",
            "bear_border": "rgba(12, 122, 89, 0.28)",
            "bear_txt": "#0C7A59",
            "warn_bg": "#FEF8EC",
            "warn_border": "rgba(161, 92, 7, 0.30)",
            "warn_txt": "#A15C07",
            "banner_bg": "#E5F1F4",
            "banner_border": "rgba(15, 92, 110, 0.24)",
            "banner_txt": "#0B4350",
            "note_bg": "#FEF8EC",
            "note_txt": "#525A65",
            "ext_bg": "#FDF0F2",
            "ext_txt": "#C4243D",
            "row_sep": "#E2E5E9",
            "bar_bg": "#F1F2EE",
            "wl_bg": "#FFFFFF",
            "wl_border": "#E2E5E9",
            "dot_bg": "#FFFFFF",
            "disc_bg": "#FEF8EC",
            "ban_txt": "#C4243D",
        }

    st.markdown(
        f"""
        <style>
        /* 1. iOS / Android 動態視窗、Safe Area 避讓與防下拉誤觸重整 */
        html, body, [data-testid="stAppViewContainer"] {{
            min-height: 100dvh;
            overscroll-behavior-y: contain;
            -webkit-text-size-adjust: 100%;
        }}
        .block-container {{
            padding-bottom: calc(2.2rem + env(safe-area-inset-bottom, 0px)) !important;
            padding-left: max(0.6rem, env(safe-area-inset-left, 0px)) !important;
            padding-right: max(0.6rem, env(safe-area-inset-right, 0px)) !important;
        }}

        /* 2. 防止 iPhone Safari 點擊輸入框時畫面強制放大 */
        input, select, textarea,
        [data-baseweb="input"] input,
        [data-baseweb="select"] input {{
            font-size: 16px !important;
        }}

        /* 3. 消除點擊延遲與高亮殘影，主按鈕與分頁維持 44px 拇指熱區 */
        button, [role="button"], [data-baseweb="tab"] {{
            touch-action: manipulation;
            -webkit-tap-highlight-color: transparent;
        }}
        div.stButton > button,
        div[data-testid="stFormSubmitButton"] > button,
        [data-baseweb="tab"] {{
            min-height: 44px;
        }}

        /* 4. 嚴格保護 Streamlit 摺疊箭頭圖示字型 */
        [data-testid="stExpanderToggleIcon"],
        [data-testid="stExpanderToggleIcon"] * {{
            font-family: "Material Symbols Rounded", "Material Icons", sans-serif !important;
        }}

        /* 5. 等寬數字防跳動（iOS SF Pro & Android Roboto 局部刷新皆穩定） */
        .v11-num, .v11-price, .v11-pct, .v11-dist, .v11-scale,
        .v11-fib-px, .v11-fib-gap, .v11-dom-px, .v11-dom-bid,
        .v11-dom-ask, .v11-tick-row, .v11-sec-pct {{
            font-variant-numeric: tabular-nums;
        }}

        /* === 潔淨高質感科技金融卡片系統 === */
        .v11-disclaimer {{
            background: {t['disc_bg']};
            border: 1px solid rgba(217, 119, 6, 0.42);
            border-radius: 11px;
            padding: 8px 11px;
            font-size: 0.78rem;
            line-height: 1.48;
            margin-bottom: 10px;
            color: inherit;
        }}
        .v11-ban-alert {{
            background: {t['bull_bg']};
            border: 1px solid rgba(220, 38, 38, 0.48);
            border-radius: 11px;
            padding: 9px 12px;
            margin-bottom: 10px;
            font-size: 0.83rem;
            font-weight: 700;
            color: {t['ban_txt']};
        }}

        @keyframes v11Pulse {{
            0% {{ box-shadow: 0 0 0 0 rgba(2, 132, 199, 0.7); opacity: 1; }}
            70% {{ box-shadow: 0 0 0 6px rgba(2, 132, 199, 0); opacity: 0.65; }}
            100% {{ box-shadow: 0 0 0 0 rgba(2, 132, 199, 0); opacity: 1; }}
        }}
        .v11-pulse-dot {{
            display: inline-block;
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: {t['accent']};
            margin-right: 5px;
            vertical-align: middle;
            animation: v11Pulse 2s infinite;
        }}
        .v11-pulse-idle {{
            display: inline-block;
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #94A3B8;
            margin-right: 5px;
            vertical-align: middle;
        }}

        /* 首屏一秒定多空雷達卡（霜白科技玻璃擬態） */
        .v11-hero-top {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            background: {t['hero_top_bg']};
            backdrop-filter: blur(12px);
            -webkit-backdrop-filter: blur(12px);
            border: 1px solid {t['hero_border']};
            border-bottom: 1px solid {t['hero_sep']};
            border-radius: 15px 15px 0 0;
            padding: 12px 14px;
            color: {t['txt_pri']};
            box-shadow: {t['card_shadow']};
        }}
        .v11-hero-name {{ font-size: 1.06rem; font-weight: 800; color: {t['txt_pri']}; letter-spacing: -0.01em; overflow-wrap: anywhere; }}
        .v11-hero-sub {{
            flex: 1 0 100%; display: flex; flex-wrap: wrap; align-items: center;
            gap: 3px 18px; padding-top: 7px; border-top: 1px solid {t['hero_sep']};
            font-size: 0.82rem; line-height: 1.6; color: {t['txt_pri']};
            font-variant-numeric: tabular-nums; overflow-wrap: anywhere;
        }}
        .v11-hero-sub > span:first-child {{ white-space: nowrap; }}
        .v11-hero-right {{ text-align: right; flex-shrink: 0; }}
        .v11-price {{ font-size: 1.2rem; font-weight: 800; color: {t['txt_pri']}; }}
        .v11-pct {{
            display: inline-block;
            margin-left: 4px;
            font-size: 0.76rem;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 7px;
            color: #FFFFFF;
        }}
        .v11-up {{ background: linear-gradient(135deg, #EF4444, #DC2626); }}
        .v11-dn {{ background: linear-gradient(135deg, #10B981, #059669); }}
        .v11-fl {{ background: #64748B; }}

        .v11-hero-body {{
            background: {t['hero_body_bg']};
            backdrop-filter: blur(12px);
            -webkit-backdrop-filter: blur(12px);
            border: 1px solid {t['hero_border']};
            border-top: none;
            border-radius: 0 0 15px 15px;
            padding: 11px 14px 13px 14px;
            margin-bottom: 10px;
            color: {t['txt_sec']};
            box-shadow: 0 6px 18px rgba(15, 23, 42, 0.05);
        }}
        .v11-row-between {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
        }}
        .v11-pill {{
            font-size: 0.74rem;
            font-weight: 700;
            padding: 3px 9px;
            border-radius: 999px;
            display: inline-block;
        }}
        .v11-pill-bull {{ background: {t['bull_bg']}; color: {t['bull_txt']}; border: 1px solid {t['bull_border']}; }}
        .v11-pill-bear {{ background: {t['bear_bg']}; color: {t['bear_txt']}; border: 1px solid {t['bear_border']}; }}
        .v11-pill-warn {{ background: {t['warn_bg']}; color: {t['warn_txt']}; border: 1px solid {t['warn_border']}; }}
        .v11-pill-info {{ background: {t['accent_soft']}; color: {t['accent_txt']}; border: 1px solid {t['accent_border']}; }}

        .v11-dist {{ font-size: 0.8rem; font-weight: 700; color: {t['txt_pri']}; }}
        .v11-track-wrap {{
            position: relative;
            width: 100%;
            margin: 9px 0 6px 0;
        }}
        .v11-track {{
            width: 100%; height: 8px; background: {t['track_bg']};
            border-radius: 999px; overflow: hidden;
            box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.12);
        }}
        .v11-fill {{ height: 100%; border-radius: 999px; transition: width 0.25s ease; }}
        .v11-cursor-dot {{
            position: absolute;
            top: 50%;
            width: 13px;
            height: 13px;
            border-radius: 50%;
            background: {t['dot_bg']};
            border: 2.5px solid {t['accent']};
            box-shadow: 0 0 8px rgba(2, 132, 199, 0.55);
            transform: translate(-50%, -50%);
            transition: left 0.25s ease;
        }}
        .v11-scale {{
            display: flex; justify-content: space-between;
            font-size: 0.7rem; color: {t['txt_mut']}; margin-bottom: 8px;
        }}
        .v11-tags {{ display: flex; flex-wrap: wrap; gap: 5px; }}
        .v11-tag {{
            font-size: 0.71rem; font-weight: 600; padding: 2px 8px; border-radius: 999px;
            background: {t['accent_soft']}; color: {t['accent_txt']}; border: 1px solid {t['accent_border']};
        }}
        .v11-tag.bull {{ background: {t['bull_bg']}; color: {t['bull_txt']}; border-color: {t['bull_border']}; }}
        .v11-tag.warn {{ background: {t['warn_bg']}; color: {t['warn_txt']}; border-color: {t['warn_border']}; }}
        .v11-tag.bear {{ background: {t['bear_bg']}; color: {t['bear_txt']}; border-color: {t['bear_border']}; }}

        /* 通用高質感科技資訊卡片 */
        .v11-card {{
            background: {t['card_bg']};
            backdrop-filter: blur(12px);
            -webkit-backdrop-filter: blur(12px);
            border: 1px solid {t['card_border']};
            border-radius: 14px;
            padding: 12px 13px;
            margin-top: 8px;
            color: {t['txt_sec']};
            box-shadow: {t['card_shadow']};
        }}
        .v11-card-hdr {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            font-size: 0.82rem;
            font-weight: 800;
            color: {t['txt_pri']};
            margin-bottom: 8px;
            padding-bottom: 6px;
            border-bottom: 1px solid {t['row_sep']};
        }}
        .v11-sub-badge {{
            font-size: 0.7rem;
            font-weight: 700;
            color: {t['txt_mut']};
        }}
        .v11-stage-title {{
            font-size: 0.82rem;
            font-weight: 700;
            color: {t['txt_pri']};
            margin-bottom: 4px;
        }}
        .v11-stage-desc {{
            font-size: 0.76rem;
            color: {t['txt_sec']};
            line-height: 1.5;
            margin-bottom: 8px;
        }}

        /* 艾略特波浪三大鐵律清單與高風險警訊 */
        .v11-rule-item {{
            display: flex;
            align-items: flex-start;
            gap: 7px;
            background: {t['sub_bg']};
            border: 1px solid {t['sub_border']};
            border-radius: 9px;
            padding: 7px 9px;
            margin-bottom: 6px;
            font-size: 0.8rem;
            line-height: 1.45;
            color: {t['txt_pri']};
        }}
        .v11-rule-item:last-child {{ margin-bottom: 0; }}
        .v11-rule-ok {{ border-color: rgba(220, 38, 38, 0.42); }}
        .v11-rule-warn {{ border-color: rgba(217, 119, 6, 0.48); }}
        .v11-ext-alert {{
            background: {t['ext_bg']};
            border: 1px solid rgba(220, 38, 38, 0.48);
            border-radius: 9px;
            padding: 7px 10px;
            margin-top: 7px;
            font-size: 0.8rem;
            font-weight: 700;
            color: {t['ext_txt']};
            line-height: 1.45;
        }}

        /* 費波那契與修正波測距 2 欄卡片網格 */
        .v11-fib-grid {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 7px;
            margin-top: 4px;
        }}
        .v11-fib-cell {{
            background: {t['sub_bg']};
            border: 1px solid {t['sub_border']};
            border-radius: 10px;
            padding: 8px 9px;
        }}
        .v11-fib-lbl {{ font-size: 0.71rem; color: {t['txt_mut']}; font-weight: 600; }}
        .v11-fib-px {{ font-size: 0.96rem; font-weight: 800; color: {t['txt_pri']}; margin-top: 2px; }}
        .v11-fib-gap {{ font-size: 0.7rem; margin-top: 2px; font-weight: 700; }}

        /* 均線 × 量能 × MACD 三維度共振儀表 */
        .v11-3d-banner {{
            background: {t['banner_bg']};
            border: 1px solid {t['banner_border']};
            border-radius: 9px;
            padding: 8px 10px;
            font-size: 0.79rem;
            font-weight: 700;
            color: {t['banner_txt']};
            margin-bottom: 8px;
            line-height: 1.45;
        }}
        .v11-3d-row {{
            background: {t['sub_bg']};
            border: 1px solid {t['sub_border']};
            border-radius: 9px;
            padding: 8px 10px;
            margin-bottom: 6px;
        }}
        .v11-3d-row:last-child {{ margin-bottom: 0; }}
        .v11-3d-top {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 6px;
            margin-bottom: 4px;
        }}
        .v11-3d-name {{ font-size: 0.76rem; font-weight: 700; color: {t['txt_pri']}; }}
        .v11-3d-desc {{ font-size: 0.8rem; color: {t['txt_sec']}; line-height: 1.45; }}

        .v11-ew-note {{
            background: {t['note_bg']};
            border: 1px solid rgba(217, 119, 6, 0.48);
            border-radius: 9px;
            padding: 8px 10px;
            margin-top: 8px;
            font-size: 0.8rem;
            color: {t['note_txt']};
            line-height: 1.5;
        }}

        /* 盤口五檔量能與委買賣比 */
        .v11-io-bar {{
            display: flex; height: 9px; border-radius: 999px; overflow: hidden;
            background: {t['bar_bg']}; margin-bottom: 6px;
        }}
        .v11-io-out {{ background: linear-gradient(90deg, #EF4444, #DC2626); height: 100%; }}
        .v11-io-in {{ background: linear-gradient(90deg, #10B981, #059669); height: 100%; }}
        .v11-io-legend {{
            display: flex; justify-content: space-between;
            font-size: 0.71rem; color: {t['txt_mut']}; margin-bottom: 8px;
        }}
        .v11-dom-row {{
            display: grid; grid-template-columns: 1fr 70px 1fr; align-items: center; gap: 6px;
            font-size: 0.76rem; padding: 4px 0; border-bottom: 1px solid {t['row_sep']};
        }}
        .v11-dom-row:last-child {{ border-bottom: none; }}
        .v11-dom-bid {{ display: flex; align-items: center; justify-content: flex-end; gap: 5px; color: {t['bull_txt']}; font-weight: 600; }}
        .v11-dom-ask {{ display: flex; align-items: center; justify-content: flex-start; gap: 5px; color: {t['bear_txt']}; font-weight: 600; }}
        .v11-dom-px {{ text-align: center; font-weight: 800; color: {t['txt_pri']}; font-size: 0.8rem; }}
        .v11-bar-bg {{ width: 46px; height: 6px; background: {t['bar_bg']}; border-radius: 4px; overflow: hidden; }}
        .v11-bar-bid {{ height: 100%; background: linear-gradient(270deg, #EF4444, rgba(239,68,68,0.28)); margin-left: auto; }}
        .v11-bar-ask {{ height: 100%; background: linear-gradient(90deg, #10B981, rgba(16,185,129,0.28)); }}

        /* 逐筆／分時成交明細 */
        .v11-tick-row {{
            display: flex; justify-content: space-between; align-items: center;
            font-size: 0.75rem; padding: 5px 4px; border-bottom: 1px solid {t['row_sep']};
        }}
        .v11-tick-row:last-child {{ border-bottom: none; }}
        .v11-tick-big {{
            background: {t['warn_bg']};
            border: 1px solid rgba(217, 119, 6, 0.42);
            padding-left: 7px;
            border-radius: 5px;
        }}
        .v11-tick-tm {{ color: {t['txt_mut']}; }}
        .v11-tick-vol {{ color: {t['txt_pri']}; font-weight: 800; }}

        /* 自選股雙排緊湊卡片 */
        .v11-wl-card {{
            display: flex; align-items: center; justify-content: space-between; gap: 8px;
            background: {t['wl_bg']}; border: 1px solid {t['wl_border']}; border-radius: 13px;
            padding: 10px 12px; margin-top: 8px; margin-bottom: 4px;
            touch-action: manipulation;
            box-shadow: {t['card_shadow']};
        }}
        .v11-wl-card.active {{
            border-color: {t['accent']};
            box-shadow: 0 0 0 1.5px {t['accent_border']}, {t['card_shadow']};
        }}
        .v11-wl-left {{ min-width: 0; flex: 1.2; }}
        .v11-wl-title {{
            display: flex; align-items: baseline; gap: 6px;
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }}
        .v11-wl-name {{ font-size: 0.94rem; font-weight: 800; color: {t['txt_pri']}; overflow-wrap: anywhere; min-width: 0; overflow: hidden; text-overflow: ellipsis; }}
        .v11-wl-code {{ font-size: 0.75rem; color: {t['txt_mut']}; flex-shrink: 0; }}
        .v11-wl-status {{ font-size: 0.78rem; color: {t['txt_sec']}; overflow-wrap: anywhere; }}
        .v11-wl-spark {{ width: 74px; height: 30px; flex-shrink: 0; }}
        .v11-wl-right {{ text-align: right; flex-shrink: 0; min-width: 78px; }}
        .v11-wl-px {{ font-size: 0.96rem; font-weight: 800; color: {t['txt_pri']}; }}

        /* 族群資金熱力格 */
        .v11-sec-grid {{
            display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-top: 8px;
        }}
        .v11-sec-tile {{
            border-radius: 12px; padding: 10px 11px; border: 1px solid rgba(148, 163, 184, 0.25);
            box-shadow: 0 3px 12px rgba(15, 23, 42, 0.05);
        }}
        .v11-sec-name {{ font-size: 0.84rem; font-weight: 800; }}
        .v11-sec-pct {{ font-size: 0.98rem; font-weight: 800; margin-top: 2px; }}
        .v11-sec-meta {{ font-size: 0.7rem; margin-top: 3px; opacity: 0.88; }}

        /* 窄手機防文字截斷補強（相容 100% / 115% / 130% 縮放） */
        @media (max-width: 400px) {{
            .v11-hero-top {{ flex-wrap: wrap; }}
            .v11-hero-right {{ width: 100%; text-align: left; margin-top: 4px; }}
            .v11-fib-grid {{ grid-template-columns: 1fr; }}
            .v11-wl-spark {{ width: 56px; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _safe_segmented_control(
    label: str,
    options: Sequence[str],
    default: str,
    key: str,
) -> str:
    opts = list(options)
    if default not in opts and opts:
        default = opts[0]
    if hasattr(st, "segmented_control"):
        if key in st.session_state:
            if st.session_state[key] not in opts:
                st.session_state[key] = default
            val = st.segmented_control(
                label,
                options=opts,
                key=key,
                label_visibility="collapsed",
            )
        else:
            val = st.segmented_control(
                label,
                options=opts,
                default=default,
                key=key,
                label_visibility="collapsed",
            )
        return val if val in opts else default
    idx = opts.index(default) if default in opts else 0
    if key in st.session_state and st.session_state[key] in opts:
        return st.radio(label, options=opts, horizontal=True, key=key, label_visibility="collapsed")
    return st.radio(
        label,
        options=opts,
        index=idx,
        horizontal=True,
        key=key,
        label_visibility="collapsed",
    )


def _init_mobile_state(default_code: str, initial_watchlist: list[dict]) -> None:
    # A session opened with an older build may contain invalid codes or mismatched tickers.
    prior = st.session_state.get("mc_watchlist") or []
    valid = []
    seen = set()
    for row in prior:
        code = row.get("code") if isinstance(row, dict) else None
        if not isinstance(code, str) or not SYMBOL.fullmatch(code) or code in RESTRICTED_CODES:
            continue
        if row.get("yf_ticker") and _clean_code(row["yf_ticker"]) != code:
            continue
        if code in seen:
            continue
        seen.add(code)
        valid.append(row)
    if not valid or len(valid) != len(prior):
        st.session_state["mc_watchlist"] = valid or initial_watchlist
    selected = st.session_state.get("mc_selected_code")
    if not any(row["code"] == selected for row in st.session_state["mc_watchlist"]):
        first = st.session_state["mc_watchlist"]
        st.session_state["mc_selected_code"] = first[0]["code"] if first else default_code
        if selected is not None:
            st.session_state["mc_pending_quick_code"] = st.session_state["mc_selected_code"]
    if "mc_last_tick_str" not in st.session_state:
        st.session_state["mc_last_tick_str"] = datetime.now(TAIPEI_TZ).strftime("%H:%M:%S")
    if "mc_tick_tape" not in st.session_state:
        st.session_state["mc_tick_tape"] = {}
    if "mc_prev_lots" not in st.session_state:
        st.session_state["mc_prev_lots"] = {}


REFRESH_REVISION = "11120-r190"


def _refresh_ticks_if_due(
    fetch_fn: Callable[[list[dict]], list[dict]],
    min_interval_sec: float = 8.0,
    force: bool = False,
) -> bool:
    now_ts = time.monotonic()
    last_ts = float(st.session_state.get("mc_last_tick_pull_ts", 0.0))
    if force or (now_ts - last_ts >= min_interval_sec):
        st.session_state["mc_watchlist"] = fetch_fn(st.session_state.get("mc_watchlist", []))
        # Count the interval from request start. A 3s response must not
        # suppress the next scheduled poll 10s after this one began.
        st.session_state["mc_last_tick_pull_ts"] = now_ts
        st.session_state["mc_last_tick_str"] = datetime.now(TAIPEI_TZ).strftime("%H:%M:%S")
        return True
    return False


# ==============================================================================
# 二、 V11 強化核心引擎：三大定律（艾略特波浪）× 費波與修正測距 × 三維度共振
# ==============================================================================
def _detect_zigzag_pivots(df: pd.DataFrame, reversal_pct: float = 5.0) -> list[dict[str, Any]]:
    """以客觀百分比轉折演算法（ZigZag）提取波段高低轉折點."""
    if df is None or len(df) < 12:
        return []

    highs = pd.to_numeric(df["high"], errors="coerce").values
    lows = pd.to_numeric(df["low"], errors="coerce").values
    closes = pd.to_numeric(df["close"], errors="coerce").values
    dates = df["date"].astype(str).values
    n = len(df)
    thresh = max(1.0, float(reversal_pct)) / 100.0

    pivots: list[dict[str, Any]] = []
    trend = 0
    ext_idx = 0
    ext_price = float(closes[0])

    for i in range(1, n):
        hi = float(highs[i]) if np.isfinite(highs[i]) else float(closes[i])
        lo = float(lows[i]) if np.isfinite(lows[i]) else float(closes[i])
        if hi <= 0 or lo <= 0:
            continue

        if trend == 0:
            if hi >= ext_price * (1.0 + thresh):
                pivots.append({"idx": ext_idx, "date": dates[ext_idx], "price": float(lows[ext_idx]), "kind": "L"})
                trend = 1
                ext_idx, ext_price = i, hi
            elif lo <= ext_price * (1.0 - thresh):
                pivots.append({"idx": ext_idx, "date": dates[ext_idx], "price": float(highs[ext_idx]), "kind": "H"})
                trend = -1
                ext_idx, ext_price = i, lo
        elif trend == 1:
            if hi > ext_price:
                ext_idx, ext_price = i, hi
            elif lo <= ext_price * (1.0 - thresh):
                pivots.append({"idx": ext_idx, "date": dates[ext_idx], "price": ext_price, "kind": "H"})
                trend = -1
                ext_idx, ext_price = i, lo
        else:
            if lo < ext_price:
                ext_idx, ext_price = i, lo
            elif hi >= ext_price * (1.0 + thresh):
                pivots.append({"idx": ext_idx, "date": dates[ext_idx], "price": ext_price, "kind": "L"})
                trend = 1
                ext_idx, ext_price = i, hi

    if trend != 0:
        pivots.append(
            {
                "idx": ext_idx,
                "date": dates[ext_idx],
                "price": ext_price,
                "kind": "H" if trend == 1 else "L",
                "is_provisional": True,
            }
        )

    if pivots and pivots[-1]["idx"] < n - 1:
        last_kind = pivots[-1]["kind"]
        pivots.append(
            {
                "idx": n - 1,
                "date": dates[-1],
                "price": float(closes[-1]),
                "kind": "L" if last_kind == "H" else "H",
                "is_provisional": True,
            }
        )

    return pivots


def _segment_avg_volume(df: pd.DataFrame, idx_start: int, idx_end: int) -> float | None:
    """計算指定波段區間之平均成交量（用於檢驗第 3 浪最大量能與第 5 浪／B 浪量價背離）."""
    vol_col = "volume_lots" if "volume_lots" in df.columns else ("volume" if "volume" in df.columns else None)
    if not vol_col:
        return None
    s = max(0, min(idx_start, idx_end))
    e = min(len(df) - 1, max(idx_start, idx_end))
    seg = pd.to_numeric(df[vol_col].iloc[s : e + 1], errors="coerce").dropna()
    return float(seg.mean()) if len(seg) > 0 else None


def _evaluate_3d_indicators(
    df: pd.DataFrame,
    wave_vol_note: str = "",
) -> dict[str, Any]:
    """均線（MA）× 量能（Volume）× MACD 三維度交叉校驗引擎."""
    last = df.iloc[-1]
    close = float(last["close"])

    # 1. 均線結構 (MA5 / MA20 / MA60)
    ma5 = float(last["ma5"]) if ("ma5" in df.columns and pd.notna(last["ma5"])) else None
    ma20 = float(last["ma20"]) if ("ma20" in df.columns and pd.notna(last["ma20"])) else None
    ma60 = float(last["ma60"]) if ("ma60" in df.columns and pd.notna(last["ma60"])) else None

    if ma5 is not None and ma20 is not None and ma60 is not None:
        ma20_gap = ((close - ma20) / max(ma20, 0.01)) * 100.0
        if close > ma5 > ma20 > ma60:
            ma_state, ma_tone = "多頭排列", "bull"
            ma_detail = f"價 {close:.1f} > 5MA({ma5:.1f}) > 20MA({ma20:.1f}) > 60MA({ma60:.1f})｜月線乖離 {ma20_gap:+.1f}%"
        elif close >= ma20:
            ma_state, ma_tone = "站穩月線", "bull"
            ma_detail = f"現價站於 20MA({ma20:.1f}) 上方（乖離 {ma20_gap:+.1f}%），短中線具支撐"
        elif close < ma5 < ma20 < ma60:
            ma_state, ma_tone = "空頭蓋頭", "bear"
            ma_detail = f"價 {close:.1f} < 5MA({ma5:.1f}) < 20MA({ma20:.1f}) < 60MA({ma60:.1f})｜月線乖離 {ma20_gap:+.1f}%"
        else:
            ma_state, ma_tone = "月線反壓", "warn"
            ma_detail = f"位於 20MA({ma20:.1f}) 下方整理（乖離 {ma20_gap:+.1f}%），待帶量站回"
    elif ma20 is not None:
        if close >= ma20:
            ma_state, ma_tone, ma_detail = "站上月線", "bull", f"現價高於 20MA({ma20:.1f})，季線暖機中"
        else:
            ma_state, ma_tone, ma_detail = "月線下方", "bear", f"現價低於 20MA({ma20:.1f})，提防修正延續"
    else:
        ma_state, ma_tone, ma_detail = "★待核對", "warn", "均線歷史樣本不足"

    # 2. 量能結構 (5D / 20D 均量比 + 波段量能特徵)
    vol_col = "volume_lots" if "volume_lots" in df.columns else ("volume" if "volume" in df.columns else None)
    if vol_col and len(df) >= 20:
        vols = pd.to_numeric(df[vol_col], errors="coerce").fillna(0.0)
        v5 = float(vols.tail(5).mean())
        v20 = float(vols.tail(20).mean())
        v_ratio = (v5 / v20) if v20 > 0 else 1.0
        extra_v = f"｜{wave_vol_note}" if wave_vol_note else ""
        if v_ratio >= 1.2:
            vol_state, vol_tone = f"量能增溫 {v_ratio:.2f}x", "bull"
            vol_detail = f"5D 均量高於 20D 均量 20% 以上，資金活絡{extra_v}"
        elif v_ratio <= 0.78:
            vol_state, vol_tone = f"量縮整理 {v_ratio:.2f}x", "warn"
            vol_detail = f"量能萎縮：回測屬惜售、反彈須防無量假反彈{extra_v}"
        else:
            vol_state, vol_tone = f"量能溫和 {v_ratio:.2f}x", "info"
            vol_detail = f"5D 與 20D 均量平衡，籌碼換手穩定{extra_v}"
    else:
        vol_state, vol_tone, vol_detail = "★待核對", "warn", "成交量序列不足"

    # 3. MACD 動能與頂底背離偵測
    top_div_flag = False
    bot_div_flag = False
    if "osc" in df.columns and df["osc"].notna().sum() >= 15:
        osc_s = pd.to_numeric(df["osc"], errors="coerce").dropna()
        osc_now = float(osc_s.iloc[-1])
        osc_prev = float(osc_s.iloc[-2]) if len(osc_s) >= 2 else osc_now
        dif_now = float(df["dif"].iloc[-1]) if ("dif" in df.columns and pd.notna(df["dif"].iloc[-1])) else None

        div_note = ""
        if len(df) >= 25:
            rec_hi = float(df["high"].tail(10).max())
            prev_hi = float(df["high"].iloc[-25:-10].max())
            rec_osc_hi = float(df["osc"].tail(10).max())
            prev_osc_hi = float(df["osc"].iloc[-25:-10].max())
            rec_lo = float(df["low"].tail(10).min())
            prev_lo = float(df["low"].iloc[-25:-10].min())
            rec_osc_lo = float(df["osc"].tail(10).min())
            prev_osc_lo = float(df["osc"].iloc[-25:-10].min())

            if rec_hi > prev_hi * 1.005 and rec_osc_hi < prev_osc_hi * 0.85:
                top_div_flag = True
                div_note = "｜⚠️ 高檔頂背離警訊（推動末段反轉徵兆）"
            elif rec_lo < prev_lo * 0.995 and rec_osc_lo > prev_osc_lo * 0.85 and prev_osc_lo < 0:
                bot_div_flag = True
                div_note = "｜💡 低檔底背離跡象（修正尾聲止跌訊號）"

        dif_txt = f"DIF {dif_now:+.2f}、" if dif_now is not None else ""
        if osc_now > 0 and osc_now >= osc_prev:
            macd_state, macd_tone = "紅柱擴大", ("warn" if top_div_flag else "bull")
            macd_detail = f"{dif_txt}OSC {osc_now:+.2f} 翻揚，多方動能延續{div_note}"
        elif osc_now > 0:
            macd_state, macd_tone = "紅柱收斂", "warn"
            macd_detail = f"{dif_txt}OSC {osc_now:+.2f} 動能趨緩，防浪 4 回檔或高檔震盪{div_note}"
        elif osc_now < 0 and osc_now > osc_prev:
            macd_state, macd_tone = "綠柱收斂", ("info" if bot_div_flag else "warn")
            macd_detail = f"{dif_txt}OSC {osc_now:+.2f} 跌勢收斂，觀察止跌確認{div_note}"
        else:
            macd_state, macd_tone = "綠柱擴大", "bear"
            macd_detail = f"{dif_txt}OSC {osc_now:+.2f} 空方動能增強，嚴禁接刀{div_note}"
    else:
        macd_state, macd_tone, macd_detail = "★待核對", "warn", "MACD 資料不足"

    return {
        "ma": {"state": ma_state, "tone": ma_tone, "detail": ma_detail},
        "volume": {"state": vol_state, "tone": vol_tone, "detail": vol_detail},
        "macd": {"state": macd_state, "tone": macd_tone, "detail": macd_detail},
        "top_divergence": top_div_flag,
        "bottom_divergence": bot_div_flag,
    }


def analyze_elliott_wave_v11(
    history_df: pd.DataFrame | None,
    reversal_pct: float = 5.0,
) -> dict[str, Any]:
    """V11 強化引擎：艾略特波浪三大鐵律 × 延伸／末段警戒 × 費波與修正測距 × 三維度共振."""
    if history_df is None or history_df.empty or len(history_df) < 25:
        return {
            "has_data": False,
            "reason": "★待核對：歷史日線未滿 25 根，不足以建立有效艾略特波浪與費波測距結構。",
        }

    df = history_df.copy()
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["high"] = pd.to_numeric(df["high"], errors="coerce").fillna(df["close"])
    df["low"] = pd.to_numeric(df["low"], errors="coerce").fillna(df["close"])
    df["open"] = pd.to_numeric(df["open"], errors="coerce").fillna(df["close"])
    df = df.dropna(subset=["close"])
    df = df[df["close"] > 0].tail(120).reset_index(drop=True)
    if len(df) < 25:
        return {
            "has_data": False,
            "reason": "★待核對：有效歷史日線未滿 25 根，暫停波浪劃分。",
        }

    pivots = _detect_zigzag_pivots(df, reversal_pct=reversal_pct)
    last_close = float(df["close"].iloc[-1])

    if len(pivots) < 4:
        cross_pre = _evaluate_3d_indicators(df)
        return {
            "has_data": False,
            "reason": f"★待核對：在 {reversal_pct:.1f}% 轉折門檻下僅偵測到 {len(pivots)} 個轉折點，建議切換短波 3.5% 觀察。",
            "cross_check": cross_pre,
        }

    labeled_pivots: list[dict[str, Any]] = []
    cardinal_rules: list[tuple[str, bool]] = []
    fib_targets: list[dict[str, Any]] = []
    extension_alert: str = ""
    wave_vol_note: str = ""

    def _mk_fib(label: str, price: float, role: str) -> dict[str, Any]:
        px = round(max(0.01, float(price)), 2)
        gap_pct = round(((px - last_close) / max(last_close, 0.01)) * 100.0, 2)
        # R11.3：波浪算出的「防守／防線」只是結構參考，不是停損；停損以主結論卡的主防守價為準
        role = "參考線（非停損）" if role == "防守" else role
        label = label.replace("防線", "參考線")
        return {"label": label, "price": px, "gap_pct": gap_pct, "role": role}

    matched_6 = False
    if len(pivots) >= 6:
        w = pivots[-6:]
        kinds6 = [p["kind"] for p in w]

        # (A) 多頭 5 浪推動波（L-H-L-H-L-H）：多頭三大鐵律 + 延伸浪 + 第 5 浪反轉警戒
        if kinds6 == ["L", "H", "L", "H", "L", "H"]:
            p0, p1, p2, p3, p4, p5 = [p["price"] for p in w]
            len1 = p1 - p0
            len3 = p3 - p2
            len5 = p5 - p4
            r1 = p2 > p0
            r2 = len3 >= min(len1, len5) and len3 > 0 and p3 > p1
            r3 = p4 > p1
            if r1 and r2 and len1 > 0:
                matched_6 = True
                for pt, lb in zip(w, ["0", "1", "2", "3", "4", "5"]):
                    labeled_pivots.append({**pt, "wave_label": lb})

                w2_ret = ((p1 - p2) / len1) * 100.0
                w3_ext = len3 / len1
                w4_ret = ((p3 - p4) / max(len3, 0.01)) * 100.0
                w5_vs_w1 = len5 / len1
                w1_to_w3 = max(p3 - p0, 0.01)
                total_span = max(p5 - p0, 0.01)

                # 波段量能校驗：比較第 3 浪主升均量 vs 第 5 浪末段均量
                v_w3 = _segment_avg_volume(df, w[2]["idx"], w[3]["idx"])
                v_w5 = _segment_avg_volume(df, w[4]["idx"], w[5]["idx"])
                if v_w3 and v_w5:
                    if v_w5 < v_w3 * 0.85:
                        wave_vol_note = "浪 5 均量低於浪 3（量價背離警示）"
                    elif v_w5 > v_w3 * 1.15:
                        wave_vol_note = "浪 5 爆量延伸（防高檔過熱反轉）"
                    else:
                        wave_vol_note = "浪 3～浪 5 量能維持高檔換手"

                cardinal_rules = [
                    (
                        f"多頭鐵律 1（浪 2 不破浪 1 起點）：回撤 {w2_ret:.1f}%（常態 38.2%～78.6%），低點 {p2:.1f} > 起點 {p0:.1f}",
                        r1,
                    ),
                    (
                        f"多頭鐵律 2（浪 3 非最短且過浪 1 高）：浪 3 為浪 1 之 {w3_ext:.2f}×（{'主升延伸成立' if w3_ext >= 1.618 else '標準推進'}）",
                        r2,
                    ),
                    (
                        f"多頭鐵律 3（浪 4 不重疊浪 1 頂）：浪 4 回檔浪 3 之 {w4_ret:.1f}%，低點 {p4:.1f} {'未重疊' if r3 else '微幅重疊'} {p1:.1f}",
                        r3,
                    ),
                ]

                # 條件式第 5 浪費波滿足點 + 回檔支撐（依浪 3 是否達 1.618×浪 1 分流）
                if w3_ext >= 1.618:
                    w5_t1_lbl, w5_t1_px = "浪 5 = 1.000×浪 1 滿足", p4 + len1 * 1.000
                    w5_t2_lbl, w5_t2_px = "浪 5 = 1.618×浪 1 延伸", p4 + len1 * 1.618
                else:
                    w5_t1_lbl, w5_t1_px = "浪 5 = 0.618×(浪1~3)", p4 + w1_to_w3 * 0.618
                    w5_t2_lbl, w5_t2_px = "浪 5 = 1.000×(浪1~3)", p4 + w1_to_w3 * 1.000

                fib_targets = [
                    _mk_fib(w5_t1_lbl, w5_t1_px, "滿足點"),
                    _mk_fib(w5_t2_lbl, w5_t2_px, "延伸目標"),
                    _mk_fib("0.382 回檔第一支撐", p5 - total_span * 0.382, "支撐"),
                    _mk_fib("0.618 黃金分割防線", p5 - total_span * 0.618, "防守"),
                ]

                if len5 > len3 or w5_vs_w1 >= 1.618:
                    extension_alert = (
                        f"⚠️ 末段延伸高檔反轉警戒：第 5 浪幅度達浪 1 之 {w5_vs_w1:.2f}×，已進入末段高乖離延伸區；"
                        f"前段漲幅愈陡峭、後續 A-B-C 修正力道愈猛烈，嚴禁追高並應嚴守防守線。"
                    )
                elif w3_ext >= 1.618:
                    extension_alert = (
                        f"📌 主升延伸浪特徵：第 3 浪已達浪 1 之 {w3_ext:.2f}× 強勢延伸，進入第 5 浪後宜留意動能鈍化與獲利保護。"
                    )

                wave_type = "多頭推動 1-2-3-4-5"
                wave_stage = "第 5 浪末段（高檔防 A 浪修正）"
                wave_tone = "warn" if (len5 > len3 or w5_vs_w1 >= 1.618) else "bull"
                primary_read = (
                    f"完成 5 浪多頭推進輪廓（{p0:.1f} → {p5:.1f}），浪 2 回撤 {w2_ret:.1f}%、浪 4 回撤 {w4_ret:.1f}%。"
                    f"末段應優先檢核量能與 MACD 頂背離，切忌高檔追單。"
                )
                alt_read = (
                    f"若放量續創高且均線發散，當前可能屬第 3 浪內部延伸子浪；若帶量跌破浪 4 低點 {p4:.1f}，則確認進入 A-B-C 修正循環。"
                )

        # (B) 空頭 5 浪下跌推動波（H-L-H-L-H-L）：空頭三大鐵律
        elif kinds6 == ["H", "L", "H", "L", "H", "L"]:
            p0, p1, p2, p3, p4, p5 = [p["price"] for p in w]
            d1 = p0 - p1
            d3 = p2 - p3
            d5 = p4 - p5
            br1 = p2 < p0                                    # 空頭鐵律 1：浪 2 反彈不超過浪 1 起點
            br2 = d3 >= min(d1, d5) and d3 > 0 and p3 < p1   # 空頭鐵律 2：浪 3 非最短且破浪 1 低點
            br3 = p4 < p1                                    # 空頭鐵律 3：浪 4 反彈高點不重疊浪 1 低點
            if br1 and br2 and d1 > 0:
                matched_6 = True
                for pt, lb in zip(w, ["0", "1", "2", "3", "4", "5"]):
                    labeled_pivots.append({**pt, "wave_label": lb})

                b2_ret = ((p2 - p1) / d1) * 100.0
                b3_ext = d3 / d1
                tot_drop = max(p0 - p5, 0.01)

                v_w3 = _segment_avg_volume(df, w[2]["idx"], w[3]["idx"])
                v_w5 = _segment_avg_volume(df, w[4]["idx"], w[5]["idx"])
                if v_w3 and v_w5 and v_w5 < v_w3 * 0.85:
                    wave_vol_note = "空頭浪 5 量能遞減（賣壓初見緩和跡象）"

                cardinal_rules = [
                    (f"空頭鐵律 1（浪 2 反彈小於浪 1）：反彈 {b2_ret:.1f}%，高點 {p2:.1f} < 起點 {p0:.1f}", br1),
                    (f"空頭鐵律 2（浪 3 非最短跌浪）：浪 3 跌幅為浪 1 之 {b3_ext:.2f}× 且破前低 {p1:.1f}", br2),
                    (f"空頭鐵律 3（浪 4 不重疊浪 1 低）：浪 4 高點 {p4:.1f} {'低於' if br3 else '重疊'} 浪 1 低點 {p1:.1f}", br3),
                ]
                fib_targets = [
                    _mk_fib("浪 4 前高（反彈第一壓）", p4, "壓力"),
                    _mk_fib("0.382 跌深反彈目標", p5 + tot_drop * 0.382, "反彈測距"),
                    _mk_fib("0.500 中軸反壓", p5 + tot_drop * 0.500, "壓力"),
                    _mk_fib("浪 5 低點（破底防線）", p5, "防守"),
                ]
                extension_alert = (
                    "🛡️ 空頭 5 浪結構防禦提示：目前處於下跌推動結構尾段，系統嚴守不做空與不接急跌刀原則；"
                    "須待帶量站回月線且 MACD 底背離確認，方可視為修正反彈波啟動。"
                )
                wave_type = "空頭推動 1-2-3-4-5"
                wave_stage = "下跌第 5 浪末段（現金防禦・等止跌）"
                wave_tone = "bear"
                primary_read = (
                    f"走勢呈現 5 浪下跌推動（{p0:.1f} → {p5:.1f}），浪 3 跌幅達浪 1 之 {b3_ext:.2f}×。"
                    f"短線維持高現金防禦水位，觀察低檔量縮與底背離是否浮現。"
                )
                alt_read = (
                    f"若止跌並帶量站回浪 4 高點 {p4:.1f}，有望展開三波反彈修正；若再帶量破低 {p5:.1f}，則跌勢延長。"
                )

    # (C) 若非 6 點完整 5 浪，檢核最近 4 轉折（修正波 A-B-C 或 推動初段 1-2-3）
    if not matched_6:
        w4 = pivots[-4:]
        kinds4 = [p["kind"] for p in w4]

        if kinds4 == ["H", "L", "H", "L"]:
            p0, pA, pB, pC = [p["price"] for p in w4]
            a_drop = max(p0 - pA, 0.01)
            b_ret_pct = ((pB - pA) / a_drop) * 100.0
            c_mult = (pB - pC) / a_drop
            c_below_a = pC < pA
            expanded_flat = pB > p0
            for pt, lb in zip(w4, ["0", "A", "B", "C"]):
                labeled_pivots.append({**pt, "wave_label": lb})

            v_a = _segment_avg_volume(df, w4[0]["idx"], w4[1]["idx"])
            v_b = _segment_avg_volume(df, w4[1]["idx"], w4[2]["idx"])
            if v_a and v_b and v_b < v_a * 0.9:
                wave_vol_note = "B 浪反彈量能小於 A 浪（提防假反彈陷阱）"

            b_rule_txt = (
                f"擴大平台修正：B 浪達 A 浪 {b_ret_pct:.1f}%（突破起點 {p0:.1f} 後反轉，常落於 127.2%～138.2%）"
                if expanded_flat
                else f"B 浪反彈測距：反彈至 {pB:.1f}，收復 A 浪 {b_ret_pct:.1f}%（常態 38.2%～78.6%）"
            )
            cardinal_rules = [
                (f"修正律 1（A 浪初跌基準）：高點 {p0:.1f} 修正至 {pA:.1f}（幅 {-(a_drop/max(p0,0.01))*100:.1f}%）", True),
                (f"修正律 2（{b_rule_txt}）", (38.2 <= b_ret_pct <= 78.6) and (not expanded_flat)),
                (
                    f"修正律 3（C 浪延續／轉折）：目前 C 浪達 A 浪 {c_mult:.2f}×（{'已破 A 浪低點' if c_below_a else '暫守 A 浪前低'}）",
                    not c_below_a,
                ),
            ]
            if c_mult > 1.0:
                fib_targets = [
                    _mk_fib("B 浪反彈頸線（翻多確認）", pB, "壓力"),
                    _mk_fib("A 浪前低（反壓檢視）", pA, "壓力"),
                    _mk_fib("C = 1.382×A 延伸測距", pB - a_drop * 1.382, "測距"),
                    _mk_fib("C = 1.618×A 極限測距", pB - a_drop * 1.618, "警戒"),
                ]
            else:
                fib_targets = [
                    _mk_fib("B 浪反彈頸線（翻多確認）", pB, "壓力"),
                    _mk_fib("A 浪前低（破底防線）", pA, "防守"),
                    _mk_fib("C = 0.618×A 淺測距", pB - a_drop * 0.618, "測距"),
                    _mk_fib("C = 1.000×A 等幅測距", pB - a_drop * 1.000, "測距"),
                ]

            if c_below_a or c_mult >= 0.95:
                extension_alert = (
                    "🛡️ C 浪修正風險提醒：波浪 C 常見等幅（1.0×A）甚至延伸至 1.382×～1.618×A；"
                    "此時最高紀律為保留防禦現金，靜待帶量站回月線再行評估。"
                )

            wave_type = "擴大修正波 A-B-C" if expanded_flat else "修正波 A-B-C"
            wave_stage = "C 浪測底段（保留現金・等止跌）" if c_below_a else "A-B 後整理（觀察延續或築底）"
            wave_tone = "bear" if c_below_a else "warn"
            primary_read = (
                f"呈現「A 浪初跌（{p0:.1f}→{pA:.1f}）→ B 浪反彈（{pB:.1f}）→ C 浪觀察（{pC:.1f}）」三波修正結構；"
                f"未站回月線與 B 浪頸線前不猜底接刀。"
            )
            alt_read = (
                f"若帶量站穩 B 浪高點 {pB:.1f} 且 MACD 翻紅，修正可能提前結束；若續破 {pA:.1f}，則留意 1.0×A～1.618×A 測距。"
            )
        else:
            p0, p1, p2, p3 = [p["price"] for p in w4]
            leg1 = max(abs(p1 - p0), 0.01)
            ret2_pct = ((p1 - p2) / leg1) * 100.0 if p1 > p0 else 0.0
            higher_high = p3 > p1
            higher_low = p2 > p0

            if higher_low and higher_high:
                for pt, lb in zip(w4, ["0", "1", "2", "3"]):
                    labeled_pivots.append({**pt, "wave_label": lb})
                w3_ext = (p3 - p2) / leg1

                v_w1 = _segment_avg_volume(df, w4[0]["idx"], w4[1]["idx"])
                v_w3 = _segment_avg_volume(df, w4[2]["idx"], w4[3]["idx"])
                if v_w1 and v_w3 and v_w3 >= v_w1 * 1.1:
                    wave_vol_note = "浪 3 均量高於浪 1（主升量能確認）"

                cardinal_rules = [
                    (f"多頭鐵律 1（浪 2 守起點）：浪 2 回撤 {ret2_pct:.1f}%（常態 38.2%～78.6%），低點 {p2:.1f} > 起點 {p0:.1f}", True),
                    (f"多頭鐵律 2（浪 3 主升推進）：突破浪 1 高點 {p1:.1f}，已達浪 1 之 {w3_ext:.2f}×", w3_ext >= 1.0),
                    (f"多頭鐵律 3（浪 4 預警底線）：後續拉回不可有效跌破浪 1 高點 {p1:.1f}", last_close >= p1),
                ]
                fib_targets = [
                    _mk_fib("浪 1 頸線（不可重疊防線）", p1, "防守"),
                    _mk_fib("0.382 浪 4 常見回測位", p3 - (p3 - p2) * 0.382, "支撐"),
                    _mk_fib("1.618×浪 1 主升滿足點", p2 + leg1 * 1.618, "滿足點"),
                    _mk_fib("2.618×浪 1 強勢延伸", p2 + leg1 * 2.618, "延伸目標"),
                ]
                if w3_ext >= 1.618:
                    extension_alert = (
                        f"🚀 主升延伸波偵測：第 3 浪已達浪 1 之 {w3_ext:.2f}×，趨勢動能強勁；"
                        f"勿追高乖離，拉回測 0.236～0.382 支撐且守住 {p1:.1f} 較具風報比。"
                    )
                wave_type = "多頭推動中 1-2-3"
                wave_stage = "第 3 浪主升段（順勢追蹤量價）"
                wave_tone = "bull"
                primary_read = (
                    f"低點墊高且突破前高（{p0:.1f}→{p1:.1f}→{p2:.1f}→{p3:.1f}），具備第 3 浪主升雛形；"
                    f"以浪 1 頸線 {p1:.1f} 作為結構不可重疊防線。"
                )
                alt_read = (
                    "若突破前高後隨即量縮跌破頸線，須防範為大型修正中的不規則 B 浪反彈。"
                )
            else:
                for pt, lb in zip(w4, ["0", "A", "B", "B'"]):
                    labeled_pivots.append({**pt, "wave_label": lb})
                hi_box = max(p1, p3)
                lo_box = min(p0, p2)
                span_box = max(hi_box - lo_box, 0.01)
                cardinal_rules = [
                    (f"結構檢核 1（前高壓制）：反彈高點 {p3:.1f} 受制於前高 {p1:.1f}", not higher_high),
                    (f"結構檢核 2（下檔支撐）：低點 {p2:.1f} 對照前低 {p0:.1f}", higher_low),
                    ("結構檢核 3（區間表態）：待帶量突破箱頂或跌破箱底再定方向", False),
                ]
                fib_targets = [
                    _mk_fib("箱型上緣（轉強確認）", hi_box, "壓力"),
                    _mk_fib("0.382 區間上軸", hi_box - span_box * 0.382, "壓力"),
                    _mk_fib("0.618 偏弱警戒位", hi_box - span_box * 0.618, "防守"),
                    _mk_fib("箱型下緣（破底防線）", lo_box, "防守"),
                ]
                wave_type = "區間修正／反彈波"
                wave_stage = "箱型收斂整理（等待表態）"
                wave_tone = "warn"
                primary_read = (
                    f"高低點尚未展開明確 5 波單邊推進，偏向修正反彈與區間拉鋸；"
                    f"以箱頂 {hi_box:.1f} 與箱底 {lo_box:.1f} 為後續延續或轉折分水嶺。"
                )
                alt_read = (
                    "不同級別下可視為第 4 浪收斂整理或下跌中繼 B 浪，區間中段宜減少動作。"
                )

    # 三維度交叉校驗（納入波段量能備註）
    cross = _evaluate_3d_indicators(df, wave_vol_note=wave_vol_note)
    bull_votes = sum(1 for k in ("ma", "volume", "macd") if cross[k]["tone"] == "bull")
    bear_votes = sum(1 for k in ("ma", "volume", "macd") if cross[k]["tone"] == "bear")

    if cross["top_divergence"] and wave_tone in ("bull", "warn"):
        resonance_score = "⚠️ 高檔背離警戒"
        resonance_text = "⚠️ 波浪高檔且 MACD 出現頂背離警訊：嚴禁追高，優先執行移動防守保護。"
    elif wave_tone == "bull" and bull_votes >= 2:
        resonance_score = f"{bull_votes}/3 偏多共振"
        resonance_text = f"✅ 三維度確認（{bull_votes}/3 偏多）：波浪推動與均線／量能／MACD 同向共振（結構描述，不是進場訊號；能否新增部位以主結論為準）。"
    elif wave_tone == "bear" and bear_votes >= 2:
        resonance_score = f"{bear_votes}/3 偏空共振"
        resonance_text = f"🔻 三維度警示（{bear_votes}/3 偏空）：修正／空頭浪與均線 MACD 同步偏弱，保留防禦現金、嚴禁接刀。"
    else:
        resonance_score = f"多 {bull_votes} / 空 {bear_votes} 分歧"
        resonance_text = "⚖️ 波浪型態與客觀三指標出現分歧或整理：以主結論卡（月線規則與主防守價）為準。"

    return {
        "has_data": True,
        "reversal_pct": reversal_pct,
        "df": df,
        "last_close": last_close,
        "pivots": pivots,
        "labeled_pivots": labeled_pivots,
        "wave_type": wave_type,
        "wave_stage": wave_stage,
        "wave_tone": wave_tone,
        "primary_read": primary_read,
        "alt_read": alt_read,
        "extension_alert": extension_alert,
        "cardinal_rules": cardinal_rules,
        "fib_targets": fib_targets,
        "cross_check": cross,
        "resonance_score": resonance_score,
        "resonance_text": resonance_text,
    }


def _render_elliott_wave_chart(ew_res: dict[str, Any]) -> None:
    """繪製動態艾略特波浪＋費波那契與修正波測距互動圖表（手機觸控優化）."""
    if not ew_res.get("has_data"):
        return

    df = ew_res["df"]
    lp = ew_res["labeled_pivots"]
    tone = ew_res["wave_tone"]

    if not HAS_PLOTLY:
        st.line_chart(df.set_index("date")[["close"]], height=240)
        return

    fig = go.Figure()
    fig.add_trace(
        go.Candlestick(
            x=df["date"],
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            name="日K",
            increasing_line_color=COLOR_UP,
            increasing_fillcolor=COLOR_UP,
            decreasing_line_color=COLOR_DOWN,
            decreasing_fillcolor=COLOR_DOWN,
            opacity=0.72,
            showlegend=False,
        )
    )

    all_piv = ew_res["pivots"]
    fig.add_trace(
        go.Scatter(
            x=[p["date"] for p in all_piv],
            y=[p["price"] for p in all_piv],
            mode="lines",
            line=dict(color="rgba(148,163,184,0.38)", width=1.2, dash="dot"),
            hoverinfo="skip",
            showlegend=False,
        )
    )

    # V11.3 費波那契黃金區間半透明色帶（0.382 ~ 0.618 或前兩條關鍵測距）
    fib_list = ew_res.get("fib_targets", [])
    z_382 = next((x["price"] for x in fib_list if "0.382" in x["label"] or "0.618×A" in x["label"]), None)
    z_618 = next((x["price"] for x in fib_list if "0.618" in x["label"] and x["price"] != z_382), None)
    if z_382 and z_618 and abs(z_382 - z_618) > 0:
        fig.add_hrect(
            y0=min(z_382, z_618),
            y1=max(z_382, z_618),
            fillcolor="rgba(245, 158, 11, 0.09)",
            line_width=0,
        )

    is_dark = _is_dark_theme()
    fib_palette = ["#F59E0B", "#38BDF8", "#A78BFA"] if is_dark else ["#D97706", "#0284C7", "#7C3AED"]
    for idx, f_item in enumerate(fib_list[:3]):
        c_hex = fib_palette[idx % len(fib_palette)]
        short_lbl = f_item["label"].split("（")[0]
        fig.add_hline(
            y=f_item["price"],
            line_dash="dot",
            line_color=c_hex,
            line_width=1.2,
            annotation_text=f"{short_lbl} {f_item['price']:.1f}",
            annotation_position="top left" if idx % 2 == 0 else "bottom left",
            annotation_font_color=c_hex,
            annotation_font_size=10,
        )

    if is_dark:
        wave_color = "#F59E0B" if tone == "warn" else ("#38BDF8" if tone == "bull" else "#C084FC")
        mk_fill, txt_col = "#0B1120", "#FEF08A"
        p_bg, pl_bg, gr_col, f_col = "#0B1120", "#0B1120", "#1E293B", "#E5E7EB"
    else:
        wave_color = "#D97706" if tone == "warn" else ("#0284C7" if tone == "bull" else "#7C3AED")
        mk_fill, txt_col = "#FFFFFF", "#0F172A"
        p_bg, pl_bg, gr_col, f_col = "#FFFFFF", "#F8FAFC", "#E2E8F0", "#1E293B"

    fig.add_trace(
        go.Scatter(
            x=[p["date"] for p in lp],
            y=[p["price"] for p in lp],
            mode="lines+markers+text",
            line=dict(color=wave_color, width=2.6),
            marker=dict(size=9, color=mk_fill, line=dict(color=wave_color, width=2.2)),
            text=[f"<b>{p['wave_label']}</b>" for p in lp],
            textposition=["top center" if p["kind"] == "H" else "bottom center" for p in lp],
            textfont=dict(color=txt_col, size=12),
            name="艾略特波浪",
            showlegend=False,
        )
    )

    fig.update_layout(
        height=315,
        margin=dict(l=4, r=4, t=12, b=8),
        paper_bgcolor=p_bg,
        plot_bgcolor=pl_bg,
        font=dict(color=f_col, size=11),
        xaxis_rangeslider_visible=False,
        hovermode="x unified",
    )
    fig.update_xaxes(type="category", nticks=5, showgrid=True, gridcolor=gr_col)
    fig.update_yaxes(showgrid=True, gridcolor=gr_col, side="right")

    st.plotly_chart(
        fig,
        use_container_width=True,
        config={"displayModeBar": False, "scrollZoom": False},
    )


def _render_elliott_wave_cards(ew_res: dict[str, Any]) -> None:
    """渲染手機潔淨三卡：三大鐵律 ＋ 費波與修正波測距 ＋ 均線×量能×MACD 三維度."""
    tone = ew_res["wave_tone"]
    pill_cls = "v11-pill-bull" if tone == "bull" else ("v11-pill-bear" if tone == "bear" else "v11-pill-warn")

    # 卡片 1：艾略特波浪三大鐵律檢核
    rules_html = "".join(
        f'<div class="v11-rule-item {"v11-rule-ok" if ok else "v11-rule-warn"}">'
        f'  <span>{"✅" if ok else "⚠️"}</span>'
        f'  <span>{txt}</span>'
        f'</div>'
        for txt, ok in ew_res["cardinal_rules"]
    )
    ext_html = (
        f'<div class="v11-ext-alert">{ew_res["extension_alert"]}</div>'
        if ew_res.get("extension_alert")
        else ""
    )
    st.markdown(
        f'<div class="v11-card">'
        f'  <div class="v11-card-hdr">'
        f'    <span>🌊 艾略特波浪三大鐵律</span>'
        f'    <span class="v11-pill {pill_cls}">{ew_res["wave_type"]}</span>'
        f'  </div>'
        f'  <div class="v11-stage-title">位階：{ew_res["wave_stage"]}</div>'
        f'  <div class="v11-stage-desc">{ew_res["primary_read"]}</div>'
        f'  {rules_html}'
        f'  {ext_html}'
        f'</div>',
        unsafe_allow_html=True,
    )

    # 卡片 2：費波那契與修正波測距
    fib_cells = []
    for f_it in ew_res["fib_targets"]:
        gp = float(f_it["gap_pct"])
        _dk = _is_dark_theme()
        g_color = ("#FCA5A5" if _dk else "#B91C1C") if gp > 0 else (("#6EE7B7" if _dk else "#047857") if gp < 0 else "#475569")
        g_sign = "+" if gp > 0 else ""
        fib_cells.append(
            f'<div class="v11-fib-cell">'
            f'  <div class="v11-fib-lbl">{f_it["label"]}</div>'
            f'  <div class="v11-fib-px">{f_it["price"]:,.2f}</div>'
            f'  <div class="v11-fib-gap" style="color:{g_color};">距現價 {g_sign}{gp:.2f}% · {f_it["role"]}</div>'
            f'</div>'
        )
    st.markdown(
        f'<div class="v11-card">'
        f'  <div class="v11-card-hdr">'
        f'    <span>📐 費波那契與修正波測距</span>'
        f'    <span class="v11-sub-badge">基準價 {ew_res["last_close"]:,.2f}</span>'
        f'  </div>'
        f'  <div class="v11-fib-grid">{"".join(fib_cells)}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # 卡片 3：均線 × 量能 × MACD 三維度共振校驗
    cross = ew_res["cross_check"]

    def _pcls(t: str) -> str:
        if t == "bull":
            return "v11-pill-bull"
        if t == "bear":
            return "v11-pill-bear"
        if t == "warn":
            return "v11-pill-warn"
        return "v11-pill-info"

    st.markdown(
        f'<div class="v11-card">'
        f'  <div class="v11-card-hdr">'
        f'    <span>🎯 均線 × 量能 × MACD 三維度</span>'
        f'    <span class="v11-pill v11-pill-info">{ew_res["resonance_score"]}</span>'
        f'  </div>'
        f'  <div class="v11-3d-banner">{ew_res["resonance_text"]}</div>'
        f'  <div class="v11-3d-row">'
        f'    <div class="v11-3d-top">'
        f'      <span class="v11-3d-name">1. 均線結構 (5 / 20 / 60MA)</span>'
        f'      <span class="v11-pill {_pcls(cross["ma"]["tone"])}">{cross["ma"]["state"]}</span>'
        f'    </div>'
        f'    <div class="v11-3d-desc">{cross["ma"]["detail"]}</div>'
        f'  </div>'
        f'  <div class="v11-3d-row">'
        f'    <div class="v11-3d-top">'
        f'      <span class="v11-3d-name">2. 成交量能 (5D / 20D 均量比)</span>'
        f'      <span class="v11-pill {_pcls(cross["volume"]["tone"])}">{cross["volume"]["state"]}</span>'
        f'    </div>'
        f'    <div class="v11-3d-desc">{cross["volume"]["detail"]}</div>'
        f'  </div>'
        f'  <div class="v11-3d-row">'
        f'    <div class="v11-3d-top">'
        f'      <span class="v11-3d-name">3. MACD 動能與頂底背離</span>'
        f'      <span class="v11-pill {_pcls(cross["macd"]["tone"])}">{cross["macd"]["state"]}</span>'
        f'    </div>'
        f'    <div class="v11-3d-desc">{cross["macd"]["detail"]}</div>'
        f'  </div>'
        f'  <div class="v11-ew-note">'
        f'    <b>🧭 備選數法</b>：{ew_res["alt_read"]}<br>'
        f'    <b>⚠️ 客觀防呆</b>：波浪起點與子浪劃分具主觀性，請切換靈敏度對照並以均線、量能、MACD 與防守線為準。'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_elliott_wave_panel(
    history_df: pd.DataFrame | None,
    key_prefix: str = "v11_ew",
    include_chart: bool = True,
) -> None:
    """對外獨立技能元件：供標準台美股／期貨診斷頁與行動決策室共用之 V11 波浪三維度分析."""
    inject_mobile_v11_css()
    sens_label = _safe_segmented_control(
        "波浪轉折靈敏度",
        options=["短波 3.5%", "標準 5.0%", "大波 7.5%"],
        default="標準 5.0%",
        key=f"{key_prefix}_sens",
    )
    rev_pct = {"短波 3.5%": 3.5, "標準 5.0%": 5.0, "大波 7.5%": 7.5}.get(sens_label, 5.0)

    ew_res = analyze_elliott_wave_v11(history_df, reversal_pct=rev_pct)
    if not ew_res.get("has_data"):
        st.info(ew_res.get("reason", "★待核對：歷史日線資料不足。"))
        return

    if include_chart:
        from desk_ui import synchronized_frame, render
        frame, note = synchronized_frame(history_df, None, datetime.now(TAIPEI_TZ), "")
        render(frame, ew_res, note, key_prefix+"_turns", name="波浪結構", symbol="", mode="wave")
        with st.expander("展開費波測距與原始圖層"):
            _render_elliott_wave_chart(ew_res)
    _render_elliott_wave_cards(ew_res)


# ==============================================================================
# 三、 行動視覺元件（防線雷達 / 主副雙層圖 / 盤口五檔 / 逐筆大單 / 自選卡 / 族群熱力）
# ==============================================================================
def _render_hero_radar_card(
    symbol_info: dict,
    defense_price: float | None,
    target_price: float | None,
    updated_at: str,
    status_label: str = "",
    is_live_auto: bool = False,
    main_verdict: dict | None = None,
) -> None:
    code = str(symbol_info.get("code", "")).removesuffix(".TWO").removesuffix(".TW").strip()
    name = escape(str(symbol_info.get("name", code)))
    live_price = symbol_info.get("price")
    pct = symbol_info.get("pct_change")
    tags = list(symbol_info.get("tags", []))

    if code in ISOLATED_CODES:
        st.markdown(
            f'<div class="v11-ban-alert">🚫 {escape(_policy.blocked_text(code))}</div>',
            unsafe_allow_html=True,
        )
    elif code in _policy.CONVERTIBLE:
        st.markdown(
            f'<div class="v11-ban-alert">★待核對：{escape(_policy.convertible_text(code))}</div>',
            unsafe_allow_html=True,
        )
    elif code == "00631L":
        tags = ["💎槓桿 ETF"] + [t for t in tags if "00631L" not in t]

    if live_price is None or float(live_price) <= 0:
        px_str, pct_cls, pct_str = "★待核對", "v11-fl", "★待核對"
    else:
        px_str = f"{float(live_price):,.2f}"
        if pct is None:
            pct_cls, pct_str = "v11-fl", "★待核對"
        else:
            pf = float(pct)
            pct_cls = "v11-up" if pf > 0 else ("v11-dn" if pf < 0 else "v11-fl")
            pct_str = f"+{pf:.2f}%" if pf > 0 else f"{pf:.2f}%"

    def_str = f"{defense_price:,.1f}" if defense_price and defense_price > 0 else "★待核對"
    tgt_str = f"{target_price:,.1f}" if target_price and target_price > 0 else "★待核對"

    if live_price and float(live_price) > 0 and defense_price and defense_price > 0:
        lp = float(live_price)
        dp = float(defense_price)
        tp = float(target_price) if (target_price and target_price > dp) else round(dp * 1.12, 1)
        dist_pct = ((lp - dp) / dp) * 100.0
        prog = max(0.0, min(100.0, ((lp - dp) / max(tp - dp, 0.01)) * 100.0))

        if lp < dp:
            bias_txt, bias_cls, bar_col = "跌破防線·偏空警戒", "v11-pill-bear", COLOR_DOWN
            dist_txt, lead_tag = f"低於防線 {dist_pct:.2f}%", ("跌破防線警戒", "bear")
        elif dist_pct <= 1.8:
            bias_txt, bias_cls, bar_col = "貼近防線·觀察守穩", "v11-pill-warn", COLOR_DEFENSE
            dist_txt, lead_tag = f"距防線 +{dist_pct:.2f}%", ("逼近防守支撐", "warn")
        elif main_verdict and main_verdict.get("tone") != "ok":
            # R11.3：主結論不是「符合」時，不再寫「偏多結構」，避免與「不新增部位」打架
            bias_txt, bias_cls, bar_col = "防線之上·" + str(main_verdict.get("title", "先觀望")).split("：")[0], "v11-pill-warn", COLOR_DEFENSE
            dist_txt, lead_tag = f"距防線 +{dist_pct:.2f}%", ("仍以主結論為準", "warn")
        else:
            bias_txt, bias_cls, bar_col = "防線之上·偏多結構", "v11-pill-bull", COLOR_UP
            dist_txt, lead_tag = f"距防線 +{dist_pct:.2f}%", ("站穩防線上方", "bull")
        if main_verdict is not None:   # 自選卡的防線標籤是用舊算法算的，主結論在時不重複顯示
            tags = [t for t in tags if "防線" not in t and "防守" not in t]
        pos_txt = f"區間位階 {prog:.0f}%"
    else:
        bias_txt, bias_cls, bar_col = "防線待核對", "v11-pill-warn", COLOR_DEFENSE
        dist_txt, prog, lead_tag, pos_txt = "★待核對", 0.0, ("資料待核對", "warn"), "區間位階 ★待核對"

    tag_pairs: list[tuple[str, str]] = [lead_tag]
    for tg in tags[:3]:
        if tg == lead_tag[0]:
            continue
        if any(k in tg for k in ("連買", "買超", "大戶", "站穩", "多頭", "溢價", "+")):
            tag_pairs.append((tg, "bull"))
        elif any(k in tg for k in ("防守", "警戒", "禁加碼", "整理")):
            tag_pairs.append((tg, "warn"))
        elif any(k in tg for k in ("賣超", "調節", "破")):
            tag_pairs.append((tg, "bear"))
        else:
            tag_pairs.append((tg, ""))

    tags_html = "".join(f'<span class="v11-tag {c}">{escape(str(t))}</span>' for t, c in tag_pairs[:4])
    sub_st = escape(str(status_label or "行情待核對"))
    pulse_cls = "v11-pulse-dot" if is_live_auto and "盤中即時撮合" in sub_st else "v11-pulse-idle"
    dot_left = max(3.0, min(97.0, prog))
    st.markdown(
        f'<div class="v11-hero-top">'
        f'  <div>'
        f'    <div class="v11-hero-name">{name} ({code})</div>'
        f'  </div>'
        f'  <div class="v11-hero-right">'
        f'    <span class="v11-price">{px_str}</span>'
        f'    <span class="v11-pct {pct_cls}">{pct_str}</span>'
        f'  </div>'
        f'  <div class="v11-hero-sub"><span><span class="{pulse_cls}"></span>介面更新 {escape(str(updated_at))}</span>'
        f'    <span>{sub_st}</span></div>'
        f'</div>'
        f'<div class="v11-hero-body">'
        f'  <div class="v11-row-between">'
        f'    <span class="v11-pill {bias_cls}">{bias_txt}</span>'
        f'    <span class="v11-dist">{dist_txt}</span>'
        f'  </div>'
        f'  <div class="v11-track-wrap">'
        f'    <div class="v11-track"><div class="v11-fill" style="width:{prog:.1f}%; background:{bar_col};"></div></div>'
        f'    <div class="v11-cursor-dot" style="left:{dot_left:.1f}%; border-color:{bar_col};"></div>'
        f'  </div>'
        f'  <div class="v11-scale">'
        f'    <span>防線 {def_str}</span>'
        f'    <span>{pos_txt}</span>'
        f'    <span>上緣 {tgt_str}</span>'
        f'  </div>'
        f'  <div class="v11-tags">{tags_html}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _live_price_for_last_bar(history_df, twse_live):
    """只在「今天有實際成交」且「報價日等於最後一根日 K」時，才可用即時價覆蓋最後一根。

    參考價（買一、賣一、昨收）不是成交；報價日與最後一根不同日時，覆蓋會改寫前一交易日的 K 棒。
    """
    if not isinstance(twse_live, dict) or twse_live.get("is_trading") is not True:
        return None
    try:
        if isinstance(twse_live.get("match_price"), bool):
            return None
        px = float(twse_live.get("match_price") or 0.0)
        if not np.isfinite(px) or px <= 0:
            return None
        hi_raw, lo_raw = twse_live.get("high"), twse_live.get("low")
        if hi_raw is not None or lo_raw is not None:
            if isinstance(hi_raw, bool) or isinstance(lo_raw, bool):
                return None
            hi = float(hi_raw) if hi_raw is not None else None
            lo = float(lo_raw) if lo_raw is not None else None
            if hi is not None and (not np.isfinite(hi) or hi <= 0):
                return None
            if lo is not None and (not np.isfinite(lo) or lo <= 0):
                return None
            if hi is not None and lo is not None and hi < lo:
                return None
            if hi is not None and px > hi:
                return None
            if lo is not None and px < lo:
                return None
        quote_day = datetime.strptime(str(twse_live.get("date_str") or "").strip(), "%Y%m%d").date()
        if quote_day.strftime("%Y%m%d") != twse_live.get("date_str"):
            return None
        raw = history_df["date"].iloc[-1]
        if isinstance(raw, str):
            last_day = datetime.strptime(raw.strip(), "%y/%m/%d").date()
        else:
            last_day = pd.Timestamp(raw).date()
    except (TypeError, ValueError, KeyError, IndexError, AttributeError):
        return None
    return px if quote_day == last_day else None


def _render_aligned_chip_chart(
    history_df: pd.DataFrame | None,
    defense_price: float | None,
    live_price: float | None,
    key_prefix: str = "v11_chart",
) -> None:
    if history_df is None or history_df.empty:
        st.info("★待核對：暫無足夠歷史日線資料可供繪製主副圖。")
        return

    metric_options = {
        "成交張數動能": "volume_lots",
        "價量淨流估計": "signed_flow_lots",
        "MACD 動能柱": "osc",
    }
    valid_metrics = {k: v for k, v in metric_options.items() if v in history_df.columns}
    if not valid_metrics:
        st.info("★待核對：副圖欄位尚未就緒。")
        return

    sub_metric = _safe_segmented_control(
        "副圖指標",
        options=list(valid_metrics.keys()),
        default=list(valid_metrics.keys())[0],
        key=f"{key_prefix}_sub",
    )

    plot_df = history_df.tail(45).copy()
    if live_price is not None and float(live_price) > 0 and len(plot_df) > 0:
        lp = float(live_price)
        plot_df.iloc[-1, plot_df.columns.get_loc("close")] = lp
        plot_df.iloc[-1, plot_df.columns.get_loc("high")] = max(float(plot_df.iloc[-1]["high"]), lp)
        plot_df.iloc[-1, plot_df.columns.get_loc("low")] = min(float(plot_df.iloc[-1]["low"]), lp)

    col_name = valid_metrics[sub_metric]

    if not HAS_PLOTLY:
        st.line_chart(plot_df.set_index("date")[["close"]], height=200)
        st.bar_chart(plot_df.set_index("date")[[col_name]], height=130)
        return

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.05,
        row_heights=[0.64, 0.36],
    )

    fig.add_trace(
        go.Candlestick(
            x=plot_df["date"],
            open=plot_df["open"],
            high=plot_df["high"],
            low=plot_df["low"],
            close=plot_df["close"],
            name="日K",
            increasing_line_color=COLOR_UP,
            increasing_fillcolor=COLOR_UP,
            decreasing_line_color=COLOR_DOWN,
            decreasing_fillcolor=COLOR_DOWN,
            showlegend=False,
        ),
        row=1,
        col=1,
    )

    is_dark = _is_dark_theme()
    ma5_col = "#38BDF8" if is_dark else "#0284C7"
    ma20_col = "#C084FC" if is_dark else "#7C3AED"
    def_col = COLOR_DEFENSE if is_dark else "#D97706"
    p_bg = "#0B1120" if is_dark else "#FFFFFF"
    pl_bg = "#0B1120" if is_dark else "#F8FAFC"
    gr_col = "#1E293B" if is_dark else "#E2E8F0"
    f_col = "#E5E7EB" if is_dark else "#1E293B"

    if "ma5" in plot_df.columns and plot_df["ma5"].notna().sum() >= 3:
        fig.add_trace(
            go.Scatter(
                x=plot_df["date"], y=plot_df["ma5"], mode="lines", name="5MA",
                line=dict(color=ma5_col, width=1.35), showlegend=False,
            ),
            row=1, col=1,
        )
    if "ma20" in plot_df.columns and plot_df["ma20"].notna().sum() >= 3:
        fig.add_trace(
            go.Scatter(
                x=plot_df["date"], y=plot_df["ma20"], mode="lines", name="20MA",
                line=dict(color=ma20_col, width=1.45), showlegend=False,
            ),
            row=1, col=1,
        )
    if defense_price and defense_price > 0:
        fig.add_hline(
            y=float(defense_price),
            line_dash="dash",
            line_color=def_col,
            line_width=1.4,
            annotation_text=f"防守線 {float(defense_price):.1f}",
            annotation_position="top left",
            annotation_font_color=def_col,
            annotation_font_size=10,
            row=1,
            col=1,
        )

    vals = plot_df[col_name]  # 指標暖機期保留缺值，避免顯示成零。
    if col_name == "volume_lots":
        colors = [
            COLOR_UP if float(c) >= float(o) else COLOR_DOWN
            for o, c in zip(plot_df["open"], plot_df["close"])
        ]
    else:
        colors = [COLOR_UP if v >= 0 else COLOR_DOWN for v in vals]

    fig.add_trace(
        go.Bar(x=plot_df["date"], y=vals, name=sub_metric, marker_color=colors, showlegend=False),
        row=2,
        col=1,
    )

    fig.update_layout(
        height=355,
        margin=dict(l=4, r=4, t=10, b=8),
        paper_bgcolor=p_bg,
        plot_bgcolor=pl_bg,
        font=dict(color=f_col, size=11),
        xaxis_rangeslider_visible=False,
        hovermode="x unified",
    )
    fig.update_xaxes(type="category", nticks=5, showgrid=True, gridcolor=gr_col, tickfont=dict(color=f_col), row=1, col=1)
    fig.update_xaxes(type="category", nticks=5, showgrid=True, gridcolor=gr_col, tickfont=dict(color=f_col), row=2, col=1)
    fig.update_yaxes(showgrid=True, gridcolor=gr_col, side="right", tickfont=dict(color=f_col), row=1, col=1)
    fig.update_yaxes(showgrid=True, gridcolor=gr_col, side="right", tickfont=dict(color=f_col), row=2, col=1)

    st.plotly_chart(
        fig,
        use_container_width=True,
        theme=None,
        config={"displayModeBar": False, "scrollZoom": False},
    )


def _render_orderbook_depth(bids: list[tuple[float, int]], asks: list[tuple[float, int]]) -> None:
    clean_b = [(float(px), int(v)) for px, v in (bids or []) if px and float(px) > 0]
    clean_a = [(float(px), int(v)) for px, v in (asks or []) if px and float(px) > 0]
    if not clean_b and not clean_a:
        # R11.4：盤中拿不到五檔多半是證交所限流或連線失敗，不能寫成「非盤中時段」
        why = "目前非盤中撮合時段或交易所尚未揭露五檔掛單"
        try:
            from market_live import MIS_GATE, clock, is_open
            if is_open(clock()):
                g = MIS_GATE.state()
                why = (f"證交所限流冷卻中（約 {g['cool_left']} 秒後重試），暫時拿不到五檔" if g.get("cooling")
                       else "盤中，但這一輪沒有從證交所取得五檔（連線失敗或限流），下一輪自動重試")
        except Exception:
            pass
        st.markdown(
            '<div class="v11-card">'
            '  <div class="v11-card-hdr"><span>📊 盤口五檔量能與委買賣比</span><span class="v11-sub-badge">★待核對</span></div>'
            f'  <div class="v11-stage-desc" style="margin-bottom:0;">{why}（不捏造虛擬盤口）。</div>'
            '</div>',
            unsafe_allow_html=True,
        )
        return

    b_sum = sum(v for _, v in clean_b)
    a_sum = sum(v for _, v in clean_a)
    tot = max(b_sum + a_sum, 1)
    has_vol = (b_sum + a_sum) > 0  # v11.9.4：只有價格、沒有張數時不判斷買賣強弱
    b_pct = round((b_sum / tot) * 100.0, 1) if has_vol else 50.0
    a_pct = round(100.0 - b_pct, 1)
    max_v = max([v for _, v in clean_b] + [v for _, v in clean_a] + [1])

    rows = []
    for px, vol in reversed(clean_a[:5]):
        wp = max(5.0, (vol / max_v) * 100.0)
        rows.append(
            f'<div class="v11-dom-row">'
            f'  <div class="v11-dom-bid"></div>'
            f'  <div class="v11-dom-px" style="color:{"#6EE7B7" if _is_dark_theme() else "#059669"};">{px:.2f}</div>'
            f'  <div class="v11-dom-ask"><div class="v11-bar-bg"><div class="v11-bar-ask" style="width:{wp:.0f}%;"></div></div><span>{vol:,}</span></div>'
            f'</div>'
        )
    for px, vol in clean_b[:5]:
        wp = max(5.0, (vol / max_v) * 100.0)
        rows.append(
            f'<div class="v11-dom-row">'
            f'  <div class="v11-dom-bid"><span>{vol:,}</span><div class="v11-bar-bg"><div class="v11-bar-bid" style="width:{wp:.0f}%;"></div></div></div>'
            f'  <div class="v11-dom-px" style="color:{"#FCA5A5" if _is_dark_theme() else "#DC2626"};">{px:.2f}</div>'
            f'  <div class="v11-dom-ask"></div>'
            f'</div>'
        )

    st.markdown(
        f'<div class="v11-card">'
        f'  <div class="v11-card-hdr"><span>📊 盤口五檔量能與委買賣比</span>'
        + (
            '<span class="v11-sub-badge">量能待核對</span>'
            if not has_vol
            else f'<span class="v11-pill v11-pill-bull">買盤強勢 {b_pct:.1f}%</span>'
            if b_pct >= 65.0
            else (
                f'<span class="v11-pill v11-pill-bear">賣壓偏重 {a_pct:.1f}%</span>'
                if a_pct >= 65.0
                else f'<span class="v11-sub-badge">買 {b_pct:.1f}% / 賣 {a_pct:.1f}%</span>'
            )
        )
        + f'</div>'
        f'  <div class="v11-io-bar"><div class="v11-io-out" style="width:{b_pct:.1f}%;"></div><div class="v11-io-in" style="width:{a_pct:.1f}%;"></div></div>'
        f'  <div class="v11-io-legend"><span>委買合計 {b_sum:,} 張</span><span>委賣合計 {a_sum:,} 張</span></div>'
        f'  {"".join(rows)}'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_tick_tape(ticks: list[dict], big_lot_threshold: int = 50, key_prefix: str = "v11_tape") -> None:
    only_big = st.toggle(f"只看大量區間（累計 >= {big_lot_threshold} 張）", value=False, key=f"{key_prefix}_big")
    filtered = [t for t in (ticks or []) if (not only_big) or int(t.get("vol", 0)) >= big_lot_threshold]

    rows = []
    for t in filtered[:15]:
        vol = int(t.get("vol", 0))
        px = float(t.get("price", 0.0))
        side = str(t.get("side", "中性"))
        tm = str(t.get("time", "--:--"))
        is_big = vol >= big_lot_threshold
        _dk = _is_dark_theme()
        col = ("#FCA5A5" if _dk else "#DC2626") if ("外" in side or "買" in side) else (("#6EE7B7" if _dk else "#059669") if ("內" in side or "賣" in side) else ("#E2E8F0" if _dk else "#334155"))
        rows.append(
            f'<div class="v11-tick-row {"v11-tick-big" if is_big else ""}">'
            f'  <span class="v11-tick-tm">{tm}</span>'
            f'  <span style="color:{col}; font-weight:700;">{px:.2f} ({side}{" · 大量" if is_big else ""})</span>'
            f'  <span class="v11-tick-vol">{vol:,} 張</span>'
            f'</div>'
        )

    body = "".join(rows) if rows else '<div class="v11-stage-desc" style="margin-bottom:0;">尚無符合門檻的區間量價紀錄。</div>'
    st.markdown(
        f'<div class="v11-card">'
        f'  <div class="v11-card-hdr"><span>⚡ 分時量價</span><span class="v11-sub-badge">大量區間 ≥ {big_lot_threshold} 張</span></div>'
        f'  {body}'
        f'</div>',
        unsafe_allow_html=True,
    )


def _build_sparkline_svg(prices: list[float], pct_change: float | None) -> str:
    clean = [float(p) for p in (prices or []) if p is not None and float(p) > 0]
    if len(clean) < 2:
        return '<div class="v11-wl-spark" style="display:flex;align-items:center;justify-content:center;color:#64748B;font-size:0.66rem;">★待核對</div>'
    pf = float(pct_change) if pct_change is not None else 0.0
    stroke = COLOR_UP if pf > 0 else (COLOR_DOWN if pf < 0 else COLOR_FLAT)
    w, h, pad = 74, 30, 3
    lo, hi = min(clean), max(clean)
    span = hi - lo if hi > lo else 1.0
    pts = [
        f"{pad + (i / (len(clean) - 1)) * (w - 2 * pad):.1f},"
        f"{h - pad - ((v - lo) / span) * (h - 2 * pad):.1f}"
        for i, v in enumerate(clean)
    ]
    return (
        f'<svg class="v11-wl-spark" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">'
        f'<polyline class="lm-draw" pathLength="1" points="{" ".join(pts)}" stroke="{stroke}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />'
        f"</svg>"
    )


def _render_watchlist_cards(watchlist: list[dict], selected_code: str, key_prefix: str = "v11_wl") -> str | None:
    from market_screener_v1110 import filter_rows_by_ma60

    flt = _safe_segmented_control("篩選", ["全部", "偏多結構", "防守警戒", "站上季線", "跌破季線"], "全部", f"{key_prefix}_flt")
    rows = list(watchlist)
    if flt == "偏多結構":
        rows = [r for r in rows if any(k in t for t in r.get("tags", []) for k in ("站穩", "偏多", "多頭", "+"))]
    elif flt == "防守警戒":
        rows = [r for r in rows if any(k in t for t in r.get("tags", []) for k in ("防守", "警戒", "破"))]
    elif flt in ("站上季線", "跌破季線"):
        rows = filter_rows_by_ma60(rows, flt)

    if not rows:
        st.caption("目前篩選條件下無符合之標的。")
        return None

    picked = None
    for r in rows:
        c = str(r.get("code", ""))
        nm = str(r.get("name", c))
        px = r.get("price")
        pct = r.get("pct_change")
        if px is None or float(px) <= 0:
            px_s, pc_cls, pc_s = "★待核對", "v11-fl", "★待核對"
        else:
            px_s = f"{float(px):,.2f}"
            if pct is None:
                pc_cls, pc_s = "v11-fl", "★待核對"
            else:
                pf = float(pct)
                pc_cls = "v11-up" if pf > 0 else ("v11-dn" if pf < 0 else "v11-fl")
                pc_s = f"+{pf:.2f}%" if pf > 0 else f"{pf:.2f}%"

        tags_html = ""
        for tg in r.get("tags", [])[:3]:
            tcls = "warn" if any(k in tg for k in ("防守", "警戒", "禁加碼", "跌破季線")) else ("bull" if any(k in tg for k in ("站穩", "多頭", "站上季線", "+")) else "")
            tags_html += f'<span class="v11-tag {tcls}">{escape(str(tg))}</span>'

        if px_s != "★待核對":
            from desk_ui import motion as live_motion
            px_s = live_motion.live_value(st.session_state, f"wl_{key_prefix}_{c}", px_s)
        st.markdown(
            f'<div class="v11-wl-card {"active" if c == selected_code else ""}">'
            f'  <div class="v11-wl-left">'
            f'    <div class="v11-wl-title" title="{escape(str(nm))} ({c})"><span class="v11-wl-name">{escape(str(nm))}</span><span class="v11-wl-code">{c}</span></div>'
            f'    <div class="v11-wl-status">{escape(str(r.get("status_label") or "行情待核對"))}</div>'
            f'    <div class="v11-tags" style="margin-top:4px;">{tags_html}</div>'
            f'  </div>'
            f'  {_build_sparkline_svg(r.get("spark_prices", []), pct)}'
            f'  <div class="v11-wl-right">'
            f'    <div class="v11-wl-px">{px_s}</div>'
            f'    <span class="v11-pct {pc_cls}" style="margin-top:3px; margin-left:0;">{pc_s}</span>'
            f'  </div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        btn_lbl = f"{'✅ 檢視中：' if c == selected_code else '📲 切換查看 '}{c} {nm}"
        if st.button(btn_lbl, key=f"{key_prefix}_pick_{c}", use_container_width=True):
            picked = c
    return picked


def _render_sector_heatmap(sectors: list[dict]) -> None:
    if not sectors:
        st.info("★待核對：暫無族群熱力資料。")
        return
    is_dark = _is_dark_theme()
    tiles = []
    for s in sectors:
        pct = s.get("pct_change")
        if is_dark:
            txt_nm, txt_pct, txt_meta, bdr = "#F8FAFC", "#FFFFFF", "rgba(255,255,255,0.88)", "rgba(255,255,255,0.12)"
            if pct is None:
                bg, ps = "rgba(51,65,85,0.65)", "★待核對"
            else:
                pf = float(pct)
                bg = (
                    "rgba(220,38,38,0.75)" if pf >= 1.5 else
                    "rgba(239,68,68,0.44)" if pf > 0 else
                    "rgba(5,150,105,0.75)" if pf <= -1.5 else
                    "rgba(16,185,129,0.44)" if pf < 0 else
                    "rgba(71,85,105,0.55)"
                )
                ps = f"+{pf:.2f}%" if pf > 0 else f"{pf:.2f}%"
        else:
            # 亮白高質感科技熱力格：極淨白微漸層＋語意左光條＋高對比數字（陽光下極清晰）
            txt_nm, txt_meta = "#0F172A", "#475569"
            if pct is None:
                bg, bdr, txt_pct, ps = "#F8FAFC", "#CBD5E1", "#64748B", "★待核對"
            else:
                pf = float(pct)
                if pf >= 1.5:
                    bg, bdr, txt_pct = "linear-gradient(135deg, #FFF1F2, #FFE4E6)", "#FCA5A5", "#DC2626"
                elif pf > 0:
                    bg, bdr, txt_pct = "linear-gradient(135deg, #FFFFFF, #FFF1F2)", "#FECACA", "#DC2626"
                elif pf <= -1.5:
                    bg, bdr, txt_pct = "linear-gradient(135deg, #ECFDF5, #D1FAE5)", "#6EE7B7", "#059669"
                elif pf < 0:
                    bg, bdr, txt_pct = "linear-gradient(135deg, #FFFFFF, #ECFDF5)", "#A7F3D0", "#059669"
                else:
                    bg, bdr, txt_pct = "#FFFFFF", "#CBD5E1", "#475569"
                ps = f"+{pf:.2f}%" if pf > 0 else f"{pf:.2f}%"

        tiles.append(
            f'<div class="v11-sec-tile" style="background:{bg}; border-color:{bdr};">'
            f'  <div class="v11-sec-name" style="color:{txt_nm};">{s.get("name", "")}</div>'
            f'  <div class="v11-sec-pct" style="color:{txt_pct};">{ps}</div>'
            f'  <div class="v11-sec-meta" style="color:{txt_meta};">{s.get("flow_tag", "")} · {s.get("leader", "")}</div>'
            f'</div>'
        )
    st.markdown(f'<div class="v11-sec-grid">{"".join(tiles)}</div>', unsafe_allow_html=True)


# ==============================================================================
# 四、 即時與盤後真實資料管線（TWSE T86 / yfinance 日線與 .TWO 備援）
# ==============================================================================
def _clean_code(ticker: str) -> str:
    text = str(ticker or "").strip().upper()
    return text.rsplit(".", 1)[0] if text.endswith((".TW", ".TWO")) else text


def _validate_switch_code(raw_input: str, current_code: str) -> tuple[str | None, str | None]:
    """Validate manual ticker input before mutating state, watchlist, or triggering fetches."""
    cleaned = _clean_code(raw_input)
    if not cleaned:
        return None, (
            f"請輸入有效的台股代號（例如 2330、0050、2887Z1）；目前仍檢視 {current_code}。"
        )
    if not SYMBOL.fullmatch(cleaned):
        return None, (
            "代號格式無效（請輸入 4～6 碼數字，可接合法英數尾碼，如 2330、0050、2887Z1）；"
            f"目前仍檢視 {current_code}。"
        )
    if cleaned in RESTRICTED_CODES:
        return None, (
            f"代號「{cleaned}」已下市，無法查詢即時行情；目前仍檢視 {current_code}。"
        )
    return cleaned, None


def _to_yf_ticker(code: str, stock_names: dict[str, str]) -> str:
    code = code.strip().upper()
    c = _clean_code(code)
    if code.endswith((".TW", ".TWO")):
        return code
    if f"{c}.TWO" in stock_names:
        return f"{c}.TWO"
    if f"{c}.TW" in stock_names:
        return f"{c}.TW"
    return f"{c}.TW" if c and c[0].isdigit() else c


@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_twse_t86_latest_map() -> tuple[dict[str, dict[str, float]], str]:
    from chip_views import latest
    day, records = latest(datetime.now(TAIPEI_TZ).date(), "T86")
    if not day:
        return {}, "★待核對"
    return {
        c: {"foreign_lots": r["外陸資"] / 1000, "trust_lots": r["投信"] / 1000,
            "dealer_lots": r["自營商"] / 1000, "total_lots": r["三大法人"] / 1000}
        for c, r in records.items() if c not in RESTRICTED_CODES
    }, day.strftime("%Y/%m/%d")


def _download_symbol_history_raw(yf_ticker: str) -> tuple[str, pd.DataFrame | None]:
    candidates = [yf_ticker]
    if yf_ticker.upper().endswith(".TW"):
        candidates.append(yf_ticker[:-3] + ".TWO")
    for sym in candidates:
        try:
            hist = yf.Ticker(sym).history(period="6mo", auto_adjust=False, timeout=4)
            if hist is not None and not hist.empty and len(hist) >= 10:
                return sym, hist
        except Exception:
            continue
    return yf_ticker, None


@st.cache_data(ttl=240, show_spinner=False)
def _load_symbol_history_pack(yf_ticker: str) -> dict[str, Any]:
    resolved, hist = _download_symbol_history_raw(yf_ticker)
    empty = {
        "df": None, "defense_price": None, "target_price": None,
        "spark": [], "prev_close": None, "last_close": None, "resolved_ticker": resolved,
    }
    if hist is None or hist.empty or len(hist) < 10:
        return empty
    try:
        h = hist.copy()
        if isinstance(h.columns, pd.MultiIndex):
            h.columns = h.columns.get_level_values(0)
        from stock_analysis_v117 import _wilder, checked_daily_frame, momentum_series
        official = False
        if (resolved.endswith(".TW") and isinstance(h.index, pd.DatetimeIndex)
                and h.index.is_monotonic_increasing and h.index.is_unique
                and "Close" in h and pd.isna(h["Close"].iloc[-1])):
            from desk_ui.reader import verified_bar
            from market_live import repair_daily
            now_tw = datetime.now(TAIPEI_TZ)
            stamp = h.index[-1]
            day = (stamp.tz_convert(TAIPEI_TZ) if stamp.tzinfo else stamp).date()
            if day < now_tw.date() or (day == now_tw.date() and now_tw.hour >= 14):
                fixed = repair_daily(h, resolved)
                if fixed is not h:
                    h, official = fixed, True
                else:
                    bar = verified_bar(_clean_code(resolved), day, h.iloc[-1])
                    if bar:
                        for field, value in bar.items():
                            h.loc[stamp, field] = value
                        official = True
        df = checked_daily_frame(h)
        if df is None or len(df) < 10:
            return empty

        for n in (5, 20, 60):
            df[f"ma{n}"] = df["Close"].rolling(n).mean()

        hl = df["High"] - df["Low"]
        hc = (df["High"] - df["Close"].shift()).abs()
        lc = (df["Low"] - df["Close"].shift()).abs()
        tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
        df["atr14"] = pd.Series(_wilder(tr.tolist(), 14, start=1), index=df.index, dtype=float)
        _, dif, macd, osc = momentum_series(df["Close"].astype(float).tolist())
        for key, values in (("dif", dif), ("macd", macd), ("osc", osc)):
            df[key] = pd.Series(values, index=df.index, dtype=float)

        df["volume_lots"] = (df["Volume"] / 1000.0).round(0)
        day_range = (df["High"] - df["Low"]).replace(0, np.nan)
        clv = (((df["Close"] - df["Low"]) - (df["High"] - df["Close"])) / day_range).fillna(0.0)
        df["signed_flow_lots"] = (clv * df["volume_lots"]).round(0)

        out_df = pd.DataFrame(
            {
                "date": [idx.strftime("%y/%m/%d") for idx in df.index],
                "open": df["Open"].values,
                "high": df["High"].values,
                "low": df["Low"].values,
                "close": df["Close"].values,
                "ma5": df["ma5"].values,
                "ma20": df["ma20"].values,
                "ma60": df["ma60"].values,
                "volume_lots": df["volume_lots"].values,
                "signed_flow_lots": df["signed_flow_lots"].values,
                "dif": df["dif"].values,
                "macd": df["macd"].values,
                "osc": df["osc"].values,
            }
        )

        last_close = float(df["Close"].iloc[-1])
        prev_close = float(df["Close"].iloc[-2]) if len(df) >= 2 else last_close
        ma20_val = float(df["ma20"].iloc[-1]) if pd.notna(df["ma20"].iloc[-1]) else last_close * 0.96
        atr_val = float(df["atr14"].iloc[-1]) if pd.notna(df["atr14"].iloc[-1]) else last_close * 0.025
        atr_floor = max(0.01, last_close - 2.0 * atr_val)

        defense_price = round(min(ma20_val, atr_floor) if ma20_val > last_close else max(ma20_val, atr_floor), 2)
        recent_high = float(df["High"].tail(30).max())
        target_price = round(max(recent_high, defense_price * 1.08), 2)
        spark = [round(float(x), 2) for x in df["Close"].tail(12).tolist()]

        return {
            "df": out_df,
            "official_close": official,
            "defense_price": defense_price,
            "target_price": target_price,
            "spark": spark,
            "prev_close": prev_close,
            "last_close": last_close,
            "ma5": float(df["ma5"].iloc[-1]) if pd.notna(df["ma5"].iloc[-1]) else None,
            "ma20": ma20_val,
            "ma60": float(df["ma60"].iloc[-1]) if ("ma60" in df.columns and pd.notna(df["ma60"].iloc[-1])) else None,
            "resolved_ticker": resolved,
        }
    except Exception:
        return empty


@st.cache_data(ttl=120, show_spinner=False)
def _fetch_intraday_bar_tape(yf_ticker: str) -> list[dict]:
    try:
        df = yf.Ticker(yf_ticker).history(period="1d", interval="5m", auto_adjust=False)
        if df is None or df.empty:
            return []
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        rows = []
        for idx, r in df.tail(15).iloc[::-1].iterrows():
            vol_lots = int(round(float(r.get("Volume", 0)) / 1000.0))
            if vol_lots <= 0:
                continue
            c = float(r.get("Close", 0))
            o = float(r.get("Open", c))
            rows.append(
                {
                    "time": idx.strftime("%m/%d %H:%M"),
                    "price": c,
                    "side": "外盤偏多" if c >= o else "內盤偏空",
                    "vol": vol_lots,
                }
            )
        return rows
    except Exception:
        return []


@st.cache_data(ttl=120, show_spinner=False)
def _fetch_sector_heatmap_snapshot() -> list[dict]:
    all_tickers = [t for _, members in SECTOR_GROUPS for t, _ in members]

    def _one_pct(tk: str) -> tuple[str, float | None]:
        try:
            h = yf.Ticker(tk).history(period="5d")
            if h is None or len(h) < 2:
                return tk, None
            if isinstance(h.columns, pd.MultiIndex):
                h.columns = h.columns.get_level_values(0)
            c0, c1 = float(h["Close"].iloc[-2]), float(h["Close"].iloc[-1])
            return (tk, round(((c1 - c0) / c0) * 100.0, 2)) if c0 > 0 else (tk, None)
        except Exception:
            return tk, None

    pct_map: dict[str, float | None] = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for tk, val in ex.map(_one_pct, all_tickers):
            pct_map[tk] = val

    out = []
    for sec_name, members in SECTOR_GROUPS:
        valid = [(lbl, pct_map.get(tk)) for tk, lbl in members if pct_map.get(tk) is not None]
        if not valid:
            out.append({"name": sec_name, "pct_change": None, "flow_tag": "★待核對", "leader": members[0][1]})
            continue
        avg_pct = round(sum(p for _, p in valid) / len(valid), 2)
        best_leader, _ = max(valid, key=lambda x: x[1])
        flow_tag = "資金流入" if avg_pct >= 0.8 else ("相對抗跌" if avg_pct >= 0 else ("短線整理" if avg_pct > -1.0 else "資金流出"))
        out.append({"name": sec_name, "pct_change": avg_pct, "flow_tag": flow_tag, "leader": best_leader})
    return out


def _build_initial_watchlist(favorites: list[str], stock_names: dict[str, str]) -> list[dict]:
    seen: set[str] = set()
    pinned = {_clean_code(f) for f in favorites or [] if str(f).strip().upper().endswith((".TW", ".TWO"))}
    ordered: list[tuple[str, str]] = []
    for fav in favorites or []:
        c = _clean_code(fav)
        if not SYMBOL.fullmatch(c) or c in RESTRICTED_CODES or c in seen:
            continue
        seen.add(c)
        yf_tk = _to_yf_ticker(fav, stock_names)
        ordered.append((yf_tk, stock_names.get(yf_tk, stock_names.get(c, c))))

    for yf_tk, name in DEFAULT_MOBILE_UNIVERSE:
        c = _clean_code(yf_tk)
        if c in seen or c in RESTRICTED_CODES:
            continue
        seen.add(c)
        ordered.append((yf_tk, name))

    return [
        {
            "code": _clean_code(yf_tk),
            "market_pinned": _clean_code(yf_tk) in pinned,
            "yf_ticker": yf_tk,
            "name": name,
            "price": None,
            "pct_change": None,
            "tags": ["載入中"],
            "spark_prices": [],
            "status_label": "",
        }
        for yf_tk, name in ordered[:10]
    ]


def _checked_history(symbol: str, pinned: bool = True) -> dict:
    """Discard a mismatched response before using prices, charts or the next ticker."""
    pack = _load_symbol_history_pack(symbol)
    if not isinstance(pack, dict):
        return {}
    code = _clean_code(symbol)
    resolved = str(pack.get("resolved_ticker", symbol)).strip().upper()
    allowed = {code, symbol.upper()}
    if not pinned and symbol.upper().endswith(".TW"):
        allowed.add(code + ".TWO")
    if resolved not in allowed or code in RESTRICTED_CODES:
        return {}
    return {**pack, "resolved_ticker": symbol if resolved == code else resolved}


def _checked_live(fetch, symbol: str) -> dict | None:
    try:
        q = fetch(symbol)
        market = "otc" if symbol.upper().endswith(".TWO") else "tse"
        if not isinstance(q, dict) or q.get("code", _clean_code(symbol)) != _clean_code(symbol):
            return None
        if q.get("market", market) != market or isinstance(q.get("match_price"), bool):
            return None
        px = float(q["match_price"])
        if px > 0 and np.isfinite(px):
            return {**q, "market": market, "match_price": px}
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        pass
    return None


def chart_skeleton_html(name: str, code: str, dark: bool = False) -> str:
    """R4：首次讀取日 K 與證交所報價時，先在圖表位置放同尺寸的骨架，資料到齊後原地換成圖表。

    形狀與圖表卡相同（標頭、工具列、主圖、成交量），版面不跳動；掃光只動 transform，
    使用者開啟「減少動態效果」時完全靜止。role=status 讓讀屏器播報正在載入。
    """
    paper, edge, ink, hint, bar = (("#0c1728", "#1a324c", "#f3f7ff", "#a7bdd5", "#1a2b42") if dark
                                   else ("#ffffff", "#d8e4f2", "#102b49", "#506783", "#e8eff8"))
    label = escape(f"{name} {code}".strip())[:40]
    return f"""
<style>
.r4-skel{{position:relative;overflow:hidden;background:{paper};border:1px solid {edge};border-radius:16px;
 padding:16px 18px 14px;min-height:560px;font-variant-numeric:tabular-nums;color:{ink}}}
.r4-skel .r4-row{{display:flex;align-items:center;justify-content:space-between;gap:12px}}
.r4-skel b{{font-size:1.05rem;font-weight:700;text-wrap:balance}}
.r4-skel .r4-hint{{color:{hint};font-size:.84rem;text-wrap:pretty}}
.r4-skel .r4-blk{{background:{bar};border-radius:7px}}
.r4-skel .r4-plot{{height:300px;margin-top:14px;border-radius:10px;background:
 repeating-linear-gradient(0deg,transparent 0 59px,{edge} 59px 60px),{bar}}}
.r4-skel .r4-vol{{display:flex;align-items:flex-end;gap:3px;height:70px;margin-top:10px}}
.r4-skel .r4-vol i{{flex:1;background:{bar};border-radius:2px 2px 0 0}}
.r4-skel::after{{content:"";position:absolute;inset:0;transform:translateX(-100%);
 background:linear-gradient(100deg,transparent 20%,{"#ffffff0d" if dark else "#ffffff99"} 50%,transparent 80%);
 animation:r4-sweep 1.4s cubic-bezier(.4,0,.2,1) infinite;will-change:transform;pointer-events:none}}
@keyframes r4-sweep{{to{{transform:translateX(100%)}}}}
@media (prefers-reduced-motion:reduce){{.r4-skel::after{{animation:none;display:none}}}}
</style>
<div class="r4-skel" role="status" aria-busy="true" aria-live="polite">
 <div class="r4-row"><b>{label}</b><span class="r4-blk" style="width:118px;height:30px"></span></div>
 <div class="r4-hint" style="margin-top:6px">正在讀取日 K 與證交所報價，完成後自動顯示圖表</div>
 <div class="r4-row" style="margin-top:14px;justify-content:flex-start">
  <span class="r4-blk" style="width:56px;height:34px"></span><span class="r4-blk" style="width:72px;height:34px"></span>
  <span class="r4-blk" style="width:52px;height:34px"></span></div>
 <div class="r4-plot"></div>
 <div class="r4-vol">{"".join(f'<i style="height:{h}%"></i>' for h in (30, 55, 42, 70, 38, 62, 48, 80, 35, 58, 44, 66, 52, 40, 74, 46, 60, 36, 68, 50))}</div>
</div>"""


def live_link_note(fetch_fn: Callable | None) -> str:
    """證交所連線失敗時說明原因，讓使用者知道畫面為何是日線而非即時價。"""
    try:
        from market_live import MIS_GATE
        gate = MIS_GATE.state()
    except Exception:
        gate = {}
    if gate.get("cooling"):
        # 整台伺服器共用同一出口 IP：冷卻是全站狀態，照實告知並說明已自動降頻
        return f"（證交所限流冷卻中，約 {int(gate.get('cool_left', 0))} 秒後自動重試；期間沿用最近報價）"
    info = (getattr(getattr(fetch_fn, "worker", None), "status", None)
            or getattr(fetch_fn, "last_status", None))
    if not isinstance(info, dict) or info.get("ok") is not False:
        return ""
    reason = escape(str(info.get("reason") or "證交所即時連線失敗"))[:40]
    at = escape(str(info.get("at") or ""))[:8]
    return f"（{reason}{' ' + at if at else ''}）"


def _clear_tape(code: str) -> None:
    for key in ("mc_prev_lots", "mc_tick_tape", "mc_tick_source"):
        st.session_state.setdefault(key, {}).pop(code, None)


def _record_live_tick_delta(code: str, twse_live: dict | None) -> None:
    """Only form a delta from ordered samples from the same trading session."""
    if not isinstance(twse_live, dict) or twse_live.get("is_trading") is not True:
        _clear_tape(code)
        return
    try:
        day, clock = twse_live["date_str"], twse_live["time"]
        stamp = datetime.strptime(day + clock, "%Y%m%d%H:%M:%S")
        market = twse_live["market"]
        raw = twse_live["lots"]
        lots = int(raw)
        px = float(twse_live["match_price"])
        if (twse_live.get("code", code) != code or market not in ("tse", "otc")
                or stamp.strftime("%Y%m%d%H:%M:%S") != day + clock
                or not "09:00:00" <= clock <= "13:30:00"
                or isinstance(raw, bool) or lots <= 0 or lots != float(raw)
                or not np.isfinite(px) or px <= 0):
            raise ValueError
    except (ValueError, TypeError, KeyError, OverflowError):
        _clear_tape(code)
        return

    sources = st.session_state.setdefault("mc_tick_source", {})
    previous = sources.get(code)
    if previous and previous[0] == market and (day, clock) < previous[1:]:
        return
    if not previous or previous[:2] != (market, day):
        _clear_tape(code)
    sources[code] = (market, day, clock)

    prev_map = st.session_state.setdefault("mc_prev_lots", {})
    tape_map = st.session_state.setdefault("mc_tick_tape", {})
    prev_lots = prev_map.get(code)
    if prev_lots is not None and lots <= prev_lots:
        return
    prev_map[code] = lots
    if prev_lots is None:
        return

    delta = lots - prev_lots
    ask_p = (twse_live.get("ask_prices") or [0.0])[0]
    bid_p = (twse_live.get("bid_prices") or [0.0])[0]
    if ask_p > 0 and px >= ask_p:
        side = "外盤"
    elif bid_p > 0 and px <= bid_p:
        side = "內盤"
    else:
        side = "外盤" if px >= float(twse_live.get("yesterday_close", px)) else "內盤"

    tape = tape_map.setdefault(code, [])
    tape.insert(
        0,
        {
            "time": twse_live.get("time") or datetime.now(TAIPEI_TZ).strftime("%H:%M:%S"),
            "price": px,
            "side": side,
            "vol": delta,
        },
    )
    tape_map[code] = tape[:25]


# ==============================================================================
# 四之二、 v11.9.5 庫存動態（使用者自行輸入持股，只存在本次工作階段，不連券商、不寫帳本）
# ==============================================================================
PF_MAX_ROWS = 30
PF_COLUMNS = ["代號", "股數", "成本均價"]


def parse_portfolio_rows(frame: pd.DataFrame | None) -> tuple[list[dict[str, Any]], list[str]]:
    """把表格輸入轉成持股清單。代號驗證沿用換股規則；重複代號合併並以股數加權成本。"""
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        return [], []
    merged: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for i, row in enumerate(frame.head(PF_MAX_ROWS).itertuples(index=False), start=1):
        raw_code, raw_shares, raw_cost = (list(row) + [None, None, None])[:3]
        if (raw_code is None or raw_code is pd.NA or str(raw_code).strip() in ("", "nan", "None", "<NA>")) and (
                raw_shares is None or pd.isna(raw_shares)):
            continue
        code, err = _validate_switch_code(str(raw_code or ""), "")
        if err:
            problems.append(f"第 {i} 列代號「{str(raw_code)[:12]}」無效或已下市")
            continue
        try:
            if isinstance(raw_shares, bool):
                raise ValueError
            shares_f = float(raw_shares)
            if not np.isfinite(shares_f) or shares_f <= 0 or shares_f != int(shares_f) or shares_f > 1e9:
                raise ValueError
            shares = int(shares_f)
        except (TypeError, ValueError, OverflowError):
            problems.append(f"第 {i} 列 {code} 股數需為正整數（1 張 = 1000 股）")
            continue
        cost: float | None = None
        if raw_cost is not None and not pd.isna(raw_cost) and str(raw_cost).strip():
            try:
                if isinstance(raw_cost, bool):
                    raise ValueError
                cost = float(raw_cost)
                if not np.isfinite(cost) or cost <= 0 or cost > 1e7:
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                problems.append(f"第 {i} 列 {code} 成本均價無效，已略過成本")
                cost = None
        rec = merged.setdefault(code, {"code": code, "shares": 0, "cost_total": 0.0, "cost_shares": 0})
        rec["shares"] += shares
        if cost is not None:
            rec["cost_total"] += cost * shares
            rec["cost_shares"] += shares
    out = []
    for rec in merged.values():
        cost = rec["cost_total"] / rec["cost_shares"] if rec["cost_shares"] == rec["shares"] else None
        out.append({"code": rec["code"], "shares": rec["shares"], "cost": cost})
    if len(frame) > PF_MAX_ROWS:
        problems.append(f"最多計算前 {PF_MAX_ROWS} 列")
    return out, problems


def portfolio_quote(code: str, fetch_fn: Callable[[str], dict | None], stock_names: dict[str, str],
                    now: datetime | None = None) -> dict[str, Any]:
    """取得一檔持股的現價與比較基準。只用實際成交或日線收盤，參考價（買一、賣一、昨收）不計損益。"""
    now = (now or datetime.now(TAIPEI_TZ)).astimezone(TAIPEI_TZ)
    sym = _to_yf_ticker(code, stock_names)
    name = stock_names.get(sym) or stock_names.get(code) or code
    live = _checked_live(fetch_fn, sym)
    from market_live import delayed_close
    if live:
        from daily_warroom_report import _quote_time
        now = _quote_time(live, now)
    if (live and live.get("is_trading") is True and live.get("date_str") == now.strftime("%Y%m%d")
            and (regular_trade(live, now) or delayed_close(live, now))):
        try:
            prev = float(live.get("yesterday_close") or 0)
            px = float(live["match_price"])
            if prev > 0 and np.isfinite(prev) and px > 0:
                return {"name": live.get("name") or name, "price": px, "prev": prev,
                        "source": ("延後收盤 " if delayed_close(live, now) else "成交 ") + live["time"],
                        "day": now.strftime("%Y-%m-%d")}
        except (TypeError, ValueError, KeyError):
            pass
    hp = _checked_history(sym, sym.upper().endswith(".TWO"))
    last, prev, df = hp.get("last_close"), hp.get("prev_close"), hp.get("df")
    if last and prev and last > 0 and prev > 0 and isinstance(df, pd.DataFrame) and len(df) >= 2:
        day = str(df["date"].iloc[-1])
        return {"name": name, "price": float(last), "prev": float(prev),
                "source": ("證交所日報 " if hp.get("official_close") else "日線 ") + day,
                "day": "20" + day.replace("/", "-")}
    return {"name": name, "price": None, "prev": None, "source": "★待核對", "day": None}


def _fetch_benchmark() -> dict[str, Any]:
    from market_live import snapshot
    idx = snapshot(st.session_state)["index"]
    return idx if idx and idx["usable"] else {"pct": None, "day": None}


def compute_portfolio_pulse(rows: list[dict[str, Any]], bench_pct: float | None = None) -> dict[str, Any]:
    """彙總今日損益、漲跌家數、集中度（含 HHI）與影響排行。無價格的持股不計入合計，另列待核對。"""
    priced, pending = [], []
    for r in rows:
        px, prev, sh = r.get("price"), r.get("prev"), r.get("shares", 0)
        if px is None or prev is None or not (px > 0 and prev > 0) or sh <= 0:
            pending.append(r)
            continue
        pnl = (px - prev) * sh
        cost = r.get("cost")
        priced.append({**r, "day_pnl": pnl, "day_pct": (px / prev - 1.0) * 100.0,
                       "value": px * sh, "prev_value": prev * sh,
                       "cost_val": cost * sh if cost else None,
                       "unreal": (px - cost) * sh if cost else None,
                       "ret_pct": (px / cost - 1.0) * 100.0 if cost else None})
    value = sum(p["value"] for p in priced)
    prev_value = sum(p["prev_value"] for p in priced)
    day_pnl = sum(p["day_pnl"] for p in priced)
    for p in priced:
        p["weight"] = p["value"] / value * 100.0 if value > 0 else 0.0
    hhi = sum(p["weight"] ** 2 for p in priced) if priced else None
    move = sum(abs(p["day_pnl"]) for p in priced)
    for p in priced:
        p["share"] = abs(p["day_pnl"]) / move * 100.0 if move > 0 else 0.0
    eps = 1e-9
    up = sum(1 for p in priced if p["day_pnl"] > eps)
    down = sum(1 for p in priced if p["day_pnl"] < -eps)
    day_pct = day_pnl / prev_value * 100.0 if prev_value > 0 else None
    cost_rows = [p for p in priced if p.get("unreal") is not None]
    unreal_total = sum(p["unreal"] for p in cost_rows) if cost_rows else None
    cost_total = sum(p["cost_val"] for p in cost_rows) if cost_rows else None
    unreal_pct = (unreal_total / cost_total * 100.0) if (unreal_total is not None and cost_total and cost_total > 0) else None
    days = sorted({p.get("day") for p in priced if p.get("day")})
    return {
        "rows": sorted(priced, key=lambda p: -abs(p["day_pnl"])),
        "pending": pending,
        "value": value, "day_pnl": day_pnl, "day_pct": day_pct,
        "up": up, "down": down, "flat": len(priced) - up - down, "count": len(priced),
        "down_ratio": down / len(priced) * 100.0 if priced else None,
        "bench_pct": bench_pct,
        "vs_bench": (day_pct - bench_pct) if (day_pct is not None and bench_pct is not None) else None,
        "unreal": unreal_total,
        "cost_total": cost_total,
        "unreal_pct": unreal_pct,
        "hhi": hhi,
        "top_weight": max(priced, key=lambda p: p["weight"]) if priced else None,
        "days": days,
    }


def portfolio_summary_text(pulse: dict[str, Any]) -> list[str]:
    """只描述數字發生了什麼，不給買賣建議。"""
    if not pulse["count"]:
        return ["尚未取得任何持股的有效價格，暫無法彙總（★待核對）。"]
    out = []
    period = "歷史" if pulse.get("historical") else "今日"
    pnl, pct = pulse["day_pnl"], pulse["day_pct"]
    verb = "增加" if pnl > 0 else ("減少" if pnl < 0 else "持平")
    pct_s = f"（{pct:+.2f}%）" if pct is not None else ""
    out.append(f"持股市值較前一交易日{verb} {abs(pnl):,.0f} 元{pct_s}。" if pnl else "持股市值與前一交易日持平。")
    top = pulse["rows"][0]
    if abs(top["day_pnl"]) > 0:
        out.append(f"變動最大的是 {top['name']}（{top['day_pnl']:+,.0f} 元），占{period}變動的 {top['share']:.0f}%。")
    tw = pulse["top_weight"]
    if tw and tw["weight"] >= 50 and pulse["count"] > 1:
        out.append(f"{tw['name']} 占持股市值 {tw['weight']:.0f}%，部位集中，整體損益主要隨它變動。")
    if pulse["vs_bench"] is not None:
        rel = "優於" if pulse["vs_bench"] > 0 else ("落後" if pulse["vs_bench"] < 0 else "等於")
        out.append(f"同期加權指數 {pulse['bench_pct']:+.2f}%，持股表現{rel}大盤 {abs(pulse['vs_bench']):.2f} 個百分點。")
    if len(pulse["days"]) > 1:
        out.append("各檔價格日期不同（" + "、".join(pulse["days"]) + "），合計僅供參考。")
    if pulse["pending"]:
        out.append(f"另有 {len(pulse['pending'])} 檔查無有效價格，未計入（★待核對）。")
    return out


def _pf_palette() -> dict[str, str]:
    # 台股慣例紅漲綠跌；亮暗兩組都經色覺檢核，數字另帶正負號，不只靠顏色辨識。
    if _is_dark_theme():
        return {"up": "#EF4444", "down": "#10B981", "flat": "#64748B", "track": "#1E293B",
                "txt": "#F8FAFC", "sub": "#94A3B8", "accent": "#38BDF8", "tile": "rgba(15,23,42,0.82)",
                "line": "rgba(148,163,184,0.18)"}
    return {"up": "#DC2626", "down": "#059669", "flat": "#94A3B8", "track": "#E2E8F0",
            "txt": "#0F172A", "sub": "#64748B", "accent": "#0284C7", "tile": "rgba(255,255,255,0.94)",
            "line": "rgba(148,163,184,0.28)"}


def _pf_ring(pulse: dict[str, Any], c: dict[str, str]) -> str:
    n = pulse["count"]
    r, circ = 52, 2 * np.pi * 52
    segs, start = [], 0.0
    for k, col in (("up", c["up"]), ("flat", c["flat"]), ("down", c["down"])):
        frac = pulse[k] / n if n else 0
        if frac > 0:
            length = frac * circ
            gap = 3 if frac < 1 else 0
            segs.append(f'<circle cx="64" cy="64" r="{r}" fill="none" stroke="{col}" stroke-width="12" '
                        f'stroke-dasharray="{max(length - gap, 0):.2f} {circ:.2f}" stroke-dashoffset="{-start:.2f}" '
                        f'transform="rotate(-90 64 64)"><title>{ {"up": "上漲", "flat": "平盤", "down": "下跌"}[k] } '
                        f'{pulse[k]} 檔</title></circle>')
            start += length
    key = max(("up", "down", "flat"), key=lambda k: pulse[k])
    direction = {"up": "上漲", "down": "下跌", "flat": "平盤"}[key]
    big = f"{100 * pulse[key] / n:.0f}%" if n else "★"
    return (f'<svg viewBox="0 0 128 128" width="100%" height="100%" role="img" '
            f'aria-label="持股{direction}比例 {big}"><circle cx="64" cy="64" r="{r}" fill="none" '
            f'stroke="{c["track"]}" stroke-width="12"/>{"".join(segs)}'
            f'<text x="64" y="64" text-anchor="middle" font-size="26" font-weight="800" fill="{c["txt"]}">{big}</text>'
            f'<text x="64" y="86" text-anchor="middle" font-size="12" fill="{c["sub"]}">持股{direction}</text></svg>')


def _render_portfolio_pulse(pulse: dict[str, Any], bench: dict[str, Any], focus: str = "全部總覽") -> None:
    period = "歷史" if pulse.get("historical") else "今日"
    c = _pf_palette()
    sign = lambda v: c["up"] if v > 0 else (c["down"] if v < 0 else c["sub"])  # noqa: E731
    pnl, pct = pulse["day_pnl"], pulse["day_pct"]
    pct_s = f"{pct:+.2f}%" if pct is not None else "★待核對"
    if pulse["vs_bench"] is not None:
        rel = "領先" if pulse["vs_bench"] > 0 else ("落後" if pulse["vs_bench"] < 0 else "持平")
        bench_big = f"{rel} {abs(pulse['vs_bench']):.2f} 個百分點"
    else:
        bench_big = "歷史資料，暫停比較" if pulse.get("historical") else "★待核對"
    unreal = pulse["unreal"]
    unreal_pct = pulse.get("unreal_pct")
    if unreal is not None and unreal_pct is not None:
        unreal_s = f"{unreal:+,.0f} ({unreal_pct:+.1f}%)"
    elif unreal is not None:
        unreal_s = f"{unreal:+,.0f}"
    else:
        unreal_s = "未填成本"
    srcs = sorted({str(r.get("source", "")).split(" ")[0] for r in pulse["rows"]} - {""})
    times = sorted({str(r.get("source", "")) for r in pulse["rows"]})
    stamp = "、".join(times[:2]) + ("…" if len(times) > 2 else "")
    mini = (f'border-top:1px solid {c["line"]};padding-top:8px;display:grid;'
            f'grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;')
    cell = lambda label, val, col: (  # noqa: E731
        f'<div style="min-width:0;"><div style="font-size:0.72rem;color:{c["sub"]};white-space:nowrap;'
        f'overflow:hidden;text-overflow:ellipsis;">{label}</div>'
        f'<div style="font-size:0.94rem;font-weight:800;color:{col};font-variant-numeric:tabular-nums;'
        f'white-space:normal;text-wrap:balance;overflow-wrap:anywhere;" title="{escape(str(val))}">{val}</div></div>')
    unreal_col = sign(unreal) if unreal is not None else c["sub"]
    bench_col = c["txt"] if pulse["vs_bench"] is not None else c["sub"]
    st.markdown(
        f'<div class="v11-card rd-pulse" role="region" aria-label="{period}損益總覽">'
        f'<div style="display:flex;gap:10px;align-items:center;">'
        f'<div style="flex:1 1 auto;min-width:0;">'
        f'<div style="font-size:0.8rem;color:{c["sub"]};">{period}損益（{pulse["count"]} 檔）</div>'
        f'<div style="font-size:clamp(1.7rem,8vw,2.4rem);line-height:1.15;font-weight:800;color:{sign(pnl)};'
        f'font-variant-numeric:tabular-nums;letter-spacing:-0.02em;">{pnl:+,.0f}</div>'
        f'<div style="font-size:0.95rem;font-weight:700;color:{sign(pnl)};font-variant-numeric:tabular-nums;">{pct_s}</div>'
        f'</div>'
        f'<div style="flex:0 0 104px;text-align:center;">'
        f'<div style="width:104px;height:104px;">{_pf_ring(pulse, c)}</div>'
        f'<div style="font-size:0.7rem;color:{c["sub"]};white-space:nowrap;">漲 {pulse["up"]}・平 {pulse["flat"]}・跌 {pulse["down"]}</div>'
        f'</div></div>'
        f'<div class="rd-mini" style="{mini}margin-top:8px;">'
        f'{cell("持股市值", format(pulse["value"], ",.0f"), c["txt"])}'
        f'{cell("未實現損益", unreal_s, unreal_col)}'
        f'{cell("比大盤", bench_big, bench_col)}'
        f'</div>'
        f'<div style="font-size:0.7rem;color:{c["sub"]};margin-top:6px;overflow-wrap:anywhere;">'
        f'價格：{escape(stamp) or "★待核對"}'
        f'{"｜加權 " + format(pulse["bench_pct"], "+.2f") + "%（" + escape(str(bench.get("day"))) + "）" if bench.get("day") and pulse["bench_pct"] is not None else ("" if pulse.get("historical") else "｜加權指數★待核對")}'
        f'{"｜價格來源混合" if len(srcs) > 1 else ""}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if focus == "全部總覽":
        lines = "".join(f"<li>{escape(s)}</li>" for s in portfolio_summary_text(pulse))
        st.markdown(
            f'<div class="v11-card" role="region" aria-label="今天帳上發生了什麼" aria-live="polite">'
            f'<div class="v11-card-hdr"><span>📝 {"歷史收盤摘要" if pulse.get("historical") else "今天帳上發生了什麼"}</span></div>'
            f'<ul style="margin:0;padding-left:1.05rem;font-size:0.88rem;line-height:1.55;color:{c["txt"]};">{lines}</ul></div>',
            unsafe_allow_html=True,
        )

    rows = pulse["rows"][:10]
    if rows and focus in ("全部總覽", "影響排行"):
        peak = max(abs(r["day_pnl"]) for r in rows) or 1.0
        bars = []
        for r in rows:
            w = abs(r["day_pnl"]) / peak * 50.0
            left = 50.0 - w if r["day_pnl"] < 0 else 50.0
            tip = escape(f"{r['name']} {r['code']}｜{period} {r['day_pct']:+.2f}%｜損益 {r['day_pnl']:+,.0f}｜占變動 {r['share']:.0f}%｜{r.get('source', '')}")
            bars.append(
                f'<div title="{tip}" aria-label="{tip}" style="display:grid;grid-template-columns:minmax(0,5.5em) 1fr auto;gap:8px;align-items:center;padding:5px 0;">'
                f'<span style="font-size:0.84rem;font-weight:700;color:{c["txt"]};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{escape(r["name"])}</span>'
                f'<span style="position:relative;height:12px;border-left:0;">'
                f'<span style="position:absolute;left:50%;top:-3px;bottom:-3px;border-left:1px solid {c["sub"]};"></span>'
                f'<span style="position:absolute;left:{left:.1f}%;width:{max(w, 0.8):.1f}%;top:0;bottom:0;background:{sign(r["day_pnl"])};'
                f'border-radius:{"4px 0 0 4px" if r["day_pnl"] < 0 else "0 4px 4px 0"};"></span></span>'
                f'<span style="font-size:0.82rem;font-weight:700;color:{c["txt"]};font-variant-numeric:tabular-nums;">{r["day_pnl"]:+,.0f}</span></div>')
        st.markdown(
            f'<div class="v11-card" role="region" aria-label="今日影響排行">'
            f'<div class="v11-card-hdr"><span>⚖️ {period}影響排行（左跌右漲）</span>'
            f'<span class="v11-sub-badge">依金額</span></div>{"".join(bars)}</div>',
            unsafe_allow_html=True,
        )

    if rows and focus in ("全部總覽", "集中度"):
        conc = sorted(pulse["rows"], key=lambda r: -r["weight"])[:10]
        hhi = pulse.get("hhi")
        if hhi is not None:
            hhi_tier = "高度集中" if hhi >= 2500 else ("中度集中" if hhi >= 1500 else "相對分散")
            hhi_badge = f'<span class="v11-sub-badge">HHI {hhi:,.0f} · {hhi_tier}</span>'
        else:
            hhi_badge = ""
        cbars = "".join(
            f'<div title="{escape(r["name"])} 市值 {r["value"]:,.0f}" style="display:grid;grid-template-columns:minmax(0,5.5em) 1fr 3.4em;gap:8px;align-items:center;padding:4px 0;">'
            f'<span style="font-size:0.84rem;color:{c["txt"]};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{escape(r["name"])}</span>'
            f'<span role="progressbar" aria-label="{escape(r["name"])} 市值占比" aria-valuenow="{r["weight"]:.1f}" aria-valuemin="0" aria-valuemax="100" '
            f'style="height:10px;background:{c["track"]};border-radius:4px;overflow:hidden;">'
            f'<span style="display:block;height:100%;width:{r["weight"]:.1f}%;background:{c["accent"]};border-radius:0 4px 4px 0;"></span></span>'
            f'<span style="font-size:0.82rem;text-align:right;color:{c["txt"]};font-variant-numeric:tabular-nums;">{r["weight"]:.1f}%</span></div>'
            for r in conc)
        st.markdown(
            f'<div class="v11-card" role="region" aria-label="持股集中度">'
            f'<div class="v11-card-hdr"><span>🎯 持股集中度（市值占比）</span>{hhi_badge}</div>{cbars}</div>',
            unsafe_allow_html=True,
        )

    if rows and focus == "未實現賺賠":
        cost_items = [r for r in sorted(pulse["rows"], key=lambda x: -(x.get("unreal") or 0.0)) if r.get("unreal") is not None]
        if cost_items:
            u_rows = "".join(
                f'<div style="display:grid;grid-template-columns:minmax(0,5.5em) 1fr auto;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid {c["line"]};">'
                f'<span style="font-size:0.84rem;font-weight:700;color:{c["txt"]};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{escape(r["name"])}</span>'
                f'<span style="font-size:0.76rem;color:{c["sub"]};font-variant-numeric:tabular-nums;">成本 {r["cost"]:,.2f} → 現價 {r["price"]:,.2f}</span>'
                f'<span style="font-size:0.82rem;font-weight:700;color:{sign(r["unreal"])};font-variant-numeric:tabular-nums;">{r["unreal"]:+,.0f} ({r["ret_pct"]:+.1f}%)</span></div>'
                for r in cost_items[:10]
            )
            st.markdown(
                f'<div class="v11-card" role="region" aria-label="未實現賺賠明細">'
                f'<div class="v11-card-hdr"><span>💰 未實現賺賠（未計稅費與股利）</span></div>{u_rows}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.info("目前尚未填入「成本均價」，請於下方「編輯持股」補填成本均價後檢視未實現賺賠。")


def render_portfolio_page(fetch_fn: Callable[[str], dict | None], stock_names: dict[str, str],
                          market_fn=None, batch_fn=None) -> None:
    top = st.container()  # 總覽放第一屏；輸入表格在下方折疊區，先讀表再回填總覽
    base = st.session_state.get("pf_table")
    if not isinstance(base, pd.DataFrame):
        base = pd.DataFrame({"代號": pd.Series(dtype="string"), "股數": pd.Series(dtype="float"),
                             "成本均價": pd.Series(dtype="float")})
    has_rows = bool(parse_portfolio_rows(base)[0])
    with st.expander(f"✏️ 編輯持股（{len(parse_portfolio_rows(base)[0])} 檔）", expanded=not has_rows):
        st.caption("1 張 = 1000 股，零股照實填；成本均價選填。資料只留在這次瀏覽，不連券商、不寫帳本，關閉頁面即清除。")
        c_demo, c_clr = st.columns(2)
        with c_demo:
            if st.button("🧪 載入合成示範持股", use_container_width=True, key="pf_load_demo"):
                st.session_state["pf_table"] = pd.DataFrame(
                    [["2330", 10000.0, 1500.0], ["2317", 10000.0, 180.0], ["0050", 5000.0, 175.0]],
                    columns=PF_COLUMNS,
                )
                st.session_state.pop("pf_editor", None)
                st.rerun()
        with c_clr:
            if st.button("🗑️ 清空持股", use_container_width=True, key="pf_clear_rows"):
                st.session_state["pf_table"] = pd.DataFrame(
                    {"代號": pd.Series(dtype="string"), "股數": pd.Series(dtype="float"),
                     "成本均價": pd.Series(dtype="float")}
                )
                st.session_state.pop("pf_editor", None)
                st.rerun()
        up = st.file_uploader("載入持股 CSV（欄位依序：代號、股數、成本均價）", type=["csv"], key="pf_upload")
        if up is not None:
            if getattr(up, "size", 0) > 2_000_000:
                st.warning("檔案超過 2 MB 上限。")
            else:
                try:
                    loaded = pd.read_csv(up, dtype={"代號": str}, encoding="utf-8-sig", nrows=PF_MAX_ROWS + 1)
                    loaded.columns = [str(col).strip() for col in loaded.columns]
                    if list(loaded.columns[:3]) == PF_COLUMNS:
                        # 同一次上傳只匯入一次；之後的編輯、清空、載入示範都不會再被檔案蓋掉
                        sig = getattr(up, "file_id", None) or (up.name, getattr(up, "size", 0))
                        if st.session_state.get("pf_csv_sig") != sig:
                            st.session_state["pf_csv_sig"] = sig
                            st.session_state["pf_table"] = base = loaded[PF_COLUMNS]
                            st.session_state.pop("pf_editor", None)
                    else:
                        st.warning("CSV 欄位需依序為：代號、股數、成本均價")
                except Exception:
                    st.warning("無法讀取這個 CSV，請確認為 UTF-8 文字檔")
        edited = st.data_editor(
            base, key="pf_editor", num_rows="dynamic", hide_index=True, use_container_width=True,
            column_config={
                "代號": st.column_config.TextColumn("代號", help="例如 2330、0050、6488", max_chars=8),
                "股數": st.column_config.NumberColumn("股數", help="1 張 = 1000 股，零股照實填", min_value=1, step=1, format="%d"),
                "成本均價": st.column_config.NumberColumn("成本均價", help="選填，用來算未實現損益", min_value=0.0, format="%.2f"),
            },
        )
        st.session_state["pf_table"] = edited
        st.download_button("下載持股 CSV", data=edited[PF_COLUMNS].to_csv(index=False).encode("utf-8-sig"),
                           file_name="holdings.csv", mime="text/csv", key="pf_download")
    holdings, problems = parse_portfolio_rows(edited)
    with top:
        for p in problems:
            st.warning(p)
        if not holdings:
            st.info("在下方「編輯持股」輸入代號與股數（或點「載入合成示範持股」），這裡會顯示今日損益、漲跌檔數、與大盤比較、影響排行和集中度。")
            return
        focus = _safe_segmented_control(
            "檢視焦點", ["全部總覽", "影響排行", "集中度", "持股表現", "持股法人", "未實現賺賠"], default="全部總覽", key="pf_view_tab"
        )
        import market_live as market
        auto = st.toggle("庫存與加權同步更新（10 秒）", value=market.is_open(market.clock()), key="pf_auto98")
        @st.fragment(run_every=10 if auto else None)
        def _pulse():
            _refresh_holdings(fetch_fn, stock_names, market_fn, batch_fn, holdings, focus)
        _pulse()


def _is_open_day(day) -> bool:
    from stock_analysis_v117 import _is_tw_trading_day
    return _is_tw_trading_day(day)


def _align_portfolio_dates(rows, days, today):
    if len(days) <= 1:
        return
    target = max((day for day in days if day and day <= today), default="")
    for row in rows:
        if not target or row.get("day") != target:
            row.update(price=None, prev=None)
    st.warning(f"持股報價日期不同，僅彙總 {target or '可核對日期'} 有報價的持股，其他列為待核對。")


def _refresh_holdings(fetch_fn, stock_names, market_fn, batch_fn, holdings, focus):
    import market_live as market
    sheet_job = market.sheet_job(market.clock())
    if batch_fn:
        symbols = [_to_yf_ticker(h["code"], stock_names) for h in holdings]
        batch = market.timed_batch(batch_fn, symbols)
        fetch_fn = batch.get
    now = datetime.now(TAIPEI_TZ)
    with ThreadPoolExecutor(max_workers=5) as ex:
        quotes = list(ex.map(lambda h: portfolio_quote(h["code"], fetch_fn, stock_names, now), holdings))
    rows = [{**h, **q} for h, q in zip(holdings, quotes)]
    snap = market_fn() if market_fn else None
    bench = (snap["index"] or {}) if snap else _fetch_benchmark()
    sheet = market._ready(sheet_job, {}) if sheet_job else {}
    for r in rows:
        symbol = _to_yf_ticker(r["code"], stock_names)
        if (r["code"] not in RESTRICTED_CODES and r["code"] not in ISOLATED_CODES
                and r["source"].startswith(("日線 ", "證交所日報 "))
                and market.verified_close(sheet, symbol, r["day"], r["price"], r["prev"])):
            r.update(source="證交所日報核對 " + r["day"], verified_eod=True)
    if any(r.get("verified_eod") for r in rows):
        st.caption("部分持股採用日線，已向證交所日報核對收盤價與比較基準。")
    matched = market.matched_benchmark(bench, rows)
    days = {r.get("day") for r in rows if r.get("price")}
    _align_portfolio_dates(rows, days, now.date().isoformat())
    pulse = compute_portfolio_pulse(rows, matched)
    pulse["historical"] = bool(days and now.date().isoformat() not in days)
    if pulse["historical"]:
        session_day = max((r["day"] for r in pulse["rows"] if r.get("day")), default="★待核對")
        st.caption(f"資料日 {session_day} · 以下為該日收盤變化，暫停與今日加權比較。")
    if pulse["pending"]:
        st.caption(f"尚有 {len(pulse['pending'])} 檔無同日價格，市值與損益僅包含可估值持股。")
    if pulse["count"]:
        _render_portfolio_pulse(pulse, bench, focus=focus)
    else:
        st.info("暫無可計價持股，損益待核對。")
    if focus in ("持股表現", "持股法人"):
        from desk_ui.reader import compare
        compare(rows, focus, lambda c: _to_yf_ticker(c, stock_names),
                lambda sym: _checked_history(sym, False), _fetch_twse_t86_latest_map,
                set(RESTRICTED_CODES) | set(ISOLATED_CODES))
    if snap:
        composition = tuple(sorted((r["code"],r["shares"]) for r in holdings))
        market.market_chart(snap, key="portfolio", label="持股", series_key=composition,
                            profit=pulse["day_pnl"] if matched is not None else None,
                            pct=pulse["day_pct"] if matched is not None else None,
                            dark="深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme","")))
    detail = pd.DataFrame([{
        "代號": r["code"], "名稱": r["name"], "股數": r["shares"], "現價": r["price"], "前一收": r["prev"],
        "單日%": round(r["day_pct"], 2), "單日損益": round(r["day_pnl"]), "市值": round(r["value"]),
        "占比%": round(r["weight"], 1), "成本均價": r.get("cost"),
        "未實現損益": round(r["unreal"]) if r.get("unreal") is not None else None,
        "報酬率%": round(r["ret_pct"], 2) if r.get("ret_pct") is not None else None,
        "價格來源": r.get("source", ""),
    } for r in pulse["rows"]] + [{"代號": r["code"], "名稱": r["name"], "股數": r["shares"], "價格來源": "★待核對"}
                                   for r in pulse["pending"]])
    with st.expander("📋 逐檔明細", expanded=False):
        st.dataframe(detail, hide_index=True, use_container_width=True)
    etf_codes = [str(h["code"]) for h in holdings if str(h.get("code", "")).startswith("00")]
    if etf_codes:
        with st.expander(f"📅 持股 ETF 配息行事曆（{len(etf_codes)} 檔）", expanded=False):
            from market_screener_v1110 import render_etf_dividend_calendar_section

            render_etf_dividend_calendar_section(
                portfolio_codes=etf_codes,
                stock_names=stock_names,
                compact=True,
                key_prefix="pf_etf_div",
            )
    st.caption("損益只用實際成交價或日線收盤，買一、賣一等參考價不計入。未實現損益未計稅費與股利。僅供研究，非投資建議。")
# ==============================================================================
# 五、 V11 主控介面：第 14 大主導覽模式（手機潔淨版面・波浪三大鐵律×費波測距×三維度）
# ==============================================================================
def render_mobile_chip_hub_mode(
    fetch_twse_realtime_fn: Callable[[str], dict | None],
    stock_names: dict[str, str],
    tw_favorites: list[str] | None = None,
    quote_status_fn: Callable[[dict], str] | None = None,
    market_fn=None, batch_fn=None, news_fn=None, local_news_fn=None,
) -> None:
    """渲染 V11 行動即時籌碼與波浪三維度決策室（iPhone iOS / Android 雙平台優化）."""
    inject_mobile_v11_css()

    initial_wl = _build_initial_watchlist(tw_favorites or [], stock_names)
    default_code = initial_wl[0]["code"] if initial_wl else "2330"
    _init_mobile_state(default_code=default_code, initial_watchlist=initial_wl)

    # 頂部精簡操作列：輸入代號 ＋ 切換
    # V11.8.3：輸入框顯示後不得再改寫它綁定的狀態（StreamlitWidgetAlreadyInstantiatedError）。
    # 自選籌碼卡點選時只寫入 mc_pending_quick_code，於下一輪、輸入框建立「之前」才套用。
    _pending_code = st.session_state.pop("mc_pending_quick_code", None)
    if _pending_code:
        st.session_state["mc_quick_code_input"] = _pending_code
    elif "mc_quick_code_input" not in st.session_state:
        st.session_state["mc_quick_code_input"] = st.session_state["mc_selected_code"]
    tools = st.container(key="v11_tools")
    with tools:
        c_in, c_btn, r_c1, r_c2 = st.columns([2.4, 1, 1.2, 1], vertical_alignment="center")
    with c_in:
        custom_in = st.text_input(
            "台股代號",
            key="mc_quick_code_input",
            label_visibility="collapsed",
            placeholder="輸入台股代號如 2330",
        )
    switch_err: str | None = None
    with c_btn:
        if st.button("切換", width="stretch", key="v11_btn_switch"):
            new_c, switch_err = _validate_switch_code(
                custom_in, st.session_state["mc_selected_code"]
            )
            if new_c:
                st.session_state["mc_selected_code"] = new_c
                watch = st.session_state["mc_watchlist"]
                current = next((x for x in watch if x["code"] == new_c), None)
                yf_tk = _to_yf_ticker(custom_in, stock_names)
                explicit = custom_in.strip().upper().endswith((".TW", ".TWO"))
                # v11.9.5：只有新增、同代號改市場或尚未抓過時才強制重抓整份自選（避免取價失敗時重複切換觸發強制重抓）。
                needs_pull = (current is None or not st.session_state.get("mc_last_tick_pull_ts")
                              or (explicit and current.get("yf_ticker") != yf_tk))
                if current and explicit:
                    current["market_pinned"] = True
                if current and explicit and current.get("yf_ticker") != yf_tk:
                    current.update(yf_ticker=yf_tk, price=None, pct_change=None,
                                   name=stock_names.get(yf_tk, new_c),
                                   tags=["自訂檢視"], spark_prices=[], status_label="")
                    current.pop("twse_live", None)
                    _clear_tape(new_c)
                if current is None:
                    # 自訂檢視最多留 30 檔，避免越查越多、每輪報價越來越慢
                    custom = [r for r in st.session_state["mc_watchlist"] if r.get("tags") == ["自訂檢視"]]
                    for old in custom[29:]:
                        st.session_state["mc_watchlist"].remove(old)
                    st.session_state["mc_watchlist"].insert(
                        0,
                        {
                            "code": new_c,
                            "market_pinned": explicit,
                            "yf_ticker": yf_tk,
                            # 明確指定市場時只查該市場的名稱，不回退到未帶市場的舊名。
                            "name": (stock_names.get(yf_tk, new_c) if explicit
                                     else stock_names.get(yf_tk, stock_names.get(new_c, new_c))),
                            "price": None,
                            "pct_change": None,
                            "tags": ["自訂檢視"],
                            "spark_prices": [],
                            "status_label": "",
                        },
                    )
                if needs_pull:
                    st.session_state["mc_last_tick_pull_ts"] = 0.0
                st.rerun()
    if switch_err:
        st.warning(switch_err)

    # Keep uploads and daily reports outside the auto-refresh fragment.
    from desk_ui import reader

    def navigate(view, toggle=None):
        for key in ("pf_open", "c45_open"):
            if toggle != key:
                st.session_state[key] = False
        st.session_state["reader_view"] = view if not toggle or st.session_state[toggle] else "個股"

    section = st.session_state.get("reader_view", "個股")
    if section in ("庫存動態", "籌碼研究") and not (st.session_state.get("pf_open") or st.session_state.get("c45_open")):
        section = "個股"
    with st.container(key="reader_nav", horizontal=True, gap="small"):
        for label, tab_key in (("個股","quote"), ("自選股","watch"), ("分時五檔","book"),
                               ("庫存動態","pf_open"), ("籌碼研究","c45_open"),
                               ("財務","company"), ("新聞","news")):
            if tab_key in ("pf_open", "c45_open"):
                st.toggle(label, key=tab_key, on_change=navigate, args=(label, tab_key))
            else:
                st.button(label, key="rd_" + tab_key, on_click=navigate, args=(label,),
                          type="primary" if section == label else "secondary")
    portfolio_open = st.session_state.get("pf_open")
    research_open = st.session_state.get("c45_open")
    if section in ("財務", "新聞"):
        selected = st.session_state["mc_selected_code"]
        entry = next((r for r in st.session_state["mc_watchlist"] if r["code"] == selected), {})
        symbol = entry.get("yf_ticker") or _to_yf_ticker(selected, stock_names)
        if selected in RESTRICTED_CODES or selected in ISOLATED_CODES:
            st.warning("此標的已下市，暫停查詢（僅保留歷史紀錄）。")
        elif section == "財務":
            reader.financial(selected, symbol)
        else:
            reader.news(symbol, news_fn, local_news_fn, stock_names.get(symbol) or selected)
        return
    if portfolio_open:
        render_portfolio_page(fetch_twse_realtime_fn, stock_names, market_fn, batch_fn)
        return
    if research_open:
        from chip_views import render

        selected = st.session_state["mc_selected_code"]
        symbol = next(
            (item.get("yf_ticker") for item in st.session_state["mc_watchlist"]
             if item["code"] == selected), None
        ) or _to_yf_ticker(selected, stock_names)
        render(
            selected, [item["code"] for item in st.session_state["mc_watchlist"]],
            lambda: _checked_history(symbol, any(
                r.get("market_pinned") for r in st.session_state["mc_watchlist"] if r["code"] == selected
            )), RESTRICTED_CODES,
        )
        return

    now_tw = datetime.now(TAIPEI_TZ)
    in_market_hours = _is_open_day(now_tw.date()) and ("08:55" <= now_tw.strftime("%H:%M") <= "13:40")

    with r_c1:
        live_auto = st.toggle("自動 10 秒", value=in_market_hours, key="v11_live_auto")
    with r_c2:
        manual_refresh = st.button("刷新", width="stretch", key="v11_manual_ref")

    import market_live as feeds
    from concurrent.futures import wait

    # Only the watchlist view needs every stock. A switch between scopes
    # invalidates the throttle, without dropping the rest of the watchlist.
    scope = "*" if section == "自選股" else st.session_state["mc_selected_code"]
    t86_map, t86_date = {}, "★待核對"
    packs = {}

    def _pull_live_watchlist(wl: list[dict]) -> list[dict]:
        full = wl
        wl = [r for r in full if scope == "*" or r["code"] == scope]
        def symbol(item):
            return item.get("yf_ticker") or _to_yf_ticker(item["code"], stock_names)

        jobs = {}
        started = time.monotonic()
        symbols = [symbol(r) for r in wl]
        for item, sym in zip(wl, tuple(symbols)):
            if not item.get("market_pinned") and sym.upper().endswith(".TW"):
                symbols.append(sym[:-3] + ".TWO")
        pending = feeds.batch_pool().submit(batch_fn, symbols) if batch_fn and symbols else None
        sheet_job = feeds.sheet_job(feeds.clock())
        for item in wl:
            sym, pin = symbol(item), bool(item.get("market_pinned"))
            jobs[item["code"]] = feeds.background_jobs().submit(
                ("history", sym, pin), _checked_history, sym, pin)
        if jobs:
            wait(jobs.values(), timeout=3.2)
        packs.update({c: feeds._ready(job, {}) for c, job in jobs.items()})
        fetch = fetch_twse_realtime_fn
        if pending:
            wait([pending], timeout=max(0, 4.0 - (time.monotonic()-started)))
            if not pending.done():
                pending.cancel()
            fetch = (feeds._ready(pending, {}) or {}).get
        sheet = feeds._ready(sheet_job, {}) if sheet_job else {}

        def _fetch_one(item: dict) -> tuple[dict, dict | None]:
            row = dict(item)
            c = row["code"]
            hp = packs.get(c, {})
            yf_tk = hp.get("resolved_ticker") or row.get("yf_ticker") or _to_yf_ticker(c, stock_names)
            row["yf_ticker"] = yf_tk
            row.pop("confirmed_day", None)

            twse_live = _checked_live(fetch, yf_tk)
            if (not twse_live and not row.get("market_pinned") and yf_tk.upper().endswith(".TW")
                    and hp.get("df") is None and not hp.get("last_close")):
                otc_live = _checked_live(fetch, yf_tk[:-3] + ".TWO")
                if otc_live:
                    twse_live = otc_live
                    row["yf_ticker"] = yf_tk[:-3] + ".TWO"
                    hp = {}

            if twse_live and twse_live.get("match_price", 0) > 0:
                px = float(twse_live["match_price"])
                yc = float(twse_live.get("yesterday_close") or hp.get("prev_close") or px)
                pct = round(((px - yc) / yc) * 100.0, 2) if yc > 0 else 0.0
                row["name"] = twse_live.get("name") or row["name"]
                row["price"] = px
                row["pct_change"] = pct
                row["status_label"] = twse_live.get("status_label", "")
                row["twse_live"] = twse_live
            elif hp.get("last_close"):
                px = float(hp["last_close"])
                yc = float(hp.get("prev_close") or px)
                pct = round(((px - yc) / yc) * 100.0, 2) if yc > 0 else 0.0
                row["price"] = px
                row["pct_change"] = pct
                row["status_label"] = "⚪ 證交所日報收盤" if hp.get("official_close") else "⚪ 日線收盤參考"
                daily = hp.get("df")
                if isinstance(daily, pd.DataFrame) and "date" in daily and len(daily):
                    row["status_label"] += f" · {daily['date'].iloc[-1]}"
                    day = "20" + str(daily["date"].iloc[-1]).replace("/", "-")
                    if (c not in ISOLATED_CODES and c not in RESTRICTED_CODES and hp.get("prev_close")
                            and feeds.verified_close(sheet, yf_tk, day, px, yc)):
                        row["confirmed_day"] = day
                        row["status_label"] = f"證交所日報核對 · {day} 收盤"
                row["status_label"] += live_link_note(batch_fn or fetch_twse_realtime_fn)
                row["twse_live"] = None
            else:
                row.update(price=None, pct_change=None, twse_live=None, status_label="🟡 行情待核對")

            spark = list(hp.get("spark") or [])
            last_price = _live_price_for_last_bar(hp.get("df"), twse_live)
            if last_price is not None and spark and regular_trade(twse_live, datetime.now(TAIPEI_TZ)):
                spark = spark[:-1] + [last_price]
            row["spark_prices"] = spark

            tags: list[str] = []
            dp = hp.get("defense_price")
            if row.get("price") and dp:
                dist = ((float(row["price"]) - float(dp)) / float(dp)) * 100.0
                tags.append("破波動參考線" if dist < 0 else ("近波動參考線" if dist <= 1.8 else "站穩波動參考線"))
            from market_screener_v1110 import compute_ma60_badge, quarter_average, quarter_basis

            daily = hp.get("df")
            ma60_val = None
            local_now = datetime.now(TAIPEI_TZ)
            if isinstance(daily, pd.DataFrame) and {"date", "close"} <= set(daily):
                confirmed = twse_live and (regular_trade(twse_live, local_now) or feeds.delayed_close(twse_live, local_now))
                # 盤前盤後的參考價不是成交，不併入均線；季線照日線收盤計算，不能整欄空白
                ma60_val = quarter_average(quarter_basis(daily["date"], daily["close"]),
                                           local_now.date(), row.get("price") if confirmed else None)
            ma60_badge = compute_ma60_badge(row.get("price"), ma60_val)
            row["ma60"] = ma60_val
            row["ma60_badge"] = ma60_badge
            if ma60_badge["status"] in ("above", "below"):
                tags.append(ma60_badge["label"])
            inst_rec = t86_map.get(c) if row["yf_ticker"].endswith(".TW") else None
            if inst_rec and inst_rec["total_lots"] != 0:
                tags.append(f"法人{inst_rec['total_lots']:+,.0f}張")   # R11.4：卡片顯示整數張
            elif hp.get("ma5") and hp.get("ma20"):
                tags.append("多頭排列" if hp["ma5"] >= hp["ma20"] else "整理偏弱")

            row["tags"] = tags[:3] if tags else ["資料待核對"]
            return row, twse_live

        with ThreadPoolExecutor(max_workers=5) as ex:
            results = list(ex.map(_fetch_one, wl))

        updated = []
        for row, twse_live in results:
            _record_live_tick_delta(row["code"], twse_live)
            updated.append(row)
        by_code = {r["code"]: r for r in updated}
        return [by_code.get(r["code"], r) for r in full]

    if manual_refresh:
        st.session_state["mc_last_tick_pull_ts"] = 0.0

    # === 局部刷新區：首屏雷達 ＋ 動態圖表 ＋ 四大潔淨行動分頁 ===
    def _render_live_cockpit() -> None:
        nonlocal t86_map, t86_date
        packs.clear()
        job = feeds.background_jobs().submit("t86", _fetch_twse_t86_latest_map)
        wait([job], timeout=0.12)
        t86_map, t86_date = feeds._ready(job, ({}, "★待核對"))
        sel_code = st.session_state["mc_selected_code"]
        changed = st.session_state.get("mc_scope", scope) != scope
        first_load = changed or not st.session_state.get("mc_last_tick_pull_ts")
        # R11.3：換股時整塊內容先換成骨架，避免下半部還留著上一檔的法人、防守價與目標價。
        # 所有內容畫在同一個 slot 裡，Streamlit 會立刻以骨架取代上一輪的整塊畫面。
        code_changed = st.session_state.get("mc_rendered_code") not in (None, sel_code)
        # 兩個固定位置輪流使用：同一檔的 10 秒刷新在原地更新（不閃白）；
        # 換股時改用另一個位置，舊位置立刻換成空白元件，上一檔的法人／防守價不會殘留。
        parity = int(st.session_state.get("mc_slot", 0))
        if code_changed or changed:
            parity = 1 - parity
            st.session_state["mc_slot"] = parity
        box = None
        for i in (0, 1):
            if i == parity:
                box = st.container(key=f"mc_cockpit_slot{i}")
            else:
                st.empty()
        with box:
            skel = st.empty()
        if (first_load or code_changed) and st.session_state.get("reader_view", "個股") == "個股":
            row = next((r for r in st.session_state.get("mc_watchlist") or [] if r.get("code") == sel_code), {})
            skel.markdown(chart_skeleton_html(row.get("name") or "", sel_code, _is_dark_theme()),
                          unsafe_allow_html=True)
        _refresh_ticks_if_due(_pull_live_watchlist, min_interval_sec=8.0, force=first_load)
        st.session_state["mc_scope"] = scope
        st.session_state["mc_rendered_code"] = sel_code
        t86_map, t86_date = feeds._ready(job, (t86_map, t86_date))
        skel.empty()
        with box:
            _cockpit_body(sel_code)

    def _cockpit_body(sel_code: str) -> None:

        wl = st.session_state["mc_watchlist"]
        cur = next((x for x in wl if x["code"] == sel_code), None)
        if cur is None:
            yf_tk = _to_yf_ticker(sel_code, stock_names)
            cur = {
                "code": sel_code,
                "yf_ticker": yf_tk,
                "name": stock_names.get(yf_tk, stock_names.get(sel_code, sel_code)),
                "price": None,
                "pct_change": None,
                "tags": [],
                "spark_prices": [],
                "status_label": "",
            }

        yf_tk = cur.get("yf_ticker") or _to_yf_ticker(sel_code, stock_names)
        if section == "自選股":
            if market_fn:
                market_fn()
            st.caption("點選一檔開啟個股解讀。小圖顯示近期日線，漲跌幅以各卡的報價時間為準。")
            cards = [
                {**row, "status_label": quote_status_fn(row["twse_live"])}
                if row.get("twse_live") and quote_status_fn else row
                for row in wl
            ]
            picked = _render_watchlist_cards(
                watchlist=cards,
                selected_code=sel_code,
                key_prefix="v11_wl",
            )
            if picked:
                st.session_state["reader_view"] = "個股"
                st.session_state["mc_selected_code"] = picked
                st.session_state["mc_pending_quick_code"] = picked  # V11.8.3：延後到輸入框建立前套用
                st.rerun()

            return
        hp = packs.get(sel_code)
        if hp is None or hp.get("resolved_ticker", yf_tk) != yf_tk:
            hp = _checked_history(yf_tk, bool(cur.get("market_pinned")))
        twse_live = cur.get("twse_live")
        badge = (quote_status_fn(twse_live) if twse_live and quote_status_fn
                 else cur.get("status_label", ""))
        if twse_live and not (regular_trade(twse_live, datetime.now(TAIPEI_TZ))
                              or feeds.delayed_close(twse_live, datetime.now(TAIPEI_TZ))):
            _clear_tape(sel_code)
            twse_live = None

        if section == "分時五檔":
            st.subheader(f"{cur.get('name') or sel_code}　{sel_code} · 分時五檔")
            if sel_code in RESTRICTED_CODES or sel_code in ISOLATED_CODES:
                st.warning("此標的已下市，暫停盤口顯示。")
                return
            st.caption(badge or "行情待核對")
            from desk_ui import minutes
            minutes.render(yf_tk, _is_dark_theme())
            st.caption("左邊是委買，右邊是委賣。長條越長代表掛單量越大，掛單仍可能撤回。")
            book = twse_live if "盤中即時撮合" in badge else None
            bids = list(zip(book.get("bid_prices", []), book.get("bid_vols", []))) if book else []
            asks = list(zip(book.get("ask_prices", []), book.get("ask_vols", []))) if book else []
            _render_orderbook_depth(bids=bids, asks=asks)
            with st.expander("⚡ 分時量價（區間彙總）", expanded=False):
                live_tape = st.session_state.get("mc_tick_tape", {}).get(sel_code, [])
                tape_show = live_tape if live_tape else _fetch_intraday_bar_tape(yf_tk)
                st.caption("報價間累計張數差，方向為推估" if live_tape else "5 分 K 彙總，方向由開收價推估")
                _render_tick_tape(ticks=tape_show, big_lot_threshold=50, key_prefix=f"v11_tp_{sel_code}")
            if market_fn:
                import market_live as market
                prev = float((twse_live or {}).get("yesterday_close") or 0)
                change = (float(twse_live["match_price"])/prev-1)*100 if prev > 0 else None
                market.market_chart(market_fn(), key="book", label=sel_code, pct=change, series_key=yf_tk,
                                    dark=_is_dark_theme())
            return
        from desk_ui import synchronized_frame, render as render_desk
        ew_sens_key = f"v11_ew_sens_{sel_code}"
        sens_label = st.session_state.get(ew_sens_key, "標準 5.0%")
        rev_pct = {"短波 3.5%": 3.5, "標準 5.0%": 5.0, "大波 7.5%": 7.5}.get(sens_label, 5.0)
        frame, note = synchronized_frame(hp.get("df"), twse_live, datetime.now(TAIPEI_TZ), yf_tk)
        if frame is not None and not frame.empty:
            source_day = str((cur.get("twse_live") or {}).get("date_str", ""))
            bar_day = str(frame.iloc[-1]["date"])
            if source_day and source_day != "20" + bar_day.replace("/", ""):
                badge += f" · K 線僅至 {bar_day}"
            elif hp.get("official_close") and not cur.get("twse_live") and not cur.get("status_label"):
                badge = f"證交所日報 · {bar_day} 收盤"
        if hp.get("official_close") and not note.startswith(("盤中", "收盤 ")):
            note += " · 末筆取自證交所日報"
        ew_res = analyze_elliott_wave_v11(frame, reversal_pct=rev_pct)
        restricted = sel_code in RESTRICTED_CODES or sel_code in ISOLATED_CODES
        if restricted:
            st.warning("已下市標的，僅保留歷史紀錄，不給買賣點。")
        elif _policy.leverage_text(sel_code):
            st.info(_policy.leverage_text(sel_code))
        # R11.3：主結論與主防守價（單一來源）。圖上防守線、價格位置卡、進階圖層都用同一個數字。
        from desk_ui import entry as _entry, verdict as _verdict
        entry_res = _entry.analyze(frame) if frame is not None and not frame.empty else None
        main_v = _verdict.unify(entry_res, cur.get("price"))
        # 有主結論但沒有主防守價時顯示 ★待核對，不用 ATR 試算值頂替；日線不足、沒有主結論時才沿用舊參考線
        main_stop = main_v.get("stop") if main_v else hp.get("defense_price")
        if not restricted:
            st.markdown(_verdict.banner_html(main_v, cur.get("name") or sel_code, sel_code,
                                             dark=_is_dark_theme(), stamp=badge), unsafe_allow_html=True)
        # R11.7：當日目標價與回檔放在主結論下方，不用往下捲或展開
        from desk_ui import daily_levels as _dl
        try:
            _dl_res = _dl.compute(frame, now=datetime.now(TAIPEI_TZ), live_price=cur.get("price"),
                                  is_etf=str(sel_code).startswith("00"), limit=_policy.price_limit(sel_code),
                                  prev_ref=_dl.reference_price(twse_live, datetime.now(TAIPEI_TZ)))
            from desk_ui import outlook as _ol
            _dl_res = _dl.with_probs(_dl_res, _ol.current())
        except Exception:
            _dl_res = None
        if not restricted:
            st.markdown(_dl.strip_html(_dl_res, dark=_is_dark_theme()), unsafe_allow_html=True)
            # R12.6：28 種選股法命中；背景載入，還沒好就先不顯示
            from desk_ui import screens28 as _s28
            _s28_pack, _ = _s28.ready(timeout=0.05)
            if _s28_pack:
                st.markdown(_s28.stock_html(_s28_pack, yf_tk, datetime.now(TAIPEI_TZ), dark=_is_dark_theme()),
                            unsafe_allow_html=True)
            # R14.1：六種經典策略現況；背景載入，還沒好就先不顯示
            from desk_ui import classic_page as _cp
            _cp_d = _cp.ready(timeout=0.05)
            _cp_html = _cp.stock_html(_cp_d, _cp.stock_status(_cp_d, yf_tk), datetime.now(TAIPEI_TZ))
            if _cp_html:
                st.markdown(_cp_html, unsafe_allow_html=True)
            # R15.0：籌碼與財報重點；背景載入，還沒好就只留入口按鈕
            from desk_ui import chips_page as _chips
            _chips.summary(yf_tk, _chips.from_hub(packs.get(_clean_code(yf_tk), {}).get("df")), "chips_open_hub", timeout=0.05)
        shown = not restricted and render_desk(
            frame, ew_res, note, "daily_desk_"+yf_tk, name=cur.get("name") or sel_code,
            symbol=yf_tk, status=badge, price=cur.get("price"), pct=cur.get("pct_change"),
            defense=main_stop, upper=hp.get("target_price"), tags=cur.get("tags",[]),
            institutions=t86_map.get(sel_code) if yf_tk.endswith(".TW") else None, inst_day=t86_date,
            dark="深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme","")),
            feed="每 10 秒查詢" if live_auto else "手動刷新")
        if not shown:
            st.info(note + "，互動圖暫停。請核對行情來源。")
        st.caption("僅供研究，非投資建議。盤中日 K 與暫定轉折可能變動，不做空、不當沖、不使用槓桿。")
        with st.expander("價格位置與防守區間", expanded=not shown):
            _render_hero_radar_card(
                symbol_info=cur,
                defense_price=main_stop,
                target_price=hp.get("target_price"),
                updated_at=st.session_state["mc_last_tick_str"],
                status_label=badge,
                is_live_auto=bool(live_auto),
                main_verdict=main_v,
            )
            if not restricted and twse_live and "盤中即時撮合" in badge:
                _render_orderbook_depth(
                    bids=list(zip(twse_live.get("bid_prices", []), twse_live.get("bid_vols", []))),
                    asks=list(zip(twse_live.get("ask_prices", []), twse_live.get("ask_vols", []))),
                )
    
        if market_fn:
            import market_live as market
            with st.expander("與加權同步比較 · 分時漲跌幅", expanded=False):
                prev = float((twse_live or {}).get("yesterday_close") or 0)
                change = (float(twse_live["match_price"])/prev-1)*100 if prev > 0 else None
                snap = market_fn()
                if (cur.get("confirmed_day") and snap["index"] and snap["index"]["usable"]
                        and snap["index"]["day"] == cur["confirmed_day"]
                        and snap["index"]["time"] in ("13:30:00", "13:33:00")):
                    change = cur["pct_change"]
                market.market_chart(snap, key="stock", label=sel_code,
                                    pct=change, series_key=yf_tk,
                                    dark="深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme","")))
        # 官方三大法人簡潔列
        inst_rec = t86_map.get(sel_code) if yf_tk.endswith(".TW") else None
        if inst_rec:
            from desk_ui import motion as live_motion
            st.markdown(live_motion.institutional_html(st.session_state, f"inst_{sel_code}", inst_rec,
                                                       str(t86_date), dark=_is_dark_theme()),
                        unsafe_allow_html=True)
        else:
            st.caption(f"🏦 證交所三大法人（{t86_date}）：★待核對（上櫃／ETF 或非營業日）")

        # ★ R9 進場條件檢核：用與 K 線圖相同的日線，逐項判斷目前狀況（條件檢核，不是買賣建議）
        if frame is not None and not frame.empty:
            st.markdown(_entry.checklist_html(st.session_state, f"ec_{sel_code}", _entry.analyze(frame) if entry_res is None else _verdict.with_main_stop(entry_res, main_v),
                                              dark=_is_dark_theme()), unsafe_allow_html=True)
            # R11.5：每日目標價與回檔數據（同一份日 K；參考線，不取代主防守價）
            with st.expander("📏 每日目標價與回檔數據（命中率與近 10 日）", expanded=False):
                st.markdown(_dl.html(_dl_res, dark=_is_dark_theme(), main_stop=main_stop), unsafe_allow_html=True)

        with st.expander("進階圖層　費波測距、量價與防線", expanded=False):
            if frame is not None:
                _render_aligned_chip_chart(history_df=frame, defense_price=main_stop,
                                           live_price=None, key_prefix=f"v11_cc_{sel_code}")
            if ew_res.get("has_data"):
                _render_elliott_wave_chart(ew_res)

        tab_ew, tab_sec = st.tabs(["波浪結構", "族群熱力"], key="mc_chart_sections", on_change="rerun")

        with tab_ew:
            st.caption("波浪與費波是結構參考，裡面的「防守／支撐」價位都是參考線，不是停損；"
                       "進出場以上方主結論與主防守價為準。")
            chosen_sens = _safe_segmented_control(
                "波浪轉折靈敏度",
                options=["短波 3.5%", "標準 5.0%", "大波 7.5%"],
                default=sens_label,
                key=ew_sens_key,
            )
            chosen_rev = {"短波 3.5%": 3.5, "標準 5.0%": 5.0, "大波 7.5%": 7.5}.get(chosen_sens, 5.0)
            if chosen_rev != rev_pct:
                ew_res = analyze_elliott_wave_v11(frame, reversal_pct=chosen_rev)
            if ew_res.get("has_data"):
                _render_elliott_wave_cards(ew_res)
            else:
                st.info(ew_res.get("reason", "★待核對：歷史資料不足。"))

        if tab_sec.open:
            with tab_sec:
                st.caption("台股 8 大核心族群代表股平均漲跌幅與領漲指標（紅漲綠跌）")
                _render_sector_heatmap(_fetch_sector_heatmap_snapshot())

    if hasattr(st, "fragment") and live_auto:
        @st.fragment(run_every=10)
        def _v11_live_fragment() -> None:
            _render_live_cockpit()

        _v11_live_fragment()
    else:
        _render_live_cockpit()
