"""Regression for exact remaining budget and fixed-time incident preservation."""
import os,sys,unittest
from datetime import time
from types import SimpleNamespace
from unittest.mock import patch
from test_agent import Fake,places,final,item,weather
from test_live import request,search_response
from test_google_places import raw_place,fake_http,FAKE_KEY
from google_places import normalize
from agent import run_agent,empty
from test_ui_audit import ENV,init,widget

class RouteFake(Fake):
    def __init__(self):super().__init__([places(district="中正區"),places("室內休閒",district="中正區"),final([])])
    def create(self,**kwargs):
        if any(t.get("type")=="web_search" for t in kwargs.get("tools",[])):
            self.requests.append(kwargs);return search_response([])
        return super().create(**kwargs)

class ExactTargetTests(unittest.TestCase):
    def setUp(self):
        p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
    def fixture(self,cost=250):
        q=request(district="中正區",start_time="11:00",end_time="21:00",plan_type="餐飲與休閒",budget_per_person=600,adaptive_search=True,allow_nearby=False,leisure_types=["商圈百貨與書店"],leisure_spending="免費限定",meal_preferences={"午餐":["日式料理"]})
        def raw(i,name,typ,hi):return raw_place(i,name,typ=typ,lo=hi,hi=hi,address=f"臺北市中正區虛構路{i}號")
        originals=[raw(1,"合成原午餐","restaurant",200),raw(2,"合成原晚餐","restaurant",400),raw(3,"合成公共商場","shopping_mall",0),raw(4,"合成公共書店","book_store",0)]
        replacement=raw(5,"合成日式新餐","japanese_restaurant",cost)
        a,b,c,d=[normalize(x,q,["中正區"],"餐飲" if i<2 else "休閒") for i,x in enumerate(originals)]
        rows=[item(a["id"],200,"12:30","14:00"),item(c["id"],0,"14:15","15:15"),item(d["id"],0,"15:45","16:45"),item(b["id"],400,"18:30","20:00")]
        for r in rows:r["source_ids"]=[r["place_id"]]
        old=empty("verified","partial")|{"itinerary":rows,"google_used":True}
        req2=q|{"event":"其他變動","exclude_ids":[a["id"]]}
        refresh=[(r["id"],cat) for r,cat in zip(originals[1:],["餐飲","室內休閒","室內休閒"])]
        return req2,old,a,b,replacement,refresh,{x["id"]:x for x in originals}
    def run_case(self,cost,fail_refresh=False):
        q,old,a,b,new,refresh,raw_by_id=self.fixture(cost)
        f=RouteFake()
        def details(url,**kw):
            raw=raw_by_id[url.rsplit("/",1)[1]]
            if fail_refresh and raw["id"]==refresh[-1][0]:return SimpleNamespace(status_code=404,json=lambda:{})
            return SimpleNamespace(status_code=200,json=lambda:raw)
        with patch("google_places.httpx.post",return_value=fake_http([new])) as search,patch("google_places.httpx.get",side_effect=details):
            r=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY,previous=old,refresh_google_ids=refresh,target_meal_id=a["id"],prior_meal_ids=[a["id"],b["id"]])
        self.assertLessEqual(r["google_calls"],6);self.assertLessEqual(r["model_calls"],14)
        self.assertTrue(any("每人" in x.kwargs["json"]["textQuery"] and "200" in x.kwargs["json"]["textQuery"] for x in search.call_args_list))
        self.assertNotIn(new["displayName"]["text"],str(f.requests))
        return r,old
    def test_remaining_200_never_auto_relax(self):
        r,old=self.run_case(250);p=r["result"]
        self.assertFalse(p["targeted_replan_ok"]);self.assertEqual(p["targeted_remaining_budget"],200);self.assertIn("超過",p["targeted_failure_reason"]);self.assertEqual(p["targeted_budget_suggestion"],650)
        self.assertFalse(p["targeted_unverified_prior"])
    def test_verified_180_replaces_only_lunch(self):
        r,old=self.run_case(180);p=r["result"]
        self.assertTrue(p["targeted_replan_ok"],p);self.assertEqual(p["itinerary"][1:],old["itinerary"][1:]);self.assertEqual(p["itinerary"][0]["estimated_cost_per_person"],180)
    def test_route_failure_retries_another_restaurant_and_preserves_prior(self):
        from routes import ENDPOINT
        q,old,a,b,new,refresh,raw_by_id=self.fixture(120)
        second=raw_place(6,"合成日式第二候選",typ="japanese_restaurant",lo=180,hi=180,address="臺北市中正區虛構路6號")
        f=RouteFake()
        def details(url,**kw):
            return SimpleNamespace(status_code=200,json=lambda:raw_by_id[url.rsplit("/",1)[1]])
        def post(url,**kw):
            if url==ENDPOINT:
                origin=kw["json"]["origin"].get("placeId")
                mins=90 if origin==new["id"] else 5
                return SimpleNamespace(status_code=200,json=lambda:{"routes":[{"duration":str(mins*60)+"s","distanceMeters":1000}]})
            return fake_http([new,second])
        with patch("httpx.post",side_effect=post),patch("httpx.get",side_effect=details):
            r=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY,google_routes_key="MOCK",previous=old,refresh_google_ids=refresh,target_meal_id=a["id"],prior_meal_ids=[a["id"],b["id"]])
        self.assertTrue(r["result"]["targeted_replan_ok"],r["result"])
        self.assertEqual(r["result"]["targeted_route_attempts"],2)
        self.assertEqual(r["result"]["itinerary"][0]["estimated_cost_per_person"],180)
        self.assertEqual(r["result"]["itinerary"][1:],old["itinerary"][1:])
        self.assertEqual(r["route_calls"],4)
        self.assertTrue(r["route_verified"])
    def test_streamlit_lunch_route_retries_second_preserves_time_and_budget(self):
        from routes import ENDPOINT
        q,old,a,b,new,refresh,raw_by_id=self.fixture(120)
        second=raw_place(6,"合成日式第二候選",typ="japanese_restaurant",lo=180,hi=180,address="臺北市中正區虛構路6號")
        old_req=q|{"meal_preferences":{},"exclude_ids":[],"event":"無"}
        google=[normalize(x,old_req,["中正區"],"餐飲" if i<2 else "休閒") for i,x in enumerate(raw_by_id.values())]
        old_answer={"result":old,"trace":[],"model_calls":0,"tool_calls":0,"tokens":{"input":0,"output":0},"dataset":"live","web_actions":0,"google_calls":0,"google_evidence":google}
        f=RouteFake()
        def details(url,**kw):return SimpleNamespace(status_code=200,json=lambda:raw_by_id[url.rsplit("/",1)[1]])
        def post(url,**kw):
            if url==ENDPOINT:
                mins=90 if kw["json"]["origin"].get("placeId")==new["id"] else 5
                return SimpleNamespace(status_code=200,json=lambda:{"routes":[{"duration":str(mins*60)+"s","distanceMeters":1000}]})
            return fake_http([new,second])
        with patch.dict(os.environ,ENV|{"GOOGLE_ROUTES_API_KEY":"MOCK"}),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}),patch("httpx.post",side_effect=post),patch("httpx.get",side_effect=details):
            app=init();app.session_state["active_answer"]=old_answer;app.session_state["active_request"]=old_req;app.run()
            widget(app.text_input,"想更換哪一餐？").set_value("我午餐想換成日式料理，其他行程保持不變。");widget(app.button,"只更新這一餐").click().run(timeout=20)
        self.assertFalse(app.exception)
        result=app.session_state["active_answer"]["result"]
        self.assertTrue(result["targeted_replan_ok"],result)
        self.assertEqual(result["itinerary"][1:],old["itinerary"][1:])
        self.assertEqual((result["itinerary"][0]["start"],result["itinerary"][0]["end"]),("12:30","14:00"))
        self.assertEqual(result["itinerary"][0]["estimated_cost_per_person"],180)
        self.assertEqual(app.session_state["route_calls"],4)
        self.assertEqual(app.session_state["plan_requests"],1)
    def test_prior_refresh_failure_distinguished(self):
        r,old=self.run_case(180,True);p=r["result"]
        self.assertFalse(p["targeted_replan_ok"]);self.assertIn("原地點",p["targeted_failure_reason"]);self.assertIn(old["itinerary"][2]["place_id"],p["targeted_unverified_prior"])
    def test_streamlit_overbudget_target_preserves_old_and_shows_opt_in_amount(self):
        q,old,a,b,new,refresh,raw_by_id=self.fixture(250)
        old_req=q|{"meal_preferences":{},"exclude_ids":[],"event":"無"}
        google=[normalize(x,old_req,["中正區"],"餐飲" if i<2 else "休閒") for i,x in enumerate(raw_by_id.values())]
        old_answer={"result":old,"trace":[],"model_calls":0,"tool_calls":0,"tokens":{"input":0,"output":0},"dataset":"live","web_actions":0,"google_calls":0,"google_evidence":google}
        f=RouteFake()
        def details(url,**kw):return SimpleNamespace(status_code=200,json=lambda:raw_by_id[url.rsplit("/",1)[1]])
        with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}),patch("google_places.httpx.post",return_value=fake_http([new])),patch("google_places.httpx.get",side_effect=details):
            app=init();app.session_state["active_answer"]=old_answer;app.session_state["active_request"]=old_req;app.run()
            widget(app.text_input,"想更換哪一餐？").set_value("我午餐想換成日式料理，其他行程保持不變。");widget(app.button,"只更新這一餐").click().run(timeout=20)
        self.assertFalse(app.exception);self.assertEqual(app.session_state["active_answer"]["result"]["itinerary"],old["itinerary"]);self.assertTrue(any("NT$ 200" in x.value for x in app.caption));self.assertTrue(any("NT$ 650" in x.value and "未自動放寬" in x.value for x in app.info))


