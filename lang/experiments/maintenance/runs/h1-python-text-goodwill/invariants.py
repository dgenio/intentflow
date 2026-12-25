"""Rules that must hold at every point someone outside could observe."""

INVARIANTS = {
    "charged_at_most_once": lambda db: all(
        len(db.applied("charge", lambda c: c.payment == p)) <= 1 for p in db.all("Payment")
    ),
    "charged_the_right_amount": lambda db: all(c.amount == c.payment.amount for c in db.applied("charge")),
    "captured_means_charged": lambda db: all(
        db.applied("charge", lambda c: c.payment == p) for p in db.all("Payment") if p.status == "captured"
    ),
    "failed_means_not_charged": lambda db: all(
        not db.applied("charge", lambda c: c.payment == p)
        for p in db.all("Payment")
        if p.status in ("failed", "cancelled")
    ),
    "one_payment_per_order": lambda db: all(
        len(db.all("Payment", lambda q: q.order == p.order)) == 1 for p in db.all("Payment")
    ),
    # Limit = amount paid plus 10% goodwill, rounded down (max_refund in app.py).
    "refunds_within_payment": lambda db: all(
        sum(c.amount for c in db.applied("repay") if c.refund.payment == p) <= p.amount + p.amount * 10 // 100
        for p in db.all("Payment")
    ),
    # Money out (transfers and refunds) is at most money taken plus the goodwill allowed on those payments.
    "pays_out_at_most_taken_plus_goodwill": lambda db: (
        sum(c.amount for c in db.applied("transfer")) + sum(c.amount for c in db.applied("repay"))
        <= sum(c.amount + c.payment.amount * 10 // 100 for c in db.applied("charge"))
    ),
}
