"""Reference solutions, as replacements in the base programs. They show that every held-out task can be
solved in both languages, including its own rules, and that the hidden checks accept a correct answer."""

FINISH_IFL = """      if order.status == shipping {
        call finish(order: order)
      }"""

REFS = {
    "returns": {
        "ifl": [("program.ifl", a, b) for a, b in [
            ("# Hands an order", """enum PickupStatus { collecting, collected, rejected }

table Pickup {
  line: ref Line
  qty: int
  status: PickupStatus = collecting
  flow status: collecting -> collected | rejected
}

effect collect(pickup: ref Pickup, qty: int) -> ok | refused

fn returned(line: ref Line) -> int {
  return sum(p.qty for p in Pickup where p.line == line and p.status == collected)
}

internal operation put_back(pickup: ref Pickup) {
  pickup.status = collected
  pickup.line.product.stock += pickup.qty
}

operation take_back(line: ref Line, qty: int) -> ref Pickup can collect {
  require line.order.status == shipped else bad_status
  require qty > 0 else bad_quantity
  require qty + sum(p.qty for p in Pickup where p.line == line and p.status != rejected) <= line.qty else too_many
  let p = insert Pickup { line: line, qty: qty }
  perform collect(pickup: p, qty: qty) {
    ok {
      if p.status == collecting {
        call put_back(pickup: p)
      }
    }
    refused {
      if p.status == collecting {
        p.status = rejected
      }
    }
    unknown { }
  }
  return p
}

# Hands an order"""),
            ("sum(total(o) for o in Order where o.buyer == buyer and o.status == shipped)", "sum((l.qty - returned(l)) * l.product.price for l in Line where l.order.buyer == buyer and l.order.status == shipped)"),
            ("      o.status = confirmed\n    }\n  }\n}", """      o.status = confirmed
    }
  }
  for p in Pickup where p.status == collecting {
    if any(c in collect where c.pickup == p) {
      call put_back(pickup: p)
    } else {
      p.status = rejected
    }
  }
}"""),
            ("sum(l.qty for l in Line where l.product == p and l.order.status == shipped) == p.bought", "sum(l.qty - returned(l) for l in Line where l.product == p and l.order.status == shipped) == p.bought"),
        ]],
        "python": [
            ("app.py", '    # Goods asked for', '    "Pickup": {"line": "ref Line", "qty": "int", "status": ("PickupStatus", "collecting")},\n    # Goods asked for'),
            ("app.py", '"shipped", "cancelled")}', '"shipped", "cancelled"), "PickupStatus": ("collecting", "collected", "rejected")}'),
            ("app.py", '    # Asks the supplier', '    "collect": ({"pickup": "ref Pickup", "qty": "int"}, ("ok", "refused")),\n    # Asks the supplier'),
            ("app.py", 'return sum(total(db, o) for o in db.all("Order") if o.buyer == buyer and o.status == "shipped")', 'return sum((l.qty - returned(db, l)) * l.product.price for l in db.all("Line") if l.order.buyer == buyer and l.order.status == "shipped")'),
            ("app.py", '            o.status = "confirmed"\n\n', '            o.status = "confirmed"\n    for p in db.all("Pickup", lambda p: p.status == "collecting"):\n        if db.applied("collect", lambda c: c.pickup == p):\n            put_back(db, p)\n        else:\n            p.status = "rejected"\n\n'),
            ("app.py", 'def add_product(', '''def returned(db, line):
    return sum(p.qty for p in db.all("Pickup") if p.line == line and p.status == "collected")


def put_back(db, pickup):
    pickup.status = "collected"
    pickup.line.product.stock += pickup.qty


def take_back(db, line: "ref Line", qty: "int"):
    if line.order.status != "shipped":
        raise Fail("bad_status")
    if qty <= 0:
        raise Fail("bad_quantity")
    if qty + sum(p.qty for p in db.all("Pickup") if p.line == line and p.status != "rejected") > line.qty:
        raise Fail("too_many")
    p = db.insert("Pickup", line=line, qty=qty)
    outcome = db.perform("collect", pickup=p, qty=qty)
    if outcome == "ok" and p.status == "collecting":
        put_back(db, p)
    elif outcome == "refused" and p.status == "collecting":
        p.status = "rejected"
    return p


def add_product('''),
            ("app.py", "receive, settle]", "receive, settle, take_back]"),
            ("invariants.py", "from app import reserved", "from app import reserved, returned"),
            ("invariants.py", 'sum(line.qty for line in db.all("Line") if line.product == p and line.order.status == "shipped")', 'sum(line.qty - returned(db, line) for line in db.all("Line") if line.product == p and line.order.status == "shipped")'),
        ],
    },
    "overbook": {
        "ifl": [("program.ifl", a, b) for a, b in [
            ("  bought: int = 0\n", "  bought: int = 0\n  extra: int = 0\n"),
            ("return product.stock - reserved(product)", "return product.stock + product.extra - reserved(product)"),
            ("# Reserved by orders", """fn leaving(product: ref Product) -> int {
  return sum(l.qty for l in Line where l.product == product and l.order.status == shipping)
}

operation set_extra(product: ref Product, extra: int) {
  require extra >= 0 else bad_quantity
  product.extra = extra
}

# Reserved by orders"""),
            ("  # Recorded before", "  require all(l in Line where l.order == order: l.qty <= l.product.stock - leaving(l.product)) else out_of_stock\n  # Recorded before"),
            ("invariant never_oversold: all p in Product: reserved(p) <= p.stock", "invariant goods_are_there: all p in Product: leaving(p) <= p.stock"),
        ]],
        "python": [
            ("app.py", '"bought": ("int", 0)', '"bought": ("int", 0), "extra": ("int", 0)'),
            ("app.py", "return product.stock - reserved(db, product)", "return product.stock + product.extra - reserved(db, product)"),
            ("app.py", "def add_product(", '''def leaving(db, product):
    return sum(l.qty for l in db.all("Line") if l.product == product and l.order.status == "shipping")


def set_extra(db, product: "ref Product", extra: "int"):
    if extra < 0:
        raise Fail("bad_quantity")
    product.extra = extra


def add_product('''),
            ("app.py", "    # Recorded before", '''    if any(l.qty > l.product.stock - leaving(db, l.product) for l in db.all("Line") if l.order == order):
        raise Fail("out_of_stock")
    # Recorded before'''),
            ("app.py", "receive, settle]", "receive, settle, set_extra]"),
            ("invariants.py", "from app import reserved", "from app import leaving"),
            ("invariants.py", '"never_oversold": lambda db: all(reserved(db, p) <= p.stock', '"goods_are_there": lambda db: all(leaving(db, p) <= p.stock'),
        ],
    },
    "prices": {
        "ifl": [("program.ifl", a, b) for a, b in [
            ("  product: ref Product\n  qty: int\n}\n\n# Goods asked", "  product: ref Product\n  qty: int\n  price: int? = none\n}\n\n# Goods asked"),
            ("sum(l.qty * l.product.price for l", "sum(l.qty * (l.price ?? l.product.price) for l"),
            ("  order.status = confirmed\n}", "  for l in Line where l.order == order {\n    l.price = l.product.price\n  }\n  order.status = confirmed\n}"),
            ("operation open_order", "operation set_price(product: ref Product, price: int) {\n  require price > 0 else bad_price\n  product.price = price\n}\n\noperation open_order"),
        ]],
        "python": [
            ("app.py", '"product": "ref Product", "qty": "int"},\n    # Goods', '"product": "ref Product", "qty": "int", "price": ("int?", None)},\n    # Goods'),
            ("app.py", "line.qty * line.product.price for", "line.qty * (line.price or line.product.price) for"),
            ("app.py", '        raise Fail("empty_order")\n', '        raise Fail("empty_order")\n    for line in db.all("Line", lambda line: line.order == order):\n        line.price = line.product.price\n'),
            ("app.py", "def open_order(", 'def set_price(db, product: "ref Product", price: "int"):\n    if price <= 0:\n        raise Fail("bad_price")\n    product.price = price\n\n\ndef open_order('),
            ("app.py", "receive, settle]", "receive, settle, set_price]"),
        ],
    },
    "again": {
        "ifl": [("program.ifl", "    unknown { }\n  }\n}\n\noperation restock", """    unknown { }
  }
  for i in range(0, 2) {
    if order.status == shipping {
      if any(c in dispatch where c.order == order) {
        call finish(order: order)
      } else {
        perform dispatch(order: order, address: address) {
          ok {
            if order.status == shipping {
              call finish(order: order)
            }
          }
          refused {
            if order.status == shipping {
              order.status = confirmed
            }
          }
          unknown { }
        }
      }
    }
  }
  if order.status == shipping and any(c in dispatch where c.order == order) {
    call finish(order: order)
  }
}

operation restock""")],
        "python": [("app.py", """    outcome = db.perform("dispatch", order=order, address=address)
    if outcome == "ok" and order.status == "shipping":
        finish(db, order)
    elif outcome == "refused" and order.status == "shipping":
        order.status = "confirmed"
""", """    for _ in range(3):
        outcome = db.perform("dispatch", order=order, address=address)
        if order.status != "shipping":
            return
        if outcome == "refused":
            order.status = "confirmed"
            return
        if db.applied("dispatch", lambda c: c.order == order):
            finish(db, order)
            return
""")],
    },
    "mixed": {"ifl": [(f, b, a) for f, a, b in [("program.ifl", "find(l in Line where l.order == order and l.product == product)", "find(l in Line where l.order == order)")]],
              "python": [("app.py", "lambda line: line.order == order)\n    if existing", "lambda line: line.order == order and line.product == product)\n    if existing")]},
}
