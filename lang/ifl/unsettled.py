"""What does a change decide that nothing written down decides?

Take a changed routine, make a small variant of it (a number one higher, the rows read the other way round, a division
rounded up), and keep the variants that every rule accepts and that behave differently on some small case. Each is a choice
that somebody made. Whether the task settles it only a reader of the task can tell, so the answer is a question.

Tests do not count as rules here. An agent that decides something by itself usually writes a test for it.

This works on any `App`. Where variants come from depends on the language: `variants` below for programs of this one,
`arena/python/variants.py` for Python.
"""

from __future__ import annotations

import json
import os
from collections import deque
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
from typing import Any, Callable, Iterator

from .laws import inputs, show_args, test_law
from .syntax import Expr, Program, parse_expr, show, walk
from .values import Map, encode
from .world import App, Bounds, Fail, State, Undecided, World, _args, _domain, copy_state, explain, explore, freeze, run_call

STATES, CALLS, INPUTS, MOST = 120, 1500, 60, 3
Wrap = Callable[[Callable[..., Any]], Callable[..., Any]]


@dataclass
class Variant:
    routine: str
    what: str  #: how it differs, in words
    rank: int  #: what is most often left open comes first
    app: App
    place: str = ""


@dataclass
class Case:
    """The smallest case found in which two versions of a routine differ."""

    before: tuple[str, ...]
    call: str
    is_: Any
    would_be: Any


class _Quiet:
    """Every effect succeeds with its first outcome."""

    def observe(self, world: World) -> None:
        pass

    def effect(self, world: World, effect: str, args: dict[str, Any]) -> str:
        world.record(effect, args)
        return world.app.effects[effect][1][0]


def outcome(app: App, state: State, name: str, args: dict[str, Any]) -> tuple[Any, State]:
    after = copy_state(state)
    try:
        return encode(run_call(app, after, name, args, _Quiet(), 20_000)), after
    except Fail as exc:
        return f"fails {exc.code}", after
    except (Undecided, Exception) as exc:  # noqa: BLE001 - whatever stops it
        return f"stops: {explain(exc)}", after


def tell_apart(app: App, other: App, name: str, seed: list[dict[str, Any]], samples: dict[str, list]) -> Case | None:
    """Look for a short sequence of calls after which the two versions of `name` differ."""
    params = (app.operations.get(name) or app.functions[name])[0]
    if name in app.functions and not any("ref " in t for t in params.values()):
        if case := tell_apart_plain(app, other, name, samples):
            return case
    start, trace0 = app.empty_state(), []
    for step in seed:
        given = {k: app.schema.decode(app.operations[step["call"]][0][k], v) for k, v in step["args"].items()}
        _, start = outcome(app, start, step["call"], given)
        trace0.append(f"{step['call']}({_args(given)})")
    queue, seen, made = deque([(start, tuple(trace0))]), {freeze(start)}, 0
    while queue and made < CALLS:
        state, trace = queue.popleft()
        for call in [name, *(o for o in app.operations if o != name)]:
            types = (app.operations.get(call) or app.functions[call])[0]
            for values in product(*(_domain(app, samples, call, k, t, state) for k, t in types.items())):
                args = dict(zip(types, values))
                made += 1
                got, after = outcome(app, state, call, args)
                if call == name:
                    would, then = outcome(other, state, call, args)
                    if (got, freeze(after)) != (would, freeze(then)) and "stops" not in (str(got)[:5], str(would)[:5]):
                        if got == would:
                            got, would = changes(state, after), changes(state, then)
                        return Case(trace, f"{call}({_args(args)})", got, would)
                if call in app.operations and len(seen) < STATES and (key := freeze(after)) not in seen:
                    seen.add(key)
                    queue.append((after, (*trace, f"{call}({_args(args)})")))
    return None


def tell_apart_plain(app: App, other: App, name: str, samples: dict[str, list]) -> Case | None:
    """The same without rows, on inputs that every law about these parameters is about."""
    params = app.functions[name][0]
    about = [where for given, where, _ in app.laws.values() if given == params]

    def fits(args: Any) -> bool:
        try:
            return all(where(app.world(app, app.empty_state(), _Quiet(), 20_000), *args.values()) for where in about)
        except Exception:  # noqa: BLE001 - outside of what the law is about
            return False

    for args in inputs(app, params, samples, name, fits, INPUTS):
        got, would = (outcome(a, a.empty_state(), name, args)[0] for a in (app, other))
        if got != would and not any(str(r).startswith(("stops", "fails")) for r in (got, would)):
            return Case((), f"{name}{show_args(args)}", got, would)
    return None


def changes(before: State, after: State) -> str:
    out = []
    for table, rows in after["t"].items():
        for i, row in rows.items():
            old = before["t"][table].get(i)
            if old != row:
                out.append(f"{i} {json.dumps(encode({k: v for k, v in row.items() if not old or old[k] != v}))}")
    return "; ".join(out) or "nothing changes"


# -- variants that need no source


