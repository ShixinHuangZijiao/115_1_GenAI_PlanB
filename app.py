"""Plan B deployment skeleton. No itinerary or Agent claim until implemented."""
import os
import streamlit as st
from dotenv import load_dotenv
from pathlib import Path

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

st.info("目前先測試環境與 OpenAI API 連線；Agent 與外部資料功能尚未完成。")
if "smoke_calls" not in st.session_state:
    st.session_state.smoke_calls = 0
if st.button("測試 OpenAI API", disabled=st.session_state.smoke_calls >= 1):
    key = setting("OPENAI_API_KEY")
    model = setting("OPENAI_MODEL")
    if not key or not model:
        st.error("尚未設定 OPENAI_API_KEY 或 OPENAI_MODEL；未發送請求。")
    else:
        st.session_state.smoke_calls += 1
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
st.caption(f"本次 session API 請求：{st.session_state.smoke_calls}/1")
