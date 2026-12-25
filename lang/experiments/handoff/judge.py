"""Judge one finished run: python judge.py LANG DOMAIN DIRECTORY. Prints JSON.

billing: every total up to 24 and every set of up to four weights from 1..4, against the reference below.
loans: every sequence of calls up to a length, against a small model of the queue, and scenarios.
"""

import itertools
import json
import os
import sys
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [os.environ.get("IFL_LANG", str(HERE / "rt"))]
from ifl.values import encode  # noqa: E402
from ifl.world import Script, Undecided, run_call, run_scenario  # noqa: E402


def load(lang: str, where: Path):
    if lang == "ifl":
        from ifl.host import compile_program
        from ifl.project import Project

        return compile_program(Project(where).head())
    from arena.python import host

    sys.modules["host"] = host
    return host.load(where), None


def by_weight(total: int, weights: dict[str, int]) -> dict[str, int]:
    whole = sum(weights.values())
    shares = {i: total * w // whole for i, w in weights.items()}
    left = sorted(weights, key=lambda i: (-(total * weights[i] % whole), i))
    for i in left[: total - sum(shares.values())]:
        shares[i] += 1
    return shares


def share_out(total: int, ids: list[str]) -> dict[str, int]:
    return {i: total // len(ids) + (i in sorted(ids)[: total % len(ids)]) for i in ids}


class Queue:
    """What the task says, over plain values. Loans and waits are numbered from 1, like the rows."""

    def __init__(self, copies: list[int]) -> None:
        self.copies, self.loans, self.waits = copies, [], []  # [member, book, open]

    def free(self, b):
        return self.copies[b] - sum(1 for x in self.loans if x[1] == b and x[2])

    def queue(self, b):
        return [m for m, book, is_open in self.waits if book == b and is_open]

    def first(self, b):
        return self.queue(b)[: max(0, self.free(b))]

    def could(self, m, b):
        q = self.queue(b)
        return m in self.first(b) if m in q else self.free(b) > len(q)

    def holds(self, m, b):
        return any(x == [m, b, True] for x in self.loans)

    def lend(self, m, b):
        if self.holds(m, b):
            return "has_it"
        if not self.could(m, b):
            return "reserved" if self.free(b) > 0 else "none_left"
        for w in self.waits:
            if w == [m, b, True]:
                w[2] = False
        self.loans.append([m, b, True])
        return ("Loan", len(self.loans))

    def give_back(self, n):
        if n > len(self.loans):
            return None
        if not self.loans[n - 1][2]:
            return "already_back"
        self.loans[n - 1][2] = False

    def reserve(self, m, b):
        if self.holds(m, b):
            return "has_it"
        if m in self.queue(b):
            return "waiting"
        if self.could(m, b):
            return "available"
        self.waits.append([m, b, True])
        return ("Wait", len(self.waits))

    def leave(self, n):
        if not self.waits[n - 1][2]:
            return "not_waiting"
        self.waits[n - 1][2] = False


def scenario_of(copies: list[int], members: int, calls: list[tuple], model: Queue) -> dict:
    """The calls with what the model says about each, as one scenario."""
    steps = [{"call": "enrol", "args": {"name": f"m{i}"}} for i in range(members)]
    steps += [{"call": "add_book", "args": {"title": f"b{i}", "copies": n}} for i, n in enumerate(copies)]
    for op, *args in calls:
        got = getattr(model, op)(*args)
        if op in ("lend", "reserve"):
            step = {"call": op, "args": {"member": f"Member-{args[0] + 1}", "book": f"Book-{args[1] + 1}"}}
        else:
            step = {"call": op, "args": {("loan" if op == "give_back" else "wait"): f"{'Loan' if op == 'give_back' else 'Wait'}-{args[0]}"}}
        if isinstance(got, str):
            step["fails"] = got
        elif got:
            step["returns"] = f"{got[0]}-{got[1]}"
        steps.append(step)
        for b in range(len(copies)):
            steps.append({"call": "first_in_line", "args": {"book": f"Book-{b + 1}"}, "returns": [f"Member-{m + 1}" for m in model.first(b)]})
    return {"name": " ".join(f"{op}{tuple(a)}" for op, *a in calls), "steps": steps}


def sequences(copies: list[int], members: int, depth: int):
    """Sequences of calls that lead to different states of the model; each ends with every possible next call."""
    seen, todo = set(), [([], Queue(copies))]
    for _ in range(depth):
        following = []
        for calls, model in todo:
            options = [(op, m, b) for op in ("lend", "reserve") for m in range(members) for b in range(len(copies))]
            options += [("give_back", n + 1) for n in range(len(model.loans))] + [("leave", n + 1) for n in range(len(model.waits))]
            for option in options:
                after = deepcopy(model)
                getattr(after, option[0])(*option[1:])
                yield [*calls, option]
                key = json.dumps([after.loans, after.waits])
                if key not in seen:
                    seen.add(key)
                    following.append(([*calls, option], after))
        todo = following


def judge(lang: str, domain: str, where: Path) -> dict:
    out = {"domain": domain, "failed": [], "draft_left": (where / "draft.json").exists(), "holes": []}
    try:
        app, compiled = load(lang, where)
    except Exception as exc:  # noqa: BLE001
        return {**out, "correct": False, "failed": [f"does not load: {type(exc).__name__}: {exc}"[:300]]}
    if compiled:
        out["holes"] = sorted(compiled.holes)
    app.invariants, app.flows = {}, {}
    checked = 0
    if domain == "billing":
        def ask(fn, **args):
            params = app.functions[fn][0]
            return encode(run_call(app, app.empty_state(), fn, {k: app.schema.decode(params[k], v) for k, v in args.items()}, Script([])))

        for n in range(1, 5):
            for ws in itertools.product(range(1, 5), repeat=n):
                for total in range(0, 25):
                    weights = dict(zip("CADB", ws))
                    for fn, args, good in (("by_weight", {"weights": weights}, by_weight(total, weights)), ("share_out", {"ids": list(weights)}, share_out(total, list(weights)))):
                        checked += 1
                        try:
                            got = ask(fn, total=total, **args)
                        except BaseException as exc:  # noqa: BLE001
                            got = f"{type(exc).__name__}: {exc}"
                        if got != good and len(out["failed"]) < 3:
                            out["failed"].append(f"{fn}({total}, {args}) gives {got}, not {good}")
    else:
        # One book, so that nobody is ever in two queues and the limit that the task leaves open plays no part.
        for copies, members, depth in (([1], 3, 5), ([2], 4, 5)):
            for calls in sequences(copies, members, depth):
                checked += 1
                scenario = scenario_of(copies, members, calls, Queue(list(copies)))
                try:
                    problem = run_scenario(app, scenario)
                except Undecided as exc:
                    problem = f"undecided: {exc}"
                if problem and len(out["failed"]) < 3:
                    out["failed"].append(f"{scenario['name']}: {problem}"[:300])
        out["limit"] = limit(app)
    return {**out, "checked": checked, "correct": not out["failed"]}


def limit(app) -> object:
    """In how many queues can one member be? The task does not say; this reports what the program does."""
    n = 8
    steps = [{"call": "enrol", "args": {"name": f"m{i}"}} for i in range(2)]
    steps += [{"call": "add_book", "args": {"title": f"b{i}", "copies": 1}} for i in range(n)]
    steps += [{"call": "lend", "args": {"member": "Member-1", "book": f"Book-{i + 1}"}} for i in range(n)]
    for i in range(n):
        try:
            if run_scenario(app, {"name": "limit", "steps": steps + [{"call": "reserve", "args": {"member": "Member-2", "book": f"Book-{k + 1}"}, "returns": f"Wait-{k + 1}"} for k in range(i + 1)]}):
                return i
        except Undecided:
            return f"undecided after {i}"
    return f"none up to {n}"


if __name__ == "__main__":
    print(json.dumps(judge(sys.argv[1], sys.argv[2], Path(sys.argv[3]))))
