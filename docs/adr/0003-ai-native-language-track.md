# ADR 0003 — A separate track for an AI-native programming language

- **Status:** Proposed (takes effect if this branch is merged)
- **Date:** 2026-12
- **Related:** ADR 0002, #149, #154, `INCUBATION.md`,
  [the founding vision](../history/founding-vision.md)

## Context

Since #149 the project has worked on portable action assurance, and `INCUBATION.md`
limits work in progress to that question. That gate was written to stop v0 from growing
without evidence. It was not written to judge a different hypothesis, and the language
idea it stopped was never tested.

The maintainer has now asked for that idea to be pursued: a language in which AI agents
build and maintain ordinary software.

## Decision

Two tracks, with separate code and separate gates.

| | v0 and action assurance | The language |
|---|---|---|
| Where | `intentflow/`, `evaluation/`, `INCUBATION.md` | `lang/` |
| Question | Can someone check, without trusting the producer, that an action followed its rules? | Do agents maintain software better in this language than in a mainstream one with equal tools and checks? |
| Gate | #154, unchanged | `lang/README.md`: preregistered comparisons against strong baselines |

- `lang/` does not import `intentflow`, and nothing in `intentflow` depends on `lang/`.
- The incubation gate does not block `lang/`, and results in `lang/` do not count as
  evidence for action assurance.
- ADR 0002 stays in force for the v0 grammar. It does not apply to `lang/`.

## What still applies to both

- Fail closed. "Not checked" is reported as such, never as a pass.
- No claim beyond the evidence, and negative results are published.
- No third-party runtime dependencies, and no model call needed to run a program.
- Releases, merges and spending are maintainer decisions.

## Consequences

The language can be dropped without touching v0, and the reverse. The cost is two
directions in one small repository. If the language fails its gate, `lang/` should be
archived with its results rather than kept alive.
