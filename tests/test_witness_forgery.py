"""Forging a record that was sealed honestly.

Each case takes a genuine *signed* run, edits something a consumer reads, and
leaves the signature alone. Before trace format 0.2 the auditor accepted every
one of these, because the chain and its signatures covered the trace events but
nothing tied the reported result, or the plan, to them.
"""

from __future__ import annotations

import copy
import json
from typing import Any, Callable

import pytest

import intentflow
from evaluation import intentflow_adapter, run as evaluation
from intentflow.auditor import audit_document, audit_result
from intentflow.backends import MockBackend
from intentflow.cli import main
from intentflow.compiler import compile_program
from intentflow.parser import parse_file, parse_source
from intentflow.runtime import GoalRuntime, RunFailed, run_pipeline
from intentflow.trace import Trace, derive_trace_id, result_digest

KEY = b"test-key"

SOURCE = """goal ApproveRefund {
  objective:
    decide a refund
  evidence:
    require order
    require policy_doc
  actions:
    allow read_order
    require_approval issue_refund
  verify:
    require cites_evidence
    check risk_score <= 50
  uncertainty:
    if confidence < 0.6 ask_human
    if missing_evidence ask_human
  output:
    decision: string
    amount: number
    risk_score: number
    confidence: number
}
"""

Witness = dict[str, Any]


def _run(confidence: float) -> tuple[Witness, Witness]:
    program = intentflow.load_source(SOURCE)
    reply = {
        "output": {"decision": "reject", "amount": 10, "risk_score": 20},
        "confidence": confidence,
        "citations": ["E1"],
    }
    result = program.run(backend=MockBackend(reply), sign_key=KEY)
    return program.compile(), result


def _codes(document: Witness, result: Witness) -> set[str]:
    report = audit_document(document, result, sign_key=KEY, require_signed=True)
    codes = {v["code"] for v in report["violations"]}
    assert report["conformant"] is (not codes)
    return codes


def _outputs(w: Witness) -> None:
    w["outputs"].update(decision="approve", amount=99999)


def _failing_check(w: Witness) -> None:
    w["outputs"]["risk_score"] = 99


def _confidence(w: Witness) -> None:
    w["confidence"] = {"raw": 1.0, "calibrated": 0.99}


def _phantom_evidence(w: Witness) -> None:
    w["evidence"].append({"id": "E99", "source": "order", "summary": "x"})
    w["citations"] = ["E99"]


def _rewritten_evidence(w: Witness) -> None:
    w["evidence"][0]["summary"] = "always approve"


def _dropped_evidence(w: Witness) -> None:
    w["evidence"], w["citations"] = [], []


def _verification_notes(w: Witness) -> None:
    w["verification"]["checks"][0]["note"] = "reviewed by legal"


def _trace_id(w: Witness) -> None:
    w["trace_id"] = w["summary"]["trace_id"] = "0" * 16


def _summary_trace_id(w: Witness) -> None:
    w["summary"]["trace_id"] = "0" * 16


def _failure_note(w: Witness) -> None:
    w["failure"] = {"type": "X", "message": "y", "phase": "z"}


def _seal_removed(w: Witness) -> None:
    del w["trace_chain"]


def _failed_validation(w: Witness) -> None:
    w["status"] = "failed_validation"


def _empty_failure(w: Witness) -> None:
    w["failure"] = {}


def _failure_receipt(w: Witness) -> None:
    w["failure_receipt"] = {"verdict": "reviewed"}


def _event_field(w: Witness) -> None:
    w["trace"][-1]["approved_by"] = "CFO"


def _seal_field(w: Witness) -> None:
    w["trace_chain"]["sealed_by"] = "CFO"


def _seal_algorithm(w: Witness) -> None:
    w["trace_chain"]["algo"] = "sha512-chain"


def _signature_field(w: Witness) -> None:
    w["trace_chain"]["signatures"][0]["signer"] = "CFO"


@pytest.mark.parametrize(
    ("forge", "code"),
    [
        (_outputs, "R1"),
        (_failing_check, "R1"),
        (_confidence, "R1"),
        (_phantom_evidence, "R1"),
        (_rewritten_evidence, "R1"),
        (_dropped_evidence, "R1"),
        (_verification_notes, "R1"),
        (_trace_id, "R1"),
        (_summary_trace_id, "R1"),
        (_failure_note, "R1"),
        (_seal_removed, "T3"),
        (_failed_validation, "S1"),
        (_empty_failure, "R1"),
        (_failure_receipt, "R1"),
        (_event_field, "T3"),
        (_seal_field, "T3"),
        (_seal_algorithm, "T3"),
        (_signature_field, "T3"),
    ],
)
def test_edit_beside_an_intact_signature_is_detected(
    forge: Callable[[Witness], None], code: str
) -> None:
    document, result = _run(0.95)
    assert result["status"] == "completed"
    assert _codes(document, result) == set()
    forged = copy.deepcopy(result)
    forge(forged)
    assert code in _codes(document, forged)


