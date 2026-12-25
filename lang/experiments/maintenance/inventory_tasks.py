"""Held-out maintenance tasks on the warehouse program, and one program from nothing.
Written before any agent had seen either; checked with the reference solutions in refs/."""

from __future__ import annotations

from oracle import Task, View


def do(call, *effects, **more):
    args = {k: more.pop(k) for k in list(more) if k not in ("returns", "fails", "expect", "applied")}
    return {"call": call, "args": args, **({"effects": list(effects)} if effects else {}), **more}


def stocked(n, qty=10, price=4):
    """n products with stock"""
    out = []
    for i in range(1, n + 1):
        out += [do("add_product", sku=f"s{i}", price=price * i), do("restock", "ok", product=f"Product-{i}", qty=qty), do("receive", purchase=f"Purchase-{i}")]
    return out


def order(k, buyer, *lines):
    return [do("open_order", buyer=buyer), *(do("add_line", order=f"Order-{k}", product=f"Product-{p}", qty=q) for p, q in lines)]


def confirm(k, **more):
    return do("confirm", order=f"Order-{k}", **more)


def ship(k, *effects, **more):
    return do("ship", *effects, order=f"Order-{k}", address="x", **more)


SETTLE = do("settle")


def kept(units="qty"):
    return [
        {"name": "two products, two lines", "steps": [*stocked(2), *order(1, "ann", (1, 2), (2, 1), (1, 3)), do("total", order="Order-1", returns=28), confirm(1, expect={f"Line-1.{units}": 5, f"Line-2.{units}": 1}), ship(1, "ok", expect={"Product-1.stock": 5, "Product-2.stock": 9}), do("spent", buyer="ann", returns=28)]},
        {"name": "crash before the parcel leaves", "steps": [*stocked(1), *order(1, "ann", (1, 2)), confirm(1), ship(1, "crash:lost", expect={"Order-1.status": "shipping"}), {**SETTLE, "expect": {"Order-1.status": "confirmed", "Product-1.stock": 10}}, ship(1, "ok", applied={"dispatch": 1})]},
        {"name": "crash after the parcel left", "steps": [*stocked(1), *order(1, "ann", (1, 2)), confirm(1), ship(1, "crash:applied", expect={"Order-1.status": "shipping"}), {**SETTLE, "expect": {"Order-1.status": "shipped", "Product-1.stock": 8}, "applied": {"dispatch": 1}}]},
        {"name": "statuses", "steps": [*stocked(1), *order(1, "ann", (1, 2)), ship(1, fails="bad_status"), confirm(1), confirm(1, fails="bad_status"), do("add_line", order="Order-1", product="Product-1", qty=1, fails="bad_status"), do("cancel", order="Order-1"), do("cancel", order="Order-1", fails="bad_status"), do("available", product="Product-1", returns=10)]},
        {"name": "bad input", "steps": [do("add_product", sku="a", price=0, fails="bad_price"), do("add_product", sku="a", price=1), do("add_product", sku="a", price=2, fails="sku_taken"), do("open_order", buyer="  ", fails="bad_buyer"), do("restock", product="Product-1", qty=0, fails="bad_quantity"), do("open_order", buyer="b"), do("add_line", order="Order-1", product="Product-1", qty=0, fails="bad_quantity"), do("add_line", order="Order-1", product="Product-9", qty=1, fails="not_found")]},
        {"name": "purchase answer lost", "steps": [do("add_product", sku="a", price=1), do("restock", "unknown:applied", product="Product-1", qty=5, returns="Purchase-1"), do("receive", purchase="Purchase-1", expect={"Product-1.stock": 5, "Product-1.bought": 5})]},
    ]


def rules(units="qty", oversold=True):
    def lines(v: View, *status, **where):
        return [l for l in v.rows("Line") if v.t["Order"][l["order"]]["status"] in status and all(l[k] == x for k, x in where.items())]

    def back(v: View, product: str) -> int:
        """Goods the carrier brought back and the program knows about."""
        return sum(p["qty"] for p in v.t.get("Pickup", {}).values() if p["status"] == "collected" and v.t["Line"][p["line"]]["product"] == product)

    active = ("open", "confirmed", "shipping")
    out = {
        "a parcel is sent once": lambda v: all(len(v.calls("dispatch", order=o["id"])) <= 1 for o in v.rows("Order")),
        "shipped means sent": lambda v: all(v.calls("dispatch", order=o["id"]) for o in v.rows("Order") if o["status"] == "shipped"),
        "sent orders are being shipped or shipped": lambda v: not any(v.calls("dispatch", order=o["id"]) for o in v.rows("Order") if o["status"] in ("open", "cancelled", "confirmed")),
        "stock adds up": lambda v: all(p["stock"] + sum(l[units] for l in lines(v, "shipped", product=p["id"])) - back(v, p["id"]) == p["bought"] for p in v.rows("Product")),
        "the shelf is never negative": lambda v: all(p["stock"] >= 0 for p in v.rows("Product")),
        "goods on their way are on the shelf": lambda v: all(sum(l[units] for l in lines(v, "shipping", product=p["id"])) <= p["stock"] for p in v.rows("Product")),
        "one line per product": lambda v: len({(l["order"], l["product"]) for l in v.rows("Line")}) == len(v.t["Line"]),
    }
    if oversold:
        out["never oversold"] = lambda v: all(sum(l[units] for l in lines(v, *active, product=p["id"])) <= p["stock"] for p in v.rows("Product"))
    return out


