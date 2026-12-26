"""Execution model and bounded explorer, shared by every representation.

Nothing here knows any language's syntax. An `App` is a schema plus Python
callables; each language compiles to one, and a hand-written Python module can be
loaded as one. That is deliberate: when representations are compared, they run on
the same semantics and are checked by the same explorer.

Semantics:
  * Writes between two effects form one transaction. Failing rolls back the
    current transaction only; everything before the last effect stays.
  * An effect reaches outside the program. The caller sees a declared outcome or
    `unknown` (the response was lost, so it may or may not have been applied).
  * A crash, or another operation running, can only happen at an effect. The other
    operation runs after the effect has taken place and before the caller learns
    of it; one that runs before the effect lands is not modelled.
  * Invariants must hold at every point another party could observe: just before
    an effect, just after it, and when an operation ends.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from itertools import islice, product
from typing import Any, Callable

from .values import Schema, encode, parse_type

State = dict[str, dict[str, Any]]


class Fail(Exception):
    """An operation refusing its request with a stable error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Exhausted(Exception):
    """The step budget ran out: probably an endless loop or recursion."""


class Crash(BaseException):
    """The process died. BaseException, so application code cannot catch it."""


class Violation(BaseException):
    """An invariant, flow or `ensures` does not hold."""

    def __init__(self, name: str, detail: str = "") -> None:
        super().__init__(name)
        self.name, self.detail = name, detail


class Undecided(BaseException):
    """Execution reached a `?hole`. `known` is what could be used to decide it."""

    def __init__(self, name: str, known: dict[str, Any]) -> None:
        super().__init__(name)
        self.name, self.known = name, known
        self.waiting: list[str] = []  #: what is left to do, innermost first; filled in by the interpreter

    def text(self) -> str:
        return f"stops at the open decision ?{self.name}" + (f" with {_args(self.known)}" if self.known else "")


def explain(exc: BaseException) -> str:
    """An error in a program on one line, in the language's terms where it has any."""
    if isinstance(exc, ZeroDivisionError):
        return "division by zero"
    if isinstance(exc, Violation):
        return f"violated {exc.name} {exc.detail}".rstrip()
    return str(exc) if isinstance(exc, (IndexError, ValueError, Exhausted, AssertionError)) else f"{type(exc).__name__}: {exc}"


class Open(str):
    """A test result that is neither a pass nor a failure: a hole was reached."""


@dataclass
class App:
    #: table -> field -> (type, default); a default of `...` means required
    tables: dict[str, dict[str, tuple[str, Any]]]
    #: effect -> (parameter -> type, declared outcomes)
    effects: dict[str, tuple[dict[str, str], tuple[str, ...]]]
    #: operation -> (parameter -> type, callable(world, **args))
    operations: dict[str, tuple[dict[str, str], Callable[..., Any]]]
    #: functions: like operations, but they only read
    functions: dict[str, tuple[dict[str, str], Callable[..., Any]]] = field(default_factory=dict)
    invariants: dict[str, Callable[["World"], bool]] = field(default_factory=dict)
    schema: Schema = field(default_factory=lambda: Schema({}, {}))
    #: (table, field) -> allowed (from, to) pairs
    flows: dict[tuple[str, str], frozenset[tuple[str, str]]] = field(default_factory=dict)
    #: law -> (parameter -> type, does it apply?, does it hold?)
    laws: dict[str, tuple[dict[str, str], Callable[..., bool], Callable[..., bool]]] = field(default_factory=dict)
    world: type["World"] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        self.world = self.world or World

    def empty_state(self) -> State:
        return {"t": {t: {} for t in self.tables}, "l": {e: [] for e in self.effects}}


def copy_state(s: State) -> State:
    """Rows and applied calls are replaced, never changed, so they are shared."""
    return {"t": {t: dict(rows) for t, rows in s["t"].items()}, "l": {e: list(c) for e, c in s["l"].items()}}


