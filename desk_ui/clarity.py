"""V11.12.0 Clarity v2 — 易讀易懂白話導覽、視覺化緩衝條與 10 秒術語圖解小詞典。

設計原則：
- 不刪減任何現有 20 項專業功能；以「4 大任務人話入口 + 白話好讀模式開關」大幅降低閱讀門檻。
- 嚴守台股紅漲（#C8233F / #F26B7E）綠跌（#047857 / #36C999）與 WCAG AA 對比標準。
- 資料缺失一律顯示 ★待核對，絕不補猜數字；所有動效皆受 prefers-reduced-motion 保護。
- 嚴守現股波段紀律：不做空、不當沖、零槓桿。
"""
from __future__ import annotations

import math
from html import escape

import streamlit as st

REFRESH_REVISION = "11120-r190"

JOURNEYS: tuple[tuple[str, str, str, str], ...] = (
    ("1", "今日 30 秒總覽", "大盤安不安全・101 檔速覽", "daily_warroom_report"),
    ("2", "查個股怎麼操作", "能不能買・主防守價・健檢", "mobile_chip_live"),
    ("3", "顧我的持股清單", "自訂清單管理・持股巡檢", "my_list"),
    ("4", "進階研究與風控", "十大指標・選股・美股期貨", "stock_analysis_v117"),
)

# 對應 _NAV_GROUPS 全 20 個功能頁的白話 3 秒導讀
PAGE_GUIDES: dict[str, tuple[str, str, str]] = {
    "mobile_chip_live": ("② 查個股怎麼操作", "先看最上方「主結論」與右側「主防守價」", "沒跌破防守價就不慌張；下方 8 項健檢幫你確認有沒有追高風險。"),
    "live_watch": ("① 今日 30 秒總覽", "先看盤勢脈動六問與上漲家數比例", "超過一半股票上漲代表盤勢健康，不是只有權值股撐盤。"),
    "events": ("④ 進階研究與風控", "快速確認近 7 日法說會與重大外電事件", "遇到財報或法說前夕波動較大，部位別一次打滿。"),
    "daily_warroom_report": ("① 今日 30 秒總覽", "30 秒看完跨市燈號、參考現金比例與 101 檔紅綠燈", "先看綠／黃／紅燈決定今天心態，再往下查想買的個股位階。"),
    "my_list": ("③ 顧我的持股清單", "把你最關心的股票放進自訂清單", "一鍵戰報與盤中熱磚都會優先照這份清單排序顯示。"),
    "tw_stock": ("② 查個股怎麼操作", "輸入代號，先核對「主結論」與「主防守價」", "全站規則：月線之下先等站回，衝突時一律以主結論為準。"),
    "stock_analysis_v117": ("④ 進階研究與風控", "進階技術工作台：十大指標 × 葛蘭碧八大法則", "適合想深入核對 KD、MACD、布林與扣抵價轉折時使用。"),
    "us_stock": ("④ 進階研究與風控", "追蹤美股領頭羊，提前看台股供應鏈風向", "輝達、費半、台積電 ADR 走強時，隔日台股電子權值勝率較高。"),
    "etf": ("② 查個股怎麼操作", "市值型／高股息 ETF 穩健位階檢核", "ETF 波動較溫和，重點看是否站穩月線與主防守價緩衝。"),
    "tw_futures": ("④ 進階研究與風控", "台指期日夜盤風向參考（純判讀、不做槓桿）", "夜盤漲跌有助於預判次日開盤情緒，現股操作仍看收盤防線。"),
    "us_futures": ("④ 進階研究與風控", "那指／標普／費半期貨盤前溫度計", "用來提早感知隔夜美股波動，避免開盤情緒化追高殺低。"),
    "quant_suite": ("④ 進階研究與風控", "101 檔合理估值與量化體質總檢", "週末做功課找「合理價位＋趨勢轉強」候選股的好幫手。"),
    "twse_screener": ("④ 進階研究與風控", "全市場上市股條件篩選（本益比・殖利率・法人連買）", "篩完後點回個股頁核對主防守價，高殖利率 ≥10% 會自動提醒留意。"),
    "research_desk": ("④ 進階研究與風控", "月營收、財報、除息與籌碼閱讀器", "集中檢視公司基本面成長是否跟得上股價表現。"),
    "ai_team": ("④ 進階研究與風控", "AI 選股團隊：一句話選股、分析師分工、多空辯論", "輸入條件後先核對「我這樣理解」，再點一檔看正反兩面；只排研究順序，不是買賣建議。"),
    "ai_agents": ("④ 進階研究與風控", "AI 多代理研究總部（整合基本面・技術面・籌碼面）", "提供結構化輔助筆記，最終進出場紀律仍以主防守價為準。"),
    "market": ("④ 進階研究與風控", "台股體質與族群輪動雷達", "一眼找出資金正集中流入的強勢族群，避開弱勢板塊。"),
    "tradermonty_suite": ("④ 進階研究與風控", "交易員倉位與風險控管檢核", "進場前先算好單筆最大可承受虧損，守住本金就能長久留場。"),
    "forex": ("④ 進階研究與風控", "外匯（美元／台幣／日圓）與 VIX 恐慌水位", "VIX 低於 20 屬平靜區間；若升破 25 建議提高現金比例保護資產。"),
    "chips": ("② 查個股怎麼操作", "一頁看完法人、大戶、資券、營收、獲利、股利與估值", "先看總覽那幾句話，再點有「留意」的項目；項目多寡不等於漲跌機率。"),
    "classic_strategies": ("④ 進階研究與風控", "六種經典策略每天收盤後自動模擬，附 2 年回測", "先看「有沒有通過驗證」；沒通過代表過去贏不了單純抱 0050，別照著做。"),
    "paper_futures": ("④ 進階研究與風控", "微台自動交易模擬：30 天重播、即時模擬、回測與風控", "先看「重播」了解策略怎麼進出，再看「實單準備」過了幾關；全部是模擬，不會下單。"),
    "ma_touch": ("④ 進階研究與風控", "均線盯盤：台指與個股回到長均線守不守得住，附海外市場對開盤的影響", "只當盯盤工具；589 天回測沒有比隨機進場好，不要當買點。"),
    "minute_k": ("② 查個股怎麼操作", "個股 1 分 K：輸入代號，看當天每一分鐘的走勢與發生過的事", "只呈現行情，不給買賣點；1 分 K 當沖做法扣成本後沒有測出穩定獲利。"),
    "sim_monitor": ("③ 顧我的持股清單", "模擬盤部位績效與防守價紀律追蹤", "用來演練紀律執行與檢視歷史策略勝率，不做真實融資槓桿。"),
}

