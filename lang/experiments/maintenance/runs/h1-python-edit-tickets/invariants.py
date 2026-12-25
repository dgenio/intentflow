def no_overbooking(db):
    for s in db.all("Show"):
        taken = 0
        for b in db.all("Booking", lambda b: b.show == s and b.status in ["held", "paying", "sold"]):
            taken += b.seats
        if taken > s.seats:
            return False
    return True

def paid_at_most_once(db):
    for b in db.all("Booking"):
        if len(db.applied("pay", lambda c: c.booking == b)) > 1:
            return False
    return True

def paid_stays_sold(db):
    for b in db.all("Booking"):
        if db.applied("pay", lambda c: c.booking == b) and b.status not in ["paying", "sold"]:
            return False
    return True

INVARIANTS = {"no_overbooking": no_overbooking, "paid_at_most_once": paid_at_most_once, "paid_stays_sold": paid_stays_sold}
