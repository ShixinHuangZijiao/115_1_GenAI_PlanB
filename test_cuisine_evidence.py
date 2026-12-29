import json,unittest
from unittest.mock import patch
from google_places import normalize,query_text,acceptance_export
from meal_style import fits,web_style_evidence
from live_data import parse_results
from agent import run_agent
from test_google_places import raw_place,fake_http,FAKE_KEY
from test_live import request,venue,SOURCES
from test_agent import Fake,places,final

class CuisineEvidence(unittest.TestCase):
 def setUp(self):
    p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
 def q(self):return request(district="中正區",start_time="11:00",end_time="21:00",people=2,budget_per_person=1200,plan_type="餐飲",adaptive_search=True,allow_nearby=False,notes="午餐想吃義大利麵，晚餐想吃日式料理，兩餐請分別選擇不同菜系。")
 def place(self,i,name,typ,price=250,**kw):return raw_place(i,name,typ=typ,lo=100,hi=price,address=f"臺北市中正區虛構路{i}號",**kw)
 def test_conflicting_google_primary_and_secondary_not_dinner(self):
    q=self.q();raw=self.place(1,"義大利麵日式咖哩選項", "italian_restaurant",types=["restaurant","italian_restaurant","japanese_restaurant"])
    p=normalize(raw,q,["中正區"],"餐飲");self.assertTrue(fits(p,q,"午餐"));self.assertFalse(fits(p,q,"晚餐"));self.assertEqual(p["meal_style_evidence"]["義式料理"],"Google Maps 主要餐廳分類")
    ambiguous=normalize(self.place(2,"混合餐館","restaurant",types=["restaurant","italian_restaurant","japanese_restaurant"]),q,["中正區"],"餐飲");self.assertFalse(fits(ambiguous,q,"晚餐"))
    genuine=normalize(self.place(3,"餐館","restaurant",types=["restaurant","japanese_restaurant"]),q,["中正區"],"餐飲");self.assertTrue(fits(genuine,q,"晚餐"));self.assertIn("次要分類",genuine["meal_style_evidence"]["日式料理"])
 def test_independent_menu_single_incidental_curry_not_japanese_restaurant(self):
    q=self.q();v=venue(name="某義大利麵餐廳",address="臺北市中正區虛構路1號",category="餐飲",price=180,price_source_url=list(SOURCES)[0],price_evidence="日式咖哩飯180元",type_evidence="義式料理餐廳；菜單含日式咖哩飯",type_source_url=list(SOURCES)[0]);rows,_=parse_results({"places":[v]},SOURCES,q,"stamp");self.assertEqual(len(rows),1);self.assertFalse(fits(rows[0],q,"晚餐"))
    v2={**v,"name":"餐館二","address":"臺北市中正區虛構路2號","type_evidence":"日式咖哩飯180元"};rows,_=parse_results({"places":[v2]},SOURCES,q,"stamp");self.assertFalse(fits(rows[0],q,"晚餐"))
    v3={**v2,"type_evidence":"日式料理餐廳"};rows,_=parse_results({"places":[v3]},SOURCES,q,"stamp");self.assertTrue(fits(rows[0],q,"晚餐"))
 def test_specific_dish_price_requires_linked_main_dish(self):
    self.assertIn("義大利麵",web_style_evidence("義式料理餐廳","餐館","義大利麵 180元",180))
    for text in ("有義大利麵、日式咖哩飯180元","義大利麵，180元","義大利麵漢堡180元","義大利麵型號180"):
        self.assertNotIn("義大利麵",web_style_evidence("義式料理餐廳","餐館",text,180),text)
 def test_agent_chooses_actual_distinct_cuisine_and_keeps_google_private(self):
    q=self.q();l=self.place(1,"測試義大利麵","italian_restaurant",price=320);fake=self.place(2,"便宜義式附日式咖哩","italian_restaurant",price=180,types=["restaurant","italian_restaurant","japanese_restaurant"]);d=self.place(3,"日本料理餐館","japanese_restaurant",price=400)
    f=Fake([places(district="中正區"),final([])])
    with patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([fake,d])]):
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    ev={p["id"]:p for p in a["google_evidence"]};names=[ev[x["place_id"]]["name"] for x in a["result"]["itinerary"]]
    self.assertEqual(names,["測試義大利麵","日本料理餐館"],a["result"]);self.assertLessEqual(sum(x["estimated_cost_per_person"] for x in a["result"]["itinerary"]),1200)
    for raw in (l,fake,d):self.assertNotIn(raw["displayName"]["text"],str(f.requests));self.assertNotIn(raw["displayName"]["text"],json.dumps(acceptance_export(a),ensure_ascii=False))
 def test_target_query_uses_only_validated_remaining_budget_and_window(self):
    req=self.q()|{"query_meal_label":"晚餐","query_target_budget":200,"query_slot_window":["18:30","20:00"],"date":"2027-01-01"}
    text=query_text(req,["中正區"],"餐飲");self.assertIn("每人最多 200 元 正式主餐",text);self.assertIn("18:30–20:00 營業",text);self.assertIn("2027-01-01",text);self.assertNotIn(req["notes"],text)
    text=query_text(req|{"query_target_budget":"200 ; bad","query_slot_window":["18:30","evil"]},["中正區"],"餐飲");self.assertNotIn("evil",text);self.assertNotIn("bad",text)
