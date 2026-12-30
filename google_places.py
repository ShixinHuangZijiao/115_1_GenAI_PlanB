"""Google Places (New): request-scoped candidate evidence; never pass to an LLM."""
import hashlib
import math
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlencode,quote
import httpx
from tools import TAIPEI
from live_data import address_district, NEW_TAIPEI, time_fits
from leisure import google_subtypes,keywords,browse_estimate,BROWSE_TYPES,ENTERTAINMENT_QUERIES
from meal_style import google_style_evidence,keywords as cuisine_keywords

ENDPOINT="https://places.googleapis.com/v1/places:searchText"
FIELD_MASK="places.id,places.displayName,places.formattedAddress,places.googleMapsUri,places.businessStatus,places.currentOpeningHours,places.regularOpeningHours,places.priceRange,places.priceLevel,places.primaryType,places.types,places.attributions"
MAX_GOOGLE_CALLS=6
PRICE_LEVELS={"PRICE_LEVEL_FREE":"免費級別","PRICE_LEVEL_INEXPENSIVE":"平價級別","PRICE_LEVEL_MODERATE":"中價級別","PRICE_LEVEL_EXPENSIVE":"高價級別","PRICE_LEVEL_VERY_EXPENSIVE":"極高價級別"}
INDOOR={"museum","art_gallery","aquarium","book_store","library","shopping_mall","movie_theater","performing_arts_theater","cultural_center","community_center","bowling_alley","indoor_playground","amusement_center","video_arcade","department_store","billiards_hall","billiard_hall","pool_hall","escape_room"}
OUTDOOR={"park","national_park","garden","botanical_garden","hiking_area","plaza","playground","zoo","observation_deck"}
def is_google_id(x):
    return isinstance(x,str) and x.startswith("GPL-")

def google_row(p):
    return p.get("retrieval_method")=="google_places"

def _money(m):
    if not isinstance(m,dict) or m.get("currencyCode")!="TWD":return None
    try:
        if isinstance(m.get("units",0),bool) or isinstance(m.get("nanos",0),bool):return None
        u=int(m.get("units",0));n=int(m.get("nanos",0))
        if u<0 or not 0<=n<1000000000:return None
        v=u+n/1000000000
        return v if 0<=v<=30000 else None
    except (ValueError,TypeError,OverflowError):return None

def _price(p):
    r=p.get("priceRange")
    r=r if isinstance(r,dict) else {}
    lo,hi=_money(r.get("startPrice")),_money(r.get("endPrice"))
    if lo is None or hi is None or lo>hi:return lo,None
    return math.floor(lo),math.ceil(hi)

def _point(p,base,dated):
    if not isinstance(p,dict):raise ValueError("point")
    h,m=p.get("hour",0),p.get("minute",0)
    if type(h)!=int or type(m)!=int or not(0<=h<24 and 0<=m<60):raise ValueError("clock")
    if dated:
        d=p.get("date")
        if not isinstance(d,dict):raise ValueError("date")
        offset=(date(d["year"],d["month"],d["day"])-base).days
    else:
        weekday=p.get("day")
        if type(weekday)!=int or not 0<=weekday<=6:raise ValueError("day")
        offset=(weekday-((base.weekday()+1)%7))%7
    return offset*1440+h*60+m

def _periods(hours,base,dated):
    """Only exact-date periods for current schedules; regular weekly recurrence with split shifts."""
    if not isinstance(hours,dict) or not isinstance(hours.get("periods"),list):return None
    out=[]
    for period in hours["periods"]:
        if not isinstance(period,dict):return None
        o,c=period.get("open"),period.get("close")
        try:
            if not dated and isinstance(o,dict) and o.get("day")==0 and o.get("hour",0)==0 and o.get("minute",0)==0 and c is None:
                out.append((0,1440));continue
            start,end=_point(o,base,dated),_point(c,base,dated)
            if not dated:
                if end<=start:end+=7*1440
                for shift in (0,-7*1440):
                    a,b=max(0,start+shift),min(1440,end+shift)
                    if a<b:out.append((a,b))
            else:
                a,b=max(0,start),min(1440,end)
                if a<b:out.append((a,b))
        except (KeyError,ValueError,TypeError,OverflowError):return None
    hh=lambda x:f"{x//60:02d}:{x%60:02d}"
    return [[hh(a),hh(b),hh(b)] for a,b in sorted(set(out))]

