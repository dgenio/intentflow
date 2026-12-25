# library.py

Every program can import from `library.py`, which lies beside `app.py`: functions, decorators for operations, or entries for the tables. A decorated operation keeps its parameters if the wrapper has the right `__annotations__`. The library may also hold functions that change source code, for example with `ast`; run such code with `python3` in the directory of the program.

```python
def counted(param, field):
    """Counts how often an operation took effect, in a field on the row it is given."""
    def wrap(fn):
        @functools.wraps(fn)                    # also copies __annotations__
        def op(db, **args):                     # the arguments arrive by name
            result = fn(db, **args)
            setattr(args[param], field, getattr(args[param], field) + 1)
            return result
        return op
    return wrap

# in app.py, with a field "times_shipped": ("int", 0) in TABLES["Order"]:
@counted("order", "times_shipped")
def ship(db, order: "ref Order"):
```
