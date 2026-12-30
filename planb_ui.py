"""Presentation-only helpers for Plan B. No external assets, map fabrication, or API access."""
from html import escape
from urllib.parse import urlsplit
from pathlib import Path
import streamlit as st

def e(value):
    return escape(str(value if value is not None else ""), quote=True)

def public_link(url):
    if not isinstance(url,str):return None
    try:
        u=urlsplit(url)
        return url if u.scheme in ("https","http") and u.hostname and not u.username and not u.password else None
    except ValueError:return None

def load_style():
    css=Path(__file__).with_name("planb.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>",unsafe_allow_html=True)

# Original editorial city illustration. Purely decorative, not a map or representation of a venue.
CITY_ART = """<svg class="pb-city-art" aria-hidden="true" viewBox="0 0 610 370" preserveAspectRatio="xMidYMid slice" role="presentation" xmlns="http://www.w3.org/2000/svg">
<defs>
  <linearGradient id="pbsky" x1="0" y1="0" x2=".88" y2="1"><stop stop-color="#D6E8D3"/><stop offset=".53" stop-color="#B4D3B7"/><stop offset="1" stop-color="#73A9A2"/></linearGradient>
  <linearGradient id="pbriver" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#85A6A2"/><stop offset="1" stop-color="#37696C"/></linearGradient>
  <pattern id="pbw" width="18" height="26" patternUnits="userSpaceOnUse"><rect x="4" y="3" width="7" height="12" rx="1.6" fill="#F8BF76" opacity=".85"/></pattern>
  <clipPath id="pbmask"><rect width="610" height="370" rx="0"/></clipPath>
</defs><g clip-path="url(#pbmask)">
<rect width="610" height="370" fill="url(#pbsky)"/>
<circle cx="438" cy="93" r="57" fill="#F5D79B" opacity=".96"/>
<path d="M0 163Q42 112 93 139T169 116Q206 72 255 116T348 127Q382 119 432 152L610 127V370H0Z" fill="#A7C4AB"/>
<path d="M0 191Q70 138 135 179T230 164Q288 124 338 173T442 167Q491 146 610 179V370H0Z" fill="#6F9A89"/>
<path d="M0 208Q85 185 128 216T257 195L320 204Q398 162 450 191T610 190V370H0Z" fill="#4D8278"/>
<g fill="#3B6769" opacity=".85"><path d="M9 232V192h29v40M62 233V168h25v65M95 232v-34h30v34M135 231v-64h34v64M183 247v-76h33v76M232 228v-31h32v31M278 243v-70h35v70M335 242v-48h32v48M376 252v-72h38v72M456 252v-81h35v81M509 252v-52h38v52M566 240v-67h25v67"/></g>
<g transform="translate(405 19)" fill="#204E52">
<path d="M17 0h4v29h-4zM7 29h24v17H7zM10 46h18l5 18H5zM4 64h30l-3 24H7zM4 88h30l5 23H-1zM0 112h38l-3 24H3zM-1 136h40l5 24h-50zM-5 160h49l-4 25H-1zM-6 185h50l4 26H-10zM-9 211h56l-2 21H-7zM-5 232h49v31H-5z"/>
<path stroke="#B4D7C2" stroke-width="1.5" opacity=".85" d="M9 55h18M8 77h22M4 102h30M4 124h30M0 150h38M-1 173h42M-5 200h46M-5 222h46"/></g>
<path d="M0 244C120 214 163 283 291 256S478 226 610 265V370H0Z" fill="#214F51"/>
<path d="M0 277C122 237 204 294 322 277S527 258 610 282V370H0Z" fill="#183F45"/>
<path d="M0 292C124 292 176 326 285 310S490 268 610 294V370H0Z" fill="url(#pbriver)"/>
<path d="M0 330C108 314 189 348 300 329S498 304 610 330" fill="none" stroke="#D6E8D3" opacity=".4" stroke-width="2"/>
<g transform="translate(44 210)"><rect width="62" height="85" rx="1" fill="#183F45"/><path d="M-4 4L30-21 67 4" fill="#D7A56C"/><rect x="5" y="14" width="52" height="62" fill="url(#pbw)" opacity=".9"/></g>
<g transform="translate(119 209)"><rect width="76" height="88" fill="#235359"/><rect width="76" height="7" fill="#EAC18C"/><rect x="6" y="12" width="63" height="70" fill="url(#pbw)" opacity=".72"/></g>
<g transform="translate(220 216)"><rect width="55" height="77" fill="#204A50"/><rect width="55" height="8" fill="#ABCEB5"/><rect x="4" y="12" width="49" height="64" fill="url(#pbw)" opacity=".8"/></g>
<g transform="translate(292 245)"><path d="M0 42H120V0H0Z" fill="#CCAD7D"/><path d="M-10 4h140l-14 20H4Z" fill="#A84435"/><rect x="10" y="27" width="37" height="15" rx="2" fill="#3B6769"/><rect x="53" y="27" width="50" height="15" rx="2" fill="#3B6769"/></g>
<g transform="translate(495 220)"><rect width="70" height="78" fill="#204A50"/><rect width="70" height="8" fill="#B8D3B7"/><rect x="4" y="12" width="64" height="64" fill="url(#pbw)"/></g>
<g stroke="#F4CE8A" stroke-width="1.5" fill="none" opacity=".8"><path d="M315 325q63-16 131-16M335 338q63-16 131-16M82 352h49M110 358h61M468 350h89"/></g>
<path d="M0 365C110 313 157 336 235 342S387 322 610 365" fill="none" stroke="#F4CE8A" stroke-width="2" stroke-dasharray="1 10" stroke-linecap="round" opacity=".6"/>
</g></svg>"""

