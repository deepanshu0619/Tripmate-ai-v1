import re
import uuid

import jwt
import streamlit as st
from langchain_core.messages import HumanMessage
from langgraph.types import Command

import chat_store
import pdf
from backend.config import JWT_ALGORITHM, JWT_SECRET
from graph import app
from models import Plan


def _render_markdown(text: str) -> None:
    text = re.sub(r"<br\s*/?>", "  \n", text, flags=re.IGNORECASE)
    text = re.sub(r"(?m)^([ \t]*)#{1,6}(?=[ \t]+\S)[ \t]*", r"\1#### ", text)
    st.markdown(text)


def _decode_user(token: str | None) -> str | None:
    if not token or not isinstance(token, str):
        return None
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    return subject if isinstance(subject, str) else None


def _persist(func, *args, **kwargs) -> None:
    """Run a chat-store write without interrupting the planner on failure."""
    try:
        func(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        st.session_state.setdefault("persist_errors", []).append(
            f"{type(exc).__name__}: {exc}"
        )


def _inject_theme() -> None:
    st.markdown(
        """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {
  --bg: #FAFAF9;
  --surface: #FFFFFF;
  --ink: #1C1917;
  --muted: #78716C;
  --border: rgba(0, 0, 0, 0.06);
  --peach: #EA580C;
  --peach-hover: #C74725;
  --accent: #2563EB;
  --sage: #F5F5F4;
}

html, body, [class*="css"], .stApp {
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;
}

.stApp {
  background: var(--bg);
  color: var(--ink);
}

#MainMenu, footer, [data-testid="stToolbar"] {
  visibility: hidden;
}

[data-testid="stSidebar"],
[data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"] {
  display: none !important;
}

header[data-testid="stHeader"] {
  background: transparent;
}

.block-container {
  padding-top: 2.75rem;
  padding-bottom: 3rem;
  max-width: 1120px;
}

/* Sidebar */
[data-testid="stSidebar"] {
  background: var(--surface);
  border-right: 1px solid var(--border);
}
[data-testid="stSidebar"] > div {
  background: var(--surface);
}

.tm-brand {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 15px;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 4px;
}
.tm-logo {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--peach);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  font-weight: 700;
  flex-shrink: 0;
}

.tm-user {
  margin-bottom: 4px;
}
.tm-user-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.tm-user-sub {
  font-size: 11px;
  color: var(--muted);
  margin-top: 2px;
}

/* Hero */
.tm-eyebrow {
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 1.5px;
  text-transform: uppercase;
  color: var(--muted);
}
.tm-title {
  font-size: 38px;
  line-height: 1.1;
  letter-spacing: -1.2px;
  font-weight: 600;
  color: var(--ink);
  margin: 8px 0 0;
}
.tm-sub {
  color: var(--muted);
  font-size: 14px;
  line-height: 1.7;
  max-width: 640px;
  margin-top: 10px;
}

/* Cards (bordered containers) */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 0.75rem;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
  padding: 0.35rem 0.5rem;
}
.tm-card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 2px;
}
.tm-card-title.muted {
  color: var(--muted);
}

/* Inputs */
.stTextInput input,
.stTextArea textarea {
  background: #fff;
  color: var(--ink);
  border: 1px solid var(--border);
  border-radius: 0.75rem;
}
.stTextInput input:focus,
.stTextArea textarea:focus {
  border-color: var(--peach);
  box-shadow: 0 0 0 3px rgba(234, 88, 12, 0.10);
}

/* Buttons */
.stButton > button,
.stDownloadButton > button {
  border-radius: 0.5rem;
  font-weight: 500;
  border: 1px solid transparent;
  transition: background-color 160ms ease, color 160ms ease;
}
.stButton > button[kind="primary"],
.stDownloadButton > button {
  background: var(--peach);
  color: #fff;
}
.stButton > button[kind="primary"]:hover,
.stDownloadButton > button:hover {
  background: var(--peach-hover);
  color: #fff;
}
.stButton > button[kind="secondary"] {
  background: var(--ink);
  color: #fff;
}
.stButton > button[kind="secondary"]:hover {
  background: #292524;
  color: #fff;
}

/* Typography */
h1, h2, h3, h4, h5, h6 {
  color: var(--ink);
  letter-spacing: -0.3px;
}
[data-testid="stCaptionContainer"] {
  color: var(--muted);
}
hr {
  border-color: var(--border);
}

/* Agent pills */
.tm-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin: 8px 0 2px;
}
.tm-pill {
  font-size: 11px;
  font-weight: 500;
  color: #4e6346;
  background: #f0f4ed;
  border: 1px solid #d4decf;
  border-radius: 20px;
  padding: 5px 10px;
}

/* Success panel */
.tm-success {
  background: #F0FDF4;
  border: 1px solid #BBF7D0;
  border-radius: 0.75rem;
  padding: 16px 18px;
}
</style>
""",
        unsafe_allow_html=True,
    )


st.set_page_config(
    page_title="TripMate - AI Travel Planner",
    layout="wide",
    initial_sidebar_state="collapsed",
)
_inject_theme()

auth_token = st.query_params.get("token", "") or ""
auth_user_id = _decode_user(auth_token)
if not auth_user_id:
    st.error("Please sign in through the TripMate web UI to access the planner.")
    st.stop()

user_id = auth_user_id
auth_profile = chat_store.get_user(user_id)

with st.sidebar:
    st.markdown(
        '<div class="tm-brand"><div class="tm-logo">T</div>TripMate</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="tm-eyebrow" style="margin-top:14px;">Session</div>',
        unsafe_allow_html=True,
    )

    display_name = "your account"
    if auth_profile:
        display_name = (
            auth_profile.get("name") or auth_profile.get("email") or display_name
        )
    st.markdown(
        f'<div class="tm-user"><div class="tm-user-name">{display_name}</div>'
        '<div class="tm-user-sub">Signed in</div></div>',
        unsafe_allow_html=True,
    )

    if "thread_id" not in st.session_state:
        st.session_state.thread_id = f"{user_id}_{uuid.uuid4().hex[:8]}"
    if st.button("New Thread"):
        st.session_state.thread_id = f"{user_id}_{uuid.uuid4().hex[:8]}"
        st.session_state.pop("waiting_for_approval", None)
        st.session_state.pop("latest_result", None)
        st.session_state.pop("history_conversation", None)

    st.caption(f"Thread: {st.session_state.thread_id}")

    try:
        recent_conversations = chat_store.list_conversations(user_id)
    except Exception as exc:  # noqa: BLE001
        recent_conversations = []
        st.session_state.setdefault("persist_errors", []).append(
            f"{type(exc).__name__}: {exc}"
        )

    if recent_conversations:
        st.markdown(
            '<div class="tm-eyebrow" style="margin-top:16px;">Recent trips</div>',
            unsafe_allow_html=True,
        )
        for convo in recent_conversations:
            title = (convo.get("title") or "New trip").strip()
            label = title if len(title) <= 32 else f"{title[:31]}…"
            active = st.session_state.thread_id == convo["id"]
            if st.button(f"{'• ' if active else ''}{label}", key=f"convo_{convo['id']}"):
                st.session_state.thread_id = convo["id"]
                st.session_state.pop("latest_result", None)
                st.session_state.pop("waiting_for_approval", None)
                st.session_state.history_conversation = convo["id"]
                st.rerun()

for _err in st.session_state.pop("persist_errors", []):
    st.warning(f"Chat history storage is unavailable: {_err}")

st.markdown('<div class="tm-eyebrow">AI Travel Planner</div>', unsafe_allow_html=True)
st.markdown('<h1 class="tm-title">Plan your next trip with TripMate</h1>', unsafe_allow_html=True)
st.markdown(
    '<p class="tm-sub">Describe where you want to go, your budget and preferences. '
    "A team of specialist agents will research flights, hotels, weather and routes, "
    "then draft an itinerary for your approval.</p>",
    unsafe_allow_html=True,
)
st.write("")

with st.container(border=True):
    if "travel_request" not in st.session_state:
        st.session_state.travel_request = st.query_params.get("q", "") or ""
    query = st.text_area(
        "Travel request",
        key="travel_request",
        label_visibility="collapsed",
        placeholder=(
            "Plan a 7-day trip from Delhi to Jaipur for 2 people, budget 15000 INR. "
            "I prefer budget hotels "
            "and no overnight flights."
        ),
        height=110,
    )
    st.info(
        "**For a better plan, include:**\n"
        "- Starting city and destination\n"
        "- Start date and end date, or the trip length in days/nights\n"
        "- Number of travellers\n"
        "- Total budget and currency (a bare amount like `15000` is treated as INR)\n"
        "- Preferences such as transport, hotel type, pace, and must-see activities\n\n"
        "If dates or trip length are missing, TripMate will ask instead of guessing."
    )
    if st.button("Create Plan", type="primary"):
        if not query.strip():
            st.warning("Enter a travel request first.")
        else:
            with st.spinner("Agents are planning..."):
                result = app.invoke(
                    {
                        "messages": [HumanMessage(content=query)],
                        "user_id": user_id,
                        "user_query": query,
                        "start_date_override": None,
                        "flight_results": "",
                        "hotel_results": "",
                        "weather_results": "",
                        "budget_results": "",
                        "itinerary": "",
                        "final_response": "",
                        "llm_calls": 0,
                        "research_calls": 0,
                        "revision_count": 0,
                    },
                    config={"configurable": {"thread_id": st.session_state.thread_id}},
                )

            st.session_state.latest_result = result
            st.session_state.waiting_for_approval = "__interrupt__" in result
            st.session_state.pop("history_conversation", None)

            if "__interrupt__" in result:
                draft_text = result["__interrupt__"][0].value.get("draft_itinerary", "")
                stage = "draft"
            else:
                draft_text = result.get("final_response") or result.get("approval_request", "")
                stage = "clarification" if result.get("needs_clarification") else "final"

            _persist(
                chat_store.ensure_conversation,
                st.session_state.thread_id,
                user_id,
                query,
            )
            _persist(
                chat_store.add_message,
                st.session_state.thread_id,
                "user",
                query,
            )
            _persist(
                chat_store.add_message,
                st.session_state.thread_id,
                "assistant",
                draft_text or result.get("supervisor_reasoning", ""),
                {"stage": stage, "agents": result.get("selected_agents", [])},
            )

config = {"configurable": {"thread_id": st.session_state.thread_id}}

result = st.session_state.get("latest_result")

if result:
    interrupt_value = result["__interrupt__"][0].value if "__interrupt__" in result else {}
    plan_dict = result.get("plan") or interrupt_value.get("plan")
    is_clarification = bool(result.get("needs_clarification"))

    if "__interrupt__" in result:
        title = "Draft plan for approval"
        plan_text = interrupt_value.get("draft_itinerary") or result.get("approval_request", "")
    elif is_clarification:
        title = "A few details needed"
        plan_text = result.get("final_response", "")
    else:
        title = "Final travel plan"
        plan_text = result.get("final_response") or result.get("approval_request", "")

    st.write("")
    with st.container(border=True):
        st.markdown(f'<div class="tm-card-title">{title}</div>', unsafe_allow_html=True)
        _render_markdown(plan_text)

    if plan_dict:
        try:
            plan = Plan.model_validate(plan_dict)
            st.download_button(
                "Download PDF",
                data=pdf.build_pdf(plan),
                file_name=pdf.pdf_filename(plan),
                mime="application/pdf",
            )
        except Exception as exc:  # noqa: BLE001
            st.caption(f"PDF export unavailable: {type(exc).__name__}")


history_thread = st.session_state.get("history_conversation")
if history_thread:
    try:
        history_messages = chat_store.get_messages(history_thread)
    except Exception as exc:  # noqa: BLE001
        history_messages = []
        st.warning(f"Could not load conversation history: {exc}")
    if history_messages:
        with st.expander("Conversation history", expanded=False):
            for message in history_messages:
                role = "You" if message.get("role") == "user" else "TripMate"
                st.markdown(f"**{role}**")
                _render_markdown(message.get("content", ""))
                st.divider()


if st.session_state.get("waiting_for_approval"):
    st.write("")
    with st.container(border=True):
        st.markdown('<div class="tm-card-title">Approve or request changes</div>', unsafe_allow_html=True)
        approved = st.radio("Approve this plan?", ["Yes", "No, revise it"], horizontal=True)
        feedback = st.text_area(
            "What should change?",
            disabled=approved == "Yes",
            placeholder="e.g. use the budget hotel, switch to the train, remove Amber Fort",
        )

        if st.button("Submit Approval"):
            with st.spinner("Updating the plan..."):
                final_result = app.invoke(
                    Command(
                        resume={
                            "approved": approved == "Yes",
                            "feedback": feedback,
                        }
                    ),
                    config=config,
                )
            st.session_state.latest_result = final_result
            st.session_state.waiting_for_approval = "__interrupt__" in final_result
            _persist(
                chat_store.add_message,
                st.session_state.thread_id,
                "user",
                "Approved the itinerary."
                if approved == "Yes"
                else f"Revise: {feedback}".strip(),
                {"stage": "approval", "approved": approved == "Yes"},
            )
            if "__interrupt__" in final_result:
                assistant_text = (
                    final_result["__interrupt__"][0].value.get("draft_itinerary", "")
                )
                stage = "draft"
            else:
                assistant_text = final_result.get("final_response", "")
                stage = "final"
            if assistant_text:
                _persist(
                    chat_store.add_message,
                    st.session_state.thread_id,
                    "assistant",
                    assistant_text,
                    {"stage": stage},
                )
            st.rerun()
