"""Independent, session-only live verification for the user's demo key."""
import streamlit as st
from datetime import datetime, timedelta
from tools import TAIPEI
from routes import fetch_route

st.set_page_config(page_title="Plan B 路線測試（獨立版）",layout="centered")
st.title("Plan B｜Google Routes 路線驗證")
st.info("這是獨立測試頁，不會改動正式 Plan B。金鑰以密碼欄位輸入，只供本次查詢，不會寫入 GitHub 或記錄日誌。")
with st.form("route_smoke",clear_on_submit=True):
    key=st.text_input("Google Routes / Maps Demo Key",type="password")
    origin=st.text_input("起點",value="臺北市立圖書館景美分館")
    destination=st.text_input("終點",value="臺北市立動物園")
    mode=st.selectbox("交通方式",["步行","汽車","大眾運輸"])
    go=st.form_submit_button("驗證路線")
if go:
    if not key or not origin.strip() or not destination.strip():
        st.warning("請輸入金鑰、起點與終點。")
    elif st.session_state.get("route_test_calls",0)>=6:
        st.warning("本連線的測試次數已達上限。")
    else:
        now=datetime.now(TAIPEI)+timedelta(minutes=10)
        req={"date":now.date().isoformat(),"transport":mode}
        result=fetch_route(key,req,{"address":origin},{"address":destination},now.strftime("%H:%M"))
        st.session_state.route_test_calls=st.session_state.get("route_test_calls",0)+result.get("calls",0)
        if result["status"]=="ok":
            st.success("Google Routes API 真實查詢成功")
            st.metric("預估路線時間",str(result["minutes"])+" 分鐘")
            st.metric("路線距離",f"{result['distance_meters']/1000:.2f} 公里")
            st.write("規劃應保留至少",result["minutes"]+5,"分鐘")
            st.caption("Google Maps。路況及發車時間可能變動；步行路線可能缺人行道，請以現場安全為準。")
        else:
            st.error("沒有取得可核對路線；請確認金鑰適用 Routes API、今日免費額度及地點。")
            if result.get("http_status"):st.caption("HTTP "+str(result["http_status"]))
