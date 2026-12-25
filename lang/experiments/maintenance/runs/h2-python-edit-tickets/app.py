"""An empty program."""

from host import Fail

ENUMS = {
    "BookingStatus": ["held", "paying", "sold", "released"],
}
TABLES = {
    "Show": {
        "title": ("text", ""),
        "seats": ("int", 0),
    },
    "Booking": {
        "show": ("ref Show", None),
        "seats": ("int", 0),
        "status": ("BookingStatus", "held"),
    },
}
FLOWS = {
    "Booking.status": {
        "held": ["paying", "released"],
        "paying": ["sold", "held"],
    },
}
EFFECTS = {
    "pay": ({"booking": "ref Booking", "amount": "int"}, ["ok", "declined"]),
}

def free(db, show: "ref Show"):
    taken = 0
    for b in db.all("Booking", lambda b: b.show == show and b.status != "released"):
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

def release(db, booking: "ref Booking"):
    if booking.status != "held":
        raise Fail("bad_status")
    booking.status = "released"

def settle(db):
    for b in db.all("Booking", lambda b: b.status == "paying"):
        if db.applied("pay", lambda c: c.booking == b):
            b.status = "sold"
        else:
            b.status = "held"






OPERATIONS = [add_show, book, buy, release, settle]
FUNCTIONS = [free]
