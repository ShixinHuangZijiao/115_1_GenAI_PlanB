"""Plan B deployment smoke check. Itinerary / Agent not implemented yet."""
import hmac
import os
from pathlib import Path
from threading import Lock
from dotenv import load_dotenv
import streamlit as st

load_dotenv(Path(__file__).resolve().parent / ".env")
st.set_page_config(page_title="Plan B", page_icon="🗺️")
st.title("Plan B｜AI 外出行程應變代理人")
st.caption("開發階段：部署骨架 · 尚未接入行程工具")

def setting(name: str) -> str:
    value = os.getenv(name, "")
    if value:
        return value
    try:
        return str(st.secrets.get(name, ""))
    except Exception:
        return ""

@st.cache_resource
def smoke_budget():
    return {"lock": Lock(), "used": False}

st.info("目前先測試環境與 OpenAI API 連線；Agent 與外部資料功能尚未完成。")
key = setting("OPENAI_API_KEY")
model = setting("OPENAI_MODEL")
token = setting("SMOKE_TEST_TOKEN")
budget = smoke_budget()
if not key or not model or not token:
    st.warning("尚未啟用真實 API 測試。請由管理者設定 Secrets。")
else:
    provided = st.text_input("管理者測試碼", type="password")
    authorized = bool(provided) and hmac.compare_digest(provided.encode(), token.encode())
    if st.button("測試 OpenAI API", disabled=not authorized or budget["used"]):
        with budget["lock"]:
            if budget["used"]:
                st.warning("本次服務啟動的測試額度已用完。")
                st.stop()
            budget["used"] = True
        try:
            from openai import OpenAI
            client = OpenAI(api_key=key, max_retries=0, timeout=30)
            response = client.responses.create(
                model=model, input="請只回覆：Plan B API OK",
                max_output_tokens=64, store=False,
            )
            st.session_state.smoke_result = response.output_text
        except Exception:
            st.session_state.smoke_error = True
if "smoke_result" in st.session_state:
    st.success("本次真實 API 呼叫成功")
    st.write(st.session_state.smoke_result)
if st.session_state.get("smoke_error"):
    st.error("API 呼叫失敗，請檢查設定及帳戶額度；未自動重試。")
st.caption(f"本次服務啟動 API 測試額度：{int(budget['used'])}/1")