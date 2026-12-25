"""A parcel depot: couriers bring parcels, people collect them."""

from host import Fail

ENUMS = {"ParcelStatus": ("expected", "stored", "collected", "returned")}

# table -> field -> type, or (type, default)
TABLES = {
    "Shelf": {"code": "text", "room": "int"},
    "Parcel": {"label": "text", "shelf": "ref Shelf", "status": ("ParcelStatus", "expected")},
    # Fees that a courier has earned.
    "Courier": {"name": "text", "fees": ("int", 0)},
}

# (table, field) -> allowed changes
FLOWS = {("Parcel", "status"): [("expected", "stored"), ("stored", "collected"), ("stored", "returned")]}

EFFECTS = {}


def taken(db, shelf: "ref Shelf"):
    return len(db.all("Parcel", lambda p: p.shelf == shelf and p.status == "stored"))


def hire(db, name: "text"):
    return db.insert("Courier", name=name)


def add_shelf(db, code: "text", room: "int"):
    if room <= 0:
        raise Fail("bad_room")
    return db.insert("Shelf", code=code, room=room)


def announce(db, label: "text", shelf: "ref Shelf"):
    """A label that is known already is the same parcel."""
    known = db.find("Parcel", lambda p: p.label == label)
    if known:
        return known
    return db.insert("Parcel", label=label, shelf=shelf)


def store(db, courier: "ref Courier", parcel: "ref Parcel"):
    """Puts a parcel on its shelf. Returns the room that is left there."""
    if parcel.status != "expected":
        raise Fail("bad_status")
    if taken(db, parcel.shelf) >= parcel.shelf.room:
        raise Fail("full")
    parcel.status = "stored"
    courier.fees += 1
    return parcel.shelf.room - taken(db, parcel.shelf)


def hand_out(db, parcel: "ref Parcel"):
    if parcel.status != "stored":
        raise Fail("bad_status")
    parcel.status = "collected"


def relabel_shelf(db, shelf: "ref Shelf", code: "text"):
    shelf.code = code


def tip(db, courier: "ref Courier", cents: "int"):
    """Pays a courier something extra. Returns the fees so far."""
    if cents <= 0:
        raise Fail("bad_amount")
    courier.fees += cents
    return courier.fees


def clear_shelf(db, shelf: "ref Shelf"):
    """Sends back everything on a shelf. Returns how many parcels that were."""
    sent = 0
    for p in db.all("Parcel", lambda p: p.shelf == shelf and p.status == "stored"):
        p.status = "returned"
        sent += 1
    return sent


OPERATIONS = [hire, add_shelf, announce, store, hand_out, relabel_shelf, tip, clear_shelf]
FUNCTIONS = [taken]
