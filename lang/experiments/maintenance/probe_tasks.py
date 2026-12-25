"""Small programs written from nothing. Expected results come from the reference solutions below."""

from __future__ import annotations

import random
import re

from oracle import Task


class Bad(Exception):
    pass


def order_tasks(needs):
    done, out = set(), []
    todo = sorted(set(needs) | {d for v in needs.values() for d in v})
    while todo:
        ready = next((t for t in todo if all(d in done for d in needs.get(t, []))), None)
        if ready is None:
            raise Bad("cycle")
        out.append(ready); done.add(ready); todo.remove(ready)
    return out


def calculate(source):
    toks, i = [], 0
    while i < len(source):
        c = source[i]
        if c == " ":
            i += 1
        elif c.isdigit():
            j = i
            while j < len(source) and source[j].isdigit():
                j += 1
            toks.append(int(source[i:j])); i = j
        elif c in "+-*/()":
            toks.append(c); i += 1
        else:
            raise Bad("bad_input")
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def atom():
        nonlocal pos
        t = peek()
        pos += 1
        if isinstance(t, int):
            return t
        if t == "-":
            return -atom()
        if t == "(":
            v = add()
            if peek() != ")":
                raise Bad("bad_input")
            pos += 1
            return v
        raise Bad("bad_input")

    def mul():
        nonlocal pos
        v = atom()
        while peek() in ("*", "/"):
            op = peek(); pos += 1
            w = atom()
            if op == "/" and w == 0:
                raise Bad("division_by_zero")
            v = v * w if op == "*" else v // w
        return v

    def add():
        nonlocal pos
        v = mul()
        while peek() in ("+", "-"):
            op = peek(); pos += 1
            w = mul()
            v = v + w if op == "+" else v - w
        return v

    v = add()
    if pos != len(toks):
        raise Bad("bad_input")
    return v


def csv(source):
    rows, row, cell, quoted, i, started = [], [], "", False, 0, False
    while i < len(source):
        c = source[i]
        if quoted:
            if c == '"' and source[i + 1:i + 2] == '"':
                cell += '"'; i += 1
            elif c == '"':
                quoted = False
            else:
                cell += c
        elif c == '"' and cell == "":
            quoted = started = True
        elif c == ",":
            row.append(cell); cell = ""; started = True
        elif c == "\n":
            row.append(cell); rows.append(row); row, cell, started = [], "", False
        else:
            cell += c; started = True
        i += 1
    if quoted:
        raise Bad("open_quote")
    if started or cell or row:
        row.append(cell); rows.append(row)
    return rows


def wrap(source, width):
    out, line = [], ""
    for w in source.split():
        while len(w) > width:
            if line:
                out.append(line); line = ""
            out.append(w[:width]); w = w[width:]
        if not w:
            continue
        if line and len(line) + 1 + len(w) <= width:
            line += " " + w
        elif line:
            out.append(line); line = w
        else:
            line = w
    return out + ([line] if line else [])


def free_slots(busy, start, end, minutes):
    out, t = [], start
    for b in sorted(busy, key=lambda b: (b["start"], b["end"])):
        if b["end"] <= t or b["start"] >= end:
            continue
        if b["start"] - t >= minutes:
            out.append({"start": t, "end": b["start"]})
        t = max(t, b["end"])
    if end - t >= minutes:
        out.append({"start": t, "end": end})
    return out


def settle_debts(expenses):
    bal = {}
    for e in expenses:
        n = len(e["shared_by"])
        share, rest = divmod(e["amount"], n)
        bal[e["payer"]] = bal.get(e["payer"], 0) + e["amount"]
        for k, who in enumerate(e["shared_by"]):
            bal[who] = bal.get(who, 0) - share - (1 if k < rest else 0)
    out = []
    while any(bal.values()):
        debtor = min(bal, key=lambda p: (bal[p], p))
        creditor = min(bal, key=lambda p: (-bal[p], p))
        a = min(-bal[debtor], bal[creditor])
        out.append({"from_whom": debtor, "to_whom": creditor, "amount": a})
        bal[debtor] += a; bal[creditor] -= a
    return out