def hero(active=False):
    if active:
        return """<div class="pb-top"><a class="pb-logotype" href="#plan-editor"><span class="pb-mark">B<span>.</span></span><span>PLAN B<small>LOCAL DAY TRIPS</small></span></a><nav class="pb-nav" aria-label="行程導覽"><a href="#plan-editor">出發條件</a><a href="#current-plan">目前行程</a><a href="#replan">臨時變更 ↗</a></nav></div>"""
    return f"""<div class="pb-top"><div class="pb-logotype"><span class="pb-mark">B<span>.</span></span><span>PLAN B<small>LOCAL DAY TRIPS</small></span></div><span class="pb-region"><span class="pb-dot"></span> 台北・新北｜3 區試營運</span></div>
<div class="pb-hero" role="region" aria-label="Plan B 旅遊規劃">
<div class="pb-hero-copy"><div class="pb-kicker"><span></span> A LITTLE MORE ADVENTURE</div><h1>下一站，<br>由你決定<span>。</span></h1><p>找一個好去處，排出順路的時間。<br>遇到客滿、下雨或計畫改變，輕鬆換個方案。</p><div class="pb-hero-tags"><span>即時資料</span><span>預算透明</span><span>行程應變</span></div></div>
<div class="pb-hero-visual">{CITY_ART}<div class="pb-illustration-label">TAIPEI · 城市意象插畫</div></div>
</div>
<div class="pb-three"><div><b>01</b><span><strong>選擇你的目的地</strong><small>區域、時段、人數和預算</small></span></div><div><b>02</b><span><strong>生成可核對的行程</strong><small>餐廳、景點與交通</small></span></div><div><b>03</b><span><strong>變動時重新安排</strong><small>保留能繼續的原行程</small></span></div></div>"""

def section_label(num, title, desc=""):
    return f'<div class="pb-section"><div class="pb-section-number">{e(num)}</div><div><h2>{e(title)}</h2>{f"<p>{e(desc)}</p>" if desc else ""}</div></div>'

def trip_header(req, version, dataset_label):
    return f"""<div class="pb-trip-hero"><div class="pb-trip-header"><span class="pb-trip-label">TODAY'S JOURNEY　/　版本 {e(version)}</span><span class="pb-mode-pill">{e(dataset_label)}</span></div><div class="pb-trip-main"><h2>探索 {e(req["district"])}</h2><div class="pb-trip-clock">{e(req["start_time"])} <span>→</span> {e(req["end_time"])}</div></div><div class="pb-trip-meta"><span>{e(req["date"])}</span><span>・{e(req['people'])} 人</span><span>・{e(req['transport'])}</span><span>・{e(req['plan_type'])}</span></div></div>"""

