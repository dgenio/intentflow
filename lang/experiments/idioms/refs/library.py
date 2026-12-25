import functools


def once(memo, key=None):
    """Decorator: a repeated request changes nothing and gets the first answer."""
    def wrap(fn):
        @functools.wraps(fn)
        def op(db, request, **args):
            who = str(getattr(args[key], "id", args[key])) if key else ""
            seen = db.find(memo, lambda r: r.request == request and r.op == fn.__name__ and r.who == who)
            if seen:
                return int(seen.answer) if seen.number else seen.answer
            answer = fn(db, **args)
            number = isinstance(answer, int)
            db.insert(memo, request=request, op=fn.__name__, who=who, answer=str(getattr(answer, "id", answer)), number=number)
            return answer
        op.__annotations__ = {"request": "text", **fn.__annotations__}
        return op
    return wrap


MEMO = {"request": "text", "op": "text", "who": "text", "answer": "text", "number": "bool"}


def change(db, row, field, value, log):
    old = getattr(row, field)
    setattr(row, field, value)
    if old != value:
        db.insert(log, **{log[:-3].lower(): row, "old": old, "new": value})
