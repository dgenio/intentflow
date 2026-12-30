"""From a program to something that runs."""

from __future__ import annotations

from typing import Any

from .check import Compiler, pyname
from .syntax import Program
from .world import App, explain


class ProgramError(Exception):
    def __init__(self, problems: list[Any]) -> None:
        super().__init__("\n".join(map(str, problems)))
        self.problems = problems


def compile_program(program: Program, wrap: dict[str, Any] | None = None) -> tuple[App, Compiler]:
    """`wrap` puts something around routines, also where the program itself calls them."""
    compiled = Compiler(program)
    if compiled.problems:
        raise ProgramError(compiled.problems)
    names: dict[str, Any] = {}
    # dont_inherit: this file's __future__ import would turn annotations into text.
    try:
        exec(compile(compiled.source, "<ifl>", "exec", dont_inherit=True), names)  # noqa: S102 - our own output
    except (ArithmeticError, IndexError) as exc:
        # The only expressions evaluated before a call are table defaults.
        raise ProgramError([f"invalid table default: {explain(exc)}"]) from None
    for name, around in (wrap or {}).items():
        kind = "FUNCTIONS" if name in names["FUNCTIONS"] else "OPERATIONS"
        names[kind][name] = names[f"f_{name}"] = around(names[f"f_{name}"])

    def entry(fn: Any) -> Any:
        return lambda world, /, **args: fn(world, **{pyname(k): v for k, v in args.items()})

    def routines(kind: str) -> dict[str, Any]:
        return {n: (program[kind][n]["params"], entry(fn)) for n, fn in names[kind.upper()].items()}

    app = App(
        tables=names["TABLES"],
        effects=names["EFFECTS"],
        operations=routines("operations"),
        functions=routines("functions"),
        invariants=names["INVARIANTS"],
        schema=names["SCHEMA"],
        flows={key: frozenset(pairs) for key, pairs in names["FLOWS"].items()},
        laws=names["LAWS"],
    )
    return app, compiled
