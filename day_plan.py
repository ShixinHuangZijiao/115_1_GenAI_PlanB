"""Time-aware itinerary targets for long live trips."""
from datetime import datetime
from tools import TAIPEI, _minutes
import math
import re
import unicodedata
from functools import lru_cache
from itertools import combinations

def hh(n):
    return f"{n//60:02d}:{n%60:02d}"

def bounds(req):
    start,end=_minutes(req["start_time"]),_minutes(req["end_time"])
    now=datetime.now(TAIPEI)
    if req["date"]==now.date().isoformat():
        start=max(start, min(end, math.ceil((now.hour*60+now.minute+1)/15)*15))
    return start,end

def elapsed_window(req, at):
    """Snapshot the elapsed part of today's requested window, not on later rerenders."""
    if req["date"]!=at.date().isoformat():return None
    start,end=_minutes(req["start_time"]),_minutes(req["end_time"])
    current=at.hour*60+at.minute
    if not start<current<end:return None
    return {"requested_start":hh(start),"effective_start":hh(current),"end":hh(end)}

MEAL_WINDOWS=(("午餐",660,870,720),("晚餐",1020,1320,1110))
MEAL_WORDS={"午餐":"午餐","中餐":"午餐","午飯":"午餐","中飯":"午餐","晚餐":"晚餐","晚飯":"晚餐"}


def explicit_meals(req):
    """Meal labels explicitly requested count even on trips under six hours."""
    notes=req.get("notes", "")
    labels=set()
    for m in re.finditer("|".join(MEAL_WORDS),notes):
        before=notes[max(0,m.start()-14):m.start()]
        after=notes[m.end():m.end()+10]
        if re.search(r"(?:不想|不要|不用|不需|不必|無須|不)(?:再|另外|安排|吃|要|規劃|包含)*\s*$",before) or re.match(r"(?:就)?(?:不用|不需|不必|不安排|不規劃|取消)(?:安排|吃|規劃|即可|[，。；]|$)",after):continue
        labels.add(MEAL_WORDS[m.group()])
    from meal_style import preferences
    labels.update(k for k in preferences(req) if k in ("午餐","晚餐"))
    return labels


def leisure_before_meal(req):
    """Respect explicit leisure-then-meal sequencing, without assuming all leisure must precede it."""
    notes=req.get("notes", "")
    for m in re.finditer(r"(?:再|之後|接著|然後|最後|接下來|再來)[^，,。；;！]{0,12}(午餐|中餐|午飯|中飯|晚餐|晚飯)",notes):
        if re.search(r"休閒|散步|逛|參觀|景點|戶外|室內|遊玩|活動|展覽|公園",notes[:m.start()]):
            label=MEAL_WORDS[m.group(1)]
            if label in explicit_meals(req):return label
    return None


def indoor_required(req):
    if req.get("rain_active") or req.get("event")=="下雨":return True
    notes=req.get("notes","")
    # Conditional fallback is not an unconditional indoor requirement.
    pending_rain=False
    for clause in re.split(r"[，,。；;！]",notes):
        if re.search(r"(?:若|如果|假如|遇到|碰到).*?(?:下雨|降雨|雨天|天氣不佳|天氣不好)|(?:下雨|雨天|降雨).*?(?:則|就|才|改|時)",clause):
            pending_rain="室內" not in clause
            continue
        if pending_rain and re.match(r"\s*(?:則|就|才|改|優先)",clause):
            pending_rain=False
            continue
        pending_rain=False
        if re.search(r"不(?:想|要|需|必)(?:安排|去)?室內|室內.{0,8}戶外.{0,8}(?:都|皆|均)?可|戶外.{0,8}室內.{0,8}(?:都|皆|均)?可",clause):continue
        if "室內" in clause or re.search(r"(?:不要|不想|禁止|避免)(?:去|安排)?戶外",clause):return True
    return False


def outdoor_requested(req):
    return not indoor_required(req) and bool(re.search(r"戶外|公園",req.get("notes","")))


