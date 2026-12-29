"""Direct live official-source connectors. Parse current HTML, never read cached snapshots."""
import re
from datetime import datetime
import httpx
from bs4 import BeautifulSoup
from tools import TAIPEI, _minutes
from live_data import identity, meal_price

Y_STORES="https://yoshinoya.com.tw/stores/"
Y_MENU="https://yoshinoya.com.tw/charcoal-grilled-beef-donburi/"
MALL="https://www.tcma.gov.taipei/News_Content.aspx?n=0D4E37187A7154F0&s=3CDB32A9AC16BEEA&sms=42464882E656FEC0"

def fetch_text(url):
    if url not in (Y_STORES,Y_MENU,MALL):raise ValueError("unapproved direct source")
    with httpx.Client(timeout=12,follow_redirects=False,headers={"User-Agent":"PlanB educational itinerary app; public source lookup"}) as c:
        r=c.get(url);r.raise_for_status()
        if len(r.content)>4_000_000:raise ValueError("source too large")
        return BeautifulSoup(r.content,"html.parser").get_text(" ",strip=True)

def y_hours(raw,day):
    # Parse the live page's daily / weekday time patterns. Fail closed on unexplained new layouts.
    v=re.sub(r"\s+","",raw).replace("星期","週").replace("到","至").replace("～","~").replace("－","-")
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

def meal_rows(stores,menu,req,stamp):
    result=[]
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
    return [{"id":identity(name,address),"district":req["district"],"name":name,"address":address,"category":"室內休閒","indoor":True,"price_min":0,"price_max":0,"price_basis":"市府資料為地下商場；僅安排步行逛街、不購物或使用付費設施的預算估計 0 元。特定活動、購物另計。","source_url":MALL,"hours_source_url":MALL,"price_source_url":MALL,"source_ids":[identity(name,address)],"source_kind":"live_web","retrieval_method":"official_http","checked_at":stamp,"schedule_date":req["date"],"schedule_windows":[[start,end,end]],"opening_hours":hours[1],"availability":"unknown"}]

def discover_official(req,category):
    stamp=datetime.now(TAIPEI).isoformat(timespec="seconds")
    sources={}
    try:
        if category=="餐飲":
            stores=fetch_text(Y_STORES);menu=fetch_text(Y_MENU)
            sources={Y_STORES:"吉野家官方店舖資訊",Y_MENU:"吉野家官方餐點公告"}
            rows=meal_rows(stores,menu,req,stamp)
        elif category=="休閒" and req["district"]=="中正區":
            text=fetch_text(MALL)
            sources={MALL:"臺北市市場處官方台北地下街"}
            rows=mall_rows(text,req,stamp)
        else:return {"status":"not_applicable","places":[],"sources":{},"retrieved_at":stamp}
        return {"status":"ok" if rows else "insufficient","places":rows,"sources":sources,"retrieved_at":stamp}
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        return {"status":"unavailable","places":[],"sources":sources,"retrieved_at":stamp}
