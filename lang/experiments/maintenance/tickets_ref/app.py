from host import Fail

ENUMS = {"BookingStatus": ("held", "paying", "sold", "released")}
TABLES = {
    "Show": {"title": "text", "seats": "int"},
    "Booking": {"show": "ref Show", "seats": "int", "status": ("BookingStatus", "held")},
}
FLOWS = {("Booking", "status"): [("held", "paying"), ("held", "released"), ("paying", "sold"), ("paying", "held")]}
EFFECTS = {"pay": ({"booking": "ref Booking", "amount": "int"}, ("ok", "declined"))}


def free(db, show: "ref Show"):
    return show.seats - sum(b.seats for b in db.all("Booking") if b.show == show and b.status != "released")


def add_show(db, title: "text", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    return db.insert("Show", title=title, seats=seats)


def book(db, show: "ref Show", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    if seats > free(db, show):
        raise Fail("sold_out")
    return db.insert("Booking", show=show, seats=seats)


def buy(db, booking: "ref Booking", amount: "int"):
    if booking.status != "held":
        raise Fail("bad_status")
    if amount <= 0:
        raise Fail("bad_amount")
    booking.status = "paying"
    outcome = db.perform("pay", booking=booking, amount=amount)
    if booking.status == "paying" and outcome != "unknown":
        booking.status = "sold" if outcome == "ok" else "held"


def release(db, booking: "ref Booking"):
    if booking.status != "held":
        raise Fail("bad_status")
    booking.status = "released"


def settle(db):
    for b in db.all("Booking", lambda b: b.status == "paying"):
        b.status = "sold" if db.applied("pay", lambda c: c.booking == b) else "held"


OPERATIONS = [add_show, book, buy, release, settle]
FUNCTIONS = [free]