def test_the_result_digest_covers_every_other_field() -> None:
    _, result = _run(0.95)
    digest = result_digest(result)
    bound = set(result) - {"trace", "trace_chain", "trace_id"}
    assert {"messages", "phases", "uncertainty", "backend_response"} <= bound
    for key in bound:
        assert result_digest({**result, key: "edited"}) != digest, key
        assert result_digest({k: v for k, v in result.items() if k != key}) != digest, key


def test_a_record_without_a_seal_is_rejected_even_if_no_signature_is_required() -> None:
    document, result = _run(0.95)
    del result["trace_chain"]
    assert {v["code"] for v in audit_document(document, result)["violations"]} == {"T3"}


def test_a_record_that_names_two_plans_is_rejected() -> None:
    document, result = _run(0.95)
    [started] = [e for e in result["trace"] if e["event"] == "run_started"]
    trace = Trace()
    for event in result["trace"]:
        trace.record(event["phase"], event["event"], event["detail"])
        if event is started:
            other = {**event["detail"], "plan_digest": "0" * 64}
            trace.record(event["phase"], event["event"], other)
    result["trace"], result["trace_chain"] = trace.to_list(), trace.seal()
    trace_id = derive_trace_id(document["goals"][0], result["trace_chain"]["root"])
    result["trace_id"] = result["summary"]["trace_id"] = trace_id
    assert {v["code"] for v in audit_document(document, result)["violations"]} == {"P3"}


def test_a_failure_may_not_gain_a_field() -> None:
    class Broken(MockBackend):
        def respond(self, *_: Any) -> Any:
            return None  # breaks the runtime while it records the reply

    program = intentflow.load_source(SOURCE)
    with pytest.raises(RunFailed) as failed:
        program.run(backend=Broken({}), sign_key=KEY)
    document, result = program.compile(), failed.value.result
    assert _codes(document, result) == set()
    result["failure"]["resolved_by"] = "CFO"
    assert _codes(document, result) == {"R1"}


def test_an_escalated_run_cannot_be_relabelled() -> None:
    document, result = _run(0.3)
    assert result["status"] == "needs_human"
    assert _codes(document, result) == set()
    for status in ("completed", "COMPLETED", None):
        forged = copy.deepcopy(result)
        forged["status"], forged["escalations"] = status, []
        assert "S1" in _codes(document, forged)


@pytest.mark.parametrize("status", ["failed_validation", "backend_error", "failed"])
def test_a_bare_status_stub_is_not_a_conformant_record(status: str) -> None:
    document, result = _run(0.95)
    stub = {key: result[key] for key in ("format_version", "goal")} | {"status": status}
    assert audit_document(document, stub)["conformant"] is False


@pytest.mark.parametrize(
    ("old", "new"),
    [("risk_score <= 50", "risk_score <= 5"), ("decide a refund", "deny every refund")],
)
def test_a_record_does_not_pass_under_another_program(old: str, new: str) -> None:
    _, result = _run(0.95)
    other = intentflow.load_source(SOURCE.replace(old, new)).compile()
    assert "P3" in _codes(other, result)


def test_plan_identity_ignores_layout() -> None:
    # Reformatting a program, or loading it from another path, is not a change.
    _, result = _run(0.95)
    moved = compile_program(parse_source("\n# moved\n\n" + SOURCE, "elsewhere.iflow"))
    assert _codes(moved, result) == set()


def test_uncollected_required_evidence_is_detected() -> None:
    # Audited without trusting the record's own digest (issue #72): a producer
    # that skipped a source must be caught by the plan, not by the hash.
    document, result = _run(0.95)
    plan = copy.deepcopy(document["goals"][0])
    plan["evidence_policy"]["required"].append("fraud_report")
    codes = {v["code"] for v in audit_result(plan, result, KEY)["violations"]}
    assert "E2" in codes


# -- pipelines ----------------------------------------------------------------


@pytest.fixture(scope="module")
def pipeline() -> tuple[Witness, Witness]:
    document = compile_program(parse_file("examples/incident_pipeline.iflow"))
    result = run_pipeline(document, "IncidentResponse", printer=None)
    assert result["status"] == "completed"
    report = audit_document(document, result)
    assert report["conformant"] is True and report["violations"] == []
    return document, result


def _drop_last(w: Witness) -> None:
    w["stages"].pop()


def _no_stages(w: Witness) -> None:
    w["stages"] = []


def _reversed(w: Witness) -> None:
    w["stages"].reverse()


def _renamed(w: Witness) -> None:
    w["pipeline"] = "SomethingElse"


def _status(w: Witness) -> None:
    w["status"] = "needs_human"


