"""Rules that must hold at every point someone outside could observe."""

from app import reserved

INVARIANTS = {
    "shipped_at_most_once": lambda db: all(
        len(db.applied("dispatch", lambda c: c.order == o)) <= 1 for o in db.all("Order")
    ),
    "shipped_means_dispatched": lambda db: all(
        db.applied("dispatch", lambda c: c.order == o) for o in db.all("Order") if o.status == "shipped"
    ),
    "dispatched_is_never_cancelled": lambda db: all(
        not db.applied("dispatch", lambda c: c.order == o)
        for o in db.all("Order")
        if o.status in ("open", "cancelled")
    ),
    "never_oversold": lambda db: all(reserved(db, p) <= p.stock for p in db.all("Product")),
    "stock_adds_up": lambda db: all(
        p.stock
        + sum(line.qty for line in db.all("Line") if line.product == p and line.order.status == "shipped")
        - sum(k.qty for k in db.all("Pickup") if k.status == "collected" and k.line.product == p)
        == p.bought
        for p in db.all("Product")
    ),
    "one_line_per_product": lambda db: all(
        len(db.all("Line", lambda b: b.order == a.order and b.product == a.product)) == 1 for a in db.all("Line")
    ),
    "returns_within_line": lambda db: all(
        sum(k.qty for k in db.all("Pickup") if k.line == line and k.status != "rejected") <= line.qty
        for line in db.all("Line")
    ),
    "collected_at_most_once": lambda db: all(
        len(db.applied("collect", lambda c: c.pickup == k)) <= 1 for k in db.all("Pickup")
    ),
    "collected_means_collected": lambda db: all(
        db.applied("collect", lambda c: c.pickup == k) for k in db.all("Pickup") if k.status == "collected"
    ),
    "rejected_was_never_collected": lambda db: all(
        not db.applied("collect", lambda c: c.pickup == k) for k in db.all("Pickup") if k.status == "rejected"
    ),
}