def _hours(p,requested,now):
    target=date.fromisoformat(requested)
    current=p.get("currentOpeningHours")
    if 0<=(target-now.date()).days<=6 and isinstance(current,dict):
        windows=_periods(current,target,True)
        if windows is not None:
            return windows,"Google Maps 指定日期公告（未提供最後入場時間）",False
        # A current-hours response with missing date evidence may include a special closure;
        # don't replace it with a normal schedule when it explicitly marks the requested date unusual.
        for sd in current.get("specialDays",[]) or []:
            if sd.get("date")=={"year":target.year,"month":target.month,"day":target.day}:return [],"Google Maps 特殊日期時段未知",True
    regular=_periods(p.get("regularOpeningHours"),target,False)
    return regular or [],"Google Maps 常態營業時間（指定日期／假日及最後入場待確認）",True

def normalize(p,req,scope,category,now=None):
    now=now or datetime.now(TAIPEI)
    if not isinstance(p,dict) or p.get("businessStatus")!="OPERATIONAL":return None
    raw_id=p.get("id"); name=(p.get("displayName") or {}).get("text"); address=p.get("formattedAddress")
    if not all(isinstance(x,str) and x.strip() for x in (raw_id,name,address)):return None
    district=address_district(address,scope)
    if not district:return None
    pid="GPL-"+hashlib.sha256(raw_id.encode()).hexdigest()[:20]
    if pid in req["exclude_ids"]:return None
    types=set(x for x in p.get("types",[]) if isinstance(x,str))
    primary=p.get("primaryType","")
    types.add(primary)
    subtype_tags=google_subtypes(types,name)
    if primary in BROWSE_TYPES or primary=="market":subtype_tags=[t for t in subtype_tags if t!="其他室內娛樂"]
    if category=="餐飲":
        if not(any("restaurant" in t for t in types) or types.intersection({"cafe","meal_takeaway","diner","food_court"})):return None
        cat="餐飲";indoor=True
    else:
        # Historical landmarks/monuments alone do not prove an indoor venue.
        # Strong outdoor names (e.g. gates) override broad landmark/cultural types;
        # explicit indoor primary types still cover indoor malls called 廣場.
        outdoor_name=bool(re.search(r"牌樓|城門|自由廣場|戶外廣場|河濱步道|登山步道",name)) or bool(re.search(r"(?:公園|步道|廣場)$",name) and primary not in INDOOR and not re.search(r"購物|百貨|商場|室內|影城|時尚廣場",name))
        if outdoor_name or primary in OUTDOOR or primary=="market" and not re.search(r"地下街|商場|購物中心|百貨|室內",name):cat="戶外休閒";indoor=False
        elif primary in INDOOR:cat="室內休閒";indoor=True
        elif types.intersection(OUTDOOR):cat="戶外休閒";indoor=False
        elif types.intersection(INDOOR):cat="室內休閒";indoor=True
        elif any(t in subtype_tags for t in ("撞球","密室逃脫","保齡球","其他室內娛樂")):cat="室內休閒";indoor=True
        else:return None
        if not indoor:subtype_tags=list(dict.fromkeys([t for t in subtype_tags if t!="其他室內娛樂"]+["戶外公園景點"]))
    from day_plan import indoor_required
    if not indoor and (district!=req["district"] or indoor_required(req)):return None
    try:windows,hours,regular=_hours(p,req["date"],now)
    except (ValueError,TypeError,OverflowError):windows,hours,regular=[], "Google Maps 營業時間未知",True
    lo,hi=_price(p)
    level=PRICE_LEVELS.get(p.get("priceLevel"),"")
    basis=(f"Google Maps 消費區間 NT$ {lo}–{hi}；採上限估算，非菜單或門票報價。" if lo is not None and hi is not None else f"Google Maps 最低參考 NT$ {lo}，上限未知；不得當作符合預算。" if lo is not None else "Google Maps 消費金額未知；等級不是金額。")
    if level:basis+=" "+level
    # Build canonical Google Maps link using the returned Place ID, not arbitrary URL text.
    url="https://www.google.com/maps/search/?"+urlencode({"api":1,"query":name,"query_place_id":raw_id})
    attrib=[]
    for x in p.get("attributions",[]) or []:
        if isinstance(x,dict) and isinstance(x.get("provider"),str):
            attrib.append(x["provider"][:100])
    meal_evidence=google_style_evidence(types,name,primary) if cat=="餐飲" else {}
    row={"id":pid,"district":district,"name":name[:150],"address":address[:200],"category":cat,"indoor":indoor,"price_min":lo,"price_max":hi,
            "price_basis":basis,"source_url":url,"hours_source_url":url,"price_source_url":url if hi is not None else None,"source_ids":[pid],"source_kind":"live_web",
            "retrieval_method":"google_places","checked_at":now.isoformat(timespec="seconds"),"schedule_date":req["date"],"schedule_windows":windows,"opening_hours":hours,
            "availability":"unknown","google_place_id":raw_id,"meal_styles":list(meal_evidence),"meal_style_evidence":meal_evidence,"leisure_subtypes":subtype_tags if cat!="餐飲" else [],"admission_free":False,"admission_paid":bool(cat!="餐飲" and lo is not None and lo>0),"estimated_google_price":hi is not None,"regular_hours_only":regular,"google_attributions":attrib}
    # Only clearly identified retail/public reading places are estimated as non-purchase browsing.
    browse=primary in BROWSE_TYPES or (not primary and bool(types.intersection(BROWSE_TYPES)) and not bool(types.intersection(OUTDOOR|{"movie_theater","museum","amusement_center","art_gallery","bowling_alley"}))) or primary=="market" and bool(re.search(r"地下街|商場|購物中心|百貨|商圈|夜市|市集|市場",name))
    # A library with restricted public access or a mixed entertainment venue is not a retail browsing assumption.
    if primary=="library" and not re.search(r"公共|市立|縣立|區立|國立公共|圖書館分館",name):browse=False
    if re.search(r"會員專屬|會員制|私人|校內|限定入場|付費|收費|需購票|密室|影城|遊樂園|VR|電玩|桌遊",name,re.I):browse=False
    if primary not in BROWSE_TYPES|{"market"} and types.intersection({"movie_theater","amusement_center","museum","art_gallery","bowling_alley"}):browse=False
    return browse_estimate(row,browse,google=True)

