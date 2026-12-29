"""UI smoke tests with an invented token and entirely fake model; no actual API."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from test_agent import Fake, places, final, item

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
