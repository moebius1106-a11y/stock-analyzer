# Antigravity 專案轉移與深度優化規格書（stock-analyzer V10.29）

本文件專為 **Antigravity IDE** 讀取本封包（`stock-analyzer-v1029.zip`）後接手介面精緻化、Skill 掛載與功能深化而編寫。本封包已將完整可運行的 **V10.27 股期決策旗艦站**、**V10.28 行動即時籌碼決策室（籌碼K線 × 三竹股市 × iPhone/Android 雙平台局部刷新）** 與 **V10.29 艾略特波浪理論（Elliott Wave Theory）結構拆解與三指標交叉校驗引擎** 完成實碼整併，並通過全專案語法與邏輯測試。

---

## 一、 專案檔案架構地圖（V10.29）

```text
stock-analyzer-main/
├── app.py                        # 主入口（掛載 14 大模式 + 診斷頁內嵌艾略特波浪面板 + iOS/Android 基礎 CSS）
├── mobile_chip_hub.py            # [V10.28/V10.29] 行動即時籌碼決策室（串接 TWSE 即時、T86 法人、五檔、逐筆、艾略特波浪、@st.fragment）
├── ui_mobile/                    # [Antigravity 視覺精修核心區] 行動優先 UI 元件套件
│   ├── __init__.py               # 統一匯出所有元件與色彩常數
│   ├── styles.py                 # iPhone iOS / Android 雙平台 CSS、Safe Area、16px 防放大、tabular-nums、波浪卡片樣式
│   ├── state_sync.py             # Session State 初始化、單一時間戳守衛 refresh_ticks_if_due、版本安全膠囊切換器
│   ├── radar_header.py           # 首屏一秒定多空防線雷達卡（含禁區/隔離紅框攔截與 00631L 提醒）
│   ├── chip_chart.py             # Plotly 主副圖時間軸對齊互動圖（K線+5/20MA+防守線 / 副圖切換 + Altair 備援）
│   ├── elliott_wave.py           # [V10.29 NEW] 艾略特波浪理論（1-2-3-4-5 / A-B-C 偵測、鐵律/費波位、MA×量能×MACD 交叉校驗、主觀防呆）
│   ├── watchlist_cards.py        # 自選股雙排緊湊卡片（左標籤 / 中 SVG 迷你走勢 / 右紅綠價塊 + 快速過濾）
│   ├── orderbook_depth.py        # 三竹風格：上下五檔掛單量能與委買賣比例條
│   ├── tick_tape.py              # 三竹風格：盤中增量逐筆／分時成交明細（含「只看大單」開關）
│   └── sector_heatmap.py         # 籌碼K線×三竹風格：台股 8 大核心族群熱力格
├── quant_enhancer.py             # [LOGIC FREEZE] V10.25 八大核心量化選股、DCF、VCP、CANSLIM、熔斷風控
├── research_desk.py              # [LOGIC FREEZE] V10.26 彭博平替 9 頁跨市場研究台
├── tradermonty_suite.py          # [LOGIC FREEZE] V10.27 交易員風控與出場工具鏈
├── ai_research_agents.py         # [LOGIC FREEZE] 八大機構級 AI 研究員工作總部
├── next_day_forecast.py          # [LOGIC FREEZE] Walk-Forward Ridge 次日開盤預測
├── taiex_19modules.py            # [LOGIC FREEZE] 紅黃綠燈與 LINE 純文字戰情輸出
├── keep_alive_daemon.py          # [LOGIC FREEZE] 24/7 保活腳本
├── .github/workflows/keep_alive.yml # [LOGIC FREEZE] 雲端每 25 分鐘自動喚醒排程
├── .streamlit/config.toml        # Streamlit 主題與伺服器設定
├── requirements.txt              # 已含 plotly>=5.24.0 與 streamlit>=1.40.0,<2.0.0
└── CHANGELOG.md                  # 已更新至 V10.29
```

---

## 二、 最高紅線與邏輯凍結清單（Logic Freeze & Guardrails）

Antigravity 在套用任何 UI/UX、動畫或版面 Skill 進行美化改版時，**必須 100% 遵守以下規則**：

1. **既有 13 大模式零破壞**：不可刪除或破壞 `app.py` 既有的 13 個 `main_mode`、`fetch_twse_realtime`、`fetch_twse_market_dashboard`、`fetch_and_calc`、個人偏好備份碼機制、以及底部的 `_auto_session_keep_alive_fragment` 24/7 防休眠心跳。
2. **投資合規與風控紅線**：
   - 全站僅供量化研究參考，非投資建議；**絕不做空、不放空、不當沖、零融資融券槓桿**。
   - **永久禁區自動攔截**：`3443`、`3037`、`3374`、`5274` 必須維持紅框攔截提示。
   - **風險隔離警示**：`2314`、`76101` 必須維持警示提示。
   - **特定標的紀律**：`00631L` 必須維持「嚴禁再加碼、嚴禁攤平」提示。
   - **資料品管（No Hallucination）**：所有即時價格、五檔掛單、法人籌碼、波浪轉折查無足夠資料時一律標註 `★待核對`，嚴禁捏造。