def freeze(s: State) -> tuple:
    return (
        tuple(tuple((i, tuple(r.values())) for i, r in rows.items()) for rows in s["t"].values()),
        tuple(tuple(tuple(c.values()) for c in calls) for calls in s["l"].values()),
    )


class World:
    """What an operation body is given: tables, effects, and nothing else.

    A reference is a row id. Applied effects are dicts that are never changed."""

    def __init__(self, app: App, state: State, env: Any, fuel: int = 1_000_000) -> None:
        self.app, self.state, self.env, self.fuel = app, state, env, fuel
        self._saved = copy_state(state)

    def tick(self) -> None:
        self.fuel -= 1
        if self.fuel < 0:
            raise Exhausted("did not finish within the step budget")

    def hole(self, name: str, known: dict[str, Any]) -> Any:
        raise Undecided(name, known)

    # -- tables
    def rows(self, table: str) -> tuple[str, ...]:
        return tuple(self.state["t"][table])

    def read(self, table: str, id: str, name: str) -> Any:
        return self.state["t"][table][id][name]

    def moved(self, place: tuple[str, str, str]) -> None:
        """A row left this value (table, field, value) of its flow. The explorer wants to know, nobody else does."""
        if (seen := getattr(self.env, "moved", None)) is not None:
            seen.add(place)

    def exists(self, table: str, id: Any) -> None:
        if id not in self.state["t"][table]:
            raise Fail("not_found")

    def insert(self, table: str, /, **values: Any) -> str:
        schema = self.app.tables[table]
        if unknown := set(values) - set(schema):
            raise TypeError(f"{table} has no field {sorted(unknown)}")
        row = {}
        for name, (_, default) in schema.items():
            if name not in values and default is ...:
                raise TypeError(f"insert into {table} needs {name!r}")
            row[name] = values.get(name, default)
        rows = self.state["t"][table]
        id = f"{table}-{len(rows) + 1}"
        rows[id] = row
        return id

    def write(self, table: str, id: str, name: str, value: Any) -> None:
        rows = self.state["t"][table]
        if name not in rows[id]:
            raise TypeError(f"{table} has no field {name!r}")
        old = rows[id][name]
        flow = self.app.flows.get((table, name))
        if flow is not None and value != old and (old, value) not in flow:
            raise Violation(f"flow {table}.{name}", f"{id} went from {old} to {value}")
        if flow is not None and value != old:
            self.moved((table, name, old))
        rows[id] = {**rows[id], name: value}

    # -- effects
    def applied(self, effect: str) -> tuple[dict[str, Any], ...]:
        return tuple(self.state["l"][effect])

    def perform(self, effect: str, /, **args: Any) -> str:
        params, _ = self.app.effects[effect]
        if set(args) != set(params):
            raise TypeError(f"{effect} takes {sorted(params)}, got {sorted(args)}")
        self.env.observe(self)
        outcome = self.env.effect(self, effect, {k: args[k] for k in params})
        self._saved = copy_state(self.state)
        return outcome

    def record(self, effect: str, args: dict[str, Any]) -> None:
        self.state["l"][effect].append(args)
        self.env.observe(self)

    def rollback(self) -> None:
        self.state.clear()
        self.state.update(copy_state(self._saved))


def run_call(app: App, state: State, name: str, args: dict[str, Any], env: Any, fuel: int = 1_000_000) -> Any:
    """Run one operation or function in place. Returns its value; raises Fail or Crash."""
    world = app.world(app, state, env, fuel)
    params, body = app.operations.get(name) or app.functions[name]
    try:
        for key, type_ in params.items():
            if type_.startswith("ref ") and not (type_.endswith("?") and args[key] is None):
                world.exists(type_[4:].rstrip("?"), args[key])
        result = body(world, **args)
    except Fail:
        world.rollback()
        env.observe(world)
        raise
    except RecursionError:
        raise Exhausted("recursion too deep") from None
    env.observe(world)
    return result


# -- scripted runs (example tests) --------------------------------------------


