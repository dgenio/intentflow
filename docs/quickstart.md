# Quickstart — from install to an audited run in 5 minutes

No API key, no network. Everything below uses the deterministic **simulated**
backend, so it runs the same on every machine. It ends with you editing a run's
result by hand and the auditor catching it.

## 1. Install

IntentFlow is not on PyPI. Install it from a clone, with Python 3.10 or later:

```bash
git clone https://github.com/dgenio/intentflow && cd intentflow
python3 -m venv .venv && . .venv/bin/activate
pip install .
```

The core has zero third-party dependencies. Check it:

```bash
intentflow --help
```

## 2. Write a minimal goal

Save this as `triage.iflow` (it exercises evidence, an approval-gated action,
verification, an uncertainty escalation, and a typed output):

```iflow
goal TriageBug {
  objective:
    decide whether an incoming bug report is actionable

  evidence:
    require issue_body
    require comments

  actions:
    allow read_issue
    require_approval close_issue

  verify:
    require cites_evidence
    check confidence >= 0.6

  uncertainty:
    if confidence < 0.6 ask_human
    if missing_evidence ask_human

  output:
    verdict: string
    confidence: number
    rationale: markdown
}
```

## 3. Compile and read the plan

```bash
intentflow compile triage.iflow
```

The plan is the **contract**: the objective, the evidence policy, the action
envelope (allowed / denied / approval-gated), verification rules, and the typed
output schema — all inspectable before anything runs. The envelope applies to
the tools the runtime calls to collect evidence. v0 never executes an action the
model proposes.

## 4. Run it and save the witness

```bash
intentflow run triage.iflow --simulate --trace-out result.json
```

`result.json` is the **witness**: the structured output plus a hash-chained
trace of every phase the run went through.

## 5. Audit the witness (conformant)

```bash
intentflow audit triage.iflow result.json
```

You'll see a `CONFORMANT` verdict: the bundled checks accept the record against
the program.

## 6. Tamper with the witness, then audit again (caught)

Forge the result — claim a citation to evidence that was never collected — and
re-audit:

```bash
python -c "import json; d=json.load(open('result.json')); \
d['result']['citations']=['E99']; json.dump(d, open('result.json','w'))"
intentflow audit triage.iflow result.json
```

Now the audit reports `NONCONFORMANT` with two violations: `R1`, the result is not
the one the trace committed to, and `E1`, it cites evidence that was never
collected.

This caught an edit made after the run. It would not catch someone who rewrites
the whole trace and recomputes its hashes, because this record is unsigned.
[`trace-signing.md`](trace-signing.md) covers signatures, and
[`limitations.md`](limitations.md) covers what remains out of reach with them.

## Where to go next

- [`language-reference.md`](language-reference.md) — every section, statement
  form, and diagnostic.
- [`concepts.md`](concepts.md) — contract, witness, envelope, trust tiers.
- [`embedding.md`](embedding.md) — drive IntentFlow from Python.
- [`backends.md`](backends.md) — swap the simulator for a real model. You will
  also need `--workspace` or registered tools, or the model sees placeholder text
  instead of evidence.
- The [`examples/`](../examples) directory — six governed programs to read and run.
