"""R13.1：進站提醒——看盤路徑、各功能指引、最新更新。

- 第一次進站：先選路徑（新手／進階／老手／新功能巡禮）。
- 已看過導覽的人：有新功能時才跳一次「最新更新」，看過就不再跳（記在這台瀏覽器的 mqd_seenNews）。
- 更新內容只改 UPDATES；NEWS_ID 取最上面一則，小修正不加新的一則就不會打擾使用者。
- 各頁說明沿用 muse.HINTS3，不另寫一份，避免兩邊不一致。
"""
from __future__ import annotations

from html import escape

import streamlit as st

from . import muse

REFRESH_REVISION = "11120-r190"

# 新的放最上面。kind：新功能／改版／修正；new＝新手怎麼用；pro＝老手重點；mode＝前往的頁面
UPDATES = [
    dict(ver="R19.0", date="01/02", kind="新功能", title="個股1分K：輸入代號，看每一分鐘的走勢",
         new="到「即時 › 個股1分K」，選股票或直接打代號。上面寫現價和均價線差多少，下面列出當天發生過的事。",
         pro="Yahoo 1 分 K 加上證交所即時報價補最近幾分鐘，來源分開標示；早盤、午間一鍵切換，可下載 CSV。1 分 K 當沖做法扣成本後沒有測出穩定獲利。", mode="minute_k"),
    dict(ver="R18.2", date="01/02", kind="新功能", title="台指夜盤＋美股：大盤漲跌機率與目標價機率",
         new="打開「全球市場」，直接看下一個交易日收漲、收跌的機率，以及夜盤和美股現在的漲跌代表什麼。清晨 5 點後看最準。",
         pro="沒看過的 467 日方向命中 75%（舊版 69%）；R1／S1 改為估計機率。影響多在開盤就反映，開盤後方向命中只有 48%，不適合追價。", mode="live_watch"),
    dict(ver="R18.0", date="12/30", kind="新功能", title="均線盯盤：台指與個股回到長均線守不守得住",
         new="到「量化 › 均線盯盤」，先看最上面那句現在狀態。低於均線就不進場。它只幫你盯盤，不是買點。",
         pro="附 589 天回測：碰線守住沒有比隨機進場好，因此不接任何自動進場。那斯達克只影響台股開盤跳空，09:30 後幾乎沒有關聯。", mode="ma_touch"),
    dict(ver="R17.5", date="12/27", kind="新功能", title="微台回測新增壓力測試與五段表現",
         new="到「量化 › 微台模擬 › 回測」，點選策略，比較成本加倍或慢一根成交的影響。手機也能逐段查閱報酬。",
         pro="五段分別空手起算，原有三段沿用資產曲線。缺資料會標示待核對。僅供模擬，過去績效不代表未來。", mode="paper_futures"),
    dict(ver="R17.4", date="12/27", kind="新功能", title="AI 選股團隊：一句話選股、分析師分工、多空辯論",
         new="「量化 › AI選股團隊」直接打「ROE 超過 15%、近三年獲利持續成長」，就會列出符合的股票。看不懂的字會告訴你，不會亂猜。",
         pro="五位分析師各看各的資料，反方逐一質疑，風險管理員排研究順序；可存自己的選股技能，追蹤後和同期 0050 比較。不需要金鑰。", mode="ai_team"),
    dict(ver="R17.0", date="12/26", kind="新功能", title="微台自動交易模擬：重播、即時模擬與風控",
         new="「量化 › 微台模擬」按播放，就能看五個策略最近 30 天怎麼進場、加碼和出場。全部是模擬，不會真的下單。",
         pro="每策略 3 口、合計 10 口、單日虧 5% 停到隔天；含回測三段檢查、六項上線關卡、逐筆對帳與斷線恢復。12/28 起每天累積模擬紀錄。", mode="paper_futures"),
    dict(ver="R16.3", date="12/26", kind="新功能", title="一鍵戰報加入 AI 解讀，盤前與假日也有大盤情境",
         new="戰報新增「AI 解讀這份戰報」，用白話整理訊號一致與矛盾的地方。沒有金鑰也能複製「分析包」，貼到其他 AI 使用。",
         pro="AI 只能引用戰報已核對的數字，回覆會自動核對；2 年期美債改接財政部官方資料；燈號列出是哪一條規則觸發。", mode="daily_warroom_report"),
    dict(ver="R16.0", date="12/25", kind="新功能", title="籌碼財報全模組升級：體質健檢、屬性雷達與多副圖 K 線",
         new="「籌碼財報」新增體質與屬性雷達（波段價值／長期存股／短線價差）、多空條件拔河條，以及清單「持股體檢」風格契合度圓環。",
         pro="補齊 1/3/5/10/20/60 日籌碼日報與土洋對作判讀、資券五視角與估算維持率、集保 15 級距金字塔、營收季節性疊圖、損益矩陣與雙副圖 K 線＋分價量 POC。", mode="chips"),
    dict(ver="R15.3", date="12/25", kind="新功能", title="快速選股、族群資金、填息天數與行事曆",
         new="「籌碼財報 › 清單選股」按一下就能找出外資投信同步買、穩定配息等股票，也能看錢流向哪個族群、最近誰要除息。",
         pro="新增填息率與天數、股利試算、週轉率、波動率、2～4 檔走勢比較，並估算注意股離處置還差幾次。", mode="chips"),
    dict(ver="R15.0", date="12/25", kind="新功能", title="籌碼與財報全覽",
         new="一檔股票的法人、大戶、融資、營收、獲利、股利和貴不貴，先用幾句白話講完，再看圖。",
         pro="資料每晚自動更新：外資持股、借券、當沖比重、大戶級距、近 3 年本益比位置、同族群比較與 99 檔排序。", mode="chips"),
    dict(ver="R14.3", date="12/25", kind="新功能", title="策略解說：六種經典策略圖解",
         new="每種策略用一句話、一張圖和一步一步的例子說明，也寫出什麼時候會失靈。",
         pro="示意圖由正式回測引擎算出進出場，並附這個策略在本站的實際成績與虧損比例。", mode="classic_strategies"),
    dict(ver="R14.1", date="12/25", kind="新功能", title="個股頁加上六種經典策略",
         new="台股診斷、ETF 與行動籌碼室都會列出這檔符合哪幾種策略、離條件還差多少。先看「2 年回測驗證」有沒有通過。",
         pro="模擬帳戶 12/28 起逐日記帳，寫下就不重算；經典策略頁可用策略與狀態篩選全部股票。", mode="tw_stock"),
    dict(ver="R14.0", date="12/25", kind="新功能", title="經典策略：六種策略每日自動模擬",
         new="布林帶、唐奇安、EMA、移動止損、MACD、缺口回補，每天收盤後自動算好。先看有沒有「通過驗證」。",
         pro="2 年回測含成本、漲跌停與部位上限，分 60／20／20 三段對照 0050；回撤 15% 緊急停止且不自動恢復。", mode="classic_strategies"),
    dict(ver="R13.4", date="12/24", kind="改版", title="全站換新外觀，深色主題修正",
         new="配色改為暖白與深青，主防守價與大盤目標價放大，更容易找到。漲跌顏色不變：紅漲、綠跌。",
         pro="數字改用等寬字，方便上下比對；機構深色主題的展開區塊、視窗與選單改回深底淺字。", mode=None),
    dict(ver="R13.1", date="12/23", kind="改版", title="進站導覽：各功能指引與最新更新",
         new="按「🧭 導覽・更新」就能查每一頁在做什麼、先看哪裡，也能直接跳過去。",
         pro="有新功能才提醒一次，看過就不再跳；新功能巡禮 5 步看完。", mode=None),
    dict(ver="R13.0", date="12/23", kind="改版", title="美股與 VIX 標出收盤日期",
         new="數字旁邊會寫是哪一天的收盤。看到「資料慢」或「★待核對」，先不要拿它做決定。",
         pro="三大指數日期不同時不計隔夜分數；VIX 落後時分級與部位上限仍沿用舊值，畫面會提醒。", mode="stock_analysis_v117"),
    dict(ver="R12.8", date="12/23", kind="修正", title="十大指標×葛蘭碧：校正三個進出場門檻",
         new="「回檔支撐反彈」「爆量不漲」「量能確認」的判斷更準；仍是條件檢核，不是進場訊號。",
         pro="以 12/23 的 99 檔校正：回檔看當日低點、爆量不漲看 0.5% 與收盤、縮量看 1.2 倍均量。", mode="stock_analysis_v117"),
    dict(ver="R12.6", date="12/23", kind="新功能", title="28 種選股法掃全市場",
         new="選一種方法就能看到符合的股票，再帶到台股診斷看主結論與防守價。",
         pro="多種方法可取交集或聯集、匯出 CSV；另有每種方法 20 個交易日的實際績效與我的清單健檢。", mode="twse_screener"),
    dict(ver="R12.5", date="12/23", kind="新功能", title="美股 23 小時交易時段列",
         new="全站最上方直接看美股現在是夜盤、盤前、正規盤還是盤後，以及還有多久切換。",
         pro="時間都換算成台灣時間，已處理提早收盤、休市與日光節約時間。", mode="mobile_chip_live"),
    dict(ver="R12.5", date="12/23", kind="新功能", title="大盤目標價與回檔機率，每頁都看得到",
         new="進站先看大盤上檔目標與回檔支撐，知道今天的位置。",
         pro="附過去 60 個交易日的觸及比例與回檔統計；是歷史比例，不是保證。", mode="live_watch"),
    dict(ver="R12.3", date="12/23", kind="改版", title="主結論與主防守價只有一個",
         new="同一檔股票看到不同說法時，以最上方的「主結論」和防守價為準。",
         pro="盤中價離開日線收盤時重算防守價；算不出來就標★待核對，並暫停部位試算。", mode="mobile_chip_live"),
    dict(ver="R11.7", date="12/22", kind="新功能", title="個股當日目標價與回檔支撐",
         new="在主結論正下方，直接看上檔目標與回檔支撐；價位是參考線。",
         pro="展開可看近 60 日命中率與近 10 日對照；除權息日按參考價換算。", mode="mobile_chip_live"),
]
NEWS_ID = UPDATES[0]["ver"]
NEW_MODES = {u["mode"] for u in UPDATES if u["kind"] == "新功能" and u["mode"]}

