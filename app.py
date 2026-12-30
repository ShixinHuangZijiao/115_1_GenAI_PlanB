"""Plan B Streamlit app; real model requests gated by administrator test token."""
import hmac
import re
import os
from pathlib import Path
from datetime import datetime, date, time, timedelta
from dotenv import load_dotenv
import streamlit as st
from tools import DISTRICTS, TAIPEI, planning_date_bounds, LIVE_FUTURE_DAYS
from agent import run_agent, MAX_API_CALLS
from urllib.parse import urlencode
import planb_ui as ui
from google_places import is_google_id, google_row, acceptance_export

load_dotenv(Path(__file__).resolve().parent / ".env")
st.set_page_config(page_title="Plan B",page_icon="🗺️",layout="wide")
ui.load_style()
st.markdown(ui.hero("active_answer" in st.session_state),unsafe_allow_html=True)

def setting(name):
    value=os.getenv(name,"")
    if value:return value
    try:return str(st.secrets.get(name,""))
    except Exception:return ""

key,model,token=setting("OPENAI_API_KEY"),setting("OPENAI_MODEL"),setting("SMOKE_TEST_TOKEN")
google_key=setting("GOOGLE_PLACES_API_KEY")
routes_key=setting("GOOGLE_ROUTES_API_KEY")
try:session_limit=max(1,min(100,int(setting("SESSION_PLAN_LIMIT") or "20")))
except ValueError:session_limit=20
st.session_state.setdefault("plan_requests",0)
st.session_state.setdefault("google_calls",0)
st.session_state.setdefault("route_calls",0)
if routes_key:st.sidebar.caption(f"Google Routes 路線查詢：{st.session_state.route_calls} 次（每次規劃最多 8 次）")
permit_plan=st.session_state.plan_requests<session_limit
provided=st.sidebar.text_input("管理者測試碼",type="password")
authorized=bool(key and model and token and provided and hmac.compare_digest(provided.encode(),token.encode()))
if not key or not model or not token:st.warning("尚未設定 API 測試環境，請管理者設定 Secrets。")
elif not authorized:st.info("開啟側欄，輸入原先設定的測試碼即可開始規劃；未輸入不會消耗 API。")
st.sidebar.caption("測試碼授權後可規劃與重排；建立新行程、全程重排與單餐替換，共用每次連線的規劃次數上限。")
st.session_state.setdefault("model_calls",0)
st.session_state.setdefault("replans",0)
calls_display=st.sidebar.empty()
calls_display.write(f"本次連線模型使用：{st.session_state.model_calls} 次")
replans_display=st.sidebar.empty()
replans_display.write(f"行程變更：{st.session_state.replans} 次")
st.sidebar.caption("單次規劃仍有防無限迴圈上限（最多 14 次模型請求）；實際 API 費用及平台配額另計。")
st.sidebar.write(f"本次連線規劃：{st.session_state.plan_requests}/{session_limit} 次")
st.sidebar.write(f"Google Places：{'已設定' if google_key else '未設定（使用公開網路備援）'}｜查詢 {st.session_state.google_calls} 次")
if not permit_plan:st.sidebar.warning("已達本次連線的規劃次數上限。")

mode_labels={"live":"即時網路搜尋","real":"已查核公開資料快照","demo":"固定驗收資料（虛構）"}
with st.expander("資料來源模式｜預設即時網路",expanded=False):
    dataset=st.radio("資料模式",["live","real","demo"],format_func=lambda x:mode_labels[x],horizontal=True)
    st.caption("即時搜尋使用當下網路來源；公開資料快照只供備用，固定驗收模式為虛構資料。")
now,last_day=planning_date_bounds(dataset)
st.caption("主要規劃中正、文山、新店區，可選鄰區備援；即時查詢不代表店家空位或預約確認。資料依據於各行程卡片內查看。")
if dataset=="real":st.warning("備用快照模式：資料非即時，營業資訊可能過期。")
if dataset=="demo":st.info("固定驗收模式：商家為虛構，僅供測試。")
st.markdown('<div id="plan-editor"></div>',unsafe_allow_html=True)
if "active_answer" not in st.session_state:
    st.markdown(ui.section_label("01","出發前，先告訴我","設定想去的區域、時間與預算，Plan B 來查實際資訊。"),unsafe_allow_html=True)
