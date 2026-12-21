"""Offline validation and aggregate report for matched Phase 9.5.4 live runs.

Does not contact PostgreSQL or OpenAI. Raw answers/questions are never copied
to the public summary. Exit 0 = all gates passed; 1 = valid comparison but
gate failed; 2 = invalid or incomparable inputs.
"""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import mean, median
import sys

from finsight.evaluation import DEFAULT_CASES, evaluate_case, load_cases
from finsight.evaluation_runner import summarize
from finsight.conversation_context import ConversationContext, summarize_context
from finsight.payload import summarize_payload

CASE_IDS = tuple(f"E{i:02}" for i in range(1, 16))
FALLBACK_CASE = "E10"
EXPECTED_ROUTES = {
    "E03": ("previous_month_comparison", 1),
    "E05": ("inherited_reporting_period", 1),
    "E08": ("explicit_followup", 1),
    "E09": ("explicit_latest_after_unavailable", 2),
    "E12": ("clarification_selection", 1),
}
EXPECTED_STATES = {"E07": "unavailable", "E08": "unavailable",
                   "E10": "unverified", "E11": "clarification_pending"}
MATCH_FIELDS = ("model", "dataset_sha256", "instructions_sha256", "memory_turns",
                "max_output_tokens", "soft_budget_usd", "payload_mode",
                "payload_code_sha256", "context_code_sha256")
ROUTING_FILES = ("router.py", "route_executor.py", "hybrid.py",
                 "context_router.py", "ambiguity_resolution.py")
TARGETS = {"mean_latency_seconds": Decimal("4"),
           "tokens_per_case": Decimal("7000"),
           "api_requests_per_case": Decimal("2.5"),
           "estimated_cost_per_1000_cases_usd": Decimal("0.35")}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value, label):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value),
            f"Invalid {label} hash")


def number(value, label):
    require(not isinstance(value, bool), f"Invalid {label}")
    try:
        n = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Invalid {label}") from None
    require(n.is_finite() and n >= 0, f"Invalid {label}")
    return n


def count(value, label):
    require(type(value) is int and value >= 0, f"Invalid {label}")
    return value


def rounded(n, places=6):
    return round(float(n), places)


def pct_drop(before, after):
    return rounded(100 * (before - after) / before, 2) if before else None


def read_report(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict), "Report must be a JSON object")
    return data


def validate_metadata(control, hybrid, cases_path, *, source_dir=None):
    for name, report in (("control", control), ("hybrid", hybrid)):
        for field in MATCH_FIELDS:
            require(field in report and report[field] is not None,
                    f"{name}: missing {field}")
        for field in ("dataset_sha256", "instructions_sha256",
                      "payload_code_sha256", "context_code_sha256"):
            digest(report[field], f"{name} {field}")
        require(isinstance(report["model"], str) and report["model"].strip(),
                f"{name}: missing model ID")
        require(report["dataset_sha256"] == sha256(cases_path),
                f"{name}: report does not match the exact current golden dataset bytes")
        require(count(report["memory_turns"], "memory_turns") > 0 and
                count(report["max_output_tokens"], "max_output_tokens") > 0 and
                number(report["soft_budget_usd"],"soft budget") > 0,
                f"{name}: invalid evaluation settings")
        require(isinstance(report.get("profiling"), dict), f"{name}: run with --profile")
    require(control["execution_mode"] == "llm-only", "Control must use --mode llm-only")
    require(hybrid["execution_mode"] == "hybrid", "Treatment must use --mode hybrid")
    for field in MATCH_FIELDS:
        require(control[field] == hybrid[field], f"Runs differ in {field}")
    require(control["payload_mode"] == "compact", "Both runs must use compact payload mode")
    routing = hybrid.get("routing_code_sha256", {})
    require(set(routing) == set(ROUTING_FILES), "Hybrid report is not the Phase 9.5.3+ routing build")
    for name, value in routing.items():
        digest(value, name)
    if source_dir is not None:
        source_dir = Path(source_dir)
        expected = {**routing, "payload.py": hybrid["payload_code_sha256"],
                    "conversation_context.py": hybrid["context_code_sha256"]}
        for name, expected_hash in expected.items():
            require((source_dir / name).is_file() and sha256(source_dir / name) == expected_hash,
                    f"Report hash does not match current source: {name}")


