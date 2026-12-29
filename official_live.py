"""Direct live official-source connectors. Parse current HTML, never read cached snapshots."""
import re
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import httpx
from bs4 import BeautifulSoup
from tools import TAIPEI, _minutes
from live_data import identity, meal_price

Y_STORES="https://yoshinoya.com.tw/stores/"
Y_MENU="https://yoshinoya.com.tw/charcoal-grilled-beef-donburi/"
MALL="https://www.tcma.gov.taipei/News_Content.aspx?n=0D4E37187A7154F0&s=3CDB32A9AC16BEEA&sms=42464882E656FEC0"
Q_STORES={k:"https://www.chientu.com.tw/page/store/show.aspx?lang=TW&num="+n for k,n in {"中正區":"6","文山區":"63","新店區":"11"}.items()}
Q_MENU="https://www.chientu.com.tw/page/news/show.aspx?lang=TW&num=1561&page=1"
SIX="https://6orientalsavor.com/"
DAAN_BILLIARDS="https://www.daansports.com.tw/zh_TW/stadiums/node/1573724151001"
ALLOWED={Y_STORES,Y_MENU,MALL,Q_MENU,SIX,DAAN_BILLIARDS,*Q_STORES.values()}

def fetch_text(url):
    if url not in ALLOWED:raise ValueError("unapproved direct source")
    with httpx.Client(timeout=12,follow_redirects=False,headers={"User-Agent":"PlanB educational itinerary app; public source lookup"}) as c:
        r=c.get(url);r.raise_for_status()
        if len(r.content)>4_000_000:raise ValueError("source too large")
        return BeautifulSoup(r.content,"html.parser").get_text(" ",strip=True)

def y_hours(raw,day):
    # Parse the live page's daily / weekday time patterns. Fail closed on unexplained new layouts.
    v=re.sub(r"\s+","",raw).replace("星期","週").replace("周","週").replace("到","至").replace("～","~").replace("－","-")
    days="一二三四五六日"
    # No weekday qualifiers: repeated daily time range.
    daily=re.fullmatch(r"(\d{2}:\d{2})[~\-]?(隔日)?(\d{2}:\d{2})",v)
    if daily:return [(daily[1],"24:00" if daily[2] else daily[3])]
    pat=r"週([一二三四五六日])(?:至週([一二三四五六日]))?(\d{2}:\d{2})[~\-]?(隔日)?(\d{2}:\d{2})"
    rest=re.sub(pat,"",v).strip("，,；;")
    if re.sub(r"[，,；;]","",rest):return []
    out=[]
    for m in re.finditer(pat,v):
        a,b=days.index(m[1]),days.index(m[2] or m[1]);span=set(range(a,b+1)) if a<=b else set(range(a,7))|set(range(0,b+1))
        if day in span:out.append((m[3],"24:00" if m[4] else m[5]))
    return out

def direct_preference_ok(req,food,chain):
    # Do not silently use a meat or chain restaurant for explicit contradictory constraints.
    notes=req.get("notes","")
    if re.search(r"素食|純素|全素|vegan|vegetarian|蔬食",notes,re.I):return False
    if chain and re.search(r"(不要|不想|不吃|拒絕).{0,6}連鎖",notes):return False
    if re.search(r"(不吃|不要|過敏|禁吃).{0,5}牛",notes) and "牛" in food:return False
    if re.search(r"(不吃|不要|過敏|禁吃).{0,5}鴨",notes) and "鴨" in food:return False
    if re.search(r"(不吃|不要|過敏|禁吃).{0,5}(魚|海鮮)",notes) and ("鰹" in food or "海鮮" in food):return False
    # Obvious cuisine requests should not be overridden by the connector.
    if re.search(r"(只要|只吃|一定要|想吃|改吃).{0,6}(義式|義大利|韓式|韓國|泰式|泰國|西餐|素食|中式)",notes):return False
    return True

def food_row(req,stamp,name,addr,amount,item,windows,hours,store,menu):
    pid=identity(name,addr)
    if req["district"] not in addr or amount>req["budget_per_person"] or pid in req["exclude_ids"] or name in req.get("exclude_names",[]) or addr in req.get("exclude_names",[]):return None
    windows=[w for w in windows if max(w[0],req["start_time"])<min(w[1],req["end_time"])]
    if not windows:return None
    return {"id":pid,"district":req["district"],"name":name,"address":addr,"category":"餐飲","indoor":True,"price_min":amount,"price_max":amount,"price_basis":f"官方菜單公告：{item} NT$ {amount}；現場品項與額外費用需確認。","source_url":store,"hours_source_url":store,"price_source_url":menu,"source_ids":[pid],"source_kind":"live_web","retrieval_method":"official_http","checked_at":stamp,"schedule_date":req["date"],"schedule_windows":windows,"opening_hours":hours,"availability":"unknown"}

