"""Command-line interface for IntentFlow.

Commands:

    intentflow parse <file>            print the AST as JSON
    intentflow validate <file>         analyzer diagnostics (--json for machines)
    intentflow lint <file>             advisory diagnostics only (warnings/info)
    intentflow compile <file>          print the execution plan (--out plan.json)
    intentflow inspect <file>          summarize goals, actions, evidence, warnings
    intentflow explain <file>          translate a goal into plain English
    intentflow format <file>           canonically reformat (--check / --write)
    intentflow run <file>              execute (defaults to the simulate backend)
    intentflow replay <trace.json>     readable summary of a saved trace (--json)
    intentflow audit <file> <result>   verify a run's trace against the plan
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from intentflow._version import __version__
from intentflow.analyzer import analyze_program, errors_in, warnings_in
from intentflow.auditor import audit_document, verify_trace_stream
from intentflow.backends import BACKENDS, make_backend
from intentflow.compiler import (
    CompileError,
    compile_program,
    inspect_program,
    plan_hash,
    source_hash,
)
from intentflow.explain import explain_program, render_explanation
from intentflow.formatter import format_source
from intentflow.judges import make_judge
from intentflow.parser import ParseError, parse_file
from intentflow.runtime import GoalRuntime, RunFailed, execute_program, run_pipeline
from intentflow.tools import PreGrantedApprover, TTYApprover, WebhookApprover
from intentflow.trace import Event, plan_digest


def _load(path: str):
    try:
        return parse_file(path)
    except FileNotFoundError:
        print(f"error: file not found: {path}", file=sys.stderr)
        raise SystemExit(2)
    except ParseError as exc:
        print(f"parse error: {exc}", file=sys.stderr)
        raise SystemExit(2)


def _compile_or_fail(program) -> dict:
    diagnostics = analyze_program(program)
    errors = errors_in(diagnostics)
    if errors:
        for diag in errors:
            print(diag.render(program.source_name), file=sys.stderr)
        print(f"compile failed: {len(errors)} error(s)", file=sys.stderr)
        raise SystemExit(1)
    try:
        return compile_program(program)
    except CompileError as exc:
        print(f"compile error: {exc}", file=sys.stderr)
        raise SystemExit(1)


def cmd_parse(args: argparse.Namespace) -> int:
    program = _load(args.file)
    print(json.dumps(program.to_dict(), indent=2))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    program = _load(args.file)
    diagnostics = analyze_program(program)
    errors = errors_in(diagnostics)
    warnings = warnings_in(diagnostics)

    if getattr(args, "json", False):
        report = {
            "source": program.source_name,
            "ok": not errors,
            "goals": len(program.goals),
            "error_count": len(errors),
            "warning_count": len(warnings),
            "diagnostics": [d.to_dict() for d in diagnostics],
        }
        print(json.dumps(report, indent=2))
        return 1 if errors else 0

    for diag in diagnostics:
        print(diag.render(program.source_name))
    if errors:
        print(f"validation failed: {len(errors)} error(s)", file=sys.stderr)
        return 1
    print(
        f"OK: {len(program.goals)} goal(s) valid"
        + (f" ({len(warnings)} warning(s))" if warnings else "")
    )
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    program = _load(args.file)
    diagnostics = [
        d for d in analyze_program(program) if d.severity in ("warning", "info")
    ]
    warnings = [d for d in diagnostics if d.severity == "warning"]

    if getattr(args, "json", False):
        report = {
            "source": program.source_name,
            "warning_count": len(warnings),
            "info_count": len(diagnostics) - len(warnings),
            "diagnostics": [d.to_dict() for d in diagnostics],
        }
        print(json.dumps(report, indent=2))
        return 1 if (warnings and args.strict) else 0

    for diag in diagnostics:
        print(diag.render(program.source_name))
    print(f"lint: {len(warnings)} warning(s), {len(diagnostics) - len(warnings)} info")
    if warnings and args.strict:
        return 1
    return 0


def cmd_compile(args: argparse.Namespace) -> int:
    program = _load(args.file)
    document = _compile_or_fail(program)
    payload = json.dumps(document, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(f"plan written to {args.out} (plan hash: {plan_hash(document)})")
        return 0
    print(payload)
    return 0


#: Discriminator + version marker for the on-disk witness envelope. Both
#: ``--trace-dir`` and ``--trace-out`` write this one shape; ``audit``/``replay``
#: key off ``artifact`` to unwrap it. The embedded result carries the
#: format_version the auditor version-checks (see #38 / docs/formats.md).
WITNESS_ARTIFACT = "intentflow-trace"


def _witness_id(result: dict) -> str:
    """The run's trace id. A pipeline has one per stage, so its record is
    identified by a hash of the whole result."""
    return result.get("trace_id") or plan_hash(result)


def build_witness_envelope(document: dict, result: dict, backend_name: str, program) -> dict:
    """The canonical on-disk witness: one run result wrapped with provenance.

    Both ``--trace-dir`` and ``--trace-out`` emit exactly this shape, so a third
    party can replay it with ``intentflow replay`` and verify it with
    ``intentflow audit`` regardless of which flag produced it — no shape
    heuristics on the happy path. The provenance (source path + hash, compiled
    plan hash, backend, timestamp) lets the witness stand on its own; the
    embedded ``result`` is the artifact the auditor checks."""
    return {
        "artifact": WITNESS_ARTIFACT,
        "intentflow_version": __version__,
        "trace_id": _witness_id(result),
        "timestamp": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "source": program.source_name,
        "source_hash": source_hash(program.source_text),
        "plan_hash": plan_hash(document),
        "backend": backend_name,
        "status": result.get("status"),
        "result": result,
    }


def _atomic_write_text(path: Path, payload: str) -> None:
    """Write ``payload`` in the target directory and atomically replace ``path``.

    A storage error leaves either the previous complete file or no claimed new
    artifact; it never deliberately leaves a half-written JSON witness.
    """
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _write_trace_artifact(
    trace_dir: str, document: dict, result: dict, backend_name: str, program
) -> str:
    """Write the canonical witness envelope to a generated path under
    ``trace_dir`` (one file per result)."""
    directory = Path(trace_dir)
    directory.mkdir(parents=True, exist_ok=True)
    label = result.get("goal") or result.get("pipeline") or "run"
    trace_id = _witness_id(result)
    timestamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"{label}-{timestamp}-{trace_id}.json"
    envelope = build_witness_envelope(document, result, backend_name, program)
    _atomic_write_text(path, json.dumps(envelope, indent=2))
    return str(path)


def _print_run_summary(result: dict) -> None:
    summary = result.get("summary")
    if not summary:  # e.g. a pipeline result
        print(f"\nstatus: {result.get('status')}")
        return
    print("\n--- run summary ---")
    print(f"  goal:               {result.get('goal')}")
    print(f"  status:             {result.get('status')}")
    print(f"  backend:            {result.get('backend')}")
    print(f"  confidence:         {summary.get('confidence')}")
    print(f"  verification:       {summary.get('verification_status')}")
    print(f"  uncertainty:        {summary.get('uncertainty_status')}")
    print(f"  actions requested:  {summary.get('actions_requested') or '(none)'}")
    blocked = [b.get("action") for b in summary.get("actions_blocked", [])]
    print(f"  actions blocked:    {blocked or '(none)'}")
    for event in result.get("trace", []):
        if event["event"] == Event.TOOL_FAILED:
            detail = event["detail"]
            print(f"  evidence missing:   {detail['source']} ({detail['error']})")
    print(f"  trace id:           {summary.get('trace_id')}")
    if result.get("failure"):
        failure = result["failure"]
        print(
            f"  failure:            {failure.get('type')} during "
            f"{failure.get('phase')}: {failure.get('message')}"
        )
    if result.get("escalations"):
        print("  escalations:")
        for esc in result["escalations"]:
            print(f"    - {esc.get('reason')}")


def _build_approver(args: argparse.Namespace):
    """Pick the approval channel for gated actions (precedence: webhook >
    interactive TTY > pre-granted --approve list)."""
    if args.approve_webhook:
        return WebhookApprover(args.approve_webhook)
    if args.approve_interactive:
        return TTYApprover()
    if args.approve:
        return PreGrantedApprover(set(args.approve))
    return None


def _sealing_config(args: argparse.Namespace) -> dict:
    """Assemble the trace-sealing keyword args for a run from ``--sign-trace``.

    ``--sign-trace`` seals the trace with HMAC (``IFLOW_TRACE_KEY``, optionally
    labelled by ``IFLOW_TRACE_KEY_ID``) and/or Ed25519 (``IFLOW_TRACE_SIGNING_KEY``,
    a PEM private-key path); at least one key source must be set. The two
    compose — set both to dual-sign. See ``docs/trace-signing.md``."""
    if not args.sign_trace:
        return {"sign_key": None, "key_id": None, "signers": None}
    hmac_secret = os.environ.get("IFLOW_TRACE_KEY")
    signing_key_path = os.environ.get("IFLOW_TRACE_SIGNING_KEY")
    if not hmac_secret and not signing_key_path:
        raise RuntimeError(
            "--sign-trace requires IFLOW_TRACE_KEY (HMAC) and/or "
            "IFLOW_TRACE_SIGNING_KEY (Ed25519 private-key PEM path)"
        )
    key_id = os.environ.get("IFLOW_TRACE_KEY_ID") or None
    sign_key = hmac_secret.encode("utf-8") if hmac_secret else None
    signers: list = []
    if signing_key_path:
        from intentflow.signing import Ed25519Signer

        try:
            pem = Path(signing_key_path).read_bytes()
        except OSError as exc:
            raise RuntimeError(
                f"IFLOW_TRACE_SIGNING_KEY: cannot read {signing_key_path!r}: {exc}"
            ) from exc
        signers.append(Ed25519Signer(pem, key_id))
    return {"sign_key": sign_key, "key_id": key_id, "signers": signers}


def _verify_public_keys() -> dict:
    """The Ed25519 public keys ``audit`` uses to verify seals.

    ``IFLOW_TRACE_PUBLIC_KEY`` (a PEM public-key path) is the default trusted
    key (stored under ``None``), so it verifies any Ed25519 seal regardless of
    its ``key_id`` label. No public key configured → no Ed25519 verification."""
    path = os.environ.get("IFLOW_TRACE_PUBLIC_KEY")
    if not path:
        return {}
    return {None: Path(path).read_bytes()}


def _parse_key_set(raw: str) -> dict[str, bytes]:
    """Parse ``IFLOW_TRACE_KEYS`` ("id=secret,id2=secret2") into {id: key}.

    Whitespace around ids/secrets is trimmed; malformed pairs (no ``=``) are
    skipped. Key material is never logged."""
    keys: dict[str, bytes] = {}
    for pair in raw.split(","):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        key_id, _, secret = pair.partition("=")
        key_id, secret = key_id.strip(), secret.strip()
        if key_id and secret:
            keys[key_id] = secret.encode("utf-8")
    return keys


def _verify_keys() -> tuple[bytes | None, dict[str, bytes]]:
    """The keys ``audit`` uses to verify HMAC trace seals.

    ``IFLOW_TRACE_KEY`` is the default (keyless-seal) key, retained for the
    single-key case; ``IFLOW_TRACE_KEYS`` supplies a rotation set of
    ``id=secret`` pairs used to verify key-id'd seals."""
    default = os.environ.get("IFLOW_TRACE_KEY")
    sign_key = default.encode("utf-8") if default else None
    raw = os.environ.get("IFLOW_TRACE_KEYS")
    keys = _parse_key_set(raw) if raw else {}
    return sign_key, keys


