from __future__ import annotations

from oracle import Task, View

REG = {"call": "register", "args": {"email": "a@x"}}


def pay(order, amount, customer="Customer-1", **more):
    return {"call": "create_payment", "args": {"customer": customer, "order": order, "amount": amount}, **more}


def cap(payment, *effects, **more):
    return {"call": "capture", "args": {"payment": payment}, "effects": list(effects), **more}


def ref(payment, amount, *effects, **more):
    return {"call": "refund", "args": {"payment": payment, "amount": amount, "reason": "r"}, "effects": list(effects), **more}


def out(amount, *effects, **more):
    return {"call": "pay_out", "args": {"amount": amount}, "effects": list(effects), **more}


REC = {"call": "reconcile", "args": {}}

KEPT = [
    {"name": "crash after charge, reconcile", "steps": [REG, pay("o1", 50), cap("Payment-1", "crash:applied", expect={"Payment-1.status": "capturing"}), cap("Payment-1", fails="bad_status"), {**REC, "expect": {"Payment-1.status": "captured"}, "applied": {"charge": 1}}]},
    {"name": "crash before charge, reconcile", "steps": [REG, pay("o1", 50), cap("Payment-1", "crash:lost"), {**REC, "expect": {"Payment-1.status": "failed"}, "applied": {"charge": 0}}]},
    {"name": "cancel only when created", "steps": [REG, pay("o1", 50), {"call": "cancel", "args": {"payment": "Payment-1"}, "expect": {"Payment-1.status": "cancelled"}}, cap("Payment-1", fails="bad_status"), pay("o2", 5), cap("Payment-2", "ok"), {"call": "cancel", "args": {"payment": "Payment-2"}, "fails": "bad_status"}]},
    {"name": "bad input", "steps": [{"call": "register", "args": {"email": "nobody"}, "fails": "bad_email"}, REG, {**REG, "fails": "email_taken"}, pay("o1", 0, fails="bad_amount"), pay("o1", 9, customer="Customer-7", fails="not_found"), out(0, fails="bad_amount")]},
    {"name": "same order, other customer", "steps": [REG, {"call": "register", "args": {"email": "b@x"}}, pay("o1", 50), pay("o1", 50, customer="Customer-2", fails="order_conflict")]},
    {"name": "refund in progress counts", "steps": [REG, pay("o1", 50), cap("Payment-1", "ok"), ref("Payment-1", 30, "unknown:applied", expect={"Refund-1.status": "sending"}), ref("Payment-1", 30, fails="too_much"), {"call": "refundable", "args": {"payment": "Payment-1"}, "returns": 20}, {**REC, "expect": {"Refund-1.status": "sent"}}]},
    {"name": "refund needs the money", "steps": [REG, pay("o1", 50), cap("Payment-1", "ok"), out(40, "ok"), ref("Payment-1", 20, fails="low_balance"), {"call": "balance", "args": {}, "returns": 10}, ref("Payment-1", 10, "ok", returns="Refund-1")]},
    {"name": "lost payout is settled", "steps": [REG, pay("o1", 50), cap("Payment-1", "ok"), out(40, "unknown:lost", expect={"Payout-1.status": "sending"}), out(40, fails="too_much"), {**REC, "expect": {"Payout-1.status": "rejected"}}, out(50, "ok", returns="Payout-2")]},
    {"name": "blocked customer keeps old order", "steps": [REG, pay("o1", 50), {"call": "block", "args": {"customer": "Customer-1"}}, pay("o1", 50, returns="Payment-1"), pay("o2", 50, fails="customer_blocked")]},
    {"name": "spent", "steps": [REG, pay("o1", 50), pay("o2", 20), cap("Payment-1", "ok"), ref("Payment-1", 10, "ok"), {"call": "spent", "args": {"customer": "Customer-1"}, "returns": 40}]},
]


def names(*skip):
    return [s for s in KEPT if s["name"] not in skip]


def rules(amount="amount", repay="repay", percent=100):
    def total(v: View, effect: str) -> int:
        return sum(c["amount"] for c in v.calls(effect))

    return {
        "charged at most once": lambda v: all(len(v.calls("charge", payment=p["id"])) <= 1 for p in v.rows("Payment")),
        "charged the right amount": lambda v: all(c["amount"] == v.t["Payment"][c["payment"]][amount] for c in v.calls("charge")),
        "captured means charged": lambda v: all(v.calls("charge", payment=p["id"]) for p in v.rows("Payment") if p["status"] == "captured"),
        "failed means not charged": lambda v: not any(v.calls("charge", payment=p["id"]) for p in v.rows("Payment") if p["status"] in ("failed", "cancelled")),
        "one payment per order": lambda v: len({p["order"] for p in v.rows("Payment")}) == len(v.t["Payment"]),
        "refunds within payment": lambda v: all(
            sum(c["amount"] for c in v.calls(repay) if v.t["Refund"][c["refund"]]["payment"] == p["id"]) <= p[amount] * percent // 100
            for p in v.rows("Payment")
        ),
        "money in covers money out": lambda v: total(v, "transfer") + total(v, repay) <= total(v, "charge"),
    }


