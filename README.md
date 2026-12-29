# Plan B｜AI 外出行程應變代理人

目前狀態（2026-12-29 教師驗收凍結）：公開 GitHub 與 Streamlit 已部署，已用真實 OpenAI API 執行固定合成資料的驗收。依 SPEC 第 6 節逐項實際結果見 [期末驗收表](期末驗收表.md)，其中 #4 修正前未完整通過，修正後離線通過，21:43–21:44 雲端真實模型複驗完成（戶外 L1 下雨後改室內 L2，A 地點與時間保持；首次未取得休閒工具結果也保留在驗收表）；#7 只有離線防護測試，#8 已於 21:50–21:53 在全新獨立、未登入組員 Streamlit 帳號的 Chrome 完成授權及三次實際 OpenAI 任務（初始 A320、客滿重排 B350、預算100查無方案；累計6模型，3/20規劃，Google 0 次）；教師可用私下提供之測試碼，不需要登入組員帳號。Google Places 已有實際連線／搜尋，但所有即時娛樂等擴充情境不宣稱完成。固定合成資料不是真實店家、天氣或空位。

現場報告操作順序與預期畫面：[DEMO_GUIDE.md](DEMO_GUIDE.md)。固定驗收使用真實 OpenAI 工具呼叫配合明確標示虛構的資料，真實即時搜尋與外部資料完整性另行驗證。

## 功能與架構
依 SPEC.md 實作初始規劃、Agent 工具選擇、事件應變。使用 Streamlit、OpenAI Responses API、外部公開資料快照、Python 確定性檢查。教師第 14 週精簡版為 Agent 實作參考：https://github.com/shuochenghu/115_1_GenAI-App-Development-Student/tree/main/week14/week14_agent_lite

