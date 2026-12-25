"""Trace conformance auditing.

An IntentFlow program is a *contract*; the trace a run emits is the
*witness*. The auditor replays a result (trace + structured outputs) against
the compiled plan and checks, without running anything again, that the record
stays inside the plan's envelope:

* ``A1`` — every invoked tool action was allowed by the plan;
* ``A2`` — every approval-gated invocation has a prior approval grant;
* ``A3`` — no denied action was ever invoked;
* ``T1`` — the trace is append-only (sequence strictly increasing from 1);
* ``T2`` — phases ran in canonical order;
* ``T3`` — the trace hash chain is intact (tamper-evident standalone) and,
  if sealed/signed, the root and HMAC signature verify;
* ``R1`` — the reported result is the one the trace committed to: outputs,
  evidence, citations, confidence, and status match the ``result_digest`` in
  the terminal event, so none can be edited next to an intact chain;
* ``E1`` — every citation in the result points at collected evidence;
* ``E2`` — every evidence source the plan requires was collected, or its
  absence was recorded;
* ``U1`` — every uncertainty rule in the plan (condition *and* action) was
  evaluated or recorded;
* ``V1`` — every verification rule in the plan was checked, every reported
  check status matches the witnessed status, and skipped/unevaluable checks
  cannot be upgraded into successful verification;
* ``S1`` — the reported status is a known status, is the one the trace
  resolved, and is not ``completed`` after failed or incomplete verification
  or an escalation;
* ``O1`` — the produced outputs match the declared output schema.

Plan-level codes cover a result that does not belong to the supplied program:

* ``P1`` — no plan exists for the goal, stage, or pipeline named in the result;
* ``P2`` — the plan or result declares a format version this auditor does not
  support, so a conformance verdict would be unreliable (see
  ``docs/formats.md`` for the versioning policy);
* ``P3`` — the trace was produced under a different plan;
* ``P4`` — a pipeline result does not match the declared pipeline (stages
  missing or reordered, a stage run after a failure, a stage taken from another
  run).

What this does and does not buy. The auditor needs only the plan (recompiled
from source) and the result JSON, so anyone can run it. It detects a record
edited after it was sealed. It does **not** re-run the checks: a recorded
``pass`` is taken as recorded. Whoever can produce a chain from scratch (any
author of an unsigned record, or the key holder of a signed one) can produce a
consistent false record. See ``CLAIMS.md``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any, Iterable

from intentflow.compiler import PLAN_FORMAT_VERSION
from intentflow.trace import (
    TRACE_FORMAT_VERSION,
    CANONICAL_PHASES,
    GENESIS_HASH,
    Event,
    derive_trace_id,
    link_hash,
    plan_digest,
    result_digest,
)

#: Plan format versions this auditor can verify. Pre-1.0 the policy is
#: exact-match: a minor bump may change plan semantics, so an out-of-range plan
#: is reported (P2) rather than audited on optimistic assumptions.
SUPPORTED_PLAN_FORMATS = frozenset({PLAN_FORMAT_VERSION})

#: Result/trace (witness) format versions this auditor can verify. Same
#: exact-match policy as plans, tracked independently.
SUPPORTED_TRACE_FORMATS = frozenset({TRACE_FORMAT_VERSION})

#: Statuses a run that started can end in. ``failed_validation`` is absent: such
#: a run never started, so it has no trace and nothing to audit.
_AUDITABLE_STATUSES = frozenset(
    {
        "completed",
        "needs_human",
        "blocked",
        "failed_verification",
        "backend_error",
        "failed",
    }
)

#: Every key the chain covers or that carries the chain. Anything else in these
#: objects would be unprotected text next to a valid hash or signature.
_EVENT_KEYS = frozenset({"seq", "phase", "event", "detail", "prev_hash", "hash"})
_CHAIN_KEYS = frozenset({"algo", "length", "root", "signatures"})
_SIGNATURE_KEYS = frozenset({"algo", "signature", "key_id", "public_key"})
_FAILURE_KEYS = frozenset(
    {
        "type",
        "message",
        "phase",
        "terminal_event_recorded",
        "trace_recording_error",
        "seal_error",
    }
)
_PIPELINE_KEYS = frozenset(
    {"pipeline", "status", "stages", "trace", "complete", "failure"}
)

#: Statuses for which the run reached verification/uncertainty phases.
_EXECUTED_STATUSES = ("completed", "needs_human", "blocked", "failed_verification")


@dataclass
class Violation:
    code: str
    message: str


def _verification_status(statuses: Iterable[str]) -> str:
    """Derive fail-closed aggregate verification state from check statuses."""
    values = list(statuses)
    if any(status == "fail" for status in values):
        return "failed"
    if not values or any(status != "pass" for status in values):
        return "incomplete"
    return "passed"


def _unknown_keys(
    value: dict[str, Any], known: frozenset[str], code: str, what: str
) -> list[Violation]:
    unknown = sorted(set(value) - known)
    if not unknown:
        return []
    return [Violation(code, f"{what} has fields that nothing commits to: {unknown}")]


def _verify_hmac_signature(
    entry: dict[str, Any],
    root: str,
    sign_key: bytes | None,
    keys: dict[str, bytes] | None,
) -> Violation | None:
    """Verify one ``hmac-sha256`` seal signature entry. Returns a ``T3``
    Violation, or ``None`` if it verifies. Key material is never echoed; a
    ``key_id`` is an identifier, not a secret, so it may appear in messages."""
    key_id = entry.get("key_id")
    if key_id is not None:
        key = (keys or {}).get(key_id)
        if key is None:
            return Violation("T3", f"trace signed with unknown key id {key_id!r}")
    else:
        key = sign_key
        if key is None:
            return Violation("T3", "trace is signed but no key was provided to verify it")
    expected = hmac.new(key, root.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(entry.get("signature", ""))):
        which = f" (key id {key_id!r})" if key_id is not None else ""
        return Violation("T3", f"trace signature is invalid{which}")
    return None


def _verify_ed25519_signature(
    entry: dict[str, Any],
    root: str,
    verifiers: "dict[str | None, bytes] | None",
) -> Violation | None:
    """Verify one ``ed25519`` seal signature entry against a *trusted* public
    key supplied out of band (never the key embedded in the entry, which a
    forger controls). ``verifiers`` maps ``key_id`` to trusted public-key bytes.
    Returns a ``T3`` Violation, or ``None`` if it verifies."""
    verifiers = verifiers or {}
    key_id = entry.get("key_id")
    # A named key (by key_id) takes precedence; the default trusted key (stored
    # under None, e.g. a single IFLOW_TRACE_PUBLIC_KEY) verifies any seal.
    public_key = verifiers.get(key_id) if key_id is not None else None
    if public_key is None:
        public_key = verifiers.get(None)
    if public_key is None:
        which = f" for key id {key_id!r}" if key_id is not None else ""
        return Violation(
            "T3", f"trace has an ed25519 signature but no trusted public key was provided{which}"
        )
    # Lazy import: the public-key backend needs `cryptography` (optional extra),
    # so it is only imported when an ed25519 signature is actually verified.
    from intentflow.signing import verify_root

    if not verify_root(root, str(entry.get("signature", "")), public_key):
        which = f" (key id {key_id!r})" if key_id is not None else ""
        return Violation("T3", f"trace ed25519 signature is invalid{which}")
    return None


def _check_trace_chain(
    trace: list[dict[str, Any]],
    chain: dict[str, Any] | None = None,
    sign_key: bytes | None = None,
    keys: dict[str, bytes] | None = None,
    verifiers: "dict[str, bytes] | None" = None,
    require_signed: bool = False,
) -> list[Violation]:
    """Recompute the hash chain independently and verify any seal signatures.

    This makes the trace tamper-*evident* on its own: an edited, deleted, or
    reordered event breaks the chain regardless of the plan. A valid signature
    additionally proves the trace was sealed by a key holder. HMAC signatures
    are verified with ``sign_key`` (the default, keyless case) or a named key
    from ``keys`` (selected by the entry's ``key_id``, so rotation keeps old
    witnesses verifiable); Ed25519 signatures are verified with public keys from
    ``verifiers`` (see :mod:`intentflow.signing`).

    The bare chain proves *integrity*, not *authenticity*: a forger can edit an
    event, recompute every downstream link, and drop the seal's ``signatures``
    list, leaving a chain-valid but unsigned witness. By default such a witness
    is conformant (sealing is opt-in). ``require_signed`` closes that downgrade
    path: when set, a witness with no signature that verifies against the
    supplied keys is a ``T3`` violation, so a stripped or absent seal is
    detected rather than silently accepted."""
    violations: list[Violation] = []
    prev = GENESIS_HASH
    for event in trace:
        if event.get("prev_hash") != prev:
            violations.append(
                Violation(
                    "T3",
                    f"trace hash chain broken at seq {event.get('seq')}: "
                    "prev_hash does not match the previous event",
                )
            )
            return violations
        if event.get("hash") != link_hash(prev, event):
            violations.append(
                Violation(
                    "T3",
                    f"trace event seq {event.get('seq')} has been altered "
                    "(recomputed hash does not match)",
                )
            )
            return violations
        violations += _unknown_keys(
            event, _EVENT_KEYS, "T3", f"trace event seq {event.get('seq')}"
        )
        prev = event["hash"]

    if chain is None:
        if require_signed:
            # Dropping the whole seal must not be an easier downgrade than
            # stripping its signature list.
            violations.append(
                Violation("T3", "trace has no seal, but a signed witness was required")
            )
    else:
        violations += _unknown_keys(chain, _CHAIN_KEYS, "T3", "the trace seal")
        if chain.get("algo") != "sha256-chain":
            violations.append(
                Violation("T3", f"unknown trace chain algorithm {chain.get('algo')!r}")
            )
        if chain.get("root") != prev:
            violations.append(
                Violation("T3", "sealed trace root does not match the recomputed chain")
            )
        if chain.get("length") != len(trace):
            violations.append(
                Violation("T3", "sealed trace length does not match the trace")
            )
        verified = 0
        for entry in chain.get("signatures", []):
            violations += _unknown_keys(entry, _SIGNATURE_KEYS, "T3", "a signature")
            algo = entry.get("algo")
            if algo == "hmac-sha256":
                v = _verify_hmac_signature(entry, prev, sign_key, keys)
            elif algo == "ed25519":
                v = _verify_ed25519_signature(entry, prev, verifiers)
            else:
                v = Violation("T3", f"trace has an unknown signature algorithm {algo!r}")
            if v is not None:
                violations.append(v)
            else:
                verified += 1
        if require_signed and verified == 0:
            violations.append(
                Violation(
                    "T3",
                    "trace has no signature that verifies against the supplied "
                    "keys, but a signed witness was required",
                )
            )
    return violations


def verify_trace_stream(lines: "list[str] | str") -> dict[str, Any]:
    """Chain-verify a streamed JSONL trace (issue #82), distinguishing a
    complete run from a truncated-but-valid prefix.

    A streamed trace is a hash chain written one event per line as the run
    proceeds, so a process killed mid-run leaves a prefix that still verifies
    from genesis. Pass the file contents (a string) or a list of lines. Returns
    ``{events, runs, complete, chain_ok, violations}``: ``complete`` is True only
    when the last run reached its terminal event (``run_completed`` or
    ``run_failed``); ``chain_ok`` reports whether the events seen form intact
    chains.

    A file with several goals, or a pipeline, streams one chain per run. The
    chains are not linked to each other, so a whole run removed from the stream
    is not detectable here."""
    if isinstance(lines, str):
        raw_lines = lines.splitlines()
    else:
        raw_lines = list(lines)
    events: list[dict[str, Any]] = []
    for line in raw_lines:
        line = line.strip()
        if line:
            events.append(json.loads(line))
    runs: list[list[dict[str, Any]]] = []
    for event in events:
        if not runs or event.get("seq") == 1:
            runs.append([])
        runs[-1].append(event)
    terminal = (Event.RUN_COMPLETED, Event.RUN_FAILED)
    violations: list[Violation] = []
    for index, run in enumerate(runs):
        violations += _check_trace_integrity(run) + _check_trace_chain(run)
        if index < len(runs) - 1 and run[-1].get("event") not in terminal:
            violations.append(
                Violation("T1", f"run {index + 1} has no terminal event but another follows")
            )
    complete = bool(runs) and runs[-1][-1].get("event") in terminal
    return {
        "events": len(events),
        "runs": len(runs),
        "complete": complete,
        "chain_ok": not violations,
        "violations": [{"code": v.code, "message": v.message} for v in violations],
    }


def _check_trace_integrity(trace: list[dict[str, Any]]) -> list[Violation]:
    violations: list[Violation] = []
    seqs = [event["seq"] for event in trace]
    if seqs != list(range(1, len(seqs) + 1)):
        violations.append(
            Violation("T1", "trace sequence numbers are not contiguous from 1")
        )
    started = [event["phase"] for event in trace if event["event"] == Event.PHASE_STARTED]
    deduped: list[str] = []
    for phase in started:
        if not deduped or deduped[-1] != phase:
            deduped.append(phase)
    expected = [phase for phase in CANONICAL_PHASES if phase in deduped]
    if deduped != expected:
        violations.append(
            Violation(
                "T2",
                f"phases ran out of canonical order: {deduped} (expected {expected})",
            )
        )
    return violations


def _check_action_governance(
    plan: dict[str, Any], trace: list[dict[str, Any]]
) -> list[Violation]:
    violations: list[Violation] = []
    policy = plan["action_policy"]
    allowed = set(policy["allowed"])
    gated = set(policy["approval_required"])
    denied = set(policy["denied"])
    granted: set[str] = set()
    for event in trace:
        action = event["detail"].get("action")
        if event["event"] == Event.APPROVAL_GRANTED:
            granted.add(action)
        if event["event"] != Event.TOOL_INVOKED:
            continue
        if action in denied:
            violations.append(
                Violation("A3", f"denied action {action!r} was invoked")
            )
        elif action in gated:
            if action not in granted:
                violations.append(
                    Violation(
                        "A2",
                        f"approval-gated action {action!r} invoked without a "
                        "prior approval grant",
                    )
                )
        elif action not in allowed:
            violations.append(
                Violation(
                    "A1", f"action {action!r} invoked but not allowed by the plan"
                )
            )
    return violations


def _check_evidence_citations(result: dict[str, Any]) -> list[Violation]:
    evidence_ids = {item["id"] for item in result.get("evidence", [])}
    dangling = [c for c in result.get("citations", []) if c not in evidence_ids]
    if dangling:
        return [
            Violation(
                "E1",
                "result cites evidence that was never collected: "
                + ", ".join(dangling),
            )
        ]
    return []


def _check_evidence_coverage(
    plan: dict[str, Any], trace: list[dict[str, Any]]
) -> list[Violation]:
    recorded = {
        event["detail"].get("source")
        for event in trace
        if event["event"] == Event.EVIDENCE_COLLECTED
    }
    return [
        Violation(
            "E2",
            f"required evidence {source!r} was neither collected nor recorded "
            "as unavailable",
        )
        for source in plan["evidence_policy"]["required"]
        if source not in recorded
    ]


def _check_plan_identity(
    plan: dict[str, Any], trace: list[dict[str, Any]]
) -> list[Violation]:
    started = [e for e in trace if e["event"] == Event.RUN_STARTED]
    if len(started) == 1 and started[0]["detail"].get("plan_digest") == plan_digest(plan):
        return []
    return [
        Violation(
            "P3",
            "the trace was not produced under this plan (plan digest missing or "
            "different); audit it against the program version that ran",
        )
    ]


def _check_result_binding(
    plan: dict[str, Any], result: dict[str, Any], trace: list[dict[str, Any]]
) -> list[Violation]:
    """The result must be exactly what the terminal trace event committed to.

    The chain and its signatures cover trace events only. This is what extends
    them to the fields a consumer reads."""
    terminal = trace[-1] if trace else {"event": None, "detail": {}}
    if terminal["event"] not in (Event.RUN_COMPLETED, Event.RUN_FAILED):
        return [
            Violation(
                "R1",
                "the trace has no terminal event, so nothing commits to the "
                "reported result",
            )
        ]
    violations: list[Violation] = []
    detail = terminal["detail"]
    if detail.get("result_digest") != result_digest(result):
        violations.append(
            Violation(
                "R1",
                "the reported result differs from the one the trace committed to "
                "(outputs, evidence, status, or another field was changed)",
            )
        )
    status = result.get("status")
    failed = terminal["event"] == Event.RUN_FAILED
    witnessed = "failed" if failed else detail.get("status")
    if status != witnessed:
        violations.append(
            Violation(
                "S1",
                f"the trace ended as {witnessed!r} but the result reports {status!r}",
            )
        )
    if failed:
        reported_failure = result.get("failure") or {}
        violations += _unknown_keys(
            reported_failure, _FAILURE_KEYS, "R1", "the reported failure"
        )
        if any(
            reported_failure.get(key) != detail.get(key)
            for key in ("type", "message", "phase")
        ):
            violations.append(
                Violation("R1", "the reported failure differs from the one in the trace")
            )
    elif "failure" in result or "failure_receipt" in result:
        violations.append(
            Violation("R1", "the result reports a failure that is not in the trace")
        )
    expected_id = derive_trace_id(plan, terminal.get("hash", ""))
    reported_ids = (result.get("trace_id"), result.get("summary", {}).get("trace_id"))
    if any(trace_id != expected_id for trace_id in reported_ids):
        violations.append(
            Violation("R1", "the trace id does not match the plan and trace")
        )
    return violations


def _check_uncertainty_coverage(
    plan: dict[str, Any], trace: list[dict[str, Any]]
) -> list[Violation]:
    evaluated = {
        (event["detail"].get("condition"), event["detail"].get("action"))
        for event in trace
        if event["event"] in (Event.RULE_EVALUATED, Event.RULE_NOT_EVALUABLE)
    }
    return [
        Violation(
            "U1",
            f"uncertainty rule 'if {rule['condition']['text']} "
            f"{rule['action']['name']}' was never evaluated or recorded",
        )
        for rule in plan["uncertainty_policy"]["rules"]
        if (rule["condition"]["text"], rule["action"]["name"]) not in evaluated
    ]


def _check_verification_coverage(
    plan: dict[str, Any], result: dict[str, Any], trace: list[dict[str, Any]]
) -> list[Violation]:
    violations: list[Violation] = []
    witnessed = {
        event["detail"].get("id"): event["detail"].get("status")
        for event in trace
        if event["event"] == Event.CHECK_EVALUATED
    }
    for rule in plan["verification_policy"]["rules"]:
        if rule["rule_id"] not in witnessed:
            violations.append(
                Violation("V1", f"verification rule {rule['rule_id']} was never checked")
            )

    verification = result.get("verification", {})
    reported = {
        check["id"]: check["status"]
        for check in verification.get("checks", [])
    }
    for check_id, witnessed_status in witnessed.items():
        if check_id is None:
            continue
        reported_status = reported.get(check_id)
        if reported_status != witnessed_status:
            violations.append(
                Violation(
                    "V1",
                    f"check {check_id} was {witnessed_status!r} in the trace but "
                    f"the result reports {reported_status!r}",
                )
            )

    actual_status = _verification_status(reported.values())
    actually_passed = actual_status == "passed"
    claimed_passed = verification.get("passed")
    if claimed_passed is not None and claimed_passed != actually_passed:
        violations.append(
            Violation(
                "V1",
                "the result's verification 'passed' flag contradicts its own checks",
            )
        )
    claimed_status = verification.get("status")
    if claimed_status is not None and claimed_status != actual_status:
        violations.append(
            Violation(
                "V1",
                f"the result's verification status {claimed_status!r} contradicts "
                f"the check-derived status {actual_status!r}",
            )
        )
    return violations


def _check_status_consistency(result: dict[str, Any]) -> list[Violation]:
    status = result.get("status")
    if status != "completed":
        return []
    violations: list[Violation] = []
    verification = result.get("verification", {})
    check_status = _verification_status(
        check.get("status") for check in verification.get("checks", [])
    )
    if verification.get("passed") is False or check_status != "passed":
        violations.append(
            Violation(
                "S1",
                "status is 'completed' but verification did not fully pass; "
                "failed or incomplete verification may never be reported as success",
            )
        )
    if result.get("escalations"):
        violations.append(
            Violation(
                "S1",
                "status is 'completed' but the run recorded escalations",
            )
        )
    return violations


def _check_output_contract(plan: dict[str, Any], result: dict[str, Any]) -> list[Violation]:
    fields = plan["output_schema"]["fields"]
    declared = {f["name"] for f in fields}
    required = {f["name"] for f in fields if not f.get("optional")}
    produced = set(result.get("outputs", {}))
    violations: list[Violation] = []
    undeclared = produced - declared
    if undeclared:
        violations.append(
            Violation(
                "O1",
                f"outputs include undeclared fields: {sorted(undeclared)}",
            )
        )
    missing = required - produced
    if missing and result.get("verification", {}).get("passed"):
        violations.append(
            Violation(
                "O1",
                f"verification passed but required outputs are missing: "
                f"{sorted(missing)}",
            )
        )
    return violations


def _check_format_versions(
    plan: dict[str, Any], result: dict[str, Any]
) -> list[Violation]:
    """Verify the plan and result declare format versions this auditor supports.

    A conformance verdict is only meaningful if the auditor understands the
    shapes it is checking. An out-of-range version is reported as ``P2`` rather
    than audited on optimistic assumptions about a format this build predates or
    postdates. See ``docs/formats.md`` for the versioning policy."""
    violations: list[Violation] = []
    plan_version = plan.get("format_version")
    if plan_version not in SUPPORTED_PLAN_FORMATS:
        violations.append(
            Violation(
                "P2",
                f"plan format version {plan_version!r} is not supported by this "
                f"auditor (supports {sorted(SUPPORTED_PLAN_FORMATS)}); "
                "re-compile with a matching IntentFlow or consult docs/formats.md",
            )
        )
    trace_version = result.get("format_version")
    if trace_version not in SUPPORTED_TRACE_FORMATS:
        violations.append(
            Violation(
                "P2",
                f"result/trace format version {trace_version!r} is not supported "
                f"by this auditor (supports {sorted(SUPPORTED_TRACE_FORMATS)}); "
                "re-run with a matching IntentFlow or consult docs/formats.md",
            )
        )
    return violations


def audit_result(
    plan: dict[str, Any],
    result: dict[str, Any],
    sign_key: bytes | None = None,
    keys: dict[str, bytes] | None = None,
    verifiers: "dict[str | None, bytes] | None" = None,
    require_signed: bool = False,
) -> dict[str, Any]:
    """Audit one goal result against its compiled plan.

    ``sign_key`` verifies a keyless HMAC seal; ``keys`` (``{key_id: key}``)
    verifies rotated, key-id'd HMAC seals; ``verifiers`` (``{key_id: public_key}``)
    verifies Ed25519 seals. ``require_signed`` rejects a witness that carries no
    verifying signature (a stripped or absent seal), closing the downgrade path.
    See ``docs/trace-signing.md``."""
    # Version compatibility gates everything else: if the auditor does not
    # understand the plan/result shape, no downstream check is trustworthy.
    version_violations = _check_format_versions(plan, result)
    if version_violations:
        return {
            "goal": plan["goal"],
            "conformant": False,
            "violations": [{"code": v.code, "message": v.message} for v in version_violations],
        }
    status = result.get("status")
    if status not in _AUDITABLE_STATUSES:
        # Includes "failed_validation": this plan compiled, so a result saying
        # the program did not is a result for something else.
        message = (
            "the result reports 'failed_validation', but the supplied program "
            "compiles; there is no run here to audit"
            if status == "failed_validation"
            else f"unknown run status {status!r}"
        )
        return {
            "goal": plan["goal"],
            "conformant": False,
            "violations": [{"code": "S1", "message": message}],
        }
    trace = result.get("trace", [])
    chain = result.get("trace_chain")
    violations = (
        _check_trace_integrity(trace)
        + _check_trace_chain(trace, chain, sign_key, keys, verifiers, require_signed)
        + _check_plan_identity(plan, trace)
        + _check_result_binding(plan, result, trace)
        + _check_action_governance(plan, trace)
        + _check_evidence_citations(result)
        + _check_status_consistency(result)
        + _check_output_contract(plan, result)
    )
    if chain is None and not require_signed:
        violations.append(Violation("T3", "the trace is not sealed"))
    if status in _EXECUTED_STATUSES:
        violations += _check_evidence_coverage(plan, trace)
        violations += _check_uncertainty_coverage(plan, trace)
        violations += _check_verification_coverage(plan, result, trace)
    return {
        "goal": plan["goal"],
        "conformant": not violations,
        "violations": [{"code": v.code, "message": v.message} for v in violations],
    }


def _check_pipeline(
    document: dict[str, Any], result: dict[str, Any]
) -> list[Violation]:
    """Check what no single stage can show: that these stages are the declared
    pipeline, in order, from one run, each fed by the one before it."""
    name = result["pipeline"]
    declared = next(
        (p["stages"] for p in document.get("pipelines", []) if p["name"] == name), None
    )
    if declared is None:
        return [Violation("P1", f"no pipeline {name!r} in source")]
    stages = result.get("stages", [])
    ran = [stage.get("goal") for stage in stages]
    if not ran or ran != declared[: len(ran)]:
        return [Violation("P4", f"stages {ran} are not a prefix of {declared}")]
    violations: list[Violation] = []
    statuses = [stage.get("status") for stage in stages]
    if any(status != "completed" for status in statuses[:-1]):
        violations.append(
            Violation("P4", "a stage ran after an earlier stage did not complete")
        )
    if statuses[-1] == "completed" and len(ran) < len(declared):
        violations.append(
            Violation("P4", f"stages {declared[len(ran):]} are missing from the result")
        )
    previous_root = None
    for index, stage in enumerate(stages, start=1):
        # Each stage is sealed on its own. Only this position, inside the sealed
        # trace, says which run it was part of.
        position = {"name": name, "stage": index, "previous_root": previous_root}
        started = [e for e in stage.get("trace", []) if e["event"] == Event.RUN_STARTED]
        if not started or started[0]["detail"].get("pipeline") != position:
            violations.append(
                Violation(
                    "P4",
                    f"stage {stage['goal']!r} was not recorded as stage {index} of "
                    "this pipeline run",
                )
            )
        previous_root = (stage.get("trace_chain") or {}).get("root")
    violations += _unknown_keys(result, _PIPELINE_KEYS, "P4", "the pipeline result")
    if any(result.get(key) != stages[-1].get(key) for key in ("complete", "failure")):
        violations.append(
            Violation("P4", "the pipeline reports a failure its last stage does not")
        )
    if result.get("status") != statuses[-1]:
        violations.append(
            Violation(
                "S1",
                f"the pipeline reports {result.get('status')!r} but its last stage "
                f"ended as {statuses[-1]!r}",
            )
        )
    produced: dict[str, dict[str, Any]] = {}
    for stage in stages:
        for item in stage.get("evidence", []):
            goal, _, field_name = str(item.get("source")).partition(".")
            if goal not in produced:
                continue
            if item.get("summary") != str(produced[goal].get(field_name)):
                violations.append(
                    Violation(
                        "P4",
                        f"stage {stage['goal']!r} did not receive the {field_name!r} "
                        f"that stage {goal!r} reports",
                    )
                )
        produced[stage["goal"]] = stage.get("outputs", {})
    combined = [
        {**event, "stage": stage["goal"]}
        for stage in stages
        for event in stage.get("trace", [])
    ]
    if result.get("trace") != combined:
        violations.append(
            Violation("P4", "the combined trace differs from the stage traces")
        )
    return violations


def audit_document(
    document: dict[str, Any],
    result: dict[str, Any],
    sign_key: bytes | None = None,
    keys: dict[str, bytes] | None = None,
    verifiers: "dict[str | None, bytes] | None" = None,
    require_signed: bool = False,
) -> dict[str, Any]:
    """Audit a result file (single goal or pipeline) against a compiled
    document. Returns an aggregate report. ``sign_key``/``keys``/``verifiers``
    supply the HMAC and Ed25519 keys used to verify any trace seal;
    ``require_signed`` rejects a witness with no verifying signature (see
    ``audit_result``)."""
    plans = {plan["goal"]: plan for plan in document["goals"]}
    if "pipeline" in result:
        reports = []
        for stage in result["stages"]:
            plan = plans.get(stage["goal"])
            if plan is None:
                reports.append(
                    {
                        "goal": stage["goal"],
                        "conformant": False,
                        "violations": [
                            {
                                "code": "P1",
                                "message": f"no plan for stage goal {stage['goal']!r}",
                            }
                        ],
                    }
                )
                continue
            reports.append(
                audit_result(plan, stage, sign_key, keys, verifiers, require_signed)
            )
        own = _check_pipeline(document, result)
        return {
            "pipeline": result["pipeline"],
            "conformant": not own and all(r["conformant"] for r in reports),
            "violations": [{"code": v.code, "message": v.message} for v in own],
            "stages": reports,
        }
    plan = plans.get(result.get("goal"))
    if plan is None:
        return {
            "goal": result.get("goal"),
            "conformant": False,
            "violations": [
                {
                    "code": "P1",
                    "message": f"no plan for goal {result.get('goal')!r} in source",
                }
            ],
        }
    return audit_result(plan, result, sign_key, keys, verifiers, require_signed)