class Script:
    """Feeds listed outcomes to an operation: ok, declined, unknown:applied,
    unknown:lost, crash:applied, crash:lost."""

    def __init__(self, outcomes: list[str], check: dict[str, Callable] | None = None) -> None:
        self.outcomes, self.used, self.check = outcomes, 0, check or {}

    def observe(self, world: World) -> None:
        for name, holds in self.check.items():
            fuel = world.fuel
            try:
                ok = holds(world)
            except Undecided:
                continue  # Still check the other invariants and the test's expectations.
            except Exception as exc:  # noqa: BLE001 - a failing check is not an operation refusal
                raise Violation(name, f"could not be evaluated: {explain(exc)}") from exc
            finally:
                world.fuel = fuel
            if not ok:
                raise Violation(name)

    def effect(self, world: World, effect: str, args: dict[str, Any]) -> str:
        if self.used >= len(self.outcomes):
            raise AssertionError(f"unexpected effect {effect}({_args(args)})")
        kind, _, fate = self.outcomes[self.used].partition(":")
        self.used += 1
        if kind == "ok" or fate == "applied":
            world.record(effect, args)
        if kind == "crash":
            raise Crash
        return kind


def run_scenario(app: App, scenario: dict[str, Any], check: bool = False) -> str | None:
    """Return None if the scenario passes, else what went wrong."""
    state = app.empty_state()
    for number, step in enumerate(scenario["steps"], 1):
        where = f"step {number}"
        if "call" in step:
            env = Script(step.get("effects", []), app.invariants if check else None)
            where += f" {step['call']}({_args(step['args'])})"
            got: Any = None
            params = (app.operations.get(step["call"]) or app.functions.get(step["call"], [None]))[0]
            if params is None or set(step["args"]) != set(params):
                return f"{where}: there is no {step['call']}({', '.join(step['args'])})"
            try:
                args = {k: app.schema.decode(params[k], v) for k, v in step["args"].items()}
                got = encode(run_call(app, state, step["call"], args, env))
                outcome = "returned"
            except Fail as exc:
                got, outcome = exc.code, "failed"
            except Crash:
                outcome = "crashed"
            except Undecided as exc:
                return Open(f"{where}: {exc.text()}")
            except (Violation, Exception) as exc:  # noqa: BLE001 - reported, not swallowed
                return f"{where}: {explain(exc)}"
            if env.used < len(env.outcomes):
                return f"{where}: performed {env.used} effect(s), expected {len(env.outcomes)}"
            if "fails" in step and (outcome, got) != ("failed", step["fails"]):
                return f"{where}: expected failure {step['fails']!r}, but it {outcome} {got!r}"
            if "fails" not in step and outcome == "failed":
                return f"{where}: failed with {got!r}"
            if "returns" in step and got != step["returns"]:
                return f"{where}: returned {got!r}, expected {step['returns']!r}"
        for path, want in step.get("expect", {}).items():
            id, _, name = path.partition(".")
            have = encode(state["t"].get(id.rsplit("-", 1)[0], {}).get(id, {}).get(name, "<missing>"))
            if have != want:
                return f"{where}: {path} is {have!r}, expected {want!r}"
        for effect, want in step.get("applied", {}).items():
            if (have := len(state["l"].get(effect, []))) != want:
                return f"{where}: {effect} was applied {have} time(s), expected {want}"
    return None


# -- bounded exploration ------------------------------------------------------


@dataclass
class Bounds:
    depth: int = 4  #: top-level calls after the seed
    faults: int = 1  #: lost responses or crashes per trace
    races: int = 1  #: operations that run while an effect is in flight, per trace
    rows: int = 2  #: rows per table that calls may create
    max_states: int = 60_000
    fuel: int = 20_000  #: steps per call


