"""Trace primitives: the project's third contract artifact.

An IntentFlow run emits an **auditable, append-only, hash-chained trace**. That
trace is a *contract artifact* on the same footing as the source program and the
compiled plan, so its shape and vocabulary live in their own module rather than
buried in the runtime that happens to produce them. The auditor
(:mod:`intentflow.auditor`) — the *independent verifier* — depends on this
module, never on the runtime it is meant to check.

What lives here:

* :data:`GENESIS_HASH`, :func:`link_hash`, and :class:`Trace` — the hash-chain
  primitives that make a run tamper-evident;
* :data:`CANONICAL_PHASES` — the phase order every conformant run must follow;
* :class:`Event` and :data:`KNOWN_EVENTS` — the trace event vocabulary, so the
  ~two dozen event-name strings are defined once and shared by the runtime, the
  action gate, and the auditor instead of being retyped (and mistyped) in three
  modules.

This module imports only the standard library, keeping it a leaf of the import
graph: everything depends on it, it depends on nothing in the package.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any, Protocol


class TraceSinkError(RuntimeError):
    """A streamed trace event could not be persisted. Raised fail-closed: a
    governed run that cannot durably record its witness must stop, not continue
    silently with an incomplete on-disk record."""


class TraceSink(Protocol):
    """A minimal writable text sink (a file object satisfies this)."""

    def write(self, data: str) -> Any: ...

    def flush(self) -> Any: ...


class TraceSigner(Protocol):
    """A pluggable signer over the trace chain root.

    Implementations return one seal ``signatures`` entry — a dict with at least
    ``algo`` and ``signature`` (and typically ``key_id``). This keeps the
    optional public-key backend (`intentflow.signing`, which needs `cryptography`)
    out of this stdlib-only module: the runtime injects a signer, `trace.py`
    never imports the crypto library.
    """

    def sign_entry(self, root: str) -> dict[str, Any]: ...


#: Version of the *result/trace (witness) format* — the shape of the run-result
#: envelope a run emits and the auditor consumes. Independent of the plan format
#: version (``compiler.PLAN_FORMAT_VERSION``) and of the package version. Bumped
#: when the witness shape changes in a way an auditor must react to; the
#: auditor's ``SUPPORTED_TRACE_FORMATS`` declares which values it can verify.
#: See ``docs/formats.md``.
#:
#: ``0.2`` binds the witness together: ``run_started`` commits to the plan
#: (``plan_digest``) and the terminal event commits to the reported result
#: (``result_digest``). A ``0.1`` trace carries neither, so nothing in it lets
#: an auditor tell whether outputs, evidence, or status were edited afterwards.
TRACE_FORMAT_VERSION = "0.2"

#: The phase order every conformant run must follow (embedded in each plan as
#: ``execution_phases`` and checked by the auditor as T2). The compiler
#: re-exports this as ``EXECUTION_PHASES`` for plan emission.
CANONICAL_PHASES: tuple[str, ...] = (
    "parse",
    "analyze",
    "compile",
    "prepare_context",
    "collect_evidence",
    "build_messages",
    "call_backend",
    "parse_output",
    "verify_output",
    "apply_uncertainty_policy",
    "enforce_action_policy",
    "finalize",
    "trace",
)


class Event:
    """The trace event vocabulary as named constants.

    Every event name recorded by the runtime or the action gate — and every
    name the auditor matches on — comes from here, so a typo becomes an
    ``AttributeError`` at import time instead of a silently missed audit match.
    Plain ``str`` constants (not ``enum.StrEnum``) because the package supports
    Python 3.10, and because the recorded values must stay bare strings for the
    hash chain and JSON serialization.
    """

    # -- lifecycle / phases --
    PHASE_STARTED = "phase_started"
    RUN_STARTED = "run_started"
    RUN_COMPLETED = "run_completed"
    RUN_FAILED = "run_failed"
    STATUS_RESOLVED = "status_resolved"

    # -- context / evidence --
    POLICY_APPLIED = "policy_applied"
    EVIDENCE_COLLECTED = "evidence_collected"
    EVIDENCE_UNAVAILABLE = "evidence_unavailable"
    SOURCE_DISTRUSTED = "source_distrusted"
    NO_EVIDENCE_REQUIRED = "no_evidence_required"
    MISSING_EVIDENCE = "missing_evidence"
    TOOL_FAILED = "tool_failed"

    # -- prompt / backend / output --
    MESSAGES_BUILT = "messages_built"
    BACKEND_RESPONDED = "backend_responded"
    BACKEND_FAILED = "backend_failed"
    PARSE_FAILED = "parse_failed"
    OUTPUT_PARSED = "output_parsed"
    CITATIONS_DROPPED = "citations_dropped"
    EXTRA_FIELDS_DROPPED = "extra_fields_dropped"

    # -- verification --
    CHECK_EVALUATED = "check_evaluated"
    CHECKLIST_COMPLETED = "checklist_completed"

    # -- uncertainty --
    RULE_EVALUATED = "rule_evaluated"
    RULE_NOT_EVALUABLE = "rule_not_evaluable"
    HUMAN_ESCALATION = "human_escalation"
    ACTION_BLOCKED_BY_POLICY = "action_blocked_by_policy"
    ACTION_RECORDED = "action_recorded"

    # -- action gate (tools.py) --
    ACTION_BLOCKED = "action_blocked"
    APPROVAL_DENIED = "approval_denied"
    APPROVAL_GRANTED = "approval_granted"
    TOOL_INVOKED = "tool_invoked"
    TOOL_COMPLETED = "tool_completed"

    # -- action policy review --
    POLICY_REVIEWED = "policy_reviewed"


#: Every event name the vocabulary defines. ``Trace.record`` checks membership
#: so an unknown event name fails loudly instead of quietly widening the format.
KNOWN_EVENTS: frozenset[str] = frozenset(
    value
    for name, value in vars(Event).items()
    if not name.startswith("_") and isinstance(value, str)
)


#: The first link of every trace hash chain (no prior event).
GENESIS_HASH = "0" * 64

#: Keys that make up an event's *core* — the part that is hash-chained. The
#: ``hash``/``prev_hash`` links and presentation-only tags (e.g. ``stage``)
#: are excluded so the chain is stable across serialization and pipelining.
_CORE_KEYS = ("seq", "phase", "event", "detail")


def _event_core(event: dict[str, Any]) -> dict[str, Any]:
    return {k: event.get(k) for k in _CORE_KEYS}


def assert_json_native(value: Any, _path: str = "detail") -> None:
    """Raise ``TypeError`` unless ``value`` is composed only of JSON-native
    types (``dict`` with ``str`` keys, ``list``, ``str``, ``int``, ``float``,
    ``bool``, ``None``).

    Hashed trace material must be JSON-native so the canonical form is
    well-defined and reproducible: ``json.dumps`` never has to fall back to a
    Python-specific ``str()`` coercion of an arbitrary object, which would make
    the hash silently depend on CPython's ``repr``. Enforcing the domain at
    record time turns "the hash quietly widened to cover a new type" into a
    loud error at the exact call site that introduced it. See
    ``docs/adr/0001-canonical-json-hashing.md``.
    """
    if value is None or isinstance(value, (str, int, float)):
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(
                    f"trace {_path}: JSON object key must be str, got "
                    f"{type(key).__name__} {key!r}"
                )
            assert_json_native(item, f"{_path}.{key}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            assert_json_native(item, f"{_path}[{index}]")
        return
    raise TypeError(
        f"trace {_path}: value is not JSON-native "
        f"({type(value).__name__}: {value!r})"
    )


def link_hash(prev_hash: str, event: dict[str, Any]) -> str:
    """The hash that chains ``event`` to its predecessor.

    ``sha256(prev_hash || canonical(core))`` — so any edit, deletion, or
    reordering is detected when the chain is recomputed (unless a forger also
    recomputes every downstream link; see :class:`Trace`). Canonicalization is
    JSON with sorted keys, so the chain survives a round-trip through disk.

    :meth:`Trace.record` enforces (via :func:`assert_json_native`) that the
    event core is JSON-native, so the ``default=str`` fallback below is
    unreachable for any event the runtime records. It is retained defensively;
    the format-versioned follow-up to ``docs/adr/0001-canonical-json-hashing.md``
    removes it and tightens serialization to a documented cross-language form.
    """
    payload = prev_hash + json.dumps(
        _event_core(event), sort_keys=True, default=str
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _digest(value: Any) -> str:
    """SHA-256 over sorted-key JSON. No ``default=`` fallback: a value JSON
    cannot represent must fail loudly rather than hash a Python ``repr``."""
    return hashlib.sha256(
        json.dumps(value, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _without_source_positions(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_source_positions(v) for k, v in value.items() if k != "line"}
    if isinstance(value, list):
        return [_without_source_positions(v) for v in value]
    return value


def plan_digest(plan: dict[str, Any]) -> str:
    """Identity of a compiled goal plan: what it *means*, not where it lives.

    The source path and line numbers are left out, so the same program audited
    from another directory, or after a comment was added, still matches. Any
    change to a rule, threshold, action, output, or prompt block does not.
    """
    semantic = _without_source_positions(plan)
    semantic["metadata"] = {
        k: v for k, v in semantic.get("metadata", {}).items() if k != "source"
    }
    return _digest(semantic)


#: Result keys the digest cannot cover: the chain that *carries* the digest,
#: and the failure description, which ``run_failed`` records directly.
_UNBOUND_RESULT_KEYS = frozenset(
    {"trace", "trace_chain", "trace_id", "failure", "failure_receipt"}
)


def result_digest(result: dict[str, Any]) -> str:
    """Digest of everything a run result claims, recorded in the terminal event.

    Hash links and signatures cover trace *events* only. Without this digest the
    fields a consumer actually reads (outputs, status, evidence, citations,
    confidence) sit beside the signed chain unprotected.
    """
    bound = {k: v for k, v in result.items() if k not in _UNBOUND_RESULT_KEYS}
    if isinstance(bound.get("summary"), dict):
        bound["summary"] = {
            k: v for k, v in bound["summary"].items() if k != "trace_id"
        }
    return _digest(bound)


def derive_trace_id(plan: dict[str, Any], chain_root: str) -> str:
    """Deterministic run id over the plan identity and the sealed chain root."""
    return hashlib.sha256(
        f"{plan_digest(plan)}{chain_root}".encode("utf-8")
    ).hexdigest()[:16]


class Trace:
    """An auditable, append-only, hash-chained record of a run.

    Each event carries ``prev_hash`` and ``hash`` forming a chain rooted at
    :data:`GENESIS_HASH`. Recomputing the chain detects accidental corruption,
    truncation, and reordering without the program. The links live *inside* the
    trace, though, so a motivated forger can edit an event and recompute every
    downstream hash — the bare chain is integrity, not authenticity. Sealing
    the root out of band closes that gap: with a signing key, ``seal()`` adds an
    HMAC over the root so anyone holding the key can *detect* (not prevent)
    edits, even to runs they did not execute.
    """

    def __init__(
        self,
        sign_key: bytes | None = None,
        key_id: str | None = None,
        signers: "list[TraceSigner] | None" = None,
        sink: "TraceSink | None" = None,
    ) -> None:
        self.events: list[dict[str, Any]] = []
        self._prev = GENESIS_HASH
        self._sign_key = sign_key
        self._key_id = key_id
        self._signers: list[TraceSigner] = list(signers or [])
        self._sink = sink

    def record(self, phase: str, event: str, detail: dict[str, Any] | None = None) -> None:
        snapshot = dict(detail or {})
        entry = {
            "seq": len(self.events) + 1,
            "phase": phase,
            "event": event,
            "detail": snapshot,
        }
        assert_json_native(entry["detail"], f"{event}.detail")
        entry["prev_hash"] = self._prev
        entry["hash"] = link_hash(self._prev, entry)
        self._prev = entry["hash"]
        self.events.append(entry)
        if self._sink is not None:
            try:
                self._sink.write(json.dumps(entry) + "\n")
                self._sink.flush()
            except OSError as exc:
                raise TraceSinkError(
                    f"failed to stream trace event seq {entry['seq']}: {exc}"
                ) from exc

    def to_list(self) -> list[dict[str, Any]]:
        return list(self.events)

    def seal(self) -> dict[str, Any]:
        """A compact, verifiable summary of the chain: algorithm, length, root
        hash, and a list of signatures over the root.

        ``signatures`` holds zero or more entries, each ``{algo, signature}``
        plus an optional ``key_id``. An HMAC entry is added when a ``sign_key``
        was supplied (tagged with ``key_id`` when one was given, so a verifier
        can pick the right key after rotation); injected :class:`TraceSigner`\\s
        (e.g. Ed25519) contribute their own entries. An unsigned run seals with
        an empty ``signatures`` list."""
        signatures: list[dict[str, Any]] = []
        if self._sign_key is not None:
            entry: dict[str, Any] = {
                "algo": "hmac-sha256",
                "signature": hmac.new(
                    self._sign_key, self._prev.encode("utf-8"), hashlib.sha256
                ).hexdigest(),
            }
            if self._key_id is not None:
                entry["key_id"] = self._key_id
            signatures.append(entry)
        for signer in self._signers:
            signatures.append(signer.sign_entry(self._prev))
        return {
            "algo": "sha256-chain",
            "length": len(self.events),
            "root": self._prev,
            "signatures": signatures,
        }
