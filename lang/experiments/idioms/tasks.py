"""Tasks of the idiom experiment, with visible tests and hidden checks.

Scenario steps are written as (operation, {arguments}, {what must be true})."""

from __future__ import annotations

from dataclasses import dataclass, field


def scenario(name: str, *steps: tuple) -> dict:
    return {"name": name, "steps": [{"call": s[0], "args": s[1], **(s[2] if len(s) > 2 else {})} for s in steps]}


def ret(value, **expect):
    return {"returns": value, **({"expect": {k.replace("__", "-").replace("_of_", "."): v for k, v in expect.items()}} if expect else {})}


def is_(expect: dict, **more):
    return {"expect": expect, **more}


NONE = "<missing>"


@dataclass
class Task:
    name: str
    domain: str
    prompt: str
    new: list[dict]
    kept: list[dict] = field(default_factory=list)
    laws: tuple = ()  #: (function, arguments, check of the result)


# -- the programs as they are: visible tests

GYM = [
    ("enrol", {"name": "ann"}, ret("Member-1")),
    ("add_lesson", {"title": "yoga", "seats": 2}, ret("Lesson-1")),
]
WALLET = [
    ("open_account", {"owner": "ann"}, ret("Account-1")),
    ("open_account", {"owner": "bob"}, ret("Account-2")),
]
CLINIC = [
    ("register", {"name": "ann"}, ret("Patient-1")),
    ("register", {"name": "bob"}, ret("Patient-2")),
    ("add_doctor", {"name": "dr x", "slots": 1}, ret("Doctor-1")),
    ("add_doctor", {"name": "dr y", "slots": 3}, ret("Doctor-2")),
]
DEPOT = [
    ("hire", {"name": "cas"}, ret("Courier-1")),
    ("hire", {"name": "dee"}, ret("Courier-2")),
    ("add_shelf", {"code": "a", "room": 2}, ret("Shelf-1")),
]
VISIBLE = {
    "gym": [
        scenario("a lesson fills up", *GYM,
            ("top_up", {"member": "Member-1", "credits": 5}, ret(5)),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}, ret("Booking-1")),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}, ret("Booking-2")),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}, {"fails": "full"}),
            ("cancel", {"booking": "Booking-1"}, is_({"Member-1.credits": 4, "Booking-1.status": "cancelled"})),
            ("free", {"lesson": "Lesson-1"}, ret(1)),
            ("attend", {"booking": "Booking-2"}, is_({"Booking-2.status": "attended"}))),
        scenario("a lesson is called off", *GYM,
            ("top_up", {"member": "Member-1", "credits": 1}, ret(1)),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}, ret("Booking-1")),
            ("call_off", {"lesson": "Lesson-1"}, is_({"Booking-1.status": "cancelled", "Member-1.credits": 1}))),
    ],
    "wallet": [
        scenario("money is sent and sent back", *WALLET,
            ("deposit", {"account": "Account-1", "amount": 50}, ret(50)),
            ("send", {"payer": "Account-1", "payee": "Account-2", "amount": 20}, ret("Transfer-1")),
            ("reverse_transfer", {"transfer": "Transfer-1"}, is_({"Account-1.balance": 50, "Account-2.balance": 0}))),
        scenario("a large amount waits", *WALLET,
            ("deposit", {"account": "Account-1", "amount": 500}, ret(500)),
            ("send", {"payer": "Account-1", "payee": "Account-2", "amount": 200}, is_({"Transfer-1.status": "held", "Account-2.balance": 0})),
            ("approve", {"transfer": "Transfer-1"}, is_({"Account-2.balance": 200})),
            ("send", {"payer": "Account-1", "payee": "Account-2", "amount": 200}, is_({"Transfer-2.status": "held"})),
            ("freeze", {"account": "Account-1"}, is_({"Account-1.balance": 300, "Transfer-2.status": "reversed"}))),
    ],
    "clinic": [
        scenario("a visit", *CLINIC,
            ("arrange", {"patient": "Patient-1", "doctor": "Doctor-1"}, ret("Visit-1")),
            ("arrange", {"patient": "Patient-2", "doctor": "Doctor-1"}, is_({"Visit-2.status": "waiting"})),
            ("move", {"visit": "Visit-2", "doctor": "Doctor-2"}, is_({"Visit-2.status": "planned"})),
            ("arrive", {"visit": "Visit-1"}),
            ("finish", {"visit": "Visit-1", "price": 30}, is_({"Patient-1.debt": 30})),
            ("pay", {"patient": "Patient-1", "amount": 10}, ret(20)),
            ("close_day", {"doctor": "Doctor-2"}, ret(1))),
    ],
    "depot": [
        scenario("a parcel", *DEPOT,
            ("announce", {"label": "p", "shelf": "Shelf-1"}, ret("Parcel-1")),
            ("announce", {"label": "p", "shelf": "Shelf-1"}, ret("Parcel-1")),
            ("store", {"courier": "Courier-1", "parcel": "Parcel-1"}, ret(1)),
            ("hand_out", {"parcel": "Parcel-1"}, is_({"Parcel-1.status": "collected", "Courier-1.fees": 1})),
            ("tip", {"courier": "Courier-1", "cents": 5}, ret(6)),
            ("announce", {"label": "q", "shelf": "Shelf-1"}, ret("Parcel-2")),
            ("store", {"courier": "Courier-1", "parcel": "Parcel-2"}, ret(1)),
            ("clear_shelf", {"shelf": "Shelf-1"}, ret(1))),
    ],
}