def cmd_run(args: argparse.Namespace) -> int:
    # --simulate is an explicit alias for the default simulate backend.
    backend_name = "simulate" if args.simulate else args.backend
    program = _load(args.file)
    cassette = args.cassette if backend_name == "replay" else args.record_cassette
    try:
        backend = make_backend(backend_name, cassette)
        # The judge shares the run's cassette: replay judges read from
        # --cassette, real judges record to --record-cassette. Their request
        # fingerprints never collide with the backend's.
        judge_name = args.judge or ("simulate" if backend_name == "simulate" else None)
        judge_cassette = args.cassette if judge_name == "replay" else args.record_cassette
        judge = make_judge(judge_name, judge_cassette) if judge_name else None
        seal_kwargs = _sealing_config(args)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    approver = _build_approver(args)
    printer = print if args.verbose else None
    if backend_name not in ("simulate", "mock") and not args.workspace:
        print(
            "warning: no --workspace given, so every evidence item is placeholder "
            "text, not real data",
            file=sys.stderr,
        )
    warnings = [d for d in analyze_program(program) if d.severity == "warning"]
    if warnings:
        print(
            f"note: {len(warnings)} analyzer warning(s) "
            f"({', '.join(sorted({d.code for d in warnings}))}); "
            f"see 'intentflow validate {args.file}'",
            file=sys.stderr,
        )

    # An opt-in JSONL sink streams each event to disk as it is recorded, so a
    # hard crash still leaves a chain-verifiable prefix. Opened here and closed
    # in the finally so a fail-closed TraceSinkError still releases the file.
    stream = open(args.trace_stream, "w", encoding="utf-8") if args.trace_stream else None
    if stream is not None:
        seal_kwargs["trace_sink"] = stream
    runtime_failed = False
    results: list[dict] = []
    try:
        try:
            if args.pipeline:
                document = _compile_or_fail(program)
                names = [p["name"] for p in document["pipelines"]]
                if args.pipeline not in names:
                    print(
                        f"error: pipeline {args.pipeline!r} not found; available: {names}",
                        file=sys.stderr,
                    )
                    return 1
                results = [
                    run_pipeline(
                        document,
                        args.pipeline,
                        backend=backend,
                        printer=printer,
                        workspace=args.workspace,
                        approver=approver,
                        judge=judge,
                        **seal_kwargs,
                    )
                ]
            elif args.goal:
                document = _compile_or_fail(program)
                results = [
                    execute_program(
                        program,
                        args.goal,
                        backend=backend,
                        printer=printer,
                        workspace=args.workspace,
                        approver=approver,
                        judge=judge,
                        **seal_kwargs,
                    )
                ]
            else:
                # Compile up front for the trace artifact, but let execute_program own
                # the analyze/compile phases so failed_validation is a *status*.
                diagnostics = analyze_program(program)
                document = compile_program(program) if not errors_in(diagnostics) else {}
                for goal in program.goals:
                    try:
                        results.append(
                            execute_program(
                                program,
                                goal.name,
                                backend=backend,
                                printer=printer,
                                workspace=args.workspace,
                                approver=approver,
                                judge=judge,
                                **seal_kwargs,
                            )
                        )
                    except RunFailed as exc:
                        results.append(exc.result)
                        runtime_failed = True
                        break
                # Deduplicate: a failed_validation result is identical per goal.
                if results and results[0]["status"] == "failed_validation":
                    results = results[:1]
        except RunFailed as exc:
            results = [exc.result]
            runtime_failed = True
    finally:
        if stream is not None:
            stream.close()
    if args.trace_stream:
        print(f"\ntrace streamed to {args.trace_stream}")

    if args.json:
        payload = results[0] if len(results) == 1 else results
        print(json.dumps(payload, indent=2))
    else:
        for result in results:
            _print_run_summary(result)

    exit_code = 1 if runtime_failed else 0
    for result in results:
        if result["status"] in (
            "failed_validation",
            "failed_verification",
            "backend_error",
            "blocked",
            "failed",
        ):
            exit_code = 1
        if result["status"] == "failed_validation" and not args.json:
            for diag in result.get("diagnostics", []):
                if diag["severity"] == "error":
                    print(
                        f"  {diag['severity']}[{diag['code']}]: {diag['message']} "
                        f"(line {diag['line']})",
                        file=sys.stderr,
                    )

    try:
        if args.trace_dir:
            for result in results:
                if result["status"] == "failed_validation":
                    continue  # nothing executed; no witness to save
                path = _write_trace_artifact(
                    args.trace_dir, document, result, backend.name, program
                )
                print(f"\ntrace written to {path}")
                print("  inspect it with 'intentflow replay', verify it with 'intentflow audit'")
        if args.trace_out:
            writable = [r for r in results if r["status"] != "failed_validation"]
            if len(writable) != 1:
                # --trace-out is one explicit path, so it takes exactly one witness.
                # A multi-goal run (or a run where everything failed validation) has
                # no single result to write here; direct the user to the per-result
                # forms instead of silently writing a bare list audit cannot consume.
                print(
                    f"error: --trace-out writes a single witness, but this run produced "
                    f"{len(writable)} auditable result(s); use --trace-dir (one file per "
                    f"result) or --goal NAME to select one goal",
                    file=sys.stderr,
                )
                return exit_code or 1
            envelope = build_witness_envelope(document, writable[0], backend.name, program)
            _atomic_write_text(Path(args.trace_out), json.dumps(envelope, indent=2))
            print(f"\ntrace written to {args.trace_out}")
            print("  inspect it with 'intentflow replay', verify it with 'intentflow audit'")
    except OSError as exc:
        print(f"error: could not write trace artifact atomically: {exc}", file=sys.stderr)
        return 1
    return exit_code