def route(grid):
    start = next(((r, c) for r, row in enumerate(grid) for c, x in enumerate(row) if x == "S"), None)
    if start is None:
        raise Bad("no_start")
    seen, front, steps = {start}, [start], 0
    while front:
        nxt = []
        for r, c in front:
            if grid[r][c] == "E":
                return steps
            for y, x in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= y < len(grid) and 0 <= x < len(grid[y]) and grid[y][x] != "#" and (y, x) not in seen:
                    seen.add((y, x)); nxt.append((y, x))
        front, steps = nxt, steps + 1
    return None


def render(template, values):
    out, i = "", 0
    while i < len(template):
        if template.startswith("{{", i):
            j = template.find("}}", i)
            if j < 0:
                raise Bad("open_tag")
            name, *filters = [p.strip() for p in template[i + 2:j].split("|")]
            if name not in values:
                raise Bad("unknown_name")
            v = values[name]
            for f in filters:
                if f == "upper": v = v.upper()
                elif f == "trim": v = v.strip()
                elif re.fullmatch(r"cut [0-9]+", f): v = v[: int(f[4:])]
                else: raise Bad("unknown_filter")
            out += v; i = j + 2
        else:
            out += template[i]; i += 1
    return out


def step(name, ref, **args):
    try:
        return {"call": name, "args": args, "returns": ref(**args)}
    except Bad as e:
        return {"call": name, "args": args, "fails": str(e)}


def make(name, text, ref, shown, hidden, fn=None):
    fn = fn or name
    shown_steps = [step(fn, ref, **a) for a in shown]
    return Task(
        name, "blank", "from nothing", text.strip() + "\n\nExamples are in `tests.json`.",
        new=[{"name": f"case {i}", "steps": [step(fn, ref, **a)]} for i, a in enumerate(hidden)],
        needs=(fn,), files={"tests.json": __import__("json").dumps([{"name": f"example {i + 1}", "steps": [s]} for i, s in enumerate(shown_steps)], indent=1)},
    )


R = random.Random(7)
letters = "abcdefgh"


def graph():
    names = list(letters[: R.randint(3, 8)])
    return {n: R.sample(names[:i], min(i, R.randint(0, 2))) if R.random() < 0.9 else R.sample(names, 1) for i, n in enumerate(names)}


def sums():
    ops = lambda d: str(R.randint(0, 40)) if d == 0 or R.random() < 0.3 else R.choice(["({} {} {})", "{} {} {}", "{}{}{}"]).format(ops(d - 1), R.choice("+-*/"), ops(d - 1))
    return ops(3)


def busy():
    return [{"start": s, "end": s + R.randint(5, 90)} for s in (R.randint(480, 1100) for _ in range(R.randint(0, 6)))]


def expenses():
    people = ["ann", "bob", "cid", "dee"]
    return [{"payer": R.choice(people), "amount": R.randint(1, 200), "shared_by": R.sample(people, R.randint(1, 4))} for _ in range(R.randint(1, 5))]


def maze():
    h, w = R.randint(2, 7), R.randint(2, 7)
    g = [[("#" if R.random() < 0.3 else ".") for _ in range(w)] for _ in range(h)]
    a, b = R.sample([(r, c) for r in range(h) for c in range(w)], 2)
    g[a[0]][a[1]], g[b[0]][b[1]] = "S", "E"
    return ["".join(r) for r in g]


words = "a tiny caterpillar crossed the extraordinarily long bridge to see an old friend".split()

