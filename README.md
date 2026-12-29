# Plan B｜AI 外出行程應變代理人

目前狀態：核可後的新專案骨架；尚未完成 Agent 功能、資料蒐集、線上部署或驗收。

## 功能與架構（預定）
依 SPEC.md 實作初始規劃、Agent 工具選擇、事件應變。使用 Streamlit、OpenAI Responses API、外部公開資料快照、Python 確定性檢查。教師第 14 週精簡版為 Agent 實作參考：https://github.com/shuochenghu/115_1_GenAI-App-Development-Student/tree/main/week14/week14_agent_lite

## 本機啟動
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```
雲端部署時入口為 app.py。先設定 Secrets 的 OPENAI_API_KEY 與 OPENAI_MODEL；不要提交真實金鑰。使用者按下測試鍵才會呼叫 API。API 測試目前尚未執行。

## 限制
尚未接上資料、Agent 迴圈及重新規劃，當前僅骨架。最終限制見 SPEC.md。
## 成本
尚未發出真實 API 請求。核可後按 SPEC 的上限與實際模型定價記錄用量。

## 目前驗證
本機 AppTest 初始畫面通過，實際 API 呼叫 0 次；尚未部署及驗收 Agent。

## 雲端基礎版
https://shixin-plan-b-agent.streamlit.app/ 已於 2026-12-29 建置，公開及可搜尋；Python 3.14.11、套件安裝成功。尚未執行真實 API；管理者需在 Secrets 設定 OPENAI_API_KEY、OPENAI_MODEL、SMOKE_TEST_TOKEN。測試碼不公開，每次服務啟動全域只允許一次測試請求，測完移除測試金鑰。此限制不是跨重啟持久額度。

## 資料工具開發（2026-12-29）

已建置 `data/real/`、`data/demo/`、`tools.py`，三區各 5 家餐廳與 3 處休閒景點、43 個停車場、216 筆天氣預報快照。來源與限制見 [data/SOURCES.md](data/SOURCES.md)。這不是即時搜尋全網，真實資料與測試資料分開；部分價格及營業時間未知。

執行 `python -B -m unittest -v test_tools`：15/15 PASS，無 OpenAI API 呼叫。測試只涵蓋資料工具，不代表 SPEC 全部 Agent 驗收已通過。使用者另回報 Streamlit 首次真實 API 測試成功，尚未由助理獨立確認。

## Agent 與操作頁面（2026-12-29）
- OpenAI Responses API + strict Function Calling（3 個白名單工具），模型自行決定調用順序；每次最多 5 次模型呼叫、4 次工具。參數、來源、預算、營業時段、15 分鐘跨地點緩衝由 Python 再查核。
- 使用既有 SMOKE_TEST_TOKEN 作為操作測試碼；公開頁面僅授權後可觸發模型，每 session 30 次模型請求／5 次重規劃，本程序最多 200 次（非持久化或實際花費硬限制）。store=False、timeout=30、max_retries=0。
- 網頁：真實/固定驗收資料、規劃與重規劃、前後方案、各次工具 JSON、token 數、下載驗收 JSON。真實資料仍是快照；即時搜尋是後續擴充，不在這版。
- 離線測試 `python -B -m unittest -v test_tools test_agent test_app`：34/34 PASS。Agent 使用替身，UI 使用假金鑰、假測試碼，未發出真實模型請求。實際雲端 Agent 驗收尚待測試。
- `questions.json` 為固定驗收預期，並非已取得模型實測結果。

### 真實驗收問題修正（2026-12-29）
第一次雲端實測 8 次，4 PASS／4 FAIL。修正查詢條件由原請求校正、真實資料來源與估算費用由程式帶入、缺少必要工具時 bounded guardrail、失敗原因及候選顯示、行程內容選擇。共 42 個離線測試通過；不可視為 42 次真實模型驗收。
