"""Eight more programs from nothing, written after the language changes that the first eight led to."""

from __future__ import annotations

import random

from probe_tasks import Bad, make

R = random.Random(11)


def changes(old, new):
    n, m = len(old), len(new)
    best = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best[i][j] = best[i + 1][j + 1] + 1 if old[i] == new[j] else max(best[i + 1][j], best[i][j + 1])
    out, i, j = [], 0, 0
    while i < n or j < m:
        if i < n and j < m and old[i] == new[j]:
            out.append("  " + old[i]); i += 1; j += 1
        elif i < n and (j == m or best[i + 1][j] >= best[i][j + 1]):
            out.append("- " + old[i]); i += 1
        else:
            out.append("+ " + new[j]); j += 1
    return out


def life(grid, steps):
    for _ in range(steps):
        alive = {(r, c) for r, row in enumerate(grid) for c, x in enumerate(row) if x == "#"}
        near = lambda r, c: sum((r + y, c + x) in alive for y in (-1, 0, 1) for x in (-1, 0, 1) if y or x)
        grid = ["".join("#" if near(r, c) == 3 or (near(r, c) == 2 and (r, c) in alive) else "." for c in range(len(row))) for r, row in enumerate(grid)]
    return grid


def outline(lines):
    out, counts, depth = [], [], -1
    for line in lines:
        spaces = len(line) - len(line.lstrip(" "))
        if spaces % 2 or spaces // 2 > depth + 1:
            raise Bad("bad_indent")
        depth = spaces // 2
        counts = counts[: depth + 1] if len(counts) > depth else counts + [0]
        counts[depth] += 1
        out.append(".".join(map(str, counts)) + " " + line[spaces:])
    return out


def assign(jobs, workers):
    if workers < 1:
        raise Bad("no_workers")
    ends, names = [0] * workers, [[] for _ in range(workers)]
    for job in sorted(jobs, key=lambda j: (-j["minutes"], j["name"])):
        k = min(range(workers), key=lambda w: (ends[w], w))
        ends[k] += job["minutes"]; names[k].append(job["name"])
    return [{"jobs": n, "ends": e} for n, e in zip(names, ends)]


def statement(source):
    totals = {}
    for number, line in enumerate(source.split("\n"), 1):
        if not line.strip():
            continue
        parts = line.split()
        ok = len(parts) == 3 and parts[2].lstrip("-").isdigit() and parts[2].count("-") <= 1
        if not ok:
            return {"totals": [], "bad_line": number}
        totals[parts[1]] = totals.get(parts[1], 0) + int(parts[2])
    return {"totals": [{"category": c, "amount": a} for c, a in sorted(totals.items(), key=lambda p: (p[1], p[0]))], "bad_line": None}


def columns(rows):
    width = max((len(r) for r in rows), default=0)
    full = [r + [""] * (width - len(r)) for r in rows]
    numeric = [any(r[c] for r in full) and all(r[c] == "" or r[c].isdigit() for r in full) for c in range(width)]
    size = [max(len(r[c]) for r in full) for c in range(width)]
    return [" | ".join(r[c].rjust(size[c]) if numeric[c] else r[c].ljust(size[c]) for c in range(width)) for r in full]


def unpack(source):
    out, i = "", 0

    def part(i, depth):
        out = ""
        while i < len(source):
            if source[i] == "]":
                if depth == 0:
                    raise Bad("bad_input")
                return out, i + 1
            j = i
            while j < len(source) and source[j].isdigit():
                j += 1
            if j > i:
                if j == len(source) or source[j] != "[":
                    raise Bad("bad_input")
                inner, k = part(j + 1, depth + 1)
                out += inner * int(source[i:j]); i = k
            elif source[i] == "[":
                raise Bad("bad_input")
            else:
                out += source[i]; i += 1
        if depth:
            raise Bad("bad_input")
        return out, i

    return part(0, 0)[0]