@dataclass
class Report:
    states: int
    calls: int
    complete: bool
    violation: str | None = None
    detail: str = ""
    trace: list[str] = field(default_factory=list)
    #: hole -> (calls that stopped there, the first of them)
    undecided: dict[str, tuple[int, list[str]]] = field(default_factory=dict)
    #: values that a flow allows to change and that no call changed
    unused: list[str] = field(default_factory=list)

    def text(self) -> str:
        if self.violation:
            steps = "\n".join(f"  {i}. {s}" for i, s in enumerate(self.trace, 1))
            return f"VIOLATED {self.violation} {self.detail}".rstrip() + f"\n{steps}"
        note = "" if self.complete else " (stopped at the state limit; deeper traces unchecked)"
        lines = [f"no violation in {self.states} states, {self.calls} calls{note}"]
        for name, (calls, trace) in self.undecided.items():
            lines.append(f"  {calls} calls stopped at ?{name} and say nothing about what follows, first: {'; '.join(trace)}")
        lines += [f"  no operation changes {value}, although the flow allows it" for value in self.unused]
        return "\n".join(lines)


class _Search:
    def __init__(self, app: App, checks: dict[str, Callable], calls: Any) -> None:
        self.app, self.checks, self.calls = app, checks, calls
        self.picks: list[list[int]] = []
        self.at = self.faults = self.races = 0
        self.nested = False
        self.log: list[str] = []
        self.held: set[tuple] = set()  #: states in which every invariant held
        self.moved: set[tuple] = set()  #: (table, field, value): some call took a row from this value of a flow to another

    def pick(self, n: int) -> int:
        if self.at == len(self.picks):
            self.picks.append([0, n])
        self.at += 1
        return self.picks[self.at - 1][0]

    def advance(self) -> bool:
        while self.picks and self.picks[-1][0] + 1 >= self.picks[-1][1]:
            self.picks.pop()
        if self.picks:
            self.picks[-1][0] += 1
        return bool(self.picks)

    def observe(self, world: World) -> None:
        if (state := freeze(world.state)) in self.held:
            return
        for name, holds in self.checks.items():
            try:
                ok = holds(world)
            except Exception as exc:  # noqa: BLE001
                raise Violation(name, f"could not be evaluated: {exc!r}") from exc
            if not ok:
                raise Violation(name)
        self.held.add(state)

    def effect(self, world: World, effect: str, args: dict[str, Any]) -> str:
        options = [(o, o == "ok", False) for o in self.app.effects[effect][1]]
        if self.faults and not self.nested:
            options += [("unknown", True, False), ("unknown", False, False)]
            options += [("crash", True, True), ("crash", False, True)]
        said, applied, crash = options[self.pick(len(options))]
        if said in ("unknown", "crash"):
            self.faults -= 1
        note = "" if said == "ok" else f" -> {said}"
        if said in ("unknown", "crash"):
            note += ", though it was applied" if applied else ", and it was not applied"
        self.log.append(f"{effect}({_args(args)}){note}")
        if applied:
            world.record(effect, args)
        if self.races and not self.nested and not crash:
            calls = self.calls(world.state)
            choice = self.pick(len(calls) + 1)
            if choice:
                op, call_args = calls[choice - 1]
                self.races -= 1
                self.nested = True
                self.meanwhile(world, op, call_args)
                self.nested = False
        if crash:
            raise Crash
        return said

    def meanwhile(self, world: World, op: str, args: dict[str, Any]) -> str:
        """Another operation runs while an effect is under way."""
        code = ""
        self.log.append(f"meanwhile {op}({_args(args)}) [")
        try:
            run_call(self.app, world.state, op, args, self, world.fuel)
        except Fail as exc:
            self.log.append(f"fails {exc.code}")
            code = exc.code
        self.log.append("]")
        return code


