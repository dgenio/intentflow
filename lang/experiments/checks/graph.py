"""Everything a program can do within small bounds, as a graph that a check can read.

States are what the tables hold and which effects took place. Steps are calls. Every notation of the arena compiles to the same `App`,
so the graph does not show in which language a program was written.
"""

from __future__ import annotations

import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ifl.values import encode  # noqa: E402
from ifl.world import App, Bounds, Crash, Fail, Violation, _domain, _Search, copy_state, freeze, run_call  # noqa: E402


@dataclass(frozen=True)
class Event:
    """Something that happened during a call."""

    kind: str  #: "effect", or "meanwhile" for another operation that ran while an effect was under way
    name: str  #: of the effect or operation
    args: dict[str, Any]
    answer: str  #: "ok" or another declared outcome, "unknown", "crash"; for "meanwhile": "returned" or "failed CODE"
    done: bool  #: did the effect take place?


@dataclass(frozen=True)
class Step:
    """One call from one state."""

    before: int
    call: str
    args: dict[str, Any]
    result: str  #: "returned", "failed CODE" or "crashed"
    value: Any
    events: tuple[Event, ...]
    after: int

    @property
    def calm(self) -> bool:
        """Nothing was lost, nothing crashed and nothing else ran."""
        return all(e.kind == "effect" and e.answer not in ("unknown", "crash") for e in self.events)

    def __str__(self) -> str:
        args = ", ".join(f"{k}={v}" for k, v in self.args.items())
        inner = "; ".join(f"{e.kind} {e.name}: {e.answer}" + (", took place" if e.kind == "effect" and e.done and e.answer != "ok" else "") for e in self.events)
        return f"{self.call}({args})" + (f" [{inner}]" if inner else "") + f" -> {self.result}" + (f" {self.value}" if self.value is not None else "")


@dataclass
class State:
    tables: dict[str, dict[str, dict[str, Any]]]  #: table -> row id -> field -> value; references are row ids, enum values their names
    effects: dict[str, list[dict[str, Any]]]  #: effect -> arguments of each time it took place
    depth: int  #: calls since the start


@dataclass
class Graph:
    states: list[State]  #: states[0] is the start
    steps: list[Step]
    tables: dict[str, dict[str, str]]  #: table -> field -> type, such as "int", "text", "bool", "ref Order", "Status"
    flows: dict[tuple[str, str], set[tuple[str, str]]]  #: (table, field) -> changes that are allowed
    effects: dict[str, dict[str, str]]  #: effect -> parameter -> type
    operations: dict[str, dict[str, str]]
    functions: dict[str, dict[str, str]]  #: they only read
    out: dict[int, list[Step]] = field(default_factory=dict)  #: state -> steps from it; empty for states at the last depth
    _app: Any = None
    _raw: list[Any] = field(default_factory=list)
    _how: dict[int, Step] = field(default_factory=dict)
    _number: dict[Any, int] = field(default_factory=dict)

    def way(self, state: int) -> list[Step]:
        """A shortest way from the start to a state."""
        steps: list[Step] = []
        while state in self._how:
            steps.insert(0, self._how[state])
            state = steps[0].before
        return steps

    def run(self, state: int, call: str, **args: Any) -> tuple[str, Any, State]:
        """Make a call from a state, with every effect answered "ok" and nothing else running: (result, value, new state).
        Works for operations and functions, also from states at the last depth."""
        app = self._program()
        result, value, _, after = _perform(app, self._raw[state], call, _decode(app, call, args), _Search(app, {}, None))
        return result, value, _show(after, self.states[state].depth + 1)

    def calls(self, state: int) -> list[tuple[str, dict[str, Any]]]:
        """The calls that were tried from states with these rows."""
        return [(op, {k: encode(v) for k, v in args.items()}) for op, args in _calls(self._program(), self._raw[state], self._samples)]

    _samples: dict[str, list] = field(default_factory=dict)
    _source: tuple[str, dict[str, str]] = ("", {})

    def _program(self) -> App:
        if self._app is None:
            self._app = program(*self._source)
        return self._app

    def __getstate__(self) -> dict[str, Any]:
        return {**self.__dict__, "_app": None, "_number": {}}


def program(language: str, files: dict[str, str]) -> App:
    """Compile a program of any notation of the arena from its files."""
    import importlib
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            Path(tmp, name).write_text(text)
        if language == "ifl":
            from ifl.host import compile_program
            from ifl.project import Project

            return compile_program(Project(tmp).head())[0]
        if language == "python":
            from arena.python import host

            sys.modules["host"] = host
            return host.load(tmp)
        return importlib.import_module(f"arena.rivals.{language}.lang").load(tmp)


def _show(raw: Any, depth: int) -> State:
    return State(
        {t: {i: {k: encode(v) for k, v in r.items()} for i, r in rows.items()} for t, rows in raw["t"].items()},
        {e: [{k: encode(v) for k, v in c.items()} for c in calls] for e, calls in raw["l"].items()},
        depth,
    )