## 本機啟動
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```
雲端部署時入口為 app.py。管理者於 Secrets 設定 OPENAI_API_KEY、OPENAI_MODEL、SMOKE_TEST_TOKEN；選用 Google 才另設 GOOGLE_PLACES_API_KEY。不要提交任何真實金鑰。`.env`、`.streamlit/secrets.toml` 已忽略且未追蹤；驗收時檢視 HEAD 常見金鑰格式，未見可信真實金鑰。通過測試碼且按下規劃／重排才呼叫 API。

## 限制
即時資料搜尋不等於即時訂位、保證營業或即時停車空位。三行政區與今日至後兩天是目前範圍。
## 成本
即時模式依餐飲、休閒、停車獨立提出搜尋請求（最多九次分階段搜尋模型請求及五次 Agent 請求）；hosted web search 的實際動作數另記錄，服務端工具限制不視為絕對費用上限。仍需測試碼，每連線預設 20 次規劃（含重排），可設定 SESSION_PLAN_LIMIT；保留單次任務上限及用量紀錄。搜尋工具及 Google Places 另有費用或平台配額；不保證固定美元上限。管理者需控制 API 專案預算及配額。

**範例成本（非部署模型身分，也非實際帳單）**：以官方 [GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini) 公布的示例價格 US$0.40/百萬輸入 token、US$1.60/百萬輸出 token 計（該模型已標示 deprecated；不因此變更實際設定）。
- 公式：輸入 token ÷ 1,000,000 × 輸入單價 + 輸出 token ÷ 1,000,000 × 輸出單價。實際選用模型依 [OpenAI 官方定價](https://developers.openai.com/api/docs/pricing) 帶入，另外加 hosted web search 與 Google Places 的實際收費。
- 教師情境 #1 固定驗收：輸入 2,978、輸出 191 → US$0.0011912 + US$0.0003056 = 約 US$0.00150。
- 教師情境 #2 固定驗收：輸入 8,492、輸出 404 → US$0.0033968 + US$0.0006464 = 約 US$0.00404。
- 兩次為固定合成模式，沒有 web search 或 Google 額外查詢。即時模式須另按網路搜尋實際動作數及 Maps SKU/欄位核算，不將示例價格當實際帳單。

## 目前驗證
本機以 `python -B -m unittest discover -q` 進行離線回歸，教師凍結版 142/142 通過；另有當日已部署版真實模型的合成資料驗收，兩種證據分列，不將離線替身冒稱真實 API。

## 雲端基礎版
https://shixin-plan-b-agent.streamlit.app/ 已於 2026-12-29 建置，公開及可搜尋；Python 3.14.11、套件安裝成功。已執行真實 OpenAI API 的固定資料測試；管理者需在 Secrets 設定 OPENAI_API_KEY、OPENAI_MODEL、SMOKE_TEST_TOKEN。測試碼不公開，授權後可持續使用；測完移除測試金鑰。

## 歷史開發與驗收紀錄（以下依當時版本記載，非目前狀態）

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
依使用者要求取消網站累計 30 次、5 次重排與程序 200 次限制；保留管理者測試碼、每次任務最多 14 次模型請求及工具防無限迴圈規則。頁面仍顯示使用次數；平台配額與實際 API 費用不變。

### 18:48 搜尋與驗收重構
- 原區搜尋 → 官方即時補查 → 缺口定向補查 → 使用者允許時鄰區備援；保留費用、日期、時段、排除項，真實行政區不改寫。每個類別至多一次定向及一次鄰區搜尋，整次最多14次模型請求；驗收紀錄顯示各階段。
- 以後端檢核決定狀態，另列 ready、conditional、partial、no_match、search_error；輸入錯誤另列。座位未知與營業異動仍是提醒，不當作資料缺失。
- 跨區行程標明區域，至少預留30分鐘跨區移動，僅是規劃緩衝；未接真實路線API，不能聲稱交通時間、距離或停車場步行距離已確認。實際路線由地圖連結查核，跨區結果標記有條件完成。
- 離線替身驗收包含誤判修正、定向補查、鄰區啟用及關閉、地址不符、超預算、搜尋失敗區分、後端備援及跨區停車。真實雲端情境需另實測。

### 全天行程時段檢核
長時間（有效行程至少 6 小時）或同時明確要求午餐與晚餐的即時模式，先建立午餐、晚餐與多個不同休閒時段（依行程類型及實際時間），再以已查證、不同地點、各時段營業與全天餐費合計約束排程。餐飲與休閒模式若仍有中間超過 2 小時或開頭／結尾超過 1 小時的空白或必要時段未完成，顯示部分完成與缺口，不以兩個類別皆存在判定成功。休閒僅安排在實際可用時間範圍，保留 15–30 分鐘移動緩衝；現場交通、座位與價格仍需確認。
回歸測試：`python -B -m unittest -q test_tools test_agent test_app test_live test_app_design test_day_plan`。

### Google Places API (New) 結構化候選（19:43）
- 選擇即時模式時，若設定 `GOOGLE_PLACES_API_KEY`，餐飲與休閒優先使用 Text Search (New) 結構化地點搜尋；停車費率仍透過公開網路證據。每次 Google 查詢只要求所需欄位，單次規劃最多 6 次 Google 請求；資料不足先在原區補查不同類型，再使用原網路/官方網站備援，允許時才搜尋鄰區。地址實際行政區必須符合。
- Google Maps 的指定日期營業時段優先；缺指定日期證據時才使用常態星期營業時段並標記待確認。消費區間僅接受具有幣別 TWD 的完整下限/上限，上限做保守預算估算；價格等級、單有下限或缺失資料不轉換成價格。餐飲總預算含所有餐點，不當作每餐額度。Google 地點一律有條件完成；末班入場/實際門票/現場供應/空位/交通另查。優先選不同品牌及景點，不足仍會明列。
- Google Maps 地點名稱、地址、時間、消費區間僅在當次應用畫面使用；不傳入 OpenAI、資料庫、檔案或下載 JSON。Agent 仍自主選擇白名單工具，Google 結果僅回傳數量，不把模型當地點資料來源；Python 依輸入條件選擇已取得之候選並驗證。每次重排重新向來源查詢；不保存 Google 原始地點舊版本。Google 內容在 UI 同區標示 Google Maps 及來源連結，若有第三方資料提供者也標示。下載 Google 路線驗收紀錄僅包含狀態、計數與工具名稱。
- 設定：雲端 Secrets 或本機忽略的 .env 新增 `GOOGLE_PLACES_API_KEY="你的金鑰"`，不用修改程式或公開金鑰。未設定或服務失敗時沿用原網路/官方來源。正式發佈前限制 Google API Key 使用範圍、配額及 OpenAI 費用警示，每連線預設 20 次規劃（設定 SESSION_PLAN_LIMIT）；這不是跨連線/多使用者或全平台的硬費用上限。Google Maps Demo Key 適用原型測試（每天 100 次且達上限暫停），非正式營運金鑰。一般 Google Cloud Maps 價格按 SKU/欄位，請核對當日定價與帳務專案。
- 官方文件：[Text Search New](https://developers.google.com/maps/documentation/places/web-service/text-search)、[Place 欄位](https://developers.google.com/maps/documentation/places/web-service/reference/rest/v1/places)、[定價](https://developers.google.com/maps/billing-and-pricing/pricing)、[Demo Key](https://developers.google.com/maps/demo-key)、[資料政策及來源標示](https://developers.google.com/maps/documentation/places/web-service/policies)。
- 離線 `python -B -m unittest discover -v`，原 94 項及 11 項 Google 契約/整合案例通過；Google 真實請求 0 次，待金鑰和雲端複驗。

休閒費用獨立於餐費上限：門票未知仍能列為條件式候選，總費用只加已確認金額。新規劃優先不同景點、地下街作備援，並顯示其他時段相符的休閒選項；重排保留原有效地點。

休閒選項支援商圈百貨與書店、博物館展覽與文化景點、保齡球、撞球、密室逃脫、其他室內娛樂與戶外公園景點（可複選）。免費限定須有明示免費入場證據；付費活動可另給每人總休閒預算。類型或費用未核對時不自動放寬。Google Places 沒有實際門票報價，免費限定仍需獨立來源。

附註例：「午餐義大利麵，晚餐日式料理」。行程下方「只換一餐，其他保留」可輸入「不喜歡午餐餐廳，換成韓式料理，其他保留」。系統重新查證所有保留停留點及原時段；找不到或未核實時不覆蓋原行程。此功能使用同一每人整趟餐費上限，Google 資料僅用當下查詢。

商場／百貨／書店若有類型證據，「僅逛街、不購物、不使用付費設施」可條件式估計 NT$ 0；這不是免費入場承諾，明確票價或低消保留、未知待核對，免費限定仍需獨立證據。較長行程間隔明確標為尚未安排／自由時間，不當作交通時間。

「只更新這一餐」也接受「我午餐想吃韓式料理」、「晚餐想吃日料」、「午餐換一家」等自然句。無法唯一辨識餐別或需求矛盾時不消耗 API；確認替換後會顯示保留停留數與原時段。

全天排程以必要餐別和完整時段為首要目標，先保留後續午／晚餐的時間、累計預算及不同餐廳；各分類都有候選仍排不成時，會針對缺少的時段做有限補查。搜尋、規劃與跨區依據均受原有上限限制。

其他室內娛樂將查電影院實際場次、桌遊／VR／電玩等具體場館與每人活動費率；獨立休閒預算不使用 Google Maps 消費範圍代替門票。按小時費率以預定時長的完整費用計，電影需有指定日場次與片長。缺資料的同類型候選會列為待核對，不當已排入。
