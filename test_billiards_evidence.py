"""Paid billiards evidence: exact tariff scope, duration and independent source, no live API."""
import unittest
from unittest.mock import patch
from test_live import request,venue,SOURCES,search_response
from test_agent import Fake,places,final
from test_google_places import raw_place,FAKE_KEY,fake_http
from live_data import parse_results,fetch_public_web,candidate_fits
from google_places import normalize
from leisure import constraint_reason
from official_live import daan_billiards_rows,discover_official,DAAN_BILLIARDS
from agent import run_agent

class BilliardsTests(unittest.TestCase):
 def q(self,**kw):return request(district="中正區",start_time="18:00",end_time="21:00",people=2,plan_type="休閒",leisure_types=["撞球"],leisure_spending="付費活動",leisure_budget=500,allow_nearby=True,adaptive_search=True)|kw
 def row(self,q,**kw):
    raw=venue(name="合成撞球館",address="臺北市中正區測試路8號",category="室內休閒",date=q["date"],type_source_url="https://example.org/venue",type_evidence="合成撞球館提供撞球活動",price_source_url="https://example.org/menu",price=300,price_evidence="收費標準 每桌每小時200元，無低消",hours_evidence="每日18:00–22:00",windows=[{"start":"18:00","end":"22:00","last_entry":"22:00"}],fee_unit="per_table_hour",fee_rate=200,fee_extra=0,fee_scope="all_days",activity_minutes=180)|kw
    p,_=parse_results({"places":[raw]},SOURCES,q,"stamp");return p[0]
 def test_table_hour_budget_and_duration_not_model_guess(self):
    q=self.q();p=self.row(q,price=1)
    self.assertEqual(p["price_max"],300);self.assertEqual(p["activity_minutes"],180);self.assertTrue(p["activity_fee_verified"]);self.assertTrue(candidate_fits(p,q));self.assertTrue(p["regular_hours_only"])
    self.assertFalse(candidate_fits(p,q|{"leisure_budget":299}))
    for bad in ({"fee_scope":None},{"price_evidence":"平日每桌每小時200元"},{"price_evidence":"每小時200元收費標準"},{"activity_minutes":181},{"price_evidence":"收費標準每桌每小時200元，低消另計"},{"hours_evidence":"營業時段不詳"},{"price_source_url":"https://missing.example"}):
        self.assertFalse(candidate_fits(self.row(q,**bad),q),bad)
    self.assertFalse(candidate_fits(self.row(q|{"people":3}),q|{"people":3}))
 def test_minute_tariff_date_requires_explicit_scope(self):
    q=self.q();d=q["date"]
    p=self.row(q,price_evidence=d+" 每桌每分鐘4.5元，無低消",fee_unit="per_table_minute",fee_rate=4.5,fee_scope="date",fee_date=d)
    self.assertEqual(p["price_max"],405);self.assertTrue(candidate_fits(p,q))
    self.assertFalse(candidate_fits(self.row(q,price_evidence="平日每桌每分鐘4.5元",fee_unit="per_table_minute",fee_rate=4.5,fee_scope="date",fee_date=d),q))
 def test_google_price_range_not_actual_billiards_fee(self):
    q=self.q();g=normalize(raw_place(name="合成撞球",typ="amusement_center",lo=100,hi=300,address="臺北市中正區虛構路8號"),q,["中正區"],"休閒")
    self.assertIn("撞球費率",constraint_reason(g,q));self.assertFalse(candidate_fits(g,q))
 def test_official_direct_parse_and_nearby_permission(self):
    q=self.q(date="2026-12-31");text="撞球室1-3 Billiard Room 1-3 開放時間 : 6:00-22:00 收費標準 100元/小時/檯 使用前30分鐘請至櫃檯報到、押證。單次預約以1小時(整點)為單位 台北市大安區辛亥路三段55號"
    p=daan_billiards_rows(text,q,"stamp")[0];self.assertEqual(p["price_max"],100);self.assertEqual(p["activity_exact_start"],"19:00");self.assertEqual(p["activity_minutes"],120);self.assertEqual(p["district"],"大安區");self.assertTrue(p["regular_hours_only"])
    self.assertFalse(daan_billiards_rows(text,q|{"allow_nearby":False},"stamp"));self.assertFalse(daan_billiards_rows(text.replace("100元/小時/檯","費率未公告"),q,"stamp"));self.assertFalse(daan_billiards_rows(text,q|{"date":"2027-02-06"},"stamp"))
    with patch("official_live.fetch_text",return_value=text) as get:
        found=discover_official(q,"休閒")
    get.assert_called_once_with(DAAN_BILLIARDS);self.assertEqual(found["status"],"ok")
 def test_agent_tool_official_source_only_after_valid_call(self):
    q=self.q();text="撞球室1-3 Billiard Room 1-3 開放時間 : 6:00-22:00 收費標準 100元/小時/檯 使用前30分鐘請至櫃檯報到、押證。單次預約以1小時(整點)為單位 台北市大安區辛亥路三段55號"
    f=Fake([places("室內休閒",district="中正區"),search_response([]),final([])])
    with patch("official_live.fetch_text",return_value=text) as get,patch("google_places.httpx.post",return_value=fake_http([])):
        r=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY)
    get.assert_called_once_with(DAAN_BILLIARDS);self.assertEqual(len(r["result"]["itinerary"]),1);self.assertEqual(r["result"]["itinerary"][0]["estimated_cost_per_person"],100);self.assertEqual([t["name"] for t in r["trace"]][0],"search_places")
 def test_discovery_then_exact_independent_tariff_recheck(self):
    q=self.q(allow_nearby=False)
    v=venue(name="合成撞球館",address="臺北市中正區測試路8號",category="室內休閒",date=q["date"],type_source_url="https://example.org/venue",type_evidence="合成撞球館提供撞球活動",price_source_url=None,price=None,price_evidence="",hours_evidence="每日18:00–22:00",windows=[{"start":"18:00","end":"22:00","last_entry":"22:00"}])
    tariff=v|{"price_source_url":"https://example.org/menu","price":200,"price_evidence":"收費標準 每桌每小時200元，無低消","fee_unit":"per_table_hour","fee_rate":200,"fee_extra":0,"fee_scope":"all_days","activity_minutes":120}
    f=Fake([places("室內休閒",district="中正區"),search_response([v]),search_response([tariff]),final([])])
    with patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"}):
        result=run_agent(f,"mock",q,dataset="live",round_budget=14)
    self.assertEqual(len(result["result"]["itinerary"]),1,result["result"]);self.assertEqual(result["result"]["itinerary"][0]["estimated_cost_per_person"],200)
    self.assertEqual(result["result"]["outcome"],"conditional");self.assertIn("指定撞球場館費率複核",f.requests[2]["input"]);self.assertIn(v["source_url"],f.requests[2]["input"])
    self.assertTrue(any(t.get("arguments",{}).get("stage")=="billiards_tariff_recheck" for t in result["trace"]))
