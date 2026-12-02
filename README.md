# 股期決策旗艦站 V10.25（八大核心量化與全天候防休眠強化版）

跨市場量化研究與看盤輔助平台（完整整合台股、美股、期貨、ETF、外匯、八大 AI 研究員總部與 **V10.25 八大核心量化與熔斷風控中心**）。

## ✨ V10.25 新增整合亮點
1. **⚡ 八大核心量化選股、DCF 估值與熔斷風控中心（`quant_enhancer.py`）**：
   - **`dcf-valuation`**：單一公司 5 年自由現金流（FCF）折現估值、Gordon Growth 終端價值、WACC × 終端成長率 `3×3` 敏感度矩陣，以及預先掃描之 **59 檔核心觀察清單 DCF 財務估值總表**（`data/dcf_58_cache.json`）。
   - **`vcp-screener`**：Minervini Stage 2 多頭排列與波動收縮型態（振幅收縮比 `<= 0.85`）平行掃描器（自動排除禁區股）。
   - **`canslim-screener`**：整合均線強弱、距半年高點距離、60 日相對報酬與營收成長率之 `0～100` 分領頭羊排行榜。
   - **`macro-regime-detector`**：平行抓取 9 檔美股跨資產 ETF（`RSP, SPY, SHY, TLT, HYG, LQD, IWM, XLY, XLP`），以 6 大結構指標判定 5 種全球宏觀體制。
   - **`finrl-stock-trading`**：台股大盤（`^TWII` / `0050.TW`）與美股（`SPY`）之市場亂流指數（Turbulence Index）與波動率分級。
   - **`drawdown-circuit-breaker`**：支援單日（`-2%`）、單週（`-5%`）、單月（`-8%`）回撤與連虧 2 筆冷卻之帳戶熔斷風控閘門（`TRADING_ALLOWED` / `COOLDOWN` / `HALTED`）。
   - **`position-sizer`**：核心標的 `14 日 ATR` 與 `2.0x ATR` 防插針警示下緣，並附選用式單筆固定風險（Fixed Fractional）零股／股數試算工具。
   - **`backtest-expert`**：2 年期無前視偏誤、樣本內（前 60%）／樣本外（後 40%）切分、真實稅費＋`1.5x` 滑價壓測回測，完整輸出 Sharpe、Sortino、Calmar、Wilson 95% 信賴區間與過擬合警示。
2. **🔥 雙重防休眠隨時秒開機制**：
   - **雲端排程保活（`.github/workflows/keep_alive.yml`）**：每 **25 分鐘**透過無頭 Chromium 自動連線（採用 `domcontentloaded` 避免長連線逾時）、自動偵測並點擊所有版本之休眠喚醒按鈕（含 `iframe` 內部），確認 `/_stcore/health` 與主畫面就緒後維持 WebSocket 活躍連線。
   - **前端無感心跳（`app.py` 內建 `@st.fragment` + `/_stcore/health` 背景 Ping）**：開啟網頁期間每 3～4 分鐘自動維持連線，不重整畫面、不打斷輸入。
   - **獨立守護腳本（`keep_alive_daemon.py`）**：可選用於本機或外部 Cron 進行額外 HTTP 健康度巡檢。

## 🚀 部署至 Streamlit Community Cloud 步驟
1. 將本資料夾所有檔案（包含隱藏資料夾 `.github/`、`.streamlit/` 及 `data/`、`state/`）推送至您的 GitHub 儲存庫主分支（`main`）。
2. 於 GitHub 儲存庫點選 **Actions** 頁籤，確認 **`Keep Streamlit App Always Awake (24/7 Warm)`** 已啟用（Enable workflow），並可點選 **Run workflow** 立即測試一次。
3. 於 Streamlit Community Cloud 確認 Python 版本為 **3.12**，主程式入口為 `app.py`（若已在線上運行，推送 GitHub 後即會自動熱更新）。
4. （選填）亦可將 `https://stock-analyzer-iapxysxpvkk5veomzu4vcu.streamlit.app/~/+/_stcore/health` 加入免費 UptimeRobot（每 5 分鐘 HTTP(s) 關鍵字監控 `ok`），達成三重永不休眠保障。
