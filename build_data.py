"""Build an auditable small dataset from verified public sources and explicit demo fixtures.
Run: python build_data.py PATH_TO_DOWNLOADED_RAW_FILES
"""
import csv
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = Path(sys.argv[1])
STAMP = "2026-12-29"
TZ = timezone(timedelta(hours=8))
D = ("中正區", "文山區", "新店區")
Y = "https://yoshinoya.com.tw/stores/"
YM = "https://yoshinoya.com.tw/charcoal-grilled-beef-donburi/"
Q = "https://www.chientu.com.tw/page/store/show.aspx?lang=TW&num="
QM = "https://www.chientu.com.tw/page/news/show.aspx?lang=TW&num=1561&page=1"
M = "https://www.12mini.com.tw/store.php"
H = "https://www.12hotpot.com.tw/store.php?area=1"
P = "https://www.travel.taipei/zh-tw/attraction/wenshan?location=120&mode=list&page=1&sortby=location"
A = "https://data.gov.tw/dataset/7777"
places = []
def place(id, district, name, address, hours, price, source, category="餐飲", indoor=True, price_source=None, basis=None, extra=None):
    row = dict(id=id, district=district, name=name, category=category, address=address, indoor=indoor,
               opening_hours=hours, price_min=price[0] if price else None, price_max=price[1] if price else None,
               source_url=source, source_ids=[id], checked_at=STAMP, price_source_url=price_source or (source if price else None),
               price_basis=basis if price else None)
    if extra: row.update(extra)
    places.append(row)

# Official store pages; prices are a specific listed meal, not the entire menu.
for id,d,name,addr,hours in [
 ("Z-R01",D[0],"吉野家館前店","臺北市中正區館前路59號","每日05:00–翌日04:00"),
 ("Z-R02",D[0],"吉野家忠孝東路店","臺北市中正區忠孝東路一段174號","每日10:00–22:00"),
 ("W-R01",D[1],"吉野家景美店","臺北市文山區景文街99號","一10:00–22:00；二10:00–翌日04:00；三至六05:00–翌日04:00；日05:00–22:00"),
 ("X-R01",D[2],"吉野家新店店","新北市新店區中正路126號","六至三05:00–22:00；四09:00–22:00；五09:00–翌日04:00")]:
    place(id,d,name,addr,hours,(259,259),Y,price_source=YM,basis="炭香牛燒肉＋牛皿定食公告價；品項供應需確認")
for id,d,name,addr,hours,num in [
 ("Z-R03",D[0],"錢都汀州店","臺北市中正區汀州路二段100號","每日11:00–翌日02:00；最後收客01:00","6"),
 ("W-R02",D[1],"錢都木柵木新店","臺北市文山區木新路三段60號","一至四11:00–翌日01:00；五至日11:00–翌日02:00；收客提前1小時","63"),
 ("X-R02",D[2],"錢都新店民權店","新北市新店區民權路38號","每日11:00–翌日03:00；最後收客02:00","11")]:
    place(id,d,name,addr,hours,(379,379),Q+num,price_source=QM,basis="薑母鴨鍋公告價；品項供應需確認")
