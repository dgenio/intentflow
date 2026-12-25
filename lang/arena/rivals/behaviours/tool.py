"""Read, change, check and run a program of rules. See guide.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from ifl.project import check_app
from ifl.syntax import signature
from ifl.values import encode
from ifl.world import Crash, Fail, Script, Violation, run_call

from .lang import (
    FILE,
    Declaration,
    ProgramProblem,
    Weaver,
    compile_source,
    describe,
    read,
)

Result = tuple[bool, str]


def listed(items: Any) -> str:
    return ", ".join(items) or "none"


class Project:
    def __init__(self, root: str) -> None:
        self.root = Path(root)
        self.file, self.previous = self.root / FILE, self.root / f"{FILE}.previous"
        self.source = self.file.read_text() if self.file.exists() else ""

    def open(self) -> None:
        self.app, self.woven = compile_source(self.source)
        self.declared = {d.name: d for d in read(self.source)}

    def text(self, name: str) -> str:
        return self.source[self.declared[name].start : self.declared[name].end]

    # -- reading
    def overview(self) -> str:
        lines = []
        for name, d in self.declared.items():
            if d.kind != "rules":
                lines.append(signature(d.kind, name, d.body).replace("fn ", "fact ", d.kind == "functions"))
            if d.kind == "operations":
                lines.append(f"  rules: {', '.join(self.woven.rules_of(name))}")
        return "\n".join(lines) or "empty program"

    def show(self, names: list[str]) -> str:
        if not names:
            return self.source.rstrip()
        for name in names:
            if name not in self.declared:
                raise ProgramProblem(f"nothing is called {name!r}" + Weaver.hint(name, self.declared))
        return "\n\n".join(self.show_operation(n) if self.declared[n].kind == "operations" else self.text(n) for n in names)

    def show_operation(self, name: str) -> str:
        """Every rule that can take part, in the order in which it does."""
        out, seen = [self.text(name)], []

        def section(title: str, rules: list[str]) -> None:
            new = [r for r in rules if r not in seen]
            old = [r for r in rules if r in seen]
            seen.extend(new)
            out.append(f"\n# {title}:" + (f" {', '.join(old)} (above)" if old else ""))
            out.extend(self.text(r) for r in new)

        if steps := self.woven.decisions[name]:
            section("The first of these that applies ends the request", [s.rule for s in steps])
        for title, rules in self.woven.story(name):
            section(title, rules)
        facts = [self.woven.facts[r] for r in seen]
        if used := [f for f in self.woven.p["functions"] if any(f in g.calls for g in facts)]:
            out += ["\n# Facts these use:", *map(self.text, used)]
        written = set().union(*(f.writes for f in facts))
        guards = [i for i in self.woven.p["invariants"] if self.woven.facts[i].reads & written]
        out.append(f"\n# It can break: {listed(guards)}")
        return "\n".join(out)

    def uses(self, name: str) -> str:
        """Who reads, changes and listens to a table, field, effect, fact or rule."""
        w, table = self.woven, name.partition(".")[0]
        if name not in self.declared and name.partition(".")[2] not in w.p["tables"].get(table, {"fields": ()})["fields"]:
            raise ProgramProblem(f"nothing is called {name!r}" + Weaver.hint(name, self.declared))
        if name in w.p["operations"]:
            return self.show_operation(name)
        if name in w.rules:
            steps = [s for s in w.steps if s.rule == name]
            after = [s.rule for s in w.follow(steps) if s.rule != name]
            causes = [s.rule for s in w.steps if any(o.hears(*r) for r in s.raises for o in steps)]
            found = {
                "can apply in": [o for o in w.p["operations"] if name in w.rules_of(o)],
                "set off by": dict.fromkeys(causes),
                "sets off": dict.fromkeys(after),
                "performs": sorted(w.facts[name].effects),
                "reads": sorted(w.facts[name].reads),
            }
            return "\n".join(f"{what}: {listed(items)}" for what, items in found.items())
        fields = w.p["tables"].get(name, {}).get("fields", ())
        keys = {name, *(f"{name}.{f}" for f in ("*", *fields))}
        heard = [f"{s.rule} (on {describe(s.key)})" for s in w.steps if name in (s.key[1], ".".join(map(str, s.key[1:3])))]
        lines = (
            [f"changed by: {listed(r for r in w.rules if w.facts[r].writes & keys)}"] if name not in w.p["functions"] else []
        )
        readers = [n for n, f in w.facts.items() if f.reads & keys or name in f.calls]
        return "\n".join([*lines, f"read by: {listed(readers)}", *([f"listened to by: {listed(heard)}"] if heard else [])])

    # -- checking and running
    def check(self, rules: Any = None) -> Result:
        ok, report = check_app(self.app, self.root)
        lines = [report, *(f"note: {n}" for n in self.woven.notes)]
        if idle := [r for r in self.woven.rules if r not in self.app.ran and (rules is None or r in rules)]:
            lines.append(f"never applied in any test or exploration: {', '.join(idle)}")
        return ok, "\n".join(lines)

    def run(self, steps: list[dict[str, Any]]) -> Result:
        app, state, lines, ok = self.app, self.app.empty_state(), [], True
        for step in steps:
            name, app.last = step["call"], []
            params = (app.operations.get(name) or app.functions.get(name) or [None])[0]
            if params is None or set(params) != set(step.get("args", {})):
                raise ProgramProblem(f"no operation or fact {name}({', '.join(step.get('args', {}))})")
            args = {k: app.schema.decode(t, step["args"][k]) for k, t in params.items()}
            env = Script(step.get("effects", []), app.invariants)
            try:
                result = f"returns {json.dumps(encode(run_call(app, state, name, args, env)))}"
            except Fail as exc:
                result = f"fails {exc.code}"
            except Crash:
                result = "crashes"
            except (Violation, Exception) as exc:  # noqa: BLE001 - reported, not swallowed
                result, ok = f"STOPPED by {type(exc).__name__}: {exc} {getattr(exc, 'detail', '')}", False
            ran = f"  rules: {', '.join(app.last)}" if app.last else ""
            lines.append(f"{name}({', '.join(f'{k}={v}' for k, v in step.get('args', {}).items())}) {result}{ran}")
            if not ok:
                break
        lines += [f"{i}: {json.dumps(encode(row))}" for rows in state["t"].values() for i, row in rows.items()]
        lines += [f"applied {e}: {json.dumps(encode(call))}" for e, calls in state["l"].items() for call in calls]
        return ok, "\n".join(lines)

    # -- changing
    def edit(self, text: str, change_invariants: bool) -> Result:
        dropped = [n for line in re.findall(r"^drop\s+(.*)$", text, re.MULTILINE) for n in re.split(r"[\s,]+", line.strip())]
        given = re.sub(r"^drop\s+.*$", "", text, flags=re.MULTILINE)
        new = {d.name: (d, given[d.start : d.end]) for d in read(given)}
        old = {d.name: d for d in read(self.source)}
        if missing := [n for n in dropped if n not in old]:
            raise ProgramProblem(f"cannot drop {', '.join(missing)}: not in the program")
        if both := set(dropped) & set(new):
            raise ProgramProblem(f"both dropped and given: {', '.join(both)}")
        after = {**old, **dict.fromkeys(dropped), **{n: d for n, (d, _) in new.items()}}
        guarded = [n for n, d in old.items() if rule_of(d) != rule_of(after[n])]
        if guarded and not change_invariants:
            what = f"this alters an invariant or flow: {', '.join(guarded)}"
            raise ProgramProblem(f"{what}. If the rule itself should change, add --change-invariants")
        source = self.source
        for name, d in sorted(old.items(), key=lambda item: -item[1].start):
            if name in dropped or name in new:
                put = new[name][1] if name in new else ""
                source = source[: d.start] + put + source[d.end + (not put) :]
        added = [name for name in new if name not in old]
        source = "\n".join([source.rstrip("\n"), *(new[n][1] for n in added)]).strip("\n") + "\n"
        if source == self.source:
            return False, "nothing to change"
        before = self.parts()
        saved, self.source = self.source, source
        try:
            self.open()
        except ProgramProblem as exc:
            # Lines would be those of a file that was never saved.
            raise ProgramProblem(re.sub(r" \(line \d+\):", ":", str(exc))) from None
        self.save(self.previous, saved)
        self.save(self.file, source)
        lines = [f"saved: {len(added)} added, {len(new) - len(added)} replaced, {len(dropped)} dropped"]
        for name, parts in self.parts().items():
            if more := [r for r in parts if r not in before.get(name, ()) or r in new]:
                lines.append(f"{name} now involves: {', '.join(more)}")
        ok, report = self.check(new)
        return ok, "\n".join([*lines, report, *(["the change is saved but does not pass: fix it, or `undo`"] * (not ok))])

    def parts(self) -> dict[str, list[str]]:
        try:
            self.open()
        except ProgramProblem:  # it may be this edit that mends it
            return {}
        return {o: self.woven.rules_of(o) for o in self.woven.p["operations"]}

    @staticmethod
    def save(path: Path, text: str) -> None:
        part = path.with_suffix(".part")
        part.write_text(text)
        os.replace(part, path)

    def undo(self) -> Result:
        if not self.previous.exists():
            return False, "nothing to undo"
        now, before = self.source, self.previous.read_text()
        self.save(self.file, before)
        self.save(self.previous, now)
        return True, "the program is as it was before the last edit"


def rule_of(d: Declaration | None) -> Any:
    """The part of a declaration that states a rule about all states."""
    return d and (d.body["expr"] if d.kind == "invariants" else d.body.get("flows"))


def build() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="behaviours", description=__doc__)
    parser.add_argument("-C", dest="root", default=".", help="project directory")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("guide", help="the language on one page")
    sub.add_parser("overview", help="every declaration on one line, and the rules of each operation")
    show = sub.add_parser("show", help="source; for an operation, every rule that can take part, in order")
    show.add_argument("names", nargs="*")
    uses = sub.add_parser("uses", help="who reads, changes and listens to a table, Table.field, effect, fact or rule")
    uses.add_argument("name")
    edit = sub.add_parser("edit", help="add or replace the declarations on stdin; `drop NAME` lines remove; then check")
    edit.add_argument("--change-invariants", action="store_true")
    sub.add_parser("check", help="check the program, run the tests, explore")
    run = sub.add_parser("run", help="run steps (JSON, or - for stdin), and tell which rules applied")
    run.add_argument("steps")
    sub.add_parser("undo", help="take back the last edit")
    return parser


def execute(args: argparse.Namespace, stdin: str = "") -> Result:
    if args.command == "guide":
        return True, (Path(__file__).parent / "guide.md").read_text().rstrip()
    project = Project(args.root)
    if args.command == "edit":
        return project.edit(stdin, args.change_invariants)
    if args.command == "undo":
        return project.undo()
    project.open()
    if args.command == "run":
        return project.run(json.loads(stdin if args.steps == "-" else args.steps))
    if args.command == "check":
        return project.check()
    return True, project.overview() if args.command == "overview" else (
        project.show(args.names) if args.command == "show" else project.uses(args.name)
    )


def main() -> int:
    args = build().parse_args()
    try:
        ok, text = execute(args, sys.stdin.read() if "-" == getattr(args, "steps", "") or args.command == "edit" else "")
    except json.JSONDecodeError as exc:
        ok, text = False, f"not valid JSON: {exc}"
    except (ProgramProblem, ValueError) as exc:
        ok, text = False, (f"nothing was changed:\n{exc}" if args.command == "edit" else str(exc))
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
