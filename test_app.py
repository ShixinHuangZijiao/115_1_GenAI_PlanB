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
if __name__=="__main__":unittest.main()
