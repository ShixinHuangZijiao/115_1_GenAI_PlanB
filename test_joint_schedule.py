"""Regression for daytime meal loss under many same-quality leisure candidates."""
import os,sys,unittest
from datetime import datetime,timedelta,time
from types import SimpleNamespace
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from tools import TAIPEI
from test_live import request,search_response
from test_google_places import raw_place,fake_http,FAKE_KEY
from test_agent import Fake,places,final,response,call
from agent import run_agent,empty
from google_places import normalize
from day_plan import build,coverage,candidate_count
from test_ui_audit import ENV,widget,init


def fixture():
    q=request(district="中正區",start_time="13:00",end_time="21:00",people=2,budget_per_person=400,plan_type="餐飲與休閒",adaptive_search=True,allow_nearby=True,leisure_types=["商圈百貨與書店"],leisure_spending="不限",leisure_budget=500)
    def r(i,name,typ,lo,hi,start,end):
        p=raw_place(i,name,typ=typ,lo=lo,hi=hi,address=f"臺北市中正區虛構測試路{i}號")
        w=p["currentOpeningHours"]["periods"][0]
        for k,t in (("open",start),("close",end)):
            w[k]["hour"],w[k]["minute"]=map(int,t.split(":"))
        return p
    lunch=r(1,"測試午餐","restaurant",200,200,"11:00","14:30")
    dinner=r(2,"測試晚餐","restaurant",200,200,"17:00","20:00")
    leisure=[r(10+i,f"測試書店{i}","book_store",None,None,"11:00","21:00") for i in range(9)]
    return q,lunch,dinner,leisure,r

def model_outputs():
    def p(cat):return response(call("search_places",dict(district="中正區",category=cat,budget_per_person=400,indoor_only=True,exclude_ids=[])))
    return [p("餐飲"),p("室內休閒"),final([])]

