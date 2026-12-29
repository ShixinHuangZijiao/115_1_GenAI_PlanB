"""Regression: retail browsing must not be confused with optional purchase prices."""
import unittest
from unittest.mock import patch
from test_live import request,venue,SOURCES,search_response
from test_day_plan import params
from test_google_places import raw_place,fake_http,FAKE_KEY
from test_agent import Fake,places,final
from google_places import normalize,acceptance_export
from live_data import candidate_fits,parse_results
from leisure import fits,fee_status,total_fits
from agent import run_agent
from planb_ui import move_gap,stop_head

class BrowseTests(unittest.TestCase):
 def setUp(self):
    p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
 def test_actual_request_shape_full_day_with_two_shopping_venues(self):
    q=params(district="中正區",notes="",people=2,transport="步行",budget_per_person=1050,leisure_types=["商圈百貨與書店"],leisure_spending="不限",leisure_budget=250)
    def r(i,name,typ,lo=None,hi=None):return raw_place(i,name,typ=typ,lo=lo,hi=hi,address=f"臺北市中正區虛構路{i}號")
    meals=[r(1,"測試午餐","restaurant",200,350),r(2,"測試晚餐","restaurant",250,450)]
    leisure=[r(3,"測試商場","shopping_mall",None,None),r(4,"測試書店","book_store",500,1000),r(5,"測試電影館","movie_theater",None,None)]
    f=Fake([places(district="中正區"),places("室內休閒",district="中正區"),final([])])
    with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(meals),fake_http(leisure)]) as http:
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(http.call_count,3)
    rows=a["result"]["itinerary"]; ev={x["id"]:x for x in a["google_evidence"]}
    self.assertEqual(len(rows),4,a["result"]);self.assertFalse(a["result"]["missing_components"],a["result"])
    browses=[x for x in rows if ev[x["place_id"]].get("browse_assumption")]
    self.assertEqual(len(browses),2);self.assertTrue(all(x["estimated_cost_per_person"]==0 for x in browses))
    self.assertEqual(a["result"]["outcome"],"conditional")
    self.assertTrue(any("未證實" in x for x in a["result"]["unknowns"]))
    self.assertEqual(a["web_actions"],0)
    self.assertNotIn("測試書店",str(f.requests)); self.assertNotIn("測試書店",str(acceptance_export(a)))
 def test_browsing_not_actual_free_or_paid_admission(self):
    q=request(adaptive_search=True,leisure_budget=250)
    p=normalize(raw_place(typ="book_store",name="測試書店",lo=400,hi=600),q,["文山區"],"休閒")
    self.assertEqual(p["retail_price_max"],600);self.assertEqual(p["price_max"],0)
    self.assertEqual(fee_status(p),"browse_estimate");self.assertTrue(total_fits(p,q,200))
    self.assertTrue(fits(p,q|{"leisure_spending":"免費限定"}));self.assertFalse(fits(p,q|{"leisure_spending":"付費活動"}))
 def test_ticketed_unknown_remains_unknown_and_known_fee_preserved(self):
    q=request(adaptive_search=True,leisure_budget=250)
    p=normalize(raw_place(typ="movie_theater",name="測試影城",lo=None,hi=None),q,["文山區"],"休閒")
    self.assertIsNone(p["price_max"]);self.assertFalse(fits(p,q))
    v=venue(name="測試購物中心",category="室內休閒",price=350,price_evidence="入場費每人350元",type_source_url="https://example.org/venue",type_evidence="購物中心，入場需購票")
    rows,_=parse_results({"places":[v]},SOURCES,q,"stamp")
    self.assertEqual(rows[0]["price_max"],350);self.assertFalse(fits(rows[0],q));self.assertTrue(fits(rows[0],q|{"leisure_budget":500,"leisure_spending":"付費活動"}))
 def test_independent_type_and_no_admission_data_vs_verified_free(self):
    q=request(adaptive_search=True,leisure_budget=250,leisure_types=["商圈百貨與書店"])
    v=venue(name="測試購物中心",category="室內休閒",price=None,price_evidence="",price_source_url=None,type_source_url="https://example.org/venue",type_evidence="購物中心")
    rows,_=parse_results({"places":[v]},SOURCES,q,"stamp"); p=rows[0]
    self.assertTrue(p["browse_assumption"]);self.assertTrue(fits(p,q));self.assertTrue(fits(p,q|{"leisure_spending":"免費限定"}))
    rows,_=parse_results({"places":[v|{"price":0,"price_evidence":"免門票，免費入場","price_source_url":"https://example.org/menu"}]},SOURCES,q,"stamp")
    self.assertEqual(fee_status(rows[0]),"free");self.assertTrue(fits(rows[0],q|{"leisure_spending":"免費限定"}))
 def test_failed_google_does_not_invent_retail_or_price(self):
    q=request(adaptive_search=True,plan_type="休閒",leisure_types=["商圈百貨與書店"],leisure_budget=250,allow_nearby=False)
    f=Fake([places("室內休閒"),search_response([],sources={}),search_response([],sources={}),final([])])
    with patch("google_places.httpx.post",return_value=fake_http([],403)):
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(a["result"]["itinerary"],[]);self.assertEqual(a["result"]["outcome"],"search_error")
 def test_ui_gap_and_estimate_labels(self):
    self.assertIn("尚未安排／自由時間 180 分鐘",move_gap(180,"步行"));self.assertNotIn("步行・",move_gap(180,"步行"))
    self.assertIn("並非交通耗時",move_gap(180,"步行"));self.assertIn("移動與休息",move_gap(15,"步行"))
    self.assertIn("不購物估計；入場待核對",stop_head(1,"商場","室內休閒","地址","12:00","13:00",0,browse_assumption=True))
    self.assertIn("午餐",stop_head(1,"餐廳","餐飲","地址","12:00","13:00",100,meal_label="午餐"))

 def test_free_preference_full_day_public_browsing_with_real_type_evidence(self):
    q=params(district="中正區",notes="",people=2,budget_per_person=600,leisure_types=["商圈百貨與書店"],leisure_spending="免費限定")
    def r(i,name,typ,lo=None,hi=None):return raw_place(i,name,typ=typ,lo=lo,hi=hi,address=f"臺北市中正區虛構路{i}號")
    meals=[r(1,"測試餐一","restaurant",200,200),r(2,"測試餐二","restaurant",200,200)]
    leisure=[r(3,"測試百貨","department_store"),r(4,"測試書店","book_store",500,1000),r(5,"測試影城","movie_theater"),r(6,"私人會員制圖書館","library"),r(7,"測試VR娛樂","amusement_center")]
    f=Fake([places(district="中正區"),places("室內休閒",district="中正區"),final([])])
    with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(meals),fake_http(leisure)]):
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    ev={p["id"]:p for p in a["google_evidence"]};rows=a["result"]["itinerary"]
    self.assertEqual(len(rows),4,a["result"]);self.assertFalse(a["result"]["missing_components"])
    visits=[ev[x["place_id"]] for x in rows if ev[x["place_id"]]["category"]!="餐飲"]
    self.assertEqual({x["name"] for x in visits},{"測試百貨","測試書店"});self.assertTrue(all(fee_status(x)=="browse_estimate" and not x["admission_free"] for x in visits));self.assertEqual(a["result"]["outcome"],"conditional")
    self.assertTrue(any("未證實" in x for x in a["result"]["unknowns"]))
 def test_browsing_mandatory_fee_and_restricted_access_are_not_free(self):
    q=request(leisure_spending="免費限定",leisure_types=["商圈百貨與書店"])
    v=venue(name="測試購物中心",category="室內休閒",price=None,price_evidence="入場費另收，金額待確認",type_source_url="https://example.org/venue",type_evidence="購物中心")
    rows,_=parse_results({"places":[v]},SOURCES,q,"stamp");self.assertFalse(fits(rows[0],q));self.assertFalse(rows[0].get("browse_assumption"))
    rows,_=parse_results({"places":[v|{"price_evidence":"", "type_evidence":"測試購物中心僅限會員、會員制"}]},SOURCES,q,"stamp");self.assertFalse(fits(rows[0],q))
