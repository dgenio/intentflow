# The founding vision, and how the project left it

This reconstructs what IntentFlow set out to be, from dated evidence: commits, README
versions, issues, pull requests, ADRs, and the maintainer's private session logs from the
days the project started. The logs are paraphrased here, because they are not public.

## Short version

- The project began as a **new programming language for LLM-native systems**. It was
  broader than the governance and action-assurance project it became.
- The written founding brief made the language model the *thing being programmed*: a
  person writes a program that governs how a model reasons. It did not describe a
  language in which AI systems write and maintain ordinary software. Only the
  repository's first name hints at that reading.
- So the current direction, a language for AI programmers, is **a new and adjacent
  hypothesis, not the recovery of a documented one**.
- The language idea was never tested and never refuted. It was dropped by
  prioritisation. No experiment on the value of the language was recorded, for or
  against.

## What the founding documents say

The repository was created on 2026-06-09 at 22:01 UTC as `new-LLM-language-`. Commit
`1d3fc4d` holds a README with only that title. A session started 24 seconds later, and
commit `5f01e5f`, a complete first version called IntentFlow, followed within nine
minutes.

The brief for that session asked for an experimental language for LLM-native systems,
explicitly not a thin framework or "Python for prompts". Its thesis was that classical
languages describe deterministic procedures, while LLM-native languages should describe
governed cognitive processes. Programs were to compile into an executable workflow
through a "cognitive intermediate representation". It listed as future work: real model
backends, tool adapters, a compiler for memory and context, calibrated confidence, static
analysis, graph execution, Python integration, and compiler optimisation for tokens,
latency and risk.

The brief had been drafted in an earlier conversation that is not in the repository or in
the available logs. If a broader vision was written down, it is there.

## How the scope narrowed

| When (UTC) | What changed | Based on |
|---|---|---|
| 2026-06-09 22:01 to 22:09 | From "new LLM language" to "governed cognitive processes", inside the first brief | an idea |
| 2026-06-09 22:16 | A review advised against expressions, variables, loops and richer grammar: "the IR and its guarantees are the product; the syntax is a demo". It proposed one deciding experiment, an enforced gate with a real model. No run is recorded | judgement |
| 2026-06-09 22:35 (`550e8bb`) | "The program is a contract, the trace is a witness": auditing enters, in answer to a request for a more distinctive angle | an idea |
| 2026-06-12 (`f6bfd6a`, PR #52) | The README stops saying "experimental programming language" | wording |
| 2026-07-12, 12:43 to 13:08 | 80 open issues closed in under 25 minutes for the v1 pivot, among them inputs (#53), graphs (#7), predicates (#58), imports (#63), optimisation (#106), LLM-assisted authoring (#97), verification contracts (#145) | prioritisation; no comment cites an experiment or user |
| 2026-08-11 (PRs #172 to #174) | Falsification-first incubation, bounded claims, and "profile existing standards" as the default for v1 | a code audit and desk research |

**Supported by evidence:** bounding the claims (#159, #173), failing closed (#160), and
comparing the action-assurance artifact with existing standards (#174). These findings
still apply.

**Not supported by evidence:** ruling out general computation, auditing as the main
purpose, and closing the language backlog. These may have been right, but nothing in the
record shows it.

## Abandoned ideas, looked at again

| Idea | Now |
|---|---|
| LLM-assisted authoring with diagnostics that drive a repair loop (#97) | The closest ancestor of the new direction, and its centre |
| Runtime inputs, typed predicates over several fields, imports, typed objects (#53, #58, #63, #143) | Ordinary features of a general-purpose core. The first three exist in the new kernel except imports |
| Verification contracts (#145) | Invariants and `ensures`, checked by exploration |
| Compiler optimisation for tokens (#106) | Testable now: measure the tokens agents spend, then change the language |
| Learned calibration, memory compiler (#8, #9) | About models as executors. Not taken up here |

## What carries over

Useful in the new language: coded diagnostics that say what to do, failing closed, keeping
"unknown" apart from "verified", declared capabilities, digests that ignore layout, and a
formatter whose output parses back to the same program.

Not carried over: the line-based grammar, conditions held as strings, and operation bodies
the language cannot see into.