with st.container(key="plan_form_shell"):
    with st.expander("設定我的出發計畫" if "active_answer" not in st.session_state else "調整出發條件／建立新行程",expanded="active_answer" not in st.session_state):
        with st.form("initial",border=False):
            a,b,c=st.columns(3)
            district=a.selectbox("行政區",["文山區"] if dataset=="demo" else DISTRICTS)
            day=b.date_input("日期",value=now,min_value=now,max_value=last_day,key="date_"+dataset)
            if dataset=="live":st.caption(f"可規劃今日起未來 {LIVE_FUTURE_DAYS} 天（含 {last_day.isoformat()}）；較遠日期的天氣與特殊營業時間仍需核對。")
            people=c.number_input("人數",min_value=1,max_value=6,value=2,step=1)
            a,b,c=st.columns(3)
            current=datetime.now(TAIPEI)
            future=(current+timedelta(minutes=15-current.minute%15)).replace(second=0,microsecond=0)
            first=time(18,0) if dataset!="live" or day>current.date() or current.hour<18 else min(future.time(),time(23,30))
            last=time(21,0) if first<time(21,0) else time(23,45)
            # A date change inside the form cannot change widget identity and reset the selected times.
            default_first,default_last=st.session_state.setdefault("time_defaults_"+dataset,(first,last))
            start=a.time_input("開始",default_first,step=900,key="initial_start_"+dataset)
            end=b.time_input("結束",default_last,step=900,key="initial_end_"+dataset)
            budget=c.number_input("每人餐費上限 NT$",100,1500,400,step=50)
            a,b=st.columns(2)
            transport=a.selectbox("交通",["步行","大眾運輸","汽車"])
            parking_budget=b.number_input("停車總費用上限 NT$",0,500,80,step=10)
            plan_type=st.selectbox("行程內容",["餐飲","休閒","餐飲與休閒"])
            from leisure import SUBTYPES,PREFERENCES
            leisure_types=st.multiselect("想安排的休閒活動（不選即不限）",list(SUBTYPES),disabled=dataset!="live")
            leisure_spending=st.radio("休閒費用偏好",PREFERENCES,horizontal=True,disabled=dataset!="live",format_func=lambda x:"免費限定（含不購物瀏覽估計）" if x=="免費限定" else x)
            if dataset=="live":st.caption("免費限定：明確免費入場，或已核對公共商場／書店等類型的不購物瀏覽，估計 NT$0；後者不保證免費入場。其他票價未知、付費活動不會當免費。")
            use_leisure_cap=st.checkbox("設定獨立休閒預算（不含餐費）",disabled=dataset!="live")
            leisure_cap=st.number_input("每人整趟休閒預算 NT$",0,10000,500,step=50,disabled=dataset!="live")
            if dataset=="live":st.caption("全天時段檢核：長時間行程會依中餐、晚餐與休閒時段完整規劃；每人餐費上限為整趟合計。若選今天且開始時間已過，只規劃現在到結束；測試全天行程請選未來日期。Google Maps 消費區間僅參考，程式按上限估算、未取得上限不視為符合預算。")
            allow_nearby=st.checkbox("找不到合適地點時，可搜尋鄰近行政區（交通需另確認）",value=True,disabled=dataset!="live")
            notes=st.text_area("額外需求（選填）",max_chars=200,placeholder="例如想先吃飯，再找室內景點")
            submit=st.form_submit_button("開始規劃",disabled=not (authorized and permit_plan),type="primary",use_container_width=True)

def execute(req,data,prior=None,prior_names=(),fresh_avoid_ids=(),refresh_google_ids=(),target_meal_id=None,target_avoid_brand=None,prior_independent=(),prior_meal_ids=()):
    if not (authorized and permit_plan):return None
    from agent import validate_request
    try:validate_request(req,data)
    except (ValueError,TypeError,KeyError) as e:
        st.warning("請先修正規劃條件："+str(e));return None
    st.session_state.plan_requests+=1
    n=MAX_API_CALLS
    used=0
    try:
        from openai import OpenAI
        client=OpenAI(api_key=key,max_retries=0,timeout=60)
        with st.status("正在準備規劃…",expanded=True) as progress:
            answer=run_agent(client,model,req,dataset=data,previous=prior,round_budget=n,web_model=setting("OPENAI_WEB_SEARCH_MODEL") or model,previous_names=prior_names,progress=lambda label:progress.update(label=label),google_places_key=google_key or None,fresh_avoid_ids=fresh_avoid_ids,refresh_google_ids=refresh_google_ids,target_meal_id=target_meal_id,target_avoid_brand=target_avoid_brand,prior_independent=prior_independent,prior_meal_ids=prior_meal_ids,google_routes_key=routes_key or None)
            progress.update(label="行程已整理" if answer["result"].get("outcome")=="ready" else "查詢完成，請查看尚待核對的項目",state="complete",expanded=False)
        used=answer["model_calls"]
        st.session_state.google_calls+=answer.get("google_calls",0)
        st.session_state.route_calls+=answer.get("route_calls",0)
        return answer
    except Exception:
        st.error("規劃服務暫時失敗，原行程未被更新。可能已有部分請求送出，實際用量請查服務商。")
        return None
    finally:
        st.session_state.model_calls+=used
