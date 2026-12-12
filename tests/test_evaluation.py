import json

import pytest

from finsight.evaluation import arguments_match, evaluate_case, load_cases

CASES = load_cases()
BY_ID = {case['id']: case for case in CASES}


def score(case_id, answer=None, calls=None):
    case = BY_ID[case_id]
    return evaluate_case(case, case['reference_answer'] if answer is None else answer,
                         case['required_tools'] if calls is None else calls)


@pytest.mark.parametrize('case', CASES, ids=lambda c: c['id'])
def test_reference_answer_and_expected_calls(case):
    result = evaluate_case(case, case['reference_answer'], case['required_tools'])
    assert result['passed'], result['failed_checks']


def test_wrong_financial_amount():
    assert not score('E01', answer=BY_ID['E01']['reference_answer'].replace('9,061,400.93', '9,061,400.94'))['passed']


def test_numeric_substring_is_not_match():
    assert not score('E01', answer=BY_ID['E01']['reference_answer'].replace('9,061,400.93', '19,061,400.93'))['passed']


def test_wrong_reporting_date():
    assert not score('E04', answer=BY_ID['E04']['reference_answer'].replace('October 31', 'November 30'))['passed']


def test_missing_currency():
    assert not score('E01', answer=BY_ID['E01']['reference_answer'].replace('PKR ', ''))['passed']


def test_correct_answer_wrong_tool():
    result = score('E01', calls=[{'name': 'get_risk_summary'}])
    assert not result['passed']
    assert any(c['dimension'] == 'tool_selection' for c in result['failed_checks'])


def test_correct_answer_wrong_tool_arguments():
    calls = [{'name': 'get_historical_portfolio', 'arguments': {'report_date': '2026-11-30'}}]
    result = score('E05', calls=calls)
    assert not result['passed']
    assert any(c['dimension'] == 'tool_arguments' for c in result['failed_checks'])


def test_forbidden_latest_fallback():
    calls = BY_ID['E07']['required_tools'] + [{'name': 'get_portfolio_summary'}]
    assert not score('E07', calls=calls)['passed']


def test_stale_answer_value():
    answer = BY_ID['E07']['reference_answer'] + ' Latest GLP: PKR 9,061,400.93.'
    assert not score('E07', answer=answer)['passed']


def test_missing_data_not_zero():
    answer = BY_ID['E07']['reference_answer'] + ' GLP is 0.'
    assert not score('E07', answer=answer)['passed']


def test_ratio_requires_percentage_points():
    answer = BY_ID['E06']['reference_answer'].replace('16.33 percentage points', '16.33%')
    assert not score('E06', answer=answer)['passed']


def test_ambiguity_requires_both_options():
    assert not score('E11', answer='Do you mean principal recovery rate?')['passed']


def test_unapproved_revenue_tool():
    calls = BY_ID['E10']['required_tools'] + [{'name': 'get_period_financial_summary'}]
    assert not score('E10', calls=calls)['passed']


def test_markdown_and_unformatted_numbers():
    answer = 'Latest GLP: **PKR 9061400.93** on Nov 30, 2026. Synthetic data.'
    assert score('E01', answer=answer)['passed']


def test_json_tool_arguments():
    assert arguments_match(json.dumps({'report_date': '2026-10-31'}), {'report_date': '2026-10-31'})


def test_invalid_json_tool_arguments():
    assert not arguments_match('{invalid', {'report_date': '2026-10-31'})


def test_list_argument_requires_requested_metric():
    assert arguments_match({'metric_ids': ['fee_collection', 'par_30']}, {'metric_ids': ['fee_collection']})
    assert not arguments_match({'metric_ids': ['par_30']}, {'metric_ids': ['fee_collection']})


def test_duplicate_case_ids_rejected(tmp_path):
    path = tmp_path / 'cases.json'
    path.write_text(json.dumps({'version': '1.0.0', 'cases': [CASES[0], CASES[0]]}), encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate case ID'):
        load_cases(path)


def test_conversation_turn_gap_rejected(tmp_path):
    path = tmp_path / 'cases.json'
    case = dict(CASES[0], turn=2)
    path.write_text(json.dumps({'version': '1.0.0', 'cases': [case]}), encoding='utf-8')
    with pytest.raises(ValueError, match='Invalid conversation turn'):
        load_cases(path)


def test_negative_financial_amount_is_not_positive():
    answer = BY_ID['E01']['reference_answer'].replace('9,061,400.93', '-9,061,400.93')
    assert not score('E01', answer=answer)['passed']


@pytest.mark.parametrize('case_id', ['E07', 'E08', 'E10'])
def test_unrequested_monetary_value_rejected(case_id):
    answer = BY_ID[case_id]['reference_answer'] + ' Value: PKR 123.45.'
    assert not score(case_id, answer=answer)['passed']


def test_ambiguous_metric_no_arbitrary_rate():
    answer = BY_ID['E11']['reference_answer'] + ' The recovery rate is 90%.'
    assert not score('E11', answer=answer)['passed']


@pytest.mark.parametrize("case_id,day", [("E07", 12), ("E08", 11)])
@pytest.mark.parametrize("variant,expected", [
    ("correct", True),
    ("wrong_date", False),
    ("available", False),
    ("fabricated_zero", False),
    ("stale_value", False),
])
def test_glp_snapshot_unavailability_wording(case_id, day, variant, expected):
    answer = (f"There’s no GLP snapshot available for **December {day}, 2026**. "
              "I haven’t substituted another reporting date.")
    if variant == "wrong_date":
        answer = answer.replace(f"December {day}", "December 10")
    elif variant == "available":
        answer = f"A GLP snapshot is available for December {day}, 2026."
    elif variant == "fabricated_zero":
        answer += " GLP is 0."
    elif variant == "stale_value":
        answer += " Latest GLP: PKR 9,061,400.93."
    assert score(case_id, answer=answer)["passed"] is expected
