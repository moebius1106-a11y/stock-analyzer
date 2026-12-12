# Antigravity 專案規格書（stock-analyzer V11.3 高科技機構終端扁平版）

本封包（`stock-analyzer-v11.3.zip`）為 **V11 強化旗艦版**，採全站一致的**單層扁平檔案架構**，已全面移除第三方品牌名稱以避免侵權爭議，並將三大核心分析技能內建於 `mobile_chip_hub.py` 中。

## 一、 V11 檔案地圖（全扁平結構，零漏傳子資料夾風險）
- `app.py`：主入口（14 大主導覽模式、38 大模組更新資訊、診斷頁內嵌 V11 波浪三維度分析、24/7 保活心跳）
- `mobile_chip_hub.py`：**[V11 核心]** 單檔整合首屏防線雷達、雙模式動態 Plotly 圖表、盤口五檔與逐筆大單、自選股緊湊卡片、8 大族群熱力格，以及：
  1. **艾略特波浪三大鐵律**（多空三大鐵律、延伸浪與末段反轉高風險警戒、標準與擴大平台修正判讀）
  2. **費波那契與修正波測距**（條件式滿足點、黃金分割回檔與 C 浪 0.618×～1.618× 測距直繪於圖表）
  3. **均線 × 量能 × MACD 三維度**（5/20/60MA、5D/20D 均量比＋波段量價背離、MACD 紅綠柱＋頂底背離）
- `quant_enhancer.py` / `research_desk.py` / `tradermonty_suite.py` / `ai_research_agents.py` / `next_day_forecast.py` / `taiex_19modules.py`：既定核心引擎（Logic Freeze）
- `requirements.txt`：完整鎖定 `streamlit>=1.40.0,<2.0.0`、`plotly>=5.24.0`、`pytz>=2024.1` 等所有相依套件
- `README.md` / `CHANGELOG.md`：已全面同步更新至 V11（14 大介面、38 大模組）

## 二、 維護與合規紅線（Logic Freeze）
1. 標題、介面與文件全面禁止出現第三方商業軟體名稱，一律使用自有專業術語（如「即時籌碼」、「盤口五檔」、「多空防線雷達」）。
2. 嚴守台股紅漲綠跌、禁做空／放空／當沖／槓桿、永久禁區（`3443/3037/3374/5274`）與隔離股（`2314/76101`）攔截、`00631L` 禁加碼攤平提醒、缺失資料標註 `★待核對`。
3. 維持 iPhone iOS（`font-size: 16px` 防放大、`100dvh`、Safe Area、`tabular-nums`）與 Android 雙平台 44px 觸控標準，並保護 `[data-testid="stExpanderToggleIcon"]` 字型。

## 三、 V11.1 新增修補項目
- `quant_enhancer.py` 內建全 67 檔自選股清單並支援免 `dcf_58_cache.json` 自動平行計算即時 DCF。
- `gemini_client.py` 修正預設模型為 `gemini-2.5-flash` / `gemini-2.0-flash`。
- 全面修補 `ThreadPoolExecutor` 執行緒安全與 `.TW/.TWO` 上櫃備援。

## 四、 V11.2 雙平台行動顯示零截斷修正
- 頁首精簡為 `📊 股期決策旗艦站 V11.2`，14 大模式升級為 4 大情境分類＋常用 2 鍵直達。
- 解除手機端 `stHorizontalBlock` 強制單行擠壓與按鈕/Metric 省略號截斷，全面適配 100% / 115% / 130% 字體。
- 美股看板與次日機率預測改採 `.m-card-grid` 響應式卡片；修正 `**粗體**` 外露與大盤統計斷詞。

## 五、 V11.3 高科技機構終端 UI/UX 升級摘要
- `.streamlit/config.toml` 升級為 Obsidian FinTech Dark (`#060913` / `#0F172A` / `#38BDF8`)，並於 `⚙️ 系統中心` 支援一鍵切回日間淺色主題。
- 首頁精簡為「極簡頂欄 ＋ 單行跨市脈動條 ＋ 兩層單手拇指導航（4 大域＋橫向滑動膠囊列）＋ 單一美股外電抽屜 ＋ 單一系統中心抽屜」，零捲動即達主功能。
- `mobile_chip_hub.py` 新增玻璃擬態質感、Live 呼吸燈、雷射防線游標光點、費波那契 `0.382～0.618` 半透明色帶、盤口五檔漸層量條與失衡高亮。
