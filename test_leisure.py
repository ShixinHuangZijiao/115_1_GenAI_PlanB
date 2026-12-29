import unittest
from datetime import date
from unittest.mock import patch
from test_live import request,venue,SOURCES
from test_google_places import raw_place,fake_http,FAKE_KEY
from google_places import normalize,query_text
from leisure import fits,fee_status,total_fits,tags
from live_data import parse_results,candidate_fits
from agent import run_agent,validate_request
from test_agent import Fake,places,final
from test_day_plan import params

class LeisureTests(unittest.TestCase):
 def setUp(self):
    p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
 def test_selected_subtype_google_and_no_silent_broadening(self):
    q=request(adaptive_search=True,leisure_types=["保齡球"],leisure_spending="不限")
    self.assertIn("保齡球",query_text(q,["文山區"],"休閒"))
    bowling=normalize(raw_place(typ="bowling_alley",name="測試保齡球館",lo=None,hi=None),q,["文山區"],"休閒")
    shop=normalize(raw_place(typ="shopping_mall",name="測試商場"),q,["文山區"],"休閒")
    self.assertTrue(candidate_fits(bowling,q));self.assertFalse(candidate_fits(shop,q))
 def test_web_type_needs_correlated_source_text(self):
    q=request(adaptive_search=True,leisure_types=["撞球"])
    base=venue(name="測試撞球館",category="室內休閒",price=None,price_evidence="",type_source_url="https://example.org/venue",type_evidence="提供撞球桌供顧客使用")
    rows,_=parse_results({"places":[base]},SOURCES,q,"stamp")
    self.assertIn("撞球",tags(rows[0]));self.assertFalse(fits(rows[0],q)) # identity confirmed, tariff unknown, still a candidate only
    rows,_=parse_results({"places":[base|{"type_source_url":"https://fake.invalid/none"}]},SOURCES,q,"stamp")
    self.assertNotIn("撞球",tags(rows[0]));self.assertFalse(fits(rows[0],q))
 def test_free_requires_evidence(self):
    q=request(adaptive_search=True,leisure_spending="免費限定")
    g=normalize(raw_place(typ="museum",lo=0,hi=0,priceLevel="PRICE_LEVEL_FREE"),q,["文山區"],"休閒")
    self.assertFalse(fits(g,q))
    v=venue(name="測試展館",category="室內休閒",price=0,price_evidence="免門票，免費參觀")
    rows,_=parse_results({"places":[v]},SOURCES,q,"stamp")
    self.assertEqual(fee_status(rows[0]),"free");self.assertTrue(fits(rows[0],q))
 def test_paid_unknown_requires_evidence_and_no_explicit_cap(self):
    q=request(adaptive_search=True,leisure_spending="付費活動")
    p={"category":"室內休閒","price_max":None,"admission_paid":True}
    self.assertTrue(fits(p,q));self.assertFalse(fits(p,q|{"leisure_budget":500}))
    self.assertFalse(fits(p|{"admission_paid":False},q))
    self.assertFalse(total_fits(p|{"price_max":300},q|{"leisure_budget":500},250))
 def test_long_day_leisure_budget_is_total_and_restaurants_separate(self):
    q=params(leisure_types=["博物館展覽與文化景點"],leisure_spending="付費活動",leisure_budget=500)
    meals=[raw_place(1,"午餐",lo=80,hi=170),raw_place(2,"晚餐",lo=80,hi=170)]
    leisure=[raw_place(3,"展館甲",lo=100,hi=300,typ="museum"),raw_place(4,"展館乙",lo=100,hi=180,typ="art_gallery"),raw_place(5,"展館丙",lo=100,hi=300,typ="museum")]
    f=Fake([places(),places("室內休閒"),final([])])
    with patch("google_places.httpx.post",side_effect=[fake_http(meals),fake_http(meals),fake_http(leisure)]):
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    rows=a["result"]["itinerary"];e={p["id"]:p for p in a["google_evidence"]}
    self.assertEqual(len(rows),4,a["result"])
    self.assertLessEqual(sum(x["estimated_cost_per_person"] for x in rows if e[x["place_id"]]["category"]!="餐飲"),500)
    self.assertEqual(sum(x["estimated_cost_per_person"] for x in rows if e[x["place_id"]]["category"]=="餐飲"),340)
    self.assertEqual(a["result"]["outcome"],"conditional")
 def test_invalid_type_or_budget_rejected(self):
    for q in (request(leisure_types=["其他猜測"]),request(leisure_budget=-1),request(leisure_spending="亂填")):
        with self.assertRaises(ValueError):validate_request(q,"live")
