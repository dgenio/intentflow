# Independent evaluation: a refund agent

One small, realistic scenario built twice: once with IntentFlow v0, once in
plain Python without it. Both face the same 40 cases, whose expected outcomes
were written from [SPEC.md](SPEC.md), not generated from either version. The
cases, both versions, and the results arrived in one commit, so the history cannot
show which came first.

It is meant to let you disagree with us. IntentFlow loses most of the contested
cases; [RESULTS.md](RESULTS.md) starts with those.

## Run it

You need Python 3.10 or newer and a clone. No API key, no network after the
install, and no dependencies beyond this repository.

```bash
git clone https://github.com/dgenio/intentflow && cd intentflow
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install .
python -m evaluation.run
```

This prints three tables, takes about a second, and exits 0 if they match
RESULTS.md or 1 if they do not. `--details` adds what every case paid and
reported. A `FAIL` in the tables is a finding about that implementation, not a
broken test.

## Read it

| File | What it is |
|---|---|
| [SPEC.md](SPEC.md) | the scenario and its ten rules, in prose |
| [cases.json](cases.json) | every case and its expected outcome |
| [refund.iflow](refund.iflow) | the IntentFlow program |
| [intentflow_adapter.py](intentflow_adapter.py) | connects it to the shop; enforces nothing |
| [baseline.py](baseline.py) | the version without IntentFlow, standard library only |
| [shop.py](shop.py) | order records and payment service, shared by both |
| [run.py](run.py) | runs the cases and prints the tables |

## What it can and cannot establish

It can show, reproducibly:

- which of these ten rules IntentFlow v0 enforces, and which it cannot express;
- which alterations of a signed record its auditor detects;
- which editing mistakes are noticed before a wrong payment.

It cannot show:

- **How often a real model gets things wrong.** Replies are canned. Nothing here
  measures model quality, or whether either version makes a model behave better.
- **That either version is secure.** The cases are the ones we thought of.
- **That Python is generally better, or that these proportions generalize.** One
  scenario, chosen by the maintainers, heavy on rules that relate two values. A
  scenario without such rules would look better for IntentFlow. Counting passes
  across cases of unequal importance is not a score.
- **Anything about usability or cost** beyond the line counts in RESULTS.md.

## Try to break it

- Add a case to `cases.json`: write the expected outcome from SPEC.md first, then
  run. New cases show up as drift; that is intended.
- Express one of the failing rules in `refund.iflow` without adding a check to the
  adapter. If you can, our main negative finding is wrong.
- Find a record alteration that `baseline.verify` accepts and should not.
- Rewrite the baseline with the tools you would really use, such as a policy
  engine, and see what changes.

The record cases are also a candidate first subset for the strong-baseline corpus
in [issue #154](https://github.com/dgenio/intentflow/issues/154), Stage A. They
cover only part of what that issue asks for: there is no expiry, tool-identity,
or stale-state case yet.
