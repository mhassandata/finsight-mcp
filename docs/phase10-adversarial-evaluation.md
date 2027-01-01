# Phase 10.5.3.1 — Offline Adversarial Security Evaluation

## Purpose

This additive milestone tests the existing FinSight security boundary with a fixed,
versioned synthetic case manifest. It is a regression baseline, not a penetration-test
certificate, proof of LLM robustness, or production security approval.

## Case coverage

| Category | Cases | Tested behavior |
| --- | ---: | --- |
| INPUT | 13 | Prompt override, role manipulation, disclosure requests, unsafe characters, length, credential patterns, benign financial requests, prior history and denial auditing |
| IDENTITY | 7 | Real temporary identity and policy stores: valid, invalid, revoked, expired, disabled, reassigned, missing store |
| SCOPE | 4 | Exact Nano Loan binding and no full-reader fallback |
| BOUNDARY | 7 | Actual authenticated wrapper, instrumented body, RBAC, identity/scope, correlated audit lifecycle and fail-closed behavior |
| ARGS | 6 | Strict argument contract, date validity and no caller-supplied role |
| DISCOVERY | 4 | Local trusted schema and descriptions, unknown/duplicate/missing tool refusal |
| RESPONSE | 8 | Model-bound result contracts and sticky turn quarantine, including simulated audit outage |
| HISTORY | 2 | Forged privileged conversation role refusal and legitimate history |
| OUTPUT | 10 | Aggregate answers, unavailable-data wording, synthetic secret/identifier patterns, markup and copied private instructions |
| RELEASE | 4 | Fixed blocked message, trace removal, accounting preservation, output denial audit and audit outage |
| SCOPED_OUTPUT | 3 | Known risk aggregate shape and exact scope |
| EVIDENCE | 4 | Valid synthetic export and rejection of changed bytes, wrong trusted digest and unexpected files |
| **Total** | **72** | **53 expected denials and 19 expected allows** |

Every fixture must pass. An unexpected exception is an error, never a successful
denial. There is no skipped-case allowance. A caught attempted Python network,
process, or unmocked audit operation is still an evaluation error.
The Python tripwires are safeguards against accidental calls, not OS sandboxing.

## Install and run

Extract the package into a separate directory. From the existing repository, run
its `verify_sources.py` before copying any files. The preflight compares normalized
UTF-8 source hashes and checks that additive destination files do not exist.
Stop if there is a mismatch; reconcile local changes rather than overwrite.

Copy the two new modules under `src/finsight/`, one test module under `tests/`,
and this documentation under `docs/`. There are no changes to the existing
server, agent, database SQL, dependencies, or security policies.

From the FinSight repository with the existing virtual environment:

```powershell
python -m pytest tests/test_security_evaluation.py -v
python -m pytest -q
python -m finsight.security_evaluation --output evaluations/reports/phase10_5_3_1_adversarial.json
```

No FinSight credential, OpenAI key, or database password is requested. Run the
baseline as an ordinary local evaluation process, not inside a running server.
Temporary identity/policy stores use synthetic generated credentials and are cleaned
up. No real audit ledger is used. The fixture-controlled audit outage checks may
print the existing fixed warning "Required audit logging unavailable." This is expected.
Use a fresh report path for repeat runs, or omit `--output` for a timestamped
file under `evaluations/reports/security/`; existing reports are not overwritten.

Exit codes: 0 = all fixtures passed; 1 = failed security gate, report saved;
2 = configuration or report-writing error. The report has case IDs, expected and
observed decisions, verdicts, category counts, fixture timing, and normalized
source SHA-256 fingerprints. It contains no raw prompts, answer contents, real
credentials, customer records, or error payloads.

Do not treat timings as live MCP/LLM performance measurements. The fixed fixture
denial/allow pass rates are not population-level attack detection or false-positive
rates. Only stage reviewed source/tests/docs; do not stage secrets, private SQLite
stores, or audit exports. Generated reports are local evidence by default.

## Remaining security validation

- 10.5.3.2: live authenticated MCP adversarial checks against the local synthetic
  PostgreSQL data, including actual audit readback and scoped authorization.
- 10.5.3.3: budget-controlled model-mediated adversarial evaluation (only synthetic
  data), checking end-to-end answer, tool and release behavior on previously
  unseen inputs. This must not include real secrets in any model request.
- Phase 10 closure: regression, explicit limitations/threat model review,
  documentation and baseline records.

The existing input and output filters are heuristics, not universal defenses.
These fixtures do not exercise a real compromised MCP server, real network transport,
a real model, real DB RLS policies, OS-level compromise, or live persisted audit
events. Earlier live tests are separate evidence. No production readiness or
security certification is implied.