def status_card(status, count, missing):
    colors={"ready":("ready","已產生可核對方案","行程資料已核對；現場狀況另確認"),"conditional":("partial","有條件完成","部分費用、跨區交通或其他條件待確認"),"no_match":("empty","此次搜尋未找到符合條件的方案","不代表所有店家都不符合；可調整條件或範圍"),"search_error":("empty","查詢服務未完成","請稍後再查；不代表沒有符合地點"),"invalid_request":("empty","請調整行程條件","輸入不符合規劃範圍"),"planned":("ready","已產生可核對方案","行程已建立"),"partial":("partial","部分安排尚待確認","可先查看已找到的行程"),"insufficient":("empty","目前資料不足","可調整時間或預算，再搜尋一次")}
    cls,title,msg=colors.get(status,colors["insufficient"])
    detail=f"{count} 個行程地點" if count else "尚未安排地點"
    return f'<div class="pb-status {cls}" role="status"><span class="pb-status-dot"></span><div><strong>{e(title)}</strong><small>{e(msg)} · {e(detail)}</small></div></div>'

def stop_head(index, name, category, address, start, end, cost, compact=False, browse_assumption=False,meal_label=None):
    icons={"餐飲":"🍴","室內休閒":"◆","戶外休閒":"✦"}
    cls={"餐飲":"food","室內休閒":"inside","戶外休閒":"outside"}.get(category,"other")
    cost_display=f"NT$ {e(cost)}" if cost is not None else "待確認"
    cost_desc="不購物估計；入場待核對" if browse_assumption else ("每人預估" if cost is not None else "不代表免費")
    label=meal_label if meal_label in ("午餐","晚餐") else category
    return f"""<article class="pb-stop {'pb-stop-compact' if compact else ''} {cls}"><div class="pb-stop-time"><span class="pb-stop-index">{index:02d}</span><span class="pb-time-range">{e(start)}<small>– {e(end)}</small></span></div><div class="pb-stop-info"><div class="pb-category">{e(icons.get(category,'•'))} {e(label or "行程")}</div><h3>{e(name)}</h3><p>{e(address or "地址待確認")}</p></div><div class="pb-stop-price"><span>{cost_display}</span><small>{cost_desc}</small></div></article>"""

def move_gap(gap, transport, leg=None):
    if leg and leg.get("status")=="ok":
        return f'<div class="pb-leg"><span class="pb-leg-icon">↘</span><span>預留 {e(gap)} 分鐘移動與休息</span><small>{e(transport)}路線已核對，預估 {e(leg["minutes"])} 分鐘</small></div>'
    if gap>=60:return f'<div class="pb-leg"><span class="pb-leg-icon">◷</span><span>尚未安排／自由時間 {e(gap)} 分鐘</span><small>含休息及可能移動，並非交通耗時</small></div>'
    return f'<div class="pb-leg"><span class="pb-leg-icon">↘</span><span>預留 {e(gap)} 分鐘移動與休息</span><small>{e(transport)}實際路程未估算，請開啟地圖</small></div>'

def diff_cards(items):
    icons={"移除":"−","調整時間":"↔","保留":"＝","新增":"＋","停車變更":"P"}
    cls={"移除":"removed","調整時間":"changed","保留":"kept","新增":"added","停車變更":"changed"}
    rows=[]
    for kind,label in items:
        rows.append(f'<li class="{cls.get(kind,"changed")}"><span>{e(icons.get(kind,"•"))}</span><b>{e(kind)}</b><div>{e(label)}</div></li>')
    return '<ul class="pb-diff">'+''.join(rows)+'</ul>'

def evidence_badge(answer, result):
    return {"planned":"已完成","partial":"待確認","insufficient":"待補資料"}.get(result["status"],"待確認")
