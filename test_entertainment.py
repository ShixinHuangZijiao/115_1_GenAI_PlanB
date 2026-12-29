"""Late-night entertainment: tariff and session evidence, independent fallback and real form smoke."""
import os,sys,unittest
from datetime import datetime,timedelta,time
from types import SimpleNamespace
from unittest.mock import patch
from test_live import request,venue,search_response,SOURCES
from test_google_places import raw_place,fake_http,FAKE_KEY
from test_joint_schedule import model_outputs
from test_agent import Fake
from test_ui_audit import ENV,init,widget
from tools import TAIPEI
from agent import run_agent,normal_open
from live_data import parse_results,parse_json_output
from leisure import constraint_reason
from google_places import normalize


def fixture():
    q=request(district="中正區",start_time="12:15",end_time="23:45",people=2,budget_per_person=1000,plan_type="餐飲與休閒",adaptive_search=True,allow_nearby=True,leisure_types=["其他室內娛樂"],leisure_spending="不限",leisure_budget=500)
    day=q["date"]
    def gp(i,name,typ,lo=None,hi=None):
        p=raw_place(i,name,typ=typ,lo=lo,hi=hi,address=f"臺北市中正區虛構路{i}號")
        w=p["currentOpeningHours"]["periods"][0];w["close"]["hour"]=23;w["close"]["minute"]=45
        return p
    lunch=gp(1,"合成午餐","restaurant",200,200);dinner=gp(2,"合成晚餐","restaurant",200,200)
    unknown=[gp(3,"合成影城","movie_theater"),gp(4,"合成VR娛樂","amusement_center"),gp(5,"合成購物中心","shopping_mall",0,0)]
    cinema=venue(name="合成電影影城",address="臺北市中正區虛構路10號",category="室內休閒",indoor=True,price=320,price_evidence="每人全票320元，普通影廳票價",type_source_url="https://example.org/venue",type_evidence="合成電影影城為電影院",fee_unit="per_person_ticket",fee_rate=320,fee_extra=0,activity_minutes=120,session_date=day,session_start="15:00",session_end="17:00",session_source_url="https://example.org/hours",session_evidence=f"{day} 場次15:00，片長120分鐘，17:00結束")
    games=venue(name="合成桌遊店",address="臺北市中正區虛構路11號",category="室內休閒",indoor=True,price=180,price_evidence="每人每小時60元，依整小時收費",type_source_url="https://example.org/venue",type_evidence="合成桌遊店提供桌遊體驗",fee_unit="per_person_hour",fee_rate=60,fee_extra=0,activity_minutes=180,hours_evidence="週三20:00–24:00",windows=[{"start":"20:00","end":"24:00","last_entry":"23:00"}])
    return q,lunch,dinner,unknown,cinema,games

