# Plan B｜AI 外出行程應變代理人

目前狀態：已完成基本雲端版與固定資料的真實模型開車案例；新增即時網路搜尋模式與可視化重排。正式即時雲端驗證仍需實測，歷史驗收結果見期末驗收表。

## 功能與架構
依 SPEC.md 實作初始規劃、Agent 工具選擇、事件應變。使用 Streamlit、OpenAI Responses API、外部公開資料快照、Python 確定性檢查。教師第 14 週精簡版為 Agent 實作參考：https://github.com/shuochenghu/115_1_GenAI-App-Development-Student/tree/main/week14/week14_agent_lite

## 本機啟動
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```
雲端部署時入口為 app.py。先設定 Secrets 的 OPENAI_API_KEY 與 OPENAI_MODEL；不要提交真實金鑰。使用者按下測試鍵才會呼叫 API。API 測試目前尚未執行。

## 限制
即時資料搜尋不等於即時訂位、保證營業或即時停車空位。三行政區與今日至後兩天是目前範圍。
## 成本
即時模式依餐飲、休閒、停車獨立提出搜尋請求（最多三次搜尋模型請求及五次 Agent 請求）；hosted web search 的實際動作數另記錄，服務端工具限制不視為絕對費用上限。網站不再限制累計模型請求或重排次數；仍需測試碼，保留單次任務上限及用量紀錄。搜尋工具另有費用；不保證固定美元上限。管理者需控制 API 專案預算及配額。

## 目前驗證
本機 AppTest 初始畫面通過，實際 API 呼叫 0 次；尚未部署及驗收 Agent。

## 雲端基礎版
https://shixin-plan-b-agent.streamlit.app/ 已於 2026-12-29 建置，公開及可搜尋；Python 3.14.11、套件安裝成功。尚未執行真實 API；管理者需在 Secrets 設定 OPENAI_API_KEY、OPENAI_MODEL、SMOKE_TEST_TOKEN。測試碼不公開，授權後可持續使用；測完移除測試金鑰。

## 資料工具開發（2026-12-29）

已建置 `data/real/`、`data/demo/`、`tools.py`，三區各 5 家餐廳與 3 處休閒景點、43 個停車場、216 筆天氣預報快照。來源與限制見 [data/SOURCES.md](data/SOURCES.md)。這不是即時搜尋全網，真實資料與測試資料分開；部分價格及營業時間未知。

執行 `python -B -m unittest -v test_tools`：15/15 PASS，無 OpenAI API 呼叫。測試只涵蓋資料工具，不代表 SPEC 全部 Agent 驗收已通過。使用者另回報 Streamlit 首次真實 API 測試成功，尚未由助理獨立確認。

## Agent 與操作頁面（2026-12-29）
- OpenAI Responses API + strict Function Calling（3 個白名單工具），模型自行決定調用順序；每次最多 5 次模型呼叫、4 次工具。參數、來源、預算、營業時段、15 分鐘跨地點緩衝由 Python 再查核。
- 使用既有 SMOKE_TEST_TOKEN 作為操作測試碼；公開頁面僅授權後可觸發模型，原版每 session 30 次模型請求／5 次重規劃、程序 200 次；17:50 後依需求取消累計限制，單次任務上限保留。store=False、timeout=30、max_retries=0。
- 網頁：真實/固定驗收資料、規劃與重規劃、前後方案、各次工具 JSON、token 數、下載驗收 JSON。真實資料仍是快照；即時搜尋是後續擴充，不在這版。
- 離線測試 `python -B -m unittest -v test_tools test_agent test_app`：34/34 PASS。Agent 使用替身，UI 使用假金鑰、假測試碼，未發出真實模型請求。實際雲端 Agent 驗收尚待測試。
- `questions.json` 為固定驗收預期，並非已取得模型實測結果。

### 真實驗收問題修正（2026-12-29）
第一次雲端實測 8 次，4 PASS／4 FAIL。修正查詢條件由原請求校正、真實資料來源與估算費用由程式帶入、缺少必要工具時 bounded guardrail、失敗原因及候選顯示、行程內容選擇。共 42 個離線測試通過；不可視為 42 次真實模型驗收。

## 即時網路搜尋產品升級（2026-12-29）
- 預設「即時網路搜尋」；每次規劃或重排，依行程類別個別使用 OpenAI Responses API 的 web_search（external_web_access=true，來源清單及引用）取得資料；原始資料快照與虛構驗收資料明確分隔。
- 只接受搜尋工具回傳的 HTTPS 來源 URL、指定行政區地址、明確日期與可核對的時段、具來源的品項價格，沒有證據不安排，候選仍可顯示。不把模型擷取的資訊當成已向店家查證的實價；無實時空位或訂位承諾。搜尋失敗回報，絕不偷偷降級為快照。
- Open-Meteo 即時逐時預報，戶外時段跨小時逐段核對；無預報不排戶外。免費來源僅適用非商業用途，正式商業化須核對授權與方案。
- 重排：餐廳客滿、下雨、停車超預算、時間調整、其他需求；排除已標記的地點，重新查網路，保留既有行程版本、可讀的保留/新增/刪除差異及費用；地圖連結提供使用者實際導航，15 分鐘僅是規劃緩衝，不是路線 API。
- 管理者 Secrets：OPENAI_API_KEY、OPENAI_MODEL、SMOKE_TEST_TOKEN；可選 OPENAI_WEB_SEARCH_MODEL，預設沿用 OPENAI_MODEL。若模型不支援 web_search，明確報錯；不靜默換模型。公開登入/付費 API 前仍須建置跨重啟持久配額、逐使用者用量與妥善授權。暫保留測試碼，不把金鑰開放給任意陌生人。
- 官方技術資料：https://platform.openai.com/docs/guides/tools-web-search 和 https://open-meteo.com/en/docs。
- 測試：python -B -m unittest -v test_tools test_agent test_app test_live（離線替身不構成真實網路驗收）。

17:18 真實即時查詢首次失敗：中正區、400 元、18:00–21:00，額外需求先吃飯再找室內景點；原搜尋三個動作取得 18 個網址但 0 筆可用候選，搜尋偏向觀光與停車。修正：餐飲/休閒/停車分開搜尋，針對性繁中查詢與篩除診斷；待複驗，不聲稱已通過實際查詢。

17:22 重跑取得餐飲5筆、休閒5筆；5次模型呼叫、4次網路搜尋動作、2次工具，結果部分完成。進一步發現下午茶低消與配餐誤作晚餐費用；第二輪修正保留完整主餐價格證據、拒絕該日休館，若已有開放時段但休閒費用未知，標明暫定、總費用僅計已知部分，不宣稱免費。

17:26 補上直接即時擷取官方來源：吉野家官方門市清單、指定主餐公告、臺北市市場處地下街。如網路搜尋候選少，當次發 HTTP 查詢並解析價格與分店時段；沒有直接來源就不使用快照冒充。官網現讀實測：炭香牛燒肉丼 169 元，館前、忠孝東路兩店；地下街平日11:00–21:30，估算僅逛商場不購物 0 元。另以來源格式替身測試。


### 17:50 測試次數限制調整
依使用者要求取消網站累計 30 次、5 次重排與程序 200 次限制；保留管理者測試碼、每次任務最多 8 次模型請求及工具防無限迴圈規則。頁面仍顯示使用次數；平台配額與實際 API 費用不變。
