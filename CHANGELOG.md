# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

The package reports `0.7.0.dev0`. This is a development version, not a release.
`main` had reported `0.6.0` since that tag although much had changed, so a
witness or a bug report could not say which code produced it.

### Breaking
- **Trace format 0.2.** The first trace event records a digest of the compiled
  plan and the terminal event a digest of the reported result. For a pipeline
  stage the first event also records the pipeline, the stage's position, and the
  chain root of the stage before. Witnesses in format 0.1 are rejected with `P2`;
  re-run the program. `trace_id` values change. See the migration note in
  `docs/formats.md`.
- **`ask_human` and `block_action` rules trigger when their condition cannot be
  evaluated**: the model omitted the metric or signal, reported a confidence that
  is not a number in `[0, 1]`, or the program names an unknown signal. These rules
  used to be passed over, so some runs that ended `completed` now end
  `needs_human` or `blocked`.
- **Malformed conditions and checks are errors** (`IFLOW020`). `if amount >
  order_total block_action` compiled to a signal that never fired,
  `if security_risk is unclear block_action` to plain `security_risk`, and
  `check amount <= order_total` to a judged rule that the simulated judge passed.
  A condition is now one signal name or one comparison with a number.
- **Only `<subject> must include [a] rollback [path|plan|procedure|steps]` is
  machine-checked for "rollback".** Any other wording is judged, so without
  `--judge` it ends `failed_verification`. `fix must not include a rollback`
  compiled to a check that the output *does* contain the word. Rules about
  citing are judged too when they contain a listed negation; see
  `docs/language-reference.md`.
- **`require cites_evidence` fails a result that cites only distrusted sources.**
- **Tool handlers must return text, and not only whitespace.** Any other return
  value is a failed tool. A tool with nothing to report should say so in words.
- **An earlier stage's output that is null or empty is missing evidence.** It was
  handed on as the text `None`, so `if missing_evidence` did not fire.
- **`optional Goal.field` must name an output that goal declares** if the goal
  runs earlier in the pipeline.
- **A judge passes a rule only with JSON `true`.** `"passed": "false"` passed it.
- **Fields that no hash covers are rejected** in trace events, the seal, a
  reported failure, and the pipeline level of a result.

### Added
- `evaluation/`: one refund scenario built with IntentFlow v0 and in plain
  Python, with 40 cases whose expected outcomes are written from its
  specification. IntentFlow handles 15 of 24 decision cases correctly; 111 lines
  of plain Python handle all 24.

### Security
- An edited result no longer audits as conformant. Hashes and signatures covered
  the trace events only, so outputs, status, confidence, evidence, and citations
  could be changed next to a valid signature. New code `R1`.
- A witness no longer audits as conformant against a different program (`P3`),
  with missing, reordered, or altered pipeline stages (`P4`), or with required
  evidence neither collected nor recorded as missing (`E2`).
- A pipeline stage from another run can no longer be swapped in (`P4`). Stages are
  sealed one by one, so a stopped payment could be shown as completed with the
  payment stage of an earlier run, under valid signatures.
- `audit --require-signed` rejects trace streams, which carry no signature.
- Still open by design: the auditor takes recorded check results as recorded, so
  whoever can write a chain from scratch, including the key holder of a signed
  one, can write a consistent false record. Stated in `CLAIMS.md`.

### Fixed
- A confidence outside `[0, 1]` was clamped, so a model answering `30` counted as
  certain. Booleans, `NaN`, and infinities were accepted as numbers.
- A reply with unusable `citations`, or a number too large for a float, ends in a
  normal status. It crashed the run, and the partial result could audit as
  nonconformant.
- A backend object that returns Python values which JSON changes or cannot hold
  (integer keys, tuples, sets) still leaves a witness that audits.
- Rules can test numeric output fields with digits or capitals in their names,
  such as `score2` or `riskScore`.
- A later pipeline stage receives the outputs it asks for with `optional
  Goal.field`. It got placeholder text or nothing.
- The model is asked for `security_risk` and `alternatives` when a rule uses
  them. Rules tested these signals, but the prompt never mentioned them.
