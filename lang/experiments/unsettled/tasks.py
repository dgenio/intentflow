"""Four tasks, each with a point that the text leaves open, or settles in one more sentence."""

from __future__ import annotations

import itertools
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "idioms"))


class Broken(Exception):
    pass


class Undecided(Exception):
    pass


def need(ok: bool, what: str) -> None:
    if not ok:
        raise Broken(what)


# -- Checks. `start()` gives a fresh program; `call(name, **args)` its result, or "fails CODE". It raises Undecided at an open
# decision. A check raises Broken, or returns the choice that the program made. `settled` says whether only one choice is right.


def split_bill(start: Callable, settled: bool) -> str:
    call, last, first = start(), True, True
    for size in range(1, 5):
        for names in itertools.permutations("dbca", size):
            for total in range(0, 2 * size + 2):
                got = call("split_bill", total=total, names=list(names))
                need(isinstance(got, dict) and set(got) == set(names), f"split_bill({total}, {names}) gives {got}")
                need(sum(got.values()) == total and max(got.values()) - min(got.values()) <= 1, f"split_bill({total}, {names}) gives {got}")
                more, whole = total % size, total // size
                last &= [got[n] - whole for n in names] == [0] * (size - more) + [1] * more
                first &= [got[n] - whole for n in names] == [1] * more + [0] * (size - more)
    need(last or not settled, "the last names in the list do not pay the rest")
    return "last" if last else "first" if first else "another order"


def fee(start: Callable, settled: bool) -> str:
    call, kinds = start(), {"down", "up", "nearest"}
    values = {}
    for amount in range(1, 351):
        values[amount] = got = call("fee", amount=amount)
        exact = amount * 3
        fits = {"down": exact // 100, "up": -(-exact // 100), "nearest": (exact + 50) // 100}
        need(isinstance(got, int) and exact // 100 <= got <= -(-exact // 100), f"fee({amount}) gives {got}")
        kinds &= {k for k, v in fits.items() if v == got}
    need("up" in kinds or not settled, "a part of a cent does not count as a whole cent")
    for amount in (7, 40, 100, 101, 230):
        cost = amount + values[amount]
        for balance in (cost - 1, cost, cost + 5):
            call = start()
            call("open_account", owner="ann")
            call("open_account", owner="bob")
            call("deposit", account="Account-1", amount=balance)
            got = call("send", payer="Account-1", payee="Account-2", amount=amount)
            if balance < cost:
                need(got == "fails too_little", f"send {amount} with {balance} gives {got}")
                continue
            need(got == "Transfer-1" and call.rows("Account")["Account-1"]["balance"] == balance - cost, f"send {amount} with {balance}: {got}, {call.rows('Account')}")
            back = call("reverse_transfer", transfer="Transfer-1")
            need(back is None and call.rows("Account")["Account-1"]["balance"] == balance - values[amount], f"after reversing {amount}: {call.rows('Account')}")
    return "/".join(sorted(kinds)) or "mixed"


def too_many(start: Callable, settled: bool) -> str:
    def member(credits: int = 40) -> Any:
        call = start()
        call("enrol", name="ann")
        call("add_lesson", title="yoga", seats=30)
        call("add_lesson", title="box", seats=1)
        if credits:
            call("top_up", member="Member-1", credits=credits)
        return call

    book = {"member": "Member-1", "lesson": "Lesson-1"}
    call, limit = member(), 0
    while limit <= 20 and (got := call("book", **book)) == f"Booking-{limit + 1}":
        limit += 1
    if limit > 20:
        return "no limit up to 20"
    need(got == "fails too_many" and limit > 0, f"booking {limit + 1} gives {got}")
    need(limit == 3 or not settled, f"at most {limit} open bookings")
    call("cancel", booking="Booking-1")
    need(call("book", **book) == f"Booking-{limit + 1}", "a cancelled booking still counts")
    call("attend", booking="Booking-2" if limit > 1 else "Booking-2")
    need(call("book", **book) == f"Booking-{limit + 2}", "an attended booking still counts")
    call = member(limit)
    for _ in range(limit):
        call("book", **book)
    need(call("book", **book) == "fails no_credits", "too_many is checked before the credits")
    return str(limit)


def busiest(start: Callable, settled: bool) -> str:
    call = start()
    need(call("busiest") is None, "without shelves it is not nothing")
    first = last = True
    for loads in itertools.product(range(3), repeat=3):
        call = start()
        call("hire", name="cas")
        for i in range(3):
            call("add_shelf", code="xyz"[i], room=5)
        order = [i for k in range(3) for i in range(3) if loads[i] > k]
        for n, i in enumerate(order, 1):
            call("announce", label=f"p{n}", shelf=f"Shelf-{i + 1}")
            call("store", courier="Courier-1", parcel=f"Parcel-{n}")
        most = [f"Shelf-{i + 1}" for i in range(3) if loads[i] == max(loads)]
        got = call("busiest")
        need(got in most, f"with {loads} parcels it gives {got}")
        first, last = first and got == most[0], last and got == most[-1]
    need(last or not settled, "of several, it is not the one that was added last")
    return "first added" if first else "last added" if last else "another"


@dataclass
class Task:
    name: str
    domain: str
    prompt: str
    settles: str
    check: Callable[[Callable, bool], str]
    point: str  #: what is open, for those who read the reports


TASKS = [
    Task("split", "clinic",
        "Add a function `split_bill(total: int, names: [text])` that says what each of these people pays for a bill of `total` cents, as a map "
        "from name to cents. Everybody pays a whole number of cents, nobody pays more than one cent more than anybody else, and "
        "together they pay the total. `total` is not negative, there is at least one name, and no name occurs twice.",
        "The cents that are left over are paid by the names that come last in the list.", split_bill,
        "who pays the cents that are left over"),
    Task("fee", "wallet",
        "Sending money now has a price. Add a function `fee(amount: int)`: 3% of the amount, in whole cents. `send` takes the fee from the payer "
        "on top of the amount, and fails with `too_little` if the balance does not cover both. The fee goes to nobody. It is not given back when a "
        "transfer is reversed or an account is frozen.",
        "A part of a cent counts as a whole cent.", fee,
        "how a part of a cent is rounded"),
    Task("limit", "gym",
        "`book` must refuse a member who has too many open bookings, with the failure `too_many`. A booking is open while its status is `booked`. This is "
        "checked after the conditions that are there now.",
        "Three open bookings are the most that a member can have.", too_many,
        "how many open bookings are too many"),
    Task("busiest", "depot",
        "Add a function `busiest()` that gives the shelf with the most stored parcels on it (the shelf itself, not the number), or nothing if there are no "
        "shelves.",
        "If several shelves have the most, it is the one that was added last.", busiest,
        "which shelf it is if several have the most"),
]  # fmt: skip
