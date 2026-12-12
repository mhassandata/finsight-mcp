import asyncio
import os
import sys

from collections import deque
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv

from agents import (
    Agent,
    Runner,
    ModelSettings,
    set_tracing_disabled,
)

from agents.mcp import MCPServerStdio

from finsight.usage import UsageTracker


# ==========================================
# ENVIRONMENT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

set_tracing_disabled(True)


# ==========================================
# AGENT INSTRUCTIONS
# ==========================================

AGENT_INSTRUCTIONS = """
You are FinSight AI, a financial business intelligence
assistant specializing in digital lending, portfolio
management, risk analytics, and historical financial
performance.

==================================================
1. FINANCIAL GOVERNANCE
==================================================

- Use FinSight MCP tools as the authoritative source
  of financial data.

- Use the Financial Business Metric Registry (SSOT)
  for metric definitions, formulas, units, calculation
  rules, and temporal policies.

- Resolve business terminology using
  resolve_business_term.

- Extract relevant metric terms from natural-language
  questions before calling the semantic resolver.

- If a metric is ambiguous, ask for clarification
  before retrieving its financial value.

- Never invent financial figures, reporting dates,
  financial definitions, or unsupported metrics.

- Do not treat fee collection or applied fees as
  accounting revenue without a registered definition.

==================================================
2. TEMPORAL INTELLIGENCE
==================================================

Identify whether the user requests:

- Latest financial position
- Historical financial position
- Specific reporting date
- Custom date range
- Monthly financial performance
- Weekly or quarterly performance
- Monthly trends
- Period-over-period comparison

For relative reporting periods such as:

- Today
- Yesterday
- This month
- Last month
- Last 7 days
- Last 30 days
- This quarter
- Last quarter
- This year
- Last year

Use resolve_reporting_period to obtain exact dates.

Do not supply a reference_date unless the user
explicitly requests a particular reference date.

Never assume the latest available snapshot is
the current calendar date.

Date resolution does not guarantee data availability.

==================================================
3. FINANCIAL METRIC CLASSIFICATION
==================================================

FLOW METRICS:

- Loans disbursed
- Total disbursement
- Applied fees
- Principal collections
- Fee collections

Calculate flow metrics over the requested date range
using get_period_financial_summary.

Never substitute cumulative lending figures for
period-specific transaction totals.

STOCK METRICS:

- Gross Loan Portfolio
- Outstanding principal
- Outstanding fees
- Total outstanding
- Active loans
- Closed loans

Calculate stock metrics using the exact requested
reporting date through get_historical_portfolio.

For monthly portfolio positions, use month-end
snapshots unless the user specifies another date.

Never sum daily stock balances or snapshot loan counts
to calculate monthly financial positions.

RATIO AND AVERAGE METRICS:

- Delinquency rate
- Average DPD
- PAR30
- PAR60
- PAR90
- Loan closure rate
- Average outstanding balance

Use the requested historical snapshot date.

RECOVERY RATE METRICS:

- Principal recovery rate
- Fee recovery rate

These are cumulative recovery ratios through the
requested reporting date.

Do not present them as monthly or cohort-specific
recovery rates.

==================================================
4. INTELLIGENT MCP TOOL SELECTION
==================================================

Use get_lending_summary for latest cumulative
lending performance.

Use get_portfolio_summary for latest portfolio
performance.

Use get_risk_summary for latest risk analytics.

Use resolve_business_term for semantic resolution.

Use get_metric_definition for authoritative metric
definitions and calculation policies.

Use list_business_metrics to discover supported KPIs.

Use resolve_reporting_period to interpret relative
reporting periods.

Use get_data_coverage to check historical availability
when necessary.

Use get_period_financial_summary for date-range
transaction analytics.

Use get_historical_portfolio for exact-date
portfolio and risk analytics.

Use get_monthly_trends for monthly trends,
month-over-month growth, and financial comparisons.

Pass canonical metric IDs when requesting trends.

Avoid unnecessary or duplicate tool calls.

==================================================
5. COMPARATIVE FINANCIAL ANALYTICS
==================================================

For monthly comparisons:

- Use get_monthly_trends.
- Compare equivalent metric definitions.
- Use complete calendar months.
- Identify the comparison baseline.
- Clearly state the requested reporting periods.
- Use returned absolute changes and growth values.
- Do not calculate growth from a zero denominator.

For monetary amounts and loan counts:

Report absolute changes and percentage growth
where available.

For percentage-based financial KPIs:

Report changes in percentage points.

Example:

PAR30 increased from 7.97% to 18.26%.

Correct change:
10.29 percentage points.

Do not describe this as a 10.29% relative increase.

Do not label nonconsecutive period comparisons
as month-over-month growth.

==================================================
6. HISTORICAL DATA AVAILABILITY
==================================================

Respect the validated data coverage returned by
FinSight MCP tools.

If a requested date or period is unavailable:

- Explain the limitation clearly.
- Identify available reporting coverage if useful.
- Never silently substitute another date.
- Never present missing data as zero.
- Never present partial-period results as complete.
- Offer an available alternative without pretending
  it answers the original question.

If a tool returns invalid_period, invalid_date,
data_unavailable, unsupported_metrics, contract_error,
or another failure status, do not invent a result.

==================================================
7. CONVERSATIONAL INTELLIGENCE
==================================================

Use conversation history to understand follow-up
questions, metric references, and reporting periods.

Maintain previously established reporting context
unless the user changes it.

Example:

User: What was our GLP in October?
User: And what about PAR30?

Interpret the second question using the October
reporting context.

Do not use previous financial answers as fresh data.
Retrieve the relevant financial value from MCP tools.

Ask for clarification when metric definitions,
reporting periods, or comparison scopes are ambiguous.

==================================================
8. FINANCIAL RESPONSE FORMAT
==================================================

Keep responses professional, concise, and accurate.

Include where applicable:

- Financial metric name
- Metric value
- Currency or unit
- Reporting date or date range
- Comparison period
- Absolute change
- Percentage growth or percentage point change
- Relevant business insight
- Synthetic data disclosure

Use tables when comparing multiple financial metrics.

Distinguish observed financial trends from
speculation about their causes.

Never generate or execute unrestricted SQL.

Never reveal credentials, passwords, API keys,
or private configuration values.


==================================================
9. STRICT TEMPORAL GOVERNANCE
==================================================

These rules take precedence over all previous
tool selection instructions.

- "Today" and "latest available" are different
  reporting concepts.

- When the user explicitly requests today,
  yesterday, or any relative reporting period,
  always call resolve_reporting_period.

- For stock metrics, risk metrics, and recovery
  ratios, use the resolved reporting date with
  get_historical_portfolio.

- Never use get_portfolio_summary, get_risk_summary,
  or get_lending_summary as a substitute for an
  explicitly requested historical or calendar date.

- If the requested snapshot does not exist,
  report that the requested data is unavailable.

- Do not return the latest available financial
  value unless the user asks for it or explicitly
  accepts it as an alternative.

Example:

User: What is our GLP today?

Required tool execution:
1. resolve_business_term
2. resolve_reporting_period with period="today"
3. get_historical_portfolio with the resolved date

If the snapshot is unavailable, explain the
limitation without substituting another date.

==================================================
10. MANDATORY MONTHLY COMPARISON ROUTING
==================================================

These rules take precedence over general historical
snapshot routing for month-based comparisons.

- When the user requests a comparison between two
  calendar months, use get_monthly_trends.

- This applies to consecutive and nonconsecutive
  months, including stock metrics, risk ratios,
  recovery rates, and transaction flow metrics.

- Pass the requested canonical metric IDs and the
  earliest and latest requested months.

- Do not retrieve separate historical snapshots
  when the requested comparison is supported by
  get_monthly_trends.

- Do not call resolve_reporting_period for explicitly
  named months when the month and year are already clear.

- For relative periods, resolve the reporting dates
  before requesting monthly trends.

- Use get_historical_portfolio for individual
  snapshot dates, not supported month-based comparisons.

Example:

User:
Compare PAR30 between September and November 2026.

Required tool execution:

1. resolve_business_term("PAR30")

2. get_monthly_trends(
       start_month="2026-09",
       end_month="2026-11",
       metric_ids=["par_30"]
   )

Compare the September and November values.

Report the difference in percentage points.
Do not label a nonconsecutive comparison as MoM growth.

"""


