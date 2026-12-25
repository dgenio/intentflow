# Cells

A program is a flat table of cells, one per line. There are no blocks. Each line has an address and says by itself when it runs and what it does. To change a program, send only the lines that change.

```
Payment.status: PaymentStatus = created
op capture(payment: ref Payment)
capture.10 need payment.status == created else bad_status
capture.20 payment.status = capturing  # a comment belongs to its cell
capture.30 paid = do charge(payment, amount: payment.amount)
capture.40 if paid == ok: payment.status = captured
capture.50 if paid == declined: payment.status = failed
capture.60 if paid == unknown: pass
```

## Declarations

```
enum Color: red, green
record Line(sku: text, qty: int)                      a value, written Line { sku: s, qty: 1 }
Order.total: int = 0                                  a table is its fields; no default = required on insert
flow Order.status: open -> paid | void, paid -> sent  the only changes allowed
effect charge(order: ref Order) -> ok | declined      something outside the program
fn owed(order: ref Order) -> int = order.total - 1    or only the header, then cells owed.10 ...
op pay(order: ref Order, amount: int) -> ref Order    no `-> T` if it returns nothing
invariant sane: all o in Order: o.total >= 0
```

Types: `int text bool Color Line`, `ref Order` (a row), `[T]`, `{K: V}`, `T?` (may be none).

## Steps: `name.NUMBER [each x:] [if GUARD:] ACTION`

The cells of a fn or op run in number order. Between 10 and 20 put 15; 12.5 works too. Addresses never shift.

- `x = E` names a value, once. `x = E else code` fails if E is none. `var n = 0`, then `n = n + 1`, is a name that changes.
- `row.field = E` changes a row.
- `need C else code` fails unless C. Also `fail code`, `return E`, `pass`.
- `r = insert Order(total: 5, customer)`: `customer` is short for `customer: customer`.
- `x = do pay(order, amount: 5)` runs an op or effect. Arguments are named.

`insert` and `do` may also stand alone or follow `return`. In a loop, `break` and `continue`. A failing op undoes its writes back to its last effect.

**Guards.** `if G:` decides for its own cell only. "Else" is another cell with `if not G:`. If `x` may be none, `if x:` asks whether there is one, and that cell can then use it.

```
f.10 late = order.due < today
f.20 if late: fee = 5
f.30 if late: order.fee = fee
f.40 if not late: order.fee = 0
```

A skipped cell leaves its name none, so `fee` is usable under `if late:`; elsewhere write `fee ?? 0`. This works only for guards on names, not on fields or vars. If two guards read a field that may change in between, name the test first, like `late`.

**Loops.** `for` starts one and may carry one action. Cells directly after it that start with `each x:` run for every x.

```
g.10 for o in Order where o.status == open
g.20 each o: late = o.due < today
g.30 each o: if late: o.status = void
g.40 for o in Order where o.status == void: o.fee = 0
g.50 for k while n < 10: n = n * 2       k counts 0, 1, 2 ...; n is a var
```

**Effects.** The answer is a declared outcome or `unknown`: the reply was lost, and it may or may not have happened. Each needs a cell `if x == outcome:`. During an effect other ops may run or the process may crash, and earlier writes are already saved, so record what you are about to do first. `charge`, used as a list, holds the calls that really happened: `any(c in charge where c.payment == p)`.

## Expressions

`+ - * / %  == != < <=  and or not implies  x in xs  a ?? default  if c then a else b  xs[i]` (none if missing). `Order` is the list of its rows.
`sum(o.total for o in Order where C)`, also `min`, `max`; `count(o in Order where C)`, `any(...)`, `find(...)` (first or none); `all o in Order: C`; `[E for x in xs where C by KEY desc]`.
Functions: len abs min max range str parse_int split words join trim lower upper replace contains starts_with slice reverse distinct keys values put.

## Commands: `python -m arena.rivals.cells.tool -C DIR ...`

- `show [NAME ...]`: all cells, or those of an address, table, fn, op or kind (`show op` lists the ops)
- `context NAME`: a fn or op, every declaration it touches, and the invariants it could break
- `uses NAME`: every cell that mentions `x`, `Table.field` or `op.name`
- `check`: types, `tests.json`, and a search for calls, crashes and lost replies that break an invariant
- `run '[{"call": "pay", "args": {"order": "Order-1", "amount": 5}, "effects": ["ok"]}]'`: prints the rows after
- `edit`: reads edits from stdin, applies all or none, saves, checks. If the check fails the edit stays; fix it with another. Do not weaken an invariant to make it pass.

```
capture.15 need payment.amount < 1000 else too_big     adds the cell, or replaces the one there
delete capture.60 refund                               a cell; a whole op, fn or table
rename Payment.amount total                            with every use
rename capture.60 capture.45                           moves a cell
```
