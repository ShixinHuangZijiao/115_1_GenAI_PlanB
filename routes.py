"""Optional bounded Routes API verification; no raw route data goes to the LLM."""
import math
import re
from datetime import datetime
import httpx
from tools import TAIPEI, _minutes

ENDPOINT = "https://routes.googleapis.com/directions/v2:computeRoutes"
MODES = {"步行":"WALK", "汽車":"DRIVE", "大眾運輸":"TRANSIT"}
MAX_ROUTE_CALLS = 8

def point(p):
    pid = p.get("google_place_id")
    if isinstance(pid,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,250}",pid):
        return {"placeId":pid}
    address=p.get("address")
    if isinstance(address,str) and address.strip() and len(address)<=240:
        return {"address":address}
    return None

def fetch_route(key,req,origin,dest,depart,post=None):
    a,b=point(origin),point(dest)
    mode=MODES.get(req.get("transport"))
    if not a or not b or not mode:return {"status":"unknown","calls":0}
    payload={"origin":a,"destination":b,"travelMode":mode,"languageCode":"zh-TW","regionCode":"TW","units":"METRIC"}
    if mode=="TRANSIT":
        payload["departureTime"]=datetime.fromisoformat(req["date"]+"T"+depart).replace(tzinfo=TAIPEI).isoformat()
    try:
        r=(post or httpx.post)(ENDPOINT,headers={"X-Goog-Api-Key":key,"X-Goog-FieldMask":"routes.duration,routes.distanceMeters"},json=payload,timeout=8,follow_redirects=False)
        if r.status_code!=200:return {"status":"unknown","calls":1,"http_status":r.status_code}
        routes=r.json().get("routes",[])
        if not routes:return {"status":"no_route","calls":1}
        route=routes[0]; d=route.get("duration"); meters=route.get("distanceMeters")
        if not isinstance(d,str) or not re.fullmatch(r"\d+(?:\.\d+)?s",d) or type(meters) is not int or meters<0:return {"status":"unknown","calls":1}
        sec=float(d[:-1])
        if not math.isfinite(sec) or sec<0 or sec>86400:return {"status":"unknown","calls":1}
        return {"status":"ok","calls":1,"minutes":math.ceil(sec/60),"distance_meters":meters}
    except (httpx.HTTPError,ValueError,TypeError,KeyError,IndexError):
        return {"status":"unknown","calls":1}

def transfer_buffer(req,a,b):
    if not a:return 0
    default=30 if req.get("adaptive_search") and a.get("district")!=b.get("district") else 15
    known=req.get("_route_buffers",{}).get((a.get("id"),b.get("id")))
    return max(default,known) if known is not None else default

def audit_routes(key,req,plan,evidence,rebuild,*,targeted=False,fetch=fetch_route,alternatives=()):
    """Verify final legs; learn duration constraints and try rebuilding within a hard call cap.
    Unknown legs never count as verified. No direct API calls inside beam search.
    """
    constraints={}; cache={}; calls=0; unavailable=False
    q={**req,"_route_buffers":constraints}
    working=plan
    def inspect(rows):
        nonlocal calls,unavailable
        legs=[]
        for a,b in zip(rows,rows[1:]):
            aid,bid=a["place_id"],b["place_id"]; depart=a["end"]
            pair=(aid,bid)
            ck=(*pair,depart if req["transport"]=="大眾運輸" else None)
            if ck not in cache:
                if calls>=MAX_ROUTE_CALLS or unavailable:result={"status":"unknown","calls":0}
                else:
                    result=fetch(key,req,evidence.get(aid,{}),evidence.get(bid,{}),depart);calls+=result.get("calls",0)
                    if result.get("http_status") in (401,403,429):unavailable=True
                cache[ck]=result
            row=cache[ck]
            gap=_minutes(b["start"])-_minutes(depart)
            leg={"from_id":aid,"to_id":bid,"departure":depart,"gap":gap,"status":row["status"]}
            if row["status"]=="ok":
                buffer=max(transfer_buffer({**q,"_route_buffers":{}},evidence[aid],evidence[bid]),row["minutes"]+5)
                leg.update(minutes=row["minutes"],distance_meters=row["distance_meters"],required_minutes=buffer,status="ok" if gap>=buffer else "too_short")
                constraints[pair]=max(constraints.get(pair,0),buffer)
            elif row["status"]=="no_route":constraints[pair]=1441
            legs.append(leg)
        return legs
    # On targeted replacement, try other already validated candidates if a route fails.
    # All attempts share the same per-task request counter/cache, with unchanged legs reused.
    if targeted:
        attempts=0
        options=iter(alternatives)
        while True:
            attempts+=1
            legs=inspect(working.get("itinerary",[]))
            if all(l["status"]=="ok" for l in legs):
                return {**working,"targeted_replan_ok":True,"targeted_route_attempts":attempts},legs,calls,True
            if unavailable or calls>=MAX_ROUTE_CALLS:break
            next_plan=next(options,None)
            if next_plan is None:break
            working=next_plan
        reason=f"已核對 {attempts} 家替代候選，未能找到前後路線與原時段皆成立的餐廳"
        if unavailable:reason+="；路線服務不可用或額度不足"
        elif calls>=MAX_ROUTE_CALLS:reason+="；本次路線查詢已達上限"
        working={**working,"targeted_replan_ok":False,"targeted_route_attempts":attempts,
                 "targeted_failure_reason":reason,"status":"partial" if working.get("itinerary") else "insufficient",
                 "unknowns":list(working.get("unknowns",[]))+["替代餐廳路線未全部核對或不足，保留原行程。"]}
        return working,legs,calls,False
    # First use the proposed route; on known incompatibility re-run the scheduler with learned constraints.
    for _ in range(3):
        legs=inspect(working.get("itinerary",[]))
        bad=any(x["status"] in ("too_short","no_route") for x in legs)
        if not bad or targeted:break
        new=rebuild(q,working)
        if new.get("itinerary")==working.get("itinerary"):break
        working=new
    legs=inspect(working.get("itinerary",[]))
    found_bad=any(x["status"] in ("too_short","no_route") for x in legs)
    if found_bad and not targeted:
        # Never show a known impossible transition as an accepted itinerary. Keep only a
        # verified prefix; all remaining candidate stops are explicitly omitted.
        first=next(i for i,x in enumerate(legs) if x["status"] in ("too_short","no_route"))
        working={**working,"itinerary":working["itinerary"][:first+1],"status":"partial"}
        legs=legs[:first]
        working["unknowns"]=list(working.get("unknowns",[]))+["部分地點因真實路線耗時超出時段而移除，請調整交通方式或時段。"]
    all_ok=bool(legs) and all(l["status"]=="ok" for l in legs) and not found_bad
    if not all_ok:
        working={**working,"status":"partial" if working.get("itinerary") else "insufficient","unknowns":list(working.get("unknowns",[]))+["路線耗時未全部核對或不足；此方案不可視為已完成。"]}
    return working,legs,calls,all_ok
