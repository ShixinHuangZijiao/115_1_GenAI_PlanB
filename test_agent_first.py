"""Agent-first contract, all external services mocked; no keys or network."""
import unittest
from unittest.mock import patch
from test_agent import Fake,places,park,final,response,call
from test_live import request,venue,search_response,parking
from test_google_places import raw_place,fake_http,FAKE_KEY
from agent import run_agent,MAX_API_CALLS,MAX_WEB_ROUNDS,MAX_ROUNDS

class OrderTests(unittest.TestCase):
 def setUp(self):
    self.official=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"})
    self.official.start();self.addCleanup(self.official.stop)
 def test_agent_first_google_and_no_hidden_calls(self):
    f=Fake([places(),final([])])
    def get(*a,**kw):
        self.assertEqual(len(f.requests),1);self.assertEqual(f.requests[0]["tools"][0]["type"],"function");self.assertEqual(f.requests[0]["tool_choice"],"auto")
        return fake_http([raw_place()])
    with patch("google_places.httpx.post",side_effect=get) as h,patch("live_data.fetch_public_web") as w,patch("live_data.live_weather") as weather:
        a=run_agent(f,"mock",request(adaptive_search=True),dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(h.call_count,1);w.assert_not_called();weather.assert_not_called()
    self.assertEqual([t["name"] for t in a["trace"][:2]],["search_places","google_places_search"])
    self.assertTrue(a["trace"][0]["authorized"]);self.assertEqual(a["trace"][0]["agent_round"],1);self.assertEqual(a["trace"][1]["parent_agent_round"],1)
    self.assertEqual(a["trace"][0]["status"],"insufficient");self.assertEqual(a["trace"][0]["google_local_eligible_count"],1)
    from google_places import acceptance_export
    exported=acceptance_export(a);self.assertEqual(exported["trace"][0]["google_local_eligible_count"],1);self.assertEqual(exported["trace"][1]["parent_agent_round"],1)
    self.assertEqual(a["agent_model_calls"],2);self.assertEqual(a["web_model_calls"],0)
 def test_agent_selects_parking_first_then_restaurant(self):
    f=Fake([park(),search_response([], [parking()]),places(),search_response([venue()]),final([])])
    a=run_agent(f,"mock",request(transport="汽車"),dataset="live",round_budget=14)
    self.assertEqual([t["name"] for t in a["trace"][:4]],["search_parking","live_web_search","search_places","live_web_search"])
    self.assertEqual(a["result"]["parking"]["estimated_total_fee"],60);self.assertEqual(a["agent_model_calls"],3);self.assertEqual(a["web_model_calls"],2)
 def test_missing_invalid_and_unneeded_tools_never_fetch(self):
    for outputs in ([final([])]*5,[places(district="中正區"),final([]),final([])],[park(),final([]),final([])]):
        f=Fake(outputs)
        with patch("google_places.httpx.post") as g,patch("live_data.fetch_public_web") as w,patch("live_data.live_weather") as weather:
            a=run_agent(f,"mock",request(adaptive_search=True),dataset="live",round_budget=14,google_places_key=FAKE_KEY)
        g.assert_not_called();w.assert_not_called();weather.assert_not_called();self.assertFalse(a["result"]["itinerary"])
 def test_no_refresh_until_matching_authorized_tool(self):
    f=Fake([final([])]*5)
    with patch("google_places.refresh_place") as refresh,patch("google_places.httpx.post") as g,patch("live_data.fetch_public_web") as w:
        a=run_agent(f,"mock",request(),dataset="live",round_budget=14,google_places_key=FAKE_KEY,refresh_google_ids=[("private-id","餐飲")])
    refresh.assert_not_called();g.assert_not_called();w.assert_not_called();self.assertEqual(a["google_calls"],0)
 def test_budget_counts_nested_search_without_exceeding_total(self):
    f=Fake([places(),search_response([]),search_response([]),final([])])
    a=run_agent(f,"mock",request(adaptive_search=True,allow_nearby=True),dataset="live",round_budget=4)
    self.assertEqual(a["model_calls"],4);self.assertEqual(a["agent_model_calls"],2);self.assertEqual(a["web_model_calls"],2)
    self.assertLessEqual(a["model_calls"],MAX_API_CALLS);self.assertLessEqual(a["agent_model_calls"],MAX_ROUNDS);self.assertLessEqual(a["web_model_calls"],MAX_WEB_ROUNDS)
 def test_demo_and_snapshot_not_live(self):
    from test_agent import req,item
    for dataset,q in (("demo",req()),("real",request())):
        with patch("live_data.fetch_public_web") as w,patch("google_places.httpx.post") as g,patch("live_data.live_weather") as weather:
            a=run_agent(Fake([places(),final([item()])]),"mock",q,dataset=dataset,round_budget=5,google_places_key=FAKE_KEY)
        w.assert_not_called();g.assert_not_called();weather.assert_not_called();self.assertEqual(a["model_calls"],2)
 def test_weather_first_and_agent_controls_next_step(self):
    q=request(plan_type="餐飲")
    call_weather=response(call("get_weather",{"district":q["district"],"date":q["date"],"time":"18:30"}))
    f=Fake([call_weather,places(),search_response([venue()]),final([])])
    def weather(**kw):
        self.assertEqual(len(f.requests),1)
        return {"status":"ok","results":[],"intervals":[],"source_ids":["MOCK:WEATHER"]}
    with patch("live_data.live_weather",side_effect=weather) as w:
        a=run_agent(f,"mock",q,dataset="live",round_budget=14)
    w.assert_called_once();self.assertEqual([t["name"] for t in a["trace"][:3]],["get_weather","search_places","live_web_search"])
 def test_invalid_weather_time_does_not_retrieve(self):
    q=request()
    bad=response(call("get_weather",{"district":q["district"],"date":q["date"],"time":"08:00"}))
    with patch("live_data.live_weather") as w:
        a=run_agent(Fake([bad,final([])]*3),"mock",q,dataset="live",round_budget=14)
    w.assert_not_called();self.assertEqual(a["trace"][0]["status"],"invalid")
 def test_streamlit_trace_labels_parent_then_provider(self):
    import os,sys
    from datetime import datetime,timedelta,time
    from types import SimpleNamespace
    from test_ui_audit import ENV,init,widget
    from tools import TAIPEI
    tomorrow=datetime.now(TAIPEI).date()+timedelta(days=1)
    f=Fake([places(),final([])])
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}),patch("google_places.httpx.post",return_value=fake_http([raw_place(day=tomorrow)])):
        a=init();widget(a.selectbox,"行政區").set_value("文山區");a.date_input[0].set_value(tomorrow);widget(a.time_input,"開始").set_value(time(12));widget(a.time_input,"結束").set_value(time(14));widget(a.selectbox,"行程內容").set_value("餐飲");widget(a.button,"開始規劃").click().run(timeout=20)
    self.assertFalse(a.exception)
    headings=[x.value for x in a.markdown]
    parent=next(i for i,x in enumerate(headings) if "Agent 已選擇並授權 `search_places`" in x)
    child=next(i for i,x in enumerate(headings) if "工具內部來源：`google_places_search`" in x)
    self.assertLess(parent,child);self.assertTrue(any("交由本機排程驗證" in x.value for x in a.caption))
