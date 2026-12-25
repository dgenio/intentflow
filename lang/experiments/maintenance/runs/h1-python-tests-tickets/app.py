"""Cinema seat sales.

Rules this program keeps (checked by reasoning, see tests.json):
  R1. For every show, the seats of its bookings in status held, paying or sold
      never exceed the show's seats.
  R2. A booking is sent to the payment provider at most once per buy() call that
      got past its status check, and never while an earlier payment for it may
      still be in flight (pay is not asked again for a booking that is paying).
  R3. A booking whose payment took place (db.applied) is sold once settle() or
      buy() has run, and never ends up held or released.
  R4. Only the transitions in FLOWS are made to Booking.status.
"""

from host import Fail

ENUMS = {
    "BookingStatus": ["held", "paying", "sold", "released"],
}

TABLES = {
    "Show": {"title": "text", "seats": "int"},
    "Booking": {"show": "ref Show", "seats": "int", "status": "BookingStatus"},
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

# Bookings whose buy() is waiting for the answer of pay(). settle() leaves them
# alone, because the money may still be taken by that call. Module state, so it
# is cleared again (try/finally) when the waiting operation ends, crash included.
_IN_FLIGHT = []


def free(db, show: "ref Show"):
    taken = 0
    for b in db.all("Booking", lambda b: b.show == show):
        if b.status in ("held", "paying", "sold"):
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
    _IN_FLIGHT.append(booking)
    try:
        outcome = db.perform("pay", booking=booking, amount=amount)
    finally:
        _IN_FLIGHT.remove(booking)
    if outcome == "ok":
        booking.status = "sold"
    elif outcome == "declined":
        booking.status = "held"
    # "unknown": the answer was lost, the booking stays paying; settle() decides.


def release(db, booking: "ref Booking"):
    if booking.status != "held":
        raise Fail("bad_status")
    booking.status = "released"


def settle(db):
    for b in db.all("Booking", lambda b: b.status == "paying"):
        if b in _IN_FLIGHT:
            continue
        if db.applied("pay", lambda c: c.booking == b):
            b.status = "sold"
        else:
            b.status = "held"


FUNCTIONS = [free]
OPERATIONS = [add_show, book, buy, release, settle]