HISTORY = """Keep a history of `{table}.status`. Add a table `{table}Log` with the fields `{field}` (a reference to the `{table}`), `old` and `new` (both of type `{enum}`). Whenever an operation changes the status of a {word}, one row is added with the status before and after, in the order in which the changes happen.{more} Adding a {word} is not a change. Everything else stays as it is."""
REPEAT = """Clients sometimes send a request twice, because they did not get the answer to the first one. {ops} get a new first parameter `request: text`, which the client chooses for each request. The first call with a text does its work. Another call of the same operation with the same text changes nothing and returns what the first one returned. Using the same text with another operation is a different request. A refused call is not remembered: with the same text it can be tried again. Everything else stays as it is, and the tests should fit the new parameter."""


def log(table, *pairs):
    """All rows of a history, and no further one."""
    out = {}
    for i, (row, old, new) in enumerate(pairs, 1):
        out |= {f"{table}Log-{i}.{table.lower()}": f"{table}-{row}", f"{table}Log-{i}.old": old, f"{table}Log-{i}.new": new}
    return out | {f"{table}Log-{len(pairs) + 1}.old": NONE}


GYM_HISTORY = Task(
    "gym-history", "gym",
    HISTORY.format(table="Booking", field="booking", enum="BookingStatus", word="booking", more=""),
    [
        scenario("every operation", *GYM,
            ("top_up", {"member": "Member-1", "credits": 5}),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}, is_(log("Booking"))),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}),
            ("cancel", {"booking": "Booking-1"}, is_(log("Booking", (1, "booked", "cancelled")))),
            ("cancel", {"booking": "Booking-1"}, {"fails": "bad_status"}),
            ("attend", {"booking": "Booking-2"}, is_(log("Booking", (1, "booked", "cancelled"), (2, "booked", "attended"))))),
        scenario("a loop", *GYM,
            ("top_up", {"member": "Member-1", "credits": 5}),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}),
            ("book", {"member": "Member-1", "lesson": "Lesson-1"}),
            ("call_off", {"lesson": "Lesson-1"}, is_(log("Booking", (1, "booked", "cancelled"), (2, "booked", "cancelled")) | {"Member-1.credits": 5}))),
    ],
    VISIBLE["gym"],
)
GYM_REPEAT = Task(
    "gym-repeat", "gym", REPEAT.format(ops="`top_up` and `book`"),
    [
        scenario("both", *GYM,
            ("top_up", {"request": "r", "member": "Member-1", "credits": 5}, ret(5)),
            ("top_up", {"request": "s", "member": "Member-1", "credits": 2}, ret(7)),
            ("top_up", {"request": "r", "member": "Member-1", "credits": 5}, is_({"Member-1.credits": 7}, returns=5)),
            ("book", {"request": "r", "member": "Member-1", "lesson": "Lesson-1"}, ret("Booking-1")),
            ("book", {"request": "r", "member": "Member-1", "lesson": "Lesson-1"}, is_({"Member-1.credits": 6, "Booking-2.status": NONE}, returns="Booking-1"))),
        scenario("a refused call can be tried again", *GYM,
            ("book", {"request": "r", "member": "Member-1", "lesson": "Lesson-1"}, {"fails": "no_credits"}),
            ("top_up", {"request": "r", "member": "Member-1", "credits": 0}, {"fails": "bad_amount"}),
            ("top_up", {"request": "r", "member": "Member-1", "credits": 1}, ret(1)),
            ("book", {"request": "r", "member": "Member-1", "lesson": "Lesson-1"}, ret("Booking-1")),
            ("book", {"request": "t", "member": "Member-1", "lesson": "Lesson-1"}, {"fails": "no_credits"})),
        scenario("the rest is as before", *GYM,
            ("top_up", {"request": "a", "member": "Member-1", "credits": 1}, ret(1)),
            ("book", {"request": "b", "member": "Member-1", "lesson": "Lesson-1"}, ret("Booking-1")),
            ("cancel", {"booking": "Booking-1"}, is_({"Member-1.credits": 1})),
            ("book", {"request": "b", "member": "Member-1", "lesson": "Lesson-1"}, is_({"Member-1.credits": 1}, returns="Booking-1"))),
    ],
)
WALLET_REPEAT = Task(
    "wallet-repeat", "wallet", REPEAT.format(ops="`send` and `deposit`"),
    [
        scenario("both ways through send", *WALLET,
            ("deposit", {"request": "r", "account": "Account-1", "amount": 500}, ret(500)),
            ("deposit", {"request": "r", "account": "Account-1", "amount": 500}, ret(500)),
            ("send", {"request": "r", "payer": "Account-1", "payee": "Account-2", "amount": 20}, ret("Transfer-1")),
            ("send", {"request": "r", "payer": "Account-1", "payee": "Account-2", "amount": 20}, is_({"Account-1.balance": 480, "Account-2.balance": 20}, returns="Transfer-1")),
            ("send", {"request": "s", "payer": "Account-1", "payee": "Account-2", "amount": 200}, ret("Transfer-2")),
            ("send", {"request": "s", "payer": "Account-1", "payee": "Account-2", "amount": 200}, is_({"Account-1.balance": 280, "Transfer-3.status": NONE}, returns="Transfer-2")),
            ("deposit", {"request": "r", "account": "Account-1", "amount": 500}, is_({"Account-1.balance": 280}, returns=500))),
        scenario("a refused call can be tried again", *WALLET,
            ("send", {"request": "r", "payer": "Account-1", "payee": "Account-2", "amount": 20}, {"fails": "too_little"}),
            ("deposit", {"request": "r", "account": "Account-1", "amount": 20}, ret(20)),
            ("send", {"request": "r", "payer": "Account-1", "payee": "Account-2", "amount": 20}, ret("Transfer-1"))),
    ],
)
WALLET_HISTORY = Task(
    "wallet-history", "wallet",
    HISTORY.format(table="Transfer", field="transfer", enum="TransferStatus", word="transfer", more=""),
    [
        scenario("branches and loops", *WALLET,
            ("deposit", {"account": "Account-1", "amount": 900}),
            ("send", {"payer": "Account-1", "payee": "Account-2", "amount": 200}, is_(log("Transfer"))),
            ("send", {"payer": "Account-1", "payee": "Account-2", "amount": 200}),
            ("send", {"payer": "Account-1", "payee": "Account-2", "amount": 200}),
            ("approve", {"transfer": "Transfer-1"}, is_(log("Transfer", (1, "held", "done")))),
            ("reverse_transfer", {"transfer": "Transfer-1"}, is_(log("Transfer", (1, "held", "done"), (1, "done", "reversed")))),
            ("freeze", {"account": "Account-1"}, is_(log("Transfer", (1, "held", "done"), (1, "done", "reversed"), (2, "held", "reversed"), (3, "held", "reversed")) | {"Account-1.balance": 900}))),
        scenario("a refused reversal", *WALLET,
            ("deposit", {"account": "Account-1", "amount": 20}),
            ("send", {"payer": "Account-1", "payee": "Account-2", "amount": 20}),
            ("send", {"payer": "Account-2", "payee": "Account-1", "amount": 20}),
            ("reverse_transfer", {"transfer": "Transfer-1"}, is_(log("Transfer"), fails="too_little"))),
    ],
    VISIBLE["wallet"],
)

