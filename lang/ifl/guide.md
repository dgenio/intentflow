# The language on one page

A program is a set of declarations. Their order does not matter.

```
enum Status { open, closed }                     # variants may hold values:
enum Shape { circle(r: int), square(side: int) } # circle(3), square(2)
record Line { sku: text, qty: int }              # Line { sku: "a", qty: 1 }; never changes

table Customer { email: text }                   # rows are kept between calls

table Order {
  customer: ref Customer                         # a reference to a row
  lines: [Line]
  status: Status = open                          # default
  flow status: open -> closed                    # allowed changes; others are refused
}

effect send(order: ref Order, to: text) -> ok | declined   # acts on the outside world

fn total(lines: [Line]) -> int {                 # only computes; may read tables
  return sum(l.qty for l in lines)
}

operation ship(order: ref Order) -> int can send {   # may change rows and perform effects
  require order.status == open else bad_status       # else: fail with this error code
  let n = total(order.lines)
  order.status = closed
  perform send(order: order, to: order.customer.email) {
    ok { return n }
    declined { fail refused }
    unknown { }                                  # always possible: the answer was lost
  }
  return 0
}

invariant one_open: all c in Customer: count(o in Order where o.customer == c and o.status == open) <= 1
law order_free(lines: [Line]) where len(lines) > 1: total(lines) == total(reverse(lines))
```

**Types:** `int`, `text`, `bool`, a record or enum name, `ref Table`, `[T]`, `{K: V}`, and `T?` for a value that may be `none`.

**Statements:** `let x = e` (fixed); `var x = e`, then `x = e` or `x += e`; `m[key] = e` and `xs[i] = e` for a `var` or a row's field; `row.field = e`; `let r = insert Order { customer: c, lines: [] }`; `let y = call other_operation(arg: e)`; `require cond else code`; `fail code`; `return e`, also `return insert ...` and `return call ...`; `if c { } else if d { } else { }`; `for x in xs where c { }`; `while c { }`; `break`, `continue`; `match e { circle(r) { } square(s) { } }`, or `some(x)` and `none` for `T?`. A `match` must handle every case, or end with `else { }`; a `perform` must handle every outcome. A name cannot be declared again while it is still visible. One statement per line.

**Expressions:** `+ - * / %` (`/` rounds down, `-x` negates), `== != < <= > >=`, `and or not implies`, `x in xs`, `x not in xs`, `if c then a else b`. `+` also joins texts and lists: `xs + [x]`.
Lists: `[f(x) for x in xs where c by key desc, other_key]`, `count(x in xs where c)`, `any(x in xs where c)`, `sum(e for x in xs where c)`, `min(e for x in xs)`, `find(x in xs where c)`, `all(x in xs: c)`. Maps: `{}`, `{"a": 1}`, `{k: f(k) for k in xs}`; go through `keys(m)`. A table name is the list of its rows.
`find`, `min`, `max` over a list, `xs[i]`, `text[i]` and `m[key]` give a `T?`. Use `e ?? default`, `let x = e else error_code`, or `match`.
Built in: `len abs min(a, b) max(a, b) range(from, to) str parse_int split(text, sep) words join(xs, sep) trim lower upper replace(text, old, new) contains(text, part) starts_with slice(xs, from, to) reverse distinct keys values put(map, key, value)`.
**Did an effect really happen?** An effect's name is also the list of its calls that took place, whatever the answer was: `any(c in send where c.order == order)`. Ask this after `unknown` or a crash. You do not need another effect to find out.
Functions may call themselves and each other, and may `fail`: the failure ends the whole request. That is the complete language; there are no imports, lambdas or generics.

```
# The most frequent words, most frequent first; ties alphabetically.
fn top(source: text, n: int) -> [text] {
  var seen: {text: int} = {}
  for w in words(lower(source)) {
    seen[w] = (seen[w] ?? 0) + 1
  }
  return slice([w for w in keys(seen) by seen[w] ?? 0 desc, w], 0, n)
}
```

`ensures result >= 0` between a routine's header and its `{` is checked whenever it returns. An `invariant` is about the tables and must hold after every step. A `law` is about functions: it is tested on a few hundred generated inputs that satisfy its `where`, which is evidence and not a proof.

A false `where` skips that input. If either the condition or the law fails, the checker shows the input. Reaching a hole leaves the law undecided.
Table defaults are computed when the program loads. They can use built-ins and construct values, but cannot call a `fn` or read tables or effects.

**Not decided yet:** write `?name` where an expression or a statement is missing. The program still runs; a call that needs the decision stops there and shows the values known at that point and what is left to do. `./ifl try name 'e1' 'e2'` tests candidates and shows an input that tells the good ones apart. `fill name EXPRESSION` decides it. If the requirements leave something open that changes what the program does, leave it open here or say so in your report. Do not guess in silence.

`./ifl edit --ask` also lists choices that the change makes and that no law or invariant makes, each with a small case.

# Tools

`./ifl overview` lists all declarations. `./ifl show NAME...` prints them with statement ids. `./ifl deps NAME` (also `Table.field`, or an effect) says what reads, writes, calls or constrains it. `./ifl check` type-checks, runs `tests.json` and explores.

`./ifl call NAME 'JSON arguments'` calls one routine with a JSON object. `./ifl run 'JSON steps'` runs a list of steps such as `[{"call":"total","args":{"lines":[]},"returns":0}]` and prints the final state. Use `"args":{}` for a call without arguments.

`tests.json` lists tests, each with a `name` and `steps`. In `explore.json`, `seed` lists successful operation calls, `samples` gives a non-empty list per parameter or type, and `bounds` sets limits such as `{"depth":3}`. Edit these files directly, also when a task makes an old test wrong.

`./ifl edit` reads edits from stdin and applies them all or nothing. Statements are addressed as `operation/s3`:

```
./ifl edit <<'EOF'
add
  operation reopen(order: ref Order) {
    order.status = open
  }
after ship/s1
  require len(order.lines) > 0 else empty
set ship/s2 total(order.lines) => total(order.lines) + 1
append ship/s4.unknown
  return 0
EOF
```

Edits: `add`; `replace NAME` or `replace op/s3`; `delete NAME` or `delete op/s3`; `after`, `before op/s3`; `append op/s3.BRANCH`; `set op/s3 OLD => NEW`; `add-field TABLE NAME TYPE = DEFAULT`; `add-value ENUM NAME`; `add-flow TABLE FIELD OLD -> NEW`; `rename OLD NEW` (also `Table.field`), which updates every use; `fill HOLE EXPRESSION`; `apply IDIOM(arg: value)`. `intent TEXT` says what the change is for. `keep NAME(x: int) where c: f(x) == old.f(x)` is a promise about this change, tested like a law; `old.f` is `f` as last committed. Indent content lines. Afterwards the change is shown as a diff and checked. If it passes it is committed; if a test or rule breaks it is kept as a draft for you to edit further (`./ifl discard` drops it). Changing or removing an existing invariant or law needs `--change-contracts`.

`./ifl status` says what is done, open, refused and noted: start there if you did not see the work so far. `./ifl note question 'TEXT' --about NAME` records what no check covers (`question`, `assumption`, `decision`); it is marked stale when NAME changes. `./ifl release` refuses while anything is open, broken or untested. `./ifl guide idioms` explains `library.ifl`: changes that you can name and use again.
