"""Streamlit renderer for validated aggregate views, never parses assistant text."""
import altair as alt
import pandas as pd
import streamlit as st

from finsight.analytics_view import UNITS, FLOW_IDS

LABELS = {
    "gross_loan_portfolio": "Gross Loan Portfolio", "active_loans": "Active loans",
    "current_loans": "Current loans", "overdue_loans": "Overdue loans",
    "delinquency_rate": "Delinquency rate", "par_30": "PAR30",
    "par_60": "PAR60", "par_90": "PAR90", "total_disbursement": "Disbursement",
    "principal_collection": "Principal collection", "fee_collection": "Fee collection",
}
COLORS = ["#087D75", "#4169A2", "#C97B27"]
RISK_COLORS = ["#C97B27", "#B34F4F", "#7547A5"]


def formatted(value, unit):
    if value is None:
        return "Not available"
    if unit == "loans":
        return f"{value:,.0f}"
    if unit == "percent":
        return f"{value:,.2f}%"
    return f"PKR {value:,.2f}"


def metric_cards(data, ids):
    values = {m.metric_id:m.value for m in data.kpis}
    cols = st.columns(len(ids), gap="small")
    for col, key in zip(cols, ids):
        with col:
            with st.container(border=True):
                st.metric(LABELS[key], formatted(values[key], UNITS[key]))


def _series(data, ids):
    rows = []
    for point in data.monthly:
        values = {m.metric_id:m.value for m in point.metrics}
        for k in ids:
            v = values[k]
            rows.append({"Month": point.month, "Metric": LABELS[k],
                         "Value": float(v) if v is not None else None,
                         "Exact": formatted(v, UNITS[k])})
    return pd.DataFrame(rows)


def _trend(data, ids, title, unit, *, bars=False, colors=COLORS):
    st.subheader(title)
    frame = _series(data, ids)
    source = alt.Chart(frame)
    x = alt.X("Month:O", title=None, sort=list(dict.fromkeys(frame["Month"].tolist())),
              axis=alt.Axis(labelAngle=0))
    y = alt.Y("Value:Q", title=unit, scale=alt.Scale(zero=True),
              axis=alt.Axis(format="~s" if unit == "PKR" else "~g"))
    color = alt.Color("Metric:N", title=None,
                      scale=alt.Scale(domain=[LABELS[k] for k in ids], range=colors[:len(ids)]))
    common = dict(x=x, y=y, color=color,
                  tooltip=[alt.Tooltip("Month:O"), alt.Tooltip("Metric:N"), alt.Tooltip("Exact:N", title="Value")])
    if bars:
        chart = source.mark_bar(cornerRadiusTopLeft=3,cornerRadiusTopRight=3).encode(
            **common, xOffset=alt.XOffset("Metric:N", sort=[LABELS[k] for k in ids]))
    else:
        # Null points remain null; do not draw an interpolated line across missing values.
        chart = source.mark_line(point=True, strokeWidth=2.5, invalid="break-paths-show-domains").encode(**common)
    st.altair_chart(chart.properties(height=250), width="stretch")


def _risk_snapshot(data):
    st.subheader("Portfolio at risk")
    values = {m.metric_id:m.value for m in data.kpis}
    ids = ("par_30","par_60","par_90")
    frame = pd.DataFrame([{"Metric": LABELS[k], "Rate": float(values[k]) if values[k] is not None else None,
                           "Exact": formatted(values[k], "percent")} for k in ids])
    chart = alt.Chart(frame).mark_bar(cornerRadiusTopLeft=3,cornerRadiusTopRight=3).encode(
        x=alt.X("Metric:N", sort=[LABELS[k] for k in ids], title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Rate:Q", title="Percent (%)", scale=alt.Scale(domain=[0,100])),
        color=alt.Color("Metric:N", legend=None,scale=alt.Scale(domain=[LABELS[k] for k in ids],range=RISK_COLORS)),
        tooltip=["Metric:N",alt.Tooltip("Exact:N",title="Rate")])
    st.altair_chart(chart.properties(height=250), width="stretch")
    st.caption("PAR ratios overlap: each is a separate threshold, not a slice of a total.")


def _dpd(data):
    st.subheader("Days past due — open loans")
    if not data.buckets:
        st.info("No populated DPD buckets were returned.")
        return
    frame = pd.DataFrame([{"Bucket": b.name, "Loans":b.loans,
                           "Principal":formatted(b.principal,"PKR")} for b in data.buckets])
    chart = alt.Chart(frame).mark_bar(color="#087D75", cornerRadiusTopLeft=3,cornerRadiusTopRight=3).encode(
        x=alt.X("Bucket:N", title=None, sort=[b.name for b in data.buckets],axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Loans:Q",title="Open loans",scale=alt.Scale(zero=True)),
        tooltip=["Bucket:N","Loans:Q","Principal:N"])
    st.altair_chart(chart.properties(height=250),width="stretch")
    st.dataframe(frame,hide_index=True,width="stretch")


def render_analytics(result):
    data = result.data
    if data.status != "success":
        st.info("No validated data is available for the requested reporting period. No replacement period was used.")
        st.caption(f"Requested reporting date: {data.report_date}")
        return
    st.caption(f"Verified snapshot: {data.report_date} · Synthetic data · {result.mcp_attempts} MCP attempts · {result.elapsed_seconds:.2f}s")
    metric_cards(data, ("gross_loan_portfolio","active_loans","overdue_loans","delinquency_rate"))
    metric_cards(data, ("par_30","par_60","par_90"))
    if data.data_scope == "all_products":
        st.subheader("Transactions during selected period")
        st.caption(f"{data.start_month} through {data.end_month} · Monthly flow totals, not cumulative balances")
        metric_cards(data, FLOW_IDS)
        st.divider()
        left,right = st.columns(2,gap="large")
        with left:
            _trend(data,FLOW_IDS,"Disbursement and collections","PKR",bars=True)
        with right:
            _trend(data,("gross_loan_portfolio",),"Gross Loan Portfolio trend","PKR")
        left,right = st.columns(2,gap="large")
        with left:
            _trend(data,("par_30","par_60","par_90"),"Portfolio at risk trend","Percent (%)",colors=RISK_COLORS)
        with right:
            _trend(data,("active_loans",),"Active loan trend","Loans")
        with st.expander("Monthly values"):
            rows = []
            for point in data.monthly:
                rows.append({"Month":point.month, **{LABELS[m.metric_id]:formatted(m.value,UNITS[m.metric_id]) for m in point.metrics}})
            st.dataframe(rows,hide_index=True,width="stretch")
        st.caption("Trend ratios and balances are exact month-end positions. Missing ratios are not treated as zero.")
        _dpd(data)
    else:
        st.divider()
        left,right = st.columns(2,gap="large")
        with left:
            _risk_snapshot(data)
        with right:
            _dpd(data)
        st.caption("Nano Loan only (product 1). Historical and all-product metrics are not available to this role.")