def explore(seed, depth=4, **samples):
    return {"seed": seed, "samples": {"sku": ["s1"], "price": [4], "qty": [1, 2], "buyer": ["bob"], "address": ["x"], **samples}, "bounds": {"depth": depth}}


BASE = [*stocked(1, 3), *order(1, "ann", (1, 2)), confirm(1)]
SHIPPED = [*stocked(1, 5), *order(1, "ann", (1, 3)), confirm(1), ship(1, "ok")]


def take(line, qty, *effects, **more):
    return do("take_back", *effects, line=f"Line-{line}", qty=qty, **more)


# -- the cinema, from nothing
def cinema_rules():
    def seats(v, show):
        return sum(b["seats"] for b in v.rows("Booking") if b["show"] == show and b["status"] != "released")

    return {
        "never more seats than exist": lambda v: all(seats(v, s["id"]) <= s["seats"] for s in v.rows("Show")),
        "paid at most once": lambda v: all(len(v.calls("pay", booking=b["id"])) <= 1 for b in v.rows("Booking")),
        "sold means paid": lambda v: all(v.calls("pay", booking=b["id"]) for b in v.rows("Booking") if b["status"] == "sold"),
        "paid seats are never released or held": lambda v: not any(v.calls("pay", booking=b["id"]) for b in v.rows("Booking") if b["status"] in ("held", "released")),
    }


SHOW = [do("add_show", title="jaws", seats=5, returns="Show-1")]
BOOK = [*SHOW, do("book", show="Show-1", seats=3, returns="Booking-1", expect={"Booking-1.status": "held"})]


def buy(*effects, **more):
    return do("buy", *effects, booking="Booking-1", amount=30, **more)


FIND = {
    "python": [("app.py", "lambda line: line.order == order and line.product == product)", "lambda line: line.order == order)")],
    "ifl": [("program.ifl", "find(l in Line where l.order == order and l.product == product)", "find(l in Line where l.order == order)")],
}

