"""Rules of the cinema. Each function takes the database and returns True when the rule holds."""

ACTIVE = ("held", "paying", "sold")


def seats_not_oversold(db):
    for show in db.all("Show"):
        taken = sum(b.seats for b in db.all("Booking", lambda b: b.show == show and b.status in ACTIVE))
        if taken > show.seats:
            return False
    return True


def paid_at_most_once(db):
    for b in db.all("Booking"):
        if len(db.applied("pay", lambda c: c.booking == b)) > 1:
            return False
    return True


def paid_means_paying_or_sold(db):
    for b in db.all("Booking"):
        if db.applied("pay", lambda c: c.booking == b) and b.status not in ("paying", "sold"):
            return False
    return True


def sold_means_paid(db):
    for b in db.all("Booking", lambda b: b.status == "sold"):
        if not db.applied("pay", lambda c: c.booking == b):
            return False
    return True


INVARIANTS = {
    "seats_not_oversold": seats_not_oversold,
    "paid_at_most_once": paid_at_most_once,
    "paid_means_paying_or_sold": paid_means_paying_or_sold,
    "sold_means_paid": sold_means_paid,
}
