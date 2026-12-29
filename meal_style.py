"""Recognize explicit cuisine intent and constrain meals by their own time window."""
import re
STYLES={
 "義大利麵":(r"義大利麵|意大利麵|pasta|spaghetti",set(),"義大利麵 pasta"),
 "義式料理":(r"義式料理|義式|義大利料理|意大利料理|italian",{"italian_restaurant"},"義式料理 Italian restaurant"),
 "日式料理":(r"日式料理|日本料理|日式|日料|japanese",{"japanese_restaurant","sushi_restaurant","ramen_restaurant"},"日式料理 日本料理"),
 "韓式料理":(r"韓式料理|韓國料理|韓式|韓料|korean",{"korean_restaurant"},"韓式料理 韓國料理"),
 "中式料理":(r"中式料理|中國料理|中式|中餐料理|chinese",{"chinese_restaurant"},"中式料理"),
 "台式料理":(r"台式料理|臺式料理|台灣料理|臺灣料理|台式|臺式|taiwanese",{"taiwanese_restaurant"},"台式料理"),
 "拉麵":(r"拉麵|ramen",{"ramen_restaurant"},"拉麵 ramen"),
 "壽司":(r"壽司|sushi",{"sushi_restaurant"},"壽司 sushi"),
 "泰式料理":(r"泰式料理|泰國料理|泰式|thai",{"thai_restaurant"},"泰式料理"),
 "越式料理":(r"越式料理|越南料理|越式|vietnamese",{"vietnamese_restaurant"},"越南料理"),
 "印度料理":(r"印度料理|印度菜|indian",{"indian_restaurant"},"印度料理"),
 "墨西哥料理":(r"墨西哥料理|墨西哥菜|mexican",{"mexican_restaurant"},"墨西哥料理"),
 "火鍋":(r"火鍋|鍋物|hot pot",{"hot_pot_restaurant"},"火鍋"),
 "披薩":(r"披薩|比薩|pizza",{"pizza_restaurant"},"披薩 pizza"),
 "漢堡":(r"漢堡|burger",{"hamburger_restaurant"},"漢堡 burger"),
 "牛排":(r"牛排|steak",{"steak_house"},"牛排 steak"),
 "素食":(r"素食|蔬食|vegetarian|vegan",{"vegetarian_restaurant","vegan_restaurant"},"素食 蔬食"),
}
LABELS={"午餐":"午餐","中餐":"午餐","中飯":"午餐","午飯":"午餐","中午":"午餐","晚餐":"晚餐","晚飯":"晚餐","晚上":"晚餐"}
LABEL_PATTERN="|".join(LABELS)
NEGATIVE=r"不想|不吃|不喜歡|不要|避免|不考慮"
AFFIRMATIVE=r"想吃|要吃|改吃|換吃|改成|換成|替換成|換為|改為|想要|希望吃|希望"
REPLACE_VENUE=r"換一家|換一間|換一個|換別家|換其他|換個|換間|換餐廳|改一家|替換餐廳|不要這家|不要這間|不喜歡這家|不喜歡這間"

def detect(text):return [s for s,(pattern,_,_) in STYLES.items() if re.search(pattern,text or "",re.I)]

def parse(notes):
    if not notes:return {}
    # Split on explicit meal labels, preserving generic prefix. Negated cuisine is not a positive request.
    portions=re.split("("+LABEL_PATTERN+")",notes)
    pref={}
    for i in range(0,len(portions),2):
        text=portions[i];label=LABELS[portions[i-1]] if i else "通用"
        if re.search(NEGATIVE,text):
            positive=re.search(r"(?:[，,；;。]|但|而|改|只)\s*(?:我)?(?:想吃|要吃|改吃|換吃|換成|改成|希望吃|希望)(.+)$",text)
            if not positive:continue
            text=positive.group(1)
        styles=detect(text)
        if styles:pref[label]=styles
    return pref

def preferences(req):return req.get("meal_preferences") or parse(req.get("notes",""))

def meal_label(start,end):
    from tools import _minutes
    lo,hi=_minutes(start),_minutes(end)
    lunch=max(0,min(hi,870)-max(lo,660));dinner=max(0,min(hi,1320)-max(lo,1020))
    return "午餐" if lunch>dinner else "晚餐" if dinner else "通用"

