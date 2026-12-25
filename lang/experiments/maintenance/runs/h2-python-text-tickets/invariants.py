"""Rules that must always hold."""


def seats_not_overbooked(db):
    for show in db.all("Show"):
        taken = 0
        for b in db.all("Booking", lambda b: b.show == show and b.status in ("held", "paying", "sold")):
            taken += b.seats
        if taken > show.seats:
            return False
    return True


def paid_at_most_once(db):
    for b in db.all("Booking"):
        if len(db.applied("pay", lambda c: c.booking == b)) > 1:
            return False
    return True


def paid_is_not_released_or_held(db):
    for b in db.all("Booking"):
        if db.applied("pay", lambda c: c.booking == b) and b.status in ("held", "released"):
            return False
    return True


INVARIANTS = {
    "seats_not_overbooked": seats_not_overbooked,
    "paid_at_most_once": paid_at_most_once,
    "paid_is_not_released_or_held": paid_is_not_released_or_held,
}