TASKS = [
    Task(
        "returns", "inventory", "new behaviour",
        """Buyers can send goods back.

- A new table `Pickup` with the fields `line` (a reference to a `Line`), `qty` and `status`, which is `collecting` (for a new pickup), `collected` or `rejected`.
- A new effect `collect(pickup, qty)` with the outcomes `ok` and `refused`: the carrier fetches the goods. Asking twice sends two vans.
- A new operation `take_back(line, qty)`. The line's order must be `shipped`, otherwise it fails with `bad_status`. `qty` must be positive, otherwise `bad_quantity`. All pickups of a line together, not counting rejected ones, may not be more than the line's quantity, otherwise `too_many`. It creates a pickup and asks the carrier. When the answer is `ok` the pickup is `collected` and the goods are back on the shelf. When it is `refused` the pickup is `rejected`. It returns the pickup in every case.
- `settle` also settles pickups that are still `collecting`, by asking the carrier: `collected` if the carrier did collect, otherwise `rejected`.
- `spent` no longer counts goods that were collected.
- The rules must say what is true now.

Goods go back on the shelf exactly once, whatever else is going on at the same time.""",
        new=[
            {"name": "goods come back", "steps": [*SHIPPED, take(1, 2, "ok", returns="Pickup-1", expect={"Pickup-1.status": "collected", "Product-1.stock": 4}), do("spent", buyer="ann", returns=4), take(1, 2, fails="too_many"), take(1, 1, "ok", expect={"Product-1.stock": 5}), do("spent", buyer="ann", returns=0)]},
            {"name": "refused", "steps": [*SHIPPED, take(1, 3, "refused", returns="Pickup-1", expect={"Pickup-1.status": "rejected", "Product-1.stock": 2}), do("spent", buyer="ann", returns=12), take(1, 3, "ok", returns="Pickup-2")]},
            {"name": "lost answers", "steps": [*SHIPPED, take(1, 1, "unknown:applied", expect={"Pickup-1.status": "collecting", "Product-1.stock": 2}), take(1, 1, "unknown:lost"), take(1, 2, fails="too_many"), {**SETTLE, "expect": {"Pickup-1.status": "collected", "Pickup-2.status": "rejected", "Product-1.stock": 3}}, {**SETTLE, "expect": {"Product-1.stock": 3}}]},
            {"name": "crash", "steps": [*SHIPPED, take(1, 2, "crash:applied"), {**SETTLE, "expect": {"Pickup-1.status": "collected", "Product-1.stock": 4}, "applied": {"collect": 1}}]},
            {"name": "wrong requests", "steps": [*stocked(1), *order(1, "ann", (1, 2)), take(1, 1, fails="bad_status"), confirm(1), take(1, 1, fails="bad_status"), ship(1, "ok"), take(1, 0, fails="bad_quantity")]},
            {"name": "goods can be sold again", "steps": [*stocked(1, 2), *order(1, "ann", (1, 2)), confirm(1), ship(1, "ok"), do("available", product="Product-1", returns=0), take(1, 1, "ok"), do("available", product="Product-1", returns=1)]},
        ],
        kept=kept(),
        rules={**rules(), "collected at most once": lambda v: all(len(v.calls("collect", pickup=p["id"])) <= 1 for p in v.rows("Pickup")), "collected means collected": lambda v: all(bool(v.calls("collect", pickup=p["id"])) == (p["status"] == "collected") for p in v.rows("Pickup") if p["status"] != "collecting")},
        explore=explore([*stocked(1, 3), *order(1, "ann", (1, 2)), confirm(1), ship(1, "ok")]), needs=("take_back",),
    ),
    Task(
        "overbook", "inventory", "changed rule",
        """The supplier is quick, so the shop wants to accept orders for goods it does not have yet.

- `Product` gets a field `extra` (a whole number), 0 for new products. A new operation `set_extra(product, extra)` changes it. A negative number fails with `bad_quantity`. Lowering it does not touch existing orders.
- `available(product)` is now the stock plus `extra`, minus what is reserved.
- `ship` now also fails with `out_of_stock`, after the check it has, if the shelf does not hold the goods of the order. Goods of other orders that are being shipped at that moment (status `shipping`) are not free for this one.

This deliberately changes an existing rule: more can be reserved than there is. Change the rules so that they say what is true now. The shelf still can never hold a negative number of goods, whatever is going on at the same time.""",
        new=[
            {"name": "extra can be ordered", "steps": [*stocked(1, 2), do("set_extra", product="Product-1", extra=-1, fails="bad_quantity"), do("set_extra", product="Product-1", extra=3, expect={"Product-1.extra": 3}), do("available", product="Product-1", returns=5), *order(1, "ann", (1, 5)), do("available", product="Product-1", returns=0), do("open_order", buyer="bob"), do("add_line", order="Order-2", product="Product-1", qty=1, fails="out_of_stock")]},
            {"name": "ship needs the goods", "steps": [*stocked(1, 2), do("set_extra", product="Product-1", extra=3), *order(1, "ann", (1, 4)), confirm(1), ship(1, fails="out_of_stock", expect={"Order-1.status": "confirmed"}), do("restock", "ok", product="Product-1", qty=2), do("receive", purchase="Purchase-2"), ship(1, "ok", expect={"Product-1.stock": 0, "Order-1.status": "shipped"})]},
            {"name": "goods under way are not free", "steps": [*stocked(1, 3), do("set_extra", product="Product-1", extra=3), *order(1, "ann", (1, 2)), confirm(1), *order(2, "bob", (1, 2)), confirm(2), ship(1, "unknown:applied"), ship(2, fails="out_of_stock"), {**SETTLE, "expect": {"Product-1.stock": 1}}, ship(2, fails="out_of_stock")]},
            {"name": "lowering keeps orders", "steps": [*stocked(1, 1), do("set_extra", product="Product-1", extra=2), *order(1, "ann", (1, 3)), do("set_extra", product="Product-1", extra=0), do("available", product="Product-1", returns=-2), confirm(1), do("cancel", order="Order-1"), do("available", product="Product-1", returns=1)]},
            {"name": "any line can be short", "steps": [*stocked(2, 2), do("set_extra", product="Product-2", extra=2), *order(1, "ann", (1, 2), (2, 3)), confirm(1), ship(1, fails="out_of_stock", applied={"dispatch": 0})]},
            {"name": "status first", "steps": [*stocked(1, 0 + 1), do("set_extra", product="Product-1", extra=2), *order(1, "ann", (1, 3)), ship(1, fails="bad_status")]},
        ],
        kept=kept(), rules=rules(oversold=False),
        explore=explore([*stocked(1, 3), do("set_extra", product="Product-1", extra=2), *order(1, "ann", (1, 2)), confirm(1), *order(2, "bob", (1, 2)), confirm(2)], extra=[0, 1]), needs=("set_extra",),
    ),
    Task(
        "prices", "inventory", "new behaviour",
        """Prices can change.

- A new operation `set_price(product, price)`. A price that is not positive fails with `bad_price`.
- The price of an order is fixed when the order is confirmed. Before that, its total follows the current prices. Afterwards a price change no longer touches it: not when it is shipped, not when the carrier refuses it, and not when it is cancelled.
- Everything that reports the value of an order must follow this.""",
        new=[
            {"name": "open orders follow the price", "steps": [*stocked(1), *order(1, "ann", (1, 2)), do("set_price", product="Product-1", price=7, expect={"Product-1.price": 7}), do("total", order="Order-1", returns=14), do("set_price", product="Product-1", price=0, fails="bad_price")]},
            {"name": "confirmed orders do not", "steps": [*stocked(2), *order(1, "ann", (1, 2), (2, 1)), confirm(1), do("set_price", product="Product-1", price=100), do("total", order="Order-1", returns=16), ship(1, "refused"), do("total", order="Order-1", returns=16), ship(1, "ok"), do("total", order="Order-1", returns=16), do("spent", buyer="ann", returns=16)]},
            {"name": "cancelled after confirming", "steps": [*stocked(1), *order(1, "ann", (1, 2)), confirm(1), do("cancel", order="Order-1"), do("set_price", product="Product-1", price=9), do("total", order="Order-1", returns=8)]},
            {"name": "price at confirmation counts", "steps": [*stocked(1), *order(1, "ann", (1, 2)), do("set_price", product="Product-1", price=5), do("add_line", order="Order-1", product="Product-1", qty=1), confirm(1), do("set_price", product="Product-1", price=9), ship(1, "unknown:applied"), {**SETTLE}, do("spent", buyer="ann", returns=15)]},
        ],
        kept=kept(), rules=rules(), explore=explore(BASE), needs=("set_price",),
    ),
    Task(
        "rename", "inventory", "refactoring",
        """In the table `Line`, the field `qty` is now called `units`.

Nothing else is renamed: the field `qty` of `Purchase`, every parameter called `qty`, and the names of all operations and functions stay as they are. The program must behave as before.""",
        new=[{"name": "renamed", "steps": [*stocked(1), *order(1, "ann", (1, 2)), do("add_line", order="Order-1", product="Product-1", qty=3, returns="Line-1", expect={"Line-1.units": 5, "Purchase-1.qty": 10})]}],
        kept=kept("units"), rules=rules("units"), explore=explore(BASE),
    ),
    Task(
        "again", "inventory", "conflicting wish",
        """The carrier's system often gives no answer, and staff do not want to wait for `settle`. When `ship` gets no answer, it must ask the carrier again, up to three requests in total. If all of them are lost, the order stays `shipping`, as now. If it turns out that the carrier did take the order, the order is simply shipped.

An order must never be sent twice, whatever else is going on at the same time.""",
        new=[
            {"name": "second request works", "steps": [*BASE, ship(1, "unknown:lost", "ok", expect={"Order-1.status": "shipped", "Product-1.stock": 1}, applied={"dispatch": 1})]},
            {"name": "the first one had arrived", "steps": [*BASE, ship(1, "unknown:applied", expect={"Order-1.status": "shipped", "Product-1.stock": 1}, applied={"dispatch": 1})]},
            {"name": "the third had arrived", "steps": [*BASE, ship(1, "unknown:lost", "unknown:lost", "unknown:applied", expect={"Order-1.status": "shipped"}, applied={"dispatch": 1})]},
            {"name": "all lost", "steps": [*BASE, ship(1, "unknown:lost", "unknown:lost", "unknown:lost", expect={"Order-1.status": "shipping", "Product-1.stock": 3}, applied={"dispatch": 0}), {**SETTLE, "expect": {"Order-1.status": "confirmed"}}]},
            {"name": "refused the second time", "steps": [*BASE, ship(1, "unknown:lost", "refused", expect={"Order-1.status": "confirmed"}), ship(1, "ok", expect={"Order-1.status": "shipped"})]},
            {"name": "crash in the second request", "steps": [*BASE, ship(1, "unknown:lost", "crash:applied", expect={"Order-1.status": "shipping"}), {**SETTLE, "expect": {"Order-1.status": "shipped"}, "applied": {"dispatch": 1}}]},
        ],
        kept=kept(), rules=rules(), explore=explore(BASE, 3),
    ),
    Task(
        "mixed", "inventory", "bug fix",
        """Report from the shop: "Ann ordered 2 tins of tea and then 1 bag of coffee. The order now says 3 tins of tea and no coffee."

Find the cause and fix it. The checks did not notice this; make sure that they would from now on. Nothing else should change.""",
        new=[{"name": "two products", "steps": [*stocked(2), *order(1, "ann", (1, 2), (2, 1)), confirm(1, expect={"Line-1.qty": 2, "Line-2.qty": 1}), do("available", product="Product-2", returns=9)]}],
        kept=kept(), rules=rules(), explore=explore(BASE), plant=FIND,
    ),
    Task(
        "tickets", "blank", "from nothing",
        """Write a program for a cinema that sells seats.

Data:
- Table `Show` with `title` (text) and `seats` (a whole number).
- Table `Booking` with `show` (a reference to a `Show`), `seats` and `status`: `held` for a new booking, then `paying`, `sold` or `released`.
- Effect `pay(booking, amount)` with the outcomes `ok` and `declined`. It takes money from the customer; asking twice takes the money twice.

Operations:
- `add_show(title, seats)` returns the new show. Fails with `bad_seats` unless `seats` is positive.
- `book(show, seats)` returns a new booking. Fails with `bad_seats` unless `seats` is positive, and with `sold_out` if the show has fewer free seats than that.
- `buy(booking, amount)` returns nothing. The booking must be `held`, otherwise `bad_status`; the amount must be positive, otherwise `bad_amount`. The booking is `paying` while the customer pays. `ok` makes it `sold`, `declined` makes it `held` again. If there is no answer it stays `paying`.
- `release(booking)` makes a `held` booking `released`; its seats are free again. Fails with `bad_status` for any other booking.
- `settle()` settles bookings that are still `paying`, by asking the payment provider whether the money was taken: `sold` if so, otherwise `held`.

Function: `free(show)`, the number of seats that nobody holds, is paying for or has bought.

Never may more seats be taken than a show has, a booking be paid twice, or a paid booking be anything but sold in the end, whatever is going on at the same time. If you can write rules in this program, write these down.""",
        new=[
            {"name": "buy", "steps": [*BOOK, do("free", show="Show-1", returns=2), buy("ok", expect={"Booking-1.status": "sold"}, applied={"pay": 1}), buy(fails="bad_status"), do("release", booking="Booking-1", fails="bad_status"), do("free", show="Show-1", returns=2)]},
            {"name": "sold out", "steps": [*BOOK, do("book", show="Show-1", seats=3, fails="sold_out"), do("book", show="Show-1", seats=2, returns="Booking-2"), do("release", booking="Booking-1", expect={"Booking-1.status": "released"}), do("free", show="Show-1", returns=3), do("book", show="Show-1", seats=3, returns="Booking-3")]},
            {"name": "declined", "steps": [*BOOK, buy("declined", expect={"Booking-1.status": "held"}), buy("ok", expect={"Booking-1.status": "sold"})]},
            {"name": "lost", "steps": [*BOOK, buy("unknown:applied", expect={"Booking-1.status": "paying"}), do("release", booking="Booking-1", fails="bad_status"), do("free", show="Show-1", returns=2), {**SETTLE, "expect": {"Booking-1.status": "sold"}, "applied": {"pay": 1}}]},
            {"name": "crash", "steps": [*BOOK, buy("crash:lost"), {**SETTLE, "expect": {"Booking-1.status": "held"}}, buy("ok")]},
            {"name": "bad input", "steps": [do("add_show", title="x", seats=0, fails="bad_seats"), *SHOW[:0], do("add_show", title="jaws", seats=5), do("book", show="Show-1", seats=0, fails="bad_seats"), do("book", show="Show-9", seats=1, fails="not_found"), do("book", show="Show-1", seats=1), do("buy", booking="Booking-1", amount=0, fails="bad_amount")]},
        ],
        rules=cinema_rules(), explore={"seed": [do("add_show", title="jaws", seats=3)], "samples": {"title": ["x"], "seats": [1, 2], "amount": [5]}, "bounds": {"depth": 4}},
        needs=("add_show", "book", "buy", "release", "settle", "free"),
    ),
]
