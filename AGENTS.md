# 股期決策站：協作與同步規則

目前版本：V11.12.0 R18.1
（這一行由 `tools/sync.py bump` 自動更新，不要手改）

這份檔案給所有協作的 AI 工具閱讀：Muse、Antigravity、Codex、Claude。Muse 與 Codex 會自動讀取它；其他工具請在開始前主動讀完。
一律用繁體中文回覆、寫註解與更新日誌。內容與舊的 `ANTIGRAVITY_HANDOFF_V11*.md` 衝突時，以本檔為準。

- 儲存庫：https://github.com/moebius1106-a11y/stock-analyzer （分支 `main`）
- 線上站：https://stock-analyzer-iapxysxpvkk5veomzu4vcu.streamlit.app/ （`main` 更新後約 2 分鐘自動部署）

## 1. 每次修改的固定流程

```bash
git clone https://github.com/moebius1106-a11y/stock-analyzer.git   # 第一次才需要
cd stock-analyzer
pip install -r requirements.txt pytest hypothesis

python tools/sync.py status                  # 看有沒有落後
python tools/sync.py pull                    # 先同步，再修改
git switch -c <工具名>/<主題>                 # 例如 muse/…、antigravity/…、codex/…
#   …修改程式，並替修改加上新測試…
python tools/sync.py bump R<新版號> "這次改了什麼"  # 換版本號與檢查碼
#   …補完 CHANGELOG.md…
python tools/sync.py sums
git add -A && git commit -m "R<新版號>：這次改了什麼"
python tools/sync.py check                   # 版本、檔案規則、檢查碼、全部測試
python tools/sync.py push --user-approved    # 只有站主本次明確同意才可執行
```

所有工具都會推送到同一個 `main`。**沒有先 pull 就修改，會蓋掉別人的更新。** `sync.py` 發現落後、測試沒過或版本號沒換，都會停下來。

推送後打開線上站，確認頁首版本號已更新、修改的頁面沒有紅色錯誤訊息，再回報完成。

**同一時間只讓一個工具修改。** 前一個推送完成、下一個執行 `status` 確認已同步，才開始動手。

Windows 上若 `check` 回報大量檔案檢查碼不符，代表是較早取得的舊複本：確認沒有未提交的修改後，另開新資料夾重新 `git clone`，不要用 `sums` 蓋掉。

## 2. 需要站主同意的事

- **推送到 `main`**：每次都要重新取得同意，之前的同意不能沿用。
- 刪除功能、改變主結論或防守價的算法、更換股票清單。
- 絕不使用強制推送（`--force`）。有衝突時停下來說明，不要自行覆蓋。

## 3. 紅線

1. 不接券商、不找也不讀金鑰、不送委託、不啟用實單。主程式不得匯入券商 SDK。
2. 不修改行情、不忽略虧損、不解除熔斷來美化結果；不用回測盈虧挑選要保留的測試；回測不得寫入 `data/`。
3. 不建議做空、放空、當沖、融資融券或槓桿。轉弱時寫「不進場、守防守價」。
4. 查無資料一律標「★待核對」。不可編數字，也不可拿舊資料冒充今天。
5. 紅漲綠跌。內容是「條件檢核，不是買賣建議」，回測警語不可拿掉。
6. 不提交 `.env`、憑證、`secrets.toml`、帳本、資料庫、使用者持股、本機路徑、第三方原始行情。
7. 介面與文件不出現第三方商業軟體的名稱，也不複製其圖片、文案或付費資料。

## 4. 程式規則

- 根目錄固定 20 支 `.py`。新模組放 `desk_ui/`，並加進 `app.py` 的 `_align_release()`，`"desk_ui.news"` 維持在最後。
- 有 `REFRESH_REVISION` 的檔案必須全部同一個標籤，否則線上會載入舊模組。用 `bump` 換，不要手改。
- 不修改既有測試的檢查內容（版本號與清單變動除外）。修改要加新測試，測試不連網、只寫暫存目錄。
- 證交所即時報價一律走 `market_live.MIS_GATE`，不可自行加迴圈抓取。
- 個股結論與停損只有一個來源：`desk_ui/verdict.py` 與 `desk_ui/entry.py`。
- 線上是 Python 3.11 以上：f-string 內不要巢狀使用相同引號。
- 新功能上線要在 `desk_ui/news.py` 的 `UPDATES` 最上面加一筆，並更新 `tests/test_r153_more.py::test_visitors_are_told` 的版本，使用者進站才看得到；小修正只寫 CHANGELOG。
- 圖表用 `st.plotly_chart(..., theme=None)`，深色與淺色主題都要看過；手機寬度 375 不可左右溢出。

## 5. 主要檔案

| 檔案 | 內容 |
|---|---|
| `app.py` | 主程式、導覽 `_NAV_GROUPS`、個股診斷 |
| `daily_warroom_report.py` | 一鍵戰報：資料包、燈號、54 時段、LINE 分篇 |
| `desk_ui/warroom_ai.py` | 戰報的 AI 解讀：資料整理 `facts`、規則 `SYSTEM`、回覆核對 `review` |
| `ai_research_agents.py`、`gemini_client.py` | AI 研究總部、唯一的 Gemini 用戶端。所有 AI 呼叫都走 `ask_gemini` 或 `gemini_client.generate` |
| `market_live.py` | 證交所指數、匯率、頁首、請求閘門 |
| `mobile_chip_hub.py` | 行動籌碼室、自選、庫存 |
| `desk_ui/chips.py`、`chips_plus.py`、`chips_page.py` | 籌碼財報的計算與畫面 |
| `desk_ui/chips_job.py`、`classic_job.py` | GitHub Actions 每晚執行，寫到 `chip-data`、`strategy-data` 分支 |
| `desk_ui/paper.py`、`paper_job.py`、`paper_page.py`、`paper_view.html` | 微台模擬：引擎與風控、每日排程（寫到 `paper-data`）、頁面、可播放圖表。`LIVE_ENABLED` 固定為 False，不得加入券商連線 |
| `desk_ui/touch_page.py`、`touch_view.html`、`touch_rules.js` | 均線盯盤：只觀察。`touch_rules.js` 取自 MIT 專案，授權聲明不可拿掉；不得接到自動進場 |
| `desk_ui/team.py`、`team_page.py` | AI 選股團隊：白話條件解析、分析師、多空辯論、研究順序、追蹤。規則核心不連網、不呼叫模型；看不懂的字要列出來，不可猜 |
| `desk_ui/policy.py` | 股票清單與標的規則的唯一來源 |
| `desk_ui/news.py`、`muse.py`、`guide.py` | 進站更新提醒、導覽、新手說明 |

`chip-data`、`strategy-data` 與 `paper-data` 由排程自動寫入，不要手動修改。六策略與微台模擬帳本都從 2026-12-28 開始，只能往後加，不可重算或清除。

## 6. AI 分析的共同規則

站內 AI、Muse、Antigravity、Codex 或其他工具解讀戰報時，用同一份「分析包」：一鍵戰報 → 「AI 解讀這份戰報」→ 開啟「顯示分析包」→ 複製。裡面已包含規則、題目與資料。

- 只引用分析包裡的數字，不自行推算價位、機率或停損。
- 「規則估算」的機率未經回測，不可說成勝率。
- 有缺口就寫「★待核對」，並說明哪些結論會打折。
- 不要向站主索取金鑰，也不要把金鑰寫進檔案或對話。

## 7. 完成後回報格式

1. 版本號與改了什麼（白話，先寫結果）。
2. 測試通過數量，以及線上實際看過哪些頁面。
3. 沒有做到或沒有確認的部分，照實寫。
