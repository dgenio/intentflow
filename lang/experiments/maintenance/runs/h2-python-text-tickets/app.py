"""A cinema that sells seats."""

from host import Fail

ENUMS = {
    "BookingStatus": ["held", "paying", "sold", "released"],
}

TABLES = {
    "Show": {"title": "text", "seats": "int"},
    "Booking": {"show": "ref Show", "seats": "int", "status": "BookingStatus"},
}

# Allowed changes of Booking.status; any other change is refused.
FLOWS = {
    "Booking.status": [
        ("held", "paying"),
        ("paying", "sold"),
        ("paying", "held"),
        ("held", "released"),
    ],
}

EFFECTS = {
    "pay": ({"booking": "ref Booking", "amount": "int"}, ["ok", "declined"]),
}


def free(db, show: "ref Show"):
    taken = 0
    for b in db.all("Booking", lambda b: b.show == show and b.status in ("held", "paying", "sold")):
        taken += b.seats
    return show.seats - taken


def add_show(db, title: "text", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    return db.insert("Show", title=title, seats=seats)


def book(db, show: "ref Show", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    if free(db, show) < seats:
        raise Fail("sold_out")
    return db.insert("Booking", show=show, seats=seats, status="held")


def buy(db, booking: "ref Booking", amount: "int"):
    if booking.status != "held":
        raise Fail("bad_status")
    if amount <= 0:
        raise Fail("bad_amount")
    booking.status = "paying"
    outcome = db.perform("pay", booking=booking, amount=amount)
    if outcome == "ok":
        booking.status = "sold"
    elif outcome == "declined":
        booking.status = "held"
    # "unknown": the booking stays paying until settle() decides


def release(db, booking: "ref Booking"):
    if booking.status != "held":
        raise Fail("bad_status")
    booking.status = "released"


def settle(db):
    for b in db.all("Booking", lambda b: b.status == "paying"):
        paid = db.applied("pay", lambda c: c.booking == b)
        b.status = "sold" if paid else "held"


FUNCTIONS = [free]
OPERATIONS = [add_show, book, buy, release, settle]