# 不屬於單一頁面、全站都有的功能
EVERYWHERE = [
    ("🇺🇸 美股時段列", "最上方。看美股現在的時段與切換倒數，都是台灣時間。"),
    ("🎯 大盤目標價與回檔", "首頁是大卡，其他頁是一行；上檔目標、回檔支撐與目前回檔幅度。"),
    ("📖 名詞白話", "RSI、ATR、VWAP 這類名詞，用一句話說明。"),
    ("看盤 SOP", "導覽列下方。六個步驟由淺入深，還有指標與 K 棒圖解。老手可在裡面關閉新手提示。"),
    ("★待核對", "查不到，或日期對不上的資料會這樣標；看到就先不要拿它做決定。"),
]


def update_text(u) -> str:
    return f"**{u['kind']}｜{u['title']}**（{u['ver']}・{u['date']}）\n- 🌱 新手：{u['new']}\n- ⚡ 老手：{u['pro']}\n"


def log_markdown() -> str:
    """系統設定的更新日誌最上方，與進站提醒同一份內容。"""
    return "### V11.12.0 最新更新\n\n" + "\n".join(update_text(u) for u in UPDATES)


def should_open(stored, *, already: bool) -> str | None:
    """進站要不要自動開啟：first＝第一次來；news＝有沒看過的更新；None＝不打擾。瀏覽器尚未回報時不動作。"""
    if already or not isinstance(stored, dict):
        return None
    if not stored.get("guide_done"):
        return "first"
    return "news" if stored.get("seen_news") != NEWS_ID else None


