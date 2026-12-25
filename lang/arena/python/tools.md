# Tools

`./py overview` lists everything. `./py show ADDRESS...` prints entities, with statement numbers for functions. `./py uses NAME` says where a function, field, table, effect or status is mentioned. `./py check` checks syntax, runs `tests.json` and explores. When a change passes, it may list choices that the change makes and that no rule makes, each with a small case. Compare them with the task.

`./py edit` reads edits from stdin, applies them all or nothing if the result parses, and then checks. An address is a name (`ship`, `OPERATIONS`), a dictionary entry (`TABLES.Order.status`, `INVARIANTS.one_open`), or a statement by its number (`ship/2`, `ship/4.1`):

```
./py edit <<'EOF'
add
  def reopen(db, order: "ref Order"):
      order.status = "open"
set OPERATIONS ship] => ship, reopen]
after ship/1
  if not order.lines:
      raise Fail("empty")
before TABLES.Order.status
  "note": ("text", ""),
EOF
```

Edits: `add` (new top-level code); `replace ADDRESS`; `delete ADDRESS`; `after`, `before ADDRESS`; `set ADDRESS OLD => NEW` (part of an entity; OLD must occur exactly once in it); `rename OLD NEW` (a function, or `ship.order` for a parameter or variable, or a quoted `'status'` for a field, table or status name everywhere). Indent content lines. Numbers change when statements are added, so look again before the next edit.
