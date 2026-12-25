# Building a rival architecture

We are testing which program representation lets AI agents build and maintain
software best. One candidate exists (`ifl/`: a typed statement graph with a text
projection, edited through semantic operations). You are building a different one
that starts from a different idea about what a program is, and that should win if
its idea is right. Do not build a variant of `ifl` with new keywords.

## What you share, so that the comparison is fair

- **Execution model:** your programs compile to an `App` (`ifl/world.py`): tables,
  effects, operations as callables `(world, **args)`, read-only functions,
  invariants. Read `world.py` and `values.py` in full; they are the contract. You
  may import from `ifl` (including `ifl.syntax.parse_expr` and `ifl.check` for
  expressions) or write your own.
- **Checking:** `ifl.project.check_app(app, directory)` runs `tests.json` and the
  explorer. Your `check` must use it after your own static checks.
- **Base program:** port `arena/payments/program.ifl` completely, with the same
  names for tables, fields, effects, parameters, operations, functions and error
  codes, because the same tests run against every architecture. Copy its
  `tests.json` and `explore.json` unchanged.

## What to deliver, all inside `arena/rivals/<name>/`

- `lang.py` with `load(directory) -> App`, raising an exception with a clear,
  located message for a program that is not valid. Fail closed: nothing may be
  silently ignored.
- `tool.py`, run as `python -m arena.rivals.<name>.tool -C DIR COMMAND` from `lang/`,
  with the commands an AI agent needs to read, change and check a program. Changes
  are atomic: an invalid change leaves the files alone. After a valid change, run
  `check` and print its report.
- `guide.md`: at most about 900 words, everything an agent that has never seen the
  language needs to work in it. It is part of the token cost, so make every
  sentence earn its place.
- `payments/`: the port, passing the tests and exploration at the given bounds.
- `test_<name>.py`: pytest tests, including at least five planted bugs that must
  be found and at least five invalid changes that must be rejected with a useful
  message. Each file should run in well under a minute.
- `NOTES.md`, one page: the idea in three sentences; what was easy and hard to
  express in it; what it cannot express; where you expect agents to do better and
  worse than with ordinary code; what would falsify the idea. Be candid: a rival
  that turns out to be bad is a useful result, and hiding that is not.

Keep it small: about 600 lines of Python excluding tests. Python 3.10+, standard
library only, no network, no model at run time. Plain names, few comments. Do not
touch anything outside your directory and do not run git commands. Do not mention
any AI model or person by name in files.

Before you finish, use your own tool as an agent would: from your guide alone, add
an operation, change a rule, and break something on purpose. Fix what was painful.