def validate_run(report, cases, mode):
    rows = report.get("cases")
    require(isinstance(rows,list) and len(rows)==len(cases),
            f"{mode}: incomplete workload")
    require(tuple(c["id"] for c in cases) == CASE_IDS, "Expected unchanged E01–E15 workload")
    route_mismatches, state_mismatches, quality_failures, context_mismatches = [], [], [], []
    latencies, costs = [], []
    compact = []
    contexts = {}
    for case, row in zip(cases, rows):
        cid = case["id"]
        for rk, ck in (("case_id","id"),("category","category"),
                       ("conversation_id","conversation_id"),("turn","turn"),
                       ("question","question")):
            require(row.get(rk) == case[ck], f"{mode} {cid}: case metadata mismatch ({rk})")
        require(row.get("status") in {"passed","failed"},
                f"{mode} {cid}: incomplete workload (error/skipped); rerun after resolving blocker")
        require(isinstance(row.get("answer"),str) and isinstance(row.get("tool_calls"),list),
                f"{mode} {cid}: answer or tool evidence missing")
        scores = evaluate_case(case,row["answer"],row["tool_calls"])
        for field in ("passed","checks","failed_checks"):
            require(row.get(field) == scores[field], f"{mode} {cid}: replay mismatch ({field})")
        require(row["status"] == ("passed" if scores["passed"] else "failed"),
                f"{mode} {cid}: status disagrees with replay")
        if not scores["passed"]:
            quality_failures.append(cid)
        fields = {f:count(row.get(f),f"{mode} {cid} {f}") for f in
                  ("api_requests","input_tokens","cached_input_tokens","output_tokens","total_tokens")}
        require(fields["cached_input_tokens"] <= fields["input_tokens"],
                f"{mode} {cid}: cached tokens exceed input")
        require(fields["input_tokens"]+fields["output_tokens"]==fields["total_tokens"],
                f"{mode} {cid}: token accounting mismatch")
        cost=number(row.get("estimated_cost_usd"),f"{mode} {cid} cost")
        latency=number(row.get("latency_seconds"),f"{mode} {cid} latency")
        latencies.append(float(latency))
        costs.append(cost)
        path=row.get("execution_mode")
        require(path in {"deterministic","llm_fallback","llm_only"},f"{mode} {cid}: unknown execution path")
        if path == "deterministic":
            require(not any(fields.values()) and cost==0,
                    f"{mode} {cid}: deterministic execution consumed paid usage")
        else:
            require(fields["api_requests"]>0,f"{mode} {cid}: paid path lacks API evidence")
        expected_path = ("llm_only" if mode=="llm-only" else
                         "llm_fallback" if cid==FALLBACK_CASE else "deterministic")
        if path!=expected_path:
            route_mismatches.append(cid)
        expected_context = ("unverified" if mode=="llm-only" else
                            EXPECTED_STATES.get(cid,"verified"))
        context=row.get("conversation_context")
        require(isinstance(context,dict),f"{mode} {cid}: missing conversation context")
        reconstructed = contexts.setdefault(case["conversation_id"], ConversationContext()).observe(row)
        require(reconstructed == context, f"{mode} {cid}: context replay mismatch")
        if (context.get("state")!=expected_context or context.get("turn")!=case["turn"]
                or context.get("schema_version")!="1.0.0"):
            state_mismatches.append(cid)
        if path=="deterministic":
            require(context.get("source")=="validated_deterministic_mcp" and
                    isinstance(context.get("evidence"),dict) and
                    context["evidence"]==row.get("context_evidence"),
                    f"{mode} {cid}: deterministic context provenance mismatch")
        else:
            require(context.get("evidence") is None,f"{mode} {cid}: paid text treated as trusted context")
        expected_route = EXPECTED_ROUTES.get(cid,(None,None)) if mode=="hybrid" else (None,None)
        if (row.get("context_route"),row.get("context_parent_turn"))!=expected_route:
            context_mismatches.append(cid)
        require(isinstance(row.get("mcp_profile"),list),f"{mode} {cid}: missing tool profile")
        require(isinstance(row.get("llm_payload_profile"),list),f"{mode} {cid}: missing payload profile")
        if path=="deterministic":
            require(not row["llm_payload_profile"],f"{mode} {cid}: deterministic data sent to LLM")
        compact.extend(row["llm_payload_profile"])

    expected_summary=summarize(rows)
    stored=report.get("summary",{})
    for field, value in expected_summary.items():
        require(stored.get(field)==value,f"{mode}: summary mismatch ({field})")
    context_summary=summarize_context(rows,context_routing=(mode=="hybrid"))
    require(stored.get("conversation_context")==context_summary,f"{mode}: context summary mismatch")
    routes=dict(sorted(Counter(row["context_route"] for row in rows if row.get("context_route")).items()))
    require(stored.get("context_routes")==routes,f"{mode}: context route summary mismatch")
    payload=summarize_payload(compact)
    require(stored.get("llm_payload")==payload,f"{mode}: payload summary mismatch")
    cost=sum(costs,Decimal(0))
    require(number(report.get("estimated_session_cost_usd"),"session cost")==cost,
            f"{mode}: session cost does not reconcile with case costs")
    n=len(rows)
    paths=Counter(r["execution_mode"] for r in rows)
    # Preserve exact values in USD/averages for threshold evaluation.
    exact={"mean_latency_seconds":Decimal(str(mean(latencies))),
           "tokens_per_case":Decimal(expected_summary["total_tokens"])/n,
           "api_requests_per_case":Decimal(expected_summary["api_requests"])/n,
           "estimated_cost_per_1000_cases_usd":cost*1000/n}
    stats={
        "cases":n,"passed":expected_summary["passed"],
        "case_pass_rate_pct":expected_summary["case_pass_rate_pct"],
        "dimension_checks":expected_summary["dimension_checks"],
        "execution_modes":dict(sorted(paths.items())),
        "deterministic_coverage_pct":rounded(Decimal(paths["deterministic"])*100/n,2),
        "api_requests":expected_summary["api_requests"],
        "total_tokens":expected_summary["total_tokens"],
        "estimated_cost_usd":str(cost),
        "mean_latency_seconds":rounded(exact["mean_latency_seconds"]),
        "median_latency_seconds":rounded(median(latencies)),
        "p95_latency_seconds":rounded(sorted(latencies)[math.ceil(.95*n)-1]),
        "api_requests_per_case":rounded(exact["api_requests_per_case"]),
        "tokens_per_case":rounded(exact["tokens_per_case"]),
        "estimated_cost_per_1000_cases_usd":str(exact["estimated_cost_per_1000_cases_usd"].quantize(Decimal(".000001"))),
        "conversation_context":context_summary,"context_routes":routes,"llm_payload":payload,
        "failed_case_ids":quality_failures,"routing_mismatches":route_mismatches,
        "context_state_mismatches":state_mismatches,
        "context_route_mismatches":context_mismatches,
    }
    return stats,exact


