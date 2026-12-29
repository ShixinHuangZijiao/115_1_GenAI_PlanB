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

def slots(req):
    if not req.get("adaptive_search"):return []
    start,end=bounds(req)
    duration=end-start
    notes=req.get("notes","")
    explicit=("午餐" in notes or "中餐" in notes) and "晚餐" in notes
    if duration<360 and not explicit:return []
    typ=req["plan_type"]
    out=[]
    if typ in ("餐飲","餐飲與休閒"):
        for label,a,b,anchor in (("午餐",660,870,720),("晚餐",1020,1320,1110)):
            lo,hi=max(start,a),min(end,b)
            if hi-lo>=45:out.append((label,"餐飲",lo,hi,min(max(anchor,lo),hi-45)))
        if not out:out.append(("餐飲","餐飲",start,end,start))
    if typ in ("休閒","餐飲與休閒"):
        count=(3 if duration>=480 else 2) if typ=="休閒" else (2 if duration>=360 else 1)
        for i in range(count):
            anchor=start+round((i+1)*duration/(count+1)/15)*15
            lo=max(start,anchor-120);hi=end if i==count-1 and end>=1320 else min(end,anchor+150)
            if hi-lo>=30:out.append((f"休閒第 {i+1} 站","休閒",lo,hi,anchor))
    return sorted(out,key=lambda s:s[4])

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
    missing.sort(key=lambda label:next(i for i,t in enumerate(targets) if t[0]==label))
    gaps=[]
    if req["plan_type"]!="餐飲" and rows:
        start,end=bounds(req);cursor=start
        for i,row in enumerate(rows):
            a,b=_minutes(row["start"]),_minutes(row["end"])
            if a-cursor>(60 if i==0 else 120):gaps.append((hh(cursor),hh(a)))
            cursor=max(cursor,b)
        if end-cursor>60:gaps.append((hh(cursor),hh(end)))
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
    from live_data import NEARBY_DISTRICTS
    targets=_targets or slots(req)
    if not targets:return verified,None
    start,end=bounds(req)
    allowed={req["district"]}|(set(NEARBY_DISTRICTS.get(req["district"],())) if req.get("allow_nearby") else set())
    prior={x["place_id"]:x for x in (previous or {}).get("itinerary",[])}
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
            if pc=="戶外休閒" and (req.get("rain_active") or req["event"]=="下雨" or "室內" in req.get("notes","") or p.get("district")!=req["district"]):continue
            lens=(p["activity_minutes"],) if p.get("activity_minutes") else ((90,75,60,45) if cat=="餐飲" else (150,120,90,60,45,30))
            starts=[_minutes(p["activity_exact_start"])] if p.get("activity_exact_start") else range(lo,hi-29,15)
            for a in starts:
                if a<lo:continue
                for length in lens:
                    b=a+length
                    if b>hi or not normal_open(p,req["date"],hh(a),hh(b)):continue
                    if pc=="戶外休閒" and not weather_covers(weather,req["date"],hh(a),hh(b)):continue
                    row={"place_id":p["id"],"start":hh(a),"end":hh(b),"estimated_cost_per_person":price,"source_ids":p["source_ids"]}
                    q=(15 if p.get("district")==req["district"] else 0)+(12 if cat=="餐飲" and price is not None else 0)+(70 if p["id"] in prior else 0)+(3 if p["id"] in old and cat=="餐飲" else 0)+leisure_priority(p,fresh_avoid_ids)-abs(a-anchor)/30+min(length,120)/12
                    options.append((row,a,b,q,price or 0))
        slot_options.append(options)
    # A suffix feasibility bound reserves time, meal budget and distinct meal venues for later meals.
    # We use the earliest valid completion per venue; taking a longer earlier meal cannot improve feasibility.
    meal_indices=[i for i,t in enumerate(targets) if t[1]=="餐飲"]
    @lru_cache(maxsize=20000)
    def future_meals(index,last,district,meal,used):
        remaining=[i for i in meal_indices if i>=index]
        if not remaining:return 0
        idx=remaining[0];best=0; earliest={}
        for row,a,b,q,price in slot_options[idx]:
            pid=row["place_id"];d=evidence[pid].get("district")
            buffer=0 if not district else (30 if district!=d else 15)
            if pid in used or a<last+buffer or meal+price>req["budget_per_person"]:continue
            if pid not in earliest or b<earliest[pid][0]:earliest[pid]=(b,d,price)
        for pid,(b,d,price) in earliest.items():
            best=max(best,1+future_meals(idx+1,b,d,meal+price,tuple(sorted((*used,pid)))))
            if best==len(remaining):return best
        return max(best,future_meals(idx+1,last,district,meal,used))
    for slot_index,(label,cat,lo,hi,anchor) in enumerate(targets):
        options=slot_options[slot_index]
        nxt=[]
        for chosen,meal,score,gap in states:
            nxt.append((chosen,meal,score,gap))
            used={r["place_id"] for r in chosen}
            last=_minutes(chosen[-1]["end"]) if chosen else start
            for row,a,b,q,price in options:
                pid=row["place_id"]
                buffer=0 if not chosen else (30 if evidence[chosen[-1]["place_id"]].get("district")!=evidence[pid].get("district") else 15)
                if pid in used or a<last+buffer or meal+(price if cat=="餐飲" else 0)>req["budget_per_person"]:continue
                from leisure import total_fits
                leisure_spent=sum(r["estimated_cost_per_person"] or 0 for r in chosen if evidence[r["place_id"]].get("category")!="餐飲")
                if not total_fits(evidence[pid],req,leisure_spent):continue
                repeat=80 if cat=="餐飲" and any(evidence[r["place_id"]].get("category")=="餐飲" and brand_key(evidence[r["place_id"]])==brand_key(evidence[pid]) for r in chosen) else 0
                nxt.append((chosen+[row],meal+(price if cat=="餐飲" else 0),score+q-repeat,max(gap,a-last)))
        def beam_rank(v):
            chosen,meal,score,gap=v
            meals=tuple(sorted(r["place_id"] for r in chosen if evidence[r["place_id"]].get("category")=="餐飲"))
            last=_minutes(chosen[-1]["end"]) if chosen else start
            district=evidence[chosen[-1]["place_id"]].get("district") if chosen else ""
            potential=len(meals)+future_meals(slot_index+1,last,district,meal,meals)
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
            family=(last,district,meal,leisure_spent,ids,len(chosen))
            if family in families:duplicates.append(v)
            else:families.add(family);diverse.append(v)
        diverse_keep=min(len(diverse),max(120,160-min(len(duplicates),40)))
        states=sorted(diverse[:diverse_keep]+duplicates[:160-diverse_keep],key=beam_rank)
        if not states:break
    def rank(v):
        miss,gaps=coverage(req,v["itinerary"],evidence)
        return (-sum(x in {t[0] for t in targets if t[1]=="餐飲"} for x in miss),-len(miss),-len(gaps),-sum(_minutes(b)-_minutes(a) for a,b in gaps),bool(v.get("parking")),sum(r["place_id"] in prior for r in v["itinerary"]),sum(evidence[r["place_id"]].get("district")==req["district"] for r in v["itinerary"]),sum(leisure_priority(evidence[r["place_id"]],fresh_avoid_ids) for r in v["itinerary"]),sum(r["estimated_cost_per_person"] is not None for r in v["itinerary"]),len({brand_key(evidence[r["place_id"]]) for r in v["itinerary"] if evidence[r["place_id"]].get("category")=="餐飲"}),len(v["itinerary"]))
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
