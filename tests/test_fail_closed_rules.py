"""A safeguard that cannot be checked must not count as satisfied.

Each case here once ended in ``completed`` (or compiled without an error) while
the rule guarding it had silently done nothing.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

import intentflow
from intentflow.analyzer import analyze_program
from intentflow.auditor import audit_document, verify_trace_stream
from intentflow.backends import (
    MockBackend,
    SimulatedCognition,
    assemble_messages,
    try_parse_json,
)
from intentflow.cli import main
from intentflow.compiler import CompileError, classify_verification, compile_program
from intentflow.parser import parse_source


def _source(
    rule: str = "if missing_evidence ask_human",
    check: str = "require cites_evidence",
    evidence: str = "require logs",
    output: str = "answer: string",
) -> str:
    return (
        "goal G {\n  objective:\n    answer\n"
        f"  evidence:\n    {evidence}\n"
        "  actions:\n    allow read_logs\n"
        f"  verify:\n    {check}\n"
        f"  uncertainty:\n    {rule}\n"
        f"  output:\n    {output}\n    confidence: number\n}}\n"
    )


def _run(source: str, _output: dict[str, Any] | None = None, **reply: Any) -> dict[str, Any]:
    """Run ``source`` against a scripted reply; the result must also audit clean,
    so failing closed never makes an honest record look forged."""
    program = intentflow.load_source(source)
    payload = {"output": {"answer": "a", **(_output or {})}, "citations": ["E1"], **reply}
    result = program.run(backend=MockBackend(payload))
    round_tripped = json.loads(json.dumps(result))
    assert audit_document(program.compile(), round_tripped)["violations"] == []
    return result


# -- confidence ---------------------------------------------------------------


def test_a_usable_confidence_still_completes() -> None:
    result = _run(_source("if confidence < 0.7 ask_human"), confidence=0.95)
    assert result["status"] == "completed"


@pytest.mark.parametrize(
    "reported",
    [
        None,
        True,  # a bool is an int in Python and used to read as 1.0
        float("nan"),  # every comparison with NaN is false
        float("inf"),
        "nan",
        "high",
        30,  # 30%, not certainty; used to be clamped to 1.0
        -0.5,
    ],
)
def test_an_unusable_confidence_triggers_the_guard(reported: Any) -> None:
    result = _run(_source("if confidence < 0.7 ask_human"), confidence=reported)
    assert result["status"] == "needs_human"
    assert result["confidence"] == {"raw": None, "calibrated": None}
    [decision] = result["uncertainty"]["decisions"]
    assert (decision["evaluable"], decision["triggered"]) == (False, True)


def test_an_omitted_confidence_triggers_the_guard() -> None:
    assert _run(_source("if confidence < 0.7 ask_human"))["status"] == "needs_human"


# -- other metrics and signals ------------------------------------------------


def test_an_omitted_optional_metric_triggers_its_block_rule() -> None:
    source = _source("if risk > 50 block_action", output="answer: string\n    risk: number?")
    assert _run(source, confidence=0.9)["status"] == "blocked"
    assert _run(source, {"risk": 10}, confidence=0.9)["status"] == "completed"


def test_an_unknown_signal_blocks_when_it_guards_an_action() -> None:
    source = _source("if fraud_suspected block_action")
    assert "IFLOW008" in {d.code for d in analyze_program(parse_source(source))}
    assert _run(source, confidence=0.9)["status"] == "blocked"


def test_an_unevaluable_rule_without_a_safety_action_is_only_recorded() -> None:
    result = _run(_source("if fraud_suspected retry"), confidence=0.9)
    assert result["status"] == "completed"
    assert result["uncertainty"]["decisions"][0]["evaluable"] is False


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        ({"security_risk": False}, "completed"),
        ({"security_risk": True}, "blocked"),
        ({}, "blocked"),
        ({"security_risk": "no"}, "blocked"),
    ],
)
def test_security_risk_must_be_reported_as_a_bool(
    reply: dict[str, Any], status: str
) -> None:
    source = _source("if security_risk block_action")
    assert _run(source, confidence=0.9, **reply)["status"] == status


def test_the_model_is_asked_for_the_signals_the_program_uses() -> None:
    def prompt(rule: str) -> str:
        return assemble_messages(compile_program(parse_source(_source(rule)))["goals"][0], [])[1]

    assert '"security_risk"' in prompt("if security_risk block_action")
    assert '"alternatives"' in prompt("if competing_hypotheses ask_human")
    unused = prompt("if missing_evidence ask_human")
    assert '"security_risk"' not in unused and '"alternatives"' not in unused


def test_the_simulator_reports_the_signals_the_program_uses() -> None:
    program = intentflow.load_source(_source("if security_risk block_action"))
    assert program.run(backend=SimulatedCognition())["status"] == "completed"


def test_json_constants_outside_the_standard_are_not_accepted() -> None:
    assert try_parse_json('{"confidence": NaN}') is None
    assert try_parse_json('{"confidence": Infinity}') is None


# -- evidence -----------------------------------------------------------------


def test_distrusted_evidence_cannot_be_the_only_support() -> None:
    source = _source(evidence="require logs\n    require rumours\n    distrust rumours")
    assert _run(source, confidence=0.9, citations=["E2"])["status"] == "failed_verification"
    assert _run(source, confidence=0.9, citations=["E1", "E2"])["status"] == "completed"


@pytest.mark.parametrize("returned", [None, {"line": 1}, 3, b"bytes"])
def test_a_handler_that_returns_no_text_is_a_failed_tool(returned: Any) -> None:
    program = intentflow.load_source(_source())
    program.register_tool("read_logs", ("logs",), lambda _source: returned)
    reply = {"output": {"answer": "a"}, "confidence": 0.9, "citations": ["E1"]}
    result = program.run(backend=MockBackend(reply))
    assert result["status"] == "needs_human"
    [failed] = [e for e in result["trace"] if e["event"] == "tool_failed"]
    assert "must return str" in failed["detail"]["error"]


# -- rules that cannot mean what they say -------------------------------------


@pytest.mark.parametrize(
    "condition",
    [
        "amount > order_total",
        "confidence < 70%",
        "balance < -5",
        "confidence < 0.7 and missing_evidence",
        "not missing_evidence",
    ],
)
def test_a_malformed_condition_is_an_error(condition: str) -> None:
    program = parse_source(_source(f"if {condition} block_action"))
    assert "IFLOW020" in {d.code for d in analyze_program(program) if d.severity == "error"}
    with pytest.raises(CompileError, match="unsupported condition"):
        compile_program(program)


@pytest.mark.parametrize(
    "check", ["check amount <= order_total", "check amount <= -5", "check amount ~ 5"]
)
def test_a_malformed_check_is_an_error(check: str) -> None:
    # It used to become a judged rule, which the simulated judge always passes.
    program = parse_source(_source(check=check))
    assert "IFLOW020" in {d.code for d in analyze_program(program) if d.severity == "error"}


@pytest.mark.parametrize(
    "rule",
    [
        "proposed fix must not include a rollback",
        "no rollback allowed",
        "never cite unverified sources",
        "answer without citations",
    ],
)
def test_a_prohibition_is_not_a_presence_check(rule: str) -> None:
    assert classify_verification(rule)["mode"] == "judged"


def test_a_rollback_prohibition_is_not_a_safety_control() -> None:
    def missing(check: str) -> str:
        source = _source(check=check).replace("allow read_logs", "allow deploy_change")
        profile = compile_program(parse_source(source))["goals"][0]["risk_profile"]
        return " ".join(profile["missing_safety_controls"])

    assert "rollback" not in missing("fix must include rollback path")
    assert "rollback" in missing("fix must not include rollback")


# -- command line -------------------------------------------------------------


@pytest.fixture
def program_file(tmp_path):
    path = tmp_path / "p.iflow"
    path.write_text(_source("if fraud_suspected retry"))
    return path


def test_run_points_at_analyzer_warnings(program_file, capsys) -> None:
    main(["run", str(program_file)])
    err = capsys.readouterr().err
    assert "IFLOW008" in err and "intentflow validate" in err


def test_run_says_why_evidence_is_missing(program_file, tmp_path, capsys) -> None:
    # The file exists, but built-in tools serve a fixed list of source names.
    program_file.write_text(_source(evidence="require order_record"))
    (tmp_path / "order_record.txt").write_text("order 1")
    main(["run", str(program_file), "--workspace", str(tmp_path)])
    out = capsys.readouterr().out
    assert "evidence missing:   order_record" in out and "register_tool" in out


def test_a_real_backend_without_a_workspace_warns(program_file, monkeypatch, capsys) -> None:
    reply = {"output": {"answer": "a"}, "confidence": 0.9, "citations": ["E1"]}
    monkeypatch.setattr("intentflow.cli.make_backend", lambda *_: MockBackend(reply))
    main(["run", str(program_file), "--backend", "openai"])
    assert "placeholder" in capsys.readouterr().err


def test_a_stream_of_several_runs_verifies(tmp_path, capsys) -> None:
    # One chain per goal; an honest two-goal stream used to be reported BROKEN.
    program = tmp_path / "two.iflow"
    program.write_text(_source() + _source().replace("goal G ", "goal H "))
    stream = tmp_path / "s.jsonl"
    main(["run", str(program), "--trace-stream", str(stream)])
    report = verify_trace_stream(stream.read_text())
    assert (report["runs"], report["complete"], report["chain_ok"]) == (2, True, True)
    assert main(["audit", str(program), str(stream)]) == 0

    lines = stream.read_text().splitlines()
    first_end = next(i for i, line in enumerate(lines) if '"run_completed"' in line)
    del lines[first_end]
    assert verify_trace_stream(lines)["chain_ok"] is False