TASKS = [
    make("order_tasks", """Write a function `order_tasks(needs: {text: [text]}) -> [text]`.

`needs` maps a task to the tasks that must be done before it. A task that only appears in such a list counts as a task too, without needs of its own. Return all tasks in an order that respects every need. Whenever several tasks could come next, the alphabetically first one does. If no order exists, fail with `cycle`.""",
         order_tasks, [{"needs": {"wear shoes": ["wear socks"], "leave": ["wear shoes", "take keys"]}}, {"needs": {"a": ["b"], "b": ["a"]}}],
         [{"needs": {}}, {"needs": {"a": ["a"]}}, {"needs": {"x": ["y", "y"]}}, *[{"needs": graph()} for _ in range(25)]]),
    make("calculate", """Write a function `calculate(source: text) -> int`.

It evaluates a sum such as `2 + 3 * (4 - 1)`: whole numbers, `+ - * /`, parentheses, spaces anywhere between symbols, and `-` in front of a number or parenthesis (also several times: `--2`). `*` and `/` bind tighter than `+` and `-`; equal ones go from left to right; `/` rounds down. A minus sign in front binds tightest: `-2 * 3` is `(-2) * 3`. Fail with `division_by_zero` when that happens, and with `bad_input` for anything that is not a complete sum.""",
         calculate, [{"source": "2 + 3 * (4 - 1)"}, {"source": "-7 / 2"}, {"source": "2 +"}, {"source": "1 / (2 - 2)"}],
         [*({"source": s} for s in ["", " ", "7", "--2", "-(3+4)*2", "2 3", "(1", "1)", "()", "1 + x", "10 - 4 - 3", "100 / 7 / 2", "2 * -3", "((((5))))", "12a", "- 5", "+5", "3 -- 2"]), *[{"source": sums()} for _ in range(20)]]),
    make("csv", """Write a function `csv(source: text) -> [[text]]` that reads comma-separated text into rows of cells.

Rows end with a line break; the last one may lack it. An empty line is a row with one empty cell. A cell that starts with `"` is quoted: it runs to the closing `"`, may contain commas and line breaks, and `""` inside it stands for one `"`. Text after the closing quote, up to the next comma or line break, is added to the cell as it is. A `"` later in an unquoted cell is an ordinary character. Spaces are kept. If a quote is never closed, fail with `open_quote`. Empty text has no rows.""",
         csv, [{"source": "name,qty\ntea,3\n"}, {"source": '"a, b","say ""hi"""\n'}, {"source": 'x,"open'}],
         [{"source": s} for s in ["", "\n", "a", "a\n", "a\n\nb", ",", ",\n,", '""', '"",', '"a\nb",c\nd', 'a"b,c', '"a"b,c', 'a,"b""c"""\n', " a , b ", '"""', '""""', 'x,"y"\n"z"', "a,b,c\n1,2,3\n4,5,6", '"\n"', "a,\n"]]),
    make("wrap", """Write a function `wrap(source: text, width: int) -> [text]` that breaks text into lines of at most `width` characters (`width` is at least 1).

Words are separated by any white space, and are joined by single spaces. Each line takes as many words as fit. A word longer than `width` starts on a line of its own and is cut into pieces of `width` characters; what remains of it is then treated like an ordinary word, so other words may follow it on its line.""",
         wrap, [{"source": "the quick  brown fox", "width": 9}, {"source": "an extraordinary day", "width": 6}],
         [{"source": "", "width": 5}, {"source": "   ", "width": 5}, {"source": "abcdef", "width": 3}, {"source": "abcdef gh", "width": 4}, {"source": "a\nb\tc", "width": 1}, *[{"source": " ".join(R.choices(words, k=R.randint(1, 15))), "width": R.randint(1, 20)} for _ in range(25)]]),
    make("free_slots", """Write a function `free_slots(busy: [Slot], start: int, end: int, minutes: int) -> [Slot]`, where `Slot` is a record `{ start: int, end: int }`.

`busy` holds appointments in any order; they may overlap or lie partly or wholly outside the day, which runs from `start` to `end`. Return the gaps within the day of at least `minutes`, in order. `minutes` is at least 1. (In Python, a `Slot` is a dictionary with the keys `start` and `end`.)""",
         free_slots, [{"busy": [{"start": 600, "end": 660}, {"start": 540, "end": 570}], "start": 540, "end": 720, "minutes": 30}],
         [{"busy": [], "start": 0, "end": 10, "minutes": 11}, {"busy": [{"start": 0, "end": 100}, {"start": 10, "end": 20}], "start": 0, "end": 130, "minutes": 5}, *[{"busy": busy(), "start": 540, "end": 1020, "minutes": R.choice([1, 15, 30, 60])} for _ in range(25)]]),
    make("settle_debts", """Friends share expenses. Write a function `settle_debts(expenses: [Expense]) -> [Transfer]`, where `Expense` is a record `{ payer: text, amount: int, shared_by: [text] }` and `Transfer` is a record `{ from_whom: text, to_whom: text, amount: int }`. (In Python, records are dictionaries.)

An expense is split evenly over `shared_by`; when it does not divide evenly, the first people in the list pay one more each. Then settle all debts: as long as someone owes money, the person who owes most pays the person who is owed most, as much as possible (that is, until one of the two is even). Break ties alphabetically. Return the transfers in that order.""",
         settle_debts, [{"expenses": [{"payer": "ann", "amount": 90, "shared_by": ["ann", "bob", "cid"]}]}, {"expenses": [{"payer": "bob", "amount": 10, "shared_by": ["ann", "cid", "bob"]}]}],
         [{"expenses": []}, {"expenses": [{"payer": "ann", "amount": 5, "shared_by": ["ann"]}]}, *[{"expenses": expenses()} for _ in range(25)]]),
    make("route", """Write a function `route(grid: [text]) -> int?` (the result may be `none`; `None` in Python).

Each text is a row of a map: `S` is the start, `E` the end, `#` a wall, anything else is free. Return the smallest number of steps (up, down, left, right) from `S` to `E`, or `none` if there is no way. Rows may differ in length. Without an `S`, fail with `no_start`.""",
         route, [{"grid": ["S.#", ".#E", "..."]}, {"grid": ["S#E"]}, {"grid": ["..E"]}],
         [{"grid": []}, {"grid": ["S"]}, {"grid": ["SE"]}, {"grid": ["S", "..", ".#.", "...E"]}, *[{"grid": maze()} for _ in range(25)]]),
    make("render", """Write a function `render(template: text, values: {text: text}) -> text`.

`{{ name }}` in the template is replaced by the value of that name. Filters may follow, applied from left to right: `{{ name | trim | upper | cut 3 }}`. `upper` makes capitals, `trim` removes white space at both ends, `cut N` keeps the first N characters. Spaces around names and filters do not matter; between `cut` and its number there is one space. A tag ends at the first `}}`. Fail with `unknown_name`, `unknown_filter`, or `open_tag` when `{{` is never closed; the first problem from left to right decides. Everything else is copied as it is, also single braces, and text that comes from values is not read as a template.""",
         render, [{"template": "Dear {{ name | upper }},", "values": {"name": "ann"}}, {"template": "{{x}", "values": {"x": "1"}}],
         [{"template": t, "values": {"a": " Tea pot ", "b": "{{a}}", "c": ""}} for t in ["", "plain", "{a}", "{{a}}", "{{ a|trim }}!", "{{a|trim|upper|cut 3}}", "{{ a | cut 0 }}x", "{{b}}", "{{c}}{{c}}", "{{ d }}", "{{ a | flip }}", "{{ a | cut }}", "{{ a | cut x }}", "x {{ a", "{{ d }} {{ a", "{{a}} {{", "}} {{c}} }", "{{ a | cut 12 }}", "{{}}", "{ {a} }", "{{a | upper}}{{b | upper}}", "{{ a | cut -1 }}", "{{{a}}}"]]),
]
