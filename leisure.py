"""Leisure preferences are separate from meal budget and checked outside the model."""
import re
SUBTYPES={
 "商圈百貨與書店":("商圈 百貨 商場 書店",{"shopping_mall","book_store","department_store","market","library"},r"商圈|百貨|商場|購物中心|書店|圖書館|地下街|夜市|市集|市場"),
 "博物館展覽與文化景點":("博物館 美術館 展覽 文化中心",{"museum","art_gallery","cultural_center","historical_landmark","monument"},r"博物館|美術館|展覽|藝術館|文化中心|紀念館|古蹟"),
 "保齡球":("保齡球館 bowling alley",{"bowling_alley"},r"保齡球|bowling"),
 "撞球":("撞球館 台球 billiards pool hall",{"billiards_hall","billiard_hall","pool_hall"},r"撞球|台球|billiard|pool hall"),
 "密室逃脫":("密室逃脫 escape room",{"escape_room"},r"密室逃脫|密室解謎|escape room"),
 "其他室內娛樂":("電影院 影城 桌遊店 電子遊樂 VR 虛擬實境 娛樂",{"movie_theater","performing_arts_theater","indoor_playground","amusement_center","video_arcade","aquarium"},r"電影院|影城|電影館|遊樂場|遊樂園|遊戲場|桌遊|桌上遊戲|水族館|劇場|電子遊樂|遊藝場|電玩|虛擬實境|VR|KTV|卡拉OK"),
 "戶外公園景點":("公園 戶外 景點 步道",{"park","national_park","garden","botanical_garden","hiking_area","plaza","playground","zoo","observation_deck"},r"公園|花園|步道|廣場|動物園|觀景台|戶外景點"),
}
PREFERENCES=("不限","免費限定","付費活動")
ENTERTAINMENT="其他室內娛樂"
ENTERTAINMENT_QUERIES={"cinema":"電影院 影城 電影場次 全票票價","games":"桌遊店 電子遊樂場 VR 虛擬實境 每人活動費率","late":"夜間 電影院 電玩遊戲場 桌遊 KTV 深夜營業 票價 每小時"}
def entertainment_only(req):return selected(req)==[ENTERTAINMENT]
def is_entertainment(p):return ENTERTAINMENT in tags(p)

def fee_amount_present(amount,text):
    if type(amount) not in (int,float) or amount<0:return False
    if int(amount)!=amount:return False
    return bool(re.search(r"(?<!\d)"+str(int(amount))+r"\s*(?:元|NT\$|塊|/|／)|(?:NT\$|NTD|\$)\s*"+str(int(amount))+r"(?!\d)",text,re.I))