3. **艾略特波浪防主觀偏誤鐵律**：
   - 必須保留三段轉折靈敏度切換（`3.5% / 5.0% / 7.5%`）、**備選數法說明**與**主觀數浪防呆提醒**。
   - 必須保留 **MA（均線）× Volume（量能）× MACD（動能與背離）** 三維度交叉校驗卡片，禁止把波浪數法包裝成確定性預測。
4. **台股色彩與圖示保護**：
   - 一律採用 **紅漲（`#EF4444`）／綠跌（`#10B981`）／中性（`#94A3B8`）／防守警示（`#F59E0B`）**。
   - 嚴禁使用全域 `* { font-family: ... !important }` 覆寫 `[data-testid="stExpanderToggleIcon"]`，避免摺疊箭頭變回 `_arrow_right`。

---

## 三、 iPhone（iOS）與 Android 雙平台行動端相容性鐵律

1. **防 iOS Safari 自動放大**：所有 `<input>`、`<select>`、`<textarea>` 強制 `font-size: 16px !important`。
2. **動態視窗與 Safe Area**：使用 `min-height: 100dvh` 並保留 `env(safe-area-inset-top/bottom/left/right)`，避開 iPhone 動態島／瀏海與底部 Home Bar。
3. **防誤觸下拉重整**：維持 `overscroll-behavior-y: contain`。
4. **等寬數字防抖動**：報價、漲跌幅、五檔張數、防線距離與波浪比例維持 `font-variant-numeric: tabular-nums`。
5. **雙平台拇指熱區**：按鈕與切換元件 `min-height: 44px`、`touch-action: manipulation`、`-webkit-tap-highlight-color: transparent`。

---

## 四、 核心行動模組與接點對照表

| 模組檔案 | 對外函式 | 設計亮點 | 實碼掛載位置 |
| :--- | :--- | :--- | :--- |
| `ui_mobile/elliott_wave.py` | `analyze_elliott_wave_structure()`<br>`render_elliott_wave_panel()` | 艾略特推動波（1-2-3-4-5）／修正波（A-B-C）識別、鐵律與費波位、MA×量能×MACD 交叉校驗、主觀數浪防呆 | `mobile_chip_hub.py` 分頁 3 ＋ `app.py` 單股診斷折疊區 |
| `ui_mobile/radar_header.py` | `render_live_radar_header()` | 籌碼K線首屏一秒定多空＋防線進度條＋多空徽章＋禁區攔截 | `mobile_chip_hub.py` 頂部 `@st.fragment` |
| `ui_mobile/chip_chart.py` | `render_aligned_chip_chart()` | 籌碼K線主副圖垂直時間軸對齊＋單手切換副圖（Plotly＋Altair 備援） | `mobile_chip_hub.py` 頂部 `@st.fragment` |
| `ui_mobile/orderbook_depth.py` | `render_orderbook_depth_card()` | 三竹上下五檔量能橫條＋委買賣比例條 | `mobile_chip_hub.py` 分頁 1 |
| `ui_mobile/tick_tape.py` | `render_live_tick_tape()` | 三竹盤中增量逐筆／分時明細＋「只看大單」開關 | `mobile_chip_hub.py` 分頁 2 |
| `ui_mobile/watchlist_cards.py` | `render_watchlist_cards()` | 籌碼K線雙排緊湊自選股卡片＋SVG 迷你走勢圖 | `mobile_chip_hub.py` 底部 `@st.fragment` |
| `ui_mobile/sector_heatmap.py` | `render_sector_heatmap_cards()` | 台股 8 大核心族群熱力格（紅漲綠跌＋領漲指標） | `mobile_chip_hub.py` 底部 `@st.fragment` |

---

## 五、 轉移至 Antigravity 後的精修指令（直接複製貼上）

```markdown
請先完整閱讀專案根目錄的 `ANTIGRAVITY_HANDOFF_V1029.md`，嚴格遵守第二節「Logic Freeze & Guardrails」與第三節「iPhone iOS / Android 雙平台規範」。

請分三步協助我將本系統的行動端介面打磨得比《股市籌碼K線》與《三竹股市》更精緻直覺：
1. 【架構盤點】確認 `app.py`、`mobile_chip_hub.py` 與 `ui_mobile/`（含新增的 `elliott_wave.py`）的所有元件與資料接點，確保不破壞既有 13 大模式與 24/7 保活心跳。
2. 【視覺與互動升級】專注精修 `ui_mobile/styles.py` 與 `ui_mobile/*.py`：強化 FinTech 卡片微光澤層次、在 `chip_chart.py` 與 `elliott_wave.py` 優化手機十字查價與費波那契區間視覺標示、優化點選自選股卡片切換體驗、並維持艾略特波浪之「MA × 量能 × MACD 交叉校驗」與「主觀數浪防呆」清晰呈現。
3. 【雙平台驗收】以 `390px`（iPhone）與 `412px`（Android）視角自檢：無輸入框放大、無橫向溢位、Expander 箭頭圖示正常、紅漲綠跌配色正確，並回報修改檔案清單。
```

---

## 六、 本地啟動方式

```bash
pip install -r requirements.txt
streamlit run app.py
```