EXPLORE = {
    "seed": [{"call": "register", "args": {"email": "a@x"}}, {"call": "create_payment", "args": {"customer": "Customer-1", "order": "o1", "amount": 5}}],
    "samples": {"email": ["b@x"], "order": ["o1", "o2"], "amount": [2, 5], "reason": ["r"], "limit": [6, 0]},
    "bounds": {"depth": 4},
}

RETRY = lambda *effects, **more: {"call": "retry", "args": {"payment": "Payment-1"}, "effects": list(effects), **more}  # noqa: E731
LOST = [REG, pay("o1", 50), cap("Payment-1", "unknown:lost")]
TOOK = [REG, pay("o1", 50), cap("Payment-1", "unknown:applied")]

TASKS = [
    Task(
        "retry", "payments", "new behaviour",
        """Support staff need to finish a payment whose charge was interrupted, without waiting for `reconcile`.

Add an operation `retry(payment)`:

- It applies only to a payment in status `capturing`; otherwise it fails with `bad_status`.
- If the provider has already taken the money for this payment, the payment becomes `captured` and nothing is charged again.
- Otherwise the payment's amount is charged now, and the result is handled the way `capture` handles it.
- It returns nothing.

A customer must never be charged twice for one payment, whatever else is going on at the same time.""",
        new=[
            {"name": "charges when nothing was taken", "steps": [*LOST, RETRY("ok", expect={"Payment-1.status": "captured"}, applied={"charge": 1}), RETRY(fails="bad_status")]},
            {"name": "does not charge again", "steps": [*TOOK, RETRY(expect={"Payment-1.status": "captured"}, applied={"charge": 1})]},
            {"name": "declined", "steps": [*LOST, RETRY("declined", expect={"Payment-1.status": "failed"}, applied={"charge": 0})]},
            {"name": "lost twice", "steps": [*LOST, RETRY("unknown:applied", expect={"Payment-1.status": "capturing"}), RETRY(expect={"Payment-1.status": "captured"}, applied={"charge": 1})]},
            {"name": "crash in retry", "steps": [*LOST, RETRY("crash:applied"), {**REC, "expect": {"Payment-1.status": "captured"}, "applied": {"charge": 1}}]},
            {"name": "only when capturing", "steps": [REG, pay("o1", 50), RETRY(fails="bad_status"), cap("Payment-1", "declined"), RETRY(fails="bad_status")]},
        ],
        kept=KEPT, rules=rules(), explore=EXPLORE, needs=("retry",),
    ),
    Task(
        "limit", "payments", "business rule",
        """Customers get a spending limit.

- `Customer` gets a field `limit` (a whole number), 1000 for new customers.
- A new operation `set_limit(customer, limit)` changes it. A negative limit fails with `bad_amount`.
- A customer's commitment is the total of their payments that are created, capturing or captured, minus everything refunded or being refunded on them.
- `create_payment` fails with `over_limit` if the new payment would take the customer's commitment above their limit. Check this after all the checks that exist now. Asking again for an existing order still returns the same payment, whatever the limit.
- Lowering a limit does not touch existing payments, and `capture` does not look at the limit.
- Add a function `commitment(customer)` that returns the commitment.""",
        new=[
            {"name": "limit applies", "steps": [REG, pay("o1", 600), pay("o2", 401, fails="over_limit"), pay("o2", 400, returns="Payment-2"), pay("o1", 600, returns="Payment-1"), {"call": "commitment", "args": {"customer": "Customer-1"}, "returns": 1000}]},
            {"name": "set_limit", "steps": [REG, {"call": "set_limit", "args": {"customer": "Customer-1", "limit": -1}, "fails": "bad_amount"}, {"call": "set_limit", "args": {"customer": "Customer-1", "limit": 0}, "expect": {"Customer-1.limit": 0}}, pay("o1", 1, fails="over_limit")]},
            {"name": "lowering keeps payments", "steps": [REG, pay("o1", 600), {"call": "set_limit", "args": {"customer": "Customer-1", "limit": 100}}, cap("Payment-1", "ok", expect={"Payment-1.status": "captured"}), pay("o1", 600, returns="Payment-1")]},
            {"name": "failed and cancelled free the limit", "steps": [REG, pay("o1", 600), cap("Payment-1", "declined"), pay("o2", 900, returns="Payment-2"), {"call": "cancel", "args": {"payment": "Payment-2"}}, pay("o3", 1000, returns="Payment-3")]},
            {"name": "refunds free the limit", "steps": [REG, pay("o1", 1000), cap("Payment-1", "ok"), pay("o2", 300, fails="over_limit"), ref("Payment-1", 300, "unknown:applied"), pay("o2", 300, returns="Payment-2"), {"call": "commitment", "args": {"customer": "Customer-1"}, "returns": 1000}]},
            {"name": "capturing counts", "steps": [REG, pay("o1", 600), cap("Payment-1", "unknown:lost"), pay("o2", 401, fails="over_limit")]},
            {"name": "blocked comes first", "steps": [REG, {"call": "block", "args": {"customer": "Customer-1"}}, pay("o1", 2000, fails="customer_blocked")]},
            {"name": "limits are per customer", "steps": [REG, {"call": "register", "args": {"email": "b@x"}}, pay("o1", 1000), pay("o2", 1000, customer="Customer-2", returns="Payment-2")]},
        ],
        kept=KEPT, rules=rules(), explore=EXPLORE, needs=("set_limit", "commitment"),
    ),
    Task(
        "declined", "payments", "bug fix",
        """Bug report from support: "The bank declined a refund of 30 on a payment of 50. We corrected the customer's account number and tried to refund 30 again straight away, and got `too_much`. The next morning, after the nightly `reconcile`, it worked."

Find the cause and fix it. If the same mistake was made elsewhere in the program, fix it there too. Nothing else should change.""",
        new=[
            {"name": "declined refund can be repeated", "steps": [REG, pay("o1", 50), cap("Payment-1", "ok"), ref("Payment-1", 30, "declined", expect={"Refund-1.status": "rejected"}), ref("Payment-1", 30, "ok", returns="Refund-2")]},
            {"name": "declined payout can be repeated", "steps": [REG, pay("o1", 50), cap("Payment-1", "ok"), out(50, "declined", expect={"Payout-1.status": "rejected"}), out(50, "ok", returns="Payout-2")]},
        ],
        kept=KEPT, rules=rules(), explore=EXPLORE,
        plant={
            "python": [("app.py", '        r.status = "sent"\n    elif outcome == "declined":\n        r.status = "rejected"\n', '        r.status = "sent"\n'),
                       ("app.py", '        o.status = "sent"\n    elif outcome == "declined":\n        o.status = "rejected"\n', '        o.status = "sent"\n')],
            "ifl": [("program.ifl", "      r.status = sent\n    }\n    declined {\n      r.status = rejected\n    }", "      r.status = sent\n    }\n    declined { }"),
                    ("program.ifl", "      o.status = sent\n    }\n    declined {\n      o.status = rejected\n    }", "      o.status = sent\n    }\n    declined { }")],
        },
    ),
    Task(
        "goodwill", "payments", "changed rule",
        """The shop has decided to allow goodwill: refunds on a payment may now add up to 10% more than was paid (rounded down to a whole amount). For a payment of 55 that is 60 in total.

This deliberately changes an existing rule. Change the program and every rule or function that states the old limit, so that they say what is true now. Everything else stays: a refund still needs the money to be there (`low_balance`), and refunds in progress still count.""",
        new=[
            {"name": "ten percent more", "steps": [REG, pay("o1", 55), pay("o2", 100), cap("Payment-1", "ok"), cap("Payment-2", "ok"), {"call": "refundable", "args": {"payment": "Payment-1"}, "returns": 60}, ref("Payment-1", 61, fails="too_much"), ref("Payment-1", 60, "ok", returns="Refund-1"), ref("Payment-1", 1, fails="too_much")]},
            {"name": "in progress counts", "steps": [REG, pay("o1", 55), pay("o2", 100), cap("Payment-1", "ok"), cap("Payment-2", "ok"), ref("Payment-1", 40, "unknown:applied"), {"call": "refundable", "args": {"payment": "Payment-1"}, "returns": 20}, ref("Payment-1", 21, fails="too_much"), ref("Payment-1", 20, "ok")]},
            {"name": "money must be there", "steps": [REG, pay("o1", 100), cap("Payment-1", "ok"), ref("Payment-1", 110, fails="low_balance"), ref("Payment-1", 100, "ok"), {"call": "balance", "args": {}, "returns": 0}]},
        ],
        kept=[
            *names("refund in progress counts"),
            {"name": "refund in progress counts", "steps": [REG, pay("o1", 50), cap("Payment-1", "ok"), ref("Payment-1", 30, "unknown:applied", expect={"Refund-1.status": "sending"}), ref("Payment-1", 30, fails="too_much"), {**REC, "expect": {"Refund-1.status": "sent"}}]},
        ],
        rules=rules(percent=110), explore={**EXPLORE, "samples": {**EXPLORE["samples"], "amount": [2, 10, 11]}},
    ),
]