def duration_present(minutes,text):
    if re.search(r"(?<!\d)"+str(minutes)+r"\s*(?:分鐘|分|min)",text,re.I):return True
    if minutes%60==0 and re.search(r"(?<!\d)"+str(minutes//60)+r"\s*(?:小時|hr|hour)",text,re.I):return True
    return False

def activity_fee(row,raw,req,sources,match_source):
    """Require a concrete activity tariff and duration. Google typical spend is not an admission quote."""
    if not is_entertainment(row):return row
    import math
    from tools import _minutes
    basis=row.get("price_basis","");unit=raw.get("fee_unit");rate=raw.get("fee_rate");extra=raw.get("fee_extra",0);minutes=raw.get("activity_minutes")
    p=dict(row,activity_fee_verified=False,activity_fee_reason="未取得可核對的每人活動票價及計費方式")
    name=row.get("name","");cinema=bool(re.search(r"影城|電影院|電影館|電影放映",name+str(raw.get("type_evidence",""))))
    if row.get("admission_free") and not cinema:return row
    if row.get("admission_free") and cinema and raw.get("fee_unit")!="per_person_ticket":return p|{"activity_session_unknown":True,"schedule_windows":[],"activity_fee_reason":"免費場次的日期及片長尚未核對"}
    # Never treat a starting price or an unquantified add-on as a complete visit.
    if re.search(r"起價|起跳|最低起|費用另計|加價未|另加費用|未含必要|未確認|價格未知",basis) or (extra==0 and re.search(r"另加|另收|外加|加價|加收|服務費",basis) and not re.search(r"已含|含服務費|免收|不另收|不另加",basis)):return p|{"price_min":None,"price_max":None}
    valid=type(rate) in (int,float) and type(extra) in (int,float) and 0<=rate<=15000 and (rate>0 or row.get("admission_free")) and 0<=extra<=15000 and type(minutes)==int and 30<=minutes<=240 and (fee_amount_present(rate,basis) or rate==0 and row.get("admission_free")) and (extra==0 or fee_amount_present(extra,basis)) and (bool(re.search(r"每人|單人|一人|每位|一位|全票|成人票|個人",basis)) or rate==0 and row.get("admission_free"))
    if not valid:return p|{"price_min":None,"price_max":None}
    if unit=="per_person_hour" and re.search(r"每小時|每人每小時|每人.{0,8}60\s*分鐘|/小時|／小時",basis):total=math.ceil(minutes/60)*rate+extra
    elif unit=="per_person_session" and duration_present(minutes,basis):total=rate+extra
    elif unit=="per_person_ticket" and (re.search(r"票價|門票|全票|成人票|電影票|入場券",basis) or rate==0 and row.get("admission_free")):total=rate+extra
    else:return p|{"price_min":None,"price_max":None}
    if raw.get("price")!=total:return p|{"price_min":None,"price_max":None,"activity_fee_reason":"活動總價與來源計費方式不一致"}
    p.update(price_min=total,price_max=total,activity_minutes=minutes,activity_fee_verified=True,activity_fee_reason="每人指定活動費用已依公開費率核對，現場變動仍待確認")
    if cinema or unit=="per_person_ticket":
        start,end=raw.get("session_start"),raw.get("session_end");source=match_source(raw.get("session_source_url"),sources);ev=str(raw.get("session_evidence", ""))
        try:
            year,month,day=map(int,req["date"].split("-")); date_evidence=bool(req["date"] in ev or re.search(r"(?<!\d)0?"+str(month)+r"[/月.-]0?"+str(day)+r"(?:日|\b)",ev))
            valid_session=bool(source and date_evidence and raw.get("session_date")==req["date"] and _minutes(end)-_minutes(start)==minutes and start in ev and (end in ev or duration_present(minutes,ev)))
        except (TypeError,ValueError):valid_session=False
        if not valid_session:return p|{"activity_fee_reason":"票價有依據，但指定日期場次及片長／起訖尚未核對","activity_session_unknown":True,"schedule_windows":[]}
        p.update(activity_exact_start=start,schedule_windows=[[start,end,start]],hours_source_url=source,opening_hours=ev[:350],activity_session_unknown=False)
    return p

BROWSE_TYPES={"shopping_mall","department_store","book_store","library"}
BROWSE_NOTE="計畫僅逛街、閱讀或參觀公共區，不購物、不使用付費設施；預留基本支出 NT$ 0，不代表已證實免費入場。現場若需門票或低消須重新評估。"
MANDATORY_FEE=r"門票|入場費|參觀費|低消|最低消費|入館費|需購票|需付費|須付費|採收費制|付費入場|每人收費|需收費|每局|每小時|套票"

def browse_estimate(p,verified_browse=False,google=False):
    """Separate optional retail consumption from the cost of the specifically planned activity."""
    if p.get("category")=="餐飲" or not verified_browse or p.get("admission_free") is True:return p
    basis=p.get("price_basis","")
    # Independent evidence of a mandatory fee must never be overwritten. For Google, a retail priceRange is shopping spend, not an admission quote.
    if not google and (re.search(MANDATORY_FEE,basis) and not re.search(r"免門票|免費入場|免收|不收門票|無低消|不需購票",basis) or p.get("price_max") is not None and p["price_max"]>0 and not re.search(r"商品|書籍|購物|選購|消費區間|售價",basis)):return p
    estimated=dict(p)
    estimated.update(retail_price_min=p.get("price_min"),retail_price_max=p.get("price_max"),price_min=0,price_max=0,admission_free=False,admission_paid=False,browse_assumption=True,price_source_url=None,price_basis=BROWSE_NOTE+(" 原資料為可選消費參考，不是門票。" if p.get("price_max") is not None else ""))
    return estimated


def selected(req):return req.get("leisure_types",[]) or []

def keywords(req):return "；".join(SUBTYPES[x][0] for x in selected(req) if x in SUBTYPES)

def google_subtypes(types,name):
    tags=[label for label,(_,codes,_) in SUBTYPES.items() if types.intersection(codes)]
    # Google has no fine-grained type for some venues; only explicit venue name AND a compatible Google type.
    if types.intersection({"amusement_center","sports_activity_location","sports_complex","point_of_interest"}):
        for label in ("撞球","密室逃脫"):
            if re.search(SUBTYPES[label][2],name,re.I):tags.append(label)
        if not types.intersection({"shopping_mall","department_store","book_store"}) and re.search(r"虛擬實境|VR|桌遊|電玩|遊藝場|KTV|卡拉OK",name,re.I):tags.append(ENTERTAINMENT)
    return list(dict.fromkeys(tags))

def web_subtypes(name,evidence):
    return [label for label,(_,_,pattern) in SUBTYPES.items() if re.search(pattern,evidence,re.I) and (re.search(pattern,name,re.I) or name.strip() and name.strip() in evidence)]

def tags(p):
    if "leisure_subtypes" in p:return p["leisure_subtypes"]
    if p.get("retrieval_method")=="official_http" and "地下街" in p.get("name",""):return ["商圈百貨與書店"]
    return []

def fee_status(p):
    price=p.get("price_max")
    if p.get("admission_free") is True and price==0:return "free"
    if p.get("browse_assumption") is True:return "browse_estimate"
    if price is not None and price>0:return "paid"
    if p.get("admission_paid") is True:return "paid_unknown"
    return "unknown"

def constraint_reason(p,req):
    if p.get("category")=="餐飲":return None
    chosen=selected(req)
    if chosen and not set(chosen).intersection(tags(p)):return "活動類型未符合或尚未核對"
    pref=req.get("leisure_spending","不限"); status=fee_status(p); cap=req.get("leisure_budget")
    if pref=="免費限定" and status not in ("free","browse_estimate"):return "未有明確免費入場證據，且不是可按不購物估算的公共瀏覽活動"
    if pref=="付費活動" and status not in ("paid","paid_unknown"):return "未有付費活動證據"
    if p.get("activity_session_unknown"):return "票價有資料，但指定日期場次及時長未確認"
    if cap is not None and (p.get("price_max") is None or status=="unknown"):return "活動費用未查到，不能確認符合每人 NT$ "+str(cap)+" 上限"
    if cap is not None and is_entertainment(p) and p.get("retrieval_method")=="google_places" and status!="free":return "Google 消費區間不是實際票價／活動費，尚未核對上限"
    if cap is not None and p["price_max"]>cap:return "活動費用 NT$ "+str(p["price_max"])+" 超過每人 NT$ "+str(cap)+" 上限"
    return None

def fits(p,req):return constraint_reason(p,req) is None

def total_fits(p,req,used):
    if not fits(p,req):return False
    cap=req.get("leisure_budget")
    return p.get("category")=="餐飲" or cap is None or (p.get("price_max") is not None and used+p["price_max"]<=cap)
