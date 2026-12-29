"""Taiwan rolling calendar across 2026/2027 using actual Streamlit widgets; offline only."""
import os,sys,unittest
from datetime import date,datetime,time,timedelta,timezone
from types import SimpleNamespace
from unittest.mock import patch,MagicMock
from tools import TAIPEI,planning_date_bounds
from agent import validate_request,run_agent
from test_agent import req as request
from test_agent import Fake,places,final
from test_google_places import raw_place,fake_http
from test_ui_audit import ENV,init,widget
from live_data import live_weather

FIXED=datetime(2026,12,29,23,52,tzinfo=TAIPEI)
class FrozenDateTime(datetime):
 @classmethod
 def now(cls,tz=None):return FIXED.astimezone(tz) if tz else FIXED.replace(tzinfo=None)

def fixed_bounds(dataset,now=None):return planning_date_bounds(dataset,now or FIXED)

class CalendarTests(unittest.TestCase):
 def test_taiwan_bounds_and_backend_year_rollover(self):
    self.assertEqual(planning_date_bounds("live",FIXED),(date(2026,12,29),date(2027,1,5)))
    # UTC Dec31 16:01 is already Jan1 in Taiwan.
    self.assertEqual(planning_date_bounds("live",datetime(2026,12,31,16,1,tzinfo=timezone.utc)),(date(2027,1,1),date(2027,1,8)))
    with patch("agent.datetime",FrozenDateTime):
        for d in ("2027-01-01","2027-01-02","2027-01-05"):
            self.assertEqual(validate_request(request(date=d),"live")["date"],d)
        for d in ("2026-12-28","2027-01-06"):
            with self.assertRaisesRegex(ValueError,"日期超出範圍"):
                validate_request(request(date=d),"live")
        self.assertRaisesRegex(ValueError,"行程已結束",validate_request,request(date="2026-12-29"),"live")
        self.assertRaisesRegex(ValueError,"日期超出範圍",validate_request,request(date="2027-01-01"),"real")
        self.assertRaisesRegex(ValueError,"日期超出範圍",validate_request,request(date="2027-01-01"),"demo")
 def test_actual_streamlit_calendar_and_entered_times_survive_cross_year(self):
    # The actual date_input proto drives browser min/max; AppTest edits same widget and submits.
    f=Fake([places(),final([])])
    raw=raw_place(day=date(2027,1,1))
    with patch.dict(os.environ,ENV),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw:f)}),patch("tools.planning_date_bounds",side_effect=fixed_bounds),patch("agent.datetime",FrozenDateTime),patch("google_places.datetime",FrozenDateTime),patch("google_places.httpx.post",return_value=fake_http([raw])) as google:
        app=init();d=app.date_input[0]
        self.assertEqual(d.proto.min,"2026-12-29");self.assertEqual(d.proto.max,"2027-01-05")
        widget(app.selectbox,"行政區").set_value("文山區");widget(app.time_input,"開始").set_value(time(13,15));widget(app.time_input,"結束").set_value(time(17,45));d.set_value(date(2027,1,1)).run()
        self.assertEqual(app.date_input[0].value,date(2027,1,1));self.assertEqual(widget(app.time_input,"開始").value,time(13,15));self.assertEqual(widget(app.time_input,"結束").value,time(17,45))
        widget(app.button,"開始規劃").click().run(timeout=20)
        self.assertFalse(app.exception);q=app.session_state["active_request"];self.assertEqual(q["date"],"2027-01-01");self.assertEqual((q["start_time"],q["end_time"]),("13:15","17:45"));self.assertEqual(google.call_count,1)
        self.assertTrue(app.session_state["active_answer"]["result"]["itinerary"])
        # The same calendar can select another future date without resetting input hours.
        app.date_input[0].set_value(date(2027,1,5)).run()
        self.assertEqual(app.date_input[0].value,date(2027,1,5));self.assertEqual(widget(app.time_input,"開始").value,time(13,15));self.assertEqual(widget(app.time_input,"結束").value,time(17,45))
        self.assertTrue(any("2027-01-05" in x.value and "未來 7 天" in x.value for x in app.caption))
        self.assertEqual(len(f.requests),2)
    # Widget min/max is checked above; backend also prevents bypass attempts.
 def test_out_of_window_no_model_or_retrieval_and_clear_reason(self):
    f=Fake([])
    with patch("agent.datetime",FrozenDateTime),patch("google_places.httpx.post") as google:
        for d in ("2026-12-28","2027-01-06"):
            r=run_agent(f,"mock",request(date=d),dataset="live",round_budget=14,google_places_key="fake")
            self.assertEqual(r["model_calls"],0);self.assertIn("2026-12-29 至 2027-01-05",r["result"]["stop_reason"])
    google.assert_not_called();self.assertFalse(f.requests)
 def test_extended_weather_requests_next_midnight_and_unknown_without_coverage(self):
    client=MagicMock();client.__enter__.return_value=client;client.get.return_value.json.return_value={"hourly":{"time":["2027-01-06T00:00"],"precipitation_probability":[20],"weather_code":[0]}}
    with patch("live_data.httpx.Client",return_value=client):
        result=live_weather("文山區","2027-01-05","23:30",now=FIXED)
        self.assertEqual(result["status"],"ok");self.assertEqual(client.get.call_args.kwargs["params"]["forecast_days"],9)
        self.assertEqual(live_weather("文山區","2027-01-04","12:00",now=FIXED)["status"],"unknown")
        client.get.reset_mock();self.assertEqual(live_weather("文山區","2027-01-06","12:00",now=FIXED)["status"],"unknown");client.get.assert_not_called()
