"""Seats for a cinema."""

from host import Fail

ENUMS = {"BookingStatus": ["held", "paying", "sold", "released"]}
TABLES = {
    "Show": {"title": "text", "seats": "int"},
    "Booking": {"show": "ref Show", "seats": "int", "status": "BookingStatus"},
}
FLOWS = {
    "Booking.status": {
        "held": ["paying", "released"],
        "paying": ["sold", "held"],
    }
}
EFFECTS = {"pay": ({"booking": "ref Booking", "amount": "int"}, ["ok", "declined"])}


def free(db, show: "ref Show"):
    taken = db.all("Booking", lambda b: b.show == show and b.status != "released")
    return show.seats - sum(b.seats for b in taken)


def add_show(db, title: "text", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    return db.insert("Show", title=title, seats=seats)


def book(db, show: "ref Show", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    if seats > free(db, show):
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
        if booking.status == "paying":
            booking.status = "sold"
    elif outcome == "declined":
        # A later attempt on this booking may have taken the money meanwhile.
        if booking.status == "paying" and not paid(db, booking):
            booking.status = "held"


def release(db, booking: "ref Booking"):
    if booking.status != "held":
        raise Fail("bad_status")
    booking.status = "released"


def paid(db, booking):
    return len(db.applied("pay", lambda c: c.booking == booking)) > 0


def settle(db):
    for booking in db.all("Booking", lambda b: b.status == "paying"):
        booking.status = "sold" if paid(db, booking) else "held"


OPERATIONS = [add_show, book, buy, release, settle]
FUNCTIONS = [free]
