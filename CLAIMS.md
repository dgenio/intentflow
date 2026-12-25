# IntentFlow v0 claims and evidence

IntentFlow v0 is a **legacy/experimental reference implementation**. This file records what the current code is intended to establish, what evidence supports each statement, and what it explicitly does not claim.

For the falsification-first v1 research programme, see [`INCUBATION.md`](INCUBATION.md) and [`ROADMAP.md`](ROADMAP.md).

## Claim vocabulary

These words are intentionally distinct:

- **integrity** — the recorded artifact has not changed relative to the integrity mechanism being checked;
- **authenticity** — a configured signature/key identity validates the authenticated bytes;
- **conformance** — the bundled auditor's implemented checks accept the supplied plan/result under its documented assumptions;
- **observed execution** — the reference runtime recorded that a call passed through its own mediation path;
- **external truth** — an external system or evidence source actually behaved or reported truthfully;
- **correctness** — the agent's reasoning, result, policy, or business decision was semantically correct.

A v0 conformant artifact is **not** automatically proof of external truth or correctness.

## Implemented claims

### Action-name policy is enforced for calls routed through `ActionGate`

**Statement**

For tool calls invoked through the reference `ActionGate`, actions declared denied or absent from the allowed/approval-gated sets are blocked before the registered handler is called. Approval-gated actions use the configured approver path.

**Evidence**

- implementation: `intentflow/tools.py` (`ActionGate`);
- tests: action-gate / approval tests under `tests/`;
- runtime integration: `intentflow/runtime.py` evidence collection routes registered tools through the gate.

**Assumptions / exclusions**

- the v0 runtime calls tools only to collect evidence. Actions a model proposes in its output are never executed, so the gate has nothing to say about them;
- complete mediation exists only for calls actually routed through this gate;
- v0 does not prove that arbitrary application code, another process, or an external tool server cannot perform the same mutation outside the gate;
- action-name authorization is not the same as exact argument/request binding.

### Failed or unevaluated verification does not resolve to `completed`

**Statement**

When a declared verification rule fails, or is skipped or cannot be evaluated, the reference runtime resolves the run as `failed_verification` unless a higher-priority status applies. The higher-priority statuses are `backend_error`, `blocked`, and `needs_human`, in that order.

**Evidence**

- implementation: `GoalRuntime._verify_output()` and `_resolve_status()` in `intentflow/runtime.py`;
- tests: `tests/test_verification_fail_closed.py`;
- the bundled auditor checks that the status agrees with the recorded checks (`V1`, `S1`).

**Assumptions / exclusions**

- `needs_human` outranks `failed_verification` and exits 0, so a run can escalate and also have failed a check. Read `verification.status`, not only the run status or exit code;
- "evaluated" is not "correct". The predicate `requires_phrase` checks only that the word "rollback" appears in the output, so "no rollback is possible" passes it;
- free text about citing evidence is recognized by its words. A prohibition in a wording the compiler does not know, such as "skip citations", is read as a requirement. `require cites_evidence` is exact.

Issue #160 reported that skipped mandatory rules once counted as success. It is closed.

### Safety rules that cannot be evaluated trigger

**Statement**

An `uncertainty:` rule whose action is `ask_human` or `block_action` triggers when its condition cannot be evaluated: the model omitted the metric or signal, reported a confidence outside `[0, 1]` or not a number, or the program names a signal the runtime does not know or a metric that is not a declared number. A condition that is neither one signal name nor a supported comparison, and a `check` that is not a supported comparison, are compile errors.

`missing_evidence` holds when a required source was blocked, failed, returned no text, or is an earlier stage's output without a value.

**Evidence**

- implementation: `GoalRuntime._apply_unevaluable_rule()` in `intentflow/runtime.py`; `intentflow/compiler.py`; `intentflow/analyzer.py`;
- tests: `tests/test_fail_closed_rules.py`.

**Assumptions / exclusions**

- rules with any other action are only recorded, evaluable or not;
- a value the model does report is taken as reported. A model that states high confidence wrongly passes the threshold.

### `ask_human` does not fabricate human authority

**Statement**

A triggered v0 `ask_human` uncertainty action records an escalation and resolves the run to `needs_human`; current `main` does not insert an invented human approval response.

**Evidence**

- implementation: `GoalRuntime._execute_uncertainty_action()` in `intentflow/runtime.py`;
- issue #54 was re-audited and closed after the original fabricated-response premise no longer matched current code.

**Assumptions / exclusions**

- v0 does not currently turn uncertainty escalation into a durable suspend/resume human workflow;
- `needs_human` is a status, not evidence that a human answered.

### The trace commits to the plan and the result it belongs to

**Statement**

The first trace event records a digest of the compiled goal plan, and the terminal event records a digest of the reported result. In a pipeline, the first event of each stage also records its position and the chain root of the stage before. The bundled auditor detects an edited trace, an edited result, a result audited against a different program, and a pipeline stage taken from another run, as long as the editor did not recompute the chain. With a configured signature and `--require-signed`, recomputing the chain also requires the key.

