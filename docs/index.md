# IntentFlow

**An experimental language for governed LLM workflows.** Compile goals,
evidence, uncertainty, actions, and verification into an inspectable plan, run
it, and check the record of the run against the program afterwards.

IntentFlow programs are **contracts**; run traces are **witnesses**; the bundled
auditor checks a witness against the contract. It detects edits made after the
run and inconsistent records. It does not re-run the checks, and it cannot detect
a false record written by whoever produced it. See
[limitations](limitations.md).

## Start here

- **[Quickstart](quickstart.md)** — install to an audited run in five minutes,
  ending with hand-tampering a trace and watching the auditor catch it. No key,
  no network.
- **[Concepts](concepts.md)** — contract, witness, envelope, trust tiers,
  confidence transformation, conformance.
- **[Language reference](language-reference.md)** — every section, statement
  form, and diagnostic.
- **[Embedding](embedding.md)** — drive IntentFlow from Python.
- **[Evaluation](https://github.com/dgenio/intentflow/tree/main/evaluation)** —
  one refund scenario against plain Python: IntentFlow got 15 of 24 decisions
  right, 111 lines of plain Python got all 24.
- **[Ecosystem — where IntentFlow fits](ecosystem.md)** — how it relates to
  orchestration frameworks, guardrails, and policy engines.

## Why it exists

Classical languages describe deterministic procedures. IntentFlow describes
*governed cognitive processes*: what evidence is required, which actions are
allowed or gated, how uncertainty escalates, and what the output must satisfy —
as language semantics, not prompt text. The [architecture](architecture.md)
walks the pipeline from source to witness.