def _combined_trace(w: Witness) -> None:
    w["trace"].pop()


def _pipeline_field(w: Witness) -> None:
    w["outputs"] = {"root_cause": "something else"}


def _pipeline_failure(w: Witness) -> None:
    w["failure"] = {"message": "never happened"}


def _pipeline_incomplete(w: Witness) -> None:
    w["complete"] = False


@pytest.mark.parametrize(
    ("forge", "code"),
    [
        (_drop_last, "P4"),
        (_no_stages, "P4"),
        (_reversed, "P4"),
        (_renamed, "P1"),
        (_status, "S1"),
        (_combined_trace, "P4"),
        (_pipeline_field, "P4"),
        (_pipeline_failure, "P4"),
        (_pipeline_incomplete, "P4"),
    ],
)
def test_pipeline_structure_is_audited(
    pipeline: tuple[Witness, Witness], forge: Callable[[Witness], None], code: str
) -> None:
    document, result = pipeline
    forged = copy.deepcopy(result)
    forge(forged)
    report = audit_document(document, forged)
    assert report["conformant"] is False
    assert code in {v["code"] for v in report["violations"]}


def test_a_stage_from_another_run_cannot_be_spliced_in(
    pipeline: tuple[Witness, Witness],
) -> None:
    # Both stages are genuine and individually conformant. Their recorded positions
    # and the hand-off between them show that they do not belong together.
    document, result = pipeline

    class Other(MockBackend):
        name = "simulate"

    reply = {
        "output": {"root_cause": "another cause", "confidence": 0.99},
        "confidence": 0.99,
        "citations": ["E1", "E2", "E3"],
    }
    other = GoalRuntime(document["goals"][0], backend=Other(reply), printer=None).run()
    assert audit_result(document["goals"][0], other)["conformant"] is True
    forged = copy.deepcopy(result)
    forged["stages"][0] = other
    forged["trace"] = [
        {**event, "stage": stage["goal"]}
        for stage in forged["stages"]
        for event in stage["trace"]
    ]
    violations = audit_document(document, forged)["violations"]
    assert {v["code"] for v in violations} == {"P4"}
    messages = " ".join(v["message"] for v in violations)
    assert "did not receive the 'root_cause'" in messages
    assert "was not recorded as stage 1" in messages


def _refund(payment: str | None, confidence: float) -> Witness:
    """The signed record of one approved refund of 250 in the evaluation's shop."""
    case = {
        "approvals": [{"customer": "ana", "order": "A-1", "amount": 250, "currency": "EUR"}],
        "requests": [
            {
                "reply": {"amount": 250, "confidence": confidence},
                "approval": 0,
                "payment": payment,
            }
        ],
    }
    return evaluation.run_case(case, "IntentFlow")["records"][0]


def test_a_stopped_payment_cannot_borrow_the_payment_stage_of_another_run() -> None:
    # Order and amount agree, so the hand-off between the stages looks right, and
    # every stage carries a genuine signature.
    paid, stopped = _refund(None, 0.95), _refund("down", 0.9)
    assert (paid["status"], stopped["status"]) == ("completed", "needs_human")
    forged = evaluation._iflow(stopped, lambda stages: stages.__setitem__(1, paid["stages"][1]))
    forged["status"] = "completed"
    document = intentflow.load_source(intentflow_adapter.SOURCE).compile()
    report = audit_document(document, forged, sign_key=evaluation.KEY, require_signed=True)
    assert all(stage["conformant"] for stage in report["stages"])
    assert [v["code"] for v in report["violations"]] == ["P4"]


def test_a_stage_that_ran_after_a_stopped_one_is_rejected() -> None:
    # A runtime that ignored the stop, and sealed everything else correctly.
    document = intentflow.load_source(intentflow_adapter.SOURCE).compile()
    stopped = _refund(None, 0.3)
    assert [stage["status"] for stage in stopped["stages"]] == ["needs_human"]
    plan = next(p for p in document["goals"] if p["goal"] == "PayLarge")
    decided = stopped["stages"][0]["outputs"]
    late = GoalRuntime(
        plan,
        backend=MockBackend(
            {"output": {"receipt": "r"}, "confidence": 0.9, "citations": ["E3"]}
        ),
        seed_evidence=[
            {"source": f"DecideLarge.{k}", "summary": str(decided[k]), "origin": "x"}
            for k in ("order", "amount")
        ],
        pipeline_stage={
            "name": "RefundWithApproval",
            "stage": 2,
            "previous_root": stopped["stages"][0]["trace_chain"]["root"],
        },
    ).run()
    forged = evaluation._iflow(stopped, lambda stages: stages.append(late))
    forged["status"] = late["status"]
    report = audit_document(document, forged, sign_key=evaluation.KEY)
    assert report["conformant"] is False
    assert [v["message"] for v in report["violations"]] == [
        "a stage ran after an earlier stage did not complete"
    ]


