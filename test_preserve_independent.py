"""Exact prior-source revalidation during targeted one-meal revision."""
import unittest,json
from types import SimpleNamespace
from unittest.mock import patch
from test_live import request,venue,search_response,SOURCES
from test_google_places import raw_place,fake_http,FAKE_KEY
from test_agent import Fake,places,final,item
from google_places import normalize
from live_data import parse_results
from agent import run_agent,empty

class PreserveIndependent(unittest.TestCase):
 def setUp(self):
    p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
 def fixture(self):
    q=request(district="中正區",start_time="11:00",end_time="21:00",people=2,transport="步行",budget_per_person=600,plan_type="餐飲與休閒",adaptive_search=True,allow_nearby=True,leisure_types=["商圈百貨與書店"],leisure_spending="免費限定",meal_preferences={"午餐":["日式料理"]})
    def raw(i,name,typ):return raw_place(i,name,typ=typ,lo=150,hi=200,address=f"臺北市中正區虛構路{i}號")
    lunch=raw(1,"舊午餐測試","restaurant");dinner=raw(2,"原晚餐測試","restaurant");new=raw(3,"新日式測試","japanese_restaurant")
    a,b=[normalize(x,q,["中正區"],"餐飲") for x in (lunch,dinner)]
    v=venue(name="原始獨立公共地下商城",address="臺北市中正區虛構路10號",category="室內休閒",price=None,price_source_url=None,price_evidence="",type_source_url="https://example.org/venue",type_evidence="原始獨立公共地下商城為購物中心")
    rows,_=parse_results({"places":[v]},SOURCES,q,"stamp");leisure=rows[0]
    old=empty("partial","partial")|{"google_used":True,"itinerary":[item(a["id"],200,"12:30","14:00"),item(leisure["id"],0,"15:45","16:45"),item(b["id"],200,"18:30","20:00")]}
    for row in old["itinerary"]:row["source_ids"]=[row["place_id"]]
    hint={**{k:leisure.get(k) for k in ("id","name","address","district","category","source_url")},"start":"15:45","end":"16:45"}
    return q|{"exclude_ids":[a["id"]]},old,a,b,new,dinner,v,hint
 def test_same_source_preserves_exact_original_mixed_google_independent(self):
    q,old,a,b,new,dinner,v,hint=self.fixture()
    f=Fake([places(district="中正區"),places("室內休閒",district="中正區"),search_response([v]),final([])])
    with patch("google_places.httpx.post",return_value=fake_http([new])) as search,patch("google_places.httpx.get",return_value=SimpleNamespace(status_code=200,json=lambda:dinner)) as refresh:
        r=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY,previous=old,refresh_google_ids=[(dinner["id"],"餐飲")],target_meal_id=a["id"],prior_independent=[hint])
    self.assertTrue(r["result"]["targeted_replan_ok"],r["result"]);self.assertEqual(r["result"]["itinerary"][1:],old["itinerary"][1:]);self.assertNotEqual(r["result"]["itinerary"][0]["place_id"],a["id"])
    self.assertEqual(search.call_count,1);refresh.assert_called_once();self.assertEqual(r["google_calls"],2)
    self.assertIn("指定原地點重新核對",f.requests[2]["input"]);self.assertIn(hint["source_url"],f.requests[2]["input"]);self.assertIn("15:45",f.requests[2]["input"])
    self.assertEqual([t["arguments"].get("stage") for t in r["trace"] if t["name"]=="live_web_search"],["prior_source_recheck"])
    for raw in (a,b):self.assertNotIn(raw["name"],str(f.requests))
 def test_missing_original_source_does_not_substitute_other_leisure(self):
    q,old,a,b,new,dinner,v,hint=self.fixture();other=v|{"name":"另一個商場","address":"臺北市中正區虛構路11號","type_evidence":"另一個商場是購物中心"}
    f=Fake([places(district="中正區"),places("室內休閒",district="中正區"),search_response([other]),final([])])
    with patch("google_places.httpx.post",return_value=fake_http([new])) as search,patch("google_places.httpx.get",return_value=SimpleNamespace(status_code=200,json=lambda:dinner)):
        r=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY,previous=old,refresh_google_ids=[(dinner["id"],"餐飲")],target_meal_id=a["id"],prior_independent=[hint])
    self.assertFalse(r["result"]["targeted_replan_ok"]);self.assertIn(hint["id"],r["result"]["targeted_unverified_prior"]);self.assertEqual(search.call_count,1);self.assertNotIn("另一個商場",str(r["independent_evidence"]))
 def test_streamlit_partial_plan_single_meal_button_preserves_independent_source(self):
    import os,sys
    from test_ui_audit import ENV,init,widget
    q,old,a,b,new,dinner,v,hint=self.fixture();leisure=parse_results({"places":[v]},SOURCES,q,"stamp")[0][0]
    old_req=q|{"meal_preferences":{},"exclude_ids":[],"event":"無"}
    old_answer={"result":old,"trace":[],"model_calls":0,"tool_calls":0,"tokens":{"input":0,"output":0},"dataset":"live","web_actions":0,"google_calls":0,"google_evidence":[a,b],"independent_evidence":[leisure]}
    f=Fake([places(district="中正區"),places("室內休閒",district="中正區"),search_response([v]),final([])])
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}),patch("google_places.httpx.post",return_value=fake_http([new])),patch("google_places.httpx.get",return_value=SimpleNamespace(status_code=200,json=lambda:dinner)):
        app=init();app.session_state["active_answer"]=old_answer;app.session_state["active_request"]=old_req;app.run()
        widget(app.text_input,"想更換哪一餐？").set_value("我午餐想換成日式料理，其他行程保持不變。");widget(app.button,"只更新這一餐").click().run(timeout=20)
    self.assertFalse(app.exception);updated=app.session_state["active_answer"]["result"];self.assertTrue(updated["targeted_replan_ok"],updated);self.assertEqual(updated["itinerary"][1:],old["itinerary"][1:]);self.assertTrue(any("其他 2 個停留點" in x.value for x in app.success))
