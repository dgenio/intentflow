"""A cinema that sells seats."""

from host import Fail

ENUMS = {"BookingStatus": ["held", "paying", "sold", "released"]}
TABLES = {
    "Show": {"title": "text", "seats": "int"},
    # `waiting`: a `buy` has asked for the money and has not heard back.
    "Booking": {"show": "ref Show", "seats": "int", "status": "BookingStatus", "waiting": "bool"},
}
FLOWS = {
    ("Booking", "status"): [("held", "paying"), ("held", "released"), ("paying", "sold"), ("paying", "held")]
}
EFFECTS = {"pay": ({"booking": "ref Booking", "amount": "int"}, ["ok", "declined"])}


def add_show(db, title: "text", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    return db.insert("Show", title=title, seats=seats)


def free(db, show: "ref Show"):
    taken = db.all("Booking", lambda b: b.show == show and b.status != "released")
    return show.seats - sum(b.seats for b in taken)


def book(db, show: "ref Show", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    if seats > free(db, show):
        raise Fail("sold_out")
    return db.insert("Booking", show=show, seats=seats, status="held", waiting=False)


def buy(db, booking: "ref Booking", amount: "int"):
    if booking.status != "held":
        raise Fail("bad_status")
    if amount <= 0:
        raise Fail("bad_amount")
    booking.status = "paying"
    booking.waiting = True
    outcome = db.perform("pay", booking=booking, amount=amount)
    booking.waiting = False
    # `settle` may have seen the payment and sold the booking while we waited.
    if booking.status == "paying":
        if outcome == "ok":
            booking.status = "sold"
        elif outcome == "declined":
            booking.status = "held"


def release(db, booking: "ref Booking"):
    if booking.status != "held":
        raise Fail("bad_status")
    booking.status = "released"


def settle(db):
    for booking in db.all("Booking", lambda b: b.status == "paying"):
        if db.applied("pay", lambda c: c.booking == booking):
            booking.status = "sold"
        elif not booking.waiting:
            # The answer was lost and the money was not taken. While `waiting`,
            # the request may still be on its way, so the booking must stay
            # `paying`, or it could be paid twice or released and then paid.
            booking.status = "held"


OPERATIONS = [add_show, book, buy, release, settle]
FUNCTIONS = [free]
