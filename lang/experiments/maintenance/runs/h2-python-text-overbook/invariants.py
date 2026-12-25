"""Rules that must hold at every point someone outside could observe."""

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
    # Orders may reserve more than the shelf holds (`extra`, and lowering it later), so reservations are not bounded by stock.
    "stock_never_negative": lambda db: all(p.stock >= 0 for p in db.all("Product")),
    # Goods of orders being shipped are always on the shelf.
    "shipping_is_on_shelf": lambda db: all(
        p.stock >= sum(line.qty for line in db.all("Line") if line.product == p and line.order.status == "shipping")
        for p in db.all("Product")
    ),
    "stock_adds_up": lambda db: all(
        p.stock + sum(line.qty for line in db.all("Line") if line.product == p and line.order.status == "shipped")
        == p.bought
        for p in db.all("Product")
    ),
    "one_line_per_product": lambda db: all(
        len(db.all("Line", lambda b: b.order == a.order and b.product == a.product)) == 1 for a in db.all("Line")
    ),
}
