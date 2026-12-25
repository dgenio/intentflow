# Goals on one page

You write what must be true. A search finds the statements that make it true, or says why there are none. `program.goals` is the whole program. Never write steps, never edit `found.json`.

```
enum Status { created, paying, paid, failed }

table Payment {
  order: text
  amount: int
  status: Status = created                     # default
  flow status: created -> paying | paid | failed, paying -> paid | failed     # no other change is allowed
}

effect charge(payment: ref Payment, amount: int) -> ok | declined     # acts on the outside world

fn total() -> int = sum(p.amount for p in Payment where p.status == paid)     # one expression

operation pay(payment: ref Payment) {
  refuse bad_status when payment.status != created     # fail with this code; in this order
  perform charge(payment: payment, amount: payment.amount)     # `perform ... when COND` if not always
  after ok: payment.status == paid
  after declined: payment.status == failed
}

operation settle() {
  after: not any(p in Payment where p.status == paying)
}

invariant charged_once: all p in Payment: count(c in charge where c.payment == p) <= 1
```

Found for `pay`: status becomes `paying`, then the charge, then `paid`. Nobody wrote `paying`: a run in which two calls overlap ruled out everything simpler. So **invariants do the work**. For every effect, state how often it may happen and which rows may exist without it.

## Operations

- `refuse CODE when COND` is tested at the start. `refuse CODE after declined` fails after that outcome; rows created before the effect stay.
- `after: FACT` holds when the operation has returned. `after OUTCOME: FACT` holds if the effect ended that way; with several effects write `after charge ok: ...`. Every effect can also end as `unknown`: the answer was lost.
- `result` is what is returned. For `-> ref T`, describe the row: `after: result.order == order and result.amount == amount`. The search creates one, or returns one that already fits if the invariants or tests ask for that.
- `before(e)` is the value of `e` at the start: `after: item.stock == before(item.stock) - qty`. Everything else is read when the operation is over: a new refund must have the amount `before(refundable(payment))`, because afterwards nothing is refundable.
- Several rows: `after: all r in Refund where r.payment == p: r.status == rejected`, or `not any(...)`.
- A row that must exist: `after ok: any(e in Entry where e.payment == payment and e.amount == payment.amount)`.
- **An operation changes only what its `after` lines are about.** To allow more, add `change payment.note`. A row that is found, not created, stays as it is, unless you write `change result.amount`.
- Effects follow each other in the order written, as long as they end `ok`. Operations cannot call operations or delete rows.

## Expressions

Types: `int`, `text`, `bool`, enums, `ref Table`, `[T]`, `T?`. Operators: `+ - * / %` (`/` rounds down), `== != < <= > >=`, `and or not implies`, `in`, `not in`, `if c then a else b`. `sum(e for x in xs where c)`, `count(x in xs where c)`, `any(x in xs where c)`, `all x in xs where c: e`, `[e for x in xs where c by key desc]`. `find(x in xs where c)`, `min(e for ...)`, `max(...)` and `xs[i]` give a `T?`; use `?? default`. Built in: `len abs min max str trim lower upper contains(text, part) starts_with split join slice distinct`. A table is the list of its rows. An effect is the list of its calls that really took place, whatever the answer was: `any(c in charge where c.payment == p)`.

## Commands

`python -m arena.rivals.goals.tool -C DIR COMMAND`, from `lang/`:

- `show [NAME...]` the specification; `found [OPERATION...]` the statements found.
- `put` adds or replaces whole declarations from stdin (with the comment above them), all or nothing: it searches first and writes only if everything holds. Put a new enum value and the operation that needs it in one `put`. `put --remove NAME` replaces and removes together; `remove NAME...`.
- `check` searches if needed, runs `tests.json`, then tries every short sequence of calls, with lost answers, crashes and overlapping operations, on the values in `explore.json`. That is testing within bounds, not a proof.
- `why OPERATION` shows the runs that rule out simpler statements. `try` runs scenario steps (a JSON list on stdin) and prints the final rows.

Edit `tests.json` and `explore.json` directly; give new parameters sample values there.

## Reading the answers

**NOT IMPLEMENTED ... all of these together** lists the clauses that conflict, and a run in which everything but one of them holds. Decide which one is wrong: an outcome, a missing `refuse`, a missing `change`, a `flow` line, or an old test that no longer applies. Do not weaken an invariant to get past it.

**no run within the bounds gets to these points**: nothing decides what happens there. Add a test or a `seed` that leads there.

**the search stopped after N s** is not a result. Say more with `==`, or use `--seconds`.

**open** lists choices that nothing decides; **GUESS** means that the specification never mentions a value. Read `found` and this list after every change: a specification that says too little gets a surprising program that satisfies it. If a choice matters, add an `after` line, an invariant or a test. Mention what stays open in your answer.