class EntertainmentTest(unittest.TestCase):
 def setUp(self):
    p=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"});p.start();self.addCleanup(p.stop)
 def test_activity_rates_and_screening_require_real_evidence(self):
    q,l,d,u,c,g=fixture();rows,_=parse_results({"places":[c,g]},SOURCES,q,"stamp")
    self.assertEqual([p["price_max"] for p in rows],[320,180]);self.assertTrue(all(p["activity_fee_verified"] for p in rows))
    self.assertTrue(normal_open(rows[0],q["date"],"15:00","17:00"));self.assertFalse(normal_open(rows[0],q["date"],"15:15","17:00"));self.assertFalse(normal_open(rows[1],q["date"],"20:00","23:45"))
    for bad in (g|{"price":60},g|{"price_evidence":"每人60元起價"},g|{"fee_rate":50},g|{"price_evidence":"每小時60元，計費單位未知"}):
        rows,_=parse_results({"places":[bad]},SOURCES,q,"stamp");self.assertIsNone(rows[0]["price_max"])
        self.assertIn("未查到",constraint_reason(rows[0],q))
    rows,_=parse_results({"places":[c|{"session_evidence":"場次15:00，120分鐘"}]},SOURCES,q,"stamp")
    self.assertTrue(rows[0]["activity_session_unknown"]);self.assertFalse(rows[0]["schedule_windows"]);self.assertIn("場次",constraint_reason(rows[0],q))
 def test_unknown_and_over_budget_are_distinct_and_retail_excluded(self):
    q,l,d,u,c,g=fixture()
    for raw in u[:2]:
        p=normalize(raw,q,["中正區"],"休閒");self.assertIn("未查到",constraint_reason(p,q))
    p=normalize(u[2],q,["中正區"],"休閒");self.assertIn("活動類型",constraint_reason(p,q))
    p=normalize(raw_place(9,"有消費範圍的影城",typ="movie_theater",lo=200,hi=300,address="臺北市中正區虛構路9號"),q,["中正區"],"休閒");self.assertIn("不是實際票價",constraint_reason(p,q))
    rows,_=parse_results({"places":[g|{"price":600,"fee_rate":200,"price_evidence":"每人每小時200元"}]},SOURCES,q,"stamp");self.assertIn("超過",constraint_reason(rows[0],q))
 def test_late_night_exact_request_agent_uses_independent_activity_tariffs(self):
    q,l,d,u,c,g=fixture();f=Fake([*model_outputs()[:2],search_response([c]),search_response([g]),model_outputs()[-1]])
    with patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([d]),fake_http(u),fake_http(u),fake_http(u)]) as http:
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertEqual(http.call_count,5);queries=[x.kwargs["json"]["textQuery"] for x in http.call_args_list]
    self.assertIn("影城",queries[2]);self.assertIn("桌遊店",queries[3]);self.assertIn("23:45",queries[3]);self.assertIn("每人活動費率",queries[3])
    self.assertEqual(a["result"]["missing_components"],[],a["result"]);rows=a["result"]["itinerary"];self.assertEqual(len(rows),4,a["result"])
    self.assertEqual(sum(x["estimated_cost_per_person"] for x in rows),900);self.assertEqual(rows[1]["start"],"15:00");self.assertGreaterEqual(rows[-1]["end"],"22:45")
    self.assertIn("不得回傳商場",f.requests[2]["input"]);self.assertIn("活動時間",f.requests[3]["input"])
    self.assertNotIn(u[0]["displayName"]["text"],str(f.requests))
 def test_impossible_tariffs_do_not_invent_leisure(self):
    q,l,d,u,c,g=fixture();f=Fake([*model_outputs()[:2],search_response([]),search_response([]),search_response([]),search_response([]),model_outputs()[-1]])
    with patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([d]),fake_http(u),fake_http(u),fake_http(u),fake_http(u)]) as http:
        a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    self.assertLessEqual(http.call_count,6);self.assertLessEqual(a["model_calls"],14);self.assertEqual(len(a["result"]["itinerary"]),2,a["result"])
    self.assertTrue(any("休閒" in x for x in a["result"]["missing_components"]));self.assertEqual(a["result"]["outcome"],"partial")
 def test_parser_recovers_complete_json_after_prose_but_not_truncated(self):
    self.assertEqual(parse_json_output('備註 {非JSON} 後面 {"places":[],"parking":[]}'),{"places":[],"parking":[]})
    with self.assertRaises(ValueError):parse_json_output('{"places":[{"name":"不完整"}')
 def test_streamlit_full_realistic_synthetic_form(self):
    q,l,d,u,c,g=fixture();f=Fake([*model_outputs()[:2],search_response([c]),search_response([g]),model_outputs()[-1]])
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}),patch("google_places.httpx.post",side_effect=[fake_http([l]),fake_http([d]),fake_http(u),fake_http(u),fake_http(u)]):
        a=init();widget(a.selectbox,"行政區").set_value("中正區");a.date_input[0].set_value(datetime.now(TAIPEI).date()+timedelta(days=1));widget(a.time_input,"開始").set_value(time(12,15));widget(a.time_input,"結束").set_value(time(23,45));widget(a.number_input,"每人餐費上限 NT$").set_value(1000);widget(a.selectbox,"行程內容").set_value("餐飲與休閒");a.multiselect[0].set_value(["其他室內娛樂"]);widget(a.checkbox,"設定獨立休閒預算（不含餐費）").check();widget(a.number_input,"每人整趟休閒預算 NT$").set_value(500);widget(a.button,"開始規劃").click().run(timeout=30)
    self.assertFalse(a.exception);self.assertEqual(a.session_state["active_answer"]["result"]["missing_components"],[]);self.assertEqual(len(a.session_state["active_answer"]["result"]["itinerary"]),4)
