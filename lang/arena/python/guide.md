# The program

`app.py` is ordinary Python on a small in-memory database. `invariants.py` holds the rules.

`TABLES`, `ENUMS`, `FLOWS` (allowed changes of a status field, such as `{("Order", "status"): [("open", "closed")]}`; others are refused) and `EFFECTS` (actions on the outside world) are declared as data at the top. Below them are plain functions. `FUNCTIONS` only compute and may read tables. `OPERATIONS` may change rows and perform effects. Both lists are at the bottom, and a new function must be added to one of them to be callable from outside. Parameters are annotated with a type name: `"int"`, `"text"`, `"bool"`, an enum name or `"ref Table"`.

```python
def ship(db, order: "ref Order"):
    if order.status != "open":
        raise Fail("bad_status")                       # refuse with an error code
    order.status = "closed"                            # change a row
    outcome = db.perform("send", order=order, to=order.customer.email)
    if outcome == "ok":                                # or a declared outcome, or "unknown":
        ...                                            # the answer was lost
```

`db.get("Order", id)`, `db.all("Order")`, `db.all("Order", lambda o: ...)`, `db.find("Order", lambda o: ...)` (a row or `None`), `db.insert("Order", customer=c)`, and `db.applied("send", lambda c: ...)`, which lists the calls of an effect that really took place, with their arguments as attributes. Rows are compared with `==`, and a reference field is a row.

Invariants are named functions of `db` that must be true.

**Not decided yet:** write `undecided("too many")` where a value is missing. It needs no import. The program still runs; a call that needs the value stops there, and tests and exploration report it as undecided, not as a failure. If the requirements leave something open that changes what the program does, leave it open here or say so in your report. Do not guess in silence.