**Evidence**

- implementation: `plan_digest()` and `result_digest()` in `intentflow/trace.py`, signing helpers, and auditor checks `R1`, `P3`, `P4`, and `T1`–`T3`;
- tests: `tests/test_witness_forgery.py`, `tests/test_trace_chain.py`, `tests/test_signing.py`.

**Assumptions / exclusions**

- witnesses in trace format 0.1 did not carry these digests. In them the outputs, status, and evidence could be edited next to a valid signature. The auditor now rejects that format (`P2`);
- the fields of the witness file around the result (timestamp, source path, version, backend) are not covered. `audit` checks only that its `status` and `trace_id` match the result;
- nothing covered says when a run happened. A complete, genuine record of an earlier run can be presented again as a new one;
- some diagnostic notes inside the result are not covered. `docs/formats.md` lists them;
- an unsigned hash chain is an integrity structure, not proof of who produced it;
- **whoever can write a chain from scratch can write a consistent false record.** For an unsigned record that is anyone. For a signed one it is the key holder, normally the operator of the runtime being audited;
- signatures authenticate bytes/key identity, not the truth of external evidence or correctness of the agent's reasoning.

### The bundled auditor performs selected consistency/conformance checks offline

**Statement**

Given supported v0 plan/result artifacts, the bundled auditor can recompute and check the specific invariants implemented in `intentflow/auditor.py`, including selected action, evidence, status, version, trace-chain, and signature consistency properties.

**Evidence**

- implementation: `intentflow/auditor.py`;
- adversarial/tamper tests under `tests/` and the tamper demo.

**Assumptions / exclusions**

- the v0 auditor is part of the same project and shares formats/design assumptions with the runtime;
- it is not an organizationally or independently specified verifier implementation;
- **it does not re-run the checks.** A recorded `pass`, confidence, or judge verdict is taken as recorded and checked only for consistency with the rest of the record;
- auditing a `--trace-stream` file checks chain integrity and the program digest only. A stream carries no signature, so it cannot satisfy `--require-signed`. A file holding several runs has one chain per run, and a run removed from it entirely is not detected;
- it cannot prove complete mediation, external API truth, the semantic correctness of model output, or properties for which no check is implemented.

### Core installation has no mandatory third-party runtime dependency

**Statement**

The base package is designed to install without provider/signing dependencies; integrations are opt-in extras.

**Evidence**

- `pyproject.toml` dependency policy;
- dependency-policy and install-smoke CI/tests.

## Partial / advisory behavior

### Context policy

Some context declarations influence prompt construction and analyzer/runtime behavior, but they should not be described as a complete formally enforced context-isolation system.

### `distrust` evidence stance

With `require cites_evidence`, a result whose only citations are distrusted sources fails verification. Nothing else is enforced: the stance does not check which claim each citation supports, and the rest is prompt guidance.

### Judged verification

Judged rules use a model judge when configured. Only a JSON `true` from the judge passes a rule. A judge result is a separate trust tier and is not a machine proof. Without a judge the rule is recorded as skipped and the run cannot complete. The simulated judge, used by default with the simulated backend, always passes, so a simulated run says nothing about judged rules.

### Confidence calibration

The current shrinkage mapping is a deterministic transform, not empirical proof of probabilistic calibration. Do not describe v0 confidence as statistically calibrated without an external calibration experiment.

## Explicit non-claims

IntentFlow v0 does **not** claim to prove:

- an LLM's private reasoning is correct;
- external evidence is true;
- GitHub, MCP servers, model providers, or other external systems executed exactly as claimed beyond the configured observations;
- every possible action path is completely mediated;
- an approval applies to exact arguments unless the specific integration binds those arguments;
- a hash chain alone provides producer authenticity;
- every process crash or storage failure produces a complete durable witness;
- the bundled auditor is an independently developed verifier;
- all natural-language verification rules are machine-enforced;
- fixed shrinkage confidence is empirically calibrated;
- v0 is an industry standard or formally verified system.

## v1 hypotheses are not v0 claims

The v1 programme is testing whether a much narrower portable action-assurance contract can add useful exact request/approval/receipt/postcondition semantics beyond a strong policy + signed-attestation baseline.

Those artifacts and stronger claims are **experimental hypotheses** until the category kill gate in #149 passes. See:

- [`INCUBATION.md`](INCUBATION.md);
- [`ROADMAP.md`](ROADMAP.md);
- [`docs/v1-baseline-experiment.md`](docs/v1-baseline-experiment.md).

## Maintenance rule

When public wording uses terms such as **prove**, **proof**, **independent**, **verified**, **calibrated**, or **every run**, reviewers should require a precise scope, executable evidence, and explicit assumptions. `tests/test_public_claims.py` guards a small set of retired overclaims in the README.
