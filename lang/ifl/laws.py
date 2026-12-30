"""Checking functions on many inputs: laws, and how two programs differ.

A law is stated for all arguments and tested on a few hundred. "holds on 200
inputs" is a test result, never a proof. Inputs are generated from the types
with a fixed seed, so the same program always gives the same answer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from random import Random
from typing import Any, Callable, Iterator

from .values import Map, encode, parse_type
from .world import App, Fail, Script, Undecided, Violation, explain, run_call

Args = dict[str, Any]
Samples = dict[str, list]
FUEL = 20_000


def generate(app: App, params: dict[str, str], samples: Samples, r: Random, owner: str) -> Args:
    """One random argument for each parameter. `samples` narrows a type or a parameter."""
    schema = app.schema

    def one(type_: tuple, given: str, depth: int) -> Any:
        if given in samples:
            return schema.decode(type_, r.choice(samples[given]))
        kind = type_[0]
        if kind == "opt":
            return None if r.random() < 0.3 else one(type_[1], "", depth)
        if kind in ("list", "map"):
            size = r.choice([0, 1, 1, 2, 2, 3, 3, 4]) if depth < 3 else 0
            if kind == "list":
                return tuple(one(type_[1], "", depth + 1) for _ in range(size))
            return Map((one(type_[1], "", depth + 1), one(type_[2], "", depth + 1)) for _ in range(size))
        if kind == "named" and type_[1] in schema.records:
            return record(type_[1], schema.records[type_[1]], depth)
        if kind == "named":
            name, fields = r.choice([*schema.enums[type_[1]].items()])
            return record(f"{type_[1]}.{name}", fields, depth) if fields else name
        if kind == "int":
            return schema.decode(type_, r.choice(samples["int"])) if "int" in samples else r.choice([0, 1, 1, 2, 3, 5, 7, 10, -1, r.randint(0, 40)])
        if kind == "text":
            return r.choice(samples.get("text", ["a", "b", "c", "d", "", "a b"]))
        return r.random() < 0.5

    def record(shape: str, fields: dict[str, str], depth: int) -> Any:
        return schema.shapes[shape](*(one(parse_type(t), "", depth + 1) for t in fields.values()))

    return {
        name: one(parse_type(t), next((k for k in (f"{owner}.{name}", name, t) if k in samples), ""), 0)
        for name, t in params.items()
    }


def size(args: Args) -> tuple[int, str]:
    text = json.dumps(encode(args), sort_keys=True)
    return len(text), text


def inputs(app: App, params: dict[str, str], samples: Samples, owner: str, fits: Callable[[Args], bool], want: int = 200) -> list[Args]:
    """Up to `want` different inputs that fit, smallest first."""
    r, found = Random(0), {}
    for _ in range(want * 20):
        args = generate(app, params, samples, r, owner)
        key = size(args)
        if key not in found and fits(args):
            found[key] = args
            if len(found) == want:
                break
    return [found[key] for key in sorted(found)]


def smaller(value: Any) -> Iterator[Any]:
    """Simpler values of the same type to try in place of one."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, int):
        yield from (v for v in dict.fromkeys((0, 1, value // 2, value - 1)) if abs(v) < abs(value))
    elif isinstance(value, dict):
        yield from (Map((k, v) for k, v in value.items() if k != gone) for gone in value)
    else:
        named = hasattr(value, " names")
        if not named:
            yield from (value[:i] + value[i + 1 :] for i in range(len(value)))
        for i, part in enumerate(value):
            for other in smaller(part):
                changed = (*value[:i], other, *value[i + 1 :])
                yield type(value)(*changed) if named else changed


def shrink(args: Args, broken: Callable[[Args], bool]) -> Args:
    """A small input that is still broken."""
    for _ in range(200):
        simpler = ({**args, k: v} for k in args for v in smaller(args[k]))
        found = next((a for a in simpler if broken(a)), None)
        if found is None:
            return args
        args = found
    return args


@dataclass
class Verdict:
    """What testing one law showed: holds, broken, open (a hole was reached) or untested."""

    law: str
    state: str
    tried: int
    args: Args | None = None
    detail: str = ""

    def text(self) -> str:
        at = f" at {show_args(self.args)}" if self.args is not None else ""
        return {
            "holds": f"{self.law} holds on {self.tried} inputs",
            "broken": f"BROKEN {self.law}{at}{self.detail and ': ' + self.detail}",
            "open": f"{self.law} is undecided{at}: {self.detail}",
            "untested": f"{self.law} was NOT TESTED: no sampled input satisfies its `where`",
        }[self.state]


def show_args(args: Args) -> str:
    return "(" + ", ".join(f"{k}: {json.dumps(encode(v))}" for k, v in args.items()) + ")"


def test_law(app: App, name: str, samples: Samples) -> Verdict:
    params, where, holds = app.laws[name]

    def world() -> Any:
        return app.world(app, app.empty_state(), Script([]), FUEL)

    def outcome(args: Args, *, where_only: bool = False) -> tuple[str, str]:
        try:
            if not where(world(), *args.values()):
                return "skip", ""
            if where_only:
                return "applies", ""
            return ("holds", "") if holds(world(), *args.values()) else ("broken", "")
        except Fail as exc:
            return "broken", f"a function fails with {exc.code}"
        except Undecided as exc:
            return "open", exc.text()
        except Violation as exc:
            return "broken", f"{exc.name}: {exc.detail}"
        except Exception as exc:  # noqa: BLE001 - an error in the program is a finding
            return "broken", explain(exc)

    # Keep inputs where the condition itself needs reporting. A false condition
    # excludes an input both during sampling and when shrinking a counterexample.
    found = inputs(app, params, samples, name, lambda a: outcome(a, where_only=True)[0] != "skip")
    open_ = None
    for i, args in enumerate(found, 1):
        state, detail = outcome(args)
        if state == "broken":
            args = shrink(args, lambda a: outcome(a)[0] == "broken")
            return Verdict(name, "broken", i, args, outcome(args)[1])
        if state == "open" and not open_:
            open_ = Verdict(name, "open", i, args, detail)
    return open_ or Verdict(name, "holds" if found else "untested", len(found))


def result(app: App, name: str, args: Args) -> Any:
    """What a function gives, as JSON, or how it stops."""
    try:
        return encode(run_call(app, app.empty_state(), name, args, Script([]), FUEL))
    except Fail as exc:
        return f"fails {exc.code}"
    except Undecided as exc:
        return f"stops at ?{exc.name}"
    except Violation as exc:
        return f"violates {exc.name}"
    except Exception as exc:  # noqa: BLE001
        return explain(exc)


@dataclass
class Difference:
    tried: int
    count: int  #: inputs on which not all agree
    args: Args | None = None  #: the smallest of them
    results: tuple[Any, ...] = ()


def compare(apps: list[App], name: str, samples: Samples) -> Difference:
    """Run the same function in several programs on the same inputs."""
    first = apps[0]
    out = Difference(0, 0)
    for args in inputs(first, first.functions[name][0], samples, name, lambda _: True):
        results = tuple(result(app, name, app.schema.decode_all(app.functions[name][0], encode(args))) for app in apps)
        out.tried += 1
        if any(r != results[0] for r in results):
            out.count += 1
            if out.args is None:
                out.args, out.results = args, results
    return out