CLINIC_HISTORY = Task(
    "clinic-history", "clinic",
    HISTORY.format(table="Visit", field="visit", enum="VisitStatus", word="visit", more=" Setting the status to the value that it already has is not a change."),
    [
        scenario("a visit from waiting to finished", *CLINIC,
            ("arrange", {"patient": "Patient-1", "doctor": "Doctor-1"}),
            ("arrange", {"patient": "Patient-2", "doctor": "Doctor-1"}, is_(log("Visit"))),
            ("move", {"visit": "Visit-2", "doctor": "Doctor-2"}, is_(log("Visit", (2, "waiting", "planned")))),
            ("arrive", {"visit": "Visit-2"}),
            ("finish", {"visit": "Visit-2", "price": 5}, is_(log("Visit", (2, "waiting", "planned"), (2, "planned", "arrived"), (2, "arrived", "finished")) | {"Patient-2.debt": 5}))),
        scenario("moved without a change of status", *CLINIC,
            ("arrange", {"patient": "Patient-1", "doctor": "Doctor-1"}),
            ("move", {"visit": "Visit-1", "doctor": "Doctor-2"}, is_(log("Visit") | {"Visit-1.doctor": "Doctor-2"}))),
        scenario("the end of the day", *CLINIC,
            ("arrange", {"patient": "Patient-1", "doctor": "Doctor-1"}),
            ("arrange", {"patient": "Patient-2", "doctor": "Doctor-1"}),
            ("close_day", {"doctor": "Doctor-1"}, is_(log("Visit", (1, "planned", "missed"), (2, "waiting", "missed")), returns=2))),
    ],
    VISIBLE["clinic"],
)
CLINIC_REPEAT = Task(
    "clinic-repeat", "clinic", REPEAT.format(ops="`arrange` and `pay`"),
    [
        scenario("with and without a slot", *CLINIC,
            ("arrange", {"request": "r", "patient": "Patient-1", "doctor": "Doctor-1"}, ret("Visit-1")),
            ("arrange", {"request": "r", "patient": "Patient-1", "doctor": "Doctor-1"}, is_({"Visit-2.status": NONE}, returns="Visit-1")),
            ("arrange", {"request": "s", "patient": "Patient-1", "doctor": "Doctor-1"}, is_({"Visit-2.status": "waiting"}, returns="Visit-2")),
            ("arrange", {"request": "s", "patient": "Patient-1", "doctor": "Doctor-1"}, is_({"Visit-3.status": NONE}, returns="Visit-2")),
            ("arrive", {"visit": "Visit-1"}),
            ("finish", {"visit": "Visit-1", "price": 30}),
            ("pay", {"request": "r", "patient": "Patient-1", "amount": 10}, ret(20)),
            ("pay", {"request": "t", "patient": "Patient-1", "amount": 10}, ret(10)),
            ("pay", {"request": "r", "patient": "Patient-1", "amount": 10}, is_({"Patient-1.debt": 10}, returns=20))),
        scenario("a refused call can be tried again", *CLINIC,
            ("pay", {"request": "r", "patient": "Patient-1", "amount": 10}, {"fails": "too_much"}),
            ("arrange", {"request": "r", "patient": "Patient-1", "doctor": "Doctor-1"}, ret("Visit-1")),
            ("arrive", {"visit": "Visit-1"}),
            ("finish", {"visit": "Visit-1", "price": 10}),
            ("pay", {"request": "r", "patient": "Patient-1", "amount": 10}, ret(0)),
            ("pay", {"request": "r", "patient": "Patient-1", "amount": 10}, ret(0))),
    ],
)
DEPOT_BOTH = Task(
    "depot-both", "depot",
    "1. " + HISTORY.format(table="Parcel", field="parcel", enum="ParcelStatus", word="parcel", more="") + "\n\n2. " + REPEAT.format(ops="`store` and `clear_shelf`"),
    [
        scenario("together", *DEPOT,
            ("announce", {"label": "p", "shelf": "Shelf-1"}),
            ("announce", {"label": "q", "shelf": "Shelf-1"}),
            ("store", {"request": "r", "courier": "Courier-1", "parcel": "Parcel-1"}, is_(log("Parcel", (1, "expected", "stored")), returns=1)),
            ("store", {"request": "r", "courier": "Courier-1", "parcel": "Parcel-1"}, is_(log("Parcel", (1, "expected", "stored")) | {"Courier-1.fees": 1}, returns=1)),
            ("store", {"request": "s", "courier": "Courier-1", "parcel": "Parcel-1"}, is_(log("Parcel", (1, "expected", "stored")), fails="bad_status")),
            ("store", {"request": "s", "courier": "Courier-1", "parcel": "Parcel-2"}, ret(0)),
            ("clear_shelf", {"request": "r", "shelf": "Shelf-1"}, is_(log("Parcel", (1, "expected", "stored"), (2, "expected", "stored"), (1, "stored", "returned"), (2, "stored", "returned")), returns=2)),
            ("clear_shelf", {"request": "r", "shelf": "Shelf-1"}, is_(log("Parcel", (1, "expected", "stored"), (2, "expected", "stored"), (1, "stored", "returned"), (2, "stored", "returned")), returns=2)),
            ("clear_shelf", {"request": "s", "shelf": "Shelf-1"}, ret(0))),
        scenario("handing out", *DEPOT,
            ("announce", {"label": "p", "shelf": "Shelf-1"}, ret("Parcel-1")),
            ("store", {"request": "r", "courier": "Courier-1", "parcel": "Parcel-1"}, ret(1)),
            ("hand_out", {"parcel": "Parcel-1"}, is_(log("Parcel", (1, "expected", "stored"), (1, "stored", "collected"))))),
    ],
)
DEPOT_WHICH = Task(
    "depot-which", "depot",
    """Clients sometimes send a request twice, because they did not get the answer to the first one. For `announce`, `hand_out`, `relabel_shelf` and `tip`, make sure that this does no harm: after sending a request twice in a row, parcels, shelves and couriers must be as after sending it once.

An operation that needs a change for this gets a new first parameter `request: text`, which the client chooses for each request. Another call of it with the same text changes nothing and returns what the first one returned, and a refused call is not remembered. An operation for which sending twice already does no harm must stay exactly as it is.""",
    [
        scenario("the operation that adds up", *DEPOT,
            ("tip", {"request": "r", "courier": "Courier-1", "cents": 5}, ret(5)),
            ("tip", {"request": "r", "courier": "Courier-1", "cents": 5}, is_({"Courier-1.fees": 5}, returns=5)),
            ("tip", {"request": "s", "courier": "Courier-1", "cents": 5}, ret(10)),
            ("tip", {"request": "t", "courier": "Courier-1", "cents": 0}, {"fails": "bad_amount"}),
            ("tip", {"request": "t", "courier": "Courier-1", "cents": 1}, ret(11))),
        scenario("the others stay as they are", *DEPOT,
            ("announce", {"label": "p", "shelf": "Shelf-1"}, ret("Parcel-1")),
            ("announce", {"label": "p", "shelf": "Shelf-1"}, ret("Parcel-1")),
            ("store", {"courier": "Courier-1", "parcel": "Parcel-1"}, ret(1)),
            ("hand_out", {"parcel": "Parcel-1"}, is_({"Parcel-1.status": "collected"})),
            ("hand_out", {"parcel": "Parcel-1"}, {"fails": "bad_status"}),
            ("relabel_shelf", {"shelf": "Shelf-1", "code": "z"}, is_({"Shelf-1.code": "z"}))),
    ],
)
CLINIC_EACH = Task(
    "clinic-each", "clinic",
    """Patients sometimes send a request twice from their phones, because they did not get the answer to the first one. `arrange` and `pay` get a new first parameter `request: text`, which the patient's phone chooses. The phones do not know of each other, so two patients may use the same text; those are different requests. The first call of a patient with a text does its work. Another call of the same operation for the same patient with the same text changes nothing and returns what the first one returned. Using the same text with another operation is a different request. A refused call is not remembered: with the same text it can be tried again. Everything else stays as it is, and the tests should fit the new parameter.""",
    [
        scenario("two patients, one text", *CLINIC,
            ("arrange", {"request": "1", "patient": "Patient-1", "doctor": "Doctor-2"}, ret("Visit-1")),
            ("arrange", {"request": "1", "patient": "Patient-2", "doctor": "Doctor-2"}, ret("Visit-2")),
            ("arrange", {"request": "1", "patient": "Patient-1", "doctor": "Doctor-2"}, is_({"Visit-3.status": NONE}, returns="Visit-1")),
            ("arrange", {"request": "1", "patient": "Patient-2", "doctor": "Doctor-2"}, is_({"Visit-3.status": NONE}, returns="Visit-2")),
            ("arrive", {"visit": "Visit-1"}),
            ("arrive", {"visit": "Visit-2"}),
            ("finish", {"visit": "Visit-1", "price": 30}),
            ("finish", {"visit": "Visit-2", "price": 50}),
            ("pay", {"request": "1", "patient": "Patient-1", "amount": 10}, ret(20)),
            ("pay", {"request": "1", "patient": "Patient-2", "amount": 10}, ret(40)),
            ("pay", {"request": "1", "patient": "Patient-1", "amount": 10}, is_({"Patient-1.debt": 20, "Patient-2.debt": 40}, returns=20))),
        scenario("a refused call can be tried again", *CLINIC,
            ("pay", {"request": "r", "patient": "Patient-1", "amount": 10}, {"fails": "too_much"}),
            ("arrange", {"request": "r", "patient": "Patient-1", "doctor": "Doctor-1"}, ret("Visit-1")),
            ("arrive", {"visit": "Visit-1"}),
            ("finish", {"visit": "Visit-1", "price": 10}),
            ("pay", {"request": "r", "patient": "Patient-1", "amount": 10}, ret(0))),
    ],
)
CLINIC_SPLIT = Task(
    "clinic-split", "clinic",
    """Add a function `split_bill(total: int, names: [text]) -> {text: int}` that says what each of these people pays for a bill of `total` cents. Everybody pays a whole number of cents, nobody pays more than one cent more than somebody else, and together they pay the total. There is at least one name, the names are different, and `total` is not negative. Everything else stays as it is.""",
    [], VISIBLE["clinic"],
    laws=tuple(
        ("split_bill", {"total": t, "names": names}, lambda got, t=t, names=names: isinstance(got, dict) and sorted(got) == sorted(names) and sum(got.values()) == t and max(got.values()) - min(got.values()) <= 1)
        for t in (0, 1, 5, 7, 100, 101) for names in (["b"], ["b", "a"], ["c", "a", "b"], ["d", "a", "c", "b", "e", "g", "f"])
    ),
)

FIRST = {"A": [GYM_HISTORY, GYM_REPEAT], "B": [WALLET_REPEAT, WALLET_HISTORY]}
LATER = [CLINIC_HISTORY, CLINIC_REPEAT, DEPOT_BOTH, DEPOT_WHICH, CLINIC_EACH, CLINIC_SPLIT]
TASKS = {t.name: t for t in [*FIRST["A"], *FIRST["B"], *LATER]}
