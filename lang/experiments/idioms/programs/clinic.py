"""A clinic: patients see doctors and pay their bills."""

from host import Fail

ENUMS = {"VisitStatus": ("waiting", "planned", "arrived", "finished", "missed")}

# table -> field -> type, or (type, default)
TABLES = {
    "Patient": {"name": "text", "debt": ("int", 0)},
    "Doctor": {"name": "text", "slots": "int"},
    "Visit": {"patient": "ref Patient", "doctor": "ref Doctor", "status": "VisitStatus"},
}

# (table, field) -> allowed changes
FLOWS = {
    ("Visit", "status"): [
        ("waiting", "planned"),
        ("planned", "arrived"),
        ("arrived", "finished"),
        ("waiting", "missed"),
        ("planned", "missed"),
    ]
}

EFFECTS = {}


def open_slots(db, doctor: "ref Doctor"):
    return doctor.slots - len(db.all("Visit", lambda v: v.doctor == doctor and v.status in ("planned", "arrived")))


def register(db, name: "text"):
    if not name.strip():
        raise Fail("bad_name")
    return db.insert("Patient", name=name)


def add_doctor(db, name: "text", slots: "int"):
    if slots < 0:
        raise Fail("bad_slots")
    return db.insert("Doctor", name=name, slots=slots)


def arrange(db, patient: "ref Patient", doctor: "ref Doctor"):
    """Without an open slot, the patient waits for one."""
    if patient.debt >= 100:
        raise Fail("in_debt")
    if open_slots(db, doctor) <= 0:
        return db.insert("Visit", patient=patient, doctor=doctor, status="waiting")
    return db.insert("Visit", patient=patient, doctor=doctor, status="planned")


def move(db, visit: "ref Visit", doctor: "ref Doctor"):
    """Gives a visit that has not begun a slot with another doctor."""
    if visit.status not in ("waiting", "planned"):
        raise Fail("bad_status")
    if open_slots(db, doctor) <= 0:
        raise Fail("full")
    visit.doctor = doctor
    visit.status = "planned"


def arrive(db, visit: "ref Visit"):
    if visit.status != "planned":
        raise Fail("bad_status")
    visit.status = "arrived"


def finish(db, visit: "ref Visit", price: "int"):
    if visit.status != "arrived":
        raise Fail("bad_status")
    if price < 0:
        raise Fail("bad_price")
    visit.status = "finished"
    visit.patient.debt += price


def pay(db, patient: "ref Patient", amount: "int"):
    """Returns what is still to be paid."""
    if amount <= 0:
        raise Fail("bad_amount")
    if amount > patient.debt:
        raise Fail("too_much")
    patient.debt -= amount
    return patient.debt


def close_day(db, doctor: "ref Doctor"):
    """Whoever has not come by now is not coming. Returns how many that were."""
    gone = 0
    for v in db.all("Visit", lambda v: v.doctor == doctor):
        if v.status in ("waiting", "planned"):
            v.status = "missed"
            gone += 1
    return gone


OPERATIONS = [register, add_doctor, arrange, move, arrive, finish, pay, close_day]
FUNCTIONS = [open_slots]
