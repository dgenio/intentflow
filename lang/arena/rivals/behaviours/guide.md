# Programming in rules

A program is an unordered set of declarations in `program.rules`. An operation is only a name with parameters; what it does is the sum of the **rules** that listen to it. To change it, add or replace a small rule.

```
enum Status { waiting, sending, sent, rejected }
table Refund {
  payment: ref Payment
  amount: int
  status: Status = waiting            # default; other fields must be given
  flow status: waiting -> sending, sending -> sent | rejected    # allowed changes
}
effect repay(refund: ref Refund, amount: int) -> ok | declined
operation refund(payment: ref Payment, amount: int) -> ref Refund
fact refunded(payment: ref Payment) -> int = sum(r.amount for r in Refund where r.payment == payment)
invariant within: all p in Payment: refunded(p) <= p.amount

rule is_positive on refund if amount <= 0 refuse bad_amount
rule open_refund on refund
  add r = Refund { payment: payment, amount: amount, status: sending }
  return r
rule fits on new Refund as r if refunded(r.payment) > r.payment.amount refuse too_much
rule send_refund on Refund.status = sending as r perform repay(refund: r, amount: r.amount)
rule refund_worked on repay ok set refund.status = sent
rule refund_failed on repay declined set refund.status = rejected
rule answer_lost on repay unknown nothing
```

## A rule

`rule NAME`, then clauses, on one line or several.

**`on`** one or more events, with commas:
- `refund`: the operation is asked. Its parameters are in scope.
- `repay ok`: an effect ended so. It can also end `unknown`: the answer was lost, and it may or may not have happened. Only the effect's parameters are in scope.
- `new Refund as r`: a row was added.
- `Refund.status = sent as r`: a field got this value, by any rule or in a new row. Without `= value`: any change.

**Conditions**, any number: `if COND`; `for x in LIST where COND` (applies for each); `given x = EXPR` (names a value; if it is `none`, the rule does not apply).

**What it does** is one of
- `refuse CODE`: the operation fails and changes nothing (on operations, new rows and values)
- `stop`, or `stop with VALUE`: end early and do nothing else (on operations)
- `nothing`

or any of
- `set ROW.FIELD = VALUE`, `set ROW.FIELD += N`, `-= N`
- `add Table { field: value }`, `add x = Table { ... }`
- `perform EFFECT(param: value)`
- `return VALUE`: evaluated at the end; if the operation has a `-> type`, one rule must always return
- `fail CODE`: report this error at the end, but undo nothing (on outcomes of effects)

## How rules combine

1. `refuse` and `stop` rules on the operation come first; the first that applies ends the request. Rules that look only at parameters go before rules that read tables. Any others need `after RULE` or `before RULE`.
2. All other rules apply together. They read the state as it was, so none sees another's change. Their changes set off rules on rows and values, which do see them. All this is one transaction.
3. Rules that refuse rows or values judge the result, and can undo it.
4. All is saved, and only then are effects performed. If two rules perform effects, they need `after` or `before`. Each outcome starts a new transaction with its rules.

In one transaction a field gets one value. Two rules giving different ones are an error, or, if it depends on data, a `note` and a stopped call. `+=` amounts add up.

`instead of RULE`: when this rule's conditions hold, RULE does not apply. Both need a common event and no `for`. An exception to a refusal: `rule small_is_fine on refund if amount < 10 instead of too_late nothing`.

Prefer `on Refund.status = sent as r` to `on repay ok`: it also covers other ways to get there. If a rule is wrong now, replace it rather than add exceptions.

## Expressions

Types: `int text bool Enum`, `ref Table`, `[T]`, `{K: V}`, `T?` (may be none), and records: `record Pair { a: int, b: int }`, `Pair { a: 1, b: 2 }`. `+ - * / %`, `== != < <= > >=`, `and or not implies in`, `x ?? default`, `if a then b else c`. A table name is the list of its rows, an effect name the list of its applied calls. `any(x in xs where c)`, `count(...)`, `find(...)` alike; `sum(e for x in xs where c)`, `min(...)`, `max(...)` alike; `[e for x in xs where c by key desc]`; `all x in xs: c`; `xs[i]`, `m[key]`. `find min max xs[i] m[key]` may be none. Functions: `len abs range str parse_int split words join trim lower upper replace contains starts_with slice(xs, from, to) reverse distinct keys values put(map, key, value)`.

Facts only read. Instead of loops, use lists or recursion:
```
fact longest(xs: [text], best: text) -> text =
  given x = xs[0] else best        # if none, the fact is `best`
  longest(slice(xs, 1, len(xs)), if len(x) > len(best) then x else best)
```

## Tool

`python -m arena.rivals.behaviours.tool -C DIR COMMAND`
- `overview`: signatures, and the rules of each operation
- `show NAME...`: source; for an operation, all that can happen, in order
- `uses NAME`: what reads, changes and listens to a table, `Table.field`, effect, fact or rule
- `edit < text`: adds or replaces whole declarations, with the comment above them; a line `drop NAME` removes one. All or nothing. Then lists the operations it reaches and runs `check`. Changing an invariant or flow needs `--change-invariants`.
- `check`: tests (edit `tests.json` directly), then short call sequences against the invariants
- `run STEPS`: runs steps as in `tests.json`; tells which rules applied
- `undo`: takes back the last edit
