import unittest
from test_live import request,venue,search_response,identity
from test_agent import Fake,places,final,item
from agent import run_agent
from unittest.mock import patch
from day_plan import slots

def params(**kw):
    return request(adaptive_search=True,allow_nearby=False,start_time="11:00",end_time="21:00",plan_type="餐飲與休閒",notes="先吃中餐在休閒景點最後再吃晚餐")|kw

def data(price=169):
    a=venue(name="午餐測試",address="臺北市文山區測試路1號",price=price,price_evidence=f"全日主餐{price}元")
    b=venue(name="晚餐測試",address="臺北市文山區測試路2號",price=price,price_evidence=f"全日主餐{price}元")
    c=venue(name="景點一",address="臺北市文山區測試路3號",category="室內休閒",price=0,price_evidence="免門票")
    d=venue(name="景點二",address="臺北市文山區測試路4號",category="室內休閒",price=0,price_evidence="免門票")
    return [a,b],[c,d]

class DayTests(unittest.TestCase):
    def setUp(self):
        p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
    def test_long_day_repairs_user_two_stop_bug(self):
        meals,leisure=data()
        mid=identity(meals[0]["name"],meals[0]["address"])
        lid=identity(leisure[0]["name"],leisure[0]["address"])
        f=Fake([search_response(meals),search_response(leisure),places(),places("室內休閒"),final([item(lid,0,"12:30","15:00"),item(mid,169,"15:15","16:15")])])
        a=run_agent(f,"mock",params(),dataset="live",round_budget=14)["result"]
        self.assertEqual(a["outcome"],"ready",a)
        self.assertEqual(len(a["itinerary"]),4,a)
        self.assertEqual(a["missing_components"],[])
        self.assertEqual(a["unplanned_gaps"],[])
        self.assertEqual(sum(r["estimated_cost_per_person"] for r in a["itinerary"]),338)
        self.assertLessEqual(a["itinerary"][0]["start"],"13:00")
        self.assertGreaterEqual(a["itinerary"][-1]["start"],"17:00")
        self.assertGreaterEqual(a["itinerary"][-1]["end"],"20:00")
    def test_long_day_does_not_claim_complete_when_only_two_candidates(self):
        meals,leisure=data(260)
        f=Fake([search_response(meals[:1]),search_response(leisure[:1]),search_response(meals[:1]),search_response(leisure[:1]),places(),places("室內休閒"),final([])])
        a=run_agent(f,"mock",params(),dataset="live",round_budget=14)["result"]
        self.assertEqual(a["outcome"],"partial",a)
        self.assertTrue("午餐" in a["missing_components"] or "晚餐" in a["missing_components"])
        self.assertLessEqual(len(a["itinerary"]),2)
    def test_day_meals_total_budget_triggers_targeted_retry(self):
        meals,leisure=data(260)
        affordable,_=data(169)
        for i,p in enumerate(affordable):
            p["name"]+="平價";p["address"]=f"臺北市文山區測試路{i+5}號"
        f=Fake([search_response(meals),search_response(leisure),search_response(affordable),places(),places("室內休閒"),final([])])
        a=run_agent(f,"mock",params(),dataset="live",round_budget=14)
        self.assertTrue(any(t["arguments"].get("stage")=="targeted_retry" for t in a["trace"]))
        self.assertEqual(a["result"]["outcome"],"ready",a["result"])
        self.assertEqual(sum(r["estimated_cost_per_person"] for r in a["result"]["itinerary"]),338)
    def test_short_evening_has_no_extra_slots(self):
        self.assertEqual(slots(request(adaptive_search=True)),[])
    def test_long_leisure_only_does_not_require_food(self):
        r=params(plan_type="休閒",notes="")
        self.assertEqual(len(slots(r)),3)
        self.assertTrue(all(s[1]=="休閒" for s in slots(r)))

    def test_tail_two_hours_is_not_complete(self):
        from day_plan import coverage
        meals,leisure=data()
        from test_live import SOURCES
        from live_data import parse_results
        q=params()
        rows,_=parse_results({"places":meals+leisure},SOURCES,q,"stamp")
        ev={p["id"]:p for p in rows}
        schedule=[item(rows[0]["id"],169,"11:00","12:00"),item(rows[2]["id"],0,"12:15","14:45"),item(rows[3]["id"],0,"15:45","17:15"),item(rows[1]["id"],169,"17:45","19:00")]
        self.assertEqual(coverage(q,schedule,ev)[1],[("19:00","21:00")])
        from agent import verify
        import json
        self.assertEqual(verify(json.loads(final(schedule).output_text),q,ev,None,None)["status"],"partial")

    def test_elapsed_window_snapshot(self):
        from day_plan import elapsed_window
        from datetime import datetime
        from tools import TAIPEI
        now=datetime(2026,12,29,19,25,tzinfo=TAIPEI)
        q=params(date="2026-12-29",start_time="13:30")
        self.assertEqual(elapsed_window(q,now),{"requested_start":"13:30","effective_start":"19:25","end":"21:00"})
        self.assertIsNone(elapsed_window(q|{"date":"2026-12-30"},now))
