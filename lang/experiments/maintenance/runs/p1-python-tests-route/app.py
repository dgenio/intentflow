"""Shortest path on a grid map."""

from collections import deque

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def route(db, grid: "[text]") -> "int?":
    starts = []
    ends = []
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            if ch == "S":
                starts.append((r, c))
            elif ch == "E":
                ends.append((r, c))
    if not starts:
        raise Fail("no_start")
    start = starts[0]
    goals = set(ends)
    if not goals:
        return None

    dist = {start: 0}
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        if (r, c) in goals:
            return dist[(r, c)]
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if nr < 0 or nr >= len(grid):
                continue
            if nc < 0 or nc >= len(grid[nr]):
                continue
            if grid[nr][nc] == "#":
                continue
            if (nr, nc) in dist:
                continue
            dist[(nr, nc)] = dist[(r, c)] + 1
            queue.append((nr, nc))
    return None


OPERATIONS = []
FUNCTIONS = [route]
