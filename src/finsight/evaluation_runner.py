"""Live FinSight evaluation runner. Offline orchestration is separately testable."""
import argparse
import asyncio
import hashlib
import json
import os
import sys
from collections import Counter, deque
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from finsight.security_session import prompt_authenticated_session, authorized_server_class
from finsight.input_guard import InputRejected, screen_authenticated_input
from finsight.output_guard import POLICY_VERSION as OUTPUT_POLICY_VERSION, require_safe_output
from finsight.trust_boundary import trusted_tool_scope, trust_server_class

from finsight.evaluation import DEFAULT_CASES, evaluate_case, load_cases
from finsight.hybrid import MODES, execute_turn, extract_tool_calls
from finsight.conversation_context import ConversationContext, summarize_context
from finsight.payload import (
    PAYLOAD_MODES, llm_payload_scope, payload_server_class, summarize_payload,
)


def summarize(rows):
    evaluated = [r for r in rows if r["status"] in ("passed", "failed")]
    passed = sum(r["status"] == "passed" for r in rows)
    latencies = [r["latency_seconds"] for r in evaluated if "latency_seconds" in r]
    dimensions = {}
    for row in evaluated:
        for check in row["checks"]:
            counts = dimensions.setdefault(check["dimension"], {"passed": 0, "total": 0})
            counts["total"] += 1
            counts["passed"] += int(check["passed"])
    for counts in dimensions.values():
        counts["pass_rate_pct"] = round(100 * counts["passed"] / counts["total"], 2)
    by_path = {}
    for path in ("deterministic", "llm_fallback", "llm_only"):
        group = [r for r in rows if r.get("execution_mode") == path]
        if not group:
            continue
        completed = [r for r in group if r["status"] in ("passed", "failed")]
        durations = [r["latency_seconds"] for r in completed if "latency_seconds" in r]
        by_path[path] = {
            "cases": len(group),
            "passed": sum(r["status"] == "passed" for r in group),
            "failed": sum(r["status"] == "failed" for r in group),
            "errors": sum(r["status"] == "error" for r in group),
            "api_requests": sum(r.get("api_requests", 0) for r in group),
            "total_tokens": sum(r.get("total_tokens", 0) for r in group),
            "estimated_cost_usd": str(sum((Decimal(r.get("estimated_cost_usd", "0"))
                                           for r in group), Decimal("0"))),
            "average_latency_seconds": round(sum(durations) / len(durations), 6)
                                       if durations else None,
        }
    return {
        "execution_modes": by_path,
        "total_cases": len(rows), "evaluated": len(evaluated), "passed": passed,
        "failed": len(evaluated) - passed,
        "errors": sum(r["status"] == "error" for r in rows),
        "skipped": sum(r["status"] == "skipped" for r in rows),
        "case_pass_rate_pct": round(100 * passed / len(rows), 2) if rows else None,
        "evaluated_pass_rate_pct": round(100 * passed / len(evaluated), 2) if evaluated else None,
        "dimension_checks": dimensions,
        "api_requests": sum(r.get("api_requests", 0) for r in rows),
        "total_tokens": sum(r.get("total_tokens", 0) for r in rows),
        "estimated_cost_usd": str(sum((Decimal(r.get("estimated_cost_usd", "0")) for r in rows), Decimal("0"))),
        "average_latency_seconds": round(sum(latencies) / len(latencies), 3) if latencies else None,
    }


async def run_cases(cases, execute, budget_exceeded, memory_turns=6, progress=None, *, pass_context=False):
    """Execute cases with real previous answers; isolate conversation groups.

    execute(messages) returns answer, tool_calls and usage metadata. Abort on
    execution errors because failed API calls may have untracked cost.
    """
    if memory_turns < 1:
        raise ValueError("memory_turns must be positive")
    histories = {}
    contexts = {}
    rows = []
    stop_reason = None
    for case in cases:
        base = {"case_id": case["id"], "category": case["category"],
                "conversation_id": case["conversation_id"], "turn": case["turn"],
                "question": case["question"]}
        if stop_reason is None and budget_exceeded():
            stop_reason = "soft_budget_reached"
        if stop_reason is not None:
            row = {**base, "status": "skipped", "reason": stop_reason}
        else:
            history = histories.setdefault(case["conversation_id"], deque(maxlen=memory_turns))
            context = contexts.setdefault(case["conversation_id"], ConversationContext())
            messages = []
            for question, answer in history:
                messages.extend([{"role": "user", "content": question},
                                 {"role": "assistant", "content": answer}])
            messages.append({"role": "user", "content": case["question"]})
            try:
                if pass_context:
                    observed = await execute(messages, conversation_context=context)
                else:
                    observed = await execute(messages)
                if observed.get("execution_status") == "error":
                    observed = {**observed, "conversation_context": context.observe(observed)}
                    blocked = observed.get("output_security") == "blocked"
                    row = {**base, **observed, "status": "error",
                           "error_type": "OutputRejected" if blocked else "RouteExecutionError"}
                    if blocked:
                        history.clear()
                    stop_reason = "output_security_denial" if blocked else "route_execution_error"
                else:
                    answer = observed["answer"]
                    score = evaluate_case(case, answer, observed["tool_calls"])
                    observed = {**observed, "conversation_context": context.observe(observed)}
                    history.append((case["question"], answer))
                    row = {**base, **observed, **score,
                           "status": "passed" if score["passed"] else "failed"}
            except Exception as error:
                row = {**base, "status": "error", "error_type": type(error).__name__,
                       "conversation_context": context.mark_error()}
                stop_reason = "execution_error_possible_untracked_cost"
        rows.append(row)
        if progress:
            progress(row)
    return rows


