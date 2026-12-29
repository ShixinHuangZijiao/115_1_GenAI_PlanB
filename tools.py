"""Plan B deterministic data lookups. No model or network calls."""
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

TAIPEI = timezone(timedelta(hours=8))
DISTRICTS = ("中正區", "文山區", "新店區")
CATEGORIES = ("餐飲", "室內休閒", "戶外休閒")
DATA = Path(__file__).resolve().parent / "data"
LIVE_FUTURE_DAYS = 7
FIXED_FUTURE_DAYS = 2

def planning_date_bounds(dataset, now=None):
    """One date window for the UI and backend; Taiwan calendar, never UTC dates."""
    if dataset == "demo":today=date(2026, 12, 29)
    else:
        now=now or datetime.now(TAIPEI)
        if now.tzinfo is None:raise ValueError("now must have timezone")
        today=now.astimezone(TAIPEI).date()
    return today,today+timedelta(days=LIVE_FUTURE_DAYS if dataset=="live" else FIXED_FUTURE_DAYS)


def _load(name, dataset):
    if dataset not in ("real", "demo"):
        raise ValueError("invalid dataset")
    return json.loads((DATA / dataset / (name + ".json")).read_text(encoding="utf-8"))

def _district(district):
    if district not in DISTRICTS:
        raise ValueError("超出支援行政區")

def _number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("預算超出範圍")

def _minutes(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("時間需為 HH:MM")
    h, m = map(int, value.split(":"))
    return h * 60 + m

def search_places(district, category, budget_per_person, indoor_only, exclude_ids, *, dataset="real"):
    _district(district)
    _number(budget_per_person, 0, 1500)
    if category not in CATEGORIES or type(indoor_only) is not bool or not isinstance(exclude_ids, list) or any(not isinstance(x, str) for x in exclude_ids):
        raise ValueError("地點參數錯誤")
    eligible, unknown = [], []
    for p in _load("places", dataset):
        if p["district"] != district or p["category"] != category or p["id"] in exclude_ids or (indoor_only and p["indoor"] is not True):
            continue
        if p["price_max"] is None or not p["opening_hours"]:
            unknown.append(p)
        elif p["price_max"] <= budget_per_person:
            eligible.append(p)
    eligible.sort(key=lambda p: (p["price_max"], p["id"]))
    selected = eligible[:5]
    return {"status": "ok" if selected else "insufficient", "dataset": dataset, "results": selected,
            "unknown_candidates": unknown[:max(0, 5-len(selected))],
            "note": "僅依價格與類別篩選；營業時間仍須按預定日期與時段檢核。不代表即時空位。"}

def search_parking(district, start_time, end_time, max_total_fee, *, dataset="real"):
    _district(district)
    _number(max_total_fee, 0, 500)
    duration = _minutes(end_time) - _minutes(start_time)
    if duration <= 0:
        raise ValueError("結束時間必須晚於開始時間（限同一天）")
    out = []
    for p in _load("parking", dataset):
        if p["district"] != district:
            continue
        rule = p["rate_rule"]
        if rule.get("hourly") is None or rule.get("unit_minutes") not in (30, 60):
            continue
        units = math.ceil(duration / rule["unit_minutes"])
        fee = math.ceil(units * rule["hourly"] * rule["unit_minutes"] / 60)
        if fee <= max_total_fee:
            out.append({**p, "estimated_total_fee": fee, "availability": "unknown"})
    out.sort(key=lambda p: (p["estimated_total_fee"], p["id"]))
    return {"status": "ok" if out else "insufficient", "dataset": dataset, "results": out[:3],
            "note": "依公開費率估算，不代表空位；新北未列計費單位時以每開始一小時計算，現場為準。"}

def get_weather(district, date, time, *, dataset="real", now=None):
    _district(district)
    _minutes(time)
    if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise ValueError("日期格式需 YYYY-MM-DD")
    target = datetime.fromisoformat(date + "T" + time).replace(tzinfo=TAIPEI)
    now = now or (datetime(2026, 12, 29, 0, tzinfo=TAIPEI) if dataset == "demo" else datetime.now(TAIPEI))
    if now.tzinfo is None:
        raise ValueError("now must have timezone")
    now = now.astimezone(TAIPEI)
    if target.date() < now.date() or target.date() > now.date() + timedelta(days=FIXED_FUTURE_DAYS):
        raise ValueError("日期超出今天至後兩天")
    for w in _load("weather", dataset):
        if w["district"] != district:
            continue
        # Probability describes the preceding hourly interval at the forecast timestamp.
        start = datetime.fromisoformat(w["start"])
        end = datetime.fromisoformat(w["end"])
        if start <= target < end and target >= now and w["precipitation_probability"] is not None:
            retrieved = datetime.fromisoformat(w["retrieved_at"])
            if dataset == "real" and (now < retrieved or now - retrieved > timedelta(hours=24)):
                break
            return {"status": "ok", "dataset": dataset, **w}
    return {"status": "unknown", "dataset": dataset, "district": district, "date": date, "time": time,
            "rain": None, "precipitation_probability": None, "issued_at": None,
            "note": "無有效時段預報或快照已過期，不推測天氣。"}
