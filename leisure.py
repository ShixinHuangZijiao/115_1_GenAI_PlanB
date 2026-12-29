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
BROWSE_TYPES={"shopping_mall","department_store","book_store","library"}
BROWSE_NOTE="計畫僅逛街、閱讀或參觀公共區，不購物、不使用付費設施；預留基本支出 NT$ 0，不代表已證實免費入場。現場若需門票或低消須重新評估。"
MANDATORY_FEE=r"門票|入場費|參觀費|低消|最低消費|入館費|需購票|需付費|須付費|採收費制|付費入場|每人收費|需收費|每局|每小時|套票"

def browse_estimate(p,verified_browse=False,google=False):
    """Separate optional retail consumption from the cost of the specifically planned activity."""
    if p.get("category")=="餐飲" or not verified_browse or p.get("admission_free") is True:return p
    basis=p.get("price_basis","")
    # Independent evidence of a mandatory fee must never be overwritten. For Google, a retail priceRange is shopping spend, not an admission quote.
    if not google and (p.get("admission_paid") and re.search(MANDATORY_FEE,basis) or p.get("price_max") is not None and p["price_max"]>0 and not re.search(r"商品|書籍|購物|選購|消費區間|售價",basis)):return p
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
    if pref=="免費限定" and status!="free":return "未有明確免費入場證據（不購物的預估不等於已證實免費）"
    if pref=="付費活動" and status not in ("paid","paid_unknown"):return "未有付費活動證據"
    if cap is not None and (p.get("price_max") is None or status=="unknown" or p["price_max"]>cap):return "休閒費用未知或超過獨立休閒預算"
    return None

def fits(p,req):return constraint_reason(p,req) is None

def total_fits(p,req,used):
    if not fits(p,req):return False
    cap=req.get("leisure_budget")
    return p.get("category")=="餐飲" or cap is None or (p.get("price_max") is not None and used+p["price_max"]<=cap)