place("Z-R04",D[0],"水牛城","臺北市中正區杭州南路二段94號","一至三17:30–21:30；四11:30–14:00、17:30–21:30；五11:30–14:30、17:30–22:00；六11:30–15:00、17:15–22:00；日11:30–15:00、17:15–21:30；最後接客提前50分鐘",(210,210),"https://buffalo-tw.com/menu/",basis="雙重乳酪牛肉漢堡含薯條；不收服務費")
place("Z-R05",D[0],"墨賞古亭店","臺北市中正區南昌路二段103號2樓","11:30–15:00、17:30–22:30；最後點餐14:00、21:00",None,"https://www.mosun2.com.tw/")
place("W-R03",D[1],"六宴食堂","臺北市文山區興隆路四段68-3號","一至五11:00–14:30、17:00–20:30；六日11:00–15:00、16:30–20:30",(155,155),"https://6orientalsavor.com/",basis="鰹香醬油拉麵單點")
place("W-R04",D[1],"12MINI台北興隆店","臺北市文山區興隆路三段61號","11:00–22:00",None,M)
place("W-R05",D[1],"石二鍋台北興隆店","臺北市文山區興隆路四段149號","一至四11:30–22:30；五11:30–24:00；六11:00–24:00；日11:00–22:30；最後點餐一至四日21:30、五六23:00",None,H)
place("X-R03",D[2],"12MINI新店萬家福","新北市新店區中興路三段1號","每日11:00–22:00；最後點餐21:30",None,M)
place("X-R04",D[2],"石二鍋新店碧潭大全聯店","新北市新店區環河路22號B1","平日11:00–22:00；假日10:30–22:00；最後點餐21:00",None,H)
place("X-R05",D[2],"味譚韓式烤肉吃到飽大坪林","新北市新店區二十張路1巷2弄8號","一至四17:00–22:00；五至日12:00–22:00",None,"https://www.opentable.com.tw/restaurant/profile/309461")
lib="https://tpml.gov.taipei/cp.aspx?n=141EFA8D46038957"
place("W-L01",D[1],"景新分館","臺北市文山區景後街151號5至10樓","二至六08:30–21:00；日一09:00–17:00；國定假日及每月第一個週四休館",(0,0),"https://tpml.gov.taipei/News_Content.aspx?n=4F66F55F388033A7&s=4EEDC7CB3FB6C19E&sms=CFFFC938B352678A","室內休閒",True,lib,"館內閱覽免費",{"hours_source_url":lib})
place("X-L01",D[2],"新店中央圖書閱覽室","新北市新店區中央五街60號2樓","二至六08:30–21:00；每月最後一個週四、國定假日休館",(0,0),"https://www.library.ntpc.gov.tw/branch/libraryBranch/detail/8aa9646575074db0a99c641a5f029ddb?branchId=69aa68e76c614169aeea5f032dcf5c62","室內休閒",True,basis="館內閱覽")
# Anchor attraction identity in downloaded government records; missing fields remain unknown.
with zipfile.ZipFile(RAW/"attractions.zip") as z:
    attraction = {x["AttractionID"]:x for x in json.loads(z.read("AttractionList.json").decode("utf-8-sig"))["Attractions"]}
def attraction_row(id, key, d, address, hours, price, url, indoor, basis=None):
    x=attraction[key]
    assert x["PostalAddress"]["Town"]==d
    place(id,d,x["AttractionName"],address,hours,price,url,"室內休閒" if indoor else "戶外休閒",indoor,basis=basis,extra={"government_id":key,"government_source_url":A})
attraction_row("Z-L01","Attraction_379000000A_000031",D[0],"臺北市中正區二二八和平公園","全年24小時",(0,0),"https://www.travel.taipei/zh-tw/attraction/details/31?ccms_cs=1",False,"公園散步")
attraction_row("Z-L02","Attraction_379000000A_000022",D[0],"臺北市中正區襄陽路2號","二至日09:30–17:00；售票至16:30；週一休館",(30,30),"https://www.travel.taipei/zh-tw/attraction/details/22",True,"全票30元")
attraction_row("Z-L03","Attraction_379000000A_000023",D[0],None,"09:00–18:00",None,"https://www.travel.taipei/en/attraction/details/445/",False)
attraction_row("W-L02","Attraction_379000000A_000186",D[1],"臺北市文山區景興路243巷","24小時（步道，建議白天）",None,P,False)
attraction_row("W-L03","Attraction_379000000A_000064",D[1],"臺北市文山區萬壽路115號","06:00–20:00",None,P,False)
attraction_row("X-L02","Attraction_382000000A_109613",D[2],"新北市新店區新店路","24小時",(0,0),"https://newtaipei.travel/zh-tw/Attractions/Detail/109613",False,"河岸散步，其他設施另計")
attraction_row("X-L03","Attraction_382000000A_112381",D[2],"新北市新店區安業街",None,None,"https://newtaipei.travel/zh-tw/attractions/detail/112381",False)

parking=[]
def addpark(id,d,name,address,price,unit,raw,url,basis):
    parking.append(dict(id=id,district=d,name=name,address=address,rate_rule={"hourly":price,"unit_minutes":unit,"original":raw,"billing_basis":basis},opening_hours="24小時",source_url=url,source_ids=[id],checked_at=STAMP,availability="unknown"))
tree=ET.parse(RAW/"taipei_parking.xml")
for x in tree.findall(".//PARK"):
    d=x.findtext("AREA")
    if d not in D[:2] or x.findtext("SERVICETIME")!="00:00:00-23:59:59": continue
    if not (x.findtext("TOTALCAR") or "").isdigit() or int(x.findtext("TOTALCAR"))<=0: continue
    raw=x.findtext("PAYEX") or ""
    # Select the exact rows whose flat rate and half-hour rounding were checked.
    if x.findtext("NAME") not in ("興隆市場旁平面停車場","景華公園地下停車場","三福街平面停車場","駿林交通股份有限公司興隆站","台灣聯通華山停車場","兩廳院地下停車場","耕莘文教院前平面停車場"): continue
    m=re.search(r"(\d+)元/時[，,](?:停車)?全程以半小時(?:計費|計)",raw)
    if not m: continue
    addpark("TP-"+x.findtext("ID"),d,x.findtext("NAME"),x.findtext("ADDRESS"),int(m.group(1)),30,raw,"https://data.gov.tw/dataset/128435","官方全程半小時計")
