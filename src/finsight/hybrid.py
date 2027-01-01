"""One turn execution policy shared by the interactive agent and evaluator."""
import json
from time import perf_counter

from finsight.input_guard import require_safe_user_messages
from finsight.output_guard import release_observed, require_safe_output
from finsight.trust_boundary import require_conversation_roles
from finsight.route_executor import execute_question

MODES = ("hybrid", "llm-only")


def extract_tool_calls(result):
    """Inspect actual SDK tool_call_item records, never answer text."""
    calls = []
    for item in result.new_items:
        if item.type != "tool_call_item":
            continue
        raw = item.raw_item
        name = raw.get("name") if isinstance(raw, dict) else getattr(raw, "name", None)
        args = raw.get("arguments") if isinstance(raw, dict) else getattr(raw, "arguments", None)
        if not name:
            continue
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                pass
        calls.append({"name": name, "arguments": args})
    return calls


async def execute_turn(messages, call_tool, run_llm, tracker, *,
                       mode="hybrid", profiler=None, conversation_context=None,
                       output_session=None, private_instructions=None):
    """Return actual answer, execution path, tool calls and usage for one turn.

    Only unhandled, pre-execution routes may fall back. A deterministic MCP
    failure is terminal for this turn; the LLM cannot mask it. Caller retains
    ownership of conversation history, soft budget policy and error handling.
    """
    if mode not in MODES:
        raise ValueError("Unsupported execution mode.")
    if (not messages or messages[-1].get("role") != "user" or
            not isinstance(messages[-1].get("content"), str)):
        raise ValueError("A final user message is required.")
    # Also screen direct callers (including the live evaluator) before routing,
    # calling the model, or updating costs. No trusted identity is accepted here.
    require_conversation_roles(messages)
    require_safe_user_messages(messages)
    for message in messages[:-1]:
        if message["role"] == "assistant":
            require_safe_output(message["content"], output_session,
                                private_instructions=private_instructions)
    if tracker.budget_exceeded:
        raise RuntimeError("Soft session budget reached.")

    if profiler is not None:
        profiler.reset()
    started = perf_counter()
    cached_before = tracker.cached_tokens

    if mode == "hybrid":
        route = await execute_question(
            messages[-1]["content"], call_tool, has_context=len(messages) > 1,
            conversation_context=conversation_context,
        )
        if route["status"] != "fallback":
            # All usage fields are known zero: no call to run_llm occurred.
            tracker.questions += 1
            observed = {key: route[key] for key in (
                "answer", "tool_calls", "api_requests", "input_tokens",
                "output_tokens", "total_tokens", "estimated_cost_usd",
            )}
            observed.update({
                "execution_mode": "deterministic",
                "execution_status": route["status"],
                "cached_input_tokens": 0,
                "route_scope": route["route"].get("scope"),
                "route_metric_id": route["route"].get("metric_id"),
                "route_status": route["route"]["status"],
            })
            if "context_route" in route["route"]:
                observed["context_route"] = route["route"]["context_route"]
                observed["context_parent_turn"] = route["route"]["context_parent_turn"]
            if "context_evidence" in route:
                observed["context_evidence"] = route["context_evidence"]
            if profiler is not None:
                # Same SDK wrapper and byte measurement as the LLM baseline.
                observed["mcp_profile"] = profiler.snapshot()
                observed["route_mcp_profile"] = route["mcp_profile"]
            observed["latency_seconds"] = round(perf_counter() - started, 6)
            return release_observed(observed, output_session, private_instructions=private_instructions)
        if route["tool_calls"]:
            raise RuntimeError("A route with tool calls cannot fall back.")
        execution_mode = "llm_fallback"
    else:
        execution_mode = "llm_only"

    # Paid path shares the unchanged SDK prompt, history and usage tracker.
    result = await run_llm(messages)
    usage = result.context_wrapper.usage
    cost = tracker.record(usage)
    observed = {
        "answer": result.final_output,
        "tool_calls": extract_tool_calls(result),
        "api_requests": usage.requests, "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens, "total_tokens": usage.total_tokens,
        "estimated_cost_usd": str(cost),
        "cached_input_tokens": tracker.cached_tokens - cached_before,
        "execution_mode": execution_mode,
        "execution_status": "answered",
    }
    if execution_mode == "llm_fallback":
        observed["route_status"] = route["route"]["status"]
        observed["fallback_reason"] = (
            route["route"].get("reason") or "Route is not eligible for deterministic execution."
        )
    if profiler is not None:
        observed["mcp_profile"] = profiler.snapshot()
    observed["latency_seconds"] = round(perf_counter() - started, 6)
    return release_observed(observed, output_session, private_instructions=private_instructions)
