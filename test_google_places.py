"""Offline contract tests for Places API (New); no external API calls or real keys."""
import json
import unittest
from datetime import date,datetime,timedelta
from types import SimpleNamespace
from unittest.mock import patch
from tools import TAIPEI
from test_live import request,venue,search_response,identity
from test_agent import Fake,places,final,item
from test_day_plan import params
from google_places import normalize,search_places,model_previous,acceptance_export,FIELD_MASK,ENDPOINT,MAX_GOOGLE_CALLS,is_google_id
from agent import run_agent
from day_plan import brand_key

FAKE_KEY="NOT_A_REAL_PLACES_KEY"
def raw_place(i=1,name="測試小店A",lo=80,hi=170,typ="restaurant",address=None,day=None,**extra):
    day=day or date.fromisoformat(request()["date"])
    d={"year":day.year,"month":day.month,"day":day.day}
    money=lambda v:{"currencyCode":"TWD","units":str(v),"nanos":0}
    price={}
    if lo is not None:price["startPrice"]=money(lo)
    if hi is not None:price["endPrice"]=money(hi)
    return dict(id=f"fake-google-place-{i}",displayName={"text":name},formattedAddress=address or f"臺北市文山區虛構測試路{i}號",businessStatus="OPERATIONAL",priceRange=price,priceLevel="PRICE_LEVEL_INEXPENSIVE",primaryType=typ,types=[typ],currentOpeningHours={"periods":[{"open":{"date":d,"day":(day.weekday()+1)%7,"hour":10,"minute":0},"close":{"date":d,"day":(day.weekday()+1)%7,"hour":22,"minute":0}}]})|extra

def fake_http(rows,status=200):
    return SimpleNamespace(status_code=status,json=lambda:{"places":rows})