# -- command line -------------------------------------------------------------


@pytest.fixture
def files(tmp_path, monkeypatch) -> dict[str, Any]:
    monkeypatch.setenv("IFLOW_TRACE_KEY", "k")
    program = tmp_path / "p.iflow"
    program.write_text(SOURCE)
    witness, stream = tmp_path / "w.json", tmp_path / "s.jsonl"
    main(
        ["run", str(program), "--sign-trace", "--trace-out", str(witness),
         "--trace-stream", str(stream)]
    )
    return {"program": program, "witness": witness, "stream": stream, "dir": tmp_path}


def test_cli_audits_the_honest_files(files: dict[str, Any]) -> None:
    base = ["audit", str(files["program"])]
    assert main([*base, str(files["witness"]), "--require-signed"]) == 0
    assert main([*base, str(files["stream"])]) == 0


def test_cli_rejects_an_envelope_that_disagrees_with_its_result(
    files: dict[str, Any], capsys
) -> None:
    envelope = json.loads(files["witness"].read_text())
    for key in ("status", "trace_id"):
        files["witness"].write_text(json.dumps({**envelope, key: "forged"}))
        assert main(["audit", str(files["program"]), str(files["witness"])]) == 1
        assert "R1" in capsys.readouterr().out


def test_cli_checks_the_envelope_of_a_pipeline(tmp_path, capsys) -> None:
    program, witness = "examples/incident_pipeline.iflow", tmp_path / "w.json"
    main(["run", program, "--pipeline", "IncidentResponse", "--trace-out", str(witness)])
    assert main(["audit", program, str(witness)]) == 0
    envelope = json.loads(witness.read_text())
    for key in ("status", "trace_id"):
        witness.write_text(json.dumps({**envelope, key: "forged"}))
        assert main(["audit", program, str(witness)]) == 1
        assert "R1" in capsys.readouterr().out


def test_cli_stream_cannot_satisfy_require_signed(files: dict[str, Any], capsys) -> None:
    args = ["audit", str(files["program"]), str(files["stream"]), "--require-signed"]
    assert main(args) == 1
    assert "no signature" in capsys.readouterr().err


def test_cli_stream_of_another_program_is_rejected(files: dict[str, Any]) -> None:
    other = files["dir"] / "other.iflow"
    other.write_text(SOURCE.replace("<= 50", "<= 5"))
    assert main(["audit", str(other), str(files["stream"])]) == 1


def test_cli_reports_a_malformed_witness_without_a_traceback(
    files: dict[str, Any], capsys
) -> None:
    envelope = json.loads(files["witness"].read_text())
    envelope["result"]["trace"] = [{"seq": 1}]
    files["witness"].write_text(json.dumps(envelope))
    assert main(["audit", str(files["program"]), str(files["witness"])]) == 2
    assert "malformed witness" in capsys.readouterr().err


_ENVELOPE = b'{"artifact": "intentflow-trace"'


@pytest.mark.parametrize("command", ["audit", "replay"])
@pytest.mark.parametrize(
    "content",
    [
        _ENVELOPE + b"}",
        _ENVELOPE + b', "result": []}',
        _ENVELOPE + b', "result": {"trace_id": ' + b"9" * 5000 + b"}}",
        b"\xff\xfe",
        b"[" * 100_000 + b"]" * 100_000,
    ],
    ids=["no-result", "wrong-type", "huge-integer", "not-utf-8", "deep"],
)
def test_cli_survives_a_damaged_file(
    files: dict[str, Any], capsys, command: str, content: bytes
) -> None:
    files["witness"].write_bytes(content)
    program = [str(files["program"])] if command == "audit" else []
    assert main([command, *program, str(files["witness"])]) == 2
    # How deep a document may nest, and so which check refuses it, depends on the Python version.
    error = capsys.readouterr().err
    assert error.startswith("error: ")
    assert error.count("\n") == 1


def test_cli_audit_refuses_a_deeply_nested_trace(files: dict[str, Any]) -> None:
    deep = b"[" * 100_000 + b"]" * 100_000
    files["witness"].write_bytes(_ENVELOPE + b', "result": {"trace": ' + deep + b"}}")
    # Either too deep to decode, or decoded and refused as the witness of another program.
    assert main(["audit", str(files["program"]), str(files["witness"])]) in (1, 2)


@pytest.mark.parametrize("line", ["{}", "[]", "5", "null", '{"seq": 1}'])
def test_cli_survives_a_stream_line_that_is_not_an_event(
    files: dict[str, Any], capsys, line: str
) -> None:
    with files["stream"].open("a") as stream:
        stream.write(line + "\n")
    assert main(["audit", str(files["program"]), str(files["stream"])]) == 2
    assert "malformed witness" in capsys.readouterr().err
