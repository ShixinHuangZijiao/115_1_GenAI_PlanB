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
