"""Plan B Streamlit app; real model requests gated by administrator test token."""
import hmac
import re
import os
from pathlib import Path
from threading import Lock
from datetime import datetime, date, time, timedelta
from dotenv import load_dotenv
import streamlit as st
from tools import DISTRICTS, TAIPEI
from agent import run_agent, MAX_API_CALLS
from urllib.parse import urlencode

load_dotenv(Path(__file__).resolve().parent / ".env")
st.set_page_config(page_title="Plan B",page_icon="🗺️",layout="wide")
st.title("Plan B｜AI 外出行程變更代理人")
st.caption("先規劃，再應變。模型自主選擇查詢工具，程式核對來源、時間和費用。")

def setting(name):
    value=os.getenv(name,"")
    if value:return value
    try:return str(st.secrets.get(name,""))
    except Exception:return ""

@st.cache_resource
def global_budget():return {"lock":Lock(),"used":0}
def reserve(remaining):
    ledger=global_budget()
    with ledger["lock"]:
        n=min(MAX_API_CALLS,remaining,200-ledger["used"])
        if n<1:return 0
        ledger["used"]+=n
        return n
def release(reserved,used):
    ledger=global_budget()
    with ledger["lock"]:ledger["used"]-=max(0,reserved-used)

key,model,token=setting("OPENAI_API_KEY"),setting("OPENAI_MODEL"),setting("SMOKE_TEST_TOKEN")
provided=st.sidebar.text_input("管理者測試碼",type="password")
authorized=bool(key and model and token and provided and hmac.compare_digest(provided.encode(),token.encode()))
if not key or not model or not token:st.warning("尚未設定 API 測試環境，請管理者設定 Secrets。")
elif not authorized:st.info("輸入原先設定的測試碼即可啟用真實模型；未輸入不會消耗 API。")
st.sidebar.caption("本階段保留開發測試保護；資料工具本身不耗用模型額度。")
st.session_state.setdefault("model_calls",0)
st.session_state.setdefault("replans",0)
calls_display=st.sidebar.empty()
calls_display.write(f"本次連線模型使用：{st.session_state.model_calls}/30")
replans_display=st.sidebar.empty()
replans_display.write(f"行程變更：{st.session_state.replans}/5")
st.sidebar.caption("另有本服務程序最多200次模型呼叫的測試上限；重啟會重置，非實際費用硬上限。")

mode_labels={"live":"即時網路搜尋","real":"已查核公開資料快照","demo":"固定驗收資料（虛構）"}
dataset=st.radio("資料模式",["live","real","demo"],format_func=lambda x:mode_labels[x],horizontal=True)
now=date(2026,12,29) if dataset=="demo" else datetime.now(TAIPEI).date()
st.caption("即時模式每次規劃或變更都查網路來源，未證實的價格、時段不排入。中正、文山、新店先行；查詢當下的網路資料不等於店家即時空位。")
if dataset=="real":st.warning("備用快照模式：資料非即時，營業資訊可能過期。")
if dataset=="demo":st.info("固定驗收模式：商家為虛構，僅供測試。")
with st.form("initial"):
    a,b,c=st.columns(3)
    district=a.selectbox("行政區",["文山區"] if dataset=="demo" else DISTRICTS)
    day=b.date_input("日期",value=now,min_value=now,max_value=now+timedelta(days=2),key="date_"+dataset)
    people=c.number_input("人數",min_value=1,max_value=6,value=2,step=1)
    a,b,c=st.columns(3)
    current=datetime.now(TAIPEI)
    future=(current+timedelta(minutes=15-current.minute%15)).replace(second=0,microsecond=0)
    first=time(18,0) if dataset!="live" or day>current.date() or current.hour<18 else min(future.time(),time(23,30))
    start=a.time_input("開始",first,step=900)
    last=time(21,0) if first<time(21,0) else time(23,45)
    end=b.time_input("結束",last,step=900)
    budget=c.number_input("每人餐費上限 NT$",100,1500,400,step=50)
    a,b=st.columns(2)
    transport=a.selectbox("交通",["步行","大眾運輸","汽車"])
    parking_budget=b.number_input("停車總費用上限 NT$",0,500,80,step=10)
    plan_type=st.selectbox("行程內容",["餐飲","休閒","餐飲與休閒"])
    notes=st.text_area("額外需求（選填）",max_chars=200,placeholder="例如想先吃飯，再找室內景點")
    submit=st.form_submit_button("開始規劃",disabled=not authorized or st.session_state.model_calls>=30,type="primary")