class _Progress:
    """Looks for rows whose flow says that they may still change, while no operation changes them any more.

    A row counts as stuck if no sequence of `AHEAD` calls, all of them answered, moves it on. That is a violation if
    other rows do get away from the same value. If none ever does, the flow promises something that is not written yet."""

    AHEAD = 2

    def __init__(self, app: App, calls: Any, search: _Search, fuel: int) -> None:
        self.app, self.calls, self.search, self.fuel = app, calls, search, fuel
        self.open = {key: {old for old, _ in pairs} for key, pairs in app.flows.items()}
        self.known: set[tuple] = set()
        self.last: dict[tuple, str] = {}  #: (table, field, value) -> the operation that last moved such a row
        self.stuck: dict[tuple, tuple[str, list[str]]] = {}  #: the same -> the first row that is stuck there, and how

    def look(self, state: State, trace: tuple[str, ...]) -> None:
        if not self.open or (key := freeze(state)) in self.known:
            return
        self.known.add(key)
        for (table, name), values in self.open.items():
            for id, row in state["t"][table].items():
                at = (table, name, row[name])
                if row[name] in values and at not in self.stuck and not self.moves(state, (table, id, name), row[name], self.AHEAD):
                    self.stuck[at] = (id, list(trace))

    def verdict(self) -> tuple[tuple[str, str, list[str]] | None, list[str]]:
        """The first dead end, and the changes that nothing makes."""
        for (table, name, value), (id, trace) in self.stuck.items():
            if (table, name, value) in self.search.moved:
                text = f"{id} is stuck: its {name} is {encode(value)}, and no operation changes that any more"
                return (f"flow {table}.{name}", text, trace), []
        return None, [f"{table}.{name} from {encode(value)}" for table, name, value in self.stuck]

    def moves(self, state: State, at: tuple[str, str, str], value: Any, ahead: int) -> bool:
        table, id, name = at
        first = self.last.get((table, name, value))
        after = []
        for op, args in sorted(self.calls(state), key=lambda call: call[0] != first):
            for new in self.results(state, op, args):
                if new is None or new["t"][table][id][name] != value:
                    self.last[table, name, value] = op
                    return True
                after.append(new)
        return ahead > 1 and any(self.moves(s, at, value, ahead - 1) for s in {freeze(s): s for s in after}.values())

    def results(self, state: State, op: str, args: dict[str, Any]) -> Any:
        """Every state that one call can lead to when all its effects are answered and nothing else runs.
        None stands for a call that did not end properly."""
        search = self.search
        search.picks = []
        while True:
            after = copy_state(state)
            search.at, search.faults, search.races, search.nested, search.log = 0, 0, 0, False, []
            try:
                run_call(self.app, after, op, args, search, self.fuel)
                yield after
            except Fail:
                pass
            except (Undecided, Violation, Exception):  # unknown, or wrong and reported by the search itself: no dead end
                yield None
            if not search.advance():
                return


def _args(args: dict[str, Any]) -> str:
    return ", ".join(f"{k}={encode(v)}" for k, v in args.items())


def _domain(app: App, samples: dict[str, list], op: str, name: str, type_: str, state: State) -> list:
    for key in (f"{op}.{name}", name):
        if key in samples:
            return [app.schema.decode(type_, v) for v in samples[key]]
    small = {"int": [1, 2], "text": ["a"], **samples}
    return app.schema.samples(parse_type(type_), small, lambda table: list(state["t"][table]))