def compare_reports(control, hybrid, cases_path=DEFAULT_CASES, *, source_dir=None):
    cases=load_cases(cases_path)
    validate_metadata(control,hybrid,cases_path,source_dir=source_dir)
    a,ae=validate_run(control,cases,"llm-only")
    b,be=validate_run(hybrid,cases,"hybrid")
    gates={
        "control_all_golden_cases_pass":a["passed"]==len(cases),
        "hybrid_all_golden_cases_pass":b["passed"]==len(cases),
        "control_routing_correct":not a["routing_mismatches"],
        "hybrid_14_direct_1_fallback":not b["routing_mismatches"],
        "context_states_correct":not (a["context_state_mismatches"] or b["context_state_mismatches"]),
        "context_route_provenance_correct":not (a["context_route_mismatches"] or b["context_route_mismatches"]),
        **{f"hybrid_target_{k}":be[k]<target for k,target in TARGETS.items()},
    }
    comparison={}
    for field in ("api_requests","total_tokens","estimated_cost_usd",
                  "mean_latency_seconds","median_latency_seconds","p95_latency_seconds"):
        before=ae[field] if field in ae else Decimal(str(a[field]))
        after=be[field] if field in be else Decimal(str(b[field]))
        comparison[field+"_reduction_pct"]=pct_drop(before,after)
    return {
        "schema_version":"1.0.0","benchmark":"Phase 9.5.4 matched compact-payload mode comparison",
        "configuration":{key:control[key] for key in MATCH_FIELDS},
        "routing_code_sha256":hybrid["routing_code_sha256"],
        "runs":{"llm_only":a,"hybrid":b},"comparison":comparison,
        "gates":gates,"all_gates_pass":all(gates.values()),
        "limitations":[
            "Single matched pair, 15 synthetic golden cases; not general model accuracy or production SLA.",
            "Both runs use compact payloads, so the comparison isolates mode changes within current code, not all historical optimizations.",
            "Cost is an application estimate; identical configured prices are the operator's responsibility and not recorded in raw reports.",
            "Network, model variability, caching and database warm state can change latency and costs; nearest-rank p95 equals max for 15 cases.",
            "The offline validator replays existing answer and tool-call checks, not independent financial-data validation. Full pytest with PostgreSQL is a separate gate.",
        ],
    }