def query_text(req,scope,category,variant=False):
    # No free-form user text, previous venue names or credentials is sent to Google.
    area="、".join(("新北市" if d in NEW_TAIPEI else "台北市")+d for d in scope)
    if category=="餐飲":
        from day_plan import slots
        target=[s[0] for s in slots(req) if s[1]=="餐飲"]
        label=req.get("query_meal_label")
        period=label or " ".join(target) or ("午餐" if req["end_time"]<="16:00" else "晚餐")
        desired=cuisine_keywords(req,label)
        target_suffix=""
        target_budget=req.get("query_target_budget");target_window=req.get("query_slot_window")
        if type(target_budget) in (int,float) and math.isfinite(target_budget) and 0<=target_budget<=10000 and isinstance(target_window,list) and len(target_window)==2 and all(isinstance(t,str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00",t) for t in target_window) and target_window[0]<target_window[1]:
            wanted_date=str(req.get("date",""))
            try:date_term=" "+date.fromisoformat(wanted_date).isoformat() if re.fullmatch(r"\d{4}-\d{2}-\d{2}",wanted_date) else ""
            except ValueError:date_term=""
            target_suffix=f" 每人最多 {target_budget:g} 元 正式主餐 {target_window[0]}–{target_window[1]} 營業"+date_term
        if desired:return area+" "+period+" "+desired+" 餐廳"+(" 菜單" if variant else "")+target_suffix
        q="平價 家常餐廳 主餐 小吃 牛肉麵 水餃" if variant else "餐廳 在地小吃 便當 麵飯 平價美食"
        return area+" "+period+" "+q+target_suffix
    window=req.get("query_slot_window")
    when=(" "+window[0]+"–"+window[1]+" 營業") if isinstance(window,list) and len(window)==2 else ""
    if req.get("query_entertainment_kind") in ENTERTAINMENT_QUERIES:return area+" "+ENTERTAINMENT_QUERIES[req["query_entertainment_kind"]]+when
    if keywords(req):return area+" "+keywords(req)+when+(" 營業時間 活動費用" if variant else "")
    return area+when+(" 室內 展覽 博物館 書店 商場 景點" if not variant else " 美術館 文化中心 圖書館 電影院 休閒景點")

def search_places(key,req,scope,category,variant=False,transport=None):
    """One bounded HTTP call. Return normalized rows; never record response body or key."""
    query=query_text(req,scope,category,variant)
    headers={"X-Goog-Api-Key":key,"X-Goog-FieldMask":FIELD_MASK,"Content-Type":"application/json"}
    body={"textQuery":query,"languageCode":"zh-TW","regionCode":"TW","pageSize":20}
    try:
        response=(transport or httpx.post)(ENDPOINT,headers=headers,json=body,timeout=12,follow_redirects=False)
        if response.status_code!=200:return {"status":"unavailable","rows":[],"calls":1,"http_status":response.status_code}
        raw=response.json()
        if not isinstance(raw,dict):return {"status":"unavailable","rows":[],"calls":1}
        rows=[]
        for p in raw.get("places",[])[:20]:
            try:r=normalize(p,req,scope,category)
            except (ValueError,TypeError,AttributeError,KeyError):r=None
            if r:rows.append(r)
        return {"status":"ok" if rows else "insufficient","rows":rows,"calls":1}
    except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError):
        return {"status":"unavailable","rows":[],"calls":1}

def model_previous(previous):
    """Retain only non-Google plan fields for LLM; Google result is not a context document."""
    if not previous:return previous
    if not any(is_google_id(r.get("place_id")) for r in previous.get("itinerary",[])):
        return previous
    return {"itinerary":[r for r in previous.get("itinerary",[]) if not is_google_id(r.get("place_id"))],"parking":previous.get("parking"),"status":"partial","unknowns":[]}

def acceptance_export(answer):
    """Never serialize current Google Places records into downloadable artifacts."""
    if not answer.get("google_evidence") and not answer.get("result",{}).get("google_used"):
        return {k:v for k,v in answer.items() if k!="route_legs"}
    result=answer["result"]
    export={k:answer[k] for k in ("model_calls","agent_model_calls","web_model_calls","tool_calls","tokens","dataset","web_actions","google_calls","route_calls") if k in answer}
    export["result"]={"status":result["status"],"outcome":result.get("outcome"),"stop_count":len(result["itinerary"]),"missing_components":result.get("missing_components",[])}
    export["trace"]=[{k:t[k] for k in ("name","status","origin","authorized","agent_round","parent_agent_round","google_local_candidate_count","google_local_eligible_count") if k in t} for t in answer["trace"]]
    return export


def refresh_place(key,raw_id,req,category,transport=None):
    """Refresh allowed place ID only; returned details remain request-local."""
    if not isinstance(raw_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,250}",raw_id):return {"status":"unavailable","rows":[],"calls":0}
    from live_data import NEARBY_DISTRICTS
    scope=[req["district"]]+(list(NEARBY_DISTRICTS.get(req["district"],[])) if req.get("allow_nearby") else [])
    try:
        r=(transport or httpx.get)("https://places.googleapis.com/v1/places/"+quote(raw_id,safe=""),headers={"X-Goog-Api-Key":key,"X-Goog-FieldMask":FIELD_MASK.replace("places.","")},params={"languageCode":"zh-TW","regionCode":"TW"},timeout=12,follow_redirects=False)
        if r.status_code!=200:return {"status":"unavailable","rows":[],"calls":1}
        p=normalize(r.json(),req,scope,"餐飲" if category=="餐飲" else "休閒")
        return {"status":"ok" if p else "insufficient","rows":[p] if p else [],"calls":1}
    except Exception:return {"status":"unavailable","rows":[],"calls":1}
