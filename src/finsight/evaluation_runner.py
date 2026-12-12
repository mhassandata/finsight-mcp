"""Live FinSight evaluation runner. Offline orchestration is separately testable."""
import argparse
import asyncio
import hashlib
import json
import os
import sys
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from finsight.evaluation import DEFAULT_CASES, evaluate_case, load_cases


def extract_tool_calls(result):
    """Read actual Agents SDK function calls, not tool names in answer text."""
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
                pass  # Invalid JSON must fail argument checks, not be fabricated.
        calls.append({"name": name, "arguments": args})
    return calls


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
    return {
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


async def run_cases(cases, execute, budget_exceeded, memory_turns=6, progress=None):
    """Execute cases with real previous answers; isolate conversation groups.

    execute(messages) returns answer, tool_calls and usage metadata. Abort on
    execution errors because failed API calls may have untracked cost.
    """
    if memory_turns < 1:
        raise ValueError("memory_turns must be positive")
    histories = {}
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
            messages = []
            for question, answer in history:
                messages.extend([{"role": "user", "content": question},
                                 {"role": "assistant", "content": answer}])
            messages.append({"role": "user", "content": case["question"]})
            try:
                observed = await execute(messages)
                answer = observed["answer"]
                score = evaluate_case(case, answer, observed["tool_calls"])
                history.append((case["question"], answer))
                row = {**base, **observed, **score,
                       "status": "passed" if score["passed"] else "failed"}
            except Exception as error:
                row = {**base, "status": "error", "error_type": type(error).__name__}
                stop_reason = "execution_error_possible_untracked_cost"
        rows.append(row)
        if progress:
            progress(row)
    return rows


def show_progress(row):
    print(f"{row['case_id']} | {row['status'].upper()} | {row['category']}", flush=True)
    for check in row.get("failed_checks", []):
        print(f"  - {check['dimension']}: {check['check']}", flush=True)
    if row["status"] == "error":
        print(f"  - {row['error_type']}; check API usage before retrying", flush=True)


async def run_live(args):
    # Import the production agent only for live evaluation, not offline tests.
    from finsight.agent import AGENT_INSTRUCTIONS, PROJECT_ROOT
    from finsight.usage import UsageTracker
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
    started = datetime.now(timezone.utc)
    output = args.output or PROJECT_ROOT / "evaluations" / "reports" / f"evaluation_{started.strftime('%Y%m%dT%H%M%S_%fZ')}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError("Report path already exists")
    print(f"Model: {model} | Cases: {len(cases)} | Soft budget: ${budget}", flush=True)

    async with MCPServerStdio(name="FinSight MCP Server", params={
        "command": sys.executable, "args": ["-m", "finsight.server"], "cwd": str(PROJECT_ROOT),
    }, cache_tools_list=True, client_session_timeout_seconds=30) as server:
        tools = await server.list_tools()
        print(f"Discovered tools: {len(tools)}", flush=True)
        agent = Agent(name="FinSight AI", instructions=AGENT_INSTRUCTIONS, model=model,
                      model_settings=ModelSettings(store=False, parallel_tool_calls=False, max_tokens=max_tokens),
                      mcp_servers=[server])

        async def execute(messages):
            start = perf_counter()
            result = await Runner.run(agent, messages, max_turns=8)
            elapsed = perf_counter() - start
            usage = result.context_wrapper.usage
            cost = tracker.record(usage)
            return {"answer": str(result.final_output), "tool_calls": extract_tool_calls(result),
                    "api_requests": usage.requests, "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens, "total_tokens": usage.total_tokens,
                    "estimated_cost_usd": str(cost), "latency_seconds": round(elapsed, 3)}

        rows = await run_cases(cases, execute, lambda: tracker.budget_exceeded,
                               memory_turns=memory_turns, progress=show_progress)

    report = {"model": model, "started_at_utc": started.isoformat(),
              "dataset_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
              "instructions_sha256": hashlib.sha256(AGENT_INSTRUCTIONS.encode()).hexdigest(),
              "memory_turns": memory_turns, "max_output_tokens": max_tokens,
              "soft_budget_usd": str(budget), "estimated_session_cost_usd": str(tracker.total_cost),
              "summary": summarize(rows), "cases": rows}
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