class GooglePlacesTests(unittest.TestCase):
    def setUp(self):
        p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
    def test_structured_price_and_time_use_upper_bound(self):
        q=request(adaptive_search=True)
        r=normalize(raw_place(),q,["文山區"],"餐飲")
        self.assertEqual(r["price_min"],80)
        self.assertEqual(r["price_max"],170)
        self.assertEqual(r["schedule_windows"],[["10:00","22:00","22:00"]])
        self.assertFalse(r["regular_hours_only"])
        self.assertTrue(is_google_id(r["id"]))
        self.assertIn("Google Maps",r["price_basis"])
    def test_price_level_and_unbounded_range_are_not_money(self):
        q=request(adaptive_search=True)
        for p in [raw_place(lo=None,hi=None),raw_place(lo=120,hi=None),raw_place(priceRange={"startPrice":{"currencyCode":"USD","units":"5"},"endPrice":{"currencyCode":"USD","units":"7"}})]:
            self.assertIsNone(normalize(p,q,["文山區"],"餐飲")["price_max"])
    def test_closed_special_date_does_not_fallback(self):
        q=request(adaptive_search=True)
        p=raw_place(currentOpeningHours={"periods":[]},regularOpeningHours={"periods":[{"open":{"day":0,"hour":0,"minute":0}}]})
        self.assertEqual(normalize(p,q,["文山區"],"餐飲")["schedule_windows"],[])
    def test_regular_overnight_hours(self):
        q=request(adaptive_search=True)
        d=date.fromisoformat(q["date"]);wd=(d.weekday()+1)%7
        p=raw_place(currentOpeningHours=None,regularOpeningHours={"periods":[{"open":{"day":(wd-1)%7,"hour":20},"close":{"day":wd,"hour":2}},{"open":{"day":wd,"hour":19},"close":{"day":(wd+1)%7,"hour":3}}]})
        r=normalize(p,q,["文山區"],"餐飲")
        self.assertEqual(r["schedule_windows"],[["00:00","02:00","02:00"],["19:00","24:00","24:00"]])
        self.assertTrue(r["regular_hours_only"])
    def test_outdoor_landmark_cannot_be_rain_backup(self):
        raw=raw_place(name="自由廣場牌樓",typ="historical_landmark",types=["historical_landmark","monument","cultural_center"],lo=None,hi=None)
        q=request(adaptive_search=True)
        p=normalize(raw,q,["文山區"],"休閒")
        self.assertEqual(p["category"],"戶外休閒")
        self.assertFalse(p["indoor"]);self.assertIn("戶外公園景點",p["leisure_subtypes"])
        self.assertIsNone(normalize(raw,q|{"event":"下雨","rain_active":True},["文山區"],"休閒"))
        mall=raw_place(name="測試時尚廣場",typ="shopping_mall",types=["shopping_mall","point_of_interest"])
        self.assertEqual(normalize(mall,q|{"event":"下雨"},["文山區"],"休閒")["category"],"室內休閒")
        ambiguous=raw_place(name="測試紀念地標",typ="historical_landmark")
        self.assertIsNone(normalize(ambiguous,q|{"event":"下雨"},["文山區"],"休閒"))
    def test_address_status_and_outdoor_guard(self):
        q=request(adaptive_search=True,allow_nearby=True)
        self.assertIsNone(normalize(raw_place(address="臺北市新店區虛構路1號"),q,["新店區"],"餐飲"))
        self.assertIsNone(normalize(raw_place(businessStatus="CLOSED_TEMPORARILY"),q,["文山區"],"餐飲"))
        self.assertIsNone(normalize(raw_place(typ="park",address="新北市新店區虛構路1號"),q,["新店區"],"休閒"))
    def test_http_contract_headers_only_and_no_notes(self):
        q=request(adaptive_search=True,notes="不要把這段個人資訊送出去")
        seen=[]
        def get(url,**kw):
            seen.append((url,kw));return fake_http([raw_place()])
        r=search_places(FAKE_KEY,q,["文山區"],"餐飲",transport=get)
        self.assertEqual(r["status"],"ok")
        self.assertEqual(seen[0][0],ENDPOINT)
        self.assertEqual(seen[0][1]["headers"]["X-Goog-Api-Key"],FAKE_KEY)
        self.assertEqual(seen[0][1]["headers"]["X-Goog-FieldMask"],FIELD_MASK)
        self.assertNotIn(FAKE_KEY,seen[0][0])
        self.assertNotIn(q["notes"],str(seen[0][1]["json"]))
        self.assertNotIn(FAKE_KEY,json.dumps(r))
    def test_places_first_and_no_google_fields_in_model_input(self):
        q=request(adaptive_search=True,allow_nearby=False)
        raw=raw_place(name="完全不可外傳之谷歌店名")
        normalized=normalize(raw,q,["文山區"],"餐飲")
        f=Fake([places(),final([])])
        with patch("google_places.httpx.post",return_value=fake_http([raw])) as h:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(h.call_count,1)
        self.assertEqual(a["web_actions"],0)
        self.assertEqual(a["result"]["outcome"],"conditional")
        self.assertEqual(a["result"]["itinerary"][0]["place_id"],normalized["id"])
        self.assertEqual(a["result"]["itinerary"][0]["estimated_cost_per_person"],170)
        model=str(f.requests)
        for x in (FAKE_KEY,raw["displayName"]["text"],raw["formattedAddress"],raw["id"],normalized["id"],"Google Maps 消費區間"):
            self.assertNotIn(x,model)
        trace=str(a["trace"])
        self.assertNotIn(raw["displayName"]["text"],trace)
        self.assertNotIn(raw["formattedAddress"],trace)
        self.assertNotIn(FAKE_KEY,str(a))
        self.assertNotIn(normalized["id"],str(model_previous(a["result"])))
        exported=json.dumps(acceptance_export(a),ensure_ascii=False)
        for x in (FAKE_KEY,raw["displayName"]["text"],raw["formattedAddress"],raw["id"],normalized["id"],"Google Maps 消費區間"):
            self.assertNotIn(x,exported)
        self.assertEqual(acceptance_export(a)["result"]["stop_count"],1)
    def test_prior_google_context_is_not_sent_on_replan(self):
        q=request(adaptive_search=True,allow_nearby=False)
        raw=raw_place(name="前次Google私有資料")
        n=normalize(raw,q,["文山區"],"餐飲")
        prior={"itinerary":[item(n["id"],170)],"parking":None,"status":"planned","unknowns":[raw["displayName"]["text"]],"google_used":True}
        v=venue();rid=identity(v["name"],v["address"])
        f=Fake([places(),search_response([v]),final([item(rid,260)])])
        a=run_agent(f,"mock",q|{"exclude_ids":[n["id"]],"exclude_names":[raw["displayName"]["text"],raw["formattedAddress"]]},dataset="live",round_budget=14,previous=prior,previous_names=(raw["displayName"]["text"],))
        self.assertEqual(a["result"]["outcome"],"ready")
        for x in (raw["displayName"]["text"],raw["formattedAddress"],n["id"]):
            self.assertNotIn(x,str(f.requests))

    def test_full_day_different_brands_and_three_places_calls(self):
        q=params()
        meals=[raw_place(1,"吉野家甲店",lo=80,hi=160),raw_place(2,"吉野家乙店",lo=80,hi=160),raw_place(3,"獨立便當舖",lo=80,hi=180)]
        leisure=[raw_place(4,"博物館甲",lo=0,hi=0,typ="museum"),raw_place(5,"藝術館乙",lo=0,hi=20,typ="art_gallery")]
        f=Fake([places(),places("室內休閒"),final([])])
        with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(meals),fake_http(leisure)]) as h:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(h.call_count,3)
        self.assertEqual(a["web_actions"],0)
        rows=a["result"]["itinerary"]; e={x["id"]:x for x in a["google_evidence"]}
        self.assertEqual(len(rows),4,a["result"])
        food=[x for x in rows if e[x["place_id"]]["category"]=="餐飲"]
        self.assertEqual(len({brand_key(e[x["place_id"]]) for x in food}),2)
        self.assertLessEqual(sum(x["estimated_cost_per_person"] for x in food),400)
        self.assertEqual(a["result"]["outcome"],"conditional")
        for p in meals+leisure:self.assertNotIn(p["displayName"]["text"],str(f.requests))
    def test_outdoor_candidates_force_weather_before_early_final(self):
        q=params(notes="",allow_nearby=True,transport="大眾運輸")
        meals=[raw_place(1,"虛構午餐",lo=100,hi=200),raw_place(2,"虛構晚餐",lo=100,hi=200)]
        parks=[raw_place(3,"虛構公園甲",lo=0,hi=0,typ="park"),raw_place(4,"虛構公園乙",lo=0,hi=0,typ="park")]
        from test_agent import call,response
        weather=lambda:response(call("get_weather",{"district":q["district"],"date":q["date"],"time":"18:30"}))
        forecast={"status":"ok","rain":False,"precipitation_probability":0,"start":q["date"]+"T11:00","end":q["date"]+"T21:00","source_ids":["TEST:WEATHER"]}
        f=Fake([places(),places("戶外休閒",indoor=False),final([]),weather(),final([])])
        with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(meals),fake_http(parks)]) as h,patch("live_data.live_weather",return_value=forecast) as w:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(f.requests[3]["tool_choice"],{"type":"function","name":"get_weather"})
        self.assertEqual(w.call_count,1)
        self.assertEqual(h.call_count,3)
        self.assertEqual(len(a["result"]["itinerary"]),4,a["result"])
        self.assertEqual(a["result"]["missing_components"],[])
        self.assertEqual(a["result"]["unplanned_gaps"],[])
        self.assertLessEqual(a["agent_model_calls"],5)
        self.assertLessEqual(a["model_calls"],14)

    def test_rain_or_unknown_weather_retries_safe_indoor_candidates(self):
        q=params(notes="",allow_nearby=False,transport="大眾運輸")
        meals=[raw_place(1,"虛構午餐",lo=100,hi=200),raw_place(2,"虛構晚餐",lo=100,hi=200)]
        parks=[raw_place(3,"虛構公園甲",lo=0,hi=0,typ="park"),raw_place(4,"虛構公園乙",lo=0,hi=0,typ="park")]
        indoors=[raw_place(5,"虛構展覽甲",lo=0,hi=0,typ="museum"),raw_place(6,"虛構展覽乙",lo=0,hi=0,typ="art_gallery")]
        from test_agent import call,response
        weather=lambda:response(call("get_weather",{"district":q["district"],"date":q["date"],"time":"18:30"}))
        for forecast in ({"status":"ok","rain":True,"precipitation_probability":90,"start":q["date"]+"T11:00","end":q["date"]+"T21:00","source_ids":["TEST:WEATHER"]},{"status":"unknown","source_ids":[]}):
            with self.subTest(forecast=forecast["status"]):
                f=Fake([places(),places("戶外休閒",indoor=False),final([]),weather(),final([])])
                with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(meals),fake_http(parks),fake_http(indoors)]) as h,patch("live_data.live_weather",return_value=forecast):
                    a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
                self.assertEqual(h.call_count,4)
                self.assertEqual(len(a["result"]["itinerary"]),4,a["result"])
                self.assertEqual(a["result"]["missing_components"],[])
                e={p["id"]:p for p in a["google_evidence"]}
                self.assertTrue(all(e[r["place_id"]]["category"]!="戶外休閒" for r in a["result"]["itinerary"]))
                self.assertTrue(any(t["name"]=="google_places_search" and t["arguments"].get("stage")=="weather_slot_retry" for t in a["trace"]))
                self.assertLessEqual(a["model_calls"],14)
                self.assertLessEqual(a["google_calls"],MAX_GOOGLE_CALLS)

    def test_evening_chooses_unknown_fee_attraction_over_underground(self):
        q=request(adaptive_search=True,allow_nearby=False,district="中正區",start_time="18:00",end_time="21:00",plan_type="餐飲與休閒",people=2,budget_per_person=400)
        def r(i,name,typ="museum",lo=None,hi=None):
            return raw_place(i,name,typ=typ,lo=lo,hi=hi,address=f"臺北市中正區虛構路{i}號")
        meals=[r(1,"晚餐測試",typ="restaurant",lo=150,hi=200)]
        leisure=[r(2,"台北地下街",typ="shopping_mall",lo=0,hi=0),r(3,"獨立展館"),r(4,"電影館",typ="movie_theater",lo=450,hi=500)]
        f=Fake([places(district="中正區"),places("室內休閒",district="中正區"),final([])])
        with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(leisure)]) as h:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(h.call_count,2)
        rows=a["result"]["itinerary"]; e={x["id"]:x for x in a["google_evidence"]}
        self.assertEqual(len(rows),2,a["result"])
        self.assertEqual(e[rows[0]["place_id"]]["category"],"餐飲")
        self.assertEqual(rows[0]["estimated_cost_per_person"],200)
        self.assertNotEqual(e[rows[1]["place_id"]]["name"],"台北地下街")
        # Fresh plan may choose another attraction, including unknown admission, not use meal cap.
        first_id=rows[1]["place_id"]
        f2=Fake([places(district="中正區"),places("室內休閒",district="中正區"),final([])])
        with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(leisure)]):
            b=run_agent(f2,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY,fresh_avoid_ids=(first_id,))
        other=b["result"]["itinerary"][1]
        self.assertNotEqual(other["place_id"],first_id)
        self.assertEqual({rows[1]["estimated_cost_per_person"],other["estimated_cost_per_person"]},{None,500})
        self.assertEqual(b["result"]["outcome"],"conditional")
        for p in leisure:self.assertNotIn(p["displayName"]["text"],str(f2.requests))
    def test_long_day_unknown_second_leisure_is_scheduled_not_free(self):
        q=params(); meals=[raw_place(1,"午餐",lo=100,hi=170),raw_place(2,"晚餐",lo=100,hi=170)]
        leisure=[raw_place(3,"展館一",lo=10,hi=20,typ="museum"),raw_place(4,"展館二",lo=None,hi=None,typ="art_gallery")]
        f=Fake([places(),places("室內休閒"),final([])])
        with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(meals),fake_http(leisure)]) as h:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(h.call_count,3)
        rows=a["result"]["itinerary"]
        self.assertEqual(len(rows),4,a["result"])
        self.assertEqual(sum(x["estimated_cost_per_person"] is None for x in rows),1)
        self.assertEqual(a["result"]["outcome"],"conditional")
        self.assertEqual(a["result"]["missing_components"],[])
        self.assertTrue(any("費用待確認" in x for x in a["result"]["unknowns"]))
    def test_verified_official_fixed_fallback_replaced_by_unknown_admission(self):
        from agent import repair_live_plan,verify
        q=request(adaptive_search=True,allow_nearby=False,district="中正區",start_time="18:00",end_time="21:00",plan_type="餐飲與休閒",budget_per_person=400)
        def r(i,name,typ,lo,hi):
            return normalize(raw_place(i,name,typ=typ,lo=lo,hi=hi,address=f"臺北市中正區虛構路{i}號"),q,["中正區"],"餐飲" if typ=="restaurant" else "休閒")
        food=r(1,"晚餐","restaurant",100,200); fallback=r(2,"台北地下街","shopping_mall",0,0); alternative=r(3,"夜間藝術展","art_gallery",None,None)
        fallback.update(id="official-mall",source_ids=["official-mall"],retrieval_method="official_http")
        e={p["id"]:p for p in (food,fallback,alternative)}
        proposal=json.loads(final([item(food["id"],200,"18:00","19:00"),item(fallback["id"],0,"19:15","20:15")]).output_text)
        original=verify(proposal,q,e,None,None)
        fixed,_=repair_live_plan(original,q,e,None,None)
        self.assertEqual(fixed["itinerary"][1]["place_id"],alternative["id"])
        self.assertIsNone(fixed["itinerary"][1]["estimated_cost_per_person"])
        self.assertEqual(fixed["status"],"partial")
    def test_google_failure_falls_back_to_web(self):
        q=request(adaptive_search=True,allow_nearby=False)
        v=venue();rid=identity(v["name"],v["address"])
        f=Fake([places(),search_response([v]),final([item(rid,260)])])
        with patch("google_places.httpx.post",return_value=fake_http([],403)) as h:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(h.call_count,2)
        self.assertEqual(a["result"]["outcome"],"ready")
        self.assertEqual(a["result"]["itinerary"][0]["place_id"],rid)
        self.assertTrue(all(t["status"]=="unavailable" for t in a["trace"] if t["name"]=="google_places_search"))
    def test_overbudget_range_not_scheduled(self):
        q=request(adaptive_search=True,allow_nearby=False,budget_per_person=100)
        f=Fake([places(),search_response([]),search_response([]),final([])])
        with patch("google_places.httpx.post",return_value=fake_http([raw_place(lo=80,hi=170)])):
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(a["result"]["itinerary"],[])
        self.assertLessEqual(a["google_calls"],MAX_GOOGLE_CALLS)
        self.assertEqual(len(a["google_evidence"]),1)

if __name__=="__main__":unittest.main()
