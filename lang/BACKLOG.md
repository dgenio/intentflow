# What is open, and where to join in

Every item is an issue with a reason, a place to start and a condition for being done. All of them:
[`track: language`](https://github.com/dgenio/intentflow/issues?q=is%3Aissue+is%3Aopen+label%3A%22track%3A+language%22). Setting up takes a minute, because the language needs only Python
([how to contribute](../CONTRIBUTING.md#the-language-track)). The issues are the source of truth; this page explains how they hang together.

## If you have an hour

- [#197](https://github.com/dgenio/intentflow/issues/197): bring a task that we did not think of. No knowledge of the language needed, and it helps more than anything else that is small.
- [#188](https://github.com/dgenio/intentflow/issues/188), [#185](https://github.com/dgenio/intentflow/issues/185), [#190](https://github.com/dgenio/intentflow/issues/190): defects with a script that shows them.
- [#206](https://github.com/dgenio/intentflow/issues/206): say where a call failed.

## If you want to show that we are wrong

- [#196](https://github.com/dgenio/intentflow/issues/196): repeat the main experiment with another model family. All 272 runs used one.
- [#198](https://github.com/dgenio/intentflow/issues/198): a stronger opponent, ordinary Python with Hypothesis.
- [#199](https://github.com/dgenio/intentflow/issues/199): agents that try to get around the rules.

## Where this should go

[#193](https://github.com/dgenio/intentflow/issues/193): **offer the explorer as a Python library of its own.** Five experiments found no notation that beats Python with equal tools. What did find mistakes works in every notation: effects that can get lost, declared flows, and a
search through every short sequence of calls. If only one thing of this directory survives, it should be that.

## Defects

Found by an [independent review](docs/review/REPORT.md). [#183](https://github.com/dgenio/intentflow/issues/183), [#184](https://github.com/dgenio/intentflow/issues/184), [#185](https://github.com/dgenio/intentflow/issues/185) and [#187](https://github.com/dgenio/intentflow/issues/187) come first: they touch the promise that a committed program holds its own rules.

| | What | Size | Priority |
|---|---|---|---|
| [#183](https://github.com/dgenio/intentflow/issues/183) | `edit` commits programs that `check` then rejects | medium | high |
| [#184](https://github.com/dgenio/intentflow/issues/184) | `rename` can change what a program computes | small | high |
| [#185](https://github.com/dgenio/intentflow/issues/185) | A program passes although its own test breaks its own invariant | small | high |
| [#187](https://github.com/dgenio/intentflow/issues/187) | Untested promises are committed, and rules can be emptied without the flag | medium | high |
| [#188](https://github.com/dgenio/intentflow/issues/188) | A law that divides by zero ends the MCP server | small | high |
| [#186](https://github.com/dgenio/intentflow/issues/186) | Two states that differ only in the order of a map count as one | small | medium |
| [#189](https://github.com/dgenio/intentflow/issues/189) | Stuck rows: false alarm when moving on takes more than two calls | medium | medium |
| [#190](https://github.com/dgenio/intentflow/issues/190) | Programs that are committed but print as text that does not parse | small | medium |
| [#191](https://github.com/dgenio/intentflow/issues/191) | The hidden judge accepts three wrong programs | small | medium |
| [#192](https://github.com/dgenio/intentflow/issues/192) | SPEC.md promises more than the implementation does | small | low |

## Experiments

[#194](https://github.com/dgenio/intentflow/issues/194) is ready to run, and [#195](https://github.com/dgenio/intentflow/issues/195) needs only its calibration finished. Write the protocol and commit it before the first run, publish every run, and report what came out.

| | What | Size | Priority |
|---|---|---|---|
| [#194](https://github.com/dgenio/intentflow/issues/194) | Experiment ready to run: do agents write checks that work on other programs? | large | high |
| [#196](https://github.com/dgenio/intentflow/issues/196) | Repeat the maintenance experiment with another model family or your own agent | medium | high |
| [#198](https://github.com/dgenio/intentflow/issues/198) | A stronger opponent: ordinary Python with Hypothesis | medium | high |
| [#195](https://github.com/dgenio/intentflow/issues/195) | Experiment ready to calibrate: which notation can a small model learn from nothing? | medium | medium |
| [#197](https://github.com/dgenio/intentflow/issues/197) | Bring a task that we did not think of | small | medium |
| [#199](https://github.com/dgenio/intentflow/issues/199) | What happens when an agent tries to get around the rules? | medium | medium |
| [#201](https://github.com/dgenio/intentflow/issues/201) | Can language models repair programs below the source level? | medium | medium |
| [#200](https://github.com/dgenio/intentflow/issues/200) | Second generation of idioms: selection, swapped names, no visible expansion | large | low |
| [#202](https://github.com/dgenio/intentflow/issues/202) | Machines: loops in the search, a graph interpreter in wasm, energy | large | low |

## The language

Worth doing only if the language stays. [#193](https://github.com/dgenio/intentflow/issues/193) comes first.

| | What | Size | Priority |
|---|---|---|---|
| [#203](https://github.com/dgenio/intentflow/issues/203) | Failures that can be caught and carry data | medium | medium |
| [#206](https://github.com/dgenio/intentflow/issues/206) | Say where a call failed | small | medium |
| [#207](https://github.com/dgenio/intentflow/issues/207) | Warn when a change deletes something that others may call | small | medium |
| [#204](https://github.com/dgenio/intentflow/issues/204) | Record update, constants, and calls as statements | small | low |
| [#205](https://github.com/dgenio/intentflow/issues/205) | Do not reserve common words everywhere | small | low |
| [#208](https://github.com/dgenio/intentflow/issues/208) | `goals`: keep the old steps unless a goal forbids them | large | low |

## Decisions for the maintainer

- Does the notation stay after [#196](https://github.com/dgenio/intentflow/issues/196) and [#198](https://github.com/dgenio/intentflow/issues/198), or only the explorer? [ADR 0003](../docs/adr/0003-ai-native-language-track.md) keeps the tracks apart so that either answer is cheap.
- Is a package on PyPI wanted, and under which name? Nothing is published today.
