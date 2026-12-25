def seats_fit(db):
    for show in db.all("Show"):
        taken = 0
        for b in db.all("Booking", lambda b: b.show == show and b.status != "released"):
            taken += b.seats
        if taken > show.seats:
            return False
    return True

def paid_once(db):
    for b in db.all("Booking"):
        if len(db.applied("pay", lambda c: c.booking == b)) > 1:
            return False
    return True

def paid_not_lost(db):
    for b in db.all("Booking"):
        if db.applied("pay", lambda c: c.booking == b) and b.status not in ("paying", "sold"):
            return False
    return True
INVARIANTS = {
    "seats_fit": seats_fit,
    "paid_once": paid_once,
    "paid_not_lost": paid_not_lost,
}
