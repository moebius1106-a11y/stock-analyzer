# Antigravity 專案規格書（stock-analyzer V11 旗艦扁平版）

本封包（`stock-analyzer-v11.zip`）為 **V11 完整可運行版**，已徹底移除 `ui_mobile/` 子資料夾依賴並改為全站一致的**單層扁平檔案架構**，直接上傳至 GitHub 根目錄即可於 Streamlit Cloud 秒開運行。

## 一、 V11 檔案地圖（全扁平結構，零漏傳子資料夾風險）
- `app.py`：主入口（14 大主導覽模式、38 大模組更新資訊、診斷頁內嵌 V11 波浪三維度分析、24/7 保活心跳）
- `mobile_chip_hub.py`：**[V11 核心]** 單檔整合籌碼K線防線雷達、雙模式動態 Plotly 圖表、三竹五檔與逐筆大單、自選卡片、8 大族群熱力格，以及**艾略特波浪三大鐵律 × 費波那契與修正波測距 × 均線／量能／MACD 三維度**
- `quant_enhancer.py` / `research_desk.py` / `tradermonty_suite.py` / `ai_research_agents.py` / `next_day_forecast.py` / `taiex_19modules.py`：既定核心引擎（Logic Freeze）
- `requirements.txt`：完整鎖定 `streamlit>=1.40.0,<2.0.0`、`plotly>=5.24.0`、`pytz>=2024.1` 等所有相依套件
- `README.md` / `CHANGELOG.md`：已全面同步更新至 V11（14 大介面、38 大模組）

## 二、 維護與美化紅線（Logic Freeze）
1. 嚴禁將模組重新拆回未經打包檢查的多層子資料夾，確保網頁拖曳上傳 GitHub 零失誤。
2. 嚴守台股紅漲綠跌、禁做空／放空／當沖／槓桿、永久禁區（`3443/3037/3374/5274`）與隔離股（`2314/76101`）攔截、`00631L` 禁加碼攤平提醒、缺失資料標註 `★待核對`。
3. 保留艾略特波浪之「三大鐵律檢核」、「費波那契與修正波測距」、「均線 × 量能 × MACD 三維度共振」與「主觀數浪防呆警示」。
4. 維持 iPhone iOS (`font-size: 16px` 防放大、`100dvh`、Safe Area、`tabular-nums`) 與 Android 雙平台 44px 觸控標準，並保護 `[data-testid="stExpanderToggleIcon"]` 字型。
