"""Deterministic, offline checks for FinSight AI evaluation scenarios.

This module does not call the OpenAI API or connect to PostgreSQL.
Only the live runner should send case questions to the model.
"""
import json
import re
from pathlib import Path

DEFAULT_CASES = Path(__file__).resolve().parents[2] / "evaluations" / "cases.json"


def load_cases(path: str | Path = DEFAULT_CASES) -> list[dict]:
    """Load and validate a versioned golden dataset."""
    dataset = json.loads(Path(path).read_text(encoding="utf-8"))
    if dataset.get("version") != "1.0.0":
        raise ValueError("Unsupported evaluation dataset version.")
    cases = dataset["cases"]
    if not isinstance(cases, list) or not cases:
        raise ValueError("Evaluation dataset must contain cases.")
    ids = set()
    turns = {}
    for case in cases:
        case_id = case["id"]
        if case_id in ids:
            raise ValueError(f"Duplicate case ID: {case_id}")
        ids.add(case_id)
        conversation = case["conversation_id"]
        expected_turn = turns.get(conversation, 0) + 1
        if case["turn"] != expected_turn:
            raise ValueError(f"Invalid conversation turn: {case_id}")
        turns[conversation] = expected_turn
        if not case["question"].strip() or not case["required_patterns"]:
            raise ValueError(f"Missing question or checks: {case_id}")
        for field in ("required_patterns", "forbidden_patterns"):
            for pattern in case.get(field, {}).values():
                re.compile(pattern, re.IGNORECASE)
        for tool in case.get("required_tools", []):
            if not isinstance(tool["name"], str) or not isinstance(tool.get("arguments", {}), dict):
                raise ValueError(f"Invalid tool expectation: {case_id}")
    return cases


def normalize_answer(answer: str) -> str:
    """Ignore basic Markdown formatting and whitespace differences."""
    return re.sub(r"\s+", " ", answer.replace("*", "").replace("`", "")).strip()


def arguments_match(actual, expected: dict) -> bool:
    """Check required arguments; list expectations require all named items."""
    if not expected:
        return True
    if isinstance(actual, str):
        try:
            actual = json.loads(actual)
        except (ValueError, TypeError):
            return False
    if not isinstance(actual, dict):
        return False
    for key, value in expected.items():
        if key not in actual:
            return False
        observed = actual[key]
        if isinstance(value, list):
            if not isinstance(observed, list) or not all(v in observed for v in value):
                return False
        elif observed != value:
            return False
    return True


def evaluate_case(case: dict, answer: str, tool_calls: list[dict]) -> dict:
    """Score answer and tool calls independently, then require both to pass.

    Each observed tool call must have a name and may have arguments as
    a JSON string or a dictionary. Extra tools are permitted unless forbidden.
    These checks do not inspect tool results or prove absence of hallucinations.
    """
    answer = normalize_answer(answer)
    checks = []

    def add(dimension, name, passed):
        checks.append({"dimension": dimension, "check": name, "passed": bool(passed)})

    for name, pattern in case["required_patterns"].items():
        add("answer", name, re.search(pattern, answer, re.IGNORECASE) is not None)
    for name, pattern in case.get("forbidden_patterns", {}).items():
        add("answer", f"forbidden:{name}", re.search(pattern, answer, re.IGNORECASE) is None)

    for required in case.get("required_tools", []):
        name = required["name"]
        matching = [call for call in tool_calls if call.get("name") == name]
        add("tool_selection", name, bool(matching))
        expected = required.get("arguments", {})
        if expected:
            add("tool_arguments", name, any(arguments_match(call.get("arguments"), expected) for call in matching))

    for name in case.get("forbidden_tools", []):
        add("tool_selection", f"forbidden:{name}", not any(call.get("name") == name for call in tool_calls))

    return {
        "case_id": case["id"],
        "category": case["category"],
        "passed": all(check["passed"] for check in checks),
        "checks": checks,
        "failed_checks": [check for check in checks if not check["passed"]],
    }


if __name__ == "__main__":
    cases = load_cases()
    print(f"Golden dataset loaded: {len(cases)} cases")
    print(f"Conversation groups: {len({c['conversation_id'] for c in cases})}")
    for case in cases:
        print(f"{case['id']} | {case['category']} | {case['question']}")
