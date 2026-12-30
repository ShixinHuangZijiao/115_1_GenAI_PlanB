"""UI-only regression: markup, navigation and evidence safety. No model or network."""
import unittest
from pathlib import Path
from html.parser import HTMLParser
from planb_ui import hero,trip_header,status_card,stop_head,diff_cards,move_gap,public_link
from bs4 import BeautifulSoup
BASE=Path(__file__).resolve().parent

class DesignUITest(unittest.TestCase):
    def test_original_hero_is_not_a_fake_map(self):
        soup=BeautifulSoup(hero(False),"html.parser")
        self.assertIn("下一站",soup.get_text())
        self.assertIn("城市意象插畫",soup.get_text())
        self.assertEqual(len(soup.select("svg.pb-city-art")),1)
        self.assertEqual(len(soup.select(".pb-three > div")),3)
        self.assertFalse(soup.select("img[src]"))
        self.assertFalse(soup.select("script"))
    def test_active_nav(self):
        soup=BeautifulSoup(hero(True),"html.parser")
        self.assertEqual([a["href"] for a in soup.select("nav a")],["#plan-editor","#current-plan","#replan"])
        self.assertFalse(soup.select(".pb-hero"))
    def test_safe_dynamic_content_and_unknown_price(self):
        markup=stop_head(1,'<script>alert(1)</script>',"餐飲",'"><img src=x onerror=alert(1)>',"18:00","19:00",None)
        soup=BeautifulSoup(markup,"html.parser")
        self.assertFalse(soup.find("script"))
        self.assertFalse(soup.find("img"))
        self.assertIn("待確認",soup.get_text())
        self.assertIn("不代表免費",soup.get_text())
        self.assertNotIn("NT$ 0",soup.get_text())
    def test_sources_protocol_whitelist(self):
        for url in ["javascript:alert(1)","data:text/html,evil","file:///secret","https://user:password@example.test/"]:
            self.assertIsNone(public_link(url))
        self.assertEqual(public_link("https://example.test/place"),"https://example.test/place")
    def test_trip_status_and_diff_semantics(self):
        self.assertIn("部分安排尚待確認",status_card("partial",1,2))
        html=diff_cards([("移除","餐廳甲"),("保留","景點乙"),("新增","餐廳丙")])
        self.assertIn("移除",html)
        self.assertIn("保留",html)
        self.assertIn("新增",html)
        self.assertIn("預留 15 分鐘",move_gap(15,"步行"))
        checked=move_gap(96,"步行",{"status":"ok","minutes":91})
        self.assertIn("路線已核對",checked);self.assertIn("91 分鐘",checked)
        self.assertNotIn("尚未安排",checked);self.assertNotIn("未估算",checked)
        req={"district":"<x>","date":"2026-12-29","start_time":"18:00","end_time":"21:00","people":2,"transport":"步行","plan_type":"餐飲"}
        self.assertIn("&lt;x&gt;",trip_header(req,1,"即時網路搜尋"))
    def test_responsive_and_reduce_motion(self):
        css=(BASE/"planb.css").read_text(encoding="utf-8")
        self.assertIn("@media(max-width:",css)
        self.assertIn("prefers-reduced-motion",css)
        self.assertIn("focus-visible",css)
        self.assertIn("min-height:48px",css)
if __name__=="__main__":unittest.main()