def turned(fn: Callable[..., Any]) -> Callable[..., Any]:
    """The same, except that it reads the rows of every table from last to first."""

    def run(world: World, *args: Any, **named: Any) -> Any:
        rows, world.rows = world.rows, lambda table: rows(table)[::-1]  # type: ignore[method-assign]
        try:
            return fn(world, *args, **named)
        finally:
            world.rows = rows  # type: ignore[method-assign]

    return run


def swapped(fn: Callable[..., Any]) -> Callable[..., Any]:
    """The same results, handed out in the opposite order."""

    def run(world: World, *args: Any, **named: Any) -> Any:
        got = fn(world, *args, **named)
        if isinstance(got, dict):
            return type(got)(zip(got, reversed(got.values()))) if not isinstance(got, Map) else Map(zip(got, reversed(got.values())))
        return got[::-1] if isinstance(got, (tuple, list)) and not hasattr(got, "_fields") else got

    return run


WRAPS: list[tuple[str, int, Wrap]] = [
    ("If rows are read from last to first", 1, turned),
    ("If the results are given out in the opposite order", 1, swapped),
]


# -- variants of an expression of this language

PLACES = ("cond", "value", "source")


def rewrites(node: Expr) -> Iterator[tuple[str, int, Expr]]:
    """Every way to change one place in an expression."""
    kind = node[0]
    if kind == "int" and node[1] >= 2:
        yield f"With {node[1] + 1} for {node[1]}", 2, ("int", node[1] + 1)
    if kind == "bin" and node[1] in ("<", "<=", ">", ">=") and ("int", 0) not in node[2:]:
        other = {"<": "<=", "<=": "<", ">": ">=", ">=": ">"}[node[1]]
        yield f"With `{other}` in `{show(node)}`", 3, ("bin", other, *node[2:])
    if kind == "bin" and node[1] == "/":
        yield f"If `{show(node)}` is rounded up", 1, ("neg", ("bin", "/", ("neg", node[2]), node[3]))
    for i, part in enumerate(node):
        if isinstance(part, tuple) and part:
            if isinstance(part[0], str):
                for what, rank, new in rewrites(part):
                    yield what, rank, (*node[:i], new, *node[i + 1 :])
            else:  # a tuple of nodes, or of (node, flag) and (name, node, position)
                for j, item in enumerate(part):
                    if isinstance(item, tuple) and item and isinstance(item[0], str) and not (len(item) == 3 and isinstance(item[1], tuple) and isinstance(item[2], int)):
                        for what, rank, new in rewrites(item):
                            yield what, rank, (*node[:i], (*part[:j], new, *part[j + 1 :]), *node[i + 1 :])


def variants(old: Program, program: Program, names: set[str], build: Callable[[Program, dict[str, Wrap]], App]) -> Iterator[Variant]:
    """Of the routines `names`, only in what `old` does not have."""
    for kind in ("functions", "operations"):
        for name in sorted(names & set(program[kind])):
            for what, rank, wrap in WRAPS if kind == "functions" else WRAPS[:1]:
                yield Variant(name, what, rank, build(program, {name: wrap}))
            known = {(key, stmt.get(key)) for stmt in walk(old[kind].get(name, {}).get("body", [])) for key in PLACES}
            for i, stmt in enumerate(walk(program[kind][name]["body"])):
                for key in PLACES:
                    if not isinstance(stmt.get(key), str) or (key, stmt[key]) in known:
                        continue
                    for what, rank, new in rewrites(parse_expr(stmt[key])):
                        copy = deepcopy(program)
                        [*walk(copy[kind][name]["body"])][i][key] = show(new)
                        yield Variant(name, what, rank, build(copy, {}), f"{name}/{stmt['id']}")


# -- the questions


def accepted(app: App, laws: list[str], samples: dict[str, list], seed: list[dict[str, Any]], operations: bool) -> bool:
    if any(test_law(app, law, samples).state == "broken" for law in laws):
        return False
    if operations and app.invariants:
        return not explore(app, seed, samples, Bounds(depth=3, faults=0, races=0)).violation
    return True


def questions(app: App, options: Iterator[Variant], laws: Callable[[str], list[str]], config: dict[str, Any]) -> list[str]:
    """At most one line for each kind of choice in a routine, and MOST in all. IFL_ASK=no turns them off."""
    if os.environ.get("IFL_ASK") == "no":
        return []
    seed, samples = config.get("seed", []), config.get("samples", {})
    found: dict[tuple[str, int], tuple[Case | None, int, str]] = {}
    for option in sorted(options, key=lambda v: v.rank):
        if (option.routine, option.rank) in found or len(found) >= MOST:
            continue
        operation = option.routine in app.operations
        case = tell_apart(app, option.app, option.routine, seed, samples)
        same = case and any(case == other for other, _, _ in found.values())
        if same or not case and option.rank != 2 or not accepted(option.app, laws(option.routine), samples, seed, operation):
            continue
        if case:
            after = f" after {'; '.join(case.before)}" if case.before else ""
            line = f"{case.call}{after} gives {json.dumps(case.is_)}. {option.what}{option.place and f' ({option.place})'}: {json.dumps(case.would_be)}"
        else:
            line = f"{option.place}: {option.what}, no rule would notice"
        found[option.routine, option.rank] = (case, option.rank, line)
    return [line for _, _, line in found.values()]
