"""UI smoke tests with an invented token and entirely fake model; no actual API."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from test_agent import Fake, places, final, item, weather

class UITest(unittest.TestCase):
    def test_authorization_and_rerun(self):
        fake=Fake([places(),final([item()])])
        with patch.dict(os.environ,{"OPENAI_API_KEY":"fake-test-key","OPENAI_MODEL":"fake-test-model","SMOKE_TEST_TOKEN":"fake-test-token"}),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw: fake)}):
            a=AppTest.from_file("app.py").run()
            self.assertEqual(len(a.exception),0)
            self.assertTrue(a.button[0].disabled)
            self.assertEqual(len(fake.requests),0)
            a.text_input[0].set_value("fake-test-token").run()
            a.radio[0].set_value("demo").run()
            self.assertFalse(a.button[0].disabled)
            a.button[0].click().run()
            self.assertEqual(len(a.exception),0)
            self.assertEqual(len(fake.requests),2)
            self.assertEqual(a.session_state["active_answer"]["result"]["status"],"planned")
            a.run()
            self.assertEqual(len(fake.requests),2)
    def test_replan_replaces_visible_result_and_retains_original(self):
        fake=Fake([places(),final([item()]),places(exclude=["A"]),final([item("B",350)])])
        with patch.dict(os.environ,{"OPENAI_API_KEY":"fake-test-key","OPENAI_MODEL":"fake-test-model","SMOKE_TEST_TOKEN":"fake-test-token"}),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw: fake)}):
            a=AppTest.from_file("app.py").run()
            a.text_input[0].set_value("fake-test-token").run()
            a.radio[0].set_value("demo").run()
            a.button[0].click().run()
            a.selectbox(key="event_place").set_value("A").run()
            a.button[1].click().run()
            self.assertEqual(len(a.exception),0)
            self.assertEqual(a.session_state["active_answer"]["result"]["itinerary"][0]["place_id"],"B")
            self.assertEqual(a.session_state["previous_answer"]["result"]["itinerary"][0]["place_id"],"A")
            self.assertTrue(any("行程變更前後對照" in x.value for x in a.subheader))
    def test_teacher_dry_to_rain_via_visible_form(self):
        fake=Fake([weather(),places(),places("戶外休閒",indoor=False),final([item(),item("L1",0,"19:15","20:00")]),weather(),places(),places("室內休閒"),final([item(),item("L2",0,"19:15","20:00")])])
        with patch.dict(os.environ,{"OPENAI_API_KEY":"fake-test-key","OPENAI_MODEL":"fake-test-model","SMOKE_TEST_TOKEN":"fake-test-token"}),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw: fake)}):
            a=AppTest.from_file("app.py").run();a.text_input[0].set_value("fake-test-token").run();a.radio[0].set_value("demo").run()
            next(w for w in a.selectbox if w.label=="行程內容").set_value("餐飲與休閒")
            next(w for w in a.button if w.label=="開始規劃").click().run()
            self.assertFalse(a.exception);old=a.session_state["active_answer"]["result"]["itinerary"]
            self.assertEqual([x["place_id"] for x in old],["A","L1"])
            next(w for w in a.radio if w.label=="發生什麼變動？").set_value("下雨").run()
            next(w for w in a.button if w.label=="更新我的行程").click().run()
            self.assertFalse(a.exception);new=a.session_state["active_answer"]["result"]["itinerary"]
            self.assertEqual([x["place_id"] for x in new],["A","L2"]);self.assertEqual(old[0],new[0])
            self.assertTrue(a.session_state["active_answer"]["trace"][0]["results"]["rain"])
            self.assertEqual(len(fake.requests),8)
    def test_cumulative_counts_do_not_disable_planning_or_replanning(self):
        fake=Fake([places(),final([item()]),places(exclude=["A"]),final([item("B",350)])])
        with patch.dict(os.environ,{"OPENAI_API_KEY":"fake-test-key","OPENAI_MODEL":"fake-test-model","SMOKE_TEST_TOKEN":"fake-test-token"}),patch.dict(sys.modules,{"openai":SimpleNamespace(OpenAI=lambda **kw: fake)}):
            a=AppTest.from_file("app.py").run()
            a.session_state["model_calls"]=205
            a.run()
            self.assertTrue(a.button[0].disabled)
            a.text_input[0].set_value("fake-test-token").run()
            a.radio[0].set_value("demo").run()
            self.assertFalse(a.button[0].disabled)
            a.button[0].click().run()
            self.assertEqual(a.session_state["model_calls"],207)
            a.session_state["replans"]=5
            a.selectbox(key="event_place").set_value("A").run()
            self.assertFalse(a.button[1].disabled)
            a.button[1].click().run()
            self.assertEqual(len(a.exception),0)
            self.assertEqual(len(fake.requests),4)
            self.assertEqual(a.session_state["model_calls"],209)
            self.assertEqual(a.session_state["replans"],6)
            self.assertEqual(a.session_state["active_answer"]["result"]["itinerary"][0]["place_id"],"B")
if __name__=="__main__":unittest.main()