if submit:
    req=dict(district=district,date=str(day),start_time=start.strftime("%H:%M"),end_time=end.strftime("%H:%M"),people=int(people),budget_per_person=int(budget),transport=transport,parking_budget=int(parking_budget),notes=notes,plan_type=plan_type,event="無",exclude_ids=[],adaptive_search=dataset=="live",allow_nearby=bool(allow_nearby and dataset=="live"))
    if dataset=="live" and req["plan_type"]=="餐飲" and re.search(r"(再|接著|然後|之後).{0,12}(景點|休閒|室內|逛|看展|電影)",notes) and not re.search(r"(不需要|不要|不用).{0,6}(景點|休閒|室內|逛|看展|電影)",notes):
        req["plan_type"]="餐飲與休閒"
        st.info("已依額外需求調整為餐飲與休閒。")
    fresh_avoid_ids=tuple(i["place_id"] for i in st.session_state.get("active_answer",{}).get("result",{}).get("itinerary",[]))
    from meal_style import parse as parse_meals
    if dataset=="live":req["meal_preferences"]=parse_meals(notes)
    if dataset=="live" and req["plan_type"]!="餐飲":req.update(leisure_types=leisure_types,leisure_spending=leisure_spending,leisure_budget=int(leisure_cap) if use_leisure_cap and leisure_spending!="免費限定" else None)
    answer=execute(req,dataset,fresh_avoid_ids=fresh_avoid_ids)
    if answer is not None:
        st.session_state.pop("targeted_feedback",None)
        st.session_state.active_request=req
        st.session_state.active_answer=answer
        st.session_state.pop("previous_answer",None)
        st.session_state.pop("previous_request",None)
        st.session_state["revision_history"]=[]
        st.session_state.replans=0
        st.rerun()
def answer_evidence(answer):
    return {**{p["id"]:p for t in answer.get("trace",[]) for p in t.get("results",{}).get("results",[])},**{p["id"]:p for p in answer.get("leisure_evidence",[])},**{p["id"]:p for p in answer.get("independent_leisure_candidates",[])},**{p["id"]:p for p in answer.get("independent_evidence",[])},**{p["id"]:p for p in answer.get("google_evidence",[])}}

def map_url(address,origin=None,transport="步行"):
    if origin:
        return "https://www.google.com/maps/dir/?"+urlencode({"api":1,"origin":origin,"destination":address,"travelmode":{"汽車":"driving","步行":"walking","大眾運輸":"transit"}.get(transport,"walking")})
    return "https://www.google.com/maps/search/?"+urlencode({"api":1,"query":address})

def display_plan(answer,request,compact=False):
    result=answer["result"]
    evidence=answer_evidence(answer)
    if not result["itinerary"]:st.warning("目前沒有可核對的行程。")
    prev_addr=None
    prev_end=None
    route_legs=answer.get("route_legs",[])
    trip_version=st.session_state.replans
    for j,i in enumerate(result["itinerary"]):
        p=evidence.get(i["place_id"],{})
        name=p.get("name",i["place_id"])
        if p.get("district") and p["district"]!=request["district"]:name+="｜鄰區："+p["district"]
        addr=p.get("address","")
        if prev_end and not compact:
            try:
                start_min=time.fromisoformat(i["start"])
                end_min=time.fromisoformat(prev_end)
                gap=(start_min.hour*60+start_min.minute)-(end_min.hour*60+end_min.minute)
                if gap>=0:
                    leg=route_legs[j-1] if j-1<len(route_legs) else {}
                    st.markdown(ui.move_gap(gap,request["transport"],leg),unsafe_allow_html=True)
                    if leg.get("status")=="ok":
                        st.caption(f"Google Maps 路線預估：{leg['minutes']} 分鐘、{leg['distance_meters']/1000:.1f} 公里；已保留 {gap} 分鐘。實際路況仍可能變動。")
                    elif answer["dataset"]=="live":
                        st.warning("本段交通耗時尚未核對；上方是排程留白，不是實際路線時間。")
                    if leg.get("status")=="ok" and request["transport"]=="步行":st.caption("步行路線為測試版，可能缺少人行道或行人通道，請注意現場安全。")
            except (ValueError,TypeError):pass
        with st.container(border=True):
            from meal_style import meal_label
            st.markdown(ui.stop_head(j+1,name,p.get("category",""),addr,i["start"],i["end"],i["estimated_cost_per_person"],compact,browse_assumption=p.get("browse_assumption",False),meal_label=meal_label(i["start"],i["end"]) if p.get("category")=="餐飲" else None),unsafe_allow_html=True)
            if p.get("browse_assumption"):st.caption("僅逛街／閱讀、不購物或使用付費設施；NT$ 0 是本次支出假設，入場費與低消仍待確認。")
            if p.get("category")=="餐飲" and p.get("meal_style_evidence"):
                from meal_style import wanted
                labels=wanted(request,meal_label(i["start"],i["end"]))
                matching=[x+"："+p["meal_style_evidence"][x] for x in labels if x in p["meal_style_evidence"]]
                if matching:st.caption("菜系依據："+"；".join(matching))
            if google_row(p):
                st.markdown('<span translate="no" style="font:14px Roboto,Arial,sans-serif;color:inherit">Google Maps</span>',unsafe_allow_html=True)
                st.caption(p.get("price_basis","")+"；"+p.get("opening_hours",""))
                if p.get("google_attributions"):st.caption("Google Maps 資料提供者："+"、".join(p["google_attributions"]))
            if not compact:
                if addr and answer["dataset"]!="demo":
                    st.link_button("查看前往路線 ↗" if prev_addr else "開啟地圖 ↗",map_url(addr,prev_addr,request["transport"]),use_container_width=True,key=f"route_{trip_version}_{j}")
                with st.expander("營業時間、價格依據與來源",expanded=False):
                    if p.get("price_basis"):st.write("價格依據："+p["price_basis"])
                    st.write("營業依據："+(p.get("opening_hours") or "未知"))
                    st.caption(f"查詢：{p.get('checked_at','未知')}"+("｜直接解析官方網站" if p.get("retrieval_method")=="official_http" else ""))
                    urls=[("地點來源",p.get("source_url")),("價格來源",p.get("price_source_url")),("營業來源",p.get("hours_source_url"))]
                    shown=set()
                    for k,(label,raw_url) in enumerate(urls):
                        url=ui.public_link(raw_url)
                        if url and url not in shown:
                            st.link_button(label+" ↗",url,key=f"source_{trip_version}_{j}_{k}",use_container_width=True)
                            shown.add(url)
        prev_addr=addr or prev_addr
        prev_end=i["end"]
    parking=result.get("parking")
    if parking:
        p=evidence.get(parking["parking_id"],{})
        with st.container(border=True):
            st.markdown(f'<div class="pb-stop other"><div class="pb-stop-time"><span class="pb-stop-index">P</span><span class="pb-time-range">停車<small>到場確認</small></span></div><div class="pb-stop-info"><div class="pb-category">汽車停車</div><h3>{ui.e(p.get("name",parking["parking_id"]))}</h3><p>{ui.e(p.get("address",""))}</p></div><div class="pb-stop-price"><span>NT$ {ui.e(parking["estimated_total_fee"])}</span><small>全程預估費用</small></div></div>',unsafe_allow_html=True)
            st.caption("即時空位未知；與各行程地點的距離及步行時間尚未查核。")
            if p.get("rate_rule",{}).get("billing_basis"):st.caption(p["rate_rule"]["billing_basis"])
            if not compact and p.get("address") and answer["dataset"]!="demo":st.link_button("停車地圖 ↗",map_url(p["address"]),key=f"parking_map_{trip_version}",use_container_width=True)
            if not compact:
                with st.expander("停車費率與資料來源"):
                    for k,(label,url) in enumerate((("停車資料來源",p.get("source_url")),("費率來源",p.get("price_source_url")))):
                        if ui.public_link(url) and (k==0 or url!=p.get("source_url")):st.link_button(label+" ↗",url,key=f"parking_source_{trip_version}_{k}",use_container_width=True)

