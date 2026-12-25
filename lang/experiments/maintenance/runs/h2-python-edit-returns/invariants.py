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
        + sum(
            line.qty - sum(q.qty for q in db.all("Pickup", lambda q: q.line == line and q.status == "collected"))
            for line in db.all("Line")
            if line.product == p and line.order.status == "shipped"
        )
        == p.bought
        for p in db.all("Product")
    ),
    "one_line_per_product": lambda db: all(
        len(db.all("Line", lambda b: b.order == a.order and b.product == a.product)) == 1 for a in db.all("Line")
    ),
    "pickups_within_line": lambda db: all(
        sum(p.qty for p in db.all("Pickup", lambda p: p.line == line and p.status != "rejected")) <= line.qty
        for line in db.all("Line")
    ),
    "collected_is_what_carrier_did": lambda db: all(
        len(db.applied("collect", lambda c: c.pickup == p)) == (1 if p.status == "collected" else 0)
        for p in db.all("Pickup")
        if p.status != "collecting"
    ),
}
