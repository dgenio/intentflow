"""A cinema that sells seats.

Rules (the program's invariants):
1. For every show, the seats held, paying for or sold by bookings never exceed
   the show's seats. `book` checks `free` and inserts in the same transaction
   (no effect in between), so this holds however operations interleave.
2. A booking is paid for at most once per `buy` call that reaches the payment
   provider: `buy` moves the booking to `paying` in the same transaction as the
   effect, so a second `buy` sees `paying` and is refused with `bad_status`.
3. A payment that was taken ends `sold`. `buy` on `ok` sets `sold` even if
   `settle` has already moved the booking back to `held`.
4. `settle` only reverts `paying` to `held` when the provider has no applied
   `pay` call for the booking, so it never un-sells a paid booking.
5. `released` is final, and only `held` bookings can be released.

Known limitation: if `settle` reverts a booking to `held` while a `buy` for it
is still waiting for the provider, and the booking is then released before the
provider answers `ok`, the booking ends `sold` with its seats already freed.
The program cannot tell an in-flight payment from a lost one.
"""

from host import Fail

ENUMS = {
    "BookingStatus": ["held", "paying", "sold", "released"],
}

TABLES = {
    "Show": {"title": "text", "seats": "int"},
    "Booking": {"show": "ref Show", "seats": "int", "status": "BookingStatus"},
}

# Allowed changes of a status field; any other change is refused.
FLOWS = {
    "Booking.status": {
        "held": ["paying", "released", "sold"],  # sold: a taken payment ends sold even after settle reverted it
        "paying": ["sold", "held"],
    },
}

# Actions on the outside world. `ok` and `declined` are the declared outcomes;
# `unknown` (answer lost) and crashes are always possible.
EFFECTS = {
    "pay": (
        {"booking": "ref Booking", "amount": "int"},
        ["ok", "declined"],
    ),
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
    # "unknown" or a crash: the booking stays paying until settle() decides.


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
