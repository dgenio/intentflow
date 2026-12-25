"""An empty program."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}

DIGITS = "0123456789"


def columns(db, rows: "[[text]]"):
    width = max((len(row) for row in rows), default=0)
    grid = [[row[i] if i < len(row) else "" for i in range(width)] for row in rows]
    numeric = []
    widths = []
    for i in range(width):
        cells = [line[i] for line in grid]
        # A number column has at least one non-empty cell, and every cell is empty or all digits.
        is_number = any(cells) and all(c == "" or all(ch in DIGITS for ch in c) for c in cells)
        numeric.append(is_number)
        widths.append(max((len(c) for c in cells), default=0))
    lines = []
    for line in grid:
        parts = []
        for i, cell in enumerate(line):
            if numeric[i]:
                parts.append(cell.rjust(widths[i]))
            else:
                parts.append(cell.ljust(widths[i]))
        lines.append(" | ".join(parts))
    return lines


OPERATIONS = []
FUNCTIONS = [columns]
