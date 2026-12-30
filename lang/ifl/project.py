"""A program on disk: revisions, drafts, and the questions an agent can ask.

A project directory holds `program.json` (the graph) or `program.ifl` (the text
projection), plus optional `tests.json` (scenarios) and `explore.json` (sample
values and bounds). `requirements.ifl` may hold rules that come from outside: they
are checked with the program and cannot be edited through it. `library.ifl` holds
idioms, and `notes.json` what is believed but not checked. For a graph project:

  * an edit that does not type-check changes nothing;
  * an edit that type-checks but breaks a test, invariant or contract is kept in
    `draft.json`, and the committed program stays as it was;
  * an edit that passes is committed, and `history/` keeps every revision, and in
    `rejected.jsonl` every edit that did not pass, with the reason.

Every method returns the text that a tool call returns.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import fields
from pathlib import Path
from typing import Any

from .check import Compiler, Facts, Slice, slice_for
from .edit import EditError, apply, format_edits, parse_edits, references, run, with_old
from .host import ProgramError, compile_program
from .interp import Interpreter
from .laws import Difference, Samples, compare, show_args, test_law
from .unsettled import questions, variants
from .syntax import (
    KINDS,
    Program,
    SyntaxProblem,
    blocks,
    parse_expr,
    parse_program,
    print_declaration,
    print_program,
    print_statement,
    show,
    signature,
    strip,
)
from .values import encode, fits, show_type
from .world import App, Bounds, Open, Script, explore, explore_functions, run_scenario

Result = tuple[bool, str]
WORD = {"invariants": "invariant", "laws": "law"}


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text()) if path.exists() else default
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} is not valid JSON: {exc}") from None


def check_steps(steps: Any, where: str) -> None:
    """Check the JSON shared by run, tests and the exploration seed."""
    if not isinstance(steps, list):
        raise ValueError(f"{where} must be a list of steps")
    for number, step in enumerate(steps, 1):
        at = f"{where}, step {number}"
        if not isinstance(step, dict) or not ("call" in step or "expect" in step or "applied" in step):
            raise ValueError(f"{at}: expected an object with call, expect or applied")
        if "call" in step:
            if not isinstance(step["call"], str):
                raise ValueError(f"{at}: call must name a routine")
            if not isinstance(step.get("args"), dict):
                raise ValueError(f"{at}: args must be a JSON object, even for a call with no arguments")
            effects = step.get("effects", [])
            if not isinstance(effects, list) or not all(isinstance(e, str) for e in effects):
                raise ValueError(f"{at}: effects must be a list of outcomes")
        for key in ("expect", "applied"):
            if key in step and not isinstance(step[key], dict):
                raise ValueError(f"{at}: {key} must be a JSON object")


def scenarios(root: Path) -> list[dict[str, Any]]:
    tests = load_json(root / "tests.json", [])
    if not isinstance(tests, list):
        raise ValueError("tests.json must be a list of tests")
    for number, test in enumerate(tests, 1):
        if not isinstance(test, dict) or not isinstance(test.get("name"), str):
            raise ValueError(f"tests.json: test {number} needs a name and a list of steps")
        check_steps(test.get("steps"), f"tests.json: test {test['name']!r}")
    return tests


def exploration(root: Path) -> dict[str, Any]:
    config = load_json(root / "explore.json", {})
    if not isinstance(config, dict):
        raise ValueError("explore.json must be an object with optional seed, samples and bounds")
    samples, bounds = config.get("samples", {}), config.get("bounds", {})
    if not isinstance(samples, dict):
        raise ValueError("explore.json: samples must be an object of lists")
    for name, values in samples.items():
        if not isinstance(values, list) or not values:
            raise ValueError(f"explore.json: samples for {name} must be a non-empty list")
    if not isinstance(bounds, dict):
        raise ValueError("explore.json: bounds must be an object")
    known = [f.name for f in fields(Bounds)]
    for name, value in bounds.items():
        if name not in known:
            raise ValueError(f"explore.json: unknown bound {name!r}" + Compiler.hint(name, known))
        if type(value) is not int or value < 0:
            raise ValueError(f"explore.json: {name} must be a non-negative integer")
    check_steps(config.get("seed", []), "explore.json seed")
    return config


ASK = "Does the task settle these? For each one that it does not, say so in your report, or leave it open as a ?hole."


def revision(program: Program) -> str:
    return hashlib.sha256(json.dumps(program, sort_keys=True).encode()).hexdigest()[:8]


def names(items: Any) -> str:
    return ", ".join(sorted(items)) or "none"


def check_app(app: App, root: Path, scope: Slice | None = None, contracts: set[str] = frozenset(), progress: bool = True) -> Result:
    """Run tests, then explore. Works for any App, whatever language made it.

    `contracts` are functions with `ensures` that need no state to run. `progress` also looks for rows that can never move on."""
    config = exploration(root)
    seed = config.get("seed", [])
    for number, step in enumerate(seed, 1):
        if step.get("call") not in app.operations:
            raise ValueError(f"explore.json seed, step {number}: expected an operation call, got {step.get('call')!r}")
        if "fails" in step or any(e.partition(":")[0] == "crash" for e in step.get("effects", [])):
            raise ValueError(f"explore.json seed, step {number}: a seed operation must finish successfully")
    tests, lines, failed, open_ = scenarios(root), [], 0, 0
    for test in tests:
        problem = run_scenario(app, test)
        if isinstance(problem, Open):
            open_ += 1
            lines.append(f"undecided test {test['name']!r}: {problem}")
        elif problem:
            failed += 1
            lines.append(f"FAILED test {test['name']!r}: {problem}")
    undecided = f", {open_} undecided" if open_ else ""
    lines.append(f"tests: {len(tests) - failed - open_} of {len(tests)} pass{undecided}" if tests else "tests: none")
    ok = not failed
    if contracts:
        broken, counts = explore_functions(app, contracts, config.get("samples", {}))
        tried = ", ".join(f"{n} on {c} inputs" for n, c in counts.items())
        lines.append(f"contracts: {broken.text()}" if broken else f"contracts: hold for {tried}")
        ok &= not broken
    if app.operations and (app.invariants or (root / "explore.json").exists()):
        if problem := run_scenario(app, {"steps": seed}):
            how = "undecided" if isinstance(problem, Open) else "FAILED"
            return ok and how != "FAILED", "\n".join([*lines, f"{how} seed of explore.json: {problem}", "exploration: not run"])
        report = explore(
            app,
            seed,
            config.get("samples", {}),
            Bounds(**config.get("bounds", {})),
            scope and scope.invariants,
            # Whether a row can still move on depends on every operation.
            scope and (scope.operations if not (app.flows and scope.operations) else None),
            progress=progress,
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
    out |= {f"law {n}": json.dumps(strip(d)) for n, d in program["laws"].items()}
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
        self.notes = self.root / "notes.json"
        if self.graph.exists() and self.text.exists():
            raise EditError(f"{self.root} has both program.json and program.ifl; keep one")

    @property
    def is_text(self) -> bool:
        return self.text.exists()

    def head(self) -> Program:
        if self.is_text:
            return parse_program(self.text.read_text())
        return {**{kind: {} for kind in KINDS}, **load_json(self.graph, {})}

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
                lines.append((f"{WORD[kind]} {name}" if kind in ("invariants", "laws") else signature(kind, name, decl)) + doc)
        lines += [f"required {signature(kind, n, d)}" for kind in KINDS for n, d in self.required()[kind].items()]
        lines += self.open_decisions(Compiler(self.whole(p)))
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
    def edit(
        self, text: str, at: str | None = None, change_contracts: bool = False, dry_run: bool = False, since: str | None = None, ask: bool = False
    ) -> Result:
        """Apply edits atomically and check whatever they could have broken."""
        if self.is_text:
            return False, "this project is text: change program.ifl and run check. For edits, `convert graph program.ifl > program.json` and remove program.ifl"
        old = self.load()
        if at and at != revision(old):
            return False, f"nothing was changed: the program is at revision {revision(old)}, not {at}"
        edits = parse_edits(text)
        if since and (clash := self.clashes(edits, since)):
            return False, f"nothing was changed: since {since} the program changed in {clash}, which this edit depends on or changes"
        new, problems, done = run(old, edits, self.idiom)
        if not problems:
            problems = Compiler(self.whole(new)).problems
        if problems:
            return False, "\n".join(["nothing was changed:", *(f"  {p}" for p in problems)])
        change = self.change(done, text)
        # Renaming inside a rule is not a change to the rule.
        renamed, _ = apply(old, [e for e in done if e["edit"] == "rename"])
        before, after = contracts_of(renamed), contracts_of(new)
        head = self.head()
        settled = {d["id"] for k in WORD for d in head[k].values()}  # a rule of this draft may still change
        mine = {f"{WORD[k]} {n}" for k in WORD for n, d in renamed[k].items() if d["id"] not in settled}
        lost = [name for name, rule in before.items() if after.get(name) != rule and name not in mine]
        if lost and not change_contracts:
            return False, (
                f"nothing was changed: this alters or removes {'; '.join(lost)}. If the rule itself is meant to "
                "change, repeat the edit with --change-contracts."
            )
        changed = self._changed_names(head, new)
        diff = semantic_diff(old, new)
        ok, report = self.verify(new, changed)
        report += "".join(f"\n{line}" for line in self.behaviour(head, new, changed))
        kept, lines = self.keeps(change, head, new)
        ok &= kept
        report += "".join(f"\n{line}" for line in lines)
        rev = revision(new)
        if ok and (ask or os.environ.get("IFL_ASK") == "yes"):
            report += self.unsettled(head, new, changed)
        if dry_run:
            return ok, f"{diff}\n\n{report}\ndry run: nothing was changed"
        if ok:
            self.commit(new, change)
            return True, f"{diff}\n\n{report}\ncommitted revision {rev}"
        self.reject(change, revision(old), report)
        self.draft.write_text(json.dumps(new, indent=1) + "\n")
        self.pending.write_text(json.dumps(change, indent=1) + "\n")
        return False, (
            f"{diff}\n\n{report}\nkept as draft {rev}, not committed. Further edits apply to the draft; "
            "it is committed once everything passes. `discard` drops it."
        )

    @staticmethod
    def _changed_names(old: Program, new: Program) -> set[str]:
        return {n for k in KINDS for n in {**old[k], **new[k]} if strip(old[k].get(n)) != strip(new[k].get(n))}

    @property
    def pending(self) -> Path:
        """What the draft is meant to do and keep."""
        return self.root / "draft-change.json"

    def change(self, done: list[dict[str, Any]], text: str) -> dict[str, Any]:
        """A change as a value: its purpose, what it promises to keep, and the edits themselves.

        Together with an earlier draft, since they will be committed as one."""
        before = load_json(self.pending, {}) if self.draft.exists() else {}
        out = {
            "edits": before.get("edits", "") + text.rstrip() + "\n",
            "intent": " ".join([before.get("intent", ""), *(e["at"] for e in done if e["edit"] == "intent")]).strip(),
            "keeps": before.get("keeps", []) + [e["content"].strip() for e in done if e["edit"] == "keep"],
        }
        if used := before.get("idioms", []) + [f"{e['at'].partition('(')[0]}@{e['version']}" for e in done if e["edit"] == "apply"]:
            plain = format_edits([e for e in done if e["edit"] not in ("apply", "intent", "keep")])
            out |= {"idioms": used, "expanded": before.get("expanded", "") + plain}
        return out

    def commit(self, program: Program, change: dict[str, Any]) -> None:
        self.history.mkdir(exist_ok=True)
        if not self.revisions() and self.graph.exists():
            self._record(self.head(), None, {"edits": "start"})
        self._record(program, revision(self.head()), change)
        self.graph.write_text(json.dumps(program, indent=1) + "\n")
        self.draft.unlink(missing_ok=True)
        self.pending.unlink(missing_ok=True)

    def reject(self, change: dict[str, Any], at: str, report: str) -> None:
        self.history.mkdir(exist_ok=True)
        why = [x for x in report.splitlines() if x.startswith(("FAILED", "BROKEN", "keep: BROKEN", "contracts: VIOLATED"))]
        if "VIOLATED" in report and not why:
            why = report[report.index("VIOLATED") :].splitlines()
        with (self.history / "rejected.jsonl").open("a") as out:
            out.write(json.dumps({"at": at, **change, "why": why}) + "\n")

    def rejected(self) -> list[dict[str, Any]]:
        path = self.history / "rejected.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def _record(self, program: Program, parent: str | None, change: dict[str, Any]) -> None:
        number = len(self.revisions())
        entry = {"revision": revision(program), "parent": parent, **change, "program": program}
        (self.history / f"{number:04}-{entry['revision']}.json").write_text(json.dumps(entry, indent=1) + "\n")

    def revisions(self) -> list[dict[str, Any]]:
        return [json.loads(p.read_text()) for p in sorted(self.history.glob("[0-9]*.json"))]

    def log(self) -> str:
        lines = []
        for entry in self.revisions():
            heads = [x for x in entry["edits"].splitlines() if x.strip() and x[0] not in " \t"]
            lines.append(f"{entry['revision']}  {entry.get('intent') or '; '.join(heads)}")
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
        self.commit(program, {"edits": f"rollback to {rev}"})
        return f"the program is again as it was at revision {rev}"

    def discard(self) -> str:
        self.draft.unlink(missing_ok=True)
        self.pending.unlink(missing_ok=True)
        return f"no draft; at revision {revision(self.head())}"

    # -- checking
    def required(self) -> Program:
        """Rules given from outside, with any fn they need."""
        path = self.root / "requirements.ifl"
        return parse_program(path.read_text() if path.exists() else "")

    def whole(self, program: Program) -> Program:
        """The program together with what is required of it."""
        extra = self.required()
        if twice := [n for k in KINDS for n in extra[k] if any(n in program[j] for j in KINDS)]:
            raise EditError(f"{twice[0]} is the name of a requirement; choose another")
        return {**program, **{k: {**program[k], **extra[k]} for k in KINDS}}

    def samples(self) -> Samples:
        return exploration(self.root).get("samples", {})

    def laws(self, program: Program, names_: list[str]) -> Result:
        """Test laws. For a broken comparison, say what its two sides are."""
        app, compiled = compile_program(program)
        ok, lines = True, []
        for name in names_:
            verdict = test_law(app, name, self.samples())
            ok &= verdict.state != "broken"
            node = parse_expr(program["laws"][name]["expr"])
            if verdict.state == "broken" and not verdict.detail and node[0] == "bin" and node[1] in ("==", "<=", ">=", "<", ">"):
                run_ = Interpreter(program, compiled, app)
                # The checker resolved variant constructors in the whole expression.
                run_.where = (program["laws"][name], "expr")
                world = app.world(app, app.empty_state(), Script([]))
                sides = [f"{show(n)} is {json.dumps(encode(run_.expr(world, n, verdict.args)))}" for n in node[2:]]
                verdict.detail = ", but ".join(sides)
            lines.append(verdict.text())
        return ok, lines

    def keeps(self, change: dict[str, Any], old: Program, new: Program) -> Result:
        """Test what a change promises about the program before it."""
        if not change.get("keeps"):
            return True, []
        ok, lines = self.laws(*with_old(new, old, change["keeps"]))
        return ok, [f"keep: {line}".replace("old_", "old.") for line in lines]

    def behaviour(self, old: Program, new: Program, changed: set[str]) -> list[str]:
        """What a change does to the results of functions, whether or not a rule mentions it."""
        lines = []
        for name, found in self.differences([old, new], changed):
            if not found.count:
                lines.append(f"behaviour: {name} gives the same on {found.tried} sampled inputs")
            else:
                was, now = map(json.dumps, found.results)
                lines.append(f"behaviour: {name} differs on {found.count} of {found.tried} inputs, e.g. {show_args(found.args)}: was {was}, now {now}")
        return lines

    def differences(self, programs: list[Program], changed: set[str]) -> list[tuple[str, Difference]]:
        try:
            built = [compile_program(self.whole(p)) for p in programs]
        except ProgramError:  # the older one may not fit the present requirements
            return []
        first, facts = programs[0], [c.facts for _, c in built]
        out = []
        for name, decl in first["functions"].items():
            plain = all(name in f and not f[name].reads for f in facts)
            same = all(p["functions"].get(name, {}).get("params") == decl["params"] for p in programs)
            touched = any({name, *f[name].calls} & changed for f in facts if name in f)
            if plain and same and touched and not any("ref " in t for t in decl["params"].values()):
                out.append((name, compare([a for a, _ in built], name, self.samples())))
        return out

    def open_decisions(self, compiled: Compiler) -> list[str]:
        """Each hole, with what is there to fill it."""
        lines = []
        for name, hole in compiled.holes.items():
            known = ", ".join(f"{n}: {show_type(t)}" for n, t in hole.scope.items())
            line = f"open: ?{name}: {show_type(hole.type) if hole.type else 'statements'} in {hole.where}; known there: {known or 'nothing'}"
            if hole.type:
                ready = [n for n, t in hole.scope.items() if fits(t, hole.type)]
                ready += compiled.p["enums"].get(hole.type[-1], {}).get("variants", [])
                ready += [f"{f}(...)" for f, d in compiled.p["functions"].items() if d.get("returns") == show_type(hole.type)]
                line += f"; fits as it is: {', '.join(ready)}" if ready else ""
            lines.append(line)
        return lines

    def verify(self, program: Program, changed: set[str] | None = None) -> Result:
        program = self.whole(program)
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
        due = [n for n in program["laws"] if scope is None or n in changed or facts[n].calls & changed]
        kept, lines = self.laws(program, due)
        ok &= kept
        report += "".join(f"\nlaw {line}" if not line.startswith("BROKEN") else f"\n{line}" for line in lines)
        report += "".join(f"\n{line}" for line in self.open_decisions(compiled))
        if with_ensures - testable:
            report += f"\nnot checked: contracts of {names(with_ensures - testable)}, except as operations call them"
        return ok, report

    def check(self) -> Result:
        try:
            return self.verify(self.load())
        except SyntaxProblem as exc:
            return False, f"syntax error: {exc}"
        except (ProgramError, ValueError) as exc:
            return False, str(exc)

    def release(self) -> Result:
        """Only a finished program can be released: nothing open, broken, or left untested."""
        if self.draft.exists():
            return False, "not released: there is a draft"
        ok, report = self.check()
        if not ok:
            return False, f"{report}\nnot released: a check fails"
        program = self.whole(self.head())
        _, compiled = compile_program(program)
        public = [*program["functions"], *(n for n, d in program["operations"].items() if not d.get("internal"))]
        reached = {h: n for n in public for h in compiled.facts[n].holes}
        if reached:
            return False, f"{report}\nnot released: {', '.join(f'?{h} can be reached from {n}' for h, n in reached.items())}"
        if "NOT TESTED" in report:
            return False, f"{report}\nnot released: a law was never tested; add samples to explore.json"
        out = self.root / "release" / f"{revision(self.head())}.py"
        out.parent.mkdir(exist_ok=True)
        out.write_text(compiled.source)
        return True, f"{report}\nreleased {out.name}"

    def unsettled(self, old: Program, program: Program, changed: set[str]) -> str:
        """Choices in the changed routines that no rule makes."""
        whole = self.whole(program)
        app, compiled = compile_program(whole)
        facts = compiled.facts
        ready = {n for n in changed if n in facts and not facts[n].holes}
        found = questions(
            app,
            variants(old, program, ready, lambda p, wrap: compile_program(self.whole(p), wrap)[0]),
            lambda name: [law for law in whole["laws"] if name in facts[law].calls],
            exploration(self.root),
        )
        if not found:
            return ""
        return "\n".join(["", "decided in this change, and by no rule:", *(f"  {line}" for line in found), ASK])

    # -- changes that were written for another revision
    def clashes(self, edits: list[dict[str, Any]], since: str) -> str:
        """Which later changes touch what these edits touch or rely on."""
        base, now = self.at_revision(since), self.load()
        mine, problems = apply(base, edits, self.idiom)
        if problems:
            raise EditError(f"these edits do not fit revision {since} either: {problems[0]}")

        def reach(program: Program, changed: set[str]) -> set[str]:
            facts = Compiler(program).facts
            used = [facts[n] for n in changed if n in facts]
            return changed.union(*(f.calls | {x.partition(".")[0] for x in f.reads | f.writes} for f in used))

        ours, theirs = self._changed_names(base, mine), self._changed_names(base, now)
        return ", ".join(sorted(theirs & reach(mine, ours) | ours & reach(now, theirs)))

    # -- deciding what is open
    def attempt(self, hole: str, options: list[str]) -> Result:
        """Try expressions for a hole; say which rules refuse, and what tells the others apart."""
        old, lines, good = self.load(), [], {}
        for i, text in enumerate(options, 1):
            new, problems = apply(old, [{"edit": "fill", "at": f"{hole} {text}"}])
            if problems:
                lines.append(f"{i}. {text}: {problems[0].message}")
                continue
            ok, report = self.verify(new)
            wrong = [x for x in report.splitlines() if x.startswith(("FAILED", "BROKEN")) or "VIOLATED" in x]
            lines.append(f"{i}. {text}: {'passes every check' if ok else wrong[0] if wrong else report}")
            if ok:
                good[i] = new
        if len(good) > 1:
            where = Compiler(old).holes[hole.removeprefix("?")].where.partition("/")[0]
            for name, found in self.differences([*good.values()], {where}):
                shown = "; ".join(f"{i} gives {json.dumps(r)}" for i, r in zip(good, found.results))
                lines.append(
                    f"{name}{show_args(found.args)}: {shown}. They differ on {found.count} of {found.tried} inputs, and nothing that is checked says which is right."
                    if found.count
                    else f"{name}: no difference between {', '.join(map(str, good))} on {found.tried} inputs"
                )
        return bool(good), "\n".join(lines)

    # -- idioms
    def idiom(self, name: str, version: str | None = None) -> Any:
        """The library that has this version of an idiom. Every library text ever used is kept."""
        from .idioms import Library

        path, kept = self.root / "library.ifl", self.history / "library"
        texts = [path.read_text()] if path.exists() else []
        texts += [p.read_text() for p in sorted(kept.glob("*.ifl"))] if version else []
        for i, text in enumerate(texts):
            library = Library(text)
            if name in library.names and version in (None, library.version(name)):
                if not i:
                    kept.mkdir(parents=True, exist_ok=True)
                    (kept / f"{hashlib.sha256(text.encode()).hexdigest()[:8]}.ifl").write_text(text)
                return library
        raise EditError(f"there is no idiom {name}{f'@{version}' if version else ''} in library.ifl")

    def idioms(self, *wanted: str) -> str:
        from .idioms import PRELUDE, Library

        path = self.root / "library.ifl"
        if wanted == ("schema",):
            return PRELUDE.rstrip()
        if not path.exists():
            return "no library.ifl. `idioms schema` shows what an idiom can ask about a program"
        library = Library(path.read_text())
        if wanted:
            return "\n\n".join(print_declaration("operations", n, library.program["operations"][n]) for n in wanted)
        used = [i for e in self.revisions() for i in e.get("idioms", [])]
        refused = [i for e in self.rejected() for i in e.get("idioms", [])]
        lines = []
        for name in library.names:
            tag = f"{name}@{library.version(name)}"
            lines.append(f"{library.describe(name)}  [{tag}: committed {used.count(tag)}x, failed checks {refused.count(tag)}x]")
        return "\n".join(lines) or "library.ifl has no idioms"

    # -- what a newcomer needs
    def note(self, kind: str, text: str, about: list[str]) -> str:
        """Record something that no check covers. It goes stale when what it is about changes."""
        program = self.load()
        for name in about:
            self.find(name)
        entry = {"kind": kind, "text": text, "about": {n: self._mark(program, n) for n in about}}
        self.notes.write_text(json.dumps([*load_json(self.notes, []), entry], indent=1) + "\n")
        return f"noted ({kind})"

    @staticmethod
    def _mark(program: Program, name: str) -> str:
        found = next((strip(program[k][name]) for k in KINDS if name in program[k]), None)
        return hashlib.sha256(json.dumps(found, sort_keys=True).encode()).hexdigest()[:8]

    def status(self) -> Result:
        """Everything someone needs to go on without having seen the work so far."""
        ok, report = self.check()
        program = self.load()
        lines = [] if self.is_text else [f"revision {revision(self.head())}" + (", with a draft that does not pass yet" if self.draft.exists() else "")]
        if self.draft.exists():
            change = load_json(self.pending, {})
            lines += [f"draft is for: {change['intent']}"] if change.get("intent") else []
            lines.append(semantic_diff(self.head(), program))
            if program["functions"]:
                kept, promised = self.keeps(change, self.head(), program)
                ok, report = ok and kept, "\n".join([report, *promised])
        lines += ["", "checked now:", *(f"  {x}" for x in report.splitlines())]
        if failed := self.rejected():
            lines += ["", "tried and refused:"]
            for entry in failed[-5:]:
                lines += [f"  {entry['intent'] or entry['edits'].splitlines()[0]}", *(f"    {w}" for w in entry["why"][:2])]
        if notes := load_json(self.notes, []):
            lines += ["", "noted, not checked:"]
            for entry in notes:
                stale = [n for n, mark in entry["about"].items() if self._mark(program, n) != mark]
                about = f" (about {', '.join(entry['about'])})" if entry["about"] else ""
                lines.append(f"  {entry['kind']}: {entry['text']}{about}" + (f" STALE: {', '.join(stale)} changed since" if stale else ""))
        if not self.is_text and self.revisions():
            lines += ["", "history:", *(f"  {x}" for x in self.log().splitlines()[-5:])]
        return ok, "\n".join(lines)
