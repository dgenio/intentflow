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
```

**Types:** `int`, `text`, `bool`, a record or enum name, `ref Table`, `[T]`, `{K: V}`, and `T?` for a value that may be `none`.

**Statements:** `let x = e` (fixed); `var x = e`, then `x = e` or `x += e`; `m[key] = e` and `xs[i] = e` for a `var` or a row's field; `row.field = e`; `let r = insert Order { customer: c, lines: [] }`; `let y = call other_operation(arg: e)`; `require cond else code`; `fail code`; `return e`; `if c { } else if d { } else { }`; `for x in xs where c { }`; `while c { }`; `break`, `continue`; `match e { circle(r) { } square(s) { } }`, or `some(x)` and `none` for `T?`. A `match` or `perform` must handle every case. A name cannot be declared again while it is still visible. One statement per line.

**Expressions:** `+ - * / %` (`/` rounds down, `-x` negates), `== != < <= > >=`, `and or not implies`, `x in xs`, `x not in xs`, `if c then a else b`. `+` also joins texts and lists: `xs + [x]`.
Lists: `[f(x) for x in xs where c by key desc, other_key]`, `count(x in xs where c)`, `any(x in xs where c)`, `sum(e for x in xs where c)`, `min(e for x in xs)`, `find(x in xs where c)`, `all(x in xs: c)`. Maps: `{}`, `{"a": 1}`, `{k: f(k) for k in xs}`; go through `keys(m)`. A table name is the list of its rows; an effect name is the list of its applied calls.
`find`, `min`, `max` over a list, `xs[i]`, `text[i]` and `m[key]` give a `T?`. Use `e ?? default`, `let x = e else error_code`, or `match`.
Built in: `len abs min(a, b) max(a, b) range(from, to) str parse_int split(text, sep) words join(xs, sep) trim lower upper replace(text, old, new) contains(text, part) starts_with slice(xs, from, to) reverse distinct keys values put(map, key, value)`.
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

`ensures result >= 0` between a routine's header and its `{` is checked whenever it returns.

# Tools

`./ifl overview` lists all declarations. `./ifl show NAME...` prints them with statement ids. `./ifl deps NAME` (also `Table.field`, or an effect) says what reads, writes, calls or constrains it. `./ifl check` type-checks, runs `tests.json` and explores. `./ifl run 'JSON steps'` runs a scenario and prints the final state. `./ifl call NAME 'JSON arguments'` calls one routine.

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

Edits: `add`; `replace NAME` or `replace op/s3`; `delete NAME` or `delete op/s3`; `after`, `before op/s3`; `append op/s3.BRANCH`; `set op/s3 OLD => NEW`; `add-field TABLE NAME TYPE = DEFAULT`; `add-value ENUM NAME`; `add-flow TABLE FIELD OLD -> NEW`; `rename OLD NEW` (also `Table.field`), which updates every use. Indent content lines. Afterwards the change is shown as a diff and checked. If it passes it is committed; if a test or rule breaks it is kept as a draft for you to edit further (`./ifl discard` drops it). Changing or removing an existing invariant needs `--change-contracts`.
