"""Warehouse: orders reserve stock, get shipped, and the shelf is refilled."""

from host import Fail

ENUMS = {
    "OrderStatus": ("open", "confirmed", "shipping", "shipped", "cancelled"),
    "PickupStatus": ("collecting", "collected", "rejected"),
}

# table -> field -> type, or (type, default)
TABLES = {
    # `stock` is what is on the shelf; `bought` is everything that ever arrived.
    "Product": {"sku": "text", "price": "int", "stock": ("int", 0), "bought": ("int", 0)},
    "Order": {"buyer": "text", "status": ("OrderStatus", "open")},
    # One product in an order. Its quantity is reserved until the order is shipped or cancelled.
    "Line": {"order": "ref Order", "product": "ref Product", "qty": "int"},
    # Goods asked for from the supplier.
    "Purchase": {"product": "ref Product", "qty": "int", "arrived": ("bool", False)},
    # Goods a buyer sends back from a shipped line. `collected` goods are back on the shelf.
    "Pickup": {"line": "ref Line", "qty": "int", "status": ("PickupStatus", "collecting")},
}

# (table, field) -> allowed changes
FLOWS = {
    ("Order", "status"): [
        ("open", "confirmed"),
        ("open", "cancelled"),
        ("confirmed", "shipping"),
        ("confirmed", "cancelled"),
        ("shipping", "shipped"),
        ("shipping", "confirmed"),
    ],
    ("Pickup", "status"): [
        ("collecting", "collected"),
        ("collecting", "rejected"),
    ],
}

# effect -> (parameters, outcomes). Any effect can also end as "unknown".
EFFECTS = {
    # Hands an order to the carrier. Asking twice sends two parcels.
    "dispatch": ({"order": "ref Order", "address": "text"}, ("ok", "refused")),
    # Asks the supplier for goods. Asking twice buys twice.
    "buy": ({"purchase": "ref Purchase", "qty": "int"}, ("ok", "refused")),
    # The carrier fetches goods from a buyer. Asking twice sends two vans.
    "collect": ({"pickup": "ref Pickup", "qty": "int"}, ("ok", "refused")),
}


def reserved(db, product: "ref Product"):
    """Reserved by orders that are not finished."""
    return sum(
        line.qty
        for line in db.all("Line")
        if line.product == product and line.order.status in ("open", "confirmed", "shipping")
    )


def available(db, product: "ref Product"):
    return product.stock - reserved(db, product)


def total(db, order: "ref Order"):
    return sum(line.qty * line.product.price for line in db.all("Line") if line.order == order)


def kept(db, line: "ref Line"):
    """Quantity of a line the buyer keeps: what was shipped, less what was collected back."""
    return line.qty - sum(p.qty for p in db.all("Pickup", lambda p: p.line == line and p.status == "collected"))


def spent(db, buyer: "text"):
    """Everything a buyer has kept so far, in money."""
    return sum(
        kept(db, line) * line.product.price
        for o in db.all("Order", lambda o: o.buyer == buyer and o.status == "shipped")
        for line in db.all("Line", lambda line: line.order == o)
    )


def add_product(db, sku: "text", price: "int"):
    if price <= 0:
        raise Fail("bad_price")
    if db.find("Product", lambda p: p.sku == sku):
        raise Fail("sku_taken")
    return db.insert("Product", sku=sku, price=price)


def open_order(db, buyer: "text"):
    if not buyer.strip():
        raise Fail("bad_buyer")
    return db.insert("Order", buyer=buyer)


def add_line(db, order: "ref Order", product: "ref Product", qty: "int"):
    """Adds to an open order. A product appears in an order once; adding it again raises its quantity."""
    if order.status != "open":
        raise Fail("bad_status")
    if qty <= 0:
        raise Fail("bad_quantity")
    if qty > available(db, product):
        raise Fail("out_of_stock")
    existing = db.find("Line", lambda line: line.order == order and line.product == product)
    if existing:
        existing.qty += qty
        return existing
    return db.insert("Line", order=order, product=product, qty=qty)


def confirm(db, order: "ref Order"):
    if order.status != "open":
        raise Fail("bad_status")
    if not db.find("Line", lambda line: line.order == order):
        raise Fail("empty_order")
    order.status = "confirmed"


def cancel(db, order: "ref Order"):
    if order.status not in ("open", "confirmed"):
        raise Fail("bad_status")
    order.status = "cancelled"


def finish(db, order):
    """Takes the goods of an order off the shelf."""
    order.status = "shipped"
    for line in db.all("Line", lambda line: line.order == order):
        line.product.stock -= line.qty


def ship(db, order: "ref Order", address: "text"):
    if order.status != "confirmed":
        raise Fail("bad_status")
    # Recorded before the parcel leaves, so that nobody can send a second one.
    order.status = "shipping"
    outcome = db.perform("dispatch", order=order, address=address)
    if outcome == "ok" and order.status == "shipping":
        finish(db, order)
    elif outcome == "refused" and order.status == "shipping":
        order.status = "confirmed"


def restock(db, product: "ref Product", qty: "int"):
    if qty <= 0:
        raise Fail("bad_quantity")
    b = db.insert("Purchase", product=product, qty=qty)
    outcome = db.perform("buy", purchase=b, qty=qty)
    if outcome == "refused":
        raise Fail("supplier_refused")
    return b


def receive(db, purchase: "ref Purchase"):
    """The goods of a purchase have arrived."""
    if purchase.arrived:
        raise Fail("already_received")
    if not db.applied("buy", lambda c: c.purchase == purchase):
        raise Fail("never_bought")
    purchase.arrived = True
    purchase.product.stock += purchase.qty
    purchase.product.bought += purchase.qty


def back_on_shelf(db, pickup: "ref Pickup"):
    """The goods of a pickup are collected: they go back on the shelf. Done once per pickup."""
    pickup.status = "collected"
    pickup.line.product.stock += pickup.qty


def take_back(db, line: "ref Line", qty: "int"):
    """A buyer sends goods back from a shipped line. Returns the pickup."""
    if line.order.status != "shipped":
        raise Fail("bad_status")
    if qty <= 0:
        raise Fail("bad_quantity")
    sent_back = sum(p.qty for p in db.all("Pickup", lambda p: p.line == line and p.status != "rejected"))
    if sent_back + qty > line.qty:
        raise Fail("too_many")
    # Recorded before the carrier is asked, so that settle can find it if the answer is lost.
    pickup = db.insert("Pickup", line=line, qty=qty)
    outcome = db.perform("collect", pickup=pickup, qty=qty)
    # Only if settle has not already decided this pickup in the meantime.
    if outcome == "ok" and pickup.status == "collecting":
        back_on_shelf(db, pickup)
    elif outcome == "refused" and pickup.status == "collecting":
        pickup.status = "rejected"
    return pickup


def settle(db):
    """Settles orders whose dispatch was interrupted, and pickups whose collection was interrupted, by asking the carrier."""
    for o in db.all("Order", lambda o: o.status == "shipping"):
        if db.applied("dispatch", lambda c: c.order == o):
            finish(db, o)
        else:
            o.status = "confirmed"
    for p in db.all("Pickup", lambda p: p.status == "collecting"):
        if db.applied("collect", lambda c: c.pickup == p):
            back_on_shelf(db, p)
        else:
            p.status = "rejected"


OPERATIONS = [add_product, open_order, add_line, confirm, cancel, ship, restock, receive, take_back, settle]
FUNCTIONS = [reserved, available, total, kept, spent]
