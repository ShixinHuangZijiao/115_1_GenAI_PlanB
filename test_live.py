import unittest
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from agent import run_agent,normal_open,weather_covers
from tools import TAIPEI
from live_data import parse_results,fetch_public_web,identity,search_live_places
from test_agent import Fake,places,park,final,item,req

SRC="https://example.org/venue"
MENU="https://example.org/menu"
HOURS="https://example.org/hours"
SOURCES={SRC:"venue",MENU:"menu",HOURS:"hours"}
TODAY=(datetime.now(TAIPEI).date()+timedelta(days=1)).isoformat()
def request(**kwargs):
    return req(date=TODAY,**kwargs)
def venue(**kwargs):
    return dict(name="網路測試餐廳",address="臺北市文山區測試路1號",category="餐飲",indoor=True,date=TODAY,source_url=SRC,hours_source_url=HOURS,hours_evidence="每日 11:00-22:00",windows=[dict(start="11:00",end="22:00",last_entry="21:00")],price_source_url=MENU,price=260,price_evidence="指定套餐含費用 260 元")|kwargs
def search_response(rows=(),parking=(),sources=SOURCES):
    items=[dict(type="web_search_call",action=dict(sources=[dict(url=u,title=t) for u,t in sources.items()]))]
    return SimpleNamespace(output=items,output_text=json.dumps(dict(places=list(rows),parking=list(parking)),ensure_ascii=False),status="completed",usage=SimpleNamespace(input_tokens=100,output_tokens=50))
def parking(**kwargs):
    return venue(name="測試停車",address="臺北市文山區測試路5號",hourly=20,unit_minutes=30,uniform_rate=True,price_evidence="小型車全日每小時20元",windows=[dict(start="00:00",end="24:00",last_entry="24:00")])|kwargs
