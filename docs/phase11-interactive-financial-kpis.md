# Phase 11.4 — Interactive Financial KPIs & Visualization

Status: implementation and controlled offline regression complete; live local
PostgreSQL/MCP and browser acceptance pending. Synthetic pilot only.

## Workspaces

| Role | Navigation | Reporting scope |
| --- | --- | --- |
| Financial analyst | Financial KPIs | All products; certified Sep–Nov 2026 monthly range |
| Risk analyst | Nano risk KPIs | Latest available Nano Loan snapshot only; no historical/monthly controls |

Existing conversation and session overview remain available. Navigation does
not fetch data automatically. Choose a start/end month and press **Load
financial KPIs**, or press **Load scoped KPIs**. Applied period is explicitly
identified even if a user edits filters before loading. Reload after the
existing Verify MCP health action, which clears the previous analytics view.

Stock cards and DPD are from the exact selected end-of-month snapshot for full
analysts. The three flow cards sum the selected months' disbursement, principal
collection, and fee collection as returned by the tool (not cumulative).
Risk analysts use the current scoped risk result. PAR30/PAR60/PAR90 are
overlapping threshold ratios, not parts of a pie chart. No missing values
are replaced with zero; no unavailable snapshot is replaced with a different
month. Only populated DPD buckets are shown. PKR and percentage/count charts
use separate units; exact decimal values appear in cards, tooltips and tables.
Plots use floating-point coordinates for visualization, not financial
calculation. No user-generated SQL or chart code; no parsing of chat text.

## Trust and cost boundaries

* `ApplicationSession.analytics(start_month, end_month)` is a fixed typed
  aggregate action. No browser role/scope/tool name/metric list is accepted.
  Existing session authentication, entitlement, tool RBAC, MCP audit and RLS
  remain authoritative. An invalid or restricted period is denied before
  opening a connection.
* Full load: one authenticated STDIO connection, health verification,
  `get_monthly_trends` for eight allowlisted scalar metrics plus
  `get_historical_portfolio` for selected end month. Nano load: one
  connection, health plus `get_risk_summary`. Unavailable coverage can
  return early. No paid model invocation, no prompt tokens and no new chat
  history; the chat usage counter is not an analytics-interaction counter.
* Strict structured output validation checks size, exact contract, dates,
  scope, currency, units and numeric bounds; text and structured MCP results
  must agree when both are present. Month series must be contiguous and
  selected snapshot values reconcile with the series. DPD counts and
  principal reconcile to active loans and GLP. Unexpected payloads are
  withheld and the session fails closed; the existing generic output denial
  audit path records contract failures during analytics processing.
* Session-local immutable aggregate views only; no global/cache sharing.
  Reruns and normal navigation make no extra financial queries. Revalidation
  occurs before/after a load and before rendering; revocation/expiry closes
  session and clears analytics. Clear conversation clears analytics as well;
  refresh health invalidates the displayed analytics. No extra raw logs or
  direct DB connections. Previously displayed/captured data cannot be recalled.
* The approved Streamlit version already installs Altair and pandas.
  No new package, database role, RLS rule, SQL migration, environment key
  or MCP tool. Keep loopback-only deployment. This does not establish
  production readiness or certify a remote dashboard.

## Installing

Stop Streamlit. Extract the archive to a folder outside the project. From the
repository root run the archive's `verify_sources.py`; stop on mismatch or
collision. Phase 11.3 must be installed exactly as delivered. Replace:

- dashboard.py
- src/finsight/application_service.py
- src/finsight/dashboard_state.py
- src/finsight/dashboard_policy.py
- tests/test_dashboard_role_ui.py (updates two existing navigation expectations
  to include the new role-specific KPI page; the remainder is unchanged)

Add:

- src/finsight/analytics_view.py
- src/finsight/dashboard_charts.py
- tests/test_analytics_view.py
- tests/test_dashboard_analytics.py
- docs/phase11-interactive-financial-kpis.md

Do not commit the archive or verifier. The original identity, policy, audit,
MCP server and DB configuration files are untouched.

## Validation

Run in the activated project virtual environment:

    python -m pytest tests/test_analytics_view.py tests/test_dashboard_analytics.py -v
    python -m pytest -q
    python -m streamlit run dashboard.py --server.address 127.0.0.1

25 new tests passed in controlled offline validation; 357 selected prior tests
also passed (382 in total). The actual Streamlit AppTest runtime constructed
chart specifications; financial payloads/transport were controlled fixtures,
not live PostgreSQL or actual browser pixels. Local full regression and
live acceptance are required.

### Full analyst acceptance

1. Sign in with the valid demo_analyst FinSight credential and choose
   **Financial KPIs** in the sidebar. Click **Load financial KPIs** using
   Sep–Nov.
2. Expected exact values:
   - End snapshot: 2026-11-30.
   - GLP PKR 9,061,400.93; active loans 2,315; overdue loans 828.
   - PAR30 18.26%, PAR60 7.31%, PAR90 1.54%; delinquency 35.77%.
   - Selected-period disbursement PKR 19,785,300.00.
   - Selected-period principal collection PKR 15,581,974.41.
   - Selected-period fee collection PKR 1,558,196.91.
   - Five charts (flows, GLP, PAR, active loans, DPD), exact-value table.
3. Select October for both endpoints and load. Expect GLP PKR 8,300,321.74,
   PAR30 7.97%, October fee collection PKR 559,566.93, report 2026-10-31.
   Reversed range must display no financial result.
4. Navigate back to conversation. Existing verified context and usage are
   preserved by analytics loads. Change a filter without clicking load:
   existing result remains labeled with its applied period. No model requests.
5. Verify health: current chart view is invalidated; load explicitly again.

### Nano acceptance

Sign in in a separate browser/incognito session as demo_risk. Choose
**Nano risk KPIs** and click **Load scoped KPIs**. Expect GLP PKR 2,022,554.32,
PAR30 37.07%, delinquency 60.46%, active loans 526, date 2026-11-30.
No full-portfolio flow or historical filter is offered. PAR bar chart and
DPD distribution are both from Nano data. One session's sign-out cannot
change the other. Sign out or revoke a disposable credential (as documented
in Phase 11.3) to check that old charts disappear.

All loads should retain zero OpenAI requests and zero estimated API cost.
Database and MCP runtime costs are not zero. Publish only sanitized results.