def q_rows(store,menu,req,stamp,url):
    if not direct_preference_ok(req,"薑母鴨鍋",True) or "全門市" not in menu:return []
    amount=re.search(r"錢都x雅方薑母鴨\s*(\d{2,4})\s*元",menu,re.I)
    m=re.search(r"門市資訊\s*錢都日式涮涮鍋-([^\s(]+店)\s*\([^)]*\)\s*電話[：:]\s*[^\s]+\s*地址[：:]\s*(.*?)\s*營業時間[：:]\s*(.*?)\s*回列表頁",store)
    if not amount or not m:return []
    # Take only the interval matching the request's weekday. Late closing is clipped at midnight.
    raw=m[3];norm=re.sub(r"\s+","",raw).replace("周","週").replace("～","~").replace("–","-").replace("－","-")
    weekday=datetime.fromisoformat(req["date"]).weekday();days="一二三四五六日";windows=[]
    parts=re.split(r"[，,；;]",norm)
    for part in parts:
        h=re.fullmatch(r"(?:週([一二三四五六日])(?:至週([一二三四五六日]))?)?(\d{2}:\d{2})[~\-](\d{2}:\d{2})\(?最後收客(?:時間)?[：:]?(\d{2}:\d{2})\)?",part)
        if not h:return []
        if h[1] and not days.index(h[1])<=weekday<=days.index(h[2] or h[1]):continue
        a,b,c=h[3],h[4],h[5]
        if b<=a:b="24:00"
        if c<a:c="24:00"
        if a<=c<=b:windows.append([a,b,c])
    row=food_row(req,stamp,"錢都"+m[1],m[2].strip(),int(amount[1]),"雅方薑母鴨鍋",windows,raw,url,Q_MENU)
    return [row] if row else []

def six_rows(page,req,stamp):
    if not direct_preference_ok(req,"鰹香醬油拉麵",False):return []
    m=re.search(r"鰹香[・‧．]醬油拉麵\s+[^0-9]{1,100}\s+(\d{2,3})(?!\d)",page)
    a=re.search(r"地址\s+\d{3}\s+(台北市文山區.*?)\s+電話",page)
    h=re.search(r"營業時間\s+週一\s*[–－-]\s*週五\s+(\d{2}:\d{2})[–－-](\d{2}:\d{2})[・･]\s*(\d{2}:\d{2})[–－-](\d{2}:\d{2})\s+週六\s*[–－-]\s*週日\s+(\d{2}:\d{2})[–－-](\d{2}:\d{2})[・･]\s*(\d{2}:\d{2})[–－-](\d{2}:\d{2})",page)
    if not(m and a and h):return []
    addr=re.sub(r"\s+","",a[1]);day=datetime.fromisoformat(req["date"]).weekday()
    offset=1 if day<5 else 5;windows=[[h[offset],h[offset+1],h[offset+1]],[h[offset+2],h[offset+3],h[offset+3]]]
    row=food_row(req,stamp,"六宴食堂",addr,int(m[1]),"鰹香醬油拉麵",windows,h[0],SIX,SIX)
    return [row] if row else []


def meal_rows(stores,menu,req,stamp):
    result=[]
    if not direct_preference_ok(req,"炭香牛燒肉丼",True):return result
    # This is an exact current published menu item; never use a cached amount.
    m=re.search(r"炭香牛燒肉丼\s*[｜|：:]\s*(?:只要\s*)?(\d{2,4})\s*元",menu)
    service=re.search(r"🕙\s*(\d{2}:\d{2})\s*[－~～\-]\s*(\d{2}:\d{2})",menu)
    if not m or not service:return result
    amount=int(m[1])
    if amount>req["budget_per_person"]:return result
    day=datetime.fromisoformat(req["date"]).weekday()
    rows=re.findall(r"([^ ]+店)\s+詳細資訊\s*>\s*\1\s+地址[：:]\s*(.*?)\s+map\s+電話[：:]\s*.*?營業時間[：:]\s*(.*?)\s+支付工具",stores)
    for branch,addr,hours in rows:
        if req["district"] not in addr:continue
        name="吉野家"+branch
        pid=identity(name,addr)
        if pid in req["exclude_ids"] or name in req.get("exclude_names",[]) or addr in req.get("exclude_names",[]):continue
        windows=[]
        for a,b in y_hours(hours,day):
            start=max(a,service[1]);end=min(b,service[2])
            if start<end and max(start,req["start_time"])<min(end,req["end_time"]):windows.append([start,end,end])
        if not windows:continue
        result.append({"id":pid,"district":req["district"],"name":name,"address":addr,"category":"餐飲","indoor":True,"price_min":amount,"price_max":amount,"price_basis":f"官方菜單炭香牛燒肉丼 NT$ {amount}，公告供應 {service[1]}–{service[2]}；現場品項與額外費用需確認。","source_url":Y_STORES,"hours_source_url":Y_STORES,"price_source_url":Y_MENU,"source_ids":[pid],"source_kind":"live_web","retrieval_method":"official_http","checked_at":stamp,"schedule_date":req["date"],"schedule_windows":windows,"opening_hours":hours+"；指定菜單供應 "+service[1]+"–"+service[2],"availability":"unknown"})
    return result

