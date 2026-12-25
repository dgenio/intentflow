"""Conway's Game of Life on a text grid."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def life(db, grid: "[text]", steps: "int"):
    rows = list(grid)
    height = len(rows)
    width = len(rows[0]) if height else 0
    live = {(r, c) for r in range(height) for c in range(width) if rows[r][c] == "#"}
    for _ in range(steps):
        nxt = set()
        for r in range(-1, height + 1):
            for c in range(-1, width + 1):
                n = sum(
                    (r + dr, c + dc) in live
                    for dr in (-1, 0, 1)
                    for dc in (-1, 0, 1)
                    if (dr, dc) != (0, 0)
                )
                alive = (r, c) in live
                if n == 3 or (alive and n == 2):
                    nxt.add((r, c))
        live = {(r, c) for (r, c) in nxt if 0 <= r < height and 0 <= c < width}
    return ["".join("#" if (r, c) in live else "." for c in range(width)) for r in range(height)]


OPERATIONS = []
FUNCTIONS = [life]