class TestLive(unittest.TestCase):
    def setUp(self):
        # Never perform a live network lookup in unit tests.
        self.official=patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"})
        self.official.start();self.addCleanup(self.official.stop)
    def test_car_parking_rejects_motorcycle_only_and_unverified_rate(self):
        q=request(transport="汽車",parking_budget=300)
        motor=parking(name="行一機車臨時平面停車場",hourly=10,price_evidence="小型車欄位為空，該場僅見機車費率：計時10元。此筆不符合小型車條件，不能視為汽車停車候選。")
        generic=parking(name="一般停車場",hourly=10,price_evidence="每小時10元")
        wrong_rate=parking(name="汽機車混合停車場",hourly=10,price_evidence="小型車每小時40元；機車每小時10元")
        car=parking(name="汽機車混合停車場",hourly=40,price_evidence="小型車：計時40元/時，停車全程以半小時計。機車每小時10元")
        _,bad=parse_results({"parking":[motor,generic,wrong_rate]},SOURCES,q,"stamp")
        self.assertEqual(bad,[])
        _,ok=parse_results({"parking":[car]},SOURCES,q,"stamp")
        self.assertEqual(len(ok),1);self.assertEqual(ok[0]["estimated_total_fee"],120)
    def test_web_landmark_indoor_mislabel_is_corrected(self):
        v=venue(name="自由廣場牌樓",category="室內休閒",indoor=True)
        rows,_=parse_results({"places":[v]},SOURCES,request(adaptive_search=True),"stamp")
        self.assertEqual(rows[0]["category"],"戶外休閒")
        self.assertFalse(rows[0]["indoor"])
        from live_data import candidate_fits
        self.assertFalse(candidate_fits(rows[0],request(adaptive_search=True)|{"event":"下雨","rain_active":True}))
    def test_verified_status_not_model_opinion(self):
        rid=identity(venue()["name"],venue()["address"])
        model=final([item(rid,260)])
        raw=json.loads(model.output_text);raw["status"]="partial";model.output_text=json.dumps(raw)
        f=Fake([places(),search_response([venue()]),model])
        a=run_agent(f,"mock",request(adaptive_search=True),dataset="live",round_budget=14)
        self.assertEqual(a["result"]["status"],"planned")
        self.assertEqual(a["result"]["outcome"],"ready")
        self.assertEqual(a["result"]["missing_components"],[])
    def test_targeted_retry_recovers_missing_price(self):
        first=venue(price=None,price_evidence="",price_source_url=None)
        rid=identity(first["name"],first["address"])
        f=Fake([places(),search_response([first]),search_response([venue()]),final([item(rid,260)])])
        a=run_agent(f,"mock",request(adaptive_search=True,allow_nearby=False),dataset="live",round_budget=14)
        self.assertEqual(a["result"]["outcome"],"ready")
        self.assertEqual(a["result"]["itinerary"][0]["estimated_cost_per_person"],260)
        self.assertTrue(any(t["arguments"].get("stage")=="targeted_retry" for t in a["trace"]))
        self.assertIn("補查目標",f.requests[2]["input"])
    def test_nearby_fallback_requires_opt_in_and_labels_actual_district(self):
        outside=venue(name="鄰區測試餐廳",address="新北市新店區測試路2號")
        rid=identity(outside["name"],outside["address"])
        f=Fake([places(),search_response([]),search_response([]),search_response([outside]),final([item(rid,260)])])
        a=run_agent(f,"mock",request(adaptive_search=True,allow_nearby=True),dataset="live",round_budget=14)
        self.assertEqual(a["result"]["outcome"],"conditional")
        self.assertEqual(a["result"]["cross_districts"],["新店區"])
        self.assertEqual(a["result"]["itinerary"][0]["place_id"],rid)
        self.assertTrue(any(t["arguments"].get("stage")=="nearby_fallback" for t in a["trace"]))
        strict=Fake([places(),search_response([]),search_response([outside]),final([])])
        a=run_agent(strict,"mock",request(adaptive_search=True,allow_nearby=False),dataset="live",round_budget=14)
        self.assertEqual(a["result"]["outcome"],"no_match")
        self.assertFalse(a["result"]["itinerary"])
        self.assertEqual(len(strict.requests),4)
    def test_nearby_disallowed_district_and_bad_city_rejected(self):
        q=request(adaptive_search=True,allow_nearby=True)
        rows,_=parse_results({"places":[venue(address="台北市新店區測試路2號"),venue(address="台北市北投區測試路4號")]},SOURCES,q|{"search_districts":["新店區","大安區"]},"stamp")
        self.assertEqual(rows,[])
    def test_source_failure_distinct_from_no_match(self):
        broken=search_response([],sources={})
        f=Fake([places(),broken,broken,final([])])
        a=run_agent(f,"mock",request(adaptive_search=True,allow_nearby=False),dataset="live",round_budget=14)
        self.assertEqual(a["result"]["outcome"],"search_error")
        f=Fake([places(),search_response([]),search_response([]),final([])])
        a=run_agent(f,"mock",request(adaptive_search=True,allow_nearby=False),dataset="live",round_budget=14)
        self.assertEqual(a["result"]["outcome"],"no_match")
    def test_model_stops_without_tool_no_backend_recovery(self):
        rid=identity(venue()["name"],venue()["address"])
        f=Fake([final([]),final([])])
        a=run_agent(f,"mock",request(adaptive_search=True),dataset="live",round_budget=14)
        self.assertEqual(a["result"]["outcome"],"search_error")
        self.assertEqual(a["result"]["itinerary"],[])
        self.assertFalse(a["trace"])
    def test_cross_district_parking_must_match_destination(self):
        from agent import verify
        q=request(transport="汽車",adaptive_search=True,allow_nearby=True)|{"plan_type":"餐飲"}
        outside=venue(name="鄰區測試餐廳",address="新北市新店區測試路2號")
        rows,_=parse_results({"places":[outside]},SOURCES,q|{"search_districts":["新店區"]},"stamp")
        _,parks=parse_results({"parking":[parking()]},SOURCES,q,"stamp")
        p=rows[0];k=parks[0];raw=json.loads(final([item(p["id"],260)],dict(parking_id=k["id"],estimated_total_fee=60,source_ids=k["source_ids"])).output_text)
        result=verify(raw,q,{p["id"]:p,k["id"]:k},None,None)
        self.assertIsNone(result["parking"])
        self.assertEqual(result["status"],"partial")
    def test_nearby_cannot_bypass_meal_budget(self):
        outside=venue(name="超預算餐廳",price=500,price_evidence="正式主餐500元",address="新北市新店區測試路2號")
        f=Fake([places(),search_response([]),search_response([]),search_response([outside]),final([])])
        a=run_agent(f,"mock",request(adaptive_search=True,allow_nearby=True),dataset="live",round_budget=14)
        self.assertFalse(a["result"]["itinerary"])
        self.assertEqual(a["result"]["outcome"],"no_match")
    def test_explicit_no_cross_overrides_checkbox(self):
        from agent import validate_request
        self.assertFalse(validate_request(request(adaptive_search=True,allow_nearby=True,notes="不要跨區"),"live")["allow_nearby"])
    def test_direct_live_recovery(self):
        rid=identity(venue()["name"],venue()["address"])
        official,_=parse_results({"places":[venue()]},SOURCES,request(),"stamp")
        with patch("official_live.discover_official",return_value={"status":"ok","places":official,"sources":SOURCES,"retrieved_at":"stamp"}):
            f=Fake([places(),search_response([],sources=SOURCES),final([item(rid,260)])])
            a=run_agent(f,"mock",request(),dataset="live",round_budget=8)
            self.assertEqual(a["result"]["status"],"planned")
            self.assertEqual(a["trace"][2]["name"],"direct_official_lookup")
    def test_direct_parsing_actual_format(self):
        from official_live import meal_rows,mall_rows,y_hours
        text="館前店 詳細資訊 > 館前店 地址： 台北市中正區館前路59號 map 電話： 123 營業時間： 05:00~隔日04:00 支付工具"
        menu="炭香牛燒肉丼｜只要 169元 🕙 10:00－22:00"
        q=request(district="中正區")
        result=meal_rows(text,menu,q,"stamp")
        self.assertEqual(result[0]["price_max"],169)
        self.assertEqual(result[0]["schedule_windows"],[["10:00","22:00","22:00"]])
        self.assertFalse(meal_rows(text,menu,q|{"budget_per_person":100},"stamp"))
        self.assertEqual(y_hours("週一10:00-22:00週二10:00-隔日04:00週三到週六05:00-隔日04:00週日05:00-22:00",1),[("10:00","24:00")])
        self.assertFalse(y_hours("營業時間看現場",1))
        mall="台北地下街 大型的百貨商場 地址 臺北市中正區市民大道一段100號(地下街) 營業時間 上午11時至晚上9時30分 (周一至周五)；上午11時至晚上10時(周六、日及例假日)"
        self.assertEqual(mall_rows(mall,q,"stamp")[0]["price_max"],0)

    def test_search_citation_required(self):
        p,_=parse_results({"places":[venue(source_url="https://example.org/fabricated")]},SOURCES,request(),"stamp")
        self.assertEqual(p,[])
    def test_price_and_hours_require_source(self):
        p,_=parse_results({"places":[venue(price_source_url="https://example.org/missing",hours_source_url="https://example.org/missing")]},SOURCES,request(),"stamp")
        self.assertIsNone(p[0]["price_max"])
        self.assertEqual(p[0]["schedule_windows"],[])
        self.assertEqual(search_live_places({"places":p},dict(category="餐飲",exclude_ids=[],indoor_only=False,budget_per_person=400))["results"],[])
    def test_date_mismatch(self):
        p,_=parse_results({"places":[venue(date="1999-01-01")]},SOURCES,request(),"stamp")
        self.assertFalse(normal_open(p[0],TODAY,"18:00","19:00"))
    def test_district_mismatch(self):
        p,_=parse_results({"places":[venue(address="臺北市中正區測試路1號")]},SOURCES,request(),"stamp")
        self.assertFalse(p)
    def test_parking_fee(self):
        q=request(transport="汽車")
        _,p=parse_results({"parking":[parking()]},SOURCES,q,"stamp")
        self.assertEqual(p[0]["estimated_total_fee"],60)
        _,p=parse_results({"parking":[parking()]},SOURCES,request(transport="汽車",parking_budget=40),"stamp")
        self.assertFalse(p)
    def test_exclusion(self):
        rid=identity(venue()["name"],venue()["address"])
        a,_=parse_results({"places":[venue()]},SOURCES,request(exclude_ids=[rid]),"stamp")
        self.assertFalse(a)
        a,_=parse_results({"places":[venue(name="改了分店名稱")]},SOURCES,request(exclude_names=[venue()["address"]]),"stamp")
        self.assertFalse(a)
    def test_model_budget_and_real_search(self):
        rid=identity(venue()["name"],venue()["address"])
        f=Fake([places(),search_response([venue()]),final([item(rid,1)])])
        a=run_agent(f,"mock",request(),dataset="live",round_budget=6)
        self.assertEqual(a["result"]["status"],"planned")
        self.assertEqual(a["result"]["itinerary"][0]["estimated_cost_per_person"],260)
        self.assertEqual(a["model_calls"],3)
        self.assertEqual(a["web_actions"],1)
        self.assertEqual(f.requests[1]["tools"][0]["external_web_access"],True)
        self.assertEqual(f.requests[1]["max_tool_calls"],2)
    def test_split_retrieval_and_combined_plan(self):
        leisure=venue(name="測試室內景點",address="臺北市文山區測試路9號",category="室內休閒",price=0)
        rid=identity(venue()["name"],venue()["address"])
        lid=identity(leisure["name"],leisure["address"])
        f=Fake([places(),search_response([venue()]),places("室內休閒"),search_response([leisure]),final([item(rid,260),item(lid,0,"19:15","20:00")])])
        a=run_agent(f,"mock",request(plan_type="餐飲與休閒"),dataset="live",round_budget=8)
        self.assertEqual(a["result"]["status"],"planned")
        self.assertEqual(a["model_calls"],5)
        self.assertIn("只負責「餐飲」",f.requests[1]["input"])
        self.assertIn("只負責「休閒」",f.requests[3]["input"])
        self.assertEqual([x["arguments"]["category"] for x in a["trace"] if x["name"]=="live_web_search"],["餐飲","休閒"])
    def test_lower_bound_is_not_meal(self):
        from live_data import meal_price
        self.assertIsNone(meal_price(300,"下午茶低消 NT$300+10%；未見晚餐單點完整價格"))
        self.assertIsNone(meal_price(150,"D餐150元：飲料、濃湯、沙拉、麵包；完整晚餐單品價格未完整展開"))
        self.assertEqual(meal_price(320,"牛肉麵320元+10%服務費"),352)
        self.assertEqual(meal_price(352,"牛肉麵320元+10%服務費，總計352元"),352)
    def test_closed_date_rejected(self):
        rows,_=parse_results({"places":[venue(hours_evidence="當日為週二，非該景點例示開放日，故不建議直接前往")]},SOURCES,request(),"stamp")
        self.assertFalse(rows[0]["schedule_windows"])
    def test_unknown_leisure_cost_is_conditional_not_free(self):
        leisure=venue(name="測試室內景點",address="臺北市文山區測試路9號",category="室內休閒",price=None,price_source_url=None,price_evidence="")
        rid=identity(venue()["name"],venue()["address"])
        lid=identity(leisure["name"],leisure["address"])
        f=Fake([places(),search_response([venue()]),places("室內休閒"),search_response([leisure]),final([item(rid,260),item(lid,0,"19:15","20:00")])])
        a=run_agent(f,"mock",request(plan_type="餐飲與休閒"),dataset="live",round_budget=8)
        self.assertEqual(a["result"]["status"],"partial")
        self.assertEqual(len(a["result"]["itinerary"]),2)
        self.assertIsNone(a["result"]["itinerary"][1]["estimated_cost_per_person"])
    def test_repair_invalid_model_place_id_with_actual_tool_candidate(self):
        leisure=venue(name="測試室內景點",address="臺北市文山區測試路9號",category="室內休閒",price=0)
        rid=identity(venue()["name"],venue()["address"])
        lid=identity(leisure["name"],leisure["address"])
        f=Fake([places(),search_response([venue()]),places("室內休閒"),search_response([leisure]),final([item("bad-id",1),item(lid,0,"19:15","20:00")])])
        a=run_agent(f,"mock",request(plan_type="餐飲與休閒"),dataset="live",round_budget=8)
        self.assertEqual(a["result"]["status"],"planned")
        self.assertEqual([i["place_id"] for i in a["result"]["itinerary"]],[rid,lid])
        self.assertEqual(a["result"]["itinerary"][1]["start"],"19:15")
        self.assertTrue(any(t["name"]=="verified_schedule_repair" for t in a["trace"]))
    def test_repaired_plan_cannot_invent_or_reuse_excluded(self):
        f=Fake([places(),search_response([venue()]),final([item("bad-id",1)])])
        rid=identity(venue()["name"],venue()["address"])
        a=run_agent(f,"mock",request(exclude_ids=[rid]),dataset="live",round_budget=8)
        self.assertEqual(a["result"]["status"],"insufficient")
        self.assertFalse(a["result"]["itinerary"])
    def test_actual_zhou_variant_and_other_unicode_hours(self):
        from official_live import y_hours
        self.assertEqual(y_hours("周一10:00-22:00周二10:00-隔日04:00周三到周六05:00-隔日04:00周日05:00-22:00",1),[("10:00","24:00")])
        self.assertEqual(y_hours("星期六到星期二05:00-22:00，星期三05:00-22:00，星期四09:00-22:00，星期五09:00隔日04:00",1),[("05:00","22:00")])
    def test_official_q_and_six_current_format(self):
        from official_live import q_rows,six_rows,Q_STORES
        req0=request(district="文山區")
        store="門市資訊 錢都日式涮涮鍋-木柵木新店 (Muzha Muxin Branch) 電話：02-2936-0119 地址：台北市文山區木新路三段60號 營業時間：週一至週四11:00～01:00 最後收客：00:00 ，週五至週日11:00～02:00 最後收客：01:00 回列表頁 TOP"
        menu="全門市 錢都x雅方薑母鴨379元 隨鍋附現切肉盤"
        self.assertEqual(q_rows(store,menu,req0,"stamp",Q_STORES["文山區"])[0]["price_max"],379)
        six="鰹香・醬油拉麵 鰹節高湯與熟成醬油調成獨門甘露，醇厚不鹹口。 155 鮮魚・寶寶拉麵 地址 116 台北市文山區興隆路四段 68-3 號 電話 02-2937-5306 營業時間 週一 – 週五 11:00–14:30・17:00–20:30 週六 – 週日 11:00–15:00・16:30–20:30"
        self.assertEqual(six_rows(six,req0,"stamp")[0]["price_max"],155)
        self.assertFalse(six_rows(six,req0|{"budget_per_person":100},"stamp"))
        self.assertFalse(six_rows(six,req0|{"notes":"只吃素食"},"stamp"))
    def test_daytime_source_not_eligible_for_evening(self):
        from live_data import candidate_fits,search_live_places
        req0=request()
        o,_=parse_results({"places":[venue(windows=[{"start":"10:00","end":"15:00","last_entry":"14:30"}])]},SOURCES,req0,"stamp")
        self.assertFalse(candidate_fits(o[0],req0))
        self.assertFalse(search_live_places({"places":o,"request":req0},{"category":"餐飲","exclude_ids":[],"indoor_only":True,"budget_per_person":400})["results"])
    def test_replan_priority_retains_revalidated_previous(self):
        from agent import repair_live_plan,verify
        req0=request(plan_type="餐飲與休閒",event="時間調整",start_time="18:30")
        oldmeal=venue(name="原餐廳")
        newmeal=venue(name="其他餐廳",address="台北市文山區測試路12號")
        leisure=venue(name="室內景點",address="台北市文山區測試路9號",category="室內休閒",price=0)
        rows,_=parse_results({"places":[oldmeal,newmeal,leisure]},SOURCES,req0,"stamp")
        evidence={x["id"]:x for x in rows}
        a,b,c=rows
        prior={"itinerary":[item(a["id"],260,"18:00","19:00"),item(c["id"],0,"19:15","20:00")]}
        raw=json.loads(final([item(b["id"],260,"18:30","19:30"),item(c["id"],0,"19:45","20:30")]).output_text)
        v=verify(raw,req0,evidence,None,prior)
        repaired,_=repair_live_plan(v,req0,evidence,None,prior)
        self.assertEqual(repaired["result"]["status"] if "result" in repaired else repaired["status"],"planned")
        self.assertEqual(repaired["itinerary"][0]["place_id"],a["id"])
        self.assertGreaterEqual(repaired["itinerary"][0]["start"],"18:30")
    def test_rain_state_persists_after_time_change(self):
        from agent import canonical_args
        q=request(event="時間調整",rain_active=True)
        with self.assertRaises(ValueError):
            canonical_args("search_places",{"district":"文山區","category":"戶外休閒","budget_per_person":400,"indoor_only":False,"exclude_ids":[]},q)
    def test_parking_only_is_partial(self):
        from agent import verify
        q=request(transport="汽車")
        _,rows=parse_results({"parking":[parking()]},SOURCES,q,"stamp")
        p=rows[0]
        raw=json.loads(final([],dict(parking_id=p["id"],estimated_total_fee=60,source_ids=p["source_ids"])).output_text)
        v=verify(raw,q,{p["id"]:p},None,None)
        self.assertEqual(v["status"],"partial")
        self.assertEqual(v["parking"]["estimated_total_fee"],60)
    def test_web_candidate_rejection_exposed(self):
        f=Fake([places(),search_response([venue(source_url="https://example.org/missing")]),final([])])
        a=run_agent(f,"mock",request(),dataset="live",round_budget=8)
        self.assertEqual(a["result"]["status"],"insufficient")
        self.assertEqual(a["trace"][1]["results"]["diagnostics"]["地點來源未匹配"],1)
    def test_url_normalized_but_not_unrelated_query(self):
        from live_data import match_source
        self.assertEqual(match_source(SRC+"?utm_source=test#x",SOURCES),SRC)
        self.assertIsNone(match_source(SRC+"?branch=other",SOURCES))
    def test_live_error_no_snapshot_fallback(self):
        f=Fake([])
        a=run_agent(f,"mock",request(),dataset="live",round_budget=6)
        self.assertEqual(a["result"]["status"],"insufficient")
        self.assertFalse(a["result"]["itinerary"])
        self.assertEqual(a["model_calls"],1)
        self.assertEqual(a["trace"],[])
    def test_live_search_missing_evidence(self):
        f=Fake([places(),search_response([venue()],sources={}),final([])])
        a=run_agent(f,"mock",request(),dataset="live",round_budget=6)
        self.assertFalse(a["result"]["itinerary"])
    def test_live_budget_no_calls(self):
        f=Fake([])
        a=run_agent(f,"mock",request(),dataset="live",round_budget=2)
        self.assertEqual(a["model_calls"],0)
    def test_multiple_weather_intervals(self):
        w={"status":"ok","intervals":[dict(start=TODAY+"T18:00:00+08:00",end=TODAY+"T19:00:00+08:00",rain=False,precipitation_probability=10),dict(start=TODAY+"T19:00:00+08:00",end=TODAY+"T20:00:00+08:00",rain=False,precipitation_probability=20)]}
        self.assertTrue(weather_covers(w,TODAY,"18:30","19:30"))
        w["intervals"][1]["rain"]=True
        self.assertFalse(weather_covers(w,TODAY,"18:30","19:30"))
    def test_no_past_outdoor(self):
        w={"status":"ok","intervals":[]}
        self.assertFalse(weather_covers(w,TODAY,"18:30","19:30"))
if __name__=="__main__":unittest.main()
