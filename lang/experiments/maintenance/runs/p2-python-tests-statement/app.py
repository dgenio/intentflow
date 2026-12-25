"""A statement of totals per category, read from text lines."""

import re

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}

AMOUNT = re.compile(r"-?[0-9]+")


def statement(db, source: "text"):
    totals = {}
    line_no = 0
    for line in source.split("\n"):
        line_no += 1
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 3 or not AMOUNT.fullmatch(parts[2]):
            return {"totals": [], "bad_line": line_no}
        category = parts[1]
        totals[category] = totals.get(category, 0) + int(parts[2])
    ordered = sorted(totals.items(), key=lambda kv: (kv[1], kv[0]))
    return {
        "totals": [{"category": c, "amount": a} for c, a in ordered],
        "bad_line": None,
    }


OPERATIONS = []
FUNCTIONS = [statement]