def mall_rows(text,req,stamp):
    # Municipal page describes a publicly accessible shopping corridor; price estimate
    # for walking only excludes all purchases and paid facilities, not an admission guarantee.
    if req["district"]!="中正區" or "台北地下街" not in text or "大型的百貨商場" not in text:return []
    addr=re.search(r"地址\s*(臺北市中正區市民大道一段\d+號\(地下街\))",text)
    hours=re.search(r"營業時間\s*(上午(\d+)時至晚上(\d+)時(\d+)分\s*\(周一至周五\)；上午(\d+)時至晚上(\d+)時\(周六、日及例假日\))",text)
    if not addr or not hours:return []
    day=datetime.fromisoformat(req["date"]).weekday()
    start=f"{int(hours[2] if day<5 else hours[5]):02d}:00"
    end=f"{int(hours[3] if day<5 else hours[6])+12:02d}:{int(hours[4]) if day<5 else 0:02d}"
    if max(start,req["start_time"])>=min(end,req["end_time"]):return []
    name="台北地下街";address=addr[1]
    if name in req.get("exclude_names",[]) or address in req.get("exclude_names",[]) or identity(name,address) in req["exclude_ids"]:return []
    return [{"id":identity(name,address),"district":req["district"],"name":name,"address":address,"category":"室內休閒","indoor":True,"price_min":0,"price_max":0,"admission_free":False,"browse_assumption":True,"leisure_subtypes":["商圈百貨與書店"],"price_basis":"市府資料為地下商場；僅安排步行逛街、不購物或使用付費設施的預算估計 0 元。特定活動、購物另計。","source_url":MALL,"hours_source_url":MALL,"price_source_url":MALL,"source_ids":[identity(name,address)],"source_kind":"live_web","retrieval_method":"official_http","checked_at":stamp,"schedule_date":req["date"],"schedule_windows":[[start,end,end]],"opening_hours":hours[1],"availability":"unknown"}]