def cmd_format(args: argparse.Namespace) -> int:
    path = Path(args.file)
    try:
        original = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"error: file not found: {args.file}", file=sys.stderr)
        return 2
    # Parse first so we never reformat syntactically broken source.
    _load(args.file)
    formatted = format_source(original)
    if args.check:
        if formatted != original:
            print(f"{args.file}: not formatted (run 'intentflow format' to fix)",
                  file=sys.stderr)
            return 1
        print(f"{args.file}: already formatted")
        return 0
    if args.write:
        if formatted != original:
            path.write_text(formatted, encoding="utf-8")
            print(f"{args.file}: reformatted")
        else:
            print(f"{args.file}: already formatted")
        return 0
    sys.stdout.write(formatted)
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    program = _load(args.file)
    report = inspect_program(program)
    if getattr(args, "json", False):
        print(json.dumps(report, indent=2))
        return 0
    print(f"source: {report['source']}")
    for goal in report["goals"]:
        print(f"\ngoal {goal['goal']}")
        print(f"  objective:           {goal['objective'] or '(none)'}")
        print(f"  sections:            {', '.join(goal['sections']) or '(none)'}")
        print(f"  required evidence:   {', '.join(goal['required_evidence']) or '(none)'}")
        print(f"  optional evidence:   {', '.join(goal['optional_evidence']) or '(none)'}")
        print(f"  distrusted evidence: {', '.join(goal['distrusted_evidence']) or '(none)'}")
        print(f"  allowed actions:     {', '.join(goal['allowed_actions']) or '(none)'}")
        print(f"  approval-gated:      {', '.join(goal['approval_gated_actions']) or '(none)'}")
        print(f"  denied actions:      {', '.join(goal['denied_actions']) or '(none)'}")
        print(f"  output fields:       {', '.join(goal['output_fields']) or '(none)'}")
        for d in goal["diagnostics"]:
            position = f"line {d['line']}"
            print(f"  {d['severity']}[{d['code']}]: {d['message']} ({position})")
    for pipeline in report["pipelines"]:
        print(f"\npipeline {pipeline['name']}: {' -> '.join(pipeline['stages'])}")
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    program = _load(args.file)
    try:
        report = explain_program(program)
    except CompileError as exc:
        print(f"error: cannot explain a goal that does not compile: {exc}",
              file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps(report, indent=2))
        return 0
    sys.stdout.write(render_explanation(report))
    return 0


