# For coding agents

Read [CONTRIBUTING.md](CONTRIBUTING.md) first; it holds for you as for everybody. This page is only what you need to find your way.

| Track | Code | Tests | What is open |
|---|---|---|---|
| Action assurance (v0, frozen except for fixes) | `intentflow/`, `evaluation/` | `python -m pytest` from the root | [ROADMAP.md](ROADMAP.md) |
| Language for AI agents (experimental) | `lang/` | `python3 -m pytest -q tests arena machine` from `lang/` | [lang/BACKLOG.md](lang/BACKLOG.md), then [lang/CHECKPOINT.md](lang/CHECKPOINT.md) |

- The two tracks share no code. Do not add imports between them.
- The core of both has no dependencies. Do not add any.
- Issues labelled `good-first-ai-issue` say what to do, where to start and when it is done.
- Do not edit published runs (`lang/experiments/**/runs/`), or a protocol after its first run without saying so in it.
- Never write a claim that the data do not carry. [CLAIMS.md](CLAIMS.md) and `lang/README.md` say what is shown and what is not.
