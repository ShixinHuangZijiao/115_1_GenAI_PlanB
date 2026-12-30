import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from routes import fetch_route,audit_routes,transfer_buffer,MAX_ROUTE_CALLS,ENDPOINT

class RouteTests(unittest.TestCase):
    def setUp(self):
        self.q={"date":"2027-01-01","transport":"步行","adaptive_search":True}
        self.e={i:{"id":i,"district":"文山區","address":"臺北市文山區測試路"+str(n)+"號","google_place_id":"fake-places-"+i} for n,i in enumerate(("a","b","c"),1)}
        self.plan={"status":"planned","itinerary":[{"place_id":"a","start":"11:00","end":"12:00"},{"place_id":"b","start":"12:15","end":"13:00"}],"unknowns":[]}
    def test_route_modes(self):
        for mode,expected in (("步行","WALK"),("汽車","DRIVE"),("大眾運輸","TRANSIT")):
            post=Mock(return_value=SimpleNamespace(status_code=200,json=lambda:{"routes":[{"duration":"5400s","distanceMeters":6300}]}))
            result=fetch_route("fake",self.q|{"transport":mode},self.e["a"],self.e["b"],"12:00",post)
            self.assertEqual(result["minutes"],90)
            self.assertEqual(post.call_args.args[0],ENDPOINT)
            body=post.call_args.kwargs["json"]
            self.assertEqual(body["travelMode"],expected)
            self.assertEqual(body["origin"],{"placeId":"fake-places-a"})
            self.assertEqual("departureTime" in body,expected=="TRANSIT")
    def test_walk_90_min_changes_schedule(self):
        f=Mock(return_value={"status":"ok","calls":1,"minutes":90,"distance_meters":6300})
        def rebuild(q,old):
            self.assertEqual(transfer_buffer(q,self.e["a"],self.e["b"]),95)
            return {**old,"itinerary":[old["itinerary"][0],{"place_id":"b","start":"13:35","end":"14:20"}]}
        plan,legs,calls,ok=audit_routes("fake",self.q,self.plan,self.e,rebuild,fetch=f)
        self.assertTrue(ok);self.assertEqual(calls,1)
        self.assertEqual(plan["itinerary"][1]["start"],"13:35")
        self.assertEqual(legs[0]["required_minutes"],95)
    def test_unrepairable_not_shown_as_feasible(self):
        f=Mock(return_value={"status":"ok","calls":1,"minutes":90,"distance_meters":6300})
        plan,legs,calls,ok=audit_routes("fake",self.q,self.plan,self.e,lambda q,p:p,fetch=f)
        self.assertFalse(ok);self.assertEqual(len(plan["itinerary"]),1);self.assertEqual(plan["status"],"partial")
    def test_rebuild_to_single_stop_is_not_verified_route(self):
        f=Mock(return_value={"status":"ok","calls":1,"minutes":90,"distance_meters":6300})
        checked,legs,calls,ok=audit_routes("fake",self.q,self.plan,self.e,lambda q,p:{**p,"itinerary":p["itinerary"][:1]},fetch=f)
        self.assertFalse(ok);self.assertEqual(len(checked["itinerary"]),1)
        self.assertEqual(legs,[]);self.assertEqual(checked["status"],"partial")
    def test_unknown_fails_closed(self):
        f=Mock(return_value={"status":"unknown","calls":1,"http_status":403})
        plan,legs,calls,ok=audit_routes("fake",self.q,self.plan,self.e,lambda q,p:p,fetch=f)
        self.assertFalse(ok);self.assertEqual(calls,1);self.assertEqual(plan["status"],"partial")
        self.assertEqual(legs[0]["status"],"unknown")
    def test_meal_replacement_does_not_move_original(self):
        f=Mock(return_value={"status":"ok","calls":1,"minutes":90,"distance_meters":6300})
        rebuild=Mock()
        plan,legs,calls,ok=audit_routes("fake",self.q,self.plan,self.e,rebuild,targeted=True,fetch=f)
        self.assertFalse(ok);self.assertFalse(plan["targeted_replan_ok"]);rebuild.assert_not_called()
    def test_targeted_first_candidate_fails_second_retains_all_other_stops(self):
        original=self.plan|{"itinerary":[*self.plan["itinerary"],{"place_id":"c","start":"13:30","end":"15:00"}]}
        self.e["replacement"]={"id":"replacement","district":"文山區","address":"測試路4號"}
        alternative=original|{"itinerary":[original["itinerary"][0],{**original["itinerary"][1],"place_id":"replacement"},original["itinerary"][2]]}
        def f(key,req,origin,dest,depart):
            mins=90 if origin["id"]=="a" and dest["id"]=="b" else 5
            return {"status":"ok","calls":1,"minutes":mins,"distance_meters":1000}
        checked,legs,calls,ok=audit_routes("fake",self.q,original,self.e,Mock(),targeted=True,fetch=f,alternatives=[alternative])
        self.assertTrue(ok);self.assertEqual(checked["targeted_route_attempts"],2)
        self.assertEqual(checked["itinerary"],alternative["itinerary"]);self.assertEqual(calls,4)
        self.assertTrue(all(x["status"]=="ok" for x in legs))
    def test_targeted_alternatives_share_request_limit(self):
        plans=[]
        for i in range(12):
            pid=f"candidate{i}";self.e[pid]={"id":pid,"district":"文山區","address":"測試路"}
            plans.append(self.plan|{"itinerary":[self.plan["itinerary"][0],{**self.plan["itinerary"][1],"place_id":pid}]})
        f=Mock(return_value={"status":"ok","calls":1,"minutes":90,"distance_meters":6300})
        checked,legs,calls,ok=audit_routes("fake",self.q,plans[0],self.e,Mock(),targeted=True,fetch=f,alternatives=plans[1:])
        self.assertFalse(ok);self.assertEqual(calls,MAX_ROUTE_CALLS);self.assertEqual(f.call_count,MAX_ROUTE_CALLS)
        self.assertIn("已達上限",checked["targeted_failure_reason"])
    def test_transit_new_departure_needs_new_lookup(self):
        f=Mock(return_value={"status":"ok","calls":1,"minutes":40,"distance_meters":5000})
        def rebuild(q,old):
            return {**old,"itinerary":[{"place_id":"a","start":"11:00","end":"11:45"},{"place_id":"b","start":"12:30","end":"13:15"}]}
        plan,legs,calls,ok=audit_routes("fake",self.q|{"transport":"大眾運輸"},self.plan,self.e,rebuild,fetch=f)
        self.assertTrue(ok);self.assertEqual(calls,2)
        self.assertEqual(legs[0]["departure"],"11:45")