#: What reading an edited or damaged witness can raise: wrong shapes, text that
#: is not UTF-8 or JSON (``ValueError``), and nesting too deep to parse.
_MALFORMED = (AttributeError, KeyError, TypeError, ValueError, RecursionError)


def _malformed(exc: Exception) -> int:
    print(f"error: malformed witness ({type(exc).__name__}: {exc})", file=sys.stderr)
    return 2


def cmd_replay(args: argparse.Namespace) -> int:
    try:
        return _replay(json.loads(Path(args.trace).read_text(encoding="utf-8")), args)
    except FileNotFoundError:
        print(f"error: trace file not found: {args.trace}", file=sys.stderr)
        raise SystemExit(2)
    except _MALFORMED as exc:
        return _malformed(exc)


def _replay(artifact: Any, args: argparse.Namespace) -> int:
    if not (isinstance(artifact, dict) and artifact.get("artifact") == WITNESS_ARTIFACT):
        print(
            "error: not an IntentFlow witness envelope; produce one with "
            "'intentflow run ... --trace-out FILE' or '--trace-dir DIR'",
            file=sys.stderr,
        )
        return 2
    result = artifact["result"]
    if args.json:
        print(json.dumps(artifact, indent=2))
        return 0

    print("=== IntentFlow trace replay ===")
    if "artifact" in artifact:
        print(f"source:      {artifact.get('source')}")
        print(f"source hash: {artifact.get('source_hash')}")
        print(f"plan hash:   {artifact.get('plan_hash')}")
        print(f"timestamp:   {artifact.get('timestamp')}")
    print(f"goal:        {result.get('goal') or result.get('pipeline')}")
    print(f"backend:     {result.get('backend')}")
    print(f"model:       {result.get('model')}")
    print(f"status:      {result.get('status')}")
    print(f"trace id:    {result.get('trace_id')}")

    phases = result.get("phases", [])
    if phases:
        print("\nphases:")
        for phase in phases:
            detail = f" — {phase['detail']}" if phase.get("detail") else ""
            print(f"  {phase['status']:<9} {phase['name']}{detail}")

    failure = result.get("failure")
    if failure:
        print("\nfailure:")
        print(f"  type:  {failure.get('type')}")
        print(f"  phase: {failure.get('phase')}")
        print(f"  error: {failure.get('message')}")

    evidence = result.get("evidence", [])
    if evidence:
        print("\nevidence:")
        for item in evidence:
            trust = "" if item.get("trusted", True) else " (distrusted)"
            print(f"  {item['id']}: {item['source']} [{item['origin']}]{trust}")

    verification = result.get("verification", {})
    if verification.get("checks"):
        print("\nverification:")
        for check in verification["checks"]:
            via = f" via {check['judged_by']}" if check.get("judged_by") else ""
            print(f"  {check['id']} [{check['status'].upper()}]{via} {check['rule']}")
            if check.get("note"):
                print(f"      {check['note']}")

    decisions = result.get("uncertainty", {}).get("decisions", [])
    if decisions:
        print("\nuncertainty decisions:")
        for decision in decisions:
            if not decision.get("evaluable"):
                outcome = "not evaluable (recorded)"
            elif decision.get("triggered"):
                outcome = f"TRIGGERED -> {decision['action']}"
            else:
                outcome = "not triggered"
            print(f"  if {decision['condition']}: {outcome}")

    actions = result.get("action_decisions", {})
    if actions:
        print("\naction policy:")
        print(f"  invoked:  {actions.get('invoked') or '(none)'}")
        blocked = [b.get("action") for b in actions.get("blocked", [])]
        print(f"  blocked:  {blocked or '(none)'}")
        print(f"  approved: {actions.get('approved') or '(none)'}")

    escalations = result.get("escalations", [])
    if escalations:
        print("\nescalations:")
        for esc in escalations:
            print(f"  - {esc.get('reason')}: {esc.get('question', esc.get('action', ''))}")

    outputs = result.get("outputs", {})
    if outputs:
        print("\noutputs:")
        for name, value in outputs.items():
            print(f"  {name}: {json.dumps(value)}")

    chain = result.get("trace_chain")
    if chain:
        sigs = chain.get("signatures", [])
        if sigs:
            algos = ", ".join(
                f"{s.get('algo')}" + (f":{s['key_id']}" if s.get("key_id") else "")
                for s in sigs
            )
            signed = f"signed ({algos})"
        else:
            signed = "unsigned"
        print(
            f"\ntrace chain: {chain.get('length')} event(s), root "
            f"{str(chain.get('root'))[:16]}..., {signed}"
        )
    return 0


