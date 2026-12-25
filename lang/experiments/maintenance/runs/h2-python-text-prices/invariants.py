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
        p.stock + sum(line.qty for line in db.all("Line") if line.product == p and line.order.status == "shipped")
        == p.bought
        for p in db.all("Product")
    ),
    "price_fixed_at_confirmation": lambda db: all(
        line.price > 0 if line.order.status in ("confirmed", "shipping", "shipped") else line.price == 0
        for line in db.all("Line")
        if line.order.status != "cancelled"
    ),
    "one_line_per_product": lambda db: all(
        len(db.all("Line", lambda b: b.order == a.order and b.product == a.product)) == 1 for a in db.all("Line")
    ),
}
