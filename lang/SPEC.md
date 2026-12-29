# IFL: language specification

Version 0.2, experimental. This describes what the implementation in `ifl/` does today. `ifl/guide.md` is the
one-page version that is given to an agent. Where this text and the implementation differ, that is a bug.

## 1. What a program is

A program is a **graph**, not a set of files. Its canonical form is a JSON document with eight kinds of declaration:
enums, records, tables, effects, functions, operations, invariants and laws.

- Every declaration has a name and an id. Renaming changes the name and every use of it, and keeps the id.
- Every statement has an id (`s1`, `s2`, ...) that is unique in its routine and survives edits around it.
- Expressions are stored as canonical text. They are short, models read them well, and a tree of JSON nodes for
  `a + b` costs many tokens without adding information.
- The text form (`program.ifl`) is a **projection**. Parsing and printing are inverses up to layout; only ids and
  layout are lost. A project can be kept in either form.
- A **revision** is the hash of the canonical form.

There are no modules, imports, generics, lambdas or user-defined operators.

## 2. Values and types

| Type | Values |
|---|---|
| `int` | whole numbers of any size |
| `text` | Unicode text |
| `bool` | `true`, `false` |
| `[T]` | lists |
| `{K: V}` | maps, in order of insertion |
| `T?` | a value of `T`, or `none` |
| a record name | named fields |
| an enum name | one of its variants, each with its own fields; may refer to itself |
| `ref Table` | a reference to a row |

All values are immutable. `m[k] = v` and `xs[i] = v` give a variable or field a new value; nothing else that held
the old value changes. Equality compares by value; two references are equal if they are the same row. There are no
floating-point numbers. There is no `null` outside `T?`, and no implicit conversion.

## 3. Declarations

```
enum Status { open, closed }
record Money { amount: int, currency: text }
table Order { total: Money, status: Status = open, flow status: open -> closed }
effect send(order: ref Order, to: text) -> ok | declined
fn vat(amount: int) -> int ensures result >= 0 { return amount * 21 / 100 }
operation close(order: ref Order) can send { ... }
invariant closed_once: all o in Order: count(c in send where c.order == o) <= 1
law vat_grows(a: int, b: int) where 0 <= a and a <= b: vat(a) <= vat(b)
```

- A **table** holds the program's state. This is the only state there is. Rows are inserted and changed, and never
  deleted. A row's id is `Table-n`. A `flow` lists the changes that an enum field may make.
- An **effect** acts on the outside world. It has parameters and outcomes. `ok` must be among them. `unknown` always
  is, and must not be written.
- A **function** computes. It may read tables and the list of applied calls of an effect. It cannot change rows or
  perform effects.
- An **operation** is a unit of work requested from outside. It may do everything. Its header must name exactly the
  effects it can perform, directly or through calls. An `internal` operation can only be called by others.
- An **invariant** is a condition that must hold in every observable state (section 5).
- A **law** is a condition on functions, for all arguments that satisfy its `where` (section 7).
- `ensures` states a condition on the result of one routine, checked each time it returns.

## 4. Static rules

A program that breaks one of these is refused as a whole, and every problem is reported with its place.

- Every name must be declared, every expression well typed, every argument named or in order.
- A name cannot be declared again while it is visible. `let` cannot be assigned to.
- A `match` must handle every variant or end with `else`, and a `perform` every outcome, `unknown` included.
- A routine with a result must return on every path. Statements that cannot be reached are an error.
- Reading an optional value needs `??`, `match` or `let ... else`. `find`, `min`, `max` over a list, `xs[i]`,
  `text[i]` and `m[key]` give optional values. A test such as `x != none` does not narrow the type.
- The effects in an operation's header must be exactly the ones it can perform.

The checker also derives **facts** for every declaration, through calls: the fields it reads and writes, the effects
it performs, the error codes it can fail with, and what it calls. These are sound for the whole language, because
there is no way around them: no global variables, no reflection, no foreign functions.

## 5. Execution

Evaluation is strict and goes from left to right. `and`, `or`, `implies`, `??` and `if` evaluate only what they need.
`/` rounds down. Dividing by zero, or assigning outside a list, stops the program with an error.

**Transactions.** An operation's changes between two effects form one transaction. `fail code` undoes the changes since
the last effect and returns the code to the caller. What happened before that effect stays, because the outside
world has already seen it. A reference parameter to a row that does not exist fails with `not_found`.

**Effects.** `perform` sends the action out and takes a declared outcome or `unknown`. After `unknown`, the action may or
may not have happened. A call that took place is added to the effect's own list, which programs can query:
`any(c in send where c.order == o)`. This stands for asking the other party, and assumes that it can answer.

**Crashes and concurrency.** A process can die at an effect; its earlier transactions stay. While an operation waits
for an effect, other operations can run. Between effects, an operation runs alone.

**Observable states.** Invariants must hold just before an effect, just after it has taken place, and when an operation
ends.

**Limits.** Every call has a step budget; exceeding it is an error and not an endless loop.

## 6. Unfinished programs

`?name` stands for an expression, or a statement, that has not been decided. A program with holes is well formed. The
checker derives for each hole the type it needs and the names in scope. Every hole has its own name. Only the body of a
routine can have holes: a rule, a default or a header cannot.