def wanted(req,label=None):
    pref=preferences(req)
    if label is not None:return pref.get(label,pref.get("通用",[]))
    # Candidate-level: if any requested meal is unrestricted, permit other candidates for that meal.
    from day_plan import slots
    labels=[x[0] for x in slots(req) if x[1]=="餐飲"]
    if not labels:labels=[meal_label(req["start_time"],req["end_time"])]
    groups=[pref.get(x,pref.get("通用",[])) for x in labels]
    return list(dict.fromkeys(x for values in groups for x in values)) if all(groups) else []

def keywords(req,label=None):return "、".join(STYLES[x][2] for x in wanted(req,label))

def google_styles(types,name):
    tags=[label for label,(_,codes,_) in STYLES.items() if types.intersection(codes)]
    # Specific dish names must be explicitly visible in the returned place name, not inferred from broad type.
    if any("restaurant" in t for t in types) or types.intersection({"cafe","diner","meal_takeaway","food_court"}):tags.extend(detect(name))
    return list(dict.fromkeys(tags))

def web_styles(text):return detect(text)

def fits(p,req,label=None):
    if p.get("category")!="餐飲":return True
    desired=wanted(req,label)
    return not desired or bool(set(desired).intersection(p.get("meal_styles",[])))

def target(text,rows,evidence):
    text=text.strip()
    if not text:return None,"請說明想替換哪一餐與希望的菜系。"
    if re.search(r"(?:不要|不想|不必|不用|別|不需要)\s*(?:換|改|替換)",text):return None,"你提到不要更換，請確認要改哪一餐，或保留原行程。"
    meals=[r for r in rows if evidence.get(r["place_id"],{}).get("category")=="餐飲"]
    labels=list(dict.fromkeys(LABELS[x] for x in re.findall(LABEL_PATTERN,text)))
    if len(labels)>1:return None,"請一次指定一餐，避免改到其他行程。"
    choices=[r for r in meals if not labels or meal_label(r["start"],r["end"])==labels[0]]
    if len(choices)!=1:return None,"請明確指定要更換的午餐或晚餐；目前無法唯一辨識。"
    # An affirmative cuisine preference inside the dedicated replacement field is sufficient.
    # Negative-only cuisine requests are not silently translated to random alternatives.
    clauses=re.split(r"[，,；;。！？!?]|但|而是",text)
    positive=[];negative=[];unknown_positive=False;venue_change=False
    for clause in clauses:
        clause=clause.strip()
        if not clause:continue
        explicit_venue=bool(re.search(REPLACE_VENUE,clause))
        venue_change|=explicit_venue
        neg=re.search(NEGATIVE,clause)
        affirm=re.search(AFFIRMATIVE,clause)
        if neg and (not affirm or neg.start()<=affirm.start()):
            # e.g. 不喜歡日式想吃韓式 — only text following a later affirmative verb.
            later=[m for m in re.finditer(AFFIRMATIVE,clause) if m.start()>=neg.end() and bool(clause[neg.end():m.start()].strip())]
            if later:
                first=later[0]; negative.extend(detect(clause[:first.start()]));part=clause[first.end():]
                found=detect(part);positive.extend(found);unknown_positive|=not found and not explicit_venue
            else:negative.extend(detect(clause));continue
        elif affirm:
            part=clause[affirm.end():];found=detect(part)
            positive.extend(found);unknown_positive|=not found and not explicit_venue
        elif not neg:
            positive.extend(detect(clause))
    styles=list(dict.fromkeys(positive))
    if set(styles).intersection(negative):return None,"同時想吃與不想吃相同菜系，請確認新的餐飲偏好。"
    if len(styles)>1 and not re.search(r"或|皆可|都可以|任一|或者|也可以",text):return None,"偵測到多個菜系，請選一種，或明確說兩種都可以。"
    if unknown_positive and not styles and not venue_change:return None,"指定菜系尚未辨識，請例如輸入「午餐想吃韓式料理」或「午餐換一家」。"
    if negative and not styles:return None,"目前只辨識到不想吃的菜系，請指定想吃什麼，或說要換一家。"
    if not styles and not venue_change:return None,"請輸入想吃的菜系或是否要換一家，例如「我午餐想吃韓式料理」。"
    return (choices[0],styles),None
