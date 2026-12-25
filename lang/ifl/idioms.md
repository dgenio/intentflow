# Idioms: programs that change programs

An idiom is an operation in `library.ifl`. The tables it reads are not data but the program it is applied to; `./ifl idioms schema` lists them (`Decl`, `Part`, `Flow`, `Step`, `Touch`). It refuses with `require ... else code`, and changes the program with `emit`, which takes the same edits as `./ifl edit`. `$name` or `$(expression)` in an `emit` is replaced by its value.

```
# Counts how often an operation took effect, in a new field on the row it is given.
operation counted(op: text, param: text, field: text) {
  let d = find(d in Decl where d.name == op and d.kind == "operation") else no_such_operation
  let p = find(p in Part where p.of == d and p.name == param) else no_such_parameter
  require starts_with(p.type, "ref ") else not_a_row
  let owner = replace(p.type, "ref ", "")
  require not any(q in Part where q.of.name == owner and q.name == field) else already_there
  # After the last top-level check, so that a refused call is not counted.
  let checks = [s.id for s in Step where s.of == d and s.inside == "" and s.does == "require"]
  let last = checks[len(checks) - 1] else nothing_to_follow
  emit add-field $owner $field int = 0
  emit after $op/$last {
    $param.$field += 1
  }
}
```

`./ifl edit <<< 'apply counted(op: ship, param: order, field: times_shipped)'` applies it. A plain name as an argument means that text. The edits it emits are type-checked, tested, checked against every rule and committed like edits written by hand, and refused in the same way. `--dry-run` shows the result only.

An idiom may also:
- `emit apply OTHER(arg: $value)`: use another idiom. Several `apply` lines in one edit run in order, each on the program that the one before left.
- `emit add { law ... }` or `emit add { invariant ... }`: leave a rule behind that protects what it did.
- `emit keep NAME(x: T): f(x) == old.f(x)`: promise something about this change only.
- `call` other operations and use `fn` from the library.

`./ifl idioms` lists the idioms with their version and how often each was committed or failed a check; `./ifl idioms NAME` prints one. `apply NAME@VERSION(...)` uses that exact version, also after the library changed.
