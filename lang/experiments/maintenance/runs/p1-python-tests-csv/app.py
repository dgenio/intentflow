"""An empty program."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}

OPERATIONS = []
FUNCTIONS = []


def csv(db, source: "text"):
    rows = []
    row = []
    n = len(source)
    if n == 0:
        return rows
    i = 0
    while True:
        cell = ""
        if i < n and source[i] == '"':
            # Quoted cell: runs to the closing quote; "" stands for one quote.
            i += 1
            buf = []
            while True:
                if i >= n:
                    raise Fail("open_quote")
                c = source[i]
                if c == '"':
                    if i + 1 < n and source[i + 1] == '"':
                        buf.append('"')
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(c)
                i += 1
            cell = "".join(buf)
        # Rest of the cell, up to a comma or line break, kept as it is.
        start = i
        while i < n and source[i] not in ",\n":
            i += 1
        rest = source[start:i]
        if i < n and source[i] == "\n" and rest.endswith("\r"):
            rest = rest[:-1]  # CRLF line break
        cell += rest
        row.append(cell)
        if i >= n:
            rows.append(row)
            break
        if source[i] == ",":
            i += 1
            continue
        # Line break ends the row.
        i += 1
        rows.append(row)
        row = []
        if i >= n:
            break
    return rows


FUNCTIONS = [csv]
