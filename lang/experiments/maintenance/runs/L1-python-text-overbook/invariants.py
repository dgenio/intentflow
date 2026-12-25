"""Rules that must hold at every point someone outside could observe."""

from app import being_shipped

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
    # More may be reserved than there is, but the shelf is real: it is never negative,
    # and it holds everything that is being shipped.
    "shelf_never_negative": lambda db: all(p.stock >= 0 for p in db.all("Product")),
    "shipping_goods_on_shelf": lambda db: all(being_shipped(db, p) <= p.stock for p in db.all("Product")),
    "extra_never_negative": lambda db: all(p.extra >= 0 for p in db.all("Product")),
    "stock_adds_up": lambda db: all(
        p.stock + sum(line.qty for line in db.all("Line") if line.product == p and line.order.status == "shipped")
        == p.bought
        for p in db.all("Product")
    ),
    "one_line_per_product": lambda db: all(
        len(db.all("Line", lambda b: b.order == a.order and b.product == a.product)) == 1 for a in db.all("Line")
    ),
}