def markdown(result):
    a,b=result["runs"]["llm_only"],result["runs"]["hybrid"]
    lines=["# FinSight MCP — Phase 9.5.4 matched benchmark","",
           "Aggregate-only report; no prompts, answers, credentials or raw tool arguments.","",
           f"**Gate status:** {'PASS' if result['all_gates_pass'] else 'FAIL'}","",
           "| Metric | LLM-only | Hybrid |","|---|---:|---:|"]
    for label,key in (("Cases passed","passed"),("Deterministic coverage (%)","deterministic_coverage_pct"),
                      ("API requests","api_requests"),("Tokens","total_tokens"),
                      ("Estimated API cost (USD)","estimated_cost_usd"),
                      ("Mean latency (s)","mean_latency_seconds"),("Median latency (s)","median_latency_seconds"),
                      ("Nearest-rank p95 (s)","p95_latency_seconds"),
                      ("Estimated cost per 1,000 similar cases (USD)","estimated_cost_per_1000_cases_usd")):
        vals=[str(r[key]) for r in (a,b)]
        if key=="passed": vals=[f"{r['passed']}/{r['cases']}" for r in (a,b)]
        lines.append(f"| {label} | {vals[0]} | {vals[1]} |")
    lines += ["","## Acceptance checks","",*[f"- [{'x' if ok else ' '}] {k}" for k,ok in result["gates"].items()],
              "","## Measurement limitations","",*[f"- {note}" for note in result["limitations"]],""]
    return "\n".join(lines)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm-only",required=True,type=Path)
    parser.add_argument("--hybrid",required=True,type=Path)
    parser.add_argument("--cases",type=Path,default=DEFAULT_CASES)
    parser.add_argument("--output",required=True,type=Path,help="New aggregate JSON report")
    parser.add_argument("--markdown",type=Path,help="Optional new aggregate Markdown report")
    args=parser.parse_args(argv)
    try:
        outputs=[args.output]+([args.markdown] if args.markdown else [])
        require(len({p.resolve() for p in outputs})==len(outputs),"Output paths must be distinct")
        for p in outputs:
            require(not p.exists(),f"Output exists: {p.name}; use a new filename")
        result=compare_reports(read_report(args.llm_only),read_report(args.hybrid),args.cases,
                               source_dir=Path(__file__).resolve().parent)
        result["source_report_sha256"]={"llm_only":sha256(args.llm_only),"hybrid":sha256(args.hybrid)}
        for p in outputs: p.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open("x",encoding="utf-8") as f:
            json.dump(result,f,indent=2,ensure_ascii=False,allow_nan=False); f.write("\n")
        if args.markdown:
            with args.markdown.open("x",encoding="utf-8") as f: f.write(markdown(result))
        print(markdown(result))
        print(f"Aggregate JSON: {args.output}")
        return 0 if result["all_gates_pass"] else 1
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError) as exc:
        print(f"Benchmark validation failed: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
