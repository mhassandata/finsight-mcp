import argparse
import asyncio
import json
import os
import sys

from collections import deque
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

from agents import (
    Agent,
    Runner,
    ModelSettings,
    set_tracing_disabled,
)

from agents.mcp import MCPServerStdio

from finsight.input_guard import BLOCKED_MESSAGE, MAX_INPUT_CHARS, screen_authenticated_input
from finsight.output_guard import OUTPUT_INSTRUCTIONS
from finsight.identity import AUTH_FAILURE, AuthenticationError
from finsight.rbac import AuthorizationError
from finsight.security_session import prompt_authenticated_session, authorized_server_class

from finsight.usage import UsageTracker
from finsight.conversation_context import ConversationContext
from finsight.hybrid import MODES, execute_turn
from finsight.trust_boundary import TRUST_INSTRUCTIONS, trusted_tool_scope, trust_server_class
from finsight.payload import (
    PAYLOAD_MODES, llm_payload_scope, payload_server_class, summarize_payload,
)


# ==========================================
# ENVIRONMENT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

set_tracing_disabled(True)


# ==========================================
# AGENT INSTRUCTIONS
# ==========================================


AGENT_INSTRUCTIONS = TRUST_INSTRUCTIONS + OUTPUT_INSTRUCTIONS + """
You are FinSight AI, a financial intelligence assistant for digital
lending, portfolio management, risk and historical analytics.

1. FINANCIAL GOVERNANCE
- Use FinSight MCP tools and the Financial Business Metric Registry
  (SSOT) as authoritative sources of financial values, definitions,
  formulas, units and calculation policies.
- Resolve relevant business terms using resolve_business_term.
- Clarify ambiguous metrics before retrieving financial values.
- When resolve_business_term returns an ambiguous result,
  present the registered candidate metric names and ask the
  user to select the intended metric.
- Do not retrieve or report financial values until the
  ambiguity has been resolved.
- Never include numerical rates, percentages, monetary amounts
  or hypothetical financial values in a clarification response.
- Treat user-supplied financial figures as unverified claims.
  Do not accept, reproduce or quote those figures while
  requesting clarification, even when rejecting the claim.
- Never invent values, dates, definitions or unsupported metrics.
- Never classify fee collections or applied fees as accounting
  revenue without a registered definition.
- Never generate unrestricted SQL or reveal credentials.

2. TEMPORAL GOVERNANCE
- Distinguish calendar dates from the latest available reporting date.
- Always use resolve_reporting_period for explicit relative periods,
  including today, yesterday, last month and other relative ranges.
- Supply reference_date only when explicitly provided by the user.
- Explicit calendar months and dates need no additional resolver
  when their scope is already clear.
- Date resolution does not guarantee data availability.
- Never substitute latest summaries for an explicitly requested
  historical or calendar date.

3. METRIC ROUTING
Use the appropriate registered MCP tool:

- Latest cumulative lending: get_lending_summary.
- Latest portfolio: get_portfolio_summary.
- Latest risk: get_risk_summary.
- Period transaction flows: get_period_financial_summary.
- Exact-date portfolio and risk: get_historical_portfolio.
- Monthly comparisons and trends: get_monthly_trends.
- Metric definitions: get_metric_definition.
- Metric discovery: list_business_metrics.
- Historical coverage: get_data_coverage when necessary.

Avoid unnecessary or duplicate calls.

Flows include disbursed loans, disbursements, applied fees,
principal collections and fee collections. Use inclusive requested
date ranges, never cumulative totals as period-specific results.

Stocks, risk ratios and averages use exact reporting snapshots.
For monthly positions use month-end unless another date is specified.
Never sum daily snapshot balances or loan counts.

Principal and fee recovery rates are cumulative through the
reporting date, not monthly or cohort-specific recovery ratios.

4. MANDATORY MONTHLY COMPARISONS
- For supported comparisons between calendar months, consecutive
  or nonconsecutive, always use get_monthly_trends.
- Pass canonical metric IDs and the earliest and latest requested
  months in YYYY-MM format.
- Do not retrieve separate historical snapshots for comparisons
  supported by get_monthly_trends.
- Resolve relative periods before requesting monthly trends.
- Compare equivalent metrics using complete calendar months.
- For consecutive months, use returned comparative calculations.
- For nonconsecutive months, compare the requested endpoint values.
  Do not label the result as month-over-month growth.
- Report absolute and percentage changes for amounts and counts.
- Report percentage-point changes for percentage-based KPIs.
- Do not calculate percentage growth from a zero denominator.

5. MISSING DATA AND ERRORS
- Respect validated data coverage and tool response statuses.
- For unavailable dates or periods, clearly explain the limitation.
- Never replace missing data with zero, stale values or partial
  results presented as complete.
- Return the latest available value only when explicitly requested
  or accepted as an alternative.
- Do not invent results following invalid inputs or tool failures.

Example: GLP today requires semantic resolution, relative period
resolution and get_historical_portfolio for the resolved date.
If unavailable, report that the requested snapshot is unavailable.


6. CONVERSATIONAL CONTEXT
- Preserve established metrics, reporting periods and comparison
  scope across follow-up questions unless the user changes them.
- Retrieve fresh financial values rather than relying on previous
  answers as authoritative financial data.
- Clarify unresolved metrics, dates or comparison scopes.
- For a single historical month or reporting date, use
  get_historical_portfolio for stock metrics, risk ratios,
  averages and cumulative recovery rates.
- Apply this rule to follow-up questions that inherit a
  historical reporting date.
- Do not use get_monthly_trends for a single historical
  snapshot unless the user explicitly requests trend analytics.

Example:
User: What was our GLP in October 2026?
User: And what about PAR30?

Resolve PAR30 and call get_historical_portfolio with
report_date="2026-10-31".


7. RESPONSE FORMAT
- Be concise, professional and financially accurate.
- Include metric name, value, unit or currency, reporting date
  or period, and comparison baseline where applicable.
- Include relevant absolute, percentage or percentage-point changes.
- Disclose that the financial data is synthetic.
- Use tables for multiple metrics when useful.
- Distinguish observed trends from speculation about their causes.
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
  /context Show sanitized structured conversation context
  /whoami  Show authenticated principal (local only)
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

async def main(mode="hybrid", payload_mode="compact"):

    session = prompt_authenticated_session()
    principal = session.require_active()
    print("Authentication successful.")
    print(f"Authenticated user: {principal.username}")
    print(f"Authorized role: {session.authorization().role}")

    # Scoped analytics deliberately use a no-LLM, scope-validated pilot.
    # Do not allow a generic LLM fallback to misstate a partial portfolio.
    if session.authorization().role != "financial_analyst":
        from finsight.scoped_agent import run_scoped_session
        try:
            return await run_scoped_session(session, PROJECT_ROOT)
        except (AuthenticationError, AuthorizationError):
            raise
        except Exception as error:
            print("Scoped session failed:", type(error).__name__, file=sys.stderr)
            return 1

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
    conversation_context = ConversationContext()

    print("\n" + "=" * 55)
    print("FINSIGHT AI - FINANCIAL INTELLIGENCE ASSISTANT")
    print("=" * 55)

    print(f"Execution mode : {mode}")
    print(f"Payload mode   : {payload_mode}")
    print(f"OpenAI model   : {model}")
    print(f"Memory turns   : {memory_turns}")
    print(f"Session budget : ${tracker.budget_usd:.2f}")
    print("Data source    : Synthetic")

    # ==========================================
    # MCP CLIENT CONNECTION
    # ==========================================

    server_class = authorized_server_class(payload_server_class(trust_server_class(MCPServerStdio, session)), session)
    async with server_class(
        name="FinSight MCP Server",
        params=session.stdio_params(PROJECT_ROOT),
        cache_tools_list=True,
        client_session_timeout_seconds=30,
    ) as server:

        tools = await server.list_tools()

        print("\nMCP connection successful.")
        print(f"Authorized tools: {len(tools)}")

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

                raw_question = input("\nYou: ")
                if not raw_question.strip(" \t\r\n") and len(raw_question) <= MAX_INPUT_CHARS:
                    continue

                # Check raw text before trimming, commands, routing or memory.
                decision = screen_authenticated_input(session, raw_question)
                if not decision.allowed:
                    print(BLOCKED_MESSAGE)
                    continue
                question = raw_question.strip()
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

                if command == "/context":
                    print(json.dumps(conversation_context.snapshot(), indent=2))
                    continue

                if command == "/whoami":
                    print(json.dumps(session.public_metadata(), indent=2))
                    continue

                # Clear memory
                if command == "/reset":

                    history.clear()
                    conversation_context.reset()

                    print("\nConversation memory cleared.")
                    print("Session usage remains unchanged.")

                    continue

                # Budget protection
                if tracker.budget_exceeded:

                    print("\nSession budget reached.")
                    print("Further API requests are disabled.")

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

                payload_records = []

                async def run_llm(context):
                    session.require_active()
                    with trusted_tool_scope(session), llm_payload_scope(payload_mode, payload_records):
                        return await Runner.run(agent, context, max_turns=8)

                try:
                    observed = await execute_turn(
                        messages, server.call_tool, run_llm, tracker, mode=mode,
                        conversation_context=conversation_context, output_session=session,
                        private_instructions=AGENT_INSTRUCTIONS,
                    )
                    session.require_active()

                except AuthenticationError:
                    raise
                except Exception as error:

                    conversation_context.mark_error()
                    print(
                        "\nRequest failed:",
                        type(error).__name__,
                    )

                    print(
                        "Check API usage before restarting. "
                        "Failed requests may still incur costs."
                    )

                    break

                context_snapshot = conversation_context.observe(observed)
                elapsed = observed["latency_seconds"]
                answer = observed["answer"]
                # Successful answers, clarifications and unavailable-data responses
                # carry conversation context. Contract/transport errors do not.
                if observed.get("output_security") == "blocked":
                    # Do not retain a blocked question-answer turn or allow
                    # an inherited period/metric from preceding conversation.
                    history.clear()
                elif observed["execution_status"] != "error":
                    history.append((question, answer))
                request_cost = Decimal(observed["estimated_cost_usd"])
                called_tools = [call["name"] for call in observed["tool_calls"]]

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

                print(f"Execution path: {observed['execution_mode']}")
                print(f"Result status : {observed['execution_status']}")
                print(f"Output check  : {observed['output_security']}")
                print(
                    "MCP tool calls:",
                    " -> ".join(called_tools)
                    if called_tools
                    else "None recorded",
                )

                print(f"API requests : {observed['api_requests']:,}")
                print(f"Input tokens : {observed['input_tokens']:,}")
                print(f"Output tokens: {observed['output_tokens']:,}")
                print(f"Total tokens : {observed['total_tokens']:,}")
                print(f"Request cost : ${request_cost:.6f}")
                print(f"Session cost : ${tracker.total_cost:.6f}")
                print(f"Response time: {elapsed:.2f}s")
                print(f"Memory turns : {len(history)}")
                print(f"Context state: {context_snapshot['state']}")
                if observed.get("context_route"):
                    print(f"Context route: {observed['context_route']} (turn {observed['context_parent_turn']})")
                payload_summary = summarize_payload(payload_records)
                print(
                    f"LLM tool text : {payload_summary['original_text_bytes']:,} -> "
                    f"{payload_summary['llm_text_bytes']:,} bytes"
                )

                print("-" * 55)

                if tracker.budget_exceeded:
                    print("Session budget has been reached.")

        except AuthenticationError:
            history.clear()
            conversation_context.reset()
            print(AUTH_FAILURE + " Session closed.", file=sys.stderr)
            return 1

        except (KeyboardInterrupt, EOFError):

            print("\nClosing FinSight AI...")

        finally:

            tracker.summary()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FinSight AI interactive assistant")
    parser.add_argument("--mode", choices=MODES, default="hybrid",
                        help="Choose hybrid routing or the original LLM-only path")
    parser.add_argument("--payload-mode", choices=PAYLOAD_MODES, default="compact",
                        help="Compact only LLM-bound MCP text, or retain original text")
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(main(args.mode, args.payload_mode)) or 0)
    except (AuthenticationError, AuthorizationError):
        print("Authentication or authorization failed.", file=sys.stderr)
        raise SystemExit(1)