"""Local-only Streamlit UI for FinSight's authenticated application service."""
from decimal import Decimal

import streamlit as st

from finsight.dashboard_state import (
    DashboardController, IDLE_TIMEOUT_SECONDS, MAX_SESSION_SECONDS,
)
from finsight.dashboard_policy import policy_for
from finsight.analytics_view import MONTHS
from finsight.dashboard_charts import render_analytics

CONTROLLER_KEY = "_finsight_local_dashboard_controller"
CREDENTIAL_KEY = "_finsight_login_input"
QUESTION_KEY = "_finsight_question_input"
NAV_KEY = "_finsight_workspace"
START_KEY = "_finsight_analytics_start"
END_KEY = "_finsight_analytics_end"
SAFE_SETTINGS = {
    "server.address": "127.0.0.1",
    "server.enableCORS": True,
    "server.enableXsrfProtection": True,
    "server.runOnSave": False,
    "browser.gatherUsageStats": False,
    "runner.fastReruns": False,
    "runner.enforceSerializableSessionState": False,
    "client.showErrorDetails": "none",
}

STATE_LABELS = {"empty": "No context", "verified": "Verified",
                "unverified": "Unverified", "unavailable": "Unavailable",
                "clarification_pending": "Awaiting clarification", "error": "Error"}



def _local_configuration():
    # Even if an environment variable/CLI flag overrides the repository
    # config, refuse login/render until the expected local settings apply.
    return all(st.get_option(key) == value for key, value in SAFE_SETTINGS.items())


def _controller():
    if CONTROLLER_KEY not in st.session_state:
        st.session_state[CONTROLLER_KEY] = DashboardController()
    return st.session_state[CONTROLLER_KEY]


def _clear_widgets():
    # Call only before widget creation, e.g., a callback or fresh rerun.
    for key in (CREDENTIAL_KEY, QUESTION_KEY, NAV_KEY, START_KEY, END_KEY):
        if key in st.session_state:
            del st.session_state[key]


def _sign_in():
    token = st.session_state.get(CREDENTIAL_KEY, "")
    st.session_state[CREDENTIAL_KEY] = ""
    if _local_configuration():
        _controller().sign_in(token)


def _sign_out():
    if _controller().sign_out():
        _clear_widgets()


def _reset():
    if _local_configuration():
        _controller().clear_conversation()
    st.session_state[QUESTION_KEY] = ""


def _refresh():
    if _local_configuration():
        _controller().refresh_health()


def _ask():
    question = st.session_state.get(QUESTION_KEY)
    st.session_state[QUESTION_KEY] = ""
    if _local_configuration() and question is not None:
        _controller().submit(question)


def _example(example_id):
    st.session_state[QUESTION_KEY] = ""
    if _local_configuration():
        _controller().submit_example(example_id)


def _navigate():
    if _local_configuration():
        _controller().select_workspace(st.session_state.get(NAV_KEY))


@st.fragment(run_every="15s")
def _session_heartbeat():
    """Local identity check only. Never calls PostgreSQL or OpenAI."""
    if not _local_configuration() or _controller().snapshot() is None:
        st.rerun()


def _login_panel(controller):
    left, right = st.columns([1.3, 1], gap="large")
    with left:
        st.title("FinSight")
        st.header("Conversational financial intelligence")
        st.markdown("Explore your authorized lending portfolio with financial questions.")
        st.caption("Local synthetic pilot · Read-only analytics")
        st.divider()
        st.markdown("**Financial Analyst** — all-product financial analytics")
        st.markdown("**Risk Analyst** — current Nano Loan risk metrics only")
        st.caption("Paid model execution is disabled in this dashboard.")
    with right:
        with st.container(border=True):
            st.subheader("Sign in")
            if controller.notice:
                st.info(controller.notice)
            with st.form("finsight_sign_in", clear_on_submit=True):
                st.text_input("FinSight credential", type="password", key=CREDENTIAL_KEY)
                st.form_submit_button("Sign in", type="primary", on_click=_sign_in,
                                      use_container_width=True)
            st.caption("Use your existing FinSight credential. No OpenAI API key is required here.")


def _sidebar(view):
    policy = policy_for(view.session.role, view.session.data_scope)
    # Never trust a stale or forged navigation value. This runs before the
    # radio is instantiated. Both the callback and the renderer check policy.
    if NAV_KEY in st.session_state and not policy.allows_page(st.session_state[NAV_KEY]):
        del st.session_state[NAV_KEY]
    with st.sidebar:
        st.title("FinSight")
        st.caption("Financial Intelligence")
        st.divider()
        st.markdown("**" + policy.role_label + "**")
        st.caption(policy.scope_label)
        st.caption("Synthetic data · Read-only")
        page = st.radio("Workspace", policy.pages, key=NAV_KEY, on_change=_navigate)
        st.divider()
        st.button("Clear conversation", key="fs_reset", on_click=_reset, use_container_width=True)
        st.button("Verify MCP health", key="fs_refresh", on_click=_refresh, use_container_width=True)
        st.button("Sign out", key="fs_logout", on_click=_sign_out, use_container_width=True)
        st.caption("Local session · Paid execution off")
        st.caption(f"Idle sign-out: {IDLE_TIMEOUT_SECONDS // 60} min · Maximum session: {MAX_SESSION_SECONDS // 3600} h")
    return page


def _session_summary(view):
    s = view.session
    left, mid, right = st.columns(3)
    left.metric("Latest verified snapshot", view.latest_snapshot_date)
    mid.metric("OpenAI requests", s.usage.api_requests)
    right.metric("Estimated API cost", f"${Decimal(s.usage.estimated_cost_usd):.2f}")
    st.caption("Snapshot date is from the last explicit MCP health check, not today's date.")


def _show_response(turn):
    # Plain text rendering only: never feed result text to HTML/markdown,
    # hyperlink, code execution, unsafe interpolation, or a chart parser.
    with st.chat_message("assistant"):
        st.text(turn.answer.replace("**", "").replace("\x60", ""))
        st.caption(f"Deterministic · {turn.mcp_attempts} MCP attempts · {turn.elapsed_seconds:.2f}s")


def _conversation(view):
    policy = policy_for(view.session.role, view.session.data_scope)
    st.subheader("Ask FinSight")
    chat, side = st.columns([2.25, 1], gap="large")
    with chat:
        if not view.responses:
            with st.container(border=True):
                st.markdown("**Start a conversation**")
                st.caption("Ask about authorized financial metrics, or choose an example.")
        else:
            for turn in view.responses:
                _show_response(turn)
        if view.notice:
            st.info(view.notice)
        st.chat_input("Ask a financial question", key=QUESTION_KEY, max_chars=4000,
                      on_submit=_ask)
        st.caption("The dashboard displays validated responses only; typed questions are not shown in the transcript.")
    with side:
        with st.container(border=True):
            st.subheader("Try a question")
            for example in policy.examples:
                st.button(example.label, key=f"fs_example_{example.example_id}",
                          help=example.question, on_click=_example,
                          args=(example.example_id,),
                          disabled=(example.requires_verified_context
                                    and view.session.context_state != "verified"),
                          use_container_width=True)
        with st.container(border=True):
            st.subheader("Conversation context")
            st.metric("Memory turns", view.session.memory_turns)
            st.text(STATE_LABELS[view.session.context_state])
            if view.session.data_scope == "nano_loan":
                st.caption("Scoped current risk queries only. No inherited reporting period.")


def _load_full():
    if _local_configuration():
        _controller().load_analytics(st.session_state.get(START_KEY), st.session_state.get(END_KEY))


def _load_nano():
    if _local_configuration():
        _controller().load_analytics()


def _analytics_page(view):
    scoped = view.session.data_scope == "nano_loan"
    st.subheader("Nano Loan risk KPIs" if scoped else "Financial KPIs")
    if view.notice:
        st.info(view.notice)
    if scoped:
        st.caption("Latest available scoped snapshot only.")
        st.button("Load scoped KPIs", key="fs_load_nano", type="primary", on_click=_load_nano)
    else:
        st.caption("Certified synthetic reporting window: September–November 2026.")
        with st.form("fs_analytics_period"):
            a,b = st.columns(2)
            a.selectbox("Start month", MONTHS, key=START_KEY)
            b.selectbox("End month", MONTHS, index=len(MONTHS)-1, key=END_KEY)
            st.form_submit_button("Load financial KPIs", type="primary", on_click=_load_full)
    if view.analytics is None:
        st.info("Choose a reporting period and load the KPIs." if not scoped else "Load your authorized risk snapshot.")
        return
    if not scoped:
        data = view.analytics.data
        st.caption(f"Applied period: {data.start_month} to {data.end_month}. Changes apply when Load financial KPIs is pressed.")
    render_analytics(view.analytics)


def _overview(view):
    policy = policy_for(view.session.role, view.session.data_scope)
    st.subheader("Session overview")
    if view.notice:
        st.info(view.notice)
    a, b = st.columns(2)
    with a:
        with st.container(border=True):
            st.markdown("**Authenticated access**")
            st.text(policy.role_label)
            st.text(policy.scope_label)
            st.text("Synthetic data · Read-only MCP")
            st.text("MCP health last verified (UTC)")
            st.text(view.health_verified_at_utc)
    with b:
        with st.container(border=True):
            st.markdown("**Session usage**")
            st.metric("Processed questions", view.session.usage.questions)
            st.metric("Total LLM tokens", view.session.usage.total_tokens)
            st.metric("Estimated session cost", f"${Decimal(view.session.usage.estimated_cost_usd):.2f}")
    st.caption("No API charges are expected from supported deterministic requests. MCP database operations still have infrastructure cost.")


def main():
    st.set_page_config(page_title="FinSight | Financial Intelligence",
                       page_icon=":material/monitoring:", layout="wide",
                       initial_sidebar_state="expanded")
    if not _local_configuration():
        if CONTROLLER_KEY in st.session_state:
            st.session_state[CONTROLLER_KEY].sign_out()
        _clear_widgets()
        st.error("Dashboard configuration is not valid for the local pilot. Launch from the FinSight project root with the approved configuration.")
        st.stop()
    controller = _controller()
    view = controller.snapshot()
    if view is None:
        # No old query/navigation widgets or authenticated data on the login page.
        for key in (QUESTION_KEY, NAV_KEY, START_KEY, END_KEY):
            if key in st.session_state:
                del st.session_state[key]
        _login_panel(controller)
        return

    # Do not retain a completed password widget in the authenticated screen.
    if CREDENTIAL_KEY in st.session_state:
        del st.session_state[CREDENTIAL_KEY]
    _session_heartbeat()
    policy = policy_for(view.session.role, view.session.data_scope)
    page = _sidebar(view)
    if not policy.allows_page(page):
        st.error("This dashboard workspace is not available.")
        st.stop()
    st.title("Financial intelligence")
    st.caption(f"{policy.scope_label} · Synthetic pilot")
    _session_summary(view)
    st.divider()
    if page == "Session overview":
        _overview(view)
    elif page in ("Financial KPIs", "Nano risk KPIs"):
        _analytics_page(view)
    else:
        _conversation(view)


if __name__ == "__main__":
    main()
