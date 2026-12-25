"""A gym: members spend credits on lessons."""

from host import Fail

ENUMS = {"BookingStatus": ("booked", "attended", "cancelled")}

# table -> field -> type, or (type, default)
TABLES = {
    "Member": {"name": "text", "credits": ("int", 0)},
    "Lesson": {"title": "text", "seats": "int"},
    "Booking": {"member": "ref Member", "lesson": "ref Lesson", "status": ("BookingStatus", "booked")},
}

# (table, field) -> allowed changes
FLOWS = {("Booking", "status"): [("booked", "attended"), ("booked", "cancelled")]}

EFFECTS = {}


def free(db, lesson: "ref Lesson"):
    return lesson.seats - len(db.all("Booking", lambda b: b.lesson == lesson and b.status != "cancelled"))


def enrol(db, name: "text"):
    if not name.strip():
        raise Fail("bad_name")
    return db.insert("Member", name=name)


def add_lesson(db, title: "text", seats: "int"):
    if seats <= 0:
        raise Fail("bad_seats")
    return db.insert("Lesson", title=title, seats=seats)


def top_up(db, member: "ref Member", credits: "int"):
    """Returns the new number of credits."""
    if credits <= 0:
        raise Fail("bad_amount")
    member.credits += credits
    return member.credits


def book(db, member: "ref Member", lesson: "ref Lesson"):
    if member.credits <= 0:
        raise Fail("no_credits")
    if free(db, lesson) <= 0:
        raise Fail("full")
    member.credits -= 1
    return db.insert("Booking", member=member, lesson=lesson)


def cancel(db, booking: "ref Booking"):
    if booking.status != "booked":
        raise Fail("bad_status")
    booking.status = "cancelled"
    booking.member.credits += 1


def attend(db, booking: "ref Booking"):
    if booking.status != "booked":
        raise Fail("bad_status")
    booking.status = "attended"


def call_off(db, lesson: "ref Lesson"):
    """The lesson does not take place. Everybody who booked it gets the credit back."""
    for b in db.all("Booking", lambda b: b.lesson == lesson and b.status == "booked"):
        b.status = "cancelled"
        b.member.credits += 1
    lesson.seats = 0


OPERATIONS = [enrol, add_lesson, top_up, book, cancel, attend, call_off]
FUNCTIONS = [free]
