"""Short explicit dinner, conditional outdoor preference and honest free-time coverage."""
import os,sys,unittest
from datetime import datetime,time,timedelta
from types import SimpleNamespace
from unittest.mock import patch
from tools import TAIPEI
from day_plan import slots,coverage,build,indoor_required,meal_in_required_window,requested_free_windows
from agent import empty
from test_agent import Fake,call,response,places,final,item
from test_live import request,venue,parking,search_response,parse_results,SOURCES
from test_google_places import raw_place,fake_http
from test_ui_audit import ENV,init,widget

NOTES="下午想在戶外散步，請先查天氣，若下雨則安排室內休閒，再安排晚餐；開車需要符合停車預算。"

def params(**kw):return request(adaptive_search=True,allow_nearby=False,district="新店區",start_time="14:00",end_time="19:00",plan_type="餐飲與休閒",transport="汽車",budget_per_person=600,parking_budget=150,notes=NOTES)|kw

def forecast(q,rain):return {"status":"ok","source_ids":["test-weather"],"rain":rain,"precipitation_probability":80 if rain else 10,"start":q["date"]+"T14:00:00+08:00","end":q["date"]+"T19:00:00+08:00"}

def evidence(q):
    addr="新北市新店區測試路"
    return {str(i):p for i,p in enumerate([
      dict(id="0",name="測試餐廳",address=addr+"1號",category="餐飲",price_min=200,price_max=200,indoor=True,source_ids=["餐"],source_kind="live_web",schedule_date=q["date"],schedule_windows=[["14:00","19:00","18:30"]],district=q["district"]),
      dict(id="1",name="測試室內館",address=addr+"2號",category="室內休閒",price_min=0,price_max=0,indoor=True,source_ids=["內"],source_kind="live_web",schedule_date=q["date"],schedule_windows=[["14:00","19:00","18:30"]],district=q["district"]),
      dict(id="2",name="測試戶外園",address=addr+"3號",category="戶外休閒",price_min=0,price_max=0,indoor=False,source_ids=["外"],source_kind="live_web",schedule_date=q["date"],schedule_windows=[["14:00","19:00","18:30"]],district=q["district"]),
      dict(id="3",name="測試停車場",district=q["district"],source_kind="live_web",source_ids=["停"],estimated_total_fee=100),
    ])}

class ExplicitSlotsTests(unittest.TestCase):
 def test_short_requested_dinner_not_generic_afternoon_meal(self):
    q=params();targets=slots(q)
    self.assertEqual([x[0] for x in targets],["休閒第 1 站","晚餐"])
    self.assertEqual(next(x for x in targets if x[0]=="晚餐")[2:4],(17*60,19*60))
    self.assertFalse(meal_in_required_window(q,"15:15","16:15"));self.assertTrue(meal_in_required_window(q,"17:15","18:45"))
    bad=[item("1",0,"14:00","15:00"),item("0",200,"15:15","16:15")]
    self.assertEqual(coverage(q,bad,evidence(q)),(["晚餐"],[("16:15","19:00")]))
 def test_short_explicit_dinner_unavailable_not_silently_generic(self):
    q=params(end_time="16:00")
    self.assertIn("晚餐",[x[0] for x in slots(q)])
    self.assertFalse(meal_in_required_window(q,"14:00","15:30"));self.assertIn("晚餐",coverage(q,[item("0",200,"14:00","15:30")],evidence(q))[0])
    self.assertEqual(slots(params(notes="自由逛逛",start_time="18:00",end_time="21:00")),[])
 def test_conditional_indoor_and_verified_weather_order(self):
    q=params();ev=evidence(q)
    self.assertFalse(indoor_required(q));self.assertFalse(indoor_required(q|{"notes":"戶外散步，若下雨，則安排室內"}));self.assertTrue(indoor_required(q|{"event":"下雨"}));self.assertTrue(indoor_required(q|{"notes":"只想待在室內"}))
    for rain,place_id in ((True,"1"),(False,"2")):
        result,_=build(q,ev,forecast(q,rain),empty("test"),None)
        self.assertEqual(result["status"],"planned",result);self.assertEqual(result["itinerary"][0]["place_id"],place_id,result)
        self.assertGreaterEqual(result["itinerary"][-1]["start"],"17:00");self.assertEqual(result["parking"]["estimated_total_fee"],100)
        self.assertEqual(coverage(q,result["itinerary"],ev),([],[]));self.assertEqual(sum(x["estimated_cost_per_person"] for x in result["itinerary"]),200)
 def test_explicit_order_and_intentional_free_time(self):
    q=params(start_time="17:00",end_time="21:00",notes="先逛室內休閒再安排晚餐")
    wrong=[item("0",200,"17:00","18:00"),item("1",0,"18:15","19:15")]
    self.assertIn("休閒第 1 站",coverage(q,wrong,evidence(q))[0])
    q=params(notes=NOTES+" 15:00–17:00自由活動。")
    self.assertEqual(requested_free_windows(q),[(900,1020)])
    rows=[item("1",0,"14:00","15:00"),item("0",200,"17:00","18:30")]
    self.assertEqual(coverage(q,rows,evidence(q)),([],[]))
    self.assertEqual(requested_free_windows(params(notes="留一些自由時間")),[])
 def test_streamlit_actual_request_repaired_dinner_and_parking(self):
    q=params();day=datetime.fromisoformat(q["date"]).date()
    addr="新北市新店區測試路"
    p=raw_place(1,"測試室內館",typ="museum",lo=0,hi=0,day=day,address=addr+"2號")
    m=raw_place(2,"測試餐廳",typ="restaurant",lo=150,hi=200,day=day,address=addr+"1號")
    f=Fake([response(call("get_weather",dict(district="新店區",date=q["date"],time="14:30"))),places("室內休閒",district="新店區"),places(district="新店區",budget=600),response(call("search_parking",dict(district="新店區",start_time="14:00",end_time="19:00",max_total_fee=150))),search_response(parking=[parking(address=addr+"3號")]),final([])])
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}),patch("live_data.live_weather",return_value=forecast(q,True)),patch("google_places.httpx.post",side_effect=[fake_http([p]),fake_http([m])]),patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"}):
        a=init();widget(a.selectbox,"行政區").set_value("新店區");a.date_input[0].set_value(day);widget(a.time_input,"開始").set_value(time(14));widget(a.time_input,"結束").set_value(time(19));widget(a.number_input,"每人餐費上限 NT$").set_value(600);widget(a.number_input,"停車總費用上限 NT$").set_value(150);widget(a.selectbox,"交通").set_value("汽車");widget(a.selectbox,"行程內容").set_value("餐飲與休閒");widget(a.checkbox,"找不到合適地點時，可搜尋鄰近行政區（交通需另確認）").uncheck();widget(a.text_area,"額外需求（選填）").set_value(NOTES);widget(a.button,"開始規劃").click().run(timeout=20)
        self.assertFalse(a.exception);r=a.session_state["active_answer"]["result"];self.assertEqual(r["required_time_slots"],["休閒第 1 站","晚餐"]);self.assertEqual(r["missing_components"],[],r);self.assertGreaterEqual(r["itinerary"][-1]["start"],"17:00");self.assertEqual(r["parking"]["estimated_total_fee"],100)
