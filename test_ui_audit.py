"""Browser-equivalent Streamlit AppTest using fake credentials and offline model/Places responses."""
import os,sys,unittest
from datetime import date,time,timedelta
from types import SimpleNamespace
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from test_agent import Fake,places,final,item
from test_google_places import raw_place,fake_http,FAKE_KEY
from tools import TAIPEI
from datetime import datetime

ENV={"OPENAI_API_KEY":"fake-test-key","OPENAI_MODEL":"fake-test-model","SMOKE_TEST_TOKEN":"fake-test-token","GOOGLE_PLACES_API_KEY":FAKE_KEY,"SESSION_PLAN_LIMIT":"20"}
def widget(collection,label):return next(w for w in collection if w.label==label)
def init():
    a=AppTest.from_file("app.py").run();a.text_input[0].set_value("fake-test-token").run();return a

class UIAudit(unittest.TestCase):
 def test_exact_user_natural_phrase_click_with_full_live_fixture(self):
    tomorrow=datetime.now(TAIPEI).date()+timedelta(days=1)
    lunch=raw_place(1,"測試義大利麵",typ="italian_restaurant",lo=100,hi=160,day=tomorrow)
    dinner=raw_place(2,"測試日料",typ="japanese_restaurant",lo=100,hi=160,day=tomorrow)
    mall=raw_place(3,"測試商場",typ="shopping_mall",lo=None,hi=None,day=tomorrow)
    books=raw_place(4,"測試書店",typ="book_store",lo=500,hi=1000,day=tomorrow)
    replacement=raw_place(5,"測試韓料理",typ="korean_restaurant",lo=100,hi=170,day=tomorrow)
    raw_by_id={x["id"]:x for x in (lunch,dinner,mall,books)}
    def details(url,**kw):return SimpleNamespace(status_code=200,json=lambda:raw_by_id[url.rsplit("/",1)[1]])
    fake=Fake([places(),places("室內休閒"),final([]),places(),places("室內休閒"),final([])])
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:fake)}),patch("google_places.httpx.post",side_effect=[fake_http([lunch]),fake_http([dinner]),fake_http([mall,books]),fake_http([replacement]),fake_http([dinner]),fake_http([mall,books])]) as google,patch("google_places.httpx.get",side_effect=details),patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"}):
        a=init();widget(a.selectbox,"行政區").set_value("文山區");a.date_input[0].set_value(tomorrow);widget(a.time_input,"開始").set_value(time(11));widget(a.time_input,"結束").set_value(time(21));widget(a.selectbox,"行程內容").set_value("餐飲與休閒");a.multiselect[0].set_value(["商圈百貨與書店"]);widget(a.checkbox,"設定獨立休閒預算（不含餐費）").check();widget(a.number_input,"每人整趟休閒預算 NT$").set_value(250);widget(a.checkbox,"找不到合適地點時，可搜尋鄰近行政區（交通需另確認）").uncheck();widget(a.text_area,"額外需求（選填）").set_value("午餐義大利麵，晚餐日式料理");widget(a.button,"開始規劃").click().run(timeout=20)
        self.assertFalse(a.exception)
        old=a.session_state["active_answer"]["result"]["itinerary"];self.assertEqual(len(old),4,(a.session_state["active_request"],a.session_state["active_answer"]["result"]));old_count=a.session_state["plan_requests"]
        self.assertEqual(a.session_state["active_request"]["leisure_budget"],250)
        self.assertEqual(a.session_state["active_request"]["allow_nearby"],False)
        self.assertTrue(a.get("download_button"))
        widget(a.text_input,"想更換哪一餐？").set_value("午餐");widget(a.button,"只更新這一餐").click().run(timeout=20)
        self.assertFalse(a.exception);self.assertEqual(a.session_state["plan_requests"],old_count);self.assertEqual(a.session_state["active_answer"]["result"]["itinerary"],old)
        # All three entry points share the default 20-request session cap.
        for count in (20,100):
            a.session_state["plan_requests"]=count;a.run();self.assertTrue(all(widget(a.button,label).disabled for label in ("開始規劃","更新我的行程","只更新這一餐")));self.assertEqual(google.call_count,3)
        a.session_state["plan_requests"]=19;a.run();old_count=19
        widget(a.text_input,"想更換哪一餐？").set_value("我午餐想吃韓式料理");self.assertFalse(widget(a.button,"只更新這一餐").disabled);widget(a.button,"只更新這一餐").click().run(timeout=20)
        self.assertFalse(a.exception);new=a.session_state["active_answer"]["result"]["itinerary"]
        self.assertEqual(len(new),4);self.assertNotEqual(new[0]["place_id"],old[0]["place_id"]);self.assertEqual(new[1:],old[1:]);self.assertEqual(a.session_state["active_request"]["meal_preferences"]["午餐"],["韓式料理"])
        self.assertTrue(any("其他 3 個停留點" in x.value for x in a.success));self.assertEqual(google.call_count,4)
        self.assertEqual(a.session_state["plan_requests"],old_count+1);self.assertTrue(all(widget(a.button,label).disabled for label in ("開始規劃","更新我的行程","只更新這一餐")))
 def test_configurable_session_limit_invalid_and_unauthorized_not_charged(self):
    fake=Fake([places(),final([item()])])
    with patch.dict(os.environ,ENV|{"SESSION_PLAN_LIMIT":"1"}),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:fake)}):
        a=init();a.radio[0].set_value("demo").run();widget(a.time_input,"開始").set_value(time(20));widget(a.time_input,"結束").set_value(time(19));widget(a.button,"開始規劃").click().run()
        self.assertFalse(a.exception);self.assertEqual(a.session_state["plan_requests"],0);self.assertFalse(fake.requests);self.assertTrue(any("時間區間無效" in x.value for x in a.warning))
        widget(a.time_input,"開始").set_value(time(18));widget(a.time_input,"結束").set_value(time(21));self.assertFalse(widget(a.button,"開始規劃").disabled);widget(a.button,"開始規劃").click().run()
        self.assertFalse(a.exception);self.assertEqual(a.session_state["plan_requests"],1);self.assertEqual(len(fake.requests),2)
        self.assertTrue(widget(a.button,"開始規劃").disabled);self.assertTrue(widget(a.button,"更新我的行程").disabled)
        a.session_state["plan_requests"]=0;a.run();self.assertFalse(widget(a.button,"更新我的行程").disabled)
        a.text_input[0].set_value("").run();self.assertTrue(widget(a.button,"開始規劃").disabled);self.assertTrue(widget(a.button,"更新我的行程").disabled)
        self.assertEqual(a.session_state["plan_requests"],0);self.assertEqual(len(fake.requests),2)

 def test_default_limit_twenty_when_unconfigured(self):
    fake=Fake([])
    with patch.dict(os.environ,ENV|{"SESSION_PLAN_LIMIT":""}),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:fake)}):
        a=init();a.session_state["plan_requests"]=19;a.run();self.assertFalse(widget(a.button,"開始規劃").disabled)
        a.session_state["plan_requests"]=20;a.run();self.assertTrue(widget(a.button,"開始規劃").disabled)
        self.assertEqual(a.session_state["plan_requests"],20);self.assertFalse(fake.requests)

 def test_other_event_merges_new_cuisine_and_failed_replan_retains_result(self):
    import copy
    from agent import run_agent
    from test_agent import req
    base=run_agent(Fake([places(),final([item()])]),"fake-model",req(),dataset="demo")
    base["dataset"]="live"
    calls=[]
    def simulated(*args,**kwargs):
        q=args[2];calls.append(copy.deepcopy(q)); out=copy.deepcopy(base)
        if q.get("event")=="下雨":out["result"].update(outcome="search_error",status="insufficient",itinerary=[])
        return out
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:object())}),patch("agent.run_agent",side_effect=simulated):
        a=init();tomorrow=datetime.now(TAIPEI).date()+timedelta(days=1);a.date_input[0].set_value(tomorrow);widget(a.time_input,"開始").set_value(time(11));widget(a.time_input,"結束").set_value(time(21));widget(a.text_area,"額外需求（選填）").set_value("午餐義大利麵，晚餐日式料理");widget(a.button,"開始規劃").click().run()
        self.assertFalse(a.exception);self.assertEqual(len(calls),1)
        widget(a.radio,"發生什麼變動？").set_value("其他變動").run();widget(a.text_area,"你想怎麼改？").set_value("晚餐想吃韓式料理");widget(a.button,"更新我的行程").click().run()
        self.assertFalse(a.exception);self.assertEqual(calls[-1]["meal_preferences"],{"午餐":["義大利麵"],"晚餐":["韓式料理"]})
        prior=copy.deepcopy(a.session_state["active_answer"])
        widget(a.radio,"發生什麼變動？").set_value("下雨").run();widget(a.button,"更新我的行程").click().run()
        self.assertFalse(a.exception);self.assertTrue(calls[-1]["rain_active"]);self.assertEqual(a.session_state["active_answer"],prior);self.assertTrue(any("原畫面保留" in x.value for x in a.warning))
        widget(a.radio,"發生什麼變動？").set_value("時間調整").run();widget(a.time_input,"新開始時間").set_value(time(13));widget(a.time_input,"新結束時間").set_value(time(22));widget(a.button,"更新我的行程").click().run()
        self.assertFalse(a.exception);self.assertEqual(calls[-1]["start_time"],"13:00");self.assertEqual(calls[-1]["end_time"],"22:00")
