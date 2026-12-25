"""A program on disk: revisions, drafts, and the questions an agent can ask.

A project directory holds `program.json` (the graph) or `program.ifl` (the text
projection), plus optional `tests.json` (scenarios) and `explore.json` (sample
values and bounds). For a graph project:

  * an edit that does not type-check changes nothing;
  * an edit that type-checks but breaks a test, invariant or contract is kept in
    `draft.json`, and the committed program stays as it was;
  * an edit that passes is committed, and `history/` keeps every revision.

Every method returns the text that a tool call returns.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .check import Compiler, Facts, Slice, slice_for
from .edit import EditError, apply, parse_edits, references
from .host import compile_program
from .syntax import (
    KINDS,
    Program,
    SyntaxProblem,
    blocks,
    parse_program,
    print_declaration,
    print_program,
    print_statement,
    signature,
    strip,
)
from .world import App, Bounds, explore, explore_functions, run_scenario

Result = tuple[bool, str]


def load_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def revision(program: Program) -> str:
    return hashlib.sha256(json.dumps(program, sort_keys=True).encode()).hexdigest()[:8]


def names(items: Any) -> str:
    return ", ".join(sorted(items)) or "none"


def check_app(app: App, root: Path, scope: Slice | None = None, contracts: set[str] = frozenset()) -> Result:
    """Run tests, then explore. Works for any App, whatever language made it.

    `contracts` are functions with `ensures` that need no state to run."""
    config = load_json(root / "explore.json", {})
    tests, lines, failed = load_json(root / "tests.json", []), [], 0
    for test in tests:
        if problem := run_scenario(app, test):
            failed += 1
            lines.append(f"FAILED test {test['name']!r}: {problem}")
    lines.append(f"tests: {len(tests) - failed} of {len(tests)} pass" if tests else "tests: none")
    ok = not failed
    if contracts:
        broken, counts = explore_functions(app, contracts, config.get("samples", {}))
        tried = ", ".join(f"{n} on {c} inputs" for n, c in counts.items())
        lines.append(f"contracts: {broken.text()}" if broken else f"contracts: hold for {tried}")
        ok &= not broken
    if app.operations and (app.invariants or (root / "explore.json").exists()):
        report = explore(
            app,
            config.get("seed", []),
            config.get("samples", {}),
            Bounds(**config.get("bounds", {})),
            scope and scope.invariants,
            scope and scope.operations,
        )
        if scope and not scope.operations:
            lines.append("exploration: nothing that this change can affect")
        else:
            lines.append(f"exploration: {report.text()}")
        ok &= not report.violation
    return ok, "\n".join(lines)


def contracts_of(program: Program) -> dict[str, str]:
    """Everything that states a rule rather than how to do something."""
    out = {f"invariant {n}": d["expr"] for n, d in program["invariants"].items()}
    for kind in ("functions", "operations"):
        for name, decl in program[kind].items():
            out |= {f"ensures of {name}: {text}": text for text in decl.get("ensures", [])}
    for table, decl in program["tables"].items():
        for field, pairs in decl.get("flows", {}).items():
            out[f"flow {table}.{field}"] = json.dumps(sorted(pairs))
    return out


def semantic_diff(old: Program, new: Program) -> str:
    """Changes by identity: a renamed or moved node is not a delete and an add."""
    lines: list[str] = []
    for kind in KINDS:
        before = {d["id"]: (n, d) for n, d in old.get(kind, {}).items()}
        after = {d["id"]: (n, d) for n, d in new.get(kind, {}).items()}
        for key in {**before, **after}:
            if key not in after:
                lines.append(f"- {signature(kind, *before[key])}")
            elif key not in before:
                lines += [f"+ {line}" for line in print_declaration(kind, *after[key]).splitlines()]
            else:
                (old_name, a), (new_name, b) = before[key], after[key]
                if old_name != new_name:
                    lines.append(f"~ {old_name} is now called {new_name}")
                if strip(a) != strip(b):
                    lines += _changed(kind, new_name, a, b)
    return "\n".join(lines) or "no difference"


def _changed(kind: str, name: str, a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    if "body" not in b:
        old, new = (print_declaration(kind, name, d).splitlines() for d in (a, b))
        return [f"~ {name}", *(f"  - {x.strip()}" for x in old if x not in new), *(f"  + {x.strip()}" for x in new if x not in old)]
    lines = [f"~ {name}"]
    if (x := signature(kind, name, a)) != (y := signature(kind, name, b)):
        lines += [f"  - {x}", f"  + {y}"]
    lines += [f"  - ensures {e}" for e in a.get("ensures", []) if e not in b.get("ensures", [])]
    lines += [f"  + ensures {e}" for e in b.get("ensures", []) if e not in a.get("ensures", [])]

    def flat(body: list[Any], place: str = "") -> dict[str, tuple[str, str]]:
        out = {}
        for stmt in body:
            out[stmt["id"]] = (print_statement(stmt), place)
            for branch, block in blocks(stmt).items():
                out |= flat(block, f"{stmt['id']}.{branch}")
        return out

    old, new = flat(a["body"]), flat(b["body"])
    for key, (text, place) in old.items():
        if key not in new:
            lines.append(f"  - {key}: {text}")
        elif new[key][0] != text:
            lines.append(f"  ~ {key}: {text}  =>  {new[key][0]}")
        elif new[key][1] != place:
            lines.append(f"  ~ {key} moved to {new[key][1] or 'the top level'}: {text}")
    return lines + [f"  + {k}{f' in {place}' if place else ''}: {t}" for k, (t, place) in new.items() if k not in old]


class Project:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.graph, self.text = self.root / "program.json", self.root / "program.ifl"
        self.draft, self.history = self.root / "draft.json", self.root / "history"
        if self.graph.exists() and self.text.exists():
            raise EditError(f"{self.root} has both program.json and program.ifl; keep one")

    @property
    def is_text(self) -> bool:
        return self.text.exists()

    def head(self) -> Program:
        if self.is_text:
            return parse_program(self.text.read_text())
        return load_json(self.graph, {kind: {} for kind in KINDS})

    def load(self) -> Program:
        """The program being worked on: the draft if there is one."""
        return load_json(self.draft, None) or self.head()

    def find(self, name: str) -> tuple[str, str]:
        p = self.load()
        name = name.partition("/")[0]
        for kind in KINDS:
            if name in p[kind]:
                return kind, name
        raise EditError(f"nothing is called {name!r}" + Compiler.hint(name, [n for k in KINDS for n in p[k]]))

    # -- reading
    def overview(self) -> str:
        p = self.load()
        state = "" if self.is_text else f"revision {revision(p)}" + (" (draft)" if self.draft.exists() else "")
        lines = [state] if state else []
        for kind in KINDS:
            for name, decl in p[kind].items():
                doc = f"  # {decl['doc']}" if decl.get("doc") else ""
                lines.append((f"invariant {name}" if kind == "invariants" else signature(kind, name, decl)) + doc)
        return "\n".join(lines) or "empty program"

    def show(self, *wanted: str) -> str:
        p, ids = self.load(), not self.is_text
        if not wanted:
            return print_program(p, ids).rstrip()
        found = [self.find(name) for name in wanted]
        return "\n\n".join(print_declaration(kind, name, p[kind][name], ids) for kind, name in found)

    def deps(self, name: str) -> str:
        """What a declaration, `Table.field` or effect depends on and affects."""
        p = self.load()
        facts = Compiler(p).facts
        routines = {o: facts[o] for k in ("functions", "operations") for o in p[k]}

        def where(test: Any) -> str:
            return names(o for o, f in routines.items() if test(f))

        if name in routines:
            f = routines[name]
            return "\n".join(
                [
                    f"reads: {names(f.reads)}",
                    f"writes: {names(f.writes - f.effects)}",
                    f"performs: {names(f.effects)}",
                    f"fails with: {names(f.fails)}",
                    f"calls: {names(f.calls)}",
                    f"called by: {where(lambda g: name in g.calls)}",
                    f"used in invariants: {names(i for i in p['invariants'] if name in facts[i].calls)}",
                    f"reads something this writes: {names(o for o, g in routines.items() if o != name and g.reads & f.writes)}",
                    f"invariants a change could break: {names(slice_for(p, facts, {name}).invariants)}",
                ]
            )
        if name in p["invariants"]:
            f: Facts = facts[name]
            return f"reads: {names(f.reads)}\nwritten by: {where(lambda g: g.writes & f.reads)}"
        if name in p["tables"]:
            keys = {f"{name}.*", *(f"{name}.{f}" for f in p["tables"][name]["fields"])}
        elif name in p["effects"] or name.partition(".")[0] in p["tables"]:
            keys = {name}
        else:
            uses = sorted({u.where for u in references(p, tuple(name.split(".")))})
            if not uses:
                raise EditError(f"nothing is called {name!r}")
            return f"used in: {', '.join(uses)}"
        return "\n".join(
            [
                f"written by: {where(lambda f: f.writes & keys)}",
                f"read by: {where(lambda f: f.reads & keys)}",
                f"invariants reading it: {names(i for i in p['invariants'] if facts[i].reads & keys)}",
            ]
        )

    # -- changing
    def edit(self, text: str, at: str | None = None, change_contracts: bool = False, dry_run: bool = False) -> Result:
        """Apply edits atomically and check whatever they could have broken."""
        if self.is_text:
            return False, "this project is text: change program.ifl and run check"
        old = self.load()
        if at and at != revision(old):
            return False, f"nothing was changed: the program is at revision {revision(old)}, not {at}"
        edits = parse_edits(text)
        new, problems = apply(old, edits)
        if problems:
            return False, "\n".join(["nothing was changed:", *(f"  {p}" for p in problems)])
        # Renaming inside a rule is not a change to the rule.
        renamed, _ = apply(old, [e for e in edits if e["edit"] == "rename"])
        before, after = contracts_of(renamed), contracts_of(new)
        lost = [name for name, rule in before.items() if after.get(name) != rule]
        if lost and not change_contracts:
            return False, (
                f"nothing was changed: this alters or removes {'; '.join(lost)}. If the rule itself is meant to "
                "change, repeat the edit with --change-contracts."
            )
        changed = self._changed_names(self.head(), new)
        diff = semantic_diff(old, new)
        ok, report = self.verify(new, changed)
        rev = revision(new)
        if dry_run:
            return ok, f"{diff}\n\n{report}\ndry run: nothing was changed"
        if ok:
            self.commit(new, text)
            return True, f"{diff}\n\n{report}\ncommitted revision {rev}"
        self.draft.write_text(json.dumps(new, indent=1) + "\n")
        return False, (
            f"{diff}\n\n{report}\nkept as draft {rev}, not committed. Further edits apply to the draft; "
            "it is committed once everything passes. `discard` drops it."
        )

    @staticmethod
    def _changed_names(old: Program, new: Program) -> set[str]:
        return {n for k in KINDS for n in {**old[k], **new[k]} if strip(old[k].get(n)) != strip(new[k].get(n))}

    def commit(self, program: Program, edits: str) -> None:
        self.history.mkdir(exist_ok=True)
        if not list(self.history.iterdir()) and self.graph.exists():
            self._record(self.head(), None, "start")
        self._record(program, revision(self.head()), edits)
        self.graph.write_text(json.dumps(program, indent=1) + "\n")
        self.draft.unlink(missing_ok=True)

    def _record(self, program: Program, parent: str | None, edits: str) -> None:
        number = len(list(self.history.iterdir()))
        entry = {"revision": revision(program), "parent": parent, "edits": edits, "program": program}
        (self.history / f"{number:04}-{entry['revision']}.json").write_text(json.dumps(entry, indent=1) + "\n")

    def revisions(self) -> list[dict[str, Any]]:
        return [json.loads(p.read_text()) for p in sorted(self.history.glob("*.json"))]

    def log(self) -> str:
        lines = []
        for entry in self.revisions():
            first = next((x for x in entry["edits"].splitlines() if x.strip()), "")
            lines.append(f"{entry['revision']}  {first}")
        return "\n".join(lines) or "no revisions yet"

    def at_revision(self, rev: str) -> Program:
        for entry in reversed(self.revisions()):
            if entry["revision"] == rev:
                return entry["program"]
        raise EditError(f"no revision {rev!r}; see `log`")

    def diff(self, old: str | None = None, new: str | None = None) -> str:
        """Between two revisions; or from one to now; or the draft's changes."""
        entries = self.revisions()
        if not old and not self.draft.exists() and len(entries) > 1:
            old = entries[-2]["revision"]
        return semantic_diff(self.at_revision(old) if old else self.head(), self.at_revision(new) if new else self.load())

    def rollback(self, rev: str) -> str:
        program = self.at_revision(rev)
        self.commit(program, f"rollback to {rev}")
        return f"the program is again as it was at revision {rev}"

    def discard(self) -> str:
        self.draft.unlink(missing_ok=True)
        return f"no draft; at revision {revision(self.head())}"

    # -- checking
    def verify(self, program: Program, changed: set[str] | None = None) -> Result:
        app, compiled = compile_program(program)
        facts = compiled.facts
        scope = None
        if changed is not None:
            removed = changed - set(facts)
            # What a removed declaration touched is unknown now, so check everything.
            scope = None if removed else slice_for(program, facts, changed)
        with_ensures = {n for n, d in program["functions"].items() if d.get("ensures")}
        if scope:
            with_ensures &= scope.functions
        testable = {n for n in with_ensures if not facts[n].reads}
        ok, report = check_app(app, self.root, scope, testable)
        if with_ensures - testable:
            report += f"\nnot checked: contracts of {names(with_ensures - testable)}, except as operations call them"
        return ok, report

    def check(self) -> Result:
        try:
            program = self.load()
        except SyntaxProblem as exc:
            return False, f"syntax error: {exc}"
        if problems := Compiler(program).problems:
            return False, "\n".join(map(str, problems))
        return self.verify(program)