PLAIN_GLOSSARY: tuple[tuple[str, str, str], ...] = (
    ("主防守價", "這檔股票的關鍵安全地板。只要收盤價還站在此價位之上，原本的波段結構就沒壞。", "實戰用法：收盤跌破才照紀律減碼保護本金；盤中上下洗盤不必驚慌。"),
    ("VIX 市場恐慌度", "衡量華爾街投資人緊張程度的體溫計。20 以下平靜安全、20–25 警戒、25 以上恐慌升高。", "實戰用法：VIX 升高時拉高現金比例，不要一次把資金打滿。"),
    ("MA20（月線）", "過去 20 個交易日（約一個月）市場買進這檔股票的平均成本線。", "實戰用法：站穩月線之上代表多數人獲利、賣壓輕；月線之下先等站回。"),
    ("RS 相對強度", "把這檔股票跟全台灣上市櫃股票比績效後的百分位排名（滿分 99）。", "實戰用法：RS 85 代表跑贏全市場 85% 的股票，屬於強勢領漲族群。"),
    ("明日扣抵價", "明天計算月線時，會被移出去的那一天（20 天前）的舊收盤價。", "實戰用法：只要明天收盤價高於扣抵價，月線就會自動往上彎幫股價撐腰。"),
    ("正乖離", "目前股價跑得比月線快了多少百分比。正乖離過大代表短線衝太快。", "實戰用法：正乖離過高時別硬追高，耐心等股價拉回靠近支撐再分批。"),
    ("ATR 日波動", "這檔股票平均每天正常上下震盪的幅度百分比。", "實戰用法：ATR 越高（如 >3.5%）代表股性活潑，單筆部位應適度縮小。"),
    ("布林帶反彈", "跌到近 20 天正常波動範圍之外，收盤又站回來，賭一小段反彈。", "實戰用法：適合區間整理，持續下跌時會一路失靈。圖解在「量化 › 經典策略 › 策略解說」。"),
    ("唐奇安突破", "收盤創 20 天新高就跟進，跌破 10 天新低就離開。", "實戰用法：多數突破會失敗，靠少數大波段補回來；盤整時容易連續停損。"),
    ("EMA 交叉", "20 日指數均線由下往上穿過 50 日均線，俗稱黃金交叉。", "實戰用法：方向較明確，但一定晚進晚出，不是起漲點。"),
    ("移動止損", "停損價跟著股價往上移，只上不下，碰到就出場。", "實戰用法：不用猜高點；股性太活潑的股票容易被洗出場。"),
    ("MACD 動量", "多頭趨勢中休息一段後，上漲力道重新轉強時跟進。", "實戰用法：柱狀體轉負就離開；沒有方向的盤整會來回小賠。"),
    ("缺口回補", "開盤大跌留下缺口，但當天收紅，賭股價補回缺口。", "實戰用法：缺口不一定會補，停損和 10 天期限要先設好。"),
    ("★待核對（資料紅線）", "當證交所／外部資料源暫時斷線、延遲或驗算未通過時的誠實標示。", "實戰用法：系統絕不亂猜數字；看到 ★待核對請稍候重整，嚴守不做空／不當沖／零槓桿。"),
)