def requested_free_windows(req):
    """Only explicitly timed free/rest intervals count as intentional unallocated time."""
    notes=req.get("notes","")
    time_range=r"(?P<a>(?:[01]?[0-9]|2[0-3]):[0-5][0-9])\s*(?:至|到|[-–—~～])\s*(?P<b>(?:[01]?[0-9]|2[0-3]):[0-5][0-9])"
    free=r"(?:自由活動|自由時間|自行安排|休息時間|留白)"
    windows=[]
    for pattern in (free+r"[^，。；]{0,8}"+time_range,time_range+r"[^，。；]{0,8}"+free):
        for m in re.finditer(pattern,notes):
            a,b=(sum(int(v)*unit for v,unit in zip(m.group(k).split(":"),(60,1))) for k in ("a","b"))
            if a<b:windows.append((a,b))
    return sorted(set(windows))


def slots(req):
    if not req.get("adaptive_search"):return []
    start,end=bounds(req)
    duration=end-start
    explicit=explicit_meals(req)
    if duration<360 and not explicit:return []
    typ=req["plan_type"]
    out=[]
    if typ in ("餐飲","餐飲與休閒"):
        for label,a,b,anchor in MEAL_WINDOWS:
            if duration<360 and label not in explicit:continue
            lo,hi=max(start,a),min(end,b)
            if hi-lo>=45:out.append((label,"餐飲",lo,hi,min(max(anchor,lo),hi-45)))
            elif label in explicit:
                # No feasible meal slot: keep the required target as an empty/short window,
                # so an earlier generic meal cannot be considered a compliant dinner.
                lo=min(end,max(start,lo));hi=max(lo,min(end,hi))
                out.append((label,"餐飲",lo,hi,lo))
        if not out:out.append(("餐飲","餐飲",start,end,start))
    order=leisure_before_meal(req)
    if typ in ("休閒","餐飲與休閒"):
        count=(3 if duration>=480 else 2) if typ=="休閒" else (2 if duration>=360 else 1)
        for i in range(count):
            anchor=start+round((i+1)*duration/(count+1)/15)*15
            lo=max(start,anchor-120);hi=end if i==count-1 and end>=1320 else min(end,anchor+150)
            ordered=next((x for x in out if x[0]==order),None) if order and i==0 else None
            if ordered:
                lo=start
                # Leave the minimum meal stay and transfer before the requested meal deadline.
                hi=min(hi,ordered[3]-60)
                anchor=min(anchor,max(lo,ordered[4]-90),max(lo,hi-30))
            if hi-lo>=30:out.append((f"休閒第 {i+1} 站","休閒",lo,hi,anchor))
            elif ordered:out.append((f"休閒第 {i+1} 站","休閒",lo,max(lo,hi),lo))
    return sorted(out,key=lambda s:s[4])


def meal_in_required_window(req,s,e):
    if not req.get("adaptive_search") or not explicit_meals(req):return True
    targets=[x for x in slots(req) if x[1]=="餐飲"]
    return not targets or any(min(hi,_minutes(e))-max(lo,_minutes(s))>=45 for _,_,lo,hi,_ in targets)


