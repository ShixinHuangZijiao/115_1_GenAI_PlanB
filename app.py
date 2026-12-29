"""Plan B Streamlit app; real model requests gated by administrator test token."""
import hmac
import os
from pathlib import Path
from threading import Lock
from datetime import datetime, date, time, timedelta
from dotenv import load_dotenv
import streamlit as st
from tools import DISTRICTS, TAIPEI
from agent import run_agent, MAX_ROUNDS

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
        n=min(MAX_ROUNDS,remaining,200-ledger["used"])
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

dataset=st.radio("資料模式",["real","demo"],format_func=lambda x:"真實公開資料快照" if x=="real" else "固定驗收資料（虛構）",horizontal=True)
now=datetime.now(TAIPEI).date() if dataset=="real" else date(2026,12,29)
st.caption("真實模式限中正、文山、新店已收錄資料，不是即時全網搜尋；固定驗收模式僅文山區，非真實商家。兩種模式均使用真實模型。")
with st.form("initial"):
    a,b,c=st.columns(3)
    district=a.selectbox("行政區",DISTRICTS if dataset=="real" else ["文山區"])
    day=b.date_input("日期",value=now,min_value=now,max_value=now+timedelta(days=2),key="date_"+dataset)
    people=c.number_input("人數",min_value=1,max_value=6,value=2,step=1)
    a,b,c=st.columns(3)
    start=a.time_input("開始",time(18,0),step=900)
    end=b.time_input("結束",time(21,0),step=900)
    budget=c.number_input("每人餐費上限 NT$",100,1500,400,step=50)
    a,b=st.columns(2)
    transport=a.selectbox("交通",["步行","大眾運輸","汽車"])
    parking_budget=b.number_input("停車總費用上限 NT$",0,500,80,step=10)
    plan_type=st.selectbox("行程內容",["餐飲","休閒","餐飲與休閒"])
    notes=st.text_area("額外需求（選填）",max_chars=200,placeholder="例如想先吃飯，再找室內景點")
    submit=st.form_submit_button("開始規劃",disabled=not authorized or st.session_state.model_calls>=30,type="primary")

def execute(req,data,prior=None):
    if not authorized:return None
    n=reserve(30-st.session_state.model_calls)
    if not n:
        st.error("目前模型測試額度已使用完畢。")
        return None
    used=n
    try:
        from openai import OpenAI
        client=OpenAI(api_key=key,max_retries=0,timeout=30)
        with st.spinner("Agent 正在自主查詢與檢查..."):
            answer=run_agent(client,model,req,dataset=data,previous=prior,round_budget=n)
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
    answer=execute(req,dataset)
    if answer is not None:
        st.session_state.active_request=req
        st.session_state.active_answer=answer
        st.session_state.pop("previous_answer",None)
        st.session_state.replans=0
if "active_answer" in st.session_state:
    active=st.session_state.active_answer
    req=st.session_state.active_request
    st.markdown("---")
    st.subheader("行程變動")
    st.caption("事件沿用原行程條件；僅依明確輸入變更。")
    with st.form("replan"):
        event=st.selectbox("發生什麼變動？",["餐廳客滿","下雨","停車超預算"])
        # Exclusion choices are derived from the current plan, not free-form arbitrary IDs.
        ids=[i["place_id"] for i in active["result"]["itinerary"]]
        exclude=st.selectbox("客滿地點（客滿事件才使用）",[""]+ids)
        new_cap=st.number_input("停車新預算（停車超預算事件才使用）",0,500,int(req["parking_budget"]),step=10)
        go=st.form_submit_button("重新規劃",disabled=not authorized or st.session_state.replans>=5 or st.session_state.model_calls>=30)
    if go:
        newreq=dict(req)
        newreq["event"]=event
        if event=="餐廳客滿" and not exclude:
            st.warning("請先選擇客滿地點。")
        elif event=="停車超預算" and req["transport"]!="汽車":
            st.warning("此行程不是汽車交通。")
        else:
            if event=="餐廳客滿":newreq["exclude_ids"]=list(dict.fromkeys(req["exclude_ids"]+[exclude]))
            if event=="停車超預算":newreq["parking_budget"]=int(new_cap)
            revised=execute(newreq,active["dataset"],active["result"])
            if revised is not None:
                st.session_state.previous_answer=active
                st.session_state.active_request=newreq
                st.session_state.active_answer=revised
                st.session_state.replans+=1
    active=st.session_state.active_answer
    result=active["result"]
    st.subheader("規劃結果")
    st.caption("固定驗收資料（虛構）" if active["dataset"]=="demo" else "真實公開資料快照")
    labels={"planned":"已產生可核對方案","partial":"部分完成／尚有缺漏","insufficient":"目前資料不足"}
    st.info(labels[result["status"]])
    evidence={}
    for x in active["trace"]:
        for p in x["results"].get("results",[]):evidence[p["id"]]=p
    total=0
    for i in result["itinerary"]:
        p=evidence[i["place_id"]]
        st.markdown(f"**{i['start']} - {i['end']}｜{p['name']}**")
        st.write(p.get("address") or "地址待確認",f"預估每人 NT$ {i['estimated_cost_per_person']}")
        if p.get("price_basis"):st.caption(p["price_basis"])
        st.caption(f"營業公告：{p['opening_hours']}｜查核：{p['checked_at']}")
        if p.get("source_url"):st.link_button("地點來源",p["source_url"])
        if p.get("price_source_url") and p["price_source_url"]!=p.get("source_url"):st.link_button("價格來源",p["price_source_url"])
        if p["category"]=="餐飲":total+=i["estimated_cost_per_person"]
    if result["itinerary"]:st.metric("每人預估餐費",f"NT$ {total}")
    if result["parking"]:
        p=evidence[result["parking"]["parking_id"]]
        st.write("停車場",p["name"],p.get("address"),"預估總費用 NT$",result["parking"]["estimated_total_fee"])
        st.caption("即時空位未知："+p["rate_rule"]["billing_basis"])
        if p.get("source_url"):st.link_button("停車費來源",p["source_url"])
    for u in result["unknowns"]:st.write("• "+u)
    if "previous_answer" in st.session_state:
        with st.expander("變更前後比較"):
            left,right=st.columns(2)
            left.write("變更前");left.json(st.session_state.previous_answer["result"])
            right.write("變更後");right.json(result)
    if result["status"]!="planned" and evidence:
        with st.expander("已查到的候選資料（不代表已排入行程）"):
            for p in evidence.values():
                st.write(p["name"],p.get("price_max",p.get("estimated_total_fee")),"元")
                if p.get("source_url"):st.link_button("候選資料來源："+p["id"],p["source_url"])
    st.subheader("Agent 工具軌跡")
    st.write(f"模型 {active['model_calls']} 次｜工具 {active['tool_calls']} 次｜Token：輸入 {active['tokens']['input']} / 輸出 {active['tokens']['output']}")
    for j,t in enumerate(active["trace"],1):
        with st.expander(f"{j}. {t['name']} — {t['status']}"):
            st.json(t)
    st.download_button("下載驗收 JSON",data=__import__("json").dumps(active,ensure_ascii=False,indent=2),file_name="plan_b_acceptance.json",mime="application/json")
calls_display.write(f"本次連線模型使用：{st.session_state.model_calls}/30")
replans_display.write(f"行程變更：{st.session_state.replans}/5")
