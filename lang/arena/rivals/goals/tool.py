"""Command line for a goals project: python -m arena.rivals.goals.tool -C DIR COMMAND"""

from __future__ import annotations

import argparse
import difflib
import json
import signal
import sys
from pathlib import Path

from ifl.project import check_app
from ifl.syntax import KINDS
from ifl.values import encode
from ifl.world import run_scenario

from .lang import FILE, SpecError, parse
from .search import FOUND, Found, implement, replace, text_of


def listing(found: Found) -> str:
    """What the specification leaves open, one line for each point."""
    lines = []
    for i, slot in enumerate(found.lang.slots):
        if slot.guess or i in found.open:
            said = f"  {slot.where}: {slot.what} is {found.option(i) or 'left as it is'}"
            said += ", a GUESS: nothing says what it is" if slot.guess else ""
            others = [o or "left as it is" for o in found.open.get(i, [])]
            lines.append(said + (f"; also possible: {' | '.join(others)}" if others else ""))
    if not lines:
        return "open: nothing; every other choice is refuted within the bounds"
    return "\n".join(["open (if the choice matters, say so in an `after` line, an invariant or a test):", *lines])


def known(name: str, names) -> str:
    if name not in names:
        close = difflib.get_close_matches(name, list(names), 1)
        raise SpecError(
            f"nothing is called {name!r}" + (f"; did you mean {close[0]!r}?" if close else f"; there is {', '.join(names)}")
        )
    return name


def show(text: str, names: list[str]) -> str:
    _, spans = parse(text)
    return "\n\n".join(text[slice(*spans[known(n, spans)])].rstrip() for n in names) if names else text.rstrip()


def changed(text: str, new: str, gone: list[str]) -> str:
    """The specification with declarations replaced, added or removed."""
    program, spans = parse(text)
    added, places = parse(new)
    pieces = {name: text[a:b].rstrip() for name, (a, b) in spans.items()}
    for name in gone:
        del pieces[known(name, pieces)]
    kinds = {name: k for p in (program, added) for k in KINDS for name in p[k]}
    for name, (a, b) in places.items():
        if name not in pieces:  # after the last one of its kind
            order = list(pieces)
            last = max((i for i, n in enumerate(order) if KINDS.index(kinds[n]) <= KINDS.index(kinds[name])), default=-1)
            pieces = {n: pieces.get(n, "") for n in [*order[: last + 1], name, *order[last + 1 :]]}
        pieces[name] = new[a:b].rstrip()
    return "\n\n".join(pieces.values()) + "\n"


def why(found: Found, name: str) -> str:
    """For each choice that is not the simplest one, a run that breaks the simpler ones."""
    engine, lines = found.search.engine, []
    for i, slot in enumerate(found.lang.slots):
        if slot.where.split(",")[0] != name or not found.pick[i]:
            continue
        lines.append(f"{slot.where}: {slot.what} is {found.option(i) or 'left as it is'}")
        others: dict[str, list[str]] = {}
        for option in range(found.pick[i]):
            engine.pick = [*found.pick[:i], option, *found.pick[i + 1 :]]
            case, label = found.search.example(), slot.options[option] or "left as it is"
            if case and option == 0:
                lines += [f"  not {label}:", *(f"  {line}" for line in text_of(case, engine))]
            else:
                others.setdefault(f"breaks {engine.play(case)}" if case else "only together with other choices", []).append(label)
        for reason, labels in others.items():
            more = f" and {len(labels) - 3} more" if len(labels) > 3 else ""
            lines.append(f"  not {' | '.join(labels[:3])}{more}: {reason}")
    engine.pick = found.pick
    return "\n".join(lines) or f"{name} is the simplest program there is: no simpler choice had to be ruled out"


def bodies_on_record(directory: Path) -> dict[str, str]:
    try:
        return json.loads((directory / FOUND).read_text())["bodies"]
    except (OSError, ValueError, KeyError):
        return {}


def check(found: Found, directory: Path) -> tuple[bool, str]:
    ok, report = (True, found.report) if found.note != "on record" else check_app(found.app, directory)
    return ok, f"implementation {found.note}\n{listing(found)}\n{report}"


def run(argv: list[str], stdin: str = "") -> tuple[bool, str]:
    parser = argparse.ArgumentParser(prog="goals", description=__doc__)
    parser.add_argument("-C", dest="root", default=".", help="project directory")
    parser.add_argument("--seconds", type=float, default=120, help="time limit for a search")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("guide", help="the language on one page")
    sub.add_parser("show", help="the specification: named declarations, or everything").add_argument("names", nargs="*")
    sub.add_parser("found", help="the statements found for operations").add_argument("names", nargs="*")
    sub.add_parser("why", help="the runs that rule out simpler statements").add_argument("name")
    sub.add_parser("check", help="find the implementation, run the tests, explore")
    sub.add_parser("put", help="add or replace the declarations on stdin").add_argument(
        "--remove", nargs="*", default=[], metavar="NAME"
    )
    sub.add_parser("remove", help="remove declarations").add_argument("names", nargs="+")
    sub.add_parser("try", help="run scenario steps (a JSON list on stdin) and print the final state")
    args = parser.parse_args(argv)
    directory = Path(args.root)
    if args.command == "guide":
        return True, (Path(__file__).parent / "guide.md").read_text().rstrip()
    text = (directory / FILE).read_text()
    if args.command == "show":
        return True, show(text, args.names)
    if args.command in ("put", "remove"):
        put = args.command == "put"
        try:
            new = changed(text, stdin if put else "", args.remove if put else args.names)
            before = bodies_on_record(directory)
            found = implement(directory, new, args.seconds)
        except SpecError as exc:
            return False, f"{exc}\nNothing was changed."
        replace(directory / FILE, new)
        news = [body for name, body in found.bodies().items() if before.get(name) != body]
        ok, report = check(found, directory)
        return ok, "\n\n".join([*(["found:", *news] if news else ["no operation does anything different"]), report])
    found = implement(directory, seconds=args.seconds)
    if args.command == "check":
        return check(found, directory)
    if args.command == "why":
        return True, why(found, known(args.name, found.lang.operations))
    if args.command == "try":
        last: dict = {}
        found.app.invariants["_"] = lambda world: bool(last.update(world.state) or True)
        problem = run_scenario(found.app, {"steps": json.loads(stdin)}, check=True)
        rows = [f"{i}: {json.dumps(encode(r))}" for t in last.get("t", {}).values() for i, r in t.items()]
        calls = [f"applied {e}: {json.dumps(encode(c))}" for e, cs in last.get("l", {}).items() for c in cs]
        return not problem, "\n".join([problem or "ran to the end", *rows, *calls])
    every = found.bodies()
    return True, "\n\n".join(every[known(n, every)] for n in args.names or every)


def main() -> int:
    if hasattr(signal, "SIGPIPE"):  # when the output goes to `head`
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    argv = sys.argv[1:]
    try:
        ok, text = run(argv, sys.stdin.read() if {"put", "try"} & set(argv) else "")
    except (SpecError, OSError, json.JSONDecodeError) as exc:
        ok, text = False, str(exc)
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