def coverage(req,rows,evidence):
    targets=slots(req)
    if not targets:return [],[]
    rows=sorted(rows,key=lambda x:x["start"])
    # Assign each category independently in chronological order. Dinner can legitimately occur
    # before the second leisure stop if hours require; each real venue still satisfies only one slot.
    missing=[]
    for category in ("餐飲","休閒"):
        group=[t for t in targets if t[1]==category]
        states={-1:([],[])}
        for label,cat,lo,hi,_ in group:
            nxt={}
            for last,(matched,miss) in states.items():
                variants=[(last,matched,miss+[label])]
                for j in range(last+1,len(rows)):
                    r=rows[j];p=evidence.get(r["place_id"],{})
                    if (p.get("category")=="餐飲")!=(cat=="餐飲"):continue
                    overlap=min(hi,_minutes(r["end"]))-max(lo,_minutes(r["start"]))
                    if overlap>=(45 if cat=="餐飲" else 30):variants.append((j,matched+[label],miss))
                for k,m,u in variants:
                    if k not in nxt or len(m)>len(nxt[k][0]):nxt[k]=(m,u)
            states=nxt
        _,miss=max(states.values(),key=lambda v:len(v[0]))
        missing.extend(miss)
    ordered=leisure_before_meal(req)
    dinner=next((t for t in targets if t[0]==ordered),None)
    preceding=next((t for t in targets if t[1]=="休閒"),None)
    if dinner and preceding and dinner[0] not in missing and preceding[0] not in missing:
        def fits_slot(r,t):
            p=evidence.get(r["place_id"],{})
            return (p.get("category")=="餐飲")== (t[1]=="餐飲") and min(t[3],_minutes(r["end"]))-max(t[2],_minutes(r["start"]))>=(45 if t[1]=="餐飲" else 30)
        if not any(fits_slot(visit,preceding) and fits_slot(meal,dinner) and _minutes(visit["end"])<=_minutes(meal["start"]) for visit in rows for meal in rows):missing.append(preceding[0])
    missing.sort(key=lambda label:next(i for i,t in enumerate(targets) if t[0]==label))
    gaps=[]
    if req["plan_type"]!="餐飲" and rows:
        start,end=bounds(req);cursor=start
        free=requested_free_windows(req)
        def record_gap(lo,hi,threshold):
            segments=[(lo,hi)]
            for a,b in free:
                segments=[piece for x,y in segments for piece in ((x,min(y,a)),(max(x,b),y)) if piece[1]>piece[0]] if segments else []
            for x,y in segments:
                if y-x>threshold:gaps.append((hh(x),hh(y)))
        for i,row in enumerate(rows):
            a,b=_minutes(row["start"]),_minutes(row["end"])
            record_gap(cursor,a,60 if i==0 else 120)
            cursor=max(cursor,b)
        record_gap(cursor,end,60)
    return missing,gaps

def brand_key(p):
    name=unicodedata.normalize("NFKC",str(p.get("name",""))).strip().lower()
    for brand in ("吉野家","錢都","六宴食堂","摩斯漢堡","麥當勞","肯德基","星巴克","三商巧福","八方雲集","萊爾富","全家","7-eleven","すき家","sukiya","一風堂","九湯屋","麵屋武藏","藏壽司","壽司郎","爭鮮","定食8","築間","石二鍋","全聯"):
        if brand in name:return brand
    # Common branch suffix after delimiter; avoid merging unrelated shops on the same street.
    return re.split(r"[｜|（(]",name,maxsplit=1)[0].strip() or p.get("id","")

def leisure_priority(p, avoid=()):
    if p.get("category")=="餐飲":return 0
    # Do not let the hard-coded generic fallback dominate real visitable venues.
    fallback="地下街" in p.get("name","")
    return (0 if fallback else 40)+(0 if p.get("id") in avoid else 12)

def candidate_count(req, category, candidates, distinct=False):
    """Enough distinct candidates, matching meal periods and total cost."""
    targets=[s for s in slots(req) if s[1]==category]
    if not targets:return bool(candidates)
    eligible=[]
    for label,cat,lo,hi,_ in targets:
        pool=[]
        for p in candidates:
            from leisure import fits
            if not fits(p,req):continue
            from meal_style import fits as cuisine_fits
            if cat=="餐飲" and not cuisine_fits(p,req,label):continue
            if cat=="餐飲" and p.get("price_max") is None:continue
            for a0,b0,c0 in p.get("schedule_windows",[]):
                from live_data import clock
                a,b,c=clock(a0),clock(b0,True),clock(c0,True)
                if min(hi,b)-max(lo,a)>=(p.get("activity_minutes") or (45 if cat=="餐飲" else 30)) and max(lo,a)<=c:
                    pool.append(p);break
        eligible.append(pool)
    def traverse(i,used,cost,brands):
        if i==len(eligible):return True
        for p in eligible[i]:
            if p["id"] in used or (distinct and category=="餐飲" and brand_key(p) in brands):continue
            c=cost+(p["price_max"] or 0)
            cap=req["budget_per_person"] if category=="餐飲" else req.get("leisure_budget")
            if (cap is None or c<=cap) and traverse(i+1,used|{p["id"]},c,brands|{brand_key(p)}):return True
        return False
    return traverse(0,set(),0,set())

