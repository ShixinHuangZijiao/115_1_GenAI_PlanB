import json
import unittest
from types import SimpleNamespace
from agent import run_agent, empty, normal_open, MAX_ROUNDS

def call(name,args):
    return SimpleNamespace(type="function_call",name=name,arguments=json.dumps(args),call_id="id-"+name)
def response(item=None,plan=None):
    return SimpleNamespace(output=[item] if item else [],output_text=json.dumps(plan) if plan is not None else "",status="completed",usage=SimpleNamespace(input_tokens=10,output_tokens=5))
class Fake:
    def __init__(self,outputs):self.outputs=iter(outputs);self.requests=[];self.responses=self
    def create(self,**kwargs):self.requests.append(kwargs);return next(self.outputs)
def req(**kw):
    return dict(district="文山區",date="2026-12-29",start_time="18:00",end_time="21:00",people=2,budget_per_person=400,transport="步行",parking_budget=80,notes="",event="無",exclude_ids=[],**{})|kw
def places(cat="餐飲",exclude=None,budget=400,indoor=True):
    return response(call("search_places",dict(district="文山區",category=cat,budget_per_person=budget,indoor_only=indoor,exclude_ids=exclude or [])))
def park():
    return response(call("search_parking",dict(district="文山區",start_time="18:00",end_time="21:00",max_total_fee=80)))
def weather():
    return response(call("get_weather",dict(district="文山區",date="2026-12-29",time="18:30")))
def item(id="A",cost=320,start="18:00",end="19:00"):
    return dict(start=start,end=end,place_id=id,estimated_cost_per_person=cost,source_ids=["DEMO:"+id])
def final(items,parking=None,changes=None):
    return response(plan=dict(status="planned",itinerary=items,parking=parking,changes=changes or [],unknowns=[],source_ids=[],stop_reason="done"))
def execute(outputs,request=None,previous=None,round_budget=5):
    f=Fake(outputs)
    r=run_agent(f,"fake-model",request or req(),dataset="demo",previous=previous,round_budget=round_budget)
    return r,f
class AgentTests(unittest.TestCase):
    def test_normal(self):
        r,f=execute([places(),final([item()])])
        self.assertEqual(r["result"]["status"],"planned")
        self.assertEqual(r["model_calls"],2)
        self.assertEqual(r["tool_calls"],1)
        self.assertTrue(all(x["store"] is False for x in f.requests))
        self.assertEqual(f.requests[1]["input"][-1]["type"],"function_call_output")
    def test_driving(self):
        r,_=execute([park(),places(),final([item()],dict(parking_id="P2",estimated_total_fee=60,source_ids=["DEMO:P2"]))],req(transport="汽車"))
        self.assertEqual(r["result"]["status"],"planned")
        self.assertEqual(r["result"]["parking"]["estimated_total_fee"],60)
        self.assertEqual(r["tool_calls"],2)
    def test_replan(self):
        old=empty("old");old["itinerary"]=[item()]
        change=dict(old_id="A",new_id="B",reason="餐廳客滿")
        r,_=execute([places(exclude=["A"]),final([item("B",350)],changes=[change])],req(event="餐廳客滿",exclude_ids=["A"]),old)
        self.assertEqual(r["result"]["changes"],[change])
        self.assertEqual(r["result"]["itinerary"][0]["place_id"],"B")
    def test_rain(self):
        r,_=execute([weather(),places(),places("室內休閒"),final([item(),item("L2",0,"19:15","20:00")])],req(event="下雨"))
        self.assertEqual(r["result"]["status"],"planned")
        self.assertEqual(r["tool_calls"],3)
    def test_outdoor_rejected(self):
        r,_=execute([weather(),places(),places("戶外休閒",indoor=False),final([item(),item("L1",0,"19:15","20:00")])])
        self.assertEqual(r["result"]["status"],"partial")
        self.assertEqual(len(r["result"]["itinerary"]),1)
    def test_hallucination(self):
        r,_=execute([places(),final([item("invented",200)])])
        self.assertEqual(r["result"]["status"],"insufficient")
        self.assertFalse(r["result"]["itinerary"])
    def test_forged_price(self):
        r,_=execute([places(),final([item(cost=1)])])
        self.assertEqual(r["result"]["status"],"insufficient")
    def test_invalid_time(self):
        r,_=execute([places(),final([item(start="17:00",end="19:00")])])
        self.assertEqual(r["result"]["status"],"insufficient")
    def test_duplicate(self):
        r,_=execute([places(),places(),final([item()])])
        self.assertIn("重複",r["result"]["stop_reason"])
        self.assertEqual(r["model_calls"],2)
    def test_wrong_scope(self):
        r,f=execute([places()],req(district="桃園區"))
        self.assertEqual(len(f.requests),0)
        self.assertEqual(r["result"]["status"],"insufficient")
    def test_wrong_tool(self):
        r,_=execute([response(call("shell",{}))])
        self.assertEqual(r["tool_calls"],0)
    def test_invalid_tool_arguments(self):
        r,_=execute([places(budget=600)])
        self.assertIn("規範",r["result"]["stop_reason"])
    def test_no_parking_for_walk(self):
        r,_=execute([park()])
        self.assertIn("規範",r["result"]["stop_reason"])
    def test_limit(self):
        r,f=execute([weather(),places(),places("室內休閒"),park(),final([item()],dict(parking_id="P2",estimated_total_fee=60,source_ids=["DEMO:P2"]))],req(transport="汽車"))
        self.assertEqual(r["model_calls"],MAX_ROUNDS)
        self.assertEqual(r["tool_calls"],4)
        self.assertNotIn("tools",f.requests[-1])
    def test_api_error_no_retry(self):
        r,f=execute([])
        self.assertEqual(r["result"]["status"],"insufficient")
        self.assertEqual(r["model_calls"],1)
    def test_budget_aggregate(self):
        r,_=execute([places(),final([item(),item("B",350,"19:15","20:00")])])
        self.assertEqual(r["result"]["status"],"partial")
        self.assertEqual(len(r["result"]["itinerary"]),1)
    def test_time_gap(self):
        r,_=execute([places(),places("室內休閒"),final([item(),item("L2",0,"19:05","20:00")])])
        self.assertEqual(r["result"]["status"],"partial")
    def test_normal_open(self):
        self.assertTrue(normal_open({"id":"Z-L02"},"2026-12-29","10:00","11:00"))
        self.assertFalse(normal_open({"id":"Z-L02"},"2026-12-28","10:00","11:00"))
if __name__=="__main__":unittest.main()
