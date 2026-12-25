# IntentFlow artifact formats and versioning

IntentFlow emits two machine-readable contract artifacts. Third parties consume
them with their own tools, so their shapes and versions are part of the public
contract.

| Artifact | Produced by | Version field | Version constant | Schema |
|----------|-------------|---------------|------------------|--------|
| **Execution plan** | `intentflow compile` (`compiler.compile_program`) | `format_version` | `compiler.PLAN_FORMAT_VERSION` | [`schemas/plan.schema.json`](../schemas/plan.schema.json) |
| **Run result / trace (witness)** | `intentflow run` (`runtime.GoalRuntime.run`) | `format_version` | `trace.TRACE_FORMAT_VERSION` | [`schemas/result.schema.json`](../schemas/result.schema.json) |

Both fields share the name `format_version` but are **versioned independently**:
the plan format and the witness format evolve on separate schedules (a new trace
event type bumps the trace format, not the plan format). Neither tracks the
package version (`intentflow.__version__`), which is also stamped into artifacts
(`intentflow_version`) purely for provenance.

## Versioning policy (pre-1.0)

While IntentFlow is pre-1.0, the compatibility policy is **exact match**:

- The auditor declares the versions it can verify in
  `auditor.SUPPORTED_PLAN_FORMATS` and `auditor.SUPPORTED_TRACE_FORMATS`.
- Auditing a plan or result whose `format_version` is not in the corresponding
  supported set yields a non-conformant verdict with a `P2` violation naming the
  mismatch (rather than silently auditing a shape the auditor may not
  understand — a conformance verdict on an unknown format would be unreliable).

Exact match is deliberate pre-1.0: a minor format bump may change semantics an
auditor must react to, so optimistic "semver-compatible" acceptance is unsafe
until the formats stabilize. Post-1.0 this policy can widen to a documented
semver-compatible window; that change will itself be a versioned, documented
decision.

### When you bump a format version

1. Change the shape in `compiler.py` (plan) or `runtime.py` (result/trace).
2. Bump `PLAN_FORMAT_VERSION` or `TRACE_FORMAT_VERSION`.
3. Update the corresponding schema under `schemas/` and its tests.
4. Add the new version to the auditor's supported set. If old artifacts must
   still audit, keep the prior version in the set and branch on it — do not drop
   a supported version without a migration note here.

### Re-running or migrating old artifacts

An artifact produced by an out-of-range version is reported, not guessed at.
Re-compile the source (`intentflow compile`) or re-run it (`intentflow run`)
with a matching IntentFlow release to produce a current, auditable artifact.
There is no in-place migration of old witnesses; the source program plus a
current runtime reproduces an equivalent one.

## Trace format history

Current versions: plan `0.2`, trace `0.2`.

### Trace 0.2

A 0.1 witness hashed and signed only the trace *events*. The outputs, status,
evidence, and citations sat beside the signed chain, so they could be edited and
the witness still audited as conformant. A witness could also be audited against
a different program. 0.2 closes both:

- `run_started` records `plan_digest`, the SHA-256 of the compiled goal plan.
  Line numbers and the source path are left out, so moving the file or adding a
  comment does not change it.
- For a pipeline stage, `run_started` also records `pipeline`: the pipeline's
  `name`, the `stage` number counted from 1, and `previous_root`, the chain root
  of the stage before (null for the first). Every stage is sealed on its own; this
  is what ties the stages to one run. A stage taken out of the record can still be
  audited alone, as the goal run it is.
- `run_completed` and `run_failed` record `result_digest`, the SHA-256 of the
  result without `trace`, `trace_chain`, `trace_id`, `summary.trace_id`,
  `failure`, and `failure_receipt`.
- `trace_id` is derived from `plan_digest` and the chain root. A pipeline has one
  per stage; its witness file carries a hash of the whole result instead.
- Trace events, the seal, its signature entries, `failure`, and the pipeline level
  of a result may hold only the fields listed in the schema. Nothing would commit
  to any other field, so the auditor rejects it (`T3`, `R1`, `P4`).

Both digests hash JSON with sorted keys, as in
[ADR 0001](adr/0001-canonical-json-hashing.md).

The auditor gained these codes:

| Code | Meaning |
|------|---------|
| `R1` | the result, or the witness file's `status` or `trace_id`, is not what the trace committed to |
| `E2` | required evidence was neither collected nor recorded as missing |
| `P3` | the trace ran under a different plan |
| `P4` | a pipeline result does not match the declared pipeline, or its stages are not from one run |

**Migration.** 0.1 witnesses are reported as `P2` and cannot be upgraded, because
the digests were never recorded. Re-run the program. If you must check an old
witness, use the IntentFlow version that produced it, and keep in mind that its
verdict does not cover the reported result.

**Not covered in 0.2.** The witness file's `timestamp`, `source`, `source_hash`,
`plan_hash`, `backend`, and `intentflow_version`; the `failure_receipt`; the
`terminal_event_recorded`, `trace_recording_error`, and `seal_error` notes in
`failure`; the `key_id` and `public_key` labels of a signature; when a run
happened, so an old record can be presented as a new one; and whether a recorded
check result is right. See [`limitations.md`](limitations.md).

## Consuming the schemas

The schemas are JSON Schema **draft 2020-12** and live under
[`schemas/`](../schemas/). They are the authoritative description of each
artifact's shape — an independent auditor, trace viewer, or storage layer in any
language can validate against them.

The plan schema is strict at the top level (`additionalProperties: false`, so
shape drift is caught). The result schema allows extra fields in a goal result,
where the digest covers them, but not in the parts listed under
[Trace 0.2](#trace-02). Both are typed on
the verifiable trace/witness
structures (hash-chain links are 64-hex, sequence numbers are positive
integers, statuses are an enum). Rich nested *plan policy* objects are typed as
objects but not exhaustively constrained, so the schema documents the contract
without freezing every internal field prematurely — a deliberate pre-1.0 choice.

`tests/test_schemas.py` validates every bundled example's plan, goal result, and
pipeline result against these schemas, so they cannot drift from what the code
emits without a test failing. `jsonschema` is a dev-only dependency; the runtime
core stays dependency-free.
