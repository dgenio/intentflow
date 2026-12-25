"""Payments: customers pay for orders, get refunds, and the shop is paid out."""

from host import Fail

ENUMS = {
    "PaymentStatus": ("created", "capturing", "captured", "failed", "cancelled"),
    "TransferStatus": ("sending", "sent", "rejected"),
}

# table -> field -> type, or (type, default)
TABLES = {
    "Customer": {"email": "text", "blocked": ("bool", False)},
    # A customer's payment for one order.
    "Payment": {
        "customer": "ref Customer",
        "order": "text",
        "amount": "int",
        "status": ("PaymentStatus", "created"),
    },
    # Money going back to a customer.
    "Refund": {
        "payment": "ref Payment",
        "amount": "int",
        "reason": "text",
        "status": ("TransferStatus", "sending"),
    },
    # Money going to the shop's own bank account.
    "Payout": {"amount": "int", "status": ("TransferStatus", "sending")},
}

# (table, field) -> allowed changes
FLOWS = {
    ("Payment", "status"): [
        ("created", "capturing"),
        ("created", "cancelled"),
        ("capturing", "captured"),
        ("capturing", "failed"),
    ],
    ("Refund", "status"): [("sending", "sent"), ("sending", "rejected")],
    ("Payout", "status"): [("sending", "sent"), ("sending", "rejected")],
}

# effect -> (parameters, outcomes). Any effect can also end as "unknown".
EFFECTS = {
    # Takes money from the customer. The provider does not deduplicate requests.
    "charge": ({"payment": "ref Payment", "amount": "int"}, ("ok", "declined")),
    # Returns money to the customer. Not deduplicated either.
    "repay": ({"refund": "ref Refund", "amount": "int"}, ("ok", "declined")),
    # Sends money to the shop's bank. Not deduplicated either.
    "transfer": ({"payout": "ref Payout", "amount": "int"}, ("ok", "declined")),
}


def refunded(db, payment: "ref Payment"):
    """Refunded or being refunded."""
    return sum(r.amount for r in db.all("Refund") if r.payment == payment and r.status != "rejected")


def refundable(db, payment: "ref Payment"):
    return payment.amount - refunded(db, payment) if payment.status == "captured" else 0


def balance(db):
    """What the shop still holds: captured, minus refunds and payouts, sent or under way."""
    taken = sum(p.amount for p in db.all("Payment") if p.status == "captured")
    given_back = sum(refunded(db, p) for p in db.all("Payment"))
    paid_out = sum(o.amount for o in db.all("Payout") if o.status != "rejected")
    return taken - given_back - paid_out


def spent(db, customer: "ref Customer"):
    """What a customer has spent: captured payments minus refunds."""
    return sum(
        p.amount - refunded(db, p)
        for p in db.all("Payment")
        if p.customer == customer and p.status == "captured"
    )


def register(db, email: "text"):
    if "@" not in email:
        raise Fail("bad_email")
    if db.find("Customer", lambda c: c.email == email):
        raise Fail("email_taken")
    return db.insert("Customer", email=email)


def block(db, customer: "ref Customer"):
    customer.blocked = True


def create_payment(db, customer: "ref Customer", order: "text", amount: "int"):
    """Starts a payment. Asking again for the same order returns the same payment."""
    if amount <= 0:
        raise Fail("bad_amount")
    existing = db.find("Payment", lambda p: p.order == order)
    if existing:
        if existing.customer != customer or existing.amount != amount:
            raise Fail("order_conflict")
        return existing
    if customer.blocked:
        raise Fail("customer_blocked")
    return db.insert("Payment", customer=customer, order=order, amount=amount)


def cancel(db, payment: "ref Payment"):
    if payment.status != "created":
        raise Fail("bad_status")
    payment.status = "cancelled"


# Payments whose charge is waiting for an answer in this process. Entries are
# removed in a finally, so a crash leaves nothing behind that could block a retry.
_charging = []


def _charge(db, payment):
    _charging.append(payment)
    try:
        return db.perform("charge", payment=payment, amount=payment.amount)
    finally:
        _charging.remove(payment)


def capture(db, payment: "ref Payment"):
    if payment.status != "created":
        raise Fail("bad_status")
    if payment.customer.blocked:
        raise Fail("customer_blocked")
    # Recorded before the charge, so a crash or a second call cannot charge again.
    payment.status = "capturing"
    outcome = _charge(db, payment)
    if outcome == "ok":
        payment.status = "captured"
    elif outcome == "declined":
        payment.status = "failed"


def retry(db, payment: "ref Payment"):
    """Finishes a capturing payment: settles it if the provider already took the money, else charges it now."""
    if payment.status != "capturing":
        raise Fail("bad_status")
    if db.applied("charge", lambda c: c.payment == payment):
        payment.status = "captured"
        return
    # Another charge for this payment is still waiting for its answer; it may yet apply.
    if any(p == payment for p in _charging):
        raise Fail("in_progress")
    outcome = _charge(db, payment)
    if outcome == "ok":
        payment.status = "captured"
    elif outcome == "declined":
        payment.status = "failed"


def refund(db, payment: "ref Payment", amount: "int", reason: "text"):
    if amount <= 0:
        raise Fail("bad_amount")
    if amount > refundable(db, payment):
        raise Fail("too_much")
    if amount > balance(db):
        raise Fail("low_balance")
    r = db.insert("Refund", payment=payment, amount=amount, reason=reason)
    outcome = db.perform("repay", refund=r, amount=amount)
    if outcome == "ok":
        r.status = "sent"
    elif outcome == "declined":
        r.status = "rejected"
    return r


def pay_out(db, amount: "int"):
    if amount <= 0:
        raise Fail("bad_amount")
    if amount > balance(db):
        raise Fail("too_much")
    o = db.insert("Payout", amount=amount)
    outcome = db.perform("transfer", payout=o, amount=amount)
    if outcome == "ok":
        o.status = "sent"
    elif outcome == "declined":
        o.status = "rejected"
    return o


def reconcile(db):
    """Settles what was interrupted, by asking the providers what they applied."""
    for p in db.all("Payment", lambda p: p.status == "capturing"):
        charged = db.applied("charge", lambda c: c.payment == p)
        p.status = "captured" if charged else "failed"
    for r in db.all("Refund", lambda r: r.status == "sending"):
        repaid = db.applied("repay", lambda c: c.refund == r)
        r.status = "sent" if repaid else "rejected"
    for o in db.all("Payout", lambda o: o.status == "sending"):
        transferred = db.applied("transfer", lambda c: c.payout == o)
        o.status = "sent" if transferred else "rejected"


OPERATIONS = [register, block, create_payment, cancel, capture, retry, refund, pay_out, reconcile]
FUNCTIONS = [refunded, refundable, balance, spent]