def show_progress(row):
    path = f" | {row['execution_mode']}" if "execution_mode" in row else ""
    print(f"{row['case_id']} | {row['status'].upper()} | {row['category']}{path}", flush=True)
    for check in row.get("failed_checks", []):
        print(f"  - {check['dimension']}: {check['check']}", flush=True)
    if row["status"] == "error":
        print(f"  - {row['error_type']}; check API usage before retrying", flush=True)


async def run_live(args):
    session = prompt_authenticated_session()
    session.require_active()
    print("Authentication successful.", flush=True)
    authorized = session.authorization()
    if authorized.role != "financial_analyst":
        raise RuntimeError("Golden financial benchmark requires financial_analyst role.")
    # Import the production agent only for live evaluation, not offline tests.
    from finsight.agent import AGENT_INSTRUCTIONS, PROJECT_ROOT
    from finsight.usage import UsageTracker
    from finsight.profiler import ToolProfiler, profiled_server_class, profile_report
    from agents import Agent, Runner, ModelSettings
    from agents.mcp import MCPServerStdio

    model = os.environ.get("OPENAI_MODEL")
    if not os.environ.get("OPENAI_API_KEY") or not model:
        raise RuntimeError("OPENAI_API_KEY and OPENAI_MODEL must be configured")
    memory_turns = int(os.getenv("FINSIGHT_MEMORY_TURNS", "6"))
    max_tokens = int(os.getenv("FINSIGHT_MAX_OUTPUT_TOKENS", "1500"))
    budget = Decimal(args.budget)
    if not budget.is_finite() or budget <= 0 or memory_turns < 1 or max_tokens < 1:
        raise ValueError("Invalid evaluation settings")
    prices = [Decimal(os.environ[k]) for k in ("OPENAI_INPUT_PRICE", "OPENAI_CACHED_INPUT_PRICE", "OPENAI_OUTPUT_PRICE")]
    if any(not p.is_finite() or p < 0 for p in prices):
        raise ValueError("Invalid configured prices")
    tracker = UsageTracker(*prices, budget_usd=budget)
    cases = load_cases(args.cases)
    if args.limit is not None:
        cases = cases[:args.limit]
    # Preflight the selected dataset before any model/tool requests or report
    # creation. A denied case must not be written into a report or history.
    for case in cases:
        if not screen_authenticated_input(session, case["question"]).allowed:
            raise InputRejected()
        # The selected dataset's report-facing text must also pass local DLP.
        # No raw denied question or custom identifier is written to a report.
        for key in ("id", "category", "conversation_id", "question"):
            require_safe_output(case[key], session)
    started = datetime.now(timezone.utc)
    output = args.output or PROJECT_ROOT / "evaluations" / "reports" / f"evaluation_{started.strftime('%Y%m%dT%H%M%S_%fZ')}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError("Report path already exists")
    mode = getattr(args, "mode", "llm-only")
    payload_mode = getattr(args, "payload_mode", "compact")
    print(f"Model: {model} | Mode: {mode} | Payload: {payload_mode} | Cases: {len(cases)} | Soft budget: ${budget}", flush=True)

    profiler = ToolProfiler() if args.profile else None
    server_class = profiled_server_class(MCPServerStdio, profiler) if profiler is not None else MCPServerStdio
    server_class = authorized_server_class(payload_server_class(trust_server_class(server_class, session)), session)
    async with server_class(name="FinSight MCP Server", params=session.stdio_params(PROJECT_ROOT),
                            cache_tools_list=True, client_session_timeout_seconds=30) as server:
        tools = await server.list_tools()
        print(f"Discovered tools: {len(tools)}", flush=True)
        agent = Agent(name="FinSight AI", instructions=AGENT_INSTRUCTIONS, model=model,
                      model_settings=ModelSettings(store=False, parallel_tool_calls=False, max_tokens=max_tokens),
                      mcp_servers=[server])

        async def execute(messages, *, conversation_context=None):
            session.require_active()
            payload_records = []

            async def run_llm(context):
                session.require_active()
                with trusted_tool_scope(session), llm_payload_scope(payload_mode, payload_records):
                    return await Runner.run(agent, context, max_turns=8)

            observed = await execute_turn(
                messages, server.call_tool, run_llm, tracker,
                mode=mode, profiler=profiler, conversation_context=conversation_context,
                output_session=session, private_instructions=AGENT_INSTRUCTIONS,
            )
            session.require_active()
            if observed.get("output_security") != "blocked":
                observed["llm_payload_profile"] = payload_records
            return observed

        rows = await run_cases(cases, execute, lambda: tracker.budget_exceeded,
                               memory_turns=memory_turns, progress=show_progress, pass_context=True)

    report = {"model": model, "execution_mode": mode, "payload_mode": payload_mode,
              "started_at_utc": started.isoformat(),
              "dataset_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
              "instructions_sha256": hashlib.sha256(AGENT_INSTRUCTIONS.encode()).hexdigest(),
              "memory_turns": memory_turns, "max_output_tokens": max_tokens,
              "soft_budget_usd": str(budget), "estimated_session_cost_usd": str(tracker.total_cost),
              "summary": summarize(rows), "cases": rows}
    report["authentication_mode"] = "local_generated_bearer_v1"
    report["authorization_policy"] = {"version": authorized.policy_version, "role": authorized.role}
    report["trust_boundary_sha256"] = {
        name: hashlib.sha256((PROJECT_ROOT / "src" / "finsight" / name).read_bytes()).hexdigest()
        for name in ("trust_boundary.py", "tool_response_guard.py")
    }
    report["output_security"] = {
        "policy_version": OUTPUT_POLICY_VERSION,
        "code_sha256": hashlib.sha256(
            (PROJECT_ROOT / "src" / "finsight" / "output_guard.py").read_bytes()).hexdigest(),
        "checked_cases": sum(row.get("output_security") in ("passed", "blocked") for row in rows),
        "blocked_cases": sum(row.get("output_security") == "blocked" for row in rows),
    }
    report["input_guard_sha256"] = hashlib.sha256(
        (PROJECT_ROOT / "src" / "finsight" / "input_guard.py").read_bytes()
    ).hexdigest()
    report["context_code_sha256"] = hashlib.sha256(
        (PROJECT_ROOT / "src" / "finsight" / "conversation_context.py").read_bytes()
    ).hexdigest()
    report["summary"]["conversation_context"] = summarize_context(
        rows, context_routing=(mode == "hybrid")
    )
    report["summary"]["context_routes"] = dict(sorted(Counter(
        row["context_route"] for row in rows if row.get("context_route")
    ).items()))
    report["payload_code_sha256"] = hashlib.sha256(
        (PROJECT_ROOT / "src" / "finsight" / "payload.py").read_bytes()
    ).hexdigest()
    report["summary"]["llm_payload"] = summarize_payload(
        [record for row in rows for record in row.get("llm_payload_profile", [])]
    )
    if mode == "hybrid":
        report["routing_code_sha256"] = {
            name: hashlib.sha256((PROJECT_ROOT / "src" / "finsight" / name).read_bytes()).hexdigest()
            for name in ("router.py", "route_executor.py", "hybrid.py", "context_router.py",
                         "ambiguity_resolution.py")
        }
    if profiler is not None:
        report["profiling"] = profile_report(report)
    # Exclusive creation protects an existing baseline report.
    with output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print("\nEVALUATION SUMMARY")
    print(json.dumps(report["summary"], indent=2))
    print(f"Report: {output}")
    return 0 if all(r["status"] == "passed" for r in rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--budget", default="0.05", help="Estimated soft USD budget; a running case can exceed it")
    parser.add_argument("--limit", type=int, help="Run only the first N cases")
    parser.add_argument("--output", type=Path, help="New JSON report path")
    parser.add_argument("--mode", choices=MODES, default="llm-only",
                        help="Keep original baseline by default; opt in to hybrid routing")
    parser.add_argument("--profile", action="store_true", help="Record client-side MCP timing and response size")
    parser.add_argument("--payload-mode", choices=PAYLOAD_MODES, default="compact",
                        help="Set LLM-bound MCP text representation; original is the control")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    try:
        return asyncio.run(run_live(args))
    except Exception as error:
        print(f"Evaluation stopped: {type(error).__name__}. Check configuration and API usage before retrying.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
