def never_oversold(db):
    return all(
        sum(b.seats for b in db.all("Booking", lambda b: b.show == s and b.status != "released")) <= s.seats
        for s in db.all("Show")
    )


def never_paid_twice(db):
    return all(len(db.applied("pay", lambda c: c.booking == b)) <= 1 for b in db.all("Booking"))


def paid_is_sold_or_still_paying(db):
    return all(
        b.status in ("paying", "sold")
        for b in db.all("Booking")
        if db.applied("pay", lambda c: c.booking == b)
    )


def sold_is_paid(db):
    return all(db.applied("pay", lambda c: c.booking == b) for b in db.all("Booking", lambda b: b.status == "sold"))


def seats_are_positive(db):
    return all(s.seats > 0 for s in db.all("Show")) and all(b.seats > 0 for b in db.all("Booking"))


INVARIANTS = {f.__name__: f for f in [never_oversold, never_paid_twice, paid_is_sold_or_still_paying, sold_is_paid, seats_are_positive]}