def execute(req,data,prior=None,prior_names=()):
    if not authorized:return None
    n=reserve(30-st.session_state.model_calls)
    if data=="live" and n<3:
        release(n,0)
        st.error("即時搜尋需要至少三次剩餘模型額度。")
        return None
    if not n:
        st.error("目前模型測試額度已使用完畢。")
        return None
    used=n
    try:
        from openai import OpenAI
        client=OpenAI(api_key=key,max_retries=0,timeout=60)
        with st.spinner("Agent 正在自主查詢與檢查..."):
            answer=run_agent(client,model,req,dataset=data,previous=prior,round_budget=n,web_model=setting("OPENAI_WEB_SEARCH_MODEL") or model,previous_names=prior_names)
        used=answer["model_calls"]
        return answer
    except Exception:
        st.error("模型服務暫時失敗，未自動重試。")
        return None
    finally:
        st.session_state.model_calls+=used
        release(n,used)
if submit:
    req=dict(district=district,date=str(day),start_time=start.strftime("%H:%M"),end_time=end.strftime("%H:%M"),people=int(people),budget_per_person=int(budget),transport=transport,parking_budget=int(parking_budget),notes=notes,plan_type=plan_type,event="無",exclude_ids=[])
    if dataset=="live" and req["plan_type"]=="餐飲" and re.search(r"(再|接著|然後|之後).{0,12}(景點|休閒|室內|逛|看展|電影)",notes) and not re.search(r"(不需要|不要|不用).{0,6}(景點|休閒|室內|逛|看展|電影)",notes):
        req["plan_type"]="餐飲與休閒"
        st.info("已依額外需求調整為餐飲與休閒。")
    answer=execute(req,dataset)
    if answer is not None:
        st.session_state.active_request=req
        st.session_state.active_answer=answer
        st.session_state.pop("previous_answer",None)
        st.session_state.pop("previous_request",None)
        st.session_state["revision_history"]=[]
        st.session_state.replans=0
def answer_evidence(answer):
    return {p["id"]:p for t in answer.get("trace",[]) for p in t.get("results",{}).get("results",[])}

def map_url(address,origin=None,transport="步行"):
    if origin:
        return "https://www.google.com/maps/dir/?"+urlencode({"api":1,"origin":origin,"destination":address,"travelmode":{"汽車":"driving","步行":"walking","大眾運輸":"transit"}.get(transport,"walking")})
    return "https://www.google.com/maps/search/?"+urlencode({"api":1,"query":address})

def display_plan(answer,request,compact=False):
    result=answer["result"]
    evidence=answer_evidence(answer)
    if not result["itinerary"]:st.warning("目前沒有可核對的行程。")
    prev_addr=None
    for j,i in enumerate(result["itinerary"]):
        p=evidence.get(i["place_id"],{})
        name=p.get("name",i["place_id"])
        addr=p.get("address","")
        with st.container(border=True):
            st.markdown(f"**{i['start']} → {i['end']}　{name}**")
            st.caption(p.get("category","")+"　"+addr)
            st.write(f"每人預估 NT$ {i['estimated_cost_per_person']}" if i["estimated_cost_per_person"] is not None else "暫定地點：費用待確認（不代表免費）")
            if not compact:
                if p.get("price_basis"):st.caption("價格依據："+p["price_basis"])
                st.caption(f"營業依據：{p.get('opening_hours') or '未知'}｜查詢：{p.get('checked_at','未知')}"+("｜直接解析官方網站" if p.get("retrieval_method")=="official_http" else ""))
                urls=[("地點來源",p.get("source_url")),("價格來源",p.get("price_source_url")),("營業來源",p.get("hours_source_url"))]
                shown=set()
                for label,url in urls:
                    if url and url not in shown:
                        st.markdown(f"[{label}]({url})")
                        shown.add(url)
                if addr and answer["dataset"]!="demo":
                    st.markdown(f"[{'上一站到此處路線' if prev_addr else '開啟地圖'}]({map_url(addr,prev_addr,request['transport'])})")
                    if prev_addr:st.caption("行程預留至少15分鐘，實際交通時間請查看地圖。")
        prev_addr=addr or prev_addr
    parking=result.get("parking")
    if parking:
        p=evidence.get(parking["parking_id"],{})
        with st.container(border=True):
            st.markdown("**停車｜"+p.get("name",parking["parking_id"])+"**")
            st.write(p.get("address",""),"預估總費用 NT$",parking["estimated_total_fee"])
            st.caption("空位未知；"+p.get("rate_rule",{}).get("billing_basis",""))
            if not compact and p.get("source_url"):st.markdown(f"[停車資料來源]({p['source_url']})")
            if not compact and p.get("price_source_url") and p["price_source_url"]!=p.get("source_url"):st.markdown(f"[費率來源]({p['price_source_url']})")