def clarity_guide_html(cur_mode: str, *, dark: bool = False) -> str:
    """回傳當前頁面的白話 3 秒閱讀導引條（含動態呼吸狀態點）。"""
    step, headline, tip = PAGE_GUIDES.get(
        cur_mode,
        ("① 決策站導覽", "先看主結論與主防守價，再展開進階指標", "嚴守現股波段紀律：不做空、不當沖、零槓桿。"),
    )
    cls = "cl-guide cl-enter cl-dark" if dark else "cl-guide cl-enter"
    return (
        f'<section class="{cls}" aria-label="白話閱讀導引">'
        f'<div class="cl-guide-left">'
        f'<span class="cl-step-pill"><span class="cl-live-dot" aria-hidden="true"></span>{escape(step)}</span>'
        f'<div><div class="cl-guide-text"><b>3 秒看懂這頁：</b>{escape(headline)}</div>'
        f'<div class="cl-guide-sub">{escape(tip)}</div></div>'
        f'</div></section>'
    )


def buffer_meter_html(price: float | None, stop: float | None, *, dark: bool = False) -> str:
    """把現價與主防守價的安全距離視覺化為動態緩衝進度條（缺資料回傳 ★待核對）。"""
    ink = "#F0F3F6" if dark else "#14171A"
    sub = "#9AA5B4" if dark else "#4A5460"
    if (
        price is None
        or stop is None
        or not (math.isfinite(price) and math.isfinite(stop))
        or price <= 0
        or stop <= 0
        or stop >= price
    ):
        return (
            f'<div class="cl-meter-wrap" style="font-size:11.5px;color:{sub}">'
            f'緩衝距離：<b>★待核對</b></div>'
        )
    buf_pct = (price - stop) / price * 100.0
    # 0% ~ 10% 對應安全緩衝長度（上限 100%）
    fill_pct = max(6.0, min(100.0, buf_pct * 10.0))
    if buf_pct >= 4.0:
        color = "#F26B7E" if dark else "#C8233F"
        note = f"緩衝 {buf_pct:.1f}%（相對充裕）"
    elif buf_pct >= 2.0:
        color = "#E8A849" if dark else "#B45309"
        note = f"緩衝 {buf_pct:.1f}%（留意守線）"
    else:
        color = "#36C999" if dark else "#047857"
        note = f"緩衝僅 {buf_pct:.1f}%（逼近防守線）"
    dk = " cl-dark" if dark else ""
    return (
        f'<div class="cl-meter-wrap{dk}" role="meter" aria-valuemin="0" aria-valuemax="10" '
        f'aria-valuenow="{buf_pct:.1f}" aria-label="{escape(note)}">'
        f'<div style="display:flex;justify-content:space-between;font-size:11px;color:{sub};margin-bottom:3px">'
        f'<span>防守緩衝</span><span style="color:{ink};font-weight:700;font-family:\'JetBrains Mono\',monospace">{escape(note)}</span></div>'
        f'<div class="cl-meter-track"><div class="cl-meter-fill" style="width:{fill_pct:.1f}%;background:{color}"></div></div>'
        f'</div>'
    )