def _decode(app: App, call: str, args: dict[str, Any]) -> dict[str, Any]:
    params = (app.operations.get(call) or app.functions[call])[0]
    return {k: app.schema.decode(params[k], v) for k, v in args.items()}


def _calls(app: App, raw: Any, samples: dict[str, list]) -> list[tuple[str, dict[str, Any]]]:
    from itertools import product

    found = []
    for op, (params, _) in app.operations.items():
        domains = [_domain(app, samples, op, name, type_, raw) for name, type_ in params.items()]
        found += [(op, dict(zip(params, values))) for values in product(*domains)]
    return found


class _Record(_Search):
    """Notes what happens as data and not as text."""

    def __init__(self, app: App, calls: Any) -> None:
        super().__init__(app, {}, calls)
        self.events: list[Event] = []

    def effect(self, world: Any, effect: str, args: dict[str, Any]) -> str:
        shown = {k: encode(v) for k, v in args.items()}
        before, at = len(world.state["l"][effect]), len(self.events)
        self.log = []
        try:
            answer = super().effect(world, effect, args)
        except Crash:
            self.events.insert(at, Event("effect", effect, shown, "crash", self._done(before, world, effect)))
            raise
        self.events.insert(at, Event("effect", effect, shown, answer, self._done(before, world, effect)))
        return answer

    def meanwhile(self, world: Any, op: str, args: dict[str, Any]) -> str:
        at = len(self.events)
        code = super().meanwhile(world, op, args)
        self.events.insert(at, Event("meanwhile", op, {k: encode(v) for k, v in args.items()}, f"failed {code}" if code else "returned", not code))
        return code

    @staticmethod
    def _done(before: int, world: Any, effect: str) -> bool:
        return len(world.state["l"][effect]) > before


def _perform(app: App, raw: Any, call: str, args: dict[str, Any], env: Any, fuel: int = 20_000) -> tuple[str, Any, Any, Any]:
    after, value = copy_state(raw), None
    try:
        value, result = encode(run_call(app, after, call, args, env, fuel)), "returned"
    except Fail as exc:
        result = f"failed {exc.code}"
    except Crash:
        result = "crashed"
    except Violation as exc:
        result = f"broke {exc.name}"
    except Exception as exc:  # noqa: BLE001
        result = f"stopped: {type(exc).__name__}"
    return result, value, env, after


def explore(language: str, files: dict[str, str], config: dict[str, Any], depth: int = 3, most: int = 4000) -> Graph:
    """`config` is an explore.json: calls that lead to the start, and sample values."""
    app = program(language, files)
    samples, bounds = config.get("samples", {}), Bounds()
    raw = app.empty_state()
    for step in config.get("seed", []):
        result, *_, raw = _perform(app, raw, step["call"], _decode(app, step["call"], step["args"]), _Search(app, {}, None))
    kinds = lambda params: dict(params)  # noqa: E731
    graph = Graph(
        [], [], {t: {f: str(s[0]) for f, s in fields.items()} for t, fields in app.tables.items()},
        {k: {tuple(map(str, p)) for p in pairs} for k, pairs in app.flows.items()},
        {e: kinds(p) for e, (p, _) in app.effects.items()}, {o: kinds(p) for o, (p, _) in app.operations.items()},
        {f: kinds(p) for f, (p, _) in app.functions.items()}, _app=app, _samples=samples, _source=(language, files),
    )  # fmt: skip

    def number(state: Any, at: int) -> tuple[int, bool]:
        key = freeze(state)
        if new := key not in graph._number:
            graph._number[key] = len(graph.states)
            graph.states.append(_show(state, at))
            graph._raw.append(state)
        return graph._number[key], new

    number(raw, 0)
    queue, seen = deque([(0, bounds.faults, bounds.races, 0)]), {(0, bounds.faults, bounds.races)}
    noted: set[tuple] = set()
    record = _Record(app, lambda state: _calls(app, state, samples))
    while queue and len(graph.states) < most:
        at, faults, races, deep = queue.popleft()
        if deep == depth:
            continue
        for op, args in _calls(app, graph._raw[at], samples):
            record.picks = []
            while True:
                record.at, record.faults, record.races, record.nested, record.events = 0, faults, races, False, []
                result, value, _, after = _perform(app, graph._raw[at], op, args, record)
                if any(len(rows) > max(bounds.rows, len(graph._raw[0]["t"][t]) + 1) for t, rows in after["t"].items()):
                    if not record.advance():
                        break
                    continue
                to, new = number(after, deep + 1)
                step = Step(at, op, {k: encode(v) for k, v in args.items()}, result, value, tuple(record.events), to)
                if (key := (at, str(step), to)) not in noted:
                    noted.add(key)
                    graph.steps.append(step)
                    graph.out.setdefault(at, []).append(step)
                if new:
                    graph._how[to] = step
                if (place := (to, record.faults, record.races)) not in seen and not result.startswith(("broke", "stopped")):
                    seen.add(place)
                    queue.append((*place, deep + 1))
                if not record.advance():
                    break
    return graph