def plan_diff(old,new):
    a,b=answer_evidence(old),answer_evidence(new)
    oldrows={i["place_id"]:i for i in old["result"]["itinerary"]}
    newrows={i["place_id"]:i for i in new["result"]["itinerary"]}
    def name(d,k):return d.get(k,{}).get("name",k)
    for k,i in oldrows.items():
        if k not in newrows:st.write("移除｜"+name(a,k))
        elif (i["start"],i["end"])!=(newrows[k]["start"],newrows[k]["end"]):st.write("調整時間｜"+name(b,k)+f"　{i['start']}–{i['end']} → {newrows[k]['start']}–{newrows[k]['end']}")
        else:st.write("保留｜"+name(b,k))
    for k in newrows.keys()-oldrows.keys():st.write("新增｜"+name(b,k))
    op,np=old["result"].get("parking"),new["result"].get("parking")
    if op!=np:
        st.write("停車變更｜"+(name(a,op["parking_id"]) if op else "無")+" → "+(name(b,np["parking_id"]) if np else "無符合方案"))

if "active_answer" in st.session_state:
    active=st.session_state.active_answer
    req=st.session_state.active_request
    st.markdown("---")
    st.subheader("行程變動")
    st.caption("以目前行程為基礎。即時模式將重新搜尋；留下仍符合的安排，替換受影響項目。")
    with st.form("replan"):
        event=st.selectbox("發生什麼變動？",["餐廳客滿","下雨","停車超預算","時間調整","其他變動"])
        # Exclusion choices are derived from the current plan, not free-form arbitrary IDs.
        ids=[i["place_id"] for i in active["result"]["itinerary"]]
        ev=answer_evidence(active)
        exclude=st.selectbox("客滿地點（客滿事件才使用）",[""]+ids,format_func=lambda x:ev.get(x,{}).get("name",x) if x else "請選擇")
        new_cap=st.number_input("停車新預算（停車超預算事件才使用）",0,500,int(req["parking_budget"]),step=10)
        c1,c2=st.columns(2)
        new_start=c1.time_input("新開始時間（時間調整）",time.fromisoformat(req["start_time"]),step=900)
        new_end=c2.time_input("新結束時間（時間調整）",time.fromisoformat(req["end_time"]),step=900)
        new_notes=st.text_area("其他變動需求（選填）",max_chars=200,placeholder="例如想改吃日式料理")
        go=st.form_submit_button("重新規劃",disabled=not authorized or st.session_state.replans>=5 or st.session_state.model_calls>=30)
    if go:
        newreq=dict(req)
        newreq["event"]=event
        if event=="餐廳客滿" and not exclude:
            st.warning("請先選擇客滿地點。")
        elif event=="停車超預算" and req["transport"]!="汽車":
            st.warning("此行程不是汽車交通。")
        elif event=="時間調整" and new_start>=new_end:
            st.warning("新結束時間必須晚於開始時間。")
        else:
            if event=="餐廳客滿":
                newreq["exclude_ids"]=list(dict.fromkeys(req["exclude_ids"]+[exclude]))
                p=ev.get(exclude,{})
                newreq["exclude_names"]=list(dict.fromkeys(req.get("exclude_names",[])+[x for x in (p.get("name"),p.get("address")) if x]))[:20]
            if event=="時間調整":newreq.update(start_time=new_start.strftime("%H:%M"),end_time=new_end.strftime("%H:%M"))
            if new_notes:newreq["notes"]=new_notes
            if event=="停車超預算":newreq["parking_budget"]=int(new_cap)
            revised=execute(newreq,active["dataset"],active["result"],[ev.get(x,{}).get("name",x) for x in ids if x not in newreq["exclude_ids"]])
            if revised is not None:
                st.session_state.previous_answer=active
                st.session_state.previous_request=req
                st.session_state.setdefault("revision_history",[]).append({"event":event,"before":active,"request":req})
                st.session_state.active_request=newreq
                st.session_state.active_answer=revised
                st.session_state.replans+=1
    active=st.session_state.active_answer
    result=active["result"]
    st.subheader("目前行程")
    st.caption(mode_labels[active["dataset"]]+"｜"+st.session_state.active_request["date"]+"｜"+st.session_state.active_request["event"]+"｜"+st.session_state.active_request["plan_type"])
    labels={"planned":"已產生可核對方案","partial":"部分完成／尚有缺漏","insufficient":"目前資料不足"}
    st.info(labels[result["status"]])
    evidence=answer_evidence(active)
    display_plan(active,st.session_state.active_request)
    meal=sum(i["estimated_cost_per_person"] for i in result["itinerary"] if evidence.get(i["place_id"],{}).get("category")=="餐飲")
    leisure_wait=any(i["estimated_cost_per_person"] is None for i in result["itinerary"])
    leisure=sum(i["estimated_cost_per_person"] or 0 for i in result["itinerary"] if evidence.get(i["place_id"],{}).get("category")!="餐飲")
    park=(result.get("parking") or {}).get("estimated_total_fee",0)
    cols=st.columns(3)
    cols[0].metric("每人餐費",f"NT$ {meal}" if any(evidence.get(i["place_id"],{}).get("category")=="餐飲" for i in result["itinerary"]) else "尚未安排")
    cols[1].metric("每人休閒費",("待確認" if leisure_wait else f"NT$ {leisure}") if result["itinerary"] else "尚未估算")
    cols[2].metric("全團預估總費用",(f"已知 NT$ {(meal+leisure)*st.session_state.active_request['people']+park}" if leisure_wait else f"NT$ {(meal+leisure)*st.session_state.active_request['people']+park}") if result["itinerary"] else "尚未估算")
    for u in result["unknowns"]:st.write("• "+u)
    if "previous_answer" in st.session_state:
        st.subheader("行程變更前後對照")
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
    if result["status"]!="planned" and evidence:
        with st.expander("已查到的候選資料（不代表已排入行程）"):
            for p in evidence.values():
                st.write(p["name"],p.get("price_max",p.get("estimated_total_fee")),"元")
                if p.get("source_url"):st.link_button("候選資料來源："+p["id"],p["source_url"])
    unknown_candidates=list({p["id"]:p for t in active["trace"] for p in t.get("results",{}).get("unknown_candidates",[])}.values())
    if unknown_candidates:
        with st.expander("找到但尚未能排入的真實候選（價格或時段未知）"):
            for p in unknown_candidates:
                st.write(p["name"],p.get("address"),p.get("price_max"),p.get("opening_hours"))
                if p.get("source_url"):st.markdown(f"[{p['name']} 來源]({p['source_url']})")
    st.subheader("Agent 工具軌跡")
    st.write(f"模型 {active['model_calls']} 次｜工具 {active['tool_calls']} 次｜網路搜尋動作 {active.get('web_actions',0)} 次｜Token：輸入 {active['tokens']['input']} / 輸出 {active['tokens']['output']}")
    for j,t in enumerate(active["trace"],1):
        with st.expander(f"{j}. {t['name']} — {t['status']}"):
            st.json(t)
    st.download_button("下載驗收 JSON",data=__import__("json").dumps(active,ensure_ascii=False,indent=2),file_name="plan_b_acceptance.json",mime="application/json")
calls_display.write(f"本次連線模型使用：{st.session_state.model_calls}/30")
replans_display.write(f"行程變更：{st.session_state.replans}/5")