def daan_billiards_rows(text,req,stamp):
    """Parse only present venue-owned rate/hours. One table, two players; no reservation assurance."""
    from leisure import billiards_fee,fits,billiards_only
    from live_data import NEARBY_DISTRICTS
    import math
    if not billiards_only(req) or req.get("people") not in (1,2):return []
    if req["district"]!="大安區" and (not req.get("allow_nearby") or "大安區" not in NEARBY_DISTRICTS.get(req["district"],())):return []
    # Source announces Lunar New Year closures. Avoid its possible period absent dated holiday evidence.
    target=datetime.fromisoformat(req["date"])
    if target.month in (1,2) and (target.month==2 or target.day>=20):return []
    rate=re.search(r"收費標準\s*(\d{1,4})\s*元\s*[/／]\s*小時\s*[/／]\s*[檯桌]",text)
    hours=re.search(r"撞球室[\s\d\-–]*Billiard Room[\s\d\-–]*開放時間\s*[:：]\s*(\d{1,2}:\d{2})\s*[-~～–]\s*(\d{1,2}:\d{2})",text,re.I)
    address=re.search(r"(?:臺|台)北市大安區辛亥路三段\d+號",text)
    if not all((rate,hours,address)) or not re.search(r"單次預約以1小時\(整點\)為單位",text) or "使用前30分鐘" not in text:return []
    def normalize(v):a,b=v.split(":");return f"{int(a):02d}:{b}"
    a,b=map(normalize,hours.groups());start=max(_minutes(a),math.ceil((_minutes(req["start_time"])+30)/60)*60);end=min(_minutes(b),_minutes(req["end_time"]));cost=int(rate[1])
    if cost<=0:return []
    cap=req.get("leisure_budget")
    length=min(180,((end-start)//60)*60)
    if cap is not None:length=min(length,(int(cap*req["people"]//cost))*60)
    if length<60:return []
    exact=f"{start//60:02d}:{start%60:02d}";pid=identity("大安運動中心撞球室",address[0]);
    if pid in req.get("exclude_ids",[]) or address[0] in req.get("exclude_names",[]) or "大安運動中心撞球室" in req.get("exclude_names",[]):return []
    row={"id":pid,"district":"大安區","name":"大安運動中心撞球室","address":address[0],"category":"室內休閒","indoor":True,"price_min":None,"price_max":None,"price_basis":rate[0],"source_url":DAAN_BILLIARDS,"hours_source_url":DAAN_BILLIARDS,"price_source_url":DAAN_BILLIARDS,"source_ids":[pid],"source_kind":"live_web","retrieval_method":"official_http","checked_at":stamp,"schedule_date":req["date"],"schedule_windows":[[a,b,b]],"opening_hours":f"撞球室開放時間 {a}–{b}；整點預約、使用前30分鐘報到；除夕、初一休館，臨時公告另核","availability":"unknown","leisure_subtypes":["撞球"],"admission_free":False,"admission_paid":True}
    row=billiards_fee(row,{"fee_unit":"per_table_hour","fee_rate":cost,"fee_extra":0,"fee_scope":"all_days","activity_minutes":length},req)
    if not row.get("activity_fee_verified") or not fits(row,req):return []
    row.update(activity_exact_start=exact,price_basis=row["price_basis"]+"；依場館整點預約單位，已在行程前留30分鐘報到；請先確認是否有空桌，沒有完成預約。")
    return [row]

def discover_official(req,category):
    stamp=datetime.now(TAIPEI).isoformat(timespec="seconds")
    sources={}
    if category=="餐飲":
        # Multiple independent official providers: one unavailable page cannot block others.
        urls=[Y_STORES,Y_MENU,Q_STORES[req["district"]],Q_MENU]
        if req["district"]=="文山區":urls.append(SIX)
        def load(url):
            try:return url,fetch_text(url)
            except (httpx.HTTPError,ValueError,KeyError,TypeError):return url,None
        with ThreadPoolExecutor(max_workers=4) as pool:pages=dict(pool.map(load,urls))
        titles={Y_STORES:"吉野家官方店舖資訊",Y_MENU:"吉野家官方餐點公告",Q_STORES[req["district"]]:"錢都官方門市",Q_MENU:"錢都官方品項公告",SIX:"六宴食堂官方菜單及營業時間"}
        sources={url:titles[url] for url,t in pages.items() if t}
        rows=[]
        parsers=[]
        if pages.get(Y_STORES) and pages.get(Y_MENU):parsers.append(lambda:meal_rows(pages[Y_STORES],pages[Y_MENU],req,stamp))
        q=Q_STORES[req["district"]]
        if pages.get(q) and pages.get(Q_MENU):parsers.append(lambda:q_rows(pages[q],pages[Q_MENU],req,stamp,q))
        if pages.get(SIX):parsers.append(lambda:six_rows(pages[SIX],req,stamp))
        for parse in parsers:
            try:rows.extend(parse())
            except (ValueError,KeyError,TypeError):pass
        return {"status":"ok" if rows else ("insufficient" if sources else "unavailable"),"places":rows,"sources":sources,"retrieved_at":stamp}
    from leisure import billiards_only
    from live_data import NEARBY_DISTRICTS
    if category=="休閒" and billiards_only(req) and (req["district"]=="大安區" or req.get("allow_nearby") and "大安區" in NEARBY_DISTRICTS.get(req["district"],())):
        try:
            text=fetch_text(DAAN_BILLIARDS);sources={DAAN_BILLIARDS:"大安運動中心官方撞球室收費及開放時間"}
            rows=daan_billiards_rows(text,req,stamp)
            return {"status":"ok" if rows else "insufficient","places":rows,"sources":sources,"retrieved_at":stamp}
        except (httpx.HTTPError,ValueError,KeyError,TypeError):return {"status":"unavailable","places":[],"sources":sources,"retrieved_at":stamp}
    if category=="休閒" and req["district"]=="中正區" and (not req.get("leisure_types") or "商圈百貨與書店" in req["leisure_types"]):
        try:
            text=fetch_text(MALL);sources={MALL:"臺北市市場處官方台北地下街"}
            rows=mall_rows(text,req,stamp)
            return {"status":"ok" if rows else "insufficient","places":rows,"sources":sources,"retrieved_at":stamp}
        except (httpx.HTTPError,ValueError,KeyError,TypeError):return {"status":"unavailable","places":[],"sources":sources,"retrieved_at":stamp}
    return {"status":"not_applicable","places":[],"sources":{},"retrieved_at":stamp}
