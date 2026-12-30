# Plan B 資料層（2026-12-29）

- 公開資料快照：15 家餐飲、9 處景點（每區 5+3）、43 處停車場、三區 216 筆預報。
- 餐廳來源：官網門市／公開店家頁（各筆含網址和查核日期）。已核對的指定餐點用單價作為估算，不是整份菜單價位；其他價格未知保留 null。營業時間文字仍須按日期與實際停留時段檢核，節假日與最後收客亦須確認。
- 景點：觀光署 https://data.gov.tw/dataset/7777 與政府旅遊網、圖書館官網交叉核對。缺漏保持 null。
- 停車：臺北市 https://data.gov.tw/dataset/128435 （XML 原始檔 https://tcgbusfs.blob.core.windows.net/blobtcmsv/TCMSV_alldesc.xml），新北市 https://data.gov.tw/dataset/122955 （CSV 原始檔案）。保留原費率文字，僅簡明常態費率、24 小時營業且有汽車容量者。臺北半小時計、新北計費單位未列時採整小時進位估算。容量不等於空位。
- 天氣：中央氣象署區級預報需 API 授權，尚未取得；改用 Open-Meteo 公開非商業 API 快照（https://open-meteo.com/en/docs 、 https://open-meteo.com/en/terms ，CC BY 4.0），三行政區代表座標取自中央氣象署鄉鎮座標 https://opendata.cwa.gov.tw/dataset/all/F-A0085-002 。網格預報不等於行政區每個位置。預報時間為本地時區，降雨機率對應前一小時；發布時間未知，下載時間獨立記錄。超過 24 小時或無有效資料回 unknown。後續需另做刷新機制。
- 觀光署餐飲資料 https://data.gov.tw/dataset/7779 實際下載後發現沒有目標三區資料，因此以門市資料補足。未提供即時座位或停車空位、預約、精準交通時間。
- build_data.py 接收原始下載目錄（含 taipei_parking.xml、newtaipei_parking.csv、attractions.zip、weather.json）重建；原始大量資料未納入 repo。data/demo 是純合成測試案例，不得混入真實結果。
- 此階段只完成 deterministic tools，不等於模型 Agent 驗收。下一階段接入 Function Calling、驗證營業時段、限制工具次數，以及 Streamlit 介面。無 OpenAI API 呼叫或費用。

離線測試：`python -B -m unittest -v test_tools`。

## 2026-12-30 正式即時來源補充（不改原快照）
- Agent 選工具後，由工具查 Open-Meteo 即時預報、OpenAI web search、Google Places (New) 或官方網站；後端另依候選路段查 Google Routes Compute Routes（[來源](https://developers.google.com/maps/documentation/routes/compute_route_directions)）。只取用途必要欄位，Google 原始資料不送模型或寫入快照、儲存檔或下載驗收 JSON。
- Routes 只提供目前行程相鄰站點估計，步行、汽車、大眾運輸分開；最多8次/任務，不提供出發地至首站、末站返程或停車接駁估時。沒有來源或路線不足明示待核對。
- 汽車停車僅使用能辨識小客車／小型車費率及計費單位的公開證據，拒絕僅有機車費率或車種不明資料；估費不等於即時空位。
