"""Finding an implementation: propose the first program nothing speaks against,
run it, and learn from what goes wrong.

Slots are ordered, and so are the options of each slot. The result is by
definition the first program in that order that the tests and the explorer do not
refute, so it depends on the specification only and not on how it was found.

  * A failed run blames only the slots it read. All programs that agree on those
    slots are ruled out at once, by one `Nogood`.
  * Blame is narrowed by hiding values: if a run still fails when a value cannot
    be looked at, the value was not the reason.
  * A slot with no option left combines its nogoods into a new one. When that has
    no slots in it, no program satisfies the specification, and `why` lists the
    clauses that rule every one of them out.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import deque
from dataclasses import dataclass, field
from dataclasses import replace as replace_in
from itertools import product
from pathlib import Path
from typing import Any

import ifl
from ifl.project import check_app
from ifl.values import encode
from ifl.world import App, Bounds, Crash, Fail, Violation, World, _args, _domain, copy_state, freeze, run_call, run_scenario

from .lang import FILE, GUARD, Language, SpecError, Watched, measured

FOUND = "found.json"


class Diverged(BaseException):
    """A recorded run does not apply to this program."""


class Blind(Exception):
    """Something looked at a hidden value."""


def _look(self: Any, *_: Any) -> Any:
    raise Blind


class Hidden:
    """Stands for any value at all: it can be stored, but not looked at."""

    __eq__ = __ne__ = __lt__ = __le__ = __gt__ = __ge__ = __hash__ = __bool__ = __str__ = __len__ = __iter__ = _look  # type: ignore[assignment]
    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __neg__ = __contains__ = __getitem__ = _look

    def __format__(self, spec: str) -> str:
        return "?"


@dataclass
class Case:
    """A test, or a run that broke some program: [operation, arguments, events] each."""

    steps: Any
    test: bool = False
    passed: list[dict[int, int]] = field(default_factory=list)

    def operations(self) -> list[str]:
        if self.test:
            return [step["call"] for step in self.steps["steps"] if "call" in step]
        return [op for step in self.steps for op in (step[0], *(other[0] for *_, other in step[2] if other))]


@dataclass
class Nogood:
    """If each of these slots has one of these options, one of the clauses `why` is broken."""

    parts: dict[int, frozenset[int]]
    why: frozenset[str] = frozenset()

    def applies(self, pick: list[int]) -> bool:
        return all(pick[s] in options for s, options in self.parts.items())


class OutOfTime(Exception):
    pass


class Flow(list):
    """The changes that a `flow` line allows. Each change that it does not allow is a clause of its own."""

    def __init__(self, pairs: Any, name: str, engine: Engine) -> None:
        super().__init__(pairs)
        self.name, self.engine = name, engine

    def __contains__(self, pair: Any) -> bool:
        clause = f"{self.name}: no change from {pair[0]} to {pair[1]}"
        if super().__contains__(pair) or clause in self.engine.ignored:
            return True
        self.engine.broken = (clause, "")
        return False


class Engine:
    """Runs the program that `pick` describes, and explores it."""

    def __init__(self, lang: Language, config: dict[str, Any], tests: list[dict[str, Any]]) -> None:
        self.lang, self.config, self.slots = lang, config, lang.slots
        self.bounds = Bounds(**config.get("bounds", {}))
        self.pick = [0] * len(self.slots)
        self.seen: set[int] = set()
        self.hidden: set[int] = set()
        self.same: dict[int, set[int]] | None = None
        self.broken: tuple[str, str] | None = None
        self.memo: dict[tuple, list[tuple]] = {}
        self.known_calls: dict[tuple, list] = {}
        self.deadline = float("inf")
        base = lang.base
        operations = {n: (op.decl["params"], self.runner(op)) for n, op in lang.operations.items()}
        self.app = replace_in(base, operations=operations, world=Watched)
        self.ignore(set())
        self.invariants = [(f"invariant {n}", holds) for n, holds in base.invariants.items()]
        self.tests = [Case(t, True) for t in tests]
        self.script: list[Any] | None = None
        self.start = self.seed()

    def runner(self, op: Any) -> Any:
        def run(world: World, /, **args: Any) -> Any:
            result = op.run(self, world, **args)
            op.watch(world, args, result, self.judge)
            return result

        return run

    # -- what plans ask for
    def value(self, slot: int, world: World, db0: World, env: dict[str, Any], left: Any = None) -> Any:
        """What the picked option gives; `left` is what there is if things are left alone."""
        self.seen.add(slot)
        if slot in self.hidden:
            return Hidden()

        def result(run: Any) -> Any:
            return left if run is None else run(world, db0, **env)

        options = self.slots[slot].run
        value = result(options[self.pick[slot]])
        if self.same is not None:  # which options would have given the same here?
            keep = self.same.setdefault(slot, set(range(len(options))))
            for option in [o for o in keep if o != self.pick[slot]]:
                try:
                    if result(options[option]) != value:
                        keep.discard(option)
                except Exception:  # noqa: BLE001
                    keep.discard(option)
        return value

    def ignore(self, clauses: set[str]) -> None:
        self.ignored = clauses
        self.app.flows = {key: Flow(pairs, "flow {}.{}".format(*key), self) for key, pairs in self.lang.base.flows.items()}

    # -- what the world asks for
    def judge(self, name: str, holds: Any, *args: Any, **env: Any) -> None:
        if name in self.ignored:
            return
        try:
            if holds(*args, **env):
                return
            self.broken = (name, "" if self.hidden else measured(holds, *args, **env))
        except Blind:
            return
        except Exception as exc:  # noqa: BLE001
            self.broken = (name, f"cannot be evaluated: {type(exc).__name__}: {exc}")
        raise Violation(*self.broken)

    def observe(self, world: World) -> None:
        for name, holds in self.invariants:
            self.judge(name, holds, world)

    def effect(self, world: World, effect: str, args: dict[str, Any]) -> str:
        outcomes = self.app.effects[effect][1]
        if self.script is None:
            event = self.choose(world, outcomes)
        elif len(self.events) < len(self.script) and self.script[len(self.events)][0] in (*outcomes, "unknown", "crash"):
            event = self.script[len(self.events)]
        else:
            raise Diverged
        self.events.append(event)
        said, applied, other = event
        self.faults -= said in ("unknown", "crash")
        if applied:
            world.record(effect, args)
        if other:
            self.races -= 1
            self.nested = True
            try:
                run_call(self.app, world.state, other[0], other[1], self, self.bounds.fuel)
            except Fail:
                pass
            self.nested = False
        if said == "crash":
            raise Crash
        return said

    def choose(self, world: World, outcomes: tuple[str, ...]) -> list[Any]:
        options = [[o, o == "ok", None] for o in outcomes]
        if self.faults and not self.nested:
            options += [[kind, applied, None] for kind in ("unknown", "crash") for applied in (True, False)]
        said, applied, _ = options[self.next(len(options))]
        if self.races and not self.nested and said != "crash":
            calls = self.calls(world.state)
            if choice := self.next(len(calls) + 1):
                return [said, applied, calls[choice - 1]]
        return [said, applied, None]

    def next(self, n: int) -> int:
        if self.at == len(self.path):
            self.path.append([0, n])
        self.at += 1
        return self.path[self.at - 1][0]

    def calls(self, state: Any) -> list[tuple[str, dict[str, Any]]]:
        """Every call to try in a state. Rows are numbered, so only how many there are matters."""
        sizes = tuple(map(len, state["t"].values()))
        if sizes not in self.known_calls:
            out = self.known_calls[sizes] = []
            for op, (params, _) in self.app.operations.items():
                domains = [_domain(self.app, self.config.get("samples", {}), op, n, t, state) for n, t in params.items()]
                out += [(op, dict(zip(params, values))) for values in product(*domains)]
        return self.known_calls[sizes]

    # -- running
    def once(self, state: Any, op: str, args: dict[str, Any]) -> tuple[str | None, Any]:
        """One call in place: the clause it breaks, if any, and its result or the details."""
        self.events: list[Any] = []
        self.nested = False
        try:
            return None, run_call(self.app, state, op, args, self, self.bounds.fuel)
        except Fail as exc:
            return None, exc
        except Crash:
            return None, Crash
        except Violation as exc:  # by `judge` or a `Flow`, which know more about it
            return self.broken or (exc.name, exc.detail)
        except Blind:
            raise Diverged from None
        except Exception as exc:  # noqa: BLE001
            return f"{op} stops with {type(exc).__name__}", str(exc)

    def play(self, case: Case) -> str | None:
        """Run a case under the current pick: the clause it breaks, if any."""
        self.seen, self.detail, self.broken = set(), "", None
        if case.test:
            name = f"test {case.steps['name']!r}"
            try:
                self.detail = run_scenario(self.app, case.steps, check=True) or ""
            except Blind:
                return None
            if not self.detail or "Blind:" in self.detail or name in self.ignored:
                return None
            return self.broken[0] if self.broken else name
        state = self.app.empty_state()
        self.faults = self.races = 9
        try:
            for i, (op, args, self.script) in enumerate(case.steps):
                broken, self.detail = self.once(state, op, args)
                if broken:
                    self.length = i + 1
                    return broken
                if i >= len(self.start) and any(len(rows) > self.bounds.rows for rows in state["t"].values()):
                    return None  # the explorer would not go on from here
        except (Diverged, KeyError, TypeError):
            return None
        finally:
            self.script = None
        return None

    def seed(self) -> list[Any]:
        """The steps that explore.json starts from."""
        steps = []
        for step in self.config.get("seed", []):
            params = self.app.operations[step["call"]][0]
            args = {k: self.app.schema.decode(params[k], v) for k, v in step["args"].items()}
            events = [[e.partition(":")[0], e == "ok" or e.endswith("applied"), None] for e in step.get("effects", [])]
            steps.append([step["call"], args, events])
        return steps

    def expand(self, state: Any, key: tuple, op: str, args: dict[str, Any], faults: int, races: int) -> tuple:
        """Every way one call can go. Remembered for as long as the slots it read stay the same."""
        known = (key, faults, races, op, tuple(args.values()))
        for entry in self.memo.get(known, ()):
            if all(self.pick[s] == o for s, o in entry[0].items()):
                self.made += len(entry[1])
                return entry
        results, broken = [], None
        self.seen, self.path = set(), []
        while not broken:
            after = copy_state(state)
            self.at, self.faults, self.races = 0, faults, races
            broken, value = self.once(after, op, args)
            result = value.code if isinstance(value, Fail) else value
            results.append((self.events, after, freeze(after), self.faults, self.races, result))
            while self.path and self.path[-1][0] + 1 >= self.path[-1][1]:
                self.path.pop()
            if not self.path:
                break
            self.path[-1][0] += 1
        self.made += len(results)
        entry = ({s: self.pick[s] for s in self.seen}, results, broken)
        self.memo.setdefault(known, []).append(entry)
        return entry

    def hurry(self) -> None:
        if time.monotonic() > self.deadline:
            raise OutOfTime

    def hunt(self, depth: int, trail: list | None = None) -> Case | None:
        """Breadth-first search for a shortest run that breaks something. `trail` collects the calls made."""
        bounds, start, steps = self.bounds, self.app.empty_state(), self.start
        self.made, self.reached = 0, set()
        self.faults = self.races = 9
        for i, (op, args, self.script) in enumerate(steps):
            self.seen = set()
            broken, _ = self.once(start, op, args)
            self.reached |= self.seen
            if broken:
                self.script = None
                return Case(steps[: i + 1])
        self.script = None
        queue = deque([(start, freeze(start), steps, bounds.faults, bounds.races, 0)])
        seen = {(queue[0][1], bounds.faults, bounds.races)}
        while queue:
            state, key, steps, faults, races, level = queue.popleft()
            if level == depth:
                break
            self.hurry()
            for op, args in self.calls(state):
                read, results, broken = self.expand(state, key, op, args, faults, races)
                self.reached |= read.keys()
                if trail is not None:
                    trail.append((read, (state, key, op, args, faults, races)))
                if broken:
                    return Case([*steps, [op, args, results[-1][0]]])
                for events, after, after_key, f, r, _ in results:
                    if (after_key, f, r) not in seen and all(len(rows) <= bounds.rows for rows in after["t"].values()):
                        seen.add((after_key, f, r))
                        if len(seen) < bounds.max_states:
                            queue.append((after, after_key, [*steps, [op, args, events]], f, r, level + 1))
        self.states = len(seen)
        return None

    def learn(self, case: Case) -> Nogood:
        """Rule out every program that fails this case for the same reason."""
        self.play(case)
        for slot in sorted(self.seen):
            if self.slots[slot].plain:
                self.hidden.add(slot)
                if self.play(case) is None:
                    self.hidden.discard(slot)
        self.same = {}
        broken = self.play(case)
        parts = {s: frozenset(self.same[s]) for s in self.seen - self.hidden}
        self.hidden, self.same = set(), None
        assert broken
        return Nogood(parts, frozenset([broken]))


def solve(sizes: list[int], nogoods: list[Nogood], hurry: Any) -> list[int] | Nogood:
    """The first pick, in order, that no nogood rules out; else a nogood without slots."""
    by_last: list[list[Nogood]] = [[] for _ in sizes]
    for nogood in nogoods:
        if not nogood.parts:
            return nogood
        by_last[max(nogood.parts)].append(nogood)
    pick, blame = [0] * len(sizes), [Nogood({}) for _ in sizes]
    i = 0
    while i < len(sizes):
        hurry()
        while pick[i] < sizes[i]:
            hit = next((n for n in by_last[i] if n.applies(pick)), None)
            if not hit:
                break
            parts = dict(blame[i].parts)
            for slot in hit.parts.keys() - {i}:
                parts[slot] = parts.get(slot, hit.parts[slot]) & hit.parts[slot]
            blame[i] = Nogood(parts, blame[i].why | hit.why)
            pick[i] += 1
        if pick[i] < sizes[i]:
            i += 1
            continue
        nogoods.append(blame[i])
        if not blame[i].parts:
            return blame[i]
        back = max(blame[i].parts)
        by_last[back].append(blame[i])
        for k in range(back + 1, i + 1):
            pick[k], blame[k] = 0, Nogood({})
        i = back
    return pick


# -- the search ---------------------------------------------------------------


def rank(clause: str) -> int:
    """How much a clause says about why something is wrong."""
    return next((i for i, kind in enumerate(("invariant ", "flow ", "test ")) if clause.startswith(kind)), 3)


class Search:
    def __init__(self, lang: Language, config: dict[str, Any], tests: list[dict[str, Any]], runs: list[Any] = ()) -> None:
        self.engine = Engine(lang, config, tests)
        self.sizes = [len(s.options) for s in lang.slots]
        self.nogoods: list[Nogood] = []
        self.cases = [*self.engine.tests, *(Case(steps) for steps in runs)]
        self.tried = 0

    def refuted(self) -> Case | None:
        """The first known case that breaks the current pick."""
        pick = self.engine.pick
        for case in self.cases:
            if any(all(pick[s] == o for s, o in p.items()) for p in case.passed):
                continue
            if self.engine.play(case):
                self.cases.remove(case)
                self.cases.insert(0, case)
                return case
            case.passed.append({s: pick[s] for s in self.engine.seen})
        return None

    def settle(self, nogoods: list[Nogood]) -> Nogood | None:
        """Pick the first program that the known cases do not refute; or say why there is none."""
        while True:
            pick = solve(self.sizes, nogoods, self.engine.hurry)
            if isinstance(pick, Nogood):
                return pick
            self.engine.pick = pick
            self.tried += 1
            if not (case := self.refuted()):
                return None
            nogoods.append(self.engine.learn(case))

    def run(self, seconds: float, confirm: Any) -> str:
        engine, depth = self.engine, 1
        engine.deadline = time.monotonic() + seconds
        try:
            while True:
                if dead := self.settle(self.nogoods):
                    raise SpecError(self.explain(dead))
                if case := engine.hunt(depth):
                    self.cases.insert(0, case)
                elif depth < engine.bounds.depth - 1:
                    depth += 1
                else:
                    ok, report = confirm()
                    if ok:
                        if self.unreached() and engine.hunt(depth + 1) is None and (missing := self.unreached()):
                            raise SpecError(
                                "NOT IMPLEMENTED: no run within the bounds gets to these points, so nothing decides what happens there:\n"
                                + "\n".join(f"  {m}" for m in missing)
                                + "\nGive explore.json a `seed`, `samples` or `bounds` that lead there, or add a test."
                            )
                        return report
                    if not (case := engine.hunt(engine.bounds.depth)):
                        raise SpecError(f"the search and the checker disagree; this is a bug in goals:\n{report}")
                    self.cases.insert(0, case)
        except OutOfTime:
            raise SpecError(
                f"NOT IMPLEMENTED: the search stopped after {seconds:.0f} s and {self.tried} programs, with no result. "
                "Say more in the outcomes, or give it longer."
            ) from None

    def example(self) -> Case | None:
        """The most telling of the known cases that break the current pick."""
        broken = {self.engine.play(case) or "": case for case in reversed(self.cases)}
        broken.pop("", None)
        return broken[min(broken, key=rank)] if broken else None

    def explain(self, dead: Nogood) -> str:
        """Leave out the clauses that are not needed for the conflict, then show one of the others at work."""
        engine, dropped = self.engine, set()
        needed: dict[str, list[int]] = {}  # with a program that breaks this clause only
        engine.deadline = min(engine.deadline, time.monotonic() + 20)
        steps = sorted((case.steps for case in self.cases if not case.test), key=lambda steps: sum(1 + len(s[2]) for s in steps))
        order = lambda c: (" stops with " in c, c.startswith("invariant"), c)
        unsure: list[str] = []
        while rest := sorted(dead.why - set(needed), key=order):
            engine.ignore(dropped | {rest[0]})
            self.cases = [*(Case(t.steps, True) for t in engine.tests), *map(Case, steps)]
            nogoods = [n for n in self.nogoods if not n.why & engine.ignored]
            known = len(nogoods)
            try:
                without = self.settle(nogoods)
            except OutOfTime:
                unsure = rest
                break
            self.nogoods += nogoods[known:]
            if without:
                dead, dropped = without, set(engine.ignored)
            else:
                needed[rest[0]] = list(engine.pick)
        out = [
            "NOT IMPLEMENTED: no program that the search can write satisfies all of these together:",
            *(f"  {c}" for c in needed),
        ]
        out += [f"  {c} (perhaps not needed for the conflict)" for c in unsure]
        engine.ignore(dropped)
        ranked, called = sorted(needed, key=rank), {}
        for clause in ranked[: 2 if ranked and ranked[0].startswith("test ") else 1]:
            engine.pick = needed[clause]
            if case := next((c for c in [*map(Case, steps), *engine.tests] if engine.play(c) == clause), None):
                out += [f"What satisfies the others breaks `{clause}` here:", *text_of(case, engine)]
                called |= dict.fromkeys(case.operations())
        limits = [f"  {op}: {', '.join(what)}" for op in called if (what := engine.lang.may_change(op))]
        out += ["These operations may only change (what their `after` and `change` lines are about):", *limits] if limits else []
        return "\n".join(out)

    def unreached(self) -> list[str]:
        """Points in the program that no run or test gets to, so nothing decides what happens there."""
        engine = self.engine
        for case in engine.tests:
            engine.play(case)
            engine.reached |= engine.seen
        return list(dict.fromkeys(s.where for i, s in enumerate(engine.slots) if i not in engine.reached))

    def alternatives(self, seconds: float) -> dict[int, list[str | None]]:
        """Other options, one slot at a time, that behave differently and that runs one step shorter do not refute."""
        engine, chosen, self.open = self.engine, list(self.engine.pick), {}
        engine.deadline = time.monotonic() + seconds
        depth, trail, sample = engine.bounds.depth - 1, [], {}
        engine.hunt(depth, trail)
        for slot in range(len(engine.slots)):
            calls = [t for t in trail if slot in t[0]]
            sample |= {id(t): t for t in calls[:: len(calls) // 40 + 1]}
        memo, engine.memo, engine.same = engine.memo, {}, {}
        for case in (*engine.tests, Case(engine.start)):
            engine.play(case)
        for _, call in sample.values():
            engine.expand(*call)
        same, engine.same, engine.memo = engine.same, None, memo
        for slot, options in enumerate(s.options for s in engine.slots):
            if engine.slots[slot].what == GUARD or len(options) == 1:
                continue
            if slot not in same:
                self.open[slot] = ["(not examined, because only the longest runs get here)"]
                continue
            for option in sorted(set(range(len(options))) - same[slot]):  # the others never give another value
                engine.pick = [*chosen[:slot], option, *chosen[slot + 1 :]]
                if len(self.open.get(slot, ())) == 2 or any(n.applies(engine.pick) for n in self.nogoods) or self.refuted():
                    continue
                if case := engine.hunt(depth):
                    self.cases.insert(0, case)
                else:
                    self.open.setdefault(slot, []).append(options[option])
        return self.open


def text_of(case: Case, engine: Engine) -> list[str]:
    broken = engine.play(case)
    if case.test:
        return [f"  test {case.steps['name']!r}: {engine.detail}"]
    lines = []
    for number, (op, args, events) in enumerate(case.steps[: engine.length], 1):
        notes = []
        for said, applied, other in events:
            what = {"unknown": "response lost", "crash": "crash"}.get(said, said)
            if said in ("unknown", "crash"):
                what += ", though it was applied" if applied else ", and it was not applied"
            notes.append(what + (f", meanwhile {other[0]}({_args(other[1])})" if other else ""))
        lines.append(f"  {number}. {op}({_args(args)})" + (f" -> {'; '.join(notes)}" if notes else ""))
    return [*lines, f"  breaks {broken}" + (f" ({engine.detail})" if engine.detail else "")]


# -- on disk ------------------------------------------------------------------


@dataclass
class Found:
    lang: Language
    pick: list[int]
    app: App
    report: str
    open: dict[int, list[str | None]]
    note: str
    search: Search

    def option(self, slot: int) -> str | None:
        return self.lang.slots[slot].options[self.pick[slot]]

    def bodies(self) -> dict[str, str]:
        return {name: self.lang.show(name, self.option) for name in self.lang.operations}


def digest(*parts: Any) -> str:
    code = [p.read_bytes() for folder in (Path(__file__).parent, Path(ifl.__file__).parent) for p in sorted(folder.glob("*.py"))]
    return hashlib.sha256(b"\0".join([*code, json.dumps(parts).encode()])).hexdigest()


def pack(steps: list[Any]) -> list[Any]:
    plain = lambda args: {k: encode(v) for k, v in args.items()}
    return [[op, plain(a), [[s, d, o and [o[0], plain(o[1])]] for s, d, o in ev]] for op, a, ev in steps]


def unpack(steps: list[Any], app: App) -> list[Any]:
    def args(op: str, given: dict[str, Any]) -> dict[str, Any]:
        params = app.operations[op][0]
        if set(given) != set(params):
            raise KeyError(op)
        return {k: app.schema.decode(params[k], v) for k, v in given.items()}

    return [[op, args(op, a), [[s, d, o and (o[0], args(*o))] for s, d, o in ev]] for op, a, ev in steps]


def implement(directory: Path, text: str | None = None, seconds: float = 120, keep: bool = True) -> Found:
    """Find the implementation, or take the one on record if nothing it depends on has changed.

    `text` is a specification to use instead of the one in the directory."""

    def read(name: str, default: Any) -> Any:
        try:
            return json.loads((directory / name).read_text()) if (directory / name).exists() else default
        except json.JSONDecodeError as exc:
            raise SpecError(f"{name} is not valid JSON: {exc}") from None

    text = (directory / FILE).read_text() if text is None else text
    config, tests = read("explore.json", {}), read("tests.json", [])
    lang = Language(text)
    try:
        old = read(FOUND, {})
    except SpecError:
        old = {}
    key = digest(text, config, tests)
    search = Search(lang, config, tests)
    engine = search.engine
    intact = bool(old) and old.pop("seal", "") == digest(old)
    if intact and old["config"] == digest(config):
        for steps in old["runs"]:
            try:
                search.cases.append(Case(unpack(steps, engine.app)))
            except (KeyError, ValueError, TypeError):
                pass
    if intact and old["key"] == key:
        engine.pick = [s.options.index(o) for s, o in zip(lang.slots, old["pick"], strict=True)]
        found = Found(lang, engine.pick, None, old["report"], {int(k): v for k, v in old["open"].items()}, "on record", search)
        found.app = lang.app(found.option)
        return found
    begun = time.monotonic()
    found = Found(lang, [], None, "", {}, "", search)

    def confirm() -> tuple[bool, str]:
        found.pick = engine.pick
        found.app = lang.app(found.option)
        # A dead end is for `check` to report. The search cannot choose other steps because of it.
        return check_app(found.app, directory, progress=False)

    found.report = search.run(seconds, confirm)
    took = time.monotonic() - begun
    found.pick = list(engine.pick)
    found.note = f"found in {took:.1f} s after {search.tried} programs"
    try:
        search.alternatives(min(seconds, 20))
    except OutOfTime:
        found.note += "; there was no time to look for every other choice"
    engine.pick, found.open = found.pick, search.open
    if keep:
        record(directory, key, digest(config), found)
    return found


def replace(path: Path, text: str) -> None:
    draft = path.with_name(path.name + ".new")
    draft.write_text(text)
    draft.replace(path)


def record(directory: Path, key: str, config: str, found: Found) -> None:
    """Keep the result, and the runs that led to it: they make the next search short."""
    out = {
        "note": "Written by goals. Edits are ignored: change program.goals instead.",
        "key": key,
        "config": config,
        "pick": [found.option(i) for i in range(len(found.pick))],
        "open": found.open,
        "report": found.report,
        "bodies": found.bodies(),
        "runs": [pack(c.steps) for c in found.search.cases if not c.test],
    }
    try:
        replace(directory / FOUND, json.dumps({**out, "seal": digest(out)}) + "\n")
    except OSError:  # a read-only directory only costs time
        pass