def explore(
    app: App,
    seed: list[dict[str, Any]] = (),
    samples: dict[str, list] | None = None,
    bounds: Bounds = Bounds(),
    invariants: set[str] | None = None,
    operations: set[str] | None = None,
    progress: bool = False,
) -> Report:
    """Breadth-first search for a shortest trace that breaks an invariant or, with `progress`, leaves a row stuck.

    This is bounded testing of every combination within `bounds`, not a proof.
    """
    checks = {n: f for n, f in app.invariants.items() if invariants is None or n in invariants}
    ops = {n: p for n, (p, _) in app.operations.items() if operations is None or n in operations}
    if not ops:
        return Report(0, 0, True)

    known_calls: dict[tuple, list[tuple[str, dict[str, Any]]]] = {}

    def calls(state: State) -> list[tuple[str, dict[str, Any]]]:
        """Every call worth trying. It depends only on which rows exist."""
        key = tuple(map(len, state["t"].values()))
        if key not in known_calls:
            found = known_calls[key] = []
            for op, params in ops.items():
                domains = [_domain(app, samples or {}, op, name, type_, state) for name, type_ in params.items()]
                found += [(op, dict(zip(params, values))) for values in product(*domains)]
        return known_calls[key]

    search = _Search(app, checks, calls)
    start = app.empty_state()
    trace0: list[str] = []
    for step in seed:
        params = app.operations[step["call"]][0]
        args = {k: app.schema.decode(params[k], v) for k, v in step["args"].items()}
        run_call(app, start, step["call"], args, Script(step.get("effects", [])))
        trace0.append(f"{step['call']}({_args(step['args'])})")
    undecided: dict[str, tuple[int, list[str]]] = {}
    queue = deque([(start, tuple(trace0), bounds.faults, bounds.races, 0)])
    seen = {(freeze(start), bounds.faults, bounds.races)}
    made = 0
    settled = _Progress(app, calls, search, bounds.fuel) if progress else None
    while queue:
        state, trace, faults, races, depth = queue.popleft()
        if settled:
            settled.look(state, trace)
        if depth == bounds.depth:
            continue
        for op, args in calls(state):
            search.picks = []
            while True:
                made += 1
                after = copy_state(state)
                search.at, search.faults, search.races = 0, faults, races
                search.nested, search.log = False, []
                end = ""
                broken = open_ = None
                try:
                    run_call(app, after, op, args, search, bounds.fuel)
                except Fail as exc:
                    end = f" fails {exc.code}"
                except Crash:
                    end = " crashes"
                except Undecided as exc:
                    open_ = exc
                    end = f" stops at ?{exc.name}"
                except Violation as exc:
                    broken = exc
                except Exception as exc:  # noqa: BLE001
                    broken = Violation("internal error", explain(exc))
                inner = f": {'; '.join(search.log)}" if search.log else ""
                line = f"{op}({_args(args)}){inner}{end}"
                if broken:
                    return Report(len(seen), made, True, broken.name, broken.detail, [*trace, line])
                if open_:  # what would come next is unknown, so do not go on from here
                    count, first = undecided.get(open_.name, (0, [*trace, line]))
                    undecided[open_.name] = (count + 1, first)
                    if search.advance():
                        continue
                    break
                grown = any(len(rows) > bounds.rows for rows in after["t"].values())
                key = (freeze(after), search.faults, search.races)
                if key not in seen and not grown:
                    seen.add(key)
                    if len(seen) >= bounds.max_states:
                        dead_end, unused = settled.verdict() if settled else (None, [])
                        return Report(len(seen), made, False, *(dead_end or ()), unused=unused)
                    queue.append((after, (*trace, line), search.faults, search.races, depth + 1))
                if not search.advance():
                    break
    dead_end, unused = settled.verdict() if settled else (None, [])
    if dead_end:
        return Report(len(seen), made, True, *dead_end)
    return Report(len(seen), made, True, undecided=undecided, unused=unused)


def explore_functions(
    app: App, names: set[str], samples: dict[str, list] | None = None, limit: int = 400
) -> tuple[Report | None, dict[str, int]]:
    """Call functions on sampled arguments, looking for a broken `ensures` or an
    error. Functions that need rows are left out: there is no state to read."""
    counts: dict[str, int] = {}
    for name in sorted(names):
        params, _ = app.functions[name]
        given = {"int": [0, 1, 2, -1, 7], "text": ["", "a", "a b", "b"], **(samples or {})}
        domains = [_domain(app, given, name, k, t, app.empty_state()) for k, t in params.items()]
        counts[name] = 0
        for values in islice(product(*domains), limit):
            args = dict(zip(params, values))
            counts[name] += 1
            try:
                run_call(app, app.empty_state(), name, args, _Search(app, {}, None), 20_000)
            except (Fail, Undecided):
                pass
            except (Violation, Exception) as exc:  # noqa: BLE001
                detail = exc.detail if isinstance(exc, Violation) else explain(exc)
                what = exc.name if isinstance(exc, Violation) else "internal error"
                return Report(0, counts[name], True, what, detail, [f"{name}({_args(args)})"]), counts
    return None, counts