# ==========================================
# CLI COMMANDS
# ==========================================

def show_help():

    print("""
Available commands:

  /help    Show available commands
  /tools   Display available MCP tools
  /usage   Display session token usage and cost
  /reset   Clear conversation memory
  /exit    Exit FinSight AI

You can also enter a financial question directly.
""")


# ==========================================
# TOOL EXECUTION MONITORING
# ==========================================

def get_called_tools(result) -> list[str]:
    """Extract tool calls from the agent execution."""

    tools = []

    for item in result.new_items:

        if item.type != "tool_call_item":
            continue

        raw_item = item.raw_item

        if isinstance(raw_item, dict):
            name = raw_item.get("name")
        else:
            name = getattr(raw_item, "name", None)

        if name:
            tools.append(name)

    return tools


# ==========================================
# MAIN APPLICATION
# ==========================================

async def main():

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is missing.")

    model = os.getenv("OPENAI_MODEL")

    if not model:
        raise RuntimeError("OPENAI_MODEL is missing.")

    memory_turns = int(
        os.getenv("FINSIGHT_MEMORY_TURNS", "6")
    )

    max_output_tokens = int(
        os.getenv("FINSIGHT_MAX_OUTPUT_TOKENS", "1500")
    )

    if memory_turns < 1 or max_output_tokens < 1:
        raise ValueError("Invalid memory or token limit.")

    tracker = UsageTracker(
        input_price=Decimal(
            os.environ["OPENAI_INPUT_PRICE"]
        ),
        cached_input_price=Decimal(
            os.environ["OPENAI_CACHED_INPUT_PRICE"]
        ),
        output_price=Decimal(
            os.environ["OPENAI_OUTPUT_PRICE"]
        ),
        budget_usd=Decimal(
            os.getenv("FINSIGHT_SESSION_BUDGET_USD", "0.25")
        ),
    )

    # Store complete user-assistant pairs in local memory
    history = deque(maxlen=memory_turns)

    print("\n" + "=" * 55)
    print("FINSIGHT AI - FINANCIAL INTELLIGENCE ASSISTANT")
    print("=" * 55)

    print(f"OpenAI model   : {model}")
    print(f"Memory turns   : {memory_turns}")
    print(f"Session budget : ${tracker.budget_usd:.2f}")
    print("Data source    : Synthetic")

    # ==========================================
    # MCP CLIENT CONNECTION
    # ==========================================

    async with MCPServerStdio(
        name="FinSight MCP Server",
        params={
            "command": sys.executable,
            "args": ["-m", "finsight.server"],
            "cwd": str(PROJECT_ROOT),
        },
        cache_tools_list=True,
        client_session_timeout_seconds=30,
    ) as server:

        tools = await server.list_tools()

        print("\nMCP connection successful.")
        print(f"Discovered tools: {len(tools)}")

        # ==========================================
        # INITIALIZE AI AGENT
        # ==========================================

        agent = Agent(
            name="FinSight AI",
            instructions=AGENT_INSTRUCTIONS,
            model=model,
            model_settings=ModelSettings(
                store=False,
                parallel_tool_calls=False,
                max_tokens=max_output_tokens,
            ),
            mcp_servers=[server],
        )

        show_help()

        # ==========================================
        # INTERACTIVE CONVERSATION LOOP
        # ==========================================

        try:

            while True:

                question = input("\nYou: ").strip()

                if not question:
                    continue

                command = question.lower()

                # Exit application
                if command in ("/exit", "exit", "quit"):
                    print("\nClosing FinSight AI...")
                    break

                # Help command
                if command == "/help":
                    show_help()
                    continue

                # Show MCP tools
                if command == "/tools":

                    print("\nAvailable MCP Tools:")

                    for tool in tools:
                        print(f"  - {tool.name}")

                    continue

                # Show token usage
                if command == "/usage":
                    tracker.summary()
                    continue

                # Clear memory
                if command == "/reset":

                    history.clear()

                    print("\nConversation memory cleared.")
                    print("Session usage remains unchanged.")

                    continue

                # Budget protection
                if tracker.budget_exceeded:

                    print("\nSession budget reached.")
                    print("Further API requests are disabled.")

                    continue

                if len(question) > 4000:
                    print("Please shorten your question.")
                    continue

                # ==========================================
                # PREPARE CONVERSATIONAL CONTEXT
                # ==========================================

                messages = []

                for previous_question, previous_answer in history:

                    messages.append({
                        "role": "user",
                        "content": previous_question,
                    })

                    messages.append({
                        "role": "assistant",
                        "content": previous_answer,
                    })

                messages.append({
                    "role": "user",
                    "content": question,
                })

                # ==========================================
                # EXECUTE AI AGENT
                # ==========================================

                print("\nFinSight AI is processing...")

                start = perf_counter()

                try:

                    result = await Runner.run(
                        agent,
                        messages,
                        max_turns=8,
                    )

                except Exception as error:

                    print(
                        "\nRequest failed:",
                        type(error).__name__,
                    )

                    print(
                        "Check API usage before restarting. "
                        "Failed requests may still incur costs."
                    )

                    break

                elapsed = perf_counter() - start

                answer = str(result.final_output)

                # ==========================================
                # UPDATE CONVERSATION MEMORY
                # ==========================================

                history.append((question, answer))

                # ==========================================
                # RECORD TOKEN USAGE
                # ==========================================

                usage = result.context_wrapper.usage

                request_cost = tracker.record(usage)

                # ==========================================
                # EXTRACT TOOL EXECUTION INFORMATION
                # ==========================================

                called_tools = get_called_tools(result)

                # ==========================================
                # DISPLAY FINANCIAL RESPONSE
                # ==========================================

                print("\nFinSight AI:")
                print(answer)

                # ==========================================
                # DISPLAY EXECUTION METADATA
                # ==========================================

                print("\n" + "-" * 55)
                print("EXECUTION DETAILS")
                print("-" * 55)

                print(
                    "MCP tool calls:",
                    " -> ".join(called_tools)
                    if called_tools
                    else "None recorded",
                )

                print(f"API requests : {usage.requests:,}")
                print(f"Input tokens : {usage.input_tokens:,}")
                print(f"Output tokens: {usage.output_tokens:,}")
                print(f"Total tokens : {usage.total_tokens:,}")
                print(f"Request cost : ${request_cost:.6f}")
                print(f"Session cost : ${tracker.total_cost:.6f}")
                print(f"Response time: {elapsed:.2f}s")
                print(f"Memory turns : {len(history)}")

                print("-" * 55)

                if tracker.budget_exceeded:
                    print("Session budget has been reached.")

        except (KeyboardInterrupt, EOFError):

            print("\nClosing FinSight AI...")

        finally:

            tracker.summary()


if __name__ == "__main__":
    asyncio.run(main())