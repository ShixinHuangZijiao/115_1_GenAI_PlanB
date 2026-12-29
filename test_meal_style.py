import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from meal_style import parse,target,fits,meal_label
from test_live import request,venue
from test_day_plan import params
from test_google_places import raw_place,fake_http,FAKE_KEY
from test_agent import Fake,places,final
from google_places import normalize,query_text
from agent import run_agent,targeted_meal_repair

class MealStyleTests(unittest.TestCase):
 def setUp(self):
    p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
 def test_recognize_generic_and_two_meals(self):
    self.assertEqual(parse("想吃義大利麵"),{"通用":["義大利麵"]})
    self.assertEqual(parse("午餐想吃義大利麵，晚餐日式料理"),{"午餐":["義大利麵"],"晚餐":["日式料理"]})
    q=request(notes="午餐義大利麵，晚餐日式料理",start_time="18:00",end_time="21:00")
    self.assertEqual(meal_label(q["start_time"],q["end_time"]),"晚餐")
    self.assertIn("日式料理",query_text(q,["文山區"],"餐飲"))
 def test_natural_replacement_variants_and_ambiguity(self):
    lunch={"place_id":"l","start":"12:00","end":"13:00"};dinner={"place_id":"d","start":"18:00","end":"19:00"}
    rows=[lunch,dinner];ev={"l":{"category":"餐飲"},"d":{"category":"餐飲"}}
    for text,row,styles in [("我午餐想吃韓式料理",lunch,["韓式料理"]),("我中午想吃韓式料理",lunch,["韓式料理"]),("晚餐想吃日料",dinner,["日式料理"]),("午餐換一家",lunch,[]),("午餐不要日式，想吃韓式",lunch,["韓式料理"]),("午餐想吃韓式或日式",lunch,["日式料理","韓式料理"]),("午餐想吃義大利麵",lunch,["義大利麵"])]:
        actual,error=target(text,rows,ev);self.assertIsNone(error,text);self.assertEqual(actual,(row,styles),text)
    for text in ("午餐","換一家","午餐不想吃韓式料理","午餐不要韓式，換一家","午餐不要換","午餐改成韓式但不要韓式","午餐想吃韓式晚餐日式","午餐想吃韓式和日式","午餐想吃未辨識料理"):
        self.assertIsNotNone(target(text,rows,ev)[1],text)
    self.assertEqual(parse("中午想吃義大利麵，晚上想吃日料"),{"午餐":["義大利麵"],"晚餐":["日式料理"]})
 def test_actual_cuisine_evidence_not_generic_guess(self):
    q=request(notes="想吃義大利麵")
    pasta=normalize(raw_place(1,"測試義大利麵",typ="italian_restaurant"),q,["文山區"],"餐飲")
    italian=normalize(raw_place(2,"測試義式餐廳",typ="italian_restaurant"),q,["文山區"],"餐飲")
    self.assertTrue(fits(pasta,q,"晚餐"));self.assertFalse(fits(italian,q,"晚餐"))
 def test_long_day_separate_queries_and_targeted_replan_preserves_three_stops(self):
    q=params(notes="午餐義大利麵，晚餐日式料理")
    lunch=raw_place(1,"測試義大利麵",typ="italian_restaurant",lo=100,hi=160)
    dinner=raw_place(2,"測試日料",typ="japanese_restaurant",lo=100,hi=160)
    a=raw_place(3,"測試博物館",typ="museum",lo=0,hi=0); b=raw_place(4,"測試藝術館",typ="art_gallery",lo=0,hi=0)
    f=Fake([places(),places("室內休閒"),final([])])
    with patch("google_places.httpx.post",side_effect=[fake_http([lunch]),fake_http([dinner]),fake_http([a,b])]) as http:
        original=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(http.call_count,3)
    self.assertIn("義大利麵",http.call_args_list[0].kwargs["json"]["textQuery"]);self.assertIn("日式料理",http.call_args_list[1].kwargs["json"]["textQuery"])
    self.assertEqual(len(original["result"]["itinerary"]),4,original["result"])
    ev={p["id"]:p for p in original["google_evidence"]}; old=original["result"]
    choice,error=target("不喜歡午餐餐廳，換成韓式料理，其他保留",old["itinerary"],ev)
    self.assertIsNone(error);oldrow,newstyles=choice;self.assertEqual(newstyles,["韓式料理"])
    self.assertIsNotNone(target("換一家餐廳",old["itinerary"],ev)[1])
    keep=[x for x in old["itinerary"] if x["place_id"]!=oldrow["place_id"]]
    raw_by_id={x["id"]:x for x in (lunch,dinner,a,b)}
    def details(url,**kw):
        raw=raw_by_id[url.rsplit("/",1)[1]];return SimpleNamespace(status_code=200,json=lambda:raw)
    refresh=[(ev[x["place_id"]]["google_place_id"],ev[x["place_id"]]["category"]) for x in keep]
    replacement=raw_place(5,"測試韓料",typ="korean_restaurant",lo=100,hi=170)
    f2=Fake([places(),places("室內休閒"),final([])])
    req2=q|{"meal_preferences":{"午餐":newstyles,"晚餐":["日式料理"]},"exclude_ids":[oldrow["place_id"]],"event":"其他變動"}
    with patch("google_places.httpx.get",side_effect=details), patch("google_places.httpx.post",side_effect=[fake_http([replacement]),fake_http([dinner]),fake_http([a,b])]):
        new=run_agent(f2,"mock",req2,dataset="live",round_budget=14,google_places_key=FAKE_KEY,previous=old,refresh_google_ids=refresh,target_meal_id=oldrow["place_id"])
    self.assertTrue(new["result"]["targeted_replan_ok"],new["result"])
    newrows=new["result"]["itinerary"];self.assertEqual(len(newrows),4)
    for x in keep:self.assertIn(x,newrows)
    self.assertNotIn(oldrow,newrows)
    for raw in (lunch,dinner,a,b,replacement):self.assertNotIn(raw["displayName"]["text"],str(f2.requests))
 def test_missing_prior_or_invalid_replacement_does_not_claim_success(self):
    q=request(start_time="18:00",end_time="21:00",notes="晚餐韓式料理",exclude_ids=["old"])
    previous={"itinerary":[{"place_id":"old","start":"18:00","end":"19:00"},{"place_id":"keep","start":"19:15","end":"20:15"}],"parking":None}
    self.assertIsNone(targeted_meal_repair(q,{},None,previous,"old",{}))
