import json
import unittest
from datetime import datetime
from pathlib import Path
from tools import get_weather, search_places, search_parking, DISTRICTS, TAIPEI

class DataToolsTests(unittest.TestCase):
    def test_budget(self):
        r=search_places("文山區","餐飲",400,True,[],dataset="demo")
        self.assertEqual([x["id"] for x in r["results"]],["A","B"])
        self.assertEqual([x["id"] for x in r["unknown_candidates"]],["U"])
    def test_exclusion(self):
        r=search_places("文山區","餐飲",400,True,["A"],dataset="demo")
        self.assertEqual([x["id"] for x in r["results"]],["B"])
    def test_low_budget(self):
        self.assertEqual(search_places("文山區","餐飲",100,True,[],dataset="demo")["results"],[])
    def test_dry_baseline_and_indoor_filter(self):
        r=get_weather("文山區","2026-12-29","18:30",dataset="demo")
        self.assertFalse(r["rain"]);self.assertEqual(r["source_ids"],["DEMO:DRY_BASELINE"])
        self.assertEqual(search_places("文山區","戶外休閒",400,True,[],dataset="demo")["results"],[])
        self.assertEqual(search_places("文山區","室內休閒",400,True,[],dataset="demo")["results"][0]["id"],"L2")
    def test_parking(self):
        r=search_parking("文山區","18:00","21:00",500,dataset="demo")
        self.assertEqual({x["id"]:x["estimated_total_fee"] for x in r["results"]},{"P1":120,"P2":60})
        r=search_parking("文山區","18:00","21:00",80,dataset="demo")
        self.assertEqual([x["id"] for x in r["results"]],["P2"])
        self.assertEqual(r["results"][0]["availability"],"unknown")
    def test_round_up(self):
        self.assertEqual(search_parking("文山區","18:00","18:01",500,dataset="demo")["results"][0]["estimated_total_fee"],20)
    def test_bad_times(self):
        for start,end in [("18:00","17:00"),("18:00","18:00"),("24:00","22:00"),("9:00","10:00")]:
            with self.assertRaises(ValueError): search_parking("文山區",start,end,80)
    def test_bad_district(self):
        with self.assertRaises(ValueError): search_places("桃園區","餐飲",400,True,[])
    def test_bad_parameters(self):
        with self.assertRaises(ValueError): search_places("文山區","餐飲",True,True,[])
        with self.assertRaises(ValueError): search_places("文山區","餐飲",400,"yes",[])
        with self.assertRaises(ValueError): search_parking("文山區","18:00","21:00",-1)
        with self.assertRaises(ValueError): get_weather("文山區","2026-13-29","18:00",dataset="demo")
    def test_weather_missing(self):
        self.assertEqual(get_weather("文山區","2026-12-29","21:00",dataset="demo")["status"],"unknown")
    def test_weather_out_of_scope(self):
        with self.assertRaises(ValueError): get_weather("文山區","2026-12-31","18:00",dataset="demo",now=datetime(2026,12,28,tzinfo=TAIPEI))
    def test_real_stale_weather(self):
        now=datetime(2026,12,31,12,tzinfo=TAIPEI)
        self.assertEqual(get_weather("文山區","2026-12-31","18:00",now=now)["status"],"unknown")
    def test_real_weather(self):
        now=datetime(2026,12,29,17,tzinfo=TAIPEI)
        r=get_weather("文山區","2026-12-29","18:30",now=now)
        self.assertEqual(r["status"],"ok")
        self.assertTrue(0<=r["precipitation_probability"]<=100)
        self.assertIsNone(r["issued_at"])
    def test_real_coverage(self):
        root=Path(__file__).parent/"data"/"real"
        p=json.loads((root/"places.json").read_text(encoding="utf-8"))
        k=json.loads((root/"parking.json").read_text(encoding="utf-8"))
        self.assertEqual(len({x["id"] for x in p+k}),len(p+k))
        for x in p+k:
            self.assertTrue(x["source_url"].startswith("https://"))
        for d in DISTRICTS:
            self.assertGreaterEqual(sum(x["district"]==d and x["category"]=="餐飲" for x in p),5)
            self.assertGreaterEqual(sum(x["district"]==d and x["category"]!="餐飲" for x in p),3)
            self.assertGreaterEqual(sum(x["district"]==d for x in k),3)
            self.assertLessEqual(len(search_parking(d,"18:00","21:00",500)["results"]),3)
            r=search_places(d,"室內休閒",400,True,[])
            self.assertTrue(r["results"])
    def test_unknown_not_match(self):
        r=search_places("新店區","餐飲",1500,True,[])
        self.assertTrue(r["unknown_candidates"])
        self.assertTrue(all(x["price_max"] is not None for x in r["results"]))
        self.assertLessEqual(len(r["results"])+len(r["unknown_candidates"]),5)

if __name__ == "__main__":
    unittest.main()