Evaluation goes as far as it can. When it needs the value of a hole, the run ends as **undecided**. Nothing after that
point is run, and no effect is sent; effects before it have taken place. The report has the name of the hole, the values
in scope, and what remains to be computed. This is neither a failure nor a pass, and no default is made up.

`try name E1 E2 ...` puts each expression in place of the hole, checks it against the laws, tests and rules, and shows an
input on which the remaining candidates differ. `fill` decides the hole.

## 7. Checking

`check` does four things in order, and says which of them it did:

1. the static rules;
2. the scenarios in `tests.json`;
3. laws, and `ensures` of functions that need no state, on up to 200 generated inputs, smallest first;
4. **bounded exploration**: from the seed in `explore.json`, every sequence of calls with the sample values, up to a
   depth (4), with at most one lost answer or crash and one operation running at the same time, and at most two new rows
   per table. A violation is reported with the shortest sequence found.

A **stuck row** is a violation too: some calls do take rows on from this value of a flow, but from the state reached no two
calls, with every effect answered, take this row on. The usual cause is a mark such as `asking = true` that a crash leaves
set for ever. If no call ever changes a value that the flow allows to change, `check` only says so: the operation may not be
written yet.

A law has one of four verdicts: *holds* on the inputs tried, *broken* with a small counterexample, *open* because it
reaches a hole, or *untested* because no generated input satisfies its `where`. Untested is reported and is not a pass.

This is testing, not proof. "No violation in 1,001 states" says nothing about longer sequences, other values or two
faults at once. It does not say that the invariants are the right ones, or that the real outside party behaves like
the declared effect. An operation that runs *before* an effect lands is not modelled.

**What nothing decides.** `edit --ask` looks for choices in a change that no rule makes. It makes small variants of
each changed routine: rows read from last to first, results given out in the opposite order, a division rounded up, a number
one higher, a comparison that includes its boundary or not. A variant that every law and invariant accepts, and that behaves
differently in some small case, is shown with that case, at most three for each change. Tests do not count here, because whoever makes
a choice alone usually writes the test for it. A question is not an error: the tool cannot know whether the task settles it. No
question does not mean that nothing is open. It is off unless asked for, because one sentence in the job description did as well in
[our experiment](experiments/unsettled/RESULTS.md).

## 8. Changing a program

An edit names a declaration, or a statement by id. The operations are: add, replace, delete, insert before, after or
into a branch, set part of an expression, add a field, variant or flow, and rename.

- A batch is applied **as a whole or not at all**. `--at REV` refuses it if the program has changed since that revision.
- `set` edits one statement. Use `replace` to put several statements in its place. `fill` changes the named hole
  and leaves the same text in strings and comments alone.
- **Invalid**: the result breaks a static rule or cannot be printed and parsed back as the same program.
  Nothing changes, and every problem is reported.
- **Broken**: it is well formed, but a test, invariant, flow or `ensures` fails. It is kept as a draft next to the
  committed program. The draft can be edited further or discarded.
- **Committed**: everything that was checked passed. The report says what was checked. The revision, its parent and the
  edits are recorded, and any revision can be shown, compared or restored.
- Changing or removing an existing invariant, `ensures` or flow is refused unless `--change-contracts` is given. This
  makes the change visible. It does not decide whether it is allowed.
- The **semantic diff** compares by id: a rename is one line, and a moved statement is a move.
- Only what a change can affect is explored again. This is derived from the facts: the invariants that can see what
  the change writes, and the operations that can lead to them. Randomised tests compare it with checking everything.

**A change can say what it is for.** `intent TEXT` is recorded with it. `keep NAME(x: T) where c: f(x) == old.f(x)` is a
promise about this change only, tested like a law; `old.f` is `f` as last committed. Without a promise, the report still
shows an input on which a changed function gives another result, if it finds one.

**Two changes from the same revision.** `edit --since REV` refuses a change if what it alters or depends on has changed
since REV, and names it. Otherwise the change is applied to the present program and checked there.

**What is kept beside the program.** `requirements.ifl` holds rules that the edit tool never changes; they are checked
with the program. `rejected.jsonl` holds every refused change with its counterexample. `notes.json` holds questions,
assumptions and decisions about a declaration; a note is shown as stale after that declaration changed. `status` puts
together what is committed, in draft, open, refused and noted. `release` refuses while a reachable hole, an untested or
broken rule, or a draft is left.

## 9. Programs that change programs

An **idiom** is an operation in `library.ifl`. Its tables are the program it is applied to: `Decl`, `Part`, `Flow`,
`Step` and `Touch` have a row for each declaration, field or parameter, allowed change, statement, and access to a field
or effect. An idiom queries them, may refuse with `require`, and changes the program only through `emit`, which takes the
edits of section 8, with `$name` or `$(expression)` replaced by values.

- `apply NAME(arg: value)` runs it as part of a batch. What it emits is checked like an edit written by hand.
- Its **version** is the hash of its text and of everything in the library that it uses. A committed change records the
  version. `apply NAME@VERSION` runs exactly that one, also after the library changed.
- A program never depends on the library. Removing an idiom leaves every program as it is.
- An idiom cannot extend the grammar, the checker or the runtime. It shortens and guards changes; it adds no meaning.

## 10. Implementation

The checker translates a program to Python, and a separate interpreter runs the graph directly. The tests run both on
the same programs and compare results. The command line and an MCP server offer the same tools.
