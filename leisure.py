"""Leisure preferences are separate from meal budget and checked outside the model."""
import re
SUBTYPES={
 "商圈百貨與書店":("商圈 百貨 商場 書店",{"shopping_mall","book_store","department_store","market","library"},r"商圈|百貨|商場|購物中心|書店|圖書館|地下街"),
 "博物館展覽與文化景點":("博物館 美術館 展覽 文化中心",{"museum","art_gallery","cultural_center","historical_landmark","monument"},r"博物館|美術館|展覽|藝術館|文化中心|紀念館|古蹟"),
 "保齡球":("保齡球館 bowling alley",{"bowling_alley"},r"保齡球|bowling"),
 "撞球":("撞球館 台球 billiards pool hall",{"billiards_hall","billiard_hall","pool_hall"},r"撞球|台球|billiard|pool hall"),
 "密室逃脫":("密室逃脫 escape room",{"escape_room"},r"密室逃脫|密室解謎|escape room"),
 "其他室內娛樂":("電影院 電子遊樂 桌遊 室內遊樂場",{"movie_theater","performing_arts_theater","indoor_playground","amusement_center","video_arcade","aquarium","community_center"},r"電影院|影城|遊樂場|遊戲場|桌遊|水族館|劇場|電子遊樂"),
 "戶外公園景點":("公園 戶外 景點 步道",{"park","national_park","garden","botanical_garden","hiking_area","plaza","playground","zoo","observation_deck"},r"公園|花園|步道|廣場|動物園|觀景台|戶外景點"),
}
PREFERENCES=("不限","免費限定","付費活動")

def selected(req):return req.get("leisure_types",[]) or []

def keywords(req):return "；".join(SUBTYPES[x][0] for x in selected(req) if x in SUBTYPES)

def google_subtypes(types,name):
    tags=[label for label,(_,codes,_) in SUBTYPES.items() if types.intersection(codes)]
    # Google has no fine-grained type for some venues; only explicit venue name AND a compatible Google type.
    if types.intersection({"amusement_center","sports_activity_location","sports_complex","point_of_interest"}):
        for label in ("撞球","密室逃脫"):
            if re.search(SUBTYPES[label][2],name,re.I):tags.append(label)
    return list(dict.fromkeys(tags))

def web_subtypes(name,evidence):
    return [label for label,(_,_,pattern) in SUBTYPES.items() if re.search(pattern,name,re.I) and re.search(pattern,evidence,re.I)]

def tags(p):
    if "leisure_subtypes" in p:return p["leisure_subtypes"]
    if p.get("retrieval_method")=="official_http" and "地下街" in p.get("name",""):return ["商圈百貨與書店"]
    return []

def fee_status(p):
    price=p.get("price_max")
    if p.get("admission_free") is True and price==0:return "free"
    if price is not None and price>0:return "paid"
    if p.get("admission_paid") is True:return "paid_unknown"
    return "unknown"

def constraint_reason(p,req):
    if p.get("category")=="餐飲":return None
    chosen=selected(req)
    if chosen and not set(chosen).intersection(tags(p)):return "活動類型未符合或尚未核對"
    pref=req.get("leisure_spending","不限"); status=fee_status(p); cap=req.get("leisure_budget")
    if pref=="免費限定" and status!="free":return "未有明確免費入場證據"
    if pref=="付費活動" and status not in ("paid","paid_unknown"):return "未有付費活動證據"
    if cap is not None and (p.get("price_max") is None or status=="unknown" or p["price_max"]>cap):return "休閒費用未知或超過獨立休閒預算"
    return None

def fits(p,req):return constraint_reason(p,req) is None

def total_fits(p,req,used):
    if not fits(p,req):return False
    cap=req.get("leisure_budget")
    return p.get("category")=="餐飲" or cap is None or (p.get("price_max") is not None and used+p["price_max"]<=cap)