def build(req,evidence,weather,verified,previous,fresh_avoid_ids=(),_targets=None):
    """Bounded beam search over verified candidates only, no artificial venues."""
    from agent import normal_open,weather_covers,verify
    from routes import transfer_buffer
    from live_data import NEARBY_DISTRICTS
    targets=_targets or slots(req)
    if not targets:return verified,None
    start,end=bounds(req)
    free=requested_free_windows(req)
    allowed={req["district"]}|(set(NEARBY_DISTRICTS.get(req["district"],())) if req.get("allow_nearby") else set())
    prior={x["place_id"]:x for x in (previous or {}).get("itinerary",[])}
    prior_order=list(prior)
    prior_pairs=set(zip(prior_order,prior_order[1:]))
    from meal_style import meal_label
    def role_retained(row):
        old_row=prior.get(row["place_id"])
        return bool(old_row and evidence[row["place_id"]].get("category")=="餐飲"
                    and meal_label(row["start"],row["end"])==meal_label(old_row["start"],old_row["end"]))
    def known_pair(a,b):
        duration=req.get("_route_buffers",{}).get((a,b))
        return duration is not None and duration<1441
    old={x["place_id"]:x for x in verified.get("itinerary",[])}
    states=[([],0,0,0)]
    slot_options=[]
    for slot_index,(label,cat,lo,hi,anchor) in enumerate(targets):
        options=[]
        for p in evidence.values():
            pc=p.get("category");price=p.get("price_max")
            if not pc or (pc=="餐飲")!=(cat=="餐飲") or p["id"] in req["exclude_ids"] or p.get("district") not in allowed:continue
            from leisure import fits
            if not fits(p,req):continue
            from meal_style import fits as cuisine_fits
            if cat=="餐飲" and not cuisine_fits(p,req,label):continue
            if cat=="餐飲" and (price is None or price>req["budget_per_person"]):continue
            if pc=="戶外休閒" and (indoor_required(req) or p.get("district")!=req["district"]):continue
            lens=(p["activity_minutes"],) if p.get("activity_minutes") else ((90,75,60,45) if cat=="餐飲" else (150,120,90,60,45,30))
            starts=[_minutes(p["activity_exact_start"])] if p.get("activity_exact_start") else range(lo,hi-29,15)
            for a in starts:
                if a<lo:continue
                for length in lens:
                    b=a+length
                    if b>hi or any(a<y and x<b for x,y in free) or not normal_open(p,req["date"],hh(a),hh(b)):continue
                    if pc=="戶外休閒" and not weather_covers(weather,req["date"],hh(a),hh(b)):continue
                    row={"place_id":p["id"],"start":hh(a),"end":hh(b),"estimated_cost_per_person":price,"source_ids":p["source_ids"]}
                    q=(15 if p.get("district")==req["district"] else 0)+(12 if cat=="餐飲" and price is not None else 0)+(70 if p["id"] in prior else 0)+(3 if p["id"] in old and cat=="餐飲" else 0)+leisure_priority(p,fresh_avoid_ids)+(80 if pc=="戶外休閒" and outdoor_requested(req) else 0)-abs(a-anchor)/30+min(length,120)/12
                    if p["id"] in prior:
                        original=prior[p["id"]]
                        q+=35*role_retained(row)+20*(row["start"]==original["start"] and row["end"]==original["end"])
                        q-=min(30,abs(a-_minutes(original["start"]))/15)
                    options.append((row,a,b,q,price or 0))
        slot_options.append(options)
    # A suffix feasibility bound reserves time, meal budget and distinct meal venues for later meals.
    # We use the earliest valid completion per venue; taking a longer earlier meal cannot improve feasibility.
    meal_indices=[i for i,t in enumerate(targets) if t[1]=="餐飲"]
    route_sensitive=bool(req.get("_route_buffers"))
    def prev_key(p):return p.get("id") if route_sensitive else p.get("district","")
    @lru_cache(maxsize=20000)
    def future_meals(index,last,prev_id,meal,used):
        remaining=[i for i in meal_indices if i>=index]
        if not remaining:return 0
        idx=remaining[0];best=0; earliest={}
        for row,a,b,q,price in slot_options[idx]:
            pid=row["place_id"];d=evidence[pid].get("district")
            buffer=transfer_buffer(req,evidence.get(prev_id) if route_sensitive else {"district":prev_id} if prev_id else None,evidence[pid])
            if pid in used or a<last+buffer or meal+price>req["budget_per_person"]:continue
            if pid not in earliest or b<earliest[pid][0]:earliest[pid]=(b,d,price)
        for pid,(b,d,price) in earliest.items():
            best=max(best,1+future_meals(idx+1,b,prev_key(evidence[pid]),meal+price,tuple(sorted((*used,pid)))))
            if best==len(remaining):return best
        return max(best,future_meals(idx+1,last,prev_id,meal,used))
    for slot_index,(label,cat,lo,hi,anchor) in enumerate(targets):
        options=slot_options[slot_index]
        nxt=[]
        for chosen,meal,score,gap in states:
            nxt.append((chosen,meal,score,gap))
            used={r["place_id"] for r in chosen}
            last=_minutes(chosen[-1]["end"]) if chosen else start
            for row,a,b,q,price in options:
                pid=row["place_id"]
                buffer=transfer_buffer(req,evidence[chosen[-1]["place_id"]] if chosen else None,evidence[pid])
                if pid in used or a<last+buffer or meal+(price if cat=="餐飲" else 0)>req["budget_per_person"]:continue
                from leisure import total_fits
                leisure_spent=sum(r["estimated_cost_per_person"] or 0 for r in chosen if evidence[r["place_id"]].get("category")!="餐飲")
                if not total_fits(evidence[pid],req,leisure_spent):continue
                repeat=80 if cat=="餐飲" and any(evidence[r["place_id"]].get("category")=="餐飲" and brand_key(evidence[r["place_id"]])==brand_key(evidence[pid]) for r in chosen) else 0
                pair=(chosen[-1]["place_id"],pid) if chosen else None
                continuity=(45 if pair and known_pair(*pair) else 0)+(25 if pair in prior_pairs else 0)
                nxt.append((chosen+[row],meal+(price if cat=="餐飲" else 0),score+q-repeat+continuity,max(gap,a-last)))
        def beam_rank(v):
            chosen,meal,score,gap=v
            meals=tuple(sorted(r["place_id"] for r in chosen if evidence[r["place_id"]].get("category")=="餐飲"))
            last=_minutes(chosen[-1]["end"]) if chosen else start
            district=evidence[chosen[-1]["place_id"]].get("district") if chosen else ""
            potential=len(meals)+future_meals(slot_index+1,last,prev_key(evidence[chosen[-1]["place_id"]]) if chosen else "",meal,meals)
            return (-potential,-len(meals),-len(chosen),max(0,gap-90),max(0,end-last-60) if chosen and slot_index==len(targets)-1 and req["plan_type"]!="餐飲" else 0,-score,meal)
        # Keep diverse end times, budgets and meal venue sets; many equivalent shopping variants
        # must not crowd out the earlier end times that allow dinner.
        ordered=sorted(nxt,key=beam_rank)
        families=set();diverse=[];duplicates=[]
        for v in ordered:
            chosen,meal,_,_=v;last=_minutes(chosen[-1]["end"]) if chosen else start
            ids=tuple(sorted(r["place_id"] for r in chosen if evidence[r["place_id"]].get("category")=="餐飲"))
            district=evidence[chosen[-1]["place_id"]].get("district") if chosen else ""
            leisure_spent=sum(r["estimated_cost_per_person"] or 0 for r in chosen if evidence[r["place_id"]].get("category")!="餐飲")
            family=(last,district,meal,leisure_spent,ids,len(chosen),chosen[-1]["place_id"] if chosen and req.get("_route_buffers") else "")
            if family in families:duplicates.append(v)
            else:families.add(family);diverse.append(v)
        diverse_keep=min(len(diverse),max(120,160-min(len(duplicates),40)))
        states=sorted(diverse[:diverse_keep]+duplicates[:160-diverse_keep],key=beam_rank)
        if not states:break
    def rank(v):
        miss,gaps=coverage(req,v["itinerary"],evidence)
        ids=[r["place_id"] for r in v["itinerary"]]; pairs=list(zip(ids,ids[1:]))
        return (-sum(x in {t[0] for t in targets if t[1]=="餐飲"} for x in miss),-len(miss),-len(gaps),-sum(_minutes(b)-_minutes(a) for a,b in gaps),bool(v.get("parking")),sum(r["place_id"] in prior for r in v["itinerary"]),sum(role_retained(r) for r in v["itinerary"]),sum(known_pair(a,b) for a,b in pairs),sum(pair in prior_pairs for pair in pairs),sum(r["place_id"] in prior and (r["start"],r["end"])==(prior[r["place_id"]]["start"],prior[r["place_id"]]["end"]) for r in v["itinerary"]),sum(evidence[r["place_id"]].get("district")==req["district"] for r in v["itinerary"]),sum(evidence[r["place_id"]].get("category")=="戶外休閒" for r in v["itinerary"]) if outdoor_requested(req) else 0,sum(leisure_priority(evidence[r["place_id"]],fresh_avoid_ids) for r in v["itinerary"]),sum(r["estimated_cost_per_person"] is not None for r in v["itinerary"]),len({brand_key(evidence[r["place_id"]]) for r in v["itinerary"] if evidence[r["place_id"]].get("category")=="餐飲"}),len(v["itinerary"]))
    best=verified
    for rows,_,_,_ in states[:160]:
        park=verified.get("parking")
        if req["transport"]=="汽車" and rows:
            districts={evidence[r["place_id"]].get("district") for r in rows}
            matches=[p for p in evidence.values() if "estimated_total_fee" in p and p["estimated_total_fee"]<=req["parking_budget"] and len(districts)==1 and p.get("district") in districts]
            if matches:
                p=min(matches,key=lambda p:p["estimated_total_fee"]);park={"parking_id":p["id"],"estimated_total_fee":p["estimated_total_fee"],"source_ids":p["source_ids"]}
            else:park=None
        proposal={"status":"planned","itinerary":rows,"parking":park,"changes":[],"unknowns":[],"source_ids":[],"stop_reason":"day schedule"}
        checked=verify(proposal,req,evidence,weather,previous)
        if rank(checked)>rank(best):best=checked
    if _targets is None and coverage(req,best["itinerary"],evidence)[0]:
        # Try alternative chronological interleavings when venue hours rule out the preferred anchor order.
        meal_slots=[t for t in targets if t[1]=="餐飲"];leisure_slots=[t for t in targets if t[1]!="餐飲"]
        if meal_slots and leisure_slots:
            for positions in combinations(range(len(targets)),len(meal_slots)):
                mi=iter(meal_slots);li=iter(leisure_slots)
                order=[next(mi) if i in positions else next(li) for i in range(len(targets))]
                if order==targets:continue
                # Reject impossible strict chronology using minimum stays and base transfer buffers.
                cursor=start
                for _,category,lo,hi,_ in order:
                    cursor=max(cursor,lo)+(45 if category=="餐飲" else 30)
                    if cursor>hi:break
                    cursor+=15
                else:
                    trial,_=build(req,evidence,weather,best,previous,fresh_avoid_ids,_targets=order)
                    if rank(trial)>rank(best):best=trial
                    if not coverage(req,best["itinerary"],evidence)[0]:break
    if best is verified:return best,None
    return best,{"name":"verified_day_schedule_repair","arguments":{"required_slots":[s[0] for s in targets]},"status":"ok","results":{"status":"ok","itinerary":best["itinerary"],"note":"按時段、預算及已核對地點重建全天行程"}}