def speedometer_svg(value: float | None, lo: float, hi: float, *, label: str = "", dark: bool = False) -> str:
    """動態半圓儀表板 SVG（指針具平滑擺動動畫，缺數值時顯示 ★待核對）。"""
    ink = "#F0F3F6" if dark else "#14171A"
    sub = "#9AA5B4" if dark else "#4A5460"
    good = "#36C999" if dark else "#047857"
    warn = "#E8A849" if dark else "#B45309"
    bad = "#F26B7E" if dark else "#C8233F"
    ok = value is not None and math.isfinite(value) and hi > lo
    t = 0.0 if not ok else max(0.0, min(1.0, (float(value) - lo) / (hi - lo)))
    deg = -90.0 + 180.0 * t
    val_txt = (f"{float(value):+.1f}" if lo < 0 else f"{float(value):.1f}") if ok else "★待核對"
    needle = (
        f'<g class="cl-needle" style="--cl-deg:{deg:.1f}deg;transform:rotate({deg:.1f}deg);transform-origin:70px 66px">'
        f'<line x1="70" y1="66" x2="70" y2="22" stroke="{ink}" stroke-width="3" stroke-linecap="round"/></g>'
        f'<circle cx="70" cy="66" r="5" fill="{ink}"/>'
    ) if ok else ""
    return (
        f'<svg viewBox="0 0 140 84" width="140" height="84" role="img" aria-label="{escape(label)} {escape(val_txt)}">'
        f'<path d="M18,66 A52,52 0 0 1 54,17" fill="none" stroke="{good}" stroke-width="10" stroke-linecap="round"/>'
        f'<path d="M58,16 A52,52 0 0 1 82,16" fill="none" stroke="{warn}" stroke-width="10"/>'
        f'<path d="M86,17 A52,52 0 0 1 122,66" fill="none" stroke="{bad}" stroke-width="10" stroke-linecap="round"/>'
        f'{needle}'
        f'<text x="70" y="81" text-anchor="middle" font-size="11" font-weight="700" fill="{sub}" '
        f'font-family="JetBrains Mono, monospace">{escape(val_txt)}</text></svg>'
    )


def glossary_cards_html(*, dark: bool = False) -> str:
    """回傳 10 秒白話圖解術語卡片網格。"""
    dk = " cl-dark" if dark else ""
    cards = "".join(
        f'<div class="cl-gloss-card{dk}">'
        f'<div class="cl-gloss-term">{escape(term)}</div>'
        f'<div>{escape(desc)}</div>'
        f'<div class="cl-gloss-tip">{escape(tip)}</div></div>'
        for term, desc, tip in PLAIN_GLOSSARY
    )
    return f'<div class="cl-gloss-grid" role="region" aria-label="白話術語小詞典">{cards}</div>'


def render_clarity_bar(cur_mode: str, *, dark: bool = False) -> bool:
    """在主導覽列下方繪製「白話好讀模式切換 ＋ 4 大任務直達 ＋ 3 秒閱讀導引 ＋ 白話圖解小詞典」。"""
    st.session_state.setdefault("v2_plain_mode", True)
    c_tgl, c_gl = st.columns([1.45, 1.0])
    with c_tgl:
        plain = st.toggle(
            "白話好讀模式（3 秒結論＋4 任務捷徑）",
            key="v2_plain_mode",
            help="開啟後顯示 4 大任務一步直達按鈕與每頁 3 秒閱讀提示；關閉即切回極簡專業終端畫面。",
        )
    with c_gl:
        with st.popover("10 秒白話圖解詞典", use_container_width=True):
            st.markdown(glossary_cards_html(dark=dark), unsafe_allow_html=True)

    if plain:
        j_cols = st.columns(4)
        for col, (num, title, sub, target_mode) in zip(j_cols, JOURNEYS):
            is_cur = (
                (num == "1" and cur_mode in ("daily_warroom_report", "live_watch"))
                or (num == "2" and cur_mode in ("mobile_chip_live", "tw_stock", "etf"))
                or (num == "3" and cur_mode in ("my_list", "sim_monitor"))
                or (num == "4" and cur_mode not in ("daily_warroom_report", "live_watch", "mobile_chip_live", "tw_stock", "etf", "my_list", "sim_monitor"))
            )
            if col.button(
                f"{num}. {title}",
                key=f"v2_journey_{num}",
                type="primary" if is_cur else "secondary",
                help=sub,
                use_container_width=True,
            ):
                if cur_mode != target_mode:
                    st.session_state.main_mode = target_mode
                    st.rerun()
        st.markdown(clarity_guide_html(cur_mode, dark=dark), unsafe_allow_html=True)
    return bool(plain)