with (RAW/"newtaipei_parking.csv").open(encoding="utf-8-sig") as f:
    for x in csv.DictReader(f):
        if x["AREA"]!=D[2] or x["SERVICETIME"]!="0~24時" or not x["TOTALCAR"].isdigit() or int(x["TOTALCAR"])<=0: continue
        raw=x["PAYEX"]
        rates=re.findall(r"小型車計時(\d+)元;",raw)
        if len(rates)!=1 or not re.fullmatch(r"(?:小型車計時\d+元;|小型車月租\d+元;|機車免費;|重型機車計時\d+元;)+",raw): continue
        addpark("NT-"+x["ID"],D[2],x["NAME"],x["ADDRESS"],int(rates[0]),60,raw,"https://data.gov.tw/dataset/122955","未明示計費單位；保守按開始一小時計")
# Actual source snapshot; use download timestamp (not model issuance).
weather=[]
rawpath=RAW/"weather.json"
retrieved=datetime.fromtimestamp(rawpath.stat().st_mtime,TZ).isoformat(timespec="seconds")
for d,w in zip(D,json.loads(rawpath.read_text(encoding="utf-8-sig"))):
    for t,p,code in zip(w["hourly"]["time"],w["hourly"]["precipitation_probability"],w["hourly"]["weather_code"]):
        end=datetime.fromisoformat(t).replace(tzinfo=TZ)
        weather.append(dict(district=d,start=(end-timedelta(hours=1)).isoformat(),end=end.isoformat(),precipitation_probability=p,weather_code=code,rain=None if code is None else code in (51,53,55,56,57,61,63,65,66,67,80,81,82,95,96,99),issued_at=None,retrieved_at=retrieved,source_ids=["OM-"+d],source_url="https://open-meteo.com/en/docs",attribution="Open-Meteo (CC BY 4.0)",grid_coordinates=[w["latitude"],w["longitude"]]))
def save(dataset,name,value):
    path=ROOT/"data"/dataset/(name+".json")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
for name,value in [("places",places),("parking",parking),("weather",weather)]:
    save("real",name,value)
demo_places=[]
for id,n,c,ind,lo,hi in [("A","模擬餐廳 A","餐飲",True,220,320),("B","模擬餐廳 B","餐飲",True,250,350),("C","模擬餐廳 C","餐飲",True,450,600),("L1","模擬戶外景點","戶外休閒",False,0,0),("L2","模擬室內景點","室內休閒",True,0,0),("U","模擬資訊不足餐廳","餐飲",True,None,None)]:
    demo_places.append(dict(id=id,district=D[1],name=n,category=c,address="合成資料，非實際地址",indoor=ind,opening_hours="每日16:00–22:00" if id!="U" else None,price_min=lo,price_max=hi,source_url=None,source_ids=["DEMO:"+id],checked_at=STAMP,price_basis="合成測試"))
demo_parking=[dict(id=id,district=D[1],name="模擬停車場 "+id,address="合成資料",opening_hours="24小時",rate_rule={"hourly":rate,"unit_minutes":60,"billing_basis":"模擬","original":"模擬"},source_url=None,source_ids=["DEMO:"+id],checked_at=STAMP) for id,rate in [("P1",40),("P2",20)]]
demo_weather=[dict(district=D[1],start="2026-12-29T18:00:00+08:00",end="2026-12-29T21:00:00+08:00",precipitation_probability=10,weather_code=0,rain=False,issued_at=None,retrieved_at="2026-12-29T00:00:00+08:00",source_url=None,source_ids=["DEMO:DRY_BASELINE"],note="虛構驗收基準：未回報下雨時，18:00–21:00 模擬乾燥。非真實預報。")]
for name,value in [("places",demo_places),("parking",demo_parking),("weather",demo_weather)]: save("demo",name,value)
print({d:{"places":sum(x["district"]==d for x in places),"parking":sum(x["district"]==d for x in parking),"weather":sum(x["district"]==d for x in weather)} for d in D})