def plan_diff(old,new):
    a,b=answer_evidence(old),answer_evidence(new)
    oldrows={i["place_id"]:i for i in old["result"]["itinerary"]}
    newrows={i["place_id"]:i for i in new["result"]["itinerary"]}
    def name(d,k):return d.get(k,{}).get("name",k)
    diff=[]
    for k,i in oldrows.items():
        if k not in newrows:diff.append(("移除",name(a,k)))
        elif (i["start"],i["end"])!=(newrows[k]["start"],newrows[k]["end"]):diff.append(("調整時間",name(b,k)+f"　{i['start']}–{i['end']} → {newrows[k]['start']}–{newrows[k]['end']}"))
        else:diff.append(("保留",name(b,k)))
    for k in newrows:
        if k not in oldrows:diff.append(("新增",name(b,k)))
    op,np=old["result"].get("parking"),new["result"].get("parking")
    if op!=np:
        diff.append(("停車變更",(name(a,op["parking_id"]) if op else "無")+" → "+(name(b,np["parking_id"]) if np else "無符合方案")))
    st.markdown(ui.diff_cards(diff),unsafe_allow_html=True)


if "active_answer" in st.session_state:
    active=st.session_state.active_answer
    req=st.session_state.active_request
    active=st.session_state.active_answer
    result=active["result"]
    st.subheader("目前行程",anchor="current-plan")
    current_req=st.session_state.active_request
    version=1+st.session_state.replans
    elapsed=result.get("elapsed_window")
    header_req=current_req
    if elapsed:
        header_req={**current_req,"start_time":elapsed["effective_start"]}
        st.warning(f"原設定 {elapsed['requested_start']} 已經過去，本次只規劃 {elapsed['effective_start']}–{elapsed['end']} 的剩餘時間。要規劃完整時段，請改選未來日期。")
    st.markdown(ui.trip_header(header_req,version,mode_labels[active['dataset']]),unsafe_allow_html=True)
    if version>1:
        if result.get("outcome") in ("ready","conditional"):st.success("已更新行程："+current_req["event"])
        else:st.warning("僅更新目前可核對部分，仍有缺少項目："+current_req["event"])
    if active.get("google_evidence"):st.caption("Google Maps 地點資訊僅供目前查詢使用；重新規劃會重新查詢，不保存 Google 原始地點的舊版本。")
    st.markdown(ui.status_card(result.get("outcome",result["status"]),len(result["itinerary"]),len(result["unknowns"])),unsafe_allow_html=True)
    evidence=answer_evidence(active)
    if result.get("required_time_slots"):st.caption("本次行程目標："+ " → ".join(result["required_time_slots"])+"；預算為全天餐費合計，保留交通及休息時間。")
    if result.get("unplanned_gaps"):st.warning("尚未安排的長時段："+ "、".join(x["start"]+"–"+x["end"] for x in result["unplanned_gaps"]))
    if result.get("missing_components"):st.warning("尚缺必要項目："+"、".join(result["missing_components"]))
    if result.get("cross_districts"):st.info("已啟用鄰區備援："+"、".join(result["cross_districts"])+"。"+("站間路線已核對；出發點、停車接駁及實際路況仍須確認。" if active.get("route_verified") is True else "跨區交通時間尚未核對，請使用地圖確認。"))
    meal_items=[i for i in result["itinerary"] if evidence.get(i["place_id"],{}).get("category")=="餐飲"]
    leisure_items=[i for i in result["itinerary"] if evidence.get(i["place_id"],{}).get("category")!="餐飲"]
    meal=sum(i["estimated_cost_per_person"] or 0 for i in meal_items)
    meal_wait=any(i["estimated_cost_per_person"] is None for i in meal_items)
    leisure_wait=any(i["estimated_cost_per_person"] is None for i in leisure_items)
    browse_estimated=any(evidence.get(i["place_id"],{}).get("browse_assumption") for i in leisure_items)
    leisure=sum(i["estimated_cost_per_person"] or 0 for i in leisure_items)
    parking_fee=(result.get("parking") or {}).get("estimated_total_fee")
    park=parking_fee or 0
    meal_count=len(meal_items)
    leisure_count=len(leisure_items)
    any_cost_known=any(i["estimated_cost_per_person"] is not None for i in result["itinerary"]) or parking_fee is not None
    expected_meal=current_req["plan_type"] in ("餐飲","餐飲與休閒")
    expected_leisure=current_req["plan_type"] in ("休閒","餐飲與休閒")
    cost_incomplete=bool(result.get("missing_components")) or meal_wait or leisure_wait or (expected_meal and meal_count==0) or (expected_leisure and leisure_count==0) or (current_req["transport"]=="汽車" and parking_fee is None)
    with st.container(key="trip_metrics"):
        cols=st.columns(3)
        cols[0].metric("每人餐費",("待確認" if meal_wait else f"NT$ {meal}") if meal_count else ("尚未安排" if expected_meal else "不適用"))
        cols[1].metric("每人休閒費",("待確認" if leisure_wait else (f"預估 NT$ {leisure}" if browse_estimated else f"NT$ {leisure}")) if leisure_count else ("尚未安排" if expected_leisure else "不適用"))
        cols[2].metric("全團預估總費用",(f"已知 NT$ {(meal+leisure)*current_req['people']+park}" if cost_incomplete else f"NT$ {(meal+leisure)*current_req['people']+park}") if any_cost_known else "尚未估算")
    if browse_estimated:st.caption("休閒費及全團預估包含不購物之條件式估計，不是免費入場保證；選購商品、付費設施、入場費與低消另計。")
    if cost_incomplete:st.caption("已知費用只包含目前可估算項目，未確認費用不視為零。若只有停車已查到，總額僅包含停車。")
    if active["dataset"]=="live":
        if active.get("route_verified") is True:st.success(f"路線耗時已依所選交通方式核對（Google Maps，{active.get('route_calls',0)} 次查詢）。")
        elif len(result["itinerary"])>1:st.warning("路線耗時未全部核對；未啟用 Routes API 或查詢失敗時，不應把轉場留白當作真實交通耗時。")
    st.markdown("#### 行程時間軸")
    addresses=[evidence.get(i["place_id"],{}).get("address") for i in result["itinerary"]]
    if active["dataset"]!="demo" and len(addresses)>=2 and all(addresses):
        route_params={"api":1,"origin":addresses[0],"destination":addresses[-1],"travelmode":{"汽車":"driving","步行":"walking","大眾運輸":"transit"}.get(current_req["transport"],"walking")}
        if len(addresses)>2:route_params["waypoints"]="|".join(addresses[1:-1])
        st.link_button("查看整段行程路線 ↗","https://www.google.com/maps/dir/?"+urlencode(route_params),use_container_width=True,key=f"whole_route_{version}")
        st.caption("用地圖查看完整路線；出發地未提供、即時路況或實際交通仍須確認。")
    display_plan(active,current_req)
    visible_notes=[u for u in result["unknowns"] if "網路找到" not in u and "官方網站即時補查" not in u]
    if visible_notes:
        with st.expander("出發前注意事項",expanded=result.get("outcome","ready")!="ready"):
            for u in visible_notes:st.write("• "+u)
    if current_req.get("meal_preferences"):
        st.caption("已辨識餐飲偏好："+"；".join(k+"："+"、".join(v) for k,v in current_req["meal_preferences"].items()))
    if active["dataset"]=="live" and any(evidence.get(i["place_id"],{}).get("category")=="餐飲" for i in result["itinerary"]):
        st.subheader("只換一餐，其他保留")
        if st.session_state.get("targeted_feedback"):st.success(st.session_state["targeted_feedback"])
        with st.form("targeted_meal_replan"):
            change_text=st.text_input("想更換哪一餐？",placeholder="例如：我午餐想吃韓式料理，或晚餐換一家",max_chars=200)
            change_meal=st.form_submit_button("只更新這一餐",disabled=not (authorized and permit_plan),use_container_width=True)
        if change_meal:
            st.session_state.pop("targeted_feedback",None)
            from meal_style import target,preferences,meal_label
            choice,error=target(change_text,result["itinerary"],evidence)
            if error:st.warning(error)
            else:
                old,styles=choice; old_id=old["place_id"]
                newer=dict(current_req);newer["event"]="其他變動"
                prefs=dict(preferences(newer)); label=meal_label(old["start"],old["end"])
                if styles:prefs[label]=styles
                newer["meal_preferences"]=prefs
                newer["exclude_ids"]=list(dict.fromkeys(newer.get("exclude_ids",[])+[old_id]))
                prior_names=[];refresh_ids=[];independent_prior=[]
                for i in result["itinerary"]:
                    if i["place_id"]==old_id:continue
                    p=evidence.get(i["place_id"],{})
                    if google_row(p) and p.get("google_place_id"):refresh_ids.append((p["google_place_id"],p["category"]))
                    elif p.get("name"):
                        prior_names.append(p["name"])
                        if not google_row(p):independent_prior.append({**{k:p.get(k) for k in ("id","name","address","district","category","source_url","hours_source_url","price_source_url","retrieval_method")},"start":i["start"],"end":i["end"]})
                old_p=evidence.get(old_id,{})
                if not google_row(old_p):newer["exclude_names"]=list(dict.fromkeys(newer.get("exclude_names",[])+[x for x in (old_p.get("name"),old_p.get("address")) if x]))[:20]
                st.info("只替換 "+label+"（"+old["start"]+"–"+old["end"]+"），其他地點及時間重新核對後保持不變。")
                from day_plan import brand_key
                updated=execute(newer,active["dataset"],result,prior_names,refresh_google_ids=refresh_ids,target_meal_id=old_id,target_avoid_brand=brand_key(old_p) if not styles or set(styles).intersection(old_p.get("meal_styles",[])) else None,prior_independent=independent_prior,prior_meal_ids=[i["place_id"] for i in result["itinerary"] if evidence.get(i["place_id"],{}).get("category")=="餐飲"])
                if updated and updated["result"].get("targeted_replan_ok"):
                    st.session_state.active_answer=updated;st.session_state.active_request=newer
                    st.session_state.pop("previous_answer",None);st.session_state.pop("previous_request",None);st.session_state["revision_history"]=[]
                    st.session_state["targeted_feedback"]="已更新"+label+"（"+old["start"]+"–"+old["end"]+"）；其他 "+str(len(result["itinerary"])-1)+" 個停留點及原時段均已重新核對、保留。"
                    st.session_state.replans+=1;st.rerun()
                elif updated:
                    st.warning(updated["result"].get("targeted_failure_reason","未能確認同時段符合新菜系的餐廳，或其他原地點無法重新核對")+"；原行程未更動。")
                    if updated["result"].get("targeted_remaining_budget") is not None:st.caption(f"保留其他餐點後，剩餘每人餐費 NT$ {updated['result']['targeted_remaining_budget']}。")
                    if updated["result"].get("targeted_budget_suggestion"):st.info(f"另有同時段及菜系價格證據的候選；若你同意提高全天餐費至至少 NT$ {updated['result']['targeted_budget_suggestion']}／人，才可另行規劃；未自動放寬。")
                    else:st.caption("可改菜系、同意調整餐費或時段後再試；其他原地點不自動更換。")
                    missing_ids=set(updated["result"].get("targeted_unverified_prior",[]))
                    missing=[evidence.get(x["place_id"],{}).get("name","原地點")+"（"+x["start"]+"–"+x["end"]+"）" for x in result["itinerary"] if x["place_id"]!=old_id and x["place_id"] in missing_ids]
                    if missing:st.caption("尚未確認可原樣保留："+"、".join(missing))
    st.divider()
    st.subheader("臨時變更？",anchor="replan")
    st.markdown('<div class="pb-note"><b>Plan B 時刻</b>　遇到變動不用重來。選擇發生的事，再更新行程。非 Google 舊方案可保留供比較；Google 資料只重新查詢，舊原始內容不保存。</div>',unsafe_allow_html=True)
    event=st.radio("發生什麼變動？",["餐廳客滿","下雨","時間調整","停車超預算","其他變動"] if req["transport"]=="汽車" else ["餐廳客滿","下雨","時間調整","其他變動"],horizontal=True,key="change_event")
    ids=[i["place_id"] for i in active["result"]["itinerary"]]
    ev=answer_evidence(active)
    with st.form("replan"):
        exclude=""
        new_cap=int(req["parking_budget"])
        new_start=time.fromisoformat(req["start_time"]);new_end=time.fromisoformat(req["end_time"])
        new_notes=""
        if event=="餐廳客滿":
            meal_ids=[x for x in ids if ev.get(x,{}).get("category")=="餐飲"]
            exclude=st.selectbox("哪個餐廳客滿？",[""]+meal_ids,format_func=lambda x:ev.get(x,{}).get("name",x) if x else "請選擇",key="event_place")
            if not meal_ids:st.caption("目前沒有可替換餐廳，可改用其他變動或建立新行程。")
        elif event=="停車超預算":
            new_cap=st.number_input("新的停車總預算 NT$",0,500,int(req["parking_budget"]),step=10)
        elif event=="時間調整":
            c1,c2=st.columns(2)
            new_start=c1.time_input("新開始時間",time.fromisoformat(req["start_time"]),step=900)
            new_end=c2.time_input("新結束時間",time.fromisoformat(req["end_time"]),step=900)
        elif event=="其他變動":
            new_notes=st.text_area("你想怎麼改？",max_chars=200,placeholder="例如想改吃日式料理")
        else:
            st.caption("重新找適合雨天的室內行程，不會重新安排戶外活動。")
        go=st.form_submit_button("更新我的行程",disabled=not (authorized and permit_plan),type="primary",use_container_width=True)
    if go:
        newreq=dict(req)
        newreq["event"]=event
        if event=="餐廳客滿" and not exclude:
            st.warning("請先選擇客滿地點。")
        elif event=="停車超預算" and req["transport"]!="汽車":
            st.warning("此行程不是汽車交通。")
        elif event=="時間調整" and new_start>=new_end:
            st.warning("新結束時間必須晚於開始時間。")
        elif event=="其他變動" and not new_notes.strip():
            st.warning("請輸入你想調整的需求，再送出。")
        else:
            if event=="餐廳客滿":
                newreq["exclude_ids"]=list(dict.fromkeys(req["exclude_ids"]+[exclude]))
                p=ev.get(exclude,{})
                newreq["exclude_names"]=list(dict.fromkeys(req.get("exclude_names",[])+[x for x in (p.get("name"),p.get("address")) if x and not google_row(p)]))[:20]
            if event=="下雨":newreq["rain_active"]=True
            if event=="時間調整":newreq.update(start_time=new_start.strftime("%H:%M"),end_time=new_end.strftime("%H:%M"))
            if new_notes:
                newreq["notes"]=new_notes
                from meal_style import parse,preferences
                prefs=parse(new_notes)
                if prefs:newreq["meal_preferences"]=prefs if "通用" in prefs else {**preferences(req),**prefs}
            if event=="停車超預算":newreq["parking_budget"]=int(new_cap)
            revised=execute(newreq,active["dataset"],active["result"],[ev.get(x,{}).get("name",x) for x in ids if x not in newreq["exclude_ids"] and not is_google_id(x)])
            if revised is not None and revised["result"].get("outcome") in ("search_error","invalid_request","no_match"):
                st.warning("這次變更未取得可核對方案，原畫面保留供參考，不代表原方案在新情況下仍可執行。")
            elif revised is not None:
                st.session_state.pop("targeted_feedback",None)
                if active.get("google_evidence"):
                    st.session_state.pop("previous_answer",None)
                    st.session_state.pop("previous_request",None)
                    st.session_state["revision_history"]=[]
                else:
                    st.session_state.previous_answer=active
                    st.session_state.previous_request=req
                    st.session_state.setdefault("revision_history",[]).append({"event":event,"before":active,"request":req})
                st.session_state.active_request=newreq
                st.session_state.active_answer=revised
                st.session_state.replans+=1
                st.rerun()

    if "previous_answer" in st.session_state:
        st.subheader("行程變更前後對照",anchor="plan-changes")
        st.caption("先查看變動摘要，再比對舊版與最新版。原行程僅供參考。")
        plan_diff(st.session_state.previous_answer,active)
        left,right=st.columns(2)
        with left:
            st.caption("原行程（已被更新，請勿照舊執行）")
            display_plan(st.session_state.previous_answer,st.session_state.get("previous_request",req),compact=True)
        with right:
            st.caption("更新後")
            display_plan(active,st.session_state.active_request,compact=True)
        if len(st.session_state.get("revision_history",[]))>1:
            with st.expander("較早的行程版本"):
                for h in st.session_state.revision_history[:-1]:
                    st.write(h["event"])
                    display_plan(h["before"],h["request"],compact=True)
    if evidence:
        from live_data import candidate_fits
        chosen={i["place_id"] for i in result["itinerary"]}
        alternatives=[p for p in evidence.values() if p.get("category") in ("室內休閒","戶外休閒") and p["id"] not in chosen and candidate_fits(p,current_req)]
        from leisure import constraint_reason
        blocked=[p for p in evidence.values() if p.get("category") in ("室內休閒","戶外休閒") and constraint_reason(p,current_req)]
        if blocked:
            from leisure import selected,tags
            matching=[p for p in blocked if not selected(current_req) or set(selected(current_req)).intersection(tags(p))]
            mismatched=[p for p in blocked if p not in matching]
            if matching:
                with st.expander("符合活動類型，但票價／場次／預算尚未確認（未安排）",expanded=bool(result.get("missing_components"))):
                    for n,p in enumerate(matching):
                        st.write(p["name"],constraint_reason(p,current_req),("Google Maps" if google_row(p) else "公開來源"))
                        st.caption((p.get("activity_fee_reason") or p.get("opening_hours") or "營業時段待確認")+"；請核對實際每人票價、活動時長或當日場次，再決定是否加入。")
                        if ui.public_link(p.get("source_url")):st.link_button("查看場館／票價來源 ↗",p["source_url"],key=f"blocked_leisure_{version}_{n}")
            if mismatched:
                with st.expander("不符合所選活動類型（不作推薦）"):
                    for p in mismatched:st.write(p["name"],constraint_reason(p,current_req),("Google Maps" if google_row(p) else "公開來源"))
        if alternatives:
            with st.expander("其他可考慮的休閒地點（時段相符，門票另計）",expanded=True):
                for n,p in enumerate(alternatives):
                    price=p.get("price_max")
                    st.write(p["name"],p.get("address",""),"不購物估計 NT$ 0（入場待核對）" if p.get("browse_assumption") else ("費用待確認（不是免費）" if price is None else f"每人預估費用 NT$ {price}"))
                    st.caption(("Google Maps｜" if google_row(p) else "")+p.get("opening_hours","")+"；若為戶外仍需核對天氣與實際停留時段。")
                    if ui.public_link(p.get("source_url")):st.link_button("查看地點 ↗",p["source_url"],key=f"leisure_alternative_{version}_{n}")
    if (result["status"]!="planned" or active.get("google_evidence")) and evidence:
        with st.expander("已查到的候選資料（不代表已排入行程）"):
            for n,p in enumerate(evidence.values()):
                amount=p.get("price_max",p.get("estimated_total_fee"))
                st.write(p["name"],("NT$ "+str(amount)) if amount is not None else "價格待確認")
                if google_row(p):st.caption("Google Maps｜"+p.get("price_basis","")+"｜"+p.get("opening_hours",""))
                if ui.public_link(p.get("source_url")):st.link_button("候選資料來源 ↗",p["source_url"],key=f"candidate_source_{version}_{n}",use_container_width=True)
    unknown_candidates=list({p["id"]:p for t in active["trace"] for p in t.get("results",{}).get("unknown_candidates",[]) if not (p["id"] in evidence and evidence[p["id"]].get("price_max") is not None and evidence[p["id"]].get("schedule_windows"))}.values())
    if unknown_candidates:
        with st.expander("找到但尚未能排入的真實候選（價格或時段未知）"):
            for p in unknown_candidates:
                st.write(p["name"],p.get("address"),p.get("price_max"),p.get("opening_hours"))
                if ui.public_link(p.get("source_url")):st.link_button("查看來源 ↗",p["source_url"],key=f"unknown_source_{version}_{p['id']}",use_container_width=True)
    with st.expander("技術與驗收紀錄｜Agent 工具軌跡",expanded=False):
        st.write(f"模型 {active['model_calls']} 次｜工具 {active['tool_calls']} 次｜Google Places {active.get('google_calls',0)} 次｜網路搜尋動作 {active.get('web_actions',0)} 次｜Token：輸入 {active['tokens']['input']} / 輸出 {active['tokens']['output']}")
        st.caption(f"其中 Agent 決策 {active.get('agent_model_calls',active['model_calls'])} 次｜工具內網路檢索模型 {active.get('web_model_calls',0)} 次。即時資料由已驗證的 Agent 工具觸發。")
        for u in result["unknowns"]:
            if "網路找到" in u or "官方網站即時補查" in u:st.write("• "+u)
        for j,t in enumerate(active["trace"],1):
            if t.get("origin")=="agent_function_call" and t.get("authorized"):
                st.markdown(f"**{j}. Agent 已選擇並授權 `{t['name']}`（第 {t['agent_round']} 次決策）**")
                st.caption("工具結果（非 Google 獨立來源）：「"+t["status"]+"」" if t["name"]=="search_places" and active["dataset"]=="live" else "工具結果：「"+t["status"]+"」")
                if t.get("google_local_candidate_count"):
                    st.caption(f"Google Places 另取得 {t['google_local_candidate_count']} 筆候選；{t['google_local_eligible_count']} 筆初步符合條件，交由本機排程驗證。非整體行程已完成，也不代表確認空位。")
            elif "parent_agent_round" in t:
                st.markdown(f"**{j}. ↳ 工具內部來源：`{t['name']}` — {t['status']}**")
                st.caption(f"由第 {t['parent_agent_round']} 次 Agent 決策觸發，非額外的 Agent 工具呼叫。")
            else:st.markdown(f"**{j}. {t['name']} — {t['status']}**")
            st.json(t,expanded=False)
        export=acceptance_export(active)
        if export is not active:st.caption("Google Maps 資料僅供當前畫面，不匯出原始地點內容。")
        st.download_button("下載驗收 JSON",data=__import__("json").dumps(export,ensure_ascii=False,indent=2),file_name="plan_b_acceptance.json",mime="application/json")

st.markdown('<div class="pb-foot"><b>PLAN B · 一起把計畫變成下一站。</b><br>行程依公開來源估算。實際營業、費用、路況、空位及供應以現場資訊為準。</div>',unsafe_allow_html=True)
calls_display.write(f"本次連線模型使用：{st.session_state.model_calls} 次")
replans_display.write(f"行程變更：{st.session_state.replans} 次")