if __name__=="__main__":unittest.main()

class RouteIntegration(unittest.TestCase):
    def test_live_scheduler_checks_transfers_after_model(self):
        from test_day_plan import params
        from test_agent import Fake,places,final
        from test_google_places import raw_place,fake_http,FAKE_KEY
        from agent import run_agent
        from unittest.mock import patch
        q=params(notes="",transport="步行",allow_nearby=False)
        meals=[raw_place(1,"虛構午餐甲",lo=100,hi=200),raw_place(2,"虛構晚餐乙",lo=100,hi=200)]
        indoors=[raw_place(3,"虛構博物館甲",lo=0,hi=0,typ="museum"),raw_place(4,"虛構展覽館乙",lo=0,hi=0,typ="art_gallery")]
        responses=iter([fake_http(meals),fake_http(meals),fake_http(indoors)])
        def post(url,**kwargs):
            if url==ENDPOINT:
                body=kwargs["json"]
                self.assertEqual(body["travelMode"],"WALK")
                # Simulate 90-minute walks; no real route or billable API call is made.
                return SimpleNamespace(status_code=200,json=lambda:{"routes":[{"duration":"5400s","distanceMeters":6300}]})
            return next(responses)
        f=Fake([places(),places("室內休閒"),final([])])
        with patch("httpx.post",side_effect=post),patch("official_live.discover_official",return_value={"status":"not_applicable","places":[],"sources":{},"retrieved_at":"stamp"}):
            a=run_agent(f,"mock",q,dataset="live",round_budget=14,google_places_key=FAKE_KEY,google_routes_key="FAKE_ROUTES")
        self.assertGreater(a["route_calls"],0)
        self.assertLessEqual(a["route_calls"],MAX_ROUTE_CALLS)
        for leg in a["route_legs"]:
            if leg["status"]=="ok":self.assertGreaterEqual(leg["gap"],95)
            self.assertNotIn(leg["status"],("too_short","no_route"))
        self.assertNotIn("6300",str(f.requests))
        self.assertNotIn("FAKE_ROUTES",str(f.requests))
        self.assertLessEqual(a["google_calls"],6)
        self.assertLessEqual(a["model_calls"],14)