def ranking(matches):
    t = {}
    for m in matches:
        for a, b, x, y in ((m["home"], m["away"], m["home_goals"], m["away_goals"]), (m["away"], m["home"], m["away_goals"], m["home_goals"])):
            r = t.setdefault(a, [0, 0, 0])
            r[0] += 3 if x > y else 1 if x == y else 0
            r[1] += x - y; r[2] += x
    order = sorted(t, key=lambda n: (-t[n][0], -t[n][1], -t[n][2], n))
    out, place = [], 0
    for i, n in enumerate(order):
        if i == 0 or t[n] != t[order[i - 1]]:
            place = i + 1
        out.append(f"{place}. {n} {t[n][0]}")
    return out


def lines(k):
    return [R.choice("abcd") for _ in range(k)]


def nested(d):
    s = ""
    for _ in range(R.randint(1, 3)):
        s += R.choice("xyz") if d == 0 or R.random() < 0.5 else f"{R.randint(0, 12)}[{nested(d - 1)}]"
    return s


def indent():
    out, d = [], 0
    for i in range(R.randint(1, 8)):
        d = 0 if i == 0 else R.randint(0, d + 1)
        out.append("  " * d + R.choice(["plan", "build it", "test"]))
    return out


TASKS = [
    make("changes", """Write a function `changes(old: [text], new: [text]) -> [text]` that shows how to turn the lines `old` into `new`.

Each result line starts with `"  "` (kept), `"- "` (removed) or `"+ "` (added), followed by the line. As many lines as possible are kept. Work from the top: if the next old and new line are equal, keep it. Otherwise remove the old line, unless adding the new line allows strictly more lines to be kept from there on.""",
         changes, [{"old": ["a", "b", "c"], "new": ["a", "c", "d"]}], [{"old": [], "new": []}, {"old": ["a"], "new": []}, {"old": [], "new": ["a"]}, *[{"old": lines(R.randint(0, 7)), "new": lines(R.randint(0, 7))} for _ in range(25)]]),
    make("life", """Write a function `life(grid: [text], steps: int) -> [text]` that plays the Game of Life.

`#` is a live cell and `.` a dead one; everything outside the grid is dead. In each step, all at once, a live cell with 2 or 3 live neighbours (of 8) stays alive, a dead cell with exactly 3 becomes alive, and every other cell is dead. Return the grid after `steps` steps. All rows have the same length.""",
         life, [{"grid": [".....", "..#..", "..#..", "..#..", "....."], "steps": 1}], [{"grid": [], "steps": 3}, {"grid": ["#"], "steps": 0}, *[{"grid": ["".join(R.choice("#..") for _ in range(w)) for _ in range(R.randint(1, 6))], "steps": R.randint(0, 5)} for w in [R.randint(1, 7) for _ in range(15)]]]),
    make("outline", """Write a function `outline(lines: [text]) -> [text]` that numbers an indented list.

Two spaces of indentation are one level. `["a", "  b", "  c", "d"]` becomes `["1 a", "1.1 b", "1.2 c", "2 d"]`. Numbering starts again under each new parent. A line may be at most one level deeper than the line before it, and the first line is not indented; otherwise, or when the number of leading spaces is odd, fail with `bad_indent`.""",
         outline, [{"lines": ["a", "  b", "  c", "d", "  e"]}, {"lines": ["a", "    b"]}], [{"lines": []}, {"lines": ["  a"]}, {"lines": ["a", " b"]}, {"lines": ["a", "  b", "    c", "    d", "  e", "    f", "g", "  h"]}, *[{"lines": indent()} for _ in range(20)]]),
    make("assign", """Write a function `assign(jobs: [Job], workers: int) -> [Plan]`, where `Job` is a record `{ name: text, minutes: int }` and `Plan` is a record `{ jobs: [text], ends: int }`. (In Python, records are dictionaries.)

Give out the jobs one by one, longest first, equally long ones alphabetically. Each goes to the worker who would be free earliest; among equals, to the one with the lowest number. The result has one plan per worker, in order: the names of the jobs in the order given out, and the minute at which the worker is done. With fewer than one worker, fail with `no_workers`.""",
         assign, [{"jobs": [{"name": "wash", "minutes": 30}, {"name": "cook", "minutes": 45}, {"name": "shop", "minutes": 20}], "workers": 2}], [{"jobs": [], "workers": 0}, {"jobs": [], "workers": 2}, *[{"jobs": [{"name": R.choice("abcdef") + str(i), "minutes": R.choice([5, 10, 15, 40])} for i in range(R.randint(0, 9))], "workers": R.randint(1, 4)} for _ in range(20)]]),
    make("statement", """Write a function `statement(source: text) -> Report`, where `Report` is a record `{ totals: [Total], bad_line: int? }` and `Total` is a record `{ category: text, amount: int }`. (In Python, records are dictionaries.)

Each line of `source` is `date category amount`, separated by any white space, for example `2026-01-03 food -1250`. The amount is a whole number, possibly with one `-` in front. Skip lines that are empty or only white space. If a line does not have exactly three parts or its amount is not a whole number, return no totals and the number of the first such line in `bad_line` (counting from 1, with skipped lines counted). Otherwise `bad_line` is `none`, and `totals` holds the sum per category, smallest amount first, equal amounts alphabetically.""",
         statement, [{"source": "2026-01-03 food -1250\n2026-01-04 pay 90000\n2026-01-04 food -300"}, {"source": "2026-01-03 food\n"}], [{"source": s} for s in ["", "\n\n", "a b 1\n\nc d x", "a b 1 2", "a  b\t5\n  c b 6 ", "a b -", "a b --3", "a b +3", "a x 3\na y 3\na a 3", "a x 5\na x -5\na z -1", "a b 1.5"]]
         + [{"source": "\n".join(f"d {R.choice(['food', 'rent', 'fun'])} {R.randint(-50, 50)}" for _ in range(R.randint(1, 9)))} for _ in range(12)]),
    make("columns", """Write a function `columns(rows: [[text]]) -> [text]` that lays out a table as text.

Rows may be short; missing cells are empty. Every column is as wide as its longest cell, and columns are joined with `" | "`. Cells are padded with spaces: on the left in number columns, on the right in the others. A number column has at least one cell that is not empty, and all its cells are either empty or consist of digits only. Trailing spaces are kept.""",
         columns, [{"rows": [["tea", "3"], ["coffee", "12"]]}], [{"rows": []}, {"rows": [[]]}, {"rows": [["a"], ["b", "c"]]}, {"rows": [["1", ""], ["", ""]]}, {"rows": [["-1", "5"], ["22", "x"]]}, *[{"rows": [[R.choice(["", "7", "42", "abc", "x", "1000"]) for _ in range(R.randint(0, 4))] for _ in range(R.randint(1, 5))]} for _ in range(20)]]),
    make("unpack", """Write a function `unpack(source: text) -> text`.

`3[ab]` stands for `ababab`: a whole number followed by a part in square brackets that is repeated that many times. Parts may contain further repetitions: `2[a3[b]]c` is `abbbabbbc`. Zero repetitions give nothing. All other characters stand for themselves. Digits may only appear as a number directly in front of `[`. Fail with `bad_input` for digits elsewhere, a `[` without a number, or brackets that do not match.""",
         unpack, [{"source": "2[a3[b]]c"}, {"source": "3[a"}], [{"source": s} for s in ["", "abc", "0[a]b", "10[x]", "1[]", "a]", "[a]", "3a", "3", "2[3]", "2[a]]", "2[a][b]", "2[2[2[z]]]", " 2[ ]", "2[a]3[b]", "2[1[", "02[k]"]] + [{"source": nested(3)} for _ in range(15)]),
    make("ranking", """Write a function `ranking(matches: [Match]) -> [text]`, where `Match` is a record `{ home: text, away: text, home_goals: int, away_goals: int }`. (In Python, records are dictionaries.)

A win gives 3 points, a draw 1 each. Teams are ordered by points, then goal difference, then goals scored (all: most first), then alphabetically. Return one line per team: place, name and points, like `1. ajax 7`. Teams with equal points, goal difference and goals scored share a place, and the places after them are skipped: 1, 2, 2, 4.""",
         ranking, [{"matches": [{"home": "ajax", "away": "psv", "home_goals": 2, "away_goals": 1}, {"home": "nec", "away": "ajax", "home_goals": 0, "away_goals": 0}]}], [{"matches": []}, *[{"matches": [{"home": a, "away": b, "home_goals": R.randint(0, 3), "away_goals": R.randint(0, 3)} for a, b in (R.sample(["ajax", "psv", "nec", "az", "pec"], 2) for _ in range(R.randint(1, 8)))]} for _ in range(20)]]),
]
