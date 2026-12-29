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
        f=Fake([search_response([v]),places(),final([item(rid,260)])])
        a=run_agent(f,"mock",q|{"exclude_ids":[n["id"]],"exclude_names":[raw["displayName"]["text"],raw["formattedAddress"]]},dataset="live",round_budget=14,previous=prior,previous_names=(raw["displayName"]["text"],))
        self.assertEqual(a["result"]["outcome"],"ready")
        for x in (raw["displayName"]["text"],raw["formattedAddress"],n["id"]):
            self.assertNotIn(x,str(f.requests))

    def test_full_day_different_brands_and_two_places_calls(self):
        q=params()
        meals=[raw_place(1,"吉野家甲店",lo=80,hi=160),raw_place(2,"吉野家乙店",lo=80,hi=160),raw_place(3,"獨立便當舖",lo=80,hi=180)]
        leisure=[raw_place(4,"博物館甲",lo=0,hi=0,typ="museum"),raw_place(5,"藝術館乙",lo=0,hi=20,typ="art_gallery")]
        f=Fake([places(),places("室內休閒"),final([])])
        with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(leisure)]) as h:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(h.call_count,2)
        self.assertEqual(a["web_actions"],0)
        rows=a["result"]["itinerary"]; e={x["id"]:x for x in a["google_evidence"]}
        self.assertEqual(len(rows),4,a["result"])
        food=[x for x in rows if e[x["place_id"]]["category"]=="餐飲"]
        self.assertEqual(len({brand_key(e[x["place_id"]]) for x in food}),2)
        self.assertLessEqual(sum(x["estimated_cost_per_person"] for x in food),400)
        self.assertEqual(a["result"]["outcome"],"conditional")
        for p in meals+leisure:self.assertNotIn(p["displayName"]["text"],str(f.requests))
    def test_google_failure_falls_back_to_web(self):
        q=request(adaptive_search=True,allow_nearby=False)
        v=venue();rid=identity(v["name"],v["address"])
        f=Fake([search_response([v]),places(),final([item(rid,260)])])
        with patch("google_places.httpx.post",return_value=fake_http([],403)) as h:
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(h.call_count,2)
        self.assertEqual(a["result"]["outcome"],"ready")
        self.assertEqual(a["result"]["itinerary"][0]["place_id"],rid)
        self.assertTrue(all(t["status"]=="unavailable" for t in a["trace"] if t["name"]=="google_places_search"))
    def test_overbudget_range_not_scheduled(self):
        q=request(adaptive_search=True,allow_nearby=False,budget_per_person=100)
        f=Fake([search_response([]),search_response([]),places(),final([])])
        with patch("google_places.httpx.post",return_value=fake_http([raw_place(lo=80,hi=170)])):
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        self.assertEqual(a["result"]["itinerary"],[])
        self.assertLessEqual(a["google_calls"],MAX_GOOGLE_CALLS)
        self.assertEqual(len(a["google_evidence"]),1)

if __name__=="__main__":unittest.main()