- `IFLOW008` also covers a threshold on a metric that is neither `confidence` nor
  a declared numeric output, such as a misspelled `confidense`. Found by
  `evaluation/`.
- `audit` reported an honest `--trace-stream` file with several goals or a
  pipeline as broken. Each run's chain is checked separately.
- A malformed witness or trace stream gives an error and exit code 2 instead of a
  traceback, in `audit` and `replay`.
- `audit` checks the `trace_id` of a pipeline's witness file.
- `run` says why evidence is missing, warns when a real backend runs without
  `--workspace`, and mentions analyzer warnings.
- `schemas/result.schema.json` describes failed results and the digests.
- Install instructions and missing-dependency errors no longer point to PyPI,
  where the package does not exist.
- `docs/trace-signing.md` used a flag that does not exist (`--sign-trace-key`). A
  test now parses every documented command.
- Documentation described the skipped-verification gap (#160) as open after it
  was fixed, and claimed `must include <phrase>` was machine-checked for any
  phrase.

### Added
- **Docs, adoption & hygiene sweep**: `LICENSE` (MIT) plus `[project.urls]`
  and an `intentflow/py.typed` typing marker, now shipped in the built
  sdist/wheel (#41); `docs/api-stability.md` defining the semver-covered public
  surface and internal boundaries (#39); `docs/threat-model.md` and
  `SECURITY.md` (#29); `docs/cli-conventions.md` with a CLI surface budget
  (#92); reference/onboarding docs — `docs/language-reference.md` (#14),
  `docs/quickstart.md` (#15), `docs/concepts.md` (#85), `docs/backends.md`
  (#87), `docs/embedding.md` (#86), `docs/adr/0002-minimal-grammar-and-deterministic-simulator.md`
  (#50); a MkDocs (Material) site (`mkdocs.yml`, `.github/workflows/docs.yml`)
  (#16); community infrastructure — `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, a
  PR template, issue-template config, discussion templates (#26, #101);
  supply-chain hygiene — `.github/dependabot.yml` and a `pip-audit` workflow
  (#79); a `Dockerfile` and `.devcontainer/` (#96); adoption assets — a
  regenerable tamper-demo (`examples/tamper_demo.py`, #28), an example gallery
  index (#30), model-routing/escalation examples (#146), and a README demo
  block with a checked-in recording (#100).
- **`lint --json`**: `intentflow lint` gains machine-readable JSON output,
  matching `validate --json` (#92).
- **Evidence content digests**: each collected evidence item records a
  `content_digest` (SHA-256 of the summary shown to the model), witnessed in
  the `evidence_collected` trace event, so an auditor can confirm exactly what
  content a run used (#29).
- **New `docs` and `audit` optional-dependency groups** (`mkdocs`/
  `mkdocs-material`; `pip-audit`/`cyclonedx-bom`). The runtime core stays
  dependency-free.
- **`intentflow/trace.py`**: trace primitives (`Trace`, `link_hash`,
  `GENESIS_HASH`, `CANONICAL_PHASES`) extracted into a dedicated module, plus a
  shared event vocabulary (`Event` constants and the `KNOWN_EVENTS` set). The
  auditor now depends on this module instead of importing chain primitives from
  the runtime it verifies. `Trace`, `link_hash`, `GENESIS_HASH`,
  `CANONICAL_PHASES`, `Event`, and `KNOWN_EVENTS` are exported from the package
  root.

- **Hashed-domain enforcement**: `trace.assert_json_native` rejects any trace
  `detail` that is not composed of JSON-native types, enforced in `Trace.record`
  so the canonical hash form can never silently depend on CPython's `str()`
  coercion. Documented in `docs/adr/0001-canonical-json-hashing.md`.
- **Format-version compatibility**: the auditor now verifies the plan and
  result declare a `format_version` it supports (`auditor.SUPPORTED_PLAN_FORMATS`
  / `SUPPORTED_TRACE_FORMATS`), emitting a `P2` violation on a mismatch instead
  of auditing an unknown shape. Run results carry a `format_version`
  (`trace.TRACE_FORMAT_VERSION`). Policy documented in `docs/formats.md`.
- **Published JSON Schemas** (`schemas/plan.schema.json`,
  `schemas/result.schema.json`, JSON Schema draft 2020-12) for the two contract
  artifacts, linked from the README and `docs/formats.md`. Every bundled
  example's plan, goal result, and pipeline result is validated against them in
  the test suite. `jsonschema` added as a **dev-only** dependency; the runtime
  core stays dependency-free.
- **Trace-seal key ids and rotation**: `Trace(sign_key=, key_id=)` tags an HMAC
  seal with a key id; the auditor verifies key-id'd seals against a key set
  (`IFLOW_TRACE_KEYS="id=secret,…"` at audit time, `IFLOW_TRACE_KEY_ID` at
  sign time), so rotating the signing key keeps old witnesses verifiable.
  Unknown-key-id and invalid-signature are distinct violations; key material is
  never logged. Procedure in `docs/trace-signing.md`.
- **Ed25519 public-key trace signatures**: new `intentflow.signing` module
  (`sign_root`, `verify_root`, `Ed25519Signer`) behind the optional `sign`
  extra (which adds `cryptography`). A run
  signed with a private key (`--sign-trace` + `IFLOW_TRACE_SIGNING_KEY`) is
  verifiable by any third party with only the **public** key
  (`IFLOW_TRACE_PUBLIC_KEY`) — no shared secret. HMAC and Ed25519 seals compose
  (dual-signing). The core import path stays free of `cryptography` (lazy,
  function-scoped import), verified by test.
- **Streamed JSONL trace sink**: `intentflow run --trace-stream PATH` (API:
  `trace_sink=`) appends each event to a JSONL file as it is recorded and
  flushes, so a hard crash leaves a chain-verifiable prefix and long runs need
  not hold the whole trace in memory. Writing fails closed
  (`trace.TraceSinkError`). `auditor.verify_trace_stream` and `intentflow audit`
  (auto-detecting a JSONL stream) chain-verify a stream and distinguish a
  complete run from a valid-but-truncated prefix.
- **Signature-required audit** (`intentflow audit --require-signed`, auditor
  `require_signed=`): rejects a witness that carries no signature verifying
  against the supplied keys — a stripped or absent seal — as a `T3`. Closes the
  downgrade path where a forger recomputes the bare chain and drops the seal's
  `signatures` list; the bare chain is integrity, sealing is authenticity.
  Opt-in, so the default (sealing is optional) is unchanged.
- **Reliability primitives** (`intentflow/reliability.py`): `HTTPTimeout` and a
  bounded, fail-closed `RetryPolicy` with deterministic exponential backoff,
  shared by real cognition backends and the LLM judge. Configurable via
  `INTENTFLOW_HTTP_TIMEOUT`, `INTENTFLOW_HTTP_CONNECT_TIMEOUT`,
  `INTENTFLOW_MAX_ATTEMPTS`, `INTENTFLOW_RETRY_BASE_DELAY`,
  `INTENTFLOW_RETRY_MAX_DELAY`, and `INTENTFLOW_RETRY_BACKOFF`. (#73, #135)
- **Explicit HTTP timeouts** threaded into every Anthropic/OpenAI request; the
  provider SDKs' own retry loops are disabled so IntentFlow owns retry policy. (#135, #73)
- **Judge cassettes**: `ReplayChat`/`RecordingChat` and a `replay` judge, so
  `judged` verification rules can be recorded once and replayed in CI with no
  API key — reusing the existing `--cassette`/`--record-cassette` flags. (#75)
- Fake-client tests exercising the real backends' assemble → call → parse path
  without network access or SDKs. (#44)

### Changed
- **`intentflow run` help** now groups flags (backend / target selection /
  approvals / judging / trace output) via argparse argument groups. Parsing is
  unchanged (#92).
- **Shared grammar** moved to an internal `intentflow._grammar` module; the
  formatter no longer imports the parser's underscore-prefixed regexes. No
  behavior change (#39).
- Trace event names are now defined once as `trace.Event` constants and shared
  by the runtime, the action gate, and the auditor (previously duplicated string
  literals across three modules). Hash output is unchanged.

### Security
- **Untrusted evidence is delimited in prompts.** Collected evidence is wrapped
  in explicit fences and marked as data (not instructions) before being sent to
  the model — the standard prompt-injection mitigation (OWASP LLM01). Documented
  in `docs/threat-model.md` (#29).
- Because evidence-block wording changed, the exact prompt text sent to the
  model differs from prior releases; the delimited content is the same evidence.
- **`trace_id` derivation**: now `sha256(plan_digest + trace_chain_root)` instead
  of re-serializing the whole `{plan, trace}` document. The chain root already
  commits to every trace event, so the id no longer scales with trace length
  (3.8–5.9× faster on the benchmark). Determinism and audit semantics are
  unchanged; the id values themselves differ from prior releases.
- **Breaking (plan shape)**: the plan/document version field is renamed
  `plan_version` → `format_version` (constant `PLAN_VERSION` → `PLAN_FORMAT_VERSION`)
  so both contract artifacts use one uniform, independently-versioned field name.
- **Breaking (witness shape)**: `--trace-out` now writes the same canonical
  witness envelope as `--trace-dir` (`{artifact, …, result}`) instead of a bare
  result, and a multi-goal `--trace-out` run errors with guidance (use
  `--trace-dir` or `--goal`) instead of writing an unauditable JSON list.
  `audit` and `replay` now require the envelope and no longer sniff shapes;
  `build_witness_envelope` is the single source for both flags.
- **Breaking (seal shape)**: the trace seal now carries a `signatures` list
  (`[{algo, signature, key_id?}]`) instead of a single flat `signature` field,
  so HMAC and (new) Ed25519 signatures coexist and HMAC seals can be key-id'd.
- `try_parse_json` now recovers a balanced JSON object embedded in surrounding
  prose, reducing spurious parse failures on real model replies. (#35)
- Code-fence stripping matches a whole ` ```json ` fence with a regex instead of
  character-stripping backticks, so backticks inside the reply survive. (#35)
- The LLM judge fails **closed** on an unparseable reply (records a failing
  verdict instead of raising), and retries transient chat failures. (#35, #73)

### Documented
- `docs/adr/0001-canonical-json-hashing.md`: adopts RFC 8785 (JCS) as the target
  canonical form for the (now enforced) JSON-native hashed domain, and defers
  the byte-format migration to a version-gated follow-up. Hash bytes are
  unchanged in this release.
- `docs/trace-scaling-investigation.md` + `scripts/bench_trace.py`: measured
  trace memory (~1.6 KB/event, linear) and trace-id hashing cost, motivating the
  chain-root `trace_id` derivation and the streaming sink.
### Fixed
- The embedding API (`IntentFlowProgram.run`/`run_pipeline`) now threads its
  `cassette` argument to the judge as it already does for the backend, so a
  `replay` judge reads recorded verdicts and a real judge records them — an
  API-driven run is fully replayable. Previously the cassette was dropped, so
  `judge="replay"` raised "requires a cassette path" and recording judges never
  captured their verdicts. (#75)

## [0.6.0] - 2026-06-14

### Added
- **Typed output system**: structured, type-annotated outputs with runtime validation.
- **Analyzer**: static analysis pipeline for plans, evidence chains, and risk surfaces.
- **Phase runtime**: segmented execution phases with per-phase gating and checkpointing.
- **Replay and explain**: `intentflow replay` and `intentflow explain` to walk through prior traces step-by-step.
- `compiler.py`, `explain.py`, and `analyzer.py` modules to the core package.
- Expanded test coverage for typed outputs, analyzer diagnostics, and phase transitions.

### Changed
- Trace generation now integrates with phase boundaries for clearer audit trails.
- Plan compilation produces richer metadata for post-run verification.

### Fixed
- Various linter and formatter edge cases discovered during new runtime integration.