def close():
    """使用者關閉視窗或按下任一選項：才算看過這一版更新。"""
    st.session_state["mqd_welcome"] = None
    st.session_state["_mqd_news_save"] = True


def _go(mode):
    close()
    st.session_state.main_mode = mode
    st.rerun()


def _paths():
    st.markdown("這裡有完整的 101 檔監控清單，也可以在「⭐ 我的清單」自己加入、刪減。"
                "選一條路徑，我一步一步帶你走；隨時可跳過。")
    for key, (label, route, _) in muse.TOURS.items():
        if st.button(f"{label}\n\n{route}", key=f"mqd_path_{key}", width="stretch"):
            close()
            muse.start_tour(key)
            st.rerun()
    if st.button("先自己逛逛", key="mqd_path_skip", width="stretch"):
        close()
        st.session_state["mqd_guide_done"] = True
        st.rerun()


def _features(groups):
    view = st.radio("說明方式", ["🌱 新手", "⚡ 老手"], horizontal=True, key="news_level",
                    index=0 if st.session_state.get("sop_novice", True) else 1)
    names = [*groups, "🌐 全站都有"]
    grp = st.radio("分類", names, horizontal=True, key="news_group")
    if grp not in groups:
        st.markdown("\n".join(f"- **{n}**：{t}" for n, t in EVERYWHERE))
        return
    for label, mode in groups[grp]:
        what, first, pro = muse.HINTS3[mode]
        new = "　🆕" if mode in NEW_MODES else ""
        body = f"👀 {what}\n\n" + (f"👉 {first}" if view.endswith("新手") else f"⚡ {pro}")
        with st.container(border=True):
            st.markdown(f"**{label}**{new}\n\n{body}")
            if st.button("前往這一頁", key=f"news_go_{mode}", width="stretch"):
                _go(mode)


def _updates():
    st.caption("只列會影響你怎麼看盤的更新；完整紀錄在「系統設定 › 更新日誌」。")
    if st.button("🆕 帶我走一遍新功能", key="news_tour", type="primary", width="stretch"):
        close()
        muse.start_tour("news")
        st.rerun()
    for i, u in enumerate(UPDATES):
        with st.container(border=True):
            st.markdown(update_text(u))
            if u["mode"] and st.button("去看看", key=f"news_up_{i}", width="stretch"):
                _go(u["mode"])


TABS = ["看盤路徑", "各功能指引", "最新更新"]


def _body(groups, start):
    a, b, c = st.tabs(TABS, default=start)
    with a:
        _paths()
    with b:
        _features(groups)
    with c:
        _updates()


@st.dialog("👋 歡迎：選一條看盤路徑", on_dismiss=close)
def _first(groups):
    _body(groups, TABS[0])


@st.dialog("🆕 最近更新了什麼", on_dismiss=close)
def _news(groups):
    _body(groups, TABS[2])


@st.dialog("🧭 導覽與功能指引", on_dismiss=close)
def _menu(groups):
    _body(groups, TABS[0])


def open_dialog(kind, groups):
    """kind：first／news／menu。進站時元件回報會讓整頁多重繪幾次，所以每次重繪都要再叫一次，直到使用者關閉。"""
    {"first": _first, "news": _news}.get(kind, _menu)(groups)