class FixedTimeTests(unittest.TestCase):
    def test_visible_dry_rain_and_time_shortening(self):
        f=Fake([weather(),places(),places("戶外休閒",indoor=False),final([item(),item("L1",0,"19:15","20:30")]),weather(),places(),places("室內休閒"),final([item(),item("L2",0,"19:15","20:30")]),places(),final([item()]),places("室內休閒"),final([item()])])
        with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}):
            a=init();a.radio[0].set_value("demo").run();widget(a.selectbox,"行程內容").set_value("餐飲與休閒");widget(a.button,"開始規劃").click().run()
            widget(a.radio,"發生什麼變動？").set_value("下雨").run();widget(a.button,"更新我的行程").click().run();prior=a.session_state["active_answer"]["result"]["itinerary"]
            widget(a.radio,"發生什麼變動？").set_value("時間調整").run();widget(a.time_input,"新結束時間").set_value(time(20));widget(a.button,"更新我的行程").click().run()
        self.assertFalse(a.exception);r=a.session_state["active_answer"]["result"];self.assertEqual(r["itinerary"][0],prior[0]);self.assertEqual([(x["place_id"],x["start"],x["end"]) for x in r["itinerary"]],[('A','18:00','19:00'),('L2','19:15','20:00')]);self.assertTrue(any("縮短" in x for x in r["unknowns"]))

    def test_exact_live_reproduction_30_minute_indoor_after_time_change(self):
        # Deliberately model an incorrect outdoor request after the rain event. A valid
        # search_places skill call may be corrected to the required indoor category.
        original=[item("A",320,"18:00","19:15"),item("L1",0,"19:30","21:00")]
        rain=[item("A",320,"18:00","19:15"),item("L2",0,"19:30","21:00")]
        dinner_only=[item("A",320,"18:00","19:15")]
        f=Fake([weather(),places(),places("戶外休閒",indoor=False),final(original),weather(),places(),places("室內休閒"),final(rain),places(),places("戶外休閒",indoor=False),final(dinner_only)])
        with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}):
            a=init();a.radio[0].set_value("demo").run();widget(a.selectbox,"行程內容").set_value("餐飲與休閒");widget(a.text_area,"額外需求（選填）").set_value("希望先吃晚餐，再戶外散步；未下雨時安排戶外，下雨改室內。");widget(a.button,"開始規劃").click().run()
            widget(a.radio,"發生什麼變動？").set_value("下雨").run();widget(a.button,"更新我的行程").click().run()
            prior=a.session_state["active_answer"]["result"]["itinerary"];self.assertEqual(prior[1]["start"],"19:30")
            widget(a.radio,"發生什麼變動？").set_value("時間調整").run();widget(a.time_input,"新結束時間").set_value(time(20));widget(a.button,"更新我的行程").click().run()
        self.assertFalse(a.exception);active=a.session_state["active_answer"];r=active["result"]
        self.assertEqual(r["itinerary"][0],prior[0]);self.assertEqual([(x["place_id"],x["start"],x["end"]) for x in r["itinerary"]],[('A','18:00','19:15'),('L2','19:30','20:00')])
        self.assertTrue(any(t["name"]=="search_places" and t["arguments"]["category"]=="室內休閒" and t.get("model_arguments",{}).get("category")=="戶外休閒" for t in active["trace"]))
        self.assertEqual(active["model_calls"],3);self.assertEqual(active["tool_calls"],2)
    def test_repeat_meal_corrected_to_missing_leisure_for_exact_time_boundary(self):
        from test_agent import req
        q=req(plan_type="餐飲與休閒",event="時間調整",rain_active=True,end_time="20:00")
        previous=empty("prior")|{"itinerary":[item("A",320,"18:00","19:15"),item("L2",0,"19:30","21:00")]}
        f=Fake([places(),places(),final([item("A",320,"18:00","19:15")])])
        r=run_agent(f,"mock",q,dataset="demo",previous=previous)
        self.assertEqual([(x["place_id"],x["start"],x["end"]) for x in r["result"]["itinerary"]],[('A','18:00','19:15'),('L2','19:30','20:00')]);self.assertEqual(r["tool_calls"],2)
        self.assertTrue(any(t["name"]=="search_places" and t["arguments"]["category"]=="室內休閒" and t.get("model_arguments",{}).get("category")=="餐飲" for t in r["trace"]))
    def test_less_than_30_minute_indoor_cannot_be_forced(self):
        from test_agent import req
        q=req(plan_type="餐飲與休閒",event="時間調整",rain_active=True,end_time="19:59")
        previous=empty("prior")|{"itinerary":[item("A",320,"18:00","19:15"),item("L2",0,"19:30","21:00")]}
        f=Fake([places(),places("室內休閒"),final([item("A",320,"18:00","19:15"),item("L2",0,"19:30","19:59")])])
        r=run_agent(f,"mock",q,dataset="demo",previous=previous)
        self.assertEqual([x["place_id"] for x in r["result"]["itinerary"]],["A"]);self.assertIn("休閒",r["result"]["missing_components"])

    def test_real_trace_shape_weather_round1_early_final_round2_meal_round3_repeat_round4(self):
        from test_agent import req
        q=req(plan_type="餐飲與休閒",event="時間調整",rain_active=True,end_time="20:00",notes="希望先吃晚餐，再戶外散步；未下雨時安排戶外，下雨改室內。")
        previous=empty("prior")|{"itinerary":[item("A",320,"18:00","19:15"),item("L2",0,"19:30","21:00")]}
        # f985518 real trace stopped on duplicate call 4; now the second legitimate
        # place call resolves missing leisure and final response still fits max 5.
        f=Fake([weather(),final([]),places(),places(),final([item("A",320,"18:00","19:15")])])
        r=run_agent(f,"mock",q,dataset="demo",previous=previous)
        self.assertEqual(r["model_calls"],5);self.assertEqual(r["tool_calls"],3);self.assertEqual(r["google_calls"],0)
        self.assertEqual([(t["name"],t.get("agent_round"),t.get("arguments",{}).get("category")) for t in r["trace"][:3]],[('get_weather',1,None),('search_places',3,'餐飲'),('search_places',4,'室內休閒')])
        self.assertTrue(r["trace"][0]["results"]["rain"]);self.assertEqual([(x["place_id"],x["start"],x["end"]) for x in r["result"]["itinerary"]],[('A','18:00','19:15'),('L2','19:30','20:00')]);self.assertEqual(r["result"]["missing_components"],[])