class JointSchedule(unittest.TestCase):
 def setUp(self):
    p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
 def test_exact_shape_preserves_dinner_with_nine_browse_variants(self):
    q,l,d,s,r=fixture();decoys=[r(30+i,f"較貴候選{i}","restaurant",250,250,"11:00","21:00") for i in range(17)];rows=[normalize(x,q,["中正區"],"餐飲" if x in (l,d) or x in decoys else "休閒") for x in [l,d,*s,*decoys]];ev={x["id"]:x for x in rows}
    self.assertTrue(candidate_count(q,"餐飲",rows[:2]))
    result,_=build(q,ev,None,empty("test"),None)
    self.assertEqual(len(result["itinerary"]),4,result)
    self.assertEqual(coverage(q,result["itinerary"],ev),([],[]))
    food=[x for x in result["itinerary"] if ev[x["place_id"]]["category"]=="餐飲"]
    self.assertEqual(sum(x["estimated_cost_per_person"] for x in food),400);self.assertLessEqual(food[-1]["end"],"20:00")
    limited,_=build(q|{"budget_per_person":350},ev,None,empty("limited"),None)
    self.assertLessEqual(sum(x["estimated_cost_per_person"] for x in limited["itinerary"] if ev[x["place_id"]]["category"]=="餐飲"),350)
    self.assertTrue(any(x in ("午餐","晚餐") for x in coverage(q,limited["itinerary"],ev)[0]))
 def test_agent_split_unrestricted_meals_and_full_schedule(self):
    q,l,d,s,_=fixture();f=Fake(model_outputs())
    with patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([d]),fake_http(s)]) as http:
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(http.call_count,3);self.assertIn("午餐",http.call_args_list[0].kwargs["json"]["textQuery"]);self.assertIn("晚餐",http.call_args_list[1].kwargs["json"]["textQuery"])
    self.assertEqual(len(a["result"]["itinerary"]),4,a["result"]);self.assertEqual(a["result"]["missing_components"],[]);self.assertEqual(a["web_actions"],0)
    self.assertTrue(all(x["displayName"]["text"] not in str(f.requests) for x in [l,d,*s]))
 def test_different_hours_allow_dinner_before_last_leisure(self):
    q,l,d,s,r=fixture();d=r(2,"早關門晚餐","restaurant",200,200,"17:00","18:00")
    leisure=[r(3,"下午書店","book_store",None,None,"14:00","17:00"),r(4,"晚間商場","shopping_mall",None,None,"18:00","21:00")]
    rows=[normalize(x,q,["中正區"],"餐飲" if x in (l,d) else "休閒") for x in [l,d,*leisure]];ev={x["id"]:x for x in rows}
    result,_=build(q,ev,None,empty("test"),None)
    self.assertEqual(len(result["itinerary"]),4,result);self.assertEqual(coverage(q,result["itinerary"],ev),([],[]));self.assertEqual(result["itinerary"][2]["place_id"],rows[1]["id"])
 def test_joint_preflight_triggers_targeted_query_when_independent_counts_pass(self):
    q,l,d,s,r=fixture();l=r(1,"極短午餐","restaurant",200,200,"13:00","13:45");d=r(2,"極短晚餐","restaurant",200,200,"17:00","17:45")
    bad=[r(3,"極短書店","book_store",None,None,"13:15","14:15"),r(4,"極短商場","shopping_mall",None,None,"17:15","18:00")]
    good=[r(5,"下午新場館","book_store",None,None,"14:00","16:45"),r(6,"晚間新商場","shopping_mall",None,None,"18:00","21:00")]
    f=Fake(model_outputs())
    with patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([d]),fake_http(bad),fake_http(good)]) as http:
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(http.call_count,4);self.assertTrue(any(t["arguments"].get("stage")=="joint_slot_retry" for t in a["trace"]));self.assertEqual(a["result"]["missing_components"],[]);self.assertEqual(len(a["result"]["itinerary"]),4,a["result"])
 def test_joint_slot_nearby_fallback_stays_bounded_and_labels_scope(self):
    q,l,d,s,r=fixture();l=r(1,"極短午餐","restaurant",200,200,"13:00","13:45");d=r(2,"極短晚餐","restaurant",200,200,"17:00","17:45")
    bad=[r(3,"極短書店","book_store",None,None,"13:15","14:15"),r(4,"極短商場","shopping_mall",None,None,"17:15","18:00")]
    good=[r(5,"鄰區下午新場館","book_store",None,None,"14:15","16:30"),r(6,"鄰區晚間新商場","shopping_mall",None,None,"18:15","21:00")]
    for i,p in enumerate(good):p["formattedAddress"]=f"臺北市大安區虛構路{i+1}號"
    f=Fake([*model_outputs()[:2],search_response([]),model_outputs()[-1]])
    with patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([d]),fake_http(bad),fake_http(bad),fake_http(good)]) as http:
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(http.call_count,5);self.assertTrue(any(t["arguments"].get("stage")=="joint_slot_nearby" for t in a["trace"]));self.assertEqual(a["result"]["missing_components"],[]);self.assertIn("大安區",a["result"]["cross_districts"])
 def test_streamlit_actual_form_conditions(self):
    q,l,d,s,_=fixture();fake=Fake(model_outputs())
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:fake)}),patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([d]),fake_http(s)]):
        a=init();widget(a.selectbox,"行政區").set_value("中正區");a.date_input[0].set_value(datetime.now(TAIPEI).date()+timedelta(days=1));widget(a.time_input,"開始").set_value(time(13));widget(a.time_input,"結束").set_value(time(21));widget(a.selectbox,"行程內容").set_value("餐飲與休閒");a.multiselect[0].set_value(["商圈百貨與書店"]);widget(a.checkbox,"設定獨立休閒預算（不含餐費）").check();widget(a.number_input,"每人整趟休閒預算 NT$").set_value(500);widget(a.button,"開始規劃").click().run(timeout=30)
    self.assertFalse(a.exception);result=a.session_state["active_answer"]["result"];self.assertEqual(len(result["itinerary"]),4,result);self.assertEqual(result["missing_components"],[]);self.assertEqual(a.session_state["active_request"]["start_time"],"13:00")
