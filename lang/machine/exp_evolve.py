"""Step 3: how single changes act on each representation, and whether a plain search gets anywhere. See PLAN.md.

python -m machine.exp_evolve search PART PARTS     one of PARTS equal shares; the plan's run used 40
python -m machine.exp_evolve sample PART PARTS
python -m machine.exp_evolve landscape PART PARTS
python -m machine.exp_evolve repair PART PARTS
python -m machine.exp_evolve join EXPERIMENT       puts the parts into one file
python -m machine.exp_evolve report
"""
import json
import sys
import time
from pathlib import Path
from random import Random

from . import alt, ir, programs as P
from .codec import KINDS, encode, leb
from .compounds import compress, discover, random_table
from .core import MACHINES, Invalid
from .evolve import STRAIGHT, WITH_MEMORY, Space, Straight, TreeSpace, places, replace
from .exp_code import FOUND_ON, built
from .stats import holm, mantel_haenszel, mean, nested, show
from .translate import register_to_flow, stack_to_register

RESULTS = Path(__file__).parent / "results"
REPS = ("stack", "register", "flow", "tree")
VARIANTS = ("base", "found", "random", "total")
BUDGET, SEEDS, COMPOUNDS = 8_000, 40, 8

# name: (inputs, function, input generator)
_small, _any = (lambda r: r.randint(1, 20)), (lambda r: r.randint(-50, 50))
TASKS = {
    "larger": (2, lambda a, b: max(a, b), (_any, _any)),
    "distance": (2, lambda a, b: abs(a - b), (_any, _any)),
    "polynomial": (1, lambda x: x * x + 3 * x + 1, (_any,)),
    "divide, round up": (2, lambda a, b: -(-a // b), (_any, _small)),
    "to the nearest ten": (1, lambda x: (x + 5) // 10 * 10, (_any,)),
    "sign": (1, lambda x: (x > 0) - (x < 0), (lambda r: r.randint(-5, 5),)),
    "between": (3, lambda x, a, b: int(a <= x <= b),
                (lambda r: r.randint(-9, 9), lambda r: r.randint(-9, 0), lambda r: r.randint(0, 9))),
    "limit": (2, lambda x, a: min(max(x, 0), a), (_any, _small)),
    "share": (3, lambda c, w, t: c * w // t, (lambda r: r.randint(0, 999), _small, lambda r: r.randint(20, 60))),
    "clear the lowest bit": (1, lambda x: x & (x - 1), (lambda r: r.randint(1, 4000),)),
}


def inputs(task, n, r):
    return [tuple(g(r) for g in TASKS[task][2]) for _ in range(n)]


def error(got, want):
    """Sum over the inputs of the number of bits in the difference. The same for every representation."""
    return sum(abs(a - b).bit_length() for a, b in zip(got, want))


def pure_tables(all_, seed):
    """Eight compounds without control or memory, found on the five discovery families, and a random draw as control."""
    names = [n for n in P.NAMES if P.FAMILY[n] in FOUND_ON]
    out = {"base": dict.fromkeys(REPS), "total": dict.fromkeys(REPS)}
    for variant in ("found", "random"):
        out[variant] = {}
        for kind in KINDS:
            seen = [all_[n][kind] for n in names]
            out[variant][kind] = (discover(seen, COMPOUNDS, only=STRAIGHT[kind]) if variant == "found" else
                                  random_table(seen, COMPOUNDS, Random(f"{kind}/{seed}"), STRAIGHT[kind]))
        out[variant]["tree"] = out[variant]["flow"]     # both are expressions with holes
    return out


def climb(space, r, cost, budget, start):
    """One parent, one child at a time, a child that is no worse takes over. One change per child with chance 1/2,
    two with 1/4, and so on. Returns the best program, its cost, and what was spent."""
    parent, best, work, used = start, cost(start), 0, 1
    while used < budget and best[0] != 0:
        child = space.mutate(r, parent)
        while r.random() < .5:
            child = space.mutate(r, child)
        c = cost(child)
        used += 1
        work += c[1]
        if c[0] is not None and (best[0] is None or c[0] <= best[0]):
            parent, best = child, c
    return parent, best[0], used, work


def solve(task, kind, variant, table, seed, budget=BUDGET, move=True):
    """A random start that runs, then `climb`. Solved means: right on 200 inputs that the search never saw.
    Without `move`, the whole budget goes into independent random programs."""
    nargs, fn, _ = TASKS[task]
    space, r = Straight(kind, nargs, table), Random(f"{task}/{kind}/{variant}/{seed}")
    total = variant == "total"
    shown = inputs(task, 16, Random(f"{task}/shown/{seed}"))
    columns, want = [list(c) for c in zip(*shown)], [fn(*x) for x in shown]

    def cost(x):
        got, work = space.evaluate(x, columns, total)
        return (None if got is None else error(got, want)), work

    began, used, work = time.perf_counter(), 0, 0
    while True:
        x = space.random(r, r.randint(1, 8))
        used += 1
        left, done = cost(x)
        work += done * (not move)
        if left == 0 or used >= budget or move and left is not None:
            break
    spent = 1
    if move:
        x, left, spent, work = climb(space, r, cost, budget - used + 1, x)
    hidden = inputs(task, 200, Random(f"{task}/hidden"))
    got, _ = space.evaluate(x, [list(c) for c in zip(*hidden)], total)
    return {"task": task, "kind": kind, "variant": variant, "seed": seed, "shown": left == 0, "left": left,
            "solved": got == [fn(*h) for h in hidden], "evaluations": used + spent - 1, "operations": work,
            "seconds": round(time.perf_counter() - began, 3)}


def search(part, parts, seeds=range(SEEDS), budget=BUDGET):
    all_, out = built(), []
    for seed in seeds:
        if seed % parts != part:
            continue
        tables = pure_tables(all_, seed)
        for task in TASKS:
            for kind in REPS:
                for variant in VARIANTS:
                    out.append(solve(task, kind, variant, tables[variant][kind], seed, budget))
    return out


def sample(part, parts):
    """The baseline that search has to beat: the same budget spent on random programs."""
    return [solve(task, kind, "base", None, seed, move=False) for seed in range(part, SEEDS, parts) for task in TASKS
            for kind in REPS]


# --- single changes to the 36 real programs

def behaviour(x, table, cases, limits):
    """What the program does on the cases: None if it is refused or if any run ends without a result."""
    try:
        code = alt.Code(x if isinstance(x, bytes) else encode(x), table)
    except alt.Refused:
        return "refused"
    out = []
    for (args, mem), limit in zip(cases, limits):
        got = code.run(args, mem, limit)
        if got[0] != "ok":
            return "limit" if got[0] == "limit" else "trap"
        out.append(got[1:])
    return tuple(out)


def budgets(program, cases):
    """Ten times what the right program needs, so that a change may slow it down."""
    out = []
    for args, mem in cases:
        m = MACHINES[program.kind](program, args, mem)
        m.run()
        out.append(10 * m.steps + 1000)
    return out


def forms_of(params, block, tables, slots=None):
    """(representation, variant) -> (program or tree, space, function to a runnable program)."""
    stack = ir.compile_stack(params, block)
    register = stack_to_register(stack)
    all_ = {"stack": stack, "register": register, "flow": register_to_flow(register, len(params))}
    slots = slots or list(ir.slots_of(params, block))
    out = {}
    for kind in KINDS:
        for variant in ("base", "found"):
            t = tables[kind] if variant == "found" else None
            p = compress(all_[kind], t) if t else all_[kind]
            out[kind, variant] = (p, Space(kind, WITH_MEMORY[kind], table=t), lambda x: x)
    out["tree", "base"] = (block, TreeSpace(slots), lambda x: ir.compile_stack(slots, x))
    return out


def flip(data, header, r):
    """One bit of the instructions, not of the header."""
    at = r.randrange(8 * header, 8 * len(data))
    return data[:at >> 3] + bytes([data[at >> 3] ^ 128 >> (at & 7)]) + data[(at >> 3) + 1:]


def full_tables():
    all_ = built()
    tables = {k: discover([all_[n][k] for n in P.NAMES if P.FAMILY[n] in FOUND_ON], 16) for k in KINDS}
    return tables, {t.id: list(zip(t.kinds, t.bodies)) for t in tables.values()}


def landscape(part, parts, mutants=200):
    tables, known = full_tables()
    out = []
    for name in P.NAMES[part::parts]:
        cases = P.cases(name, 6)
        for (kind, variant), (x, space, runnable) in forms_of(*P.build(name)[1], tables).items():
            limits = budgets(runnable(x), cases)
            want = behaviour(runnable(x), known, cases, limits)
            ways = {"one change": lambda r: runnable(space.mutate(r, x)),
                    "two changes": lambda r: runnable(space.mutate(r, space.mutate(r, x)))}
            if kind != "tree":
                for form in ("byte", "packed"):
                    data = encode(x, form)
                    header = 1 + 4 * (variant == "found") + (kind != "flow") + len(leb(len(x.code)))
                    ways[f"one bit, {form}"] = lambda r, data=data, header=header: flip(data, header, r)
            for way, change in ways.items():
                r, seen = Random(f"{name}/{kind}/{variant}/{way}"), set()
                row = {"program": name, "kind": kind, "variant": variant, "way": way, "refused": 0, "trap": 0, "limit": 0,
                       "same": 0, "changed": 0}
                for _ in range(mutants):
                    got = behaviour(change(r), known, cases, limits)
                    label = got if isinstance(got, str) else "same" if got == want else "changed"
                    row[label] += 1
                    if label == "changed":
                        seen.add(got)
                out.append({**row, "behaviours": len(seen)})
    return out


# --- repair: one wrong operator, variable or number in a real program

def break_(name, params, block, slots, r):
    """The source with one substitution that changes what the program does, in a program that still runs somewhere.
    A few sources have no graph, such as one with a loop that never ends; these are drawn again."""
    space, cases = TreeSpace(slots), P.cases(name, 8)
    good = ir.compile_stack(slots, block)
    want, limits = [alt.Code(encode(good)).run(*c) for c in cases], budgets(good, cases)
    while True:
        path, node = r.choice([p for p in places(block) if p[1][0] != "set"])
        new = space.substitute(r, node)
        if new and new != node:
            wrong = replace(block, path, new)
            code = alt.Code(encode(ir.compile_stack(slots, wrong)))
            got = [code.run(*c, limit) for c, limit in zip(cases, limits)]
            if got != want and any(g[0] == "ok" for g in got):
                try:
                    register_to_flow(stack_to_register(ir.compile_stack(slots, wrong)), len(params))
                    return wrong
                except Invalid:
                    pass


def genes_changed(bugs=range(5)):
    """For each sequence or graph: in how many faulty programs exactly one opcode or operand is wrong. A graph whose
    nodes are numbered differently counts as more than one, so its number is a lower bound."""
    out = dict.fromkeys(KINDS, 0)
    for name in P.NAMES:
        params, block = P.build(name)[1]
        slots, none = list(ir.slots_of(params, block)), dict.fromkeys(KINDS)
        right = forms_of(params, block, none)
        for bug in bugs:
            wrong = forms_of(params, break_(name, params, block, slots, Random(f"{name}/{bug}")), none, slots)
            for kind in KINDS:
                a, b = right[kind, "base"][0].code, wrong[kind, "base"][0].code
                out[kind] += list(map(len, a)) == list(map(len, b)) and sum(
                    x != y for u, v in zip(a, b) for x, y in zip(u, v)) == 1
    return out


def repair(part, parts, bugs=range(5), budget=5000):
    """Draw single changes of the broken program until one gives the right result on all shown cases. The search does
    not move: a program that is nearly right is worth keeping as it is. Most draws fail on the first case."""
    tables, known = full_tables()
    out = []
    for name in P.NAMES[part::parts]:
        params, block = P.build(name)[1]
        slots, right = list(ir.slots_of(params, block)), forms_of(params, block, dict.fromkeys(KINDS))
        shown = sorted(P.cases(name, 8), key=lambda c: budgets(right["stack", "base"][0], [c]))
        hidden = P.cases(name, 32, seed=1)
        for bug in bugs:
            wrong = break_(name, params, block, slots, Random(f"{name}/{bug}"))
            for (kind, variant), (start, space, runnable) in forms_of(params, wrong, tables, slots).items():
                model = runnable(right[kind, "base"][0])

                def passes(x, cases):
                    code = alt.Code(encode(runnable(x)), known)
                    return all(code.run(*c, limit) == want for c, limit, want in cases)

                asked, late = ([(c, limit, P.oracle(name, *c)) for c, limit in zip(cs, budgets(model, cs))]
                               for cs in (shown, hidden))
                r, began, found, used = Random(f"{name}/{bug}/{kind}/{variant}"), time.perf_counter(), False, 0
                while used < budget and not found:
                    x = space.mutate(r, start)
                    used += 1
                    try:
                        found = passes(x, asked)
                    except alt.Refused:
                        pass
                out.append({"program": name, "bug": bug, "kind": kind, "variant": variant, "shown": found,
                            "solved": found and passes(x, late), "evaluations": used,
                            "seconds": round(time.perf_counter() - began, 3)})
    return out


def join(name):
    """Put all parts of an experiment into one file, one line per run. Complains if a part is missing."""
    files = sorted(RESULTS.glob(f"{name}-*-of-*.json"))
    parts = int(files[0].stem.split("-")[-1])
    if len(files) != parts:
        raise SystemExit(f"{name}: {len(files)} of {parts} parts")
    rows = [x for f in files for x in json.loads(f.read_text())]
    lines = [json.dumps(list(rows[0]))] + [json.dumps(list(x.values())) for x in rows]
    (RESULTS / f"{name}.json").write_text("[" + ",\n".join(lines) + "]\n")
    for f in files:
        f.unlink()


def load(name):
    columns, *rows = json.loads((RESULTS / f"{name}.json").read_text())
    return [dict(zip(columns, row)) for row in rows]


def compare(rows, a, b, strata):
    """Success of arm a against arm b: difference with a nested interval, and the stratified test. An arm is a dict of
    column values; `strata` names the columns that say what is compared with what."""
    groups = {}
    for x in rows:
        for side, arm in enumerate((a, b)):
            if all(x[k] == v for k, v in arm.items()):
                groups.setdefault(tuple(x[k] for k in strata), ([], []))[side].append(int(x["solved"]))
    p = mantel_haenszel([(sum(u), len(u), sum(v), len(v)) for u, v in groups.values()])
    paired = [[x - y for x, y in zip(u, v)] for u, v in groups.values()]
    return nested(paired), p


def verdict(low_high, p):
    if p > .05:
        return "no difference shown"
    return "holds" if low_high[1] > 0 or low_high[2] < 0 else "holds for these tasks only"


def tests(rows, pairs):
    results = [(label, *compare(rows, a, b, strata)) for label, a, b, strata in pairs]
    adjusted = holm([p for *_, p in results])
    return [[label, diff, f"{p:.2g}", f"{q:.2g}", verdict(diff, q)] for (label, diff, p), q in zip(results, adjusted)]


HEAD = ["comparison", "difference in share solved", "p", "p, Holm", "result"]
SEARCH_PAIRS = [
    ("flow - stack", {"kind": "flow", "variant": "base"}, {"kind": "stack", "variant": "base"}, ("task",)),
    ("flow - register", {"kind": "flow", "variant": "base"}, {"kind": "register", "variant": "base"}, ("task",)),
    ("tree - flow", {"kind": "tree", "variant": "base"}, {"kind": "flow", "variant": "base"}, ("task",)),
    ("found - random compounds", {"variant": "found"}, {"variant": "random"}, ("task", "kind")),
    ("total - strict stack", {"kind": "stack", "variant": "total"}, {"kind": "stack", "variant": "base"}, ("task",))]
EXPLORATORY_PAIRS = [
    ("found - base, all four", {"variant": "found"}, {"variant": "base"}, ("task", "kind")),
    ("random - base, all four", {"variant": "random"}, {"variant": "base"}, ("task", "kind")),
    ("total - strict, all four", {"variant": "total"}, {"variant": "base"}, ("task", "kind")),
    ("register - stack", {"kind": "register", "variant": "base"}, {"kind": "stack", "variant": "base"}, ("task",))]
REPAIR_PAIRS = [(f"{a} - {b}", {"kind": a, "variant": "base"}, {"kind": b, "variant": "base"}, ("program",))
                for a, b in (("register", "stack"), ("flow", "register"), ("tree", "register"))]


def pick(rows, **want):
    return [x for x in rows if all(x[k] == v for k, v in want.items())]


def by(rows, column, value):
    groups = {}
    for x in rows:
        groups.setdefault(x[column], []).append(value(x))
    return list(groups.values())


def report_search(rows):
    show(f"Search: {len(rows)} runs, budget {BUDGET} evaluations each",
         ["representation", "variant", "solved on hidden inputs", "right on shown inputs only", "evaluations per run",
          "operations per evaluation", "microseconds per evaluation"],
         [[k, v, nested(by(x, "task", lambda y: int(y["solved"]))), sum(y["shown"] and not y["solved"] for y in x),
           round(mean([y["evaluations"] for y in x])), sum(y["operations"] for y in x) / sum(y["evaluations"] for y in x),
           round(1e6 * sum(y["seconds"] for y in x) / sum(y["evaluations"] for y in x))]
          for k in REPS for v in VARIANTS for x in [pick(rows, kind=k, variant=v)]])
    show("Runs solved per task, base operations", ["task", *REPS], [
        [t, *(f"{sum(y['solved'] for y in x)} of {len(x)}" for k in REPS
              for x in [pick(rows, task=t, kind=k, variant="base")])] for t in TASKS])
    show("Primary comparisons", HEAD, tests(rows, SEARCH_PAIRS))
    show("Exploratory comparisons (added after the plan)", HEAD, tests(rows, EXPLORATORY_PAIRS))


def report_landscape(rows):
    share = lambda x, *keys: nested([[sum(y[k] for k in keys) / 200] for y in x])
    show("Changes to 36 real programs: shares of 200 changes per program",
         ["representation", "variant", "change", "refused", "trap or too long", "same outcome", "changed",
          "different new behaviours in 200"],
         [[k, v, way, share(x, "refused"), share(x, "trap", "limit"), share(x, "same"), share(x, "changed"),
           nested([[y["behaviours"]] for y in x])]
          for way in ("one change", "two changes", "one bit, byte", "one bit, packed") for k in REPS for v in ("base", "found")
          for x in [pick(rows, kind=k, variant=v, way=way)] if x])


def report_repair(rows):
    show(f"Repair by one change: {len(rows)} runs, at most 5000 evaluations",
         ["representation", "variant", "solved on hidden inputs", "right on shown inputs only", "median evaluations",
          "milliseconds per evaluation"],
         [[k, v, nested(by(x, "program", lambda y: int(y["solved"]))), sum(y["shown"] and not y["solved"] for y in x),
           sorted(y["evaluations"] for y in x)[len(x) // 2],
           1e3 * sum(y["seconds"] for y in x) / sum(y["evaluations"] for y in x)]
          for k in REPS for v in ("base", "found") for x in [pick(rows, kind=k, variant=v)] if x])
    show("Repair, comparisons", HEAD, tests(rows, REPAIR_PAIRS))
    print("\nfaulty programs of 180 in which exactly one opcode or operand is wrong (added after the plan):", genes_changed())


def report_sample(rows):
    searched = load("search")
    show(f"Random programs instead of search: {len(rows)} runs, the same budget (added after the plan)",
         ["representation", "random programs", "search", "difference", "p"],
         [[k, *(nested(by(x, "task", lambda y: int(y["solved"])))
                for x in (pick(rows, kind=k), pick(searched, kind=k, variant="base"))), diff, f"{p:.2g}"] for k in REPS
          for diff, p in [compare([{**x, "how": "s"} for x in searched] + [{**x, "how": "r"} for x in rows],
                                  {"kind": k, "variant": "base", "how": "s"}, {"kind": k, "how": "r"}, ("task",))]])


RUNS = {"search": (search, report_search), "sample": (sample, report_sample), "landscape": (landscape, report_landscape), "repair": (repair, report_repair)}

if __name__ == "__main__":
    what = sys.argv[1]
    if what == "report":
        for name, (_, print_tables) in RUNS.items():
            print_tables(load(name))
    elif what == "join":
        join(sys.argv[2])
    else:
        part, parts = map(int, sys.argv[2:4])
        (RESULTS / f"{what}-{part:02}-of-{parts}.json").write_text(json.dumps(RUNS[what][0](part, parts)))