def _is_trace_stream(text: str) -> bool:
    """Distinguish a JSONL trace stream (issue #82) from a witness envelope.

    An envelope (or any run result) is a single JSON value; a stream is one JSON
    object per line. If the whole text is not a single JSON value, or the single
    value looks like a lone trace event (has ``seq``/``hash``, not an
    ``artifact`` marker), treat it as a stream."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return bool(text.strip())  # multi-line JSONL → not a single JSON value
    return (
        isinstance(value, dict)
        and "seq" in value
        and "hash" in value
        and "artifact" not in value
    )


def _audit_stream(text: str, program_digests: set[str], require_signed: bool) -> int:
    """Chain-verify a streamed JSONL trace and report complete vs prefix.

    A stream has no seal and no result, so this is a weaker check than auditing
    a witness: it covers chain integrity and which program ran, nothing else."""
    if require_signed:
        print(
            "error: a trace stream carries no signature, so it cannot satisfy "
            "--require-signed; audit the witness from --trace-out or --trace-dir",
            file=sys.stderr,
        )
        return 1
    try:
        report = verify_trace_stream(text)
    except json.JSONDecodeError as exc:
        print(f"error: trace stream is not valid JSONL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    if not report["chain_ok"]:
        print("STREAM: BROKEN — the trace chain does not verify", file=sys.stderr)
        return 1
    started = [
        event["detail"].get("plan_digest")
        for event in map(json.loads, filter(str.strip, text.splitlines()))
        if event.get("event") == Event.RUN_STARTED
    ]
    if any(digest not in program_digests for digest in started):
        print("STREAM: WRONG PROGRAM — this trace ran a different plan", file=sys.stderr)
        return 1
    if report["complete"]:
        print(
            f"STREAM: COMPLETE — {report['events']} event(s), chain verified "
            "(integrity only; audit the witness file for conformance)"
        )
    else:
        print(
            f"STREAM: VALID PREFIX — {report['events']} event(s) verified, "
            "run incomplete (no terminal event)"
        )
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    try:
        text = Path(args.result).read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"error: result file not found: {args.result}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as exc:
        return _malformed(exc)
    document = _compile_or_fail(_load(args.file))
    try:
        if _is_trace_stream(text):
            digests = {plan_digest(plan) for plan in document["goals"]}
            return _audit_stream(text, digests, args.require_signed)
        return _audit_witness(document, json.loads(text), args.require_signed)
    except _MALFORMED as exc:
        return _malformed(exc)


def _audit_witness(document: dict, envelope: Any, require_signed: bool) -> int:
    # Both --trace-dir and --trace-out write the one canonical witness envelope,
    # so unwrapping is a single check — no shape sniffing.
    if not (isinstance(envelope, dict) and envelope.get("artifact") == WITNESS_ARTIFACT):
        print(
            "error: not an IntentFlow witness envelope; produce one with "
            "'intentflow run ... --trace-out FILE' or '--trace-dir DIR'",
            file=sys.stderr,
        )
        return 2
    result = envelope["result"]
    # Verify any trace seal against the available keys: IFLOW_TRACE_KEY for a
    # keyless HMAC seal, IFLOW_TRACE_KEYS ("id=secret,...") for rotated key-id'd
    # HMAC seals, IFLOW_TRACE_PUBLIC_KEY (PEM) for Ed25519 seals.
    sign_key, keys = _verify_keys()
    verifiers = _verify_public_keys()
    report = audit_document(document, result, sign_key, keys, verifiers, require_signed)
    # The envelope is outside the sealed trace. Its status is what a dashboard
    # is most likely to read, so it may not disagree with the audited result.
    expected = {"status": result.get("status"), "trace_id": _witness_id(result)}
    for key, value in expected.items():
        if envelope.get(key) != value:
            report["conformant"] = False
            report.setdefault("violations", []).append(
                {
                    "code": "R1",
                    "message": f"envelope {key} {envelope.get(key)!r} differs from "
                    f"the result's {value!r}",
                }
            )
    print(json.dumps(report, indent=2))
    if report["conformant"]:
        print("AUDIT: CONFORMANT — the trace stayed inside the program's envelope")
        return 0
    print("AUDIT: NONCONFORMANT — see violations above", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="intentflow",
        description="IntentFlow: a language for governed cognitive processes.",
    )
    parser.add_argument("--version", action="version", version=f"intentflow {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_parse = sub.add_parser("parse", help="parse a .iflow file and print the AST")
    p_parse.add_argument("file")
    p_parse.set_defaults(func=cmd_parse)

    p_validate = sub.add_parser(
        "validate", help="run the static analyzer on a .iflow file"
    )
    p_validate.add_argument("file")
    p_validate.add_argument(
        "--json", action="store_true", help="emit machine-readable JSON diagnostics"
    )
    p_validate.set_defaults(func=cmd_validate)

    p_lint = sub.add_parser(
        "lint", help="advisory diagnostics only (warnings and info)"
    )
    p_lint.add_argument("file")
    p_lint.add_argument("--strict", action="store_true", help="exit 1 on warnings")
    p_lint.add_argument(
        "--json", action="store_true", help="emit machine-readable JSON diagnostics"
    )
    p_lint.set_defaults(func=cmd_lint)

    p_compile = sub.add_parser("compile", help="compile a .iflow file to an execution plan")
    p_compile.add_argument("file")
    p_compile.add_argument("--out", help="write the plan JSON to this file")
    p_compile.set_defaults(func=cmd_compile)

    p_run = sub.add_parser("run", help="execute a .iflow file")
    p_run.add_argument("file")
    # Flags are organized into argument groups (help rendering only; parsing is
    # unchanged) per the surface budget in docs/cli-conventions.md.
    g_backend = p_run.add_argument_group("backend")
    g_backend.add_argument(
        "--simulate",
        action="store_true",
        help="alias for --backend simulate (deterministic mocked cognition)",
    )
    g_backend.add_argument(
        "--backend",
        default="simulate",
        choices=sorted(BACKENDS) + ["replay"],
        help="cognition backend (default: simulate; 'replay' needs --cassette)",
    )
    g_backend.add_argument(
        "--cassette",
        help="replay recorded model responses from this file (with --backend replay)",
    )
    g_backend.add_argument(
        "--record-cassette",
        help="record a real backend's model responses to this file for later replay",
    )

    g_target = p_run.add_argument_group("target selection")
    g_target.add_argument("--goal", help="run a single named goal")
    g_target.add_argument(
        "--pipeline", help="run a named pipeline instead of standalone goals"
    )
    g_target.add_argument(
        "--workspace",
        help="directory of real evidence files; collection goes through the action gate",
    )

    g_approvals = p_run.add_argument_group("approvals")
    g_approvals.add_argument(
        "--approve",
        action="append",
        metavar="ACTION",
        help="pre-grant human approval for an approval-gated action (repeatable)",
    )
    g_approvals.add_argument(
        "--approve-interactive",
        action="store_true",
        help="block and prompt on the terminal for each approval-gated action",
    )
    g_approvals.add_argument(
        "--approve-webhook",
        metavar="URL",
        help="request approval for gated actions from a synchronous webhook",
    )

    g_judging = p_run.add_argument_group("judging")
    g_judging.add_argument(
        "--judge",
        choices=["simulate", "openai", "anthropic", "replay"],
        help="run an LLM judge on 'judged' verification rules (separate tier); "
        "'replay' answers from --cassette",
    )

    g_trace = p_run.add_argument_group("trace output")
    g_trace.add_argument(
        "--sign-trace",
        action="store_true",
        help="seal the trace chain: HMAC via IFLOW_TRACE_KEY (+IFLOW_TRACE_KEY_ID) "
        "and/or Ed25519 via IFLOW_TRACE_SIGNING_KEY (see docs/trace-signing.md)",
    )
    g_trace.add_argument(
        "--trace-dir",
        help="write a timestamped, self-contained trace artifact per run to this dir",
    )
    g_trace.add_argument(
        "--trace-out", help="write the full witness envelope (with trace) to a JSON file"
    )
    g_trace.add_argument(
        "--trace-stream",
        help="append each trace event to this JSONL file as it is recorded "
        "(crash-safe prefix; chain-check it with 'intentflow audit FILE STREAM')",
    )
    p_run.add_argument(
        "--json", action="store_true", help="print the full result as JSON"
    )
    p_run.add_argument(
        "--verbose", action="store_true", help="narrate every phase while running"
    )
    p_run.set_defaults(func=cmd_run)

    p_format = sub.add_parser("format", help="canonically reformat a .iflow file")
    p_format.add_argument("file")
    p_format.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if the file is not already formatted (print nothing to stdout)",
    )
    p_format.add_argument(
        "--write", action="store_true", help="rewrite the file in place"
    )
    p_format.set_defaults(func=cmd_format)

    p_inspect = sub.add_parser(
        "inspect", help="summarize goals, actions, evidence, and warnings"
    )
    p_inspect.add_argument("file")
    p_inspect.add_argument(
        "--json", action="store_true", help="emit the inspection report as JSON"
    )
    p_inspect.set_defaults(func=cmd_inspect)

    p_explain = sub.add_parser(
        "explain", help="translate a .iflow file into plain English"
    )
    p_explain.add_argument("file")
    p_explain.add_argument(
        "--json", action="store_true", help="emit the explanation as JSON"
    )
    p_explain.set_defaults(func=cmd_explain)

    p_replay = sub.add_parser(
        "replay", help="print a readable execution summary from a saved trace"
    )
    p_replay.add_argument("trace", help="a trace artifact from 'run --trace-dir'")
    p_replay.add_argument(
        "--json", action="store_true", help="emit the normalized artifact as JSON"
    )
    p_replay.set_defaults(func=cmd_replay)

    p_audit = sub.add_parser(
        "audit", help="verify a run result's trace against the compiled plan"
    )
    p_audit.add_argument("file", help="the .iflow source (the contract)")
    p_audit.add_argument("result", help="the result JSON from 'run' (the witness)")
    p_audit.add_argument(
        "--require-signed",
        action="store_true",
        help="reject a witness with no verifying signature (guards against a "
        "stripped or absent seal); needs a verify key set via IFLOW_TRACE_KEY, "
        "IFLOW_TRACE_KEYS, or IFLOW_TRACE_PUBLIC_KEY",
    )
    p_audit.set_defaults(func=cmd_audit)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:
        # stdout was closed early (e.g. piped into `head`); exit quietly.
        try:
            sys.stdout.close()
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
