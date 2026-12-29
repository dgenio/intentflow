"""Semantic edits: how an agent changes a program without rewriting files.

`apply(program, edits)` is a transaction. Every edit addresses a declaration by
name or a statement as `operation/s3`; the result is checked, and if anything is
wrong the program is unchanged and every problem is reported. New content is
given in surface syntax, so no edit needs a hand-built JSON tree.

`parse_edits` reads the line form used by the command line and the MCP server.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from .check import Compiler, Problem, Use
from .syntax import (
    KINDS,
    RESERVED,
    Parser,
    Program,
    Stmt,
    SyntaxProblem,
    assign_ids,
    blocks,
    parse_declarations,
    parse_expr,
    parse_program,
    parse_statements,
    print_program,
    print_statement,
    show,
    strip,
    walk,
)

HELP = """\
add                         then declarations on the following lines
replace NAME                then the whole new declaration
replace operation/s3        then statements to put in place of s3 and everything inside it
delete NAME                 a declaration, or a statement as operation/s3
after  operation/s3         then statements to insert after s3
before operation/s3         then statements to insert before s3
append operation/s3.BRANCH  then statements to add at the end of a branch of s3: then, else,
                            body, or the name of a case. `append operation` adds at the end
set    operation/s3 OLD => NEW     change part of one statement's own line
add-field TABLE NAME TYPE [= DEFAULT] [using EXPR]
                            using: the value in existing `insert` statements
add-value ENUM VALUE        add-flow TABLE FIELD OLD -> NEW
rename OLD NEW              a declaration, or OWNER.MEMBER (field, variant, parameter, local
                            variable, outcome), with every use
fill HOLE EXPRESSION        decide an open ?HOLE; or `fill HOLE`, then statements
apply IDIOM(arg: value)     run an idiom of library.ifl, which makes edits of its own
intent TEXT                 what this change is for; kept in the history
keep NAME(x: T) where C: E  a law for this change only; `old.f(x)` is f as last committed
Content lines are indented by at least one space. Edits run in order, all or nothing."""

_WITH_CONTENT = ("add", "replace", "after", "before", "append", "fill", "keep")


class EditError(Exception):
    pass


def apply(program: Program, edits: list[dict[str, Any]], library: Any = None) -> tuple[Program, list[Problem]]:
    """Return (new program, problems). With problems, the program is the old one."""
    return run(program, edits, library)[:2]


def run(program: Program, edits: list[dict[str, Any]], library: Any = None) -> tuple[Program, list[Problem], list[dict[str, Any]]]:
    """Like `apply`, and also return the edits made, with idioms replaced by what they emitted.

    An idiom sees the program as the edits before it left it, so idioms compose in order."""
    new, done, queue = copy.deepcopy(program), [], [dict(e) for e in edits]
    for kind in KINDS:
        new.setdefault(kind, {})
    while queue:
        edit = queue.pop(0)
        done.append(edit)
        try:
            if edit["edit"] == "apply":
                queue = _expand(new, edit, library) + queue
                if len(done) > 400:
                    raise EditError("idioms keep applying each other")
            else:
                _EDITS[edit["edit"]](new, edit)
        except KeyError as exc:
            return program, [Problem(f"edit {len(done)}", f"unknown edit or missing argument {exc}")], done
        except (EditError, SyntaxProblem, ValueError) as exc:
            by = f", emitted by {edit['by']}" if "by" in edit else ""
            where = f"edit {len(done)} ({edit['edit']} {edit.get('at', '')}{by})".replace(" )", ")")
            return program, [Problem(where, str(exc))], done
    for kind in KINDS:
        for decl in new[kind].values():
            decl.pop("line", None)
            for stmt in walk(decl.get("body", [])):
                stmt.pop("line", None)
    problems = Compiler(new).problems
    if not problems:
        try:
            projected = parse_program(print_program(new))
        except SyntaxProblem as exc:
            problems.append(Problem("edit", f"cannot parse the printed program: {exc}"))
        else:
            if strip(projected) != strip(new):
                problems.append(Problem("edit", "printing and parsing the edited program changes it"))
    return (program, problems, done) if problems else (new, [], done)


def _expand(p: Program, edit: dict[str, Any], library: Any) -> list[dict[str, Any]]:
    match = re.fullmatch(r"(\w+)(?:@(\w+))?\s*\((.*)\)", edit["at"], re.S)
    if not match:
        raise EditError("expected: apply IDIOM(name: value, ...)")
    if library is None:
        raise EditError("there is no library.ifl here, so there are no idioms")
    name, version, args = match.groups()
    chosen = library(name, version)
    edit["version"] = chosen.version(name)
    made = parse_edits(chosen.expand(name, Parser(f"({args})").args(), p))
    return [{**e, "by": name} for e in made]


def format_edits(edits: list[dict[str, Any]]) -> str:
    return "\n".join(f"{e['edit']} {e['at']}".rstrip() + "\n" + e.get("content", "") for e in edits).replace("\n\n", "\n")


def parse_edits(text: str) -> list[dict[str, Any]]:
    edits: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if line[0] in " \t":
            if not edits or "content" not in edits[-1]:
                raise EditError(f"indented line does not follow an edit that takes content: {line.strip()!r}")
            edits[-1]["content"] += line + "\n"
            continue
        word, _, rest = line.strip().partition(" ")
        if word not in _EDITS:
            raise EditError(f"unknown edit {word!r}. Edits:\n{HELP}")
        rest = rest.strip() if word == "keep" else rest.strip().rstrip(":")
        edit: dict[str, Any] = {"edit": word, "at": rest}
        if word in _WITH_CONTENT:
            edit["content"] = ""
            if word == "add" and rest:  # `add invariant x: ...` on one line
                edit = {"edit": word, "at": "", "content": line.strip()[4:] + "\n"}
            if word == "keep":
                edit = {"edit": word, "at": "", "content": rest + "\n"}
        edits.append(edit)
    return edits


# -- locating things


def _kind(p: Program, name: str) -> str:
    for kind in KINDS:
        if name in p[kind]:
            return kind
    raise EditError(f"nothing is called {name!r}" + Compiler.hint(name, [n for k in KINDS for n in p[k]]))


def _routine(p: Program, name: str) -> dict[str, Any]:
    if found := p["operations"].get(name) or p["functions"].get(name):
        return found
    raise EditError(f"no operation or fn {name!r}" + Compiler.hint(name, [*p["operations"], *p["functions"]]))


def _locate(p: Program, at: str) -> tuple[dict[str, Any], list[Stmt], int]:
    op, _, id = at.partition("/")
    decl = _routine(p, op)

    def search(body: list[Stmt]) -> tuple[list[Stmt], int] | None:
        for i, stmt in enumerate(body):
            if stmt["id"] == id:
                return body, i
            for block in blocks(stmt).values():
                if found := search(block):
                    return found
        return None

    if (found := search(decl["body"])) is None:
        raise EditError(f"{op} has no statement {id!r} (it has {', '.join(s['id'] for s in walk(decl['body']))})")
    return decl, *found


# -- edits


def _names(routine: dict[str, Any]) -> set[str]:
    """What a routine calls its values."""
    names = {*routine["params"]}
    for stmt in walk(routine["body"]):
        names.update([stmt.get("name", "")], *(case.get("binds", ()) for case in stmt.get("cases", ())))
    return names


def _add(p: Program, edit: dict[str, Any]) -> None:
    found = parse_declarations(edit["content"])
    if not found:
        raise EditError("no declaration given")
    for kind, name, decl in found:
        if any(name in p[k] for k in KINDS):
            raise EditError(f"{name} already exists; use `replace {name}`")
        p[kind][name] = decl
    assign_ids(p)


def _replace(p: Program, edit: dict[str, Any]) -> None:
    if "/" in edit["at"]:
        op, body, i = _locate(p, edit["at"])
        new = parse_statements(edit["content"], _names(op))
        if len(new) == 1:
            new[0]["id"] = body[i]["id"]
        body[i : i + 1] = new
        return assign_ids(p)
    kind, found = _kind(p, edit["at"]), parse_declarations(edit["content"])
    old = p[kind][edit["at"]]
    if len(found) != 1 or found[0][:2] != (kind, edit["at"]):
        raise EditError(f"expected exactly one declaration, of {edit['at']}; use `rename` to change a name")
    decl = {**found[0][2], "id": old["id"]}
    if "body" in decl:
        _keep_ids(old, decl)
    if old.get("doc"):
        decl.setdefault("doc", old["doc"])
    p[kind][edit["at"]] = decl
    assign_ids(p)


def _keep_ids(old: dict[str, Any], new: dict[str, Any]) -> None:
    """Statements whose own line did not change keep their ids."""
    known: dict[str, list[str]] = {}
    for stmt in walk(old["body"]):
        known.setdefault(print_statement(stmt), []).append(stmt["id"])
    new["last"] = old["last"] if "last" in old else 0
    for stmt in walk(new["body"]):
        if ids := known.get(print_statement(stmt)):
            stmt["id"] = ids.pop(0)


def _set(p: Program, edit: dict[str, Any]) -> None:
    at, _, change = edit["at"].partition(" ")
    old, arrow, new = change.partition("=>")
    _, body, i = _locate(p, at)
    line, old, new = print_statement(body[i]), old.strip(), new.strip()
    whole = re.compile(r"(?<!\w)" * old[:1].isalnum() + re.escape(old) + r"(?!\w)" * old[-1:].isalnum())
    if not arrow or not old or len(whole.findall(line)) != 1:
        raise EditError(f"expected: set {at} OLD => NEW, with OLD exactly once in `{line}`")
    line = whole.sub(lambda _: new, line)
    # Parse the line with empty blocks, then put the old blocks back.
    empty = "{ }" if blocks(body[i]) or "cases" in body[i] else ""
    statements = parse_statements(f"{line} {empty}")
    if len(statements) != 1:
        raise EditError("`set` needs exactly one statement. Use `replace` for several.")
    stmt = statements[0]
    if stmt["do"] != body[i]["do"]:
        raise EditError("`set` cannot change the kind of statement; use `replace`")
    kept = ("id", "note", *(("then", "else", "body", "cases") if empty else ()))
    body[i] = {**stmt, **{k: v for k, v in body[i].items() if k in kept}}


def _fill(p: Program, edit: dict[str, Any]) -> None:
    name, _, text = edit["at"].removeprefix("?").partition(" ")
    hole = Compiler(p).holes.get(name)
    if hole is None:
        raise EditError(f"there is no open decision ?{name}" + Compiler.hint(name, Compiler(p).holes))
    op, body, i = _locate(p, hole.where)
    if hole.type is None:
        body[i : i + 1] = parse_statements(text or edit["content"], _names(op))
        return assign_ids(p)
    inner = parse_expr(text or edit["content"])

    def substitute(node: Any) -> Any:
        if not isinstance(node, tuple):
            return node
        if node[:2] == ("hole", name):
            return inner
        return tuple(map(substitute, node))

    def filled(node: Any) -> Any:
        """Every expression of the statement itself, but not of the blocks under it."""
        if isinstance(node, str) and f"?{name}" in node:
            return show(substitute(parse_expr(node)))
        return node

    for key, value in body[i].items():
        if key != "note":
            body[i][key] = {k: filled(v) for k, v in value.items()} if isinstance(value, dict) else filled(value)


def _delete(p: Program, edit: dict[str, Any]) -> None:
    if "/" in edit["at"]:
        _, body, i = _locate(p, edit["at"])
        del body[i]
    else:
        del p[_kind(p, edit["at"])][edit["at"]]


def _insert(offset: int) -> Any:
    def edit_(p: Program, edit: dict[str, Any]) -> None:
        op, body, i = _locate(p, edit["at"])
        body[i + offset : i + offset] = parse_statements(edit["content"], _names(op))
        assign_ids(p)

    return edit_


def _append(p: Program, edit: dict[str, Any]) -> None:
    path, _, branch = edit["at"].partition(".")
    if "/" not in path:
        body = _routine(p, path)["body"]
    else:
        _, parent, i = _locate(p, path)
        stmt = parent[i]
        if "cases" in stmt and branch and branch not in blocks(stmt):
            last = len(stmt["cases"]) - ("else" in blocks(stmt))  # a new case goes before `else`
            stmt["cases"].insert(last, {"case": branch, "body": []})
        if branch not in blocks(stmt):
            raise EditError(f"{path} has no branch {branch!r} (it has {', '.join(blocks(stmt)) or 'none'})")
        body = blocks(stmt)[branch]
    body += parse_statements(edit["content"], _names(_routine(p, path.partition("/")[0])))
    assign_ids(p)


_FIELD = re.compile(r"(\w+)[ .](\w+):? +([^=]+?)(?: *= *(.+?))?(?: +using +(.+))?$")


def _add_field(p: Program, edit: dict[str, Any]) -> None:
    match = _FIELD.match(edit["at"])
    if not match or match[1] not in p["tables"]:
        raise EditError("expected: add-field TABLE NAME TYPE [= DEFAULT] [using EXPR]")
    table, name, type_, default, using = match.groups()
    fields = p["tables"][table]["fields"]
    if name in fields:
        raise EditError(f"{table}.{name} already exists")
    fields[name] = {"type": type_, **({"default": show(parse_expr(default))} if default else {})}
    if using:
        for stmt in (s for op in p["operations"].values() for s in walk(op["body"])):
            if stmt["do"] == "insert" and stmt["table"] == table:
                stmt["values"][name] = show(parse_expr(using))


def _add_value(p: Program, edit: dict[str, Any]) -> None:
    enum, *values = edit["at"].replace(",", " ").split()
    if enum not in p["enums"]:
        raise EditError(f"unknown enum {enum!r}" + Compiler.hint(enum, p["enums"]))
    p["enums"][enum]["variants"].update({v: {} for v in values if v not in p["enums"][enum]["variants"]})


def _add_flow(p: Program, edit: dict[str, Any]) -> None:
    match = re.match(r"(\w+)[ .](\w+):? +(\w+) *-> *(.+)$", edit["at"])
    if not match or match[1] not in p["tables"]:
        raise EditError("expected: add-flow TABLE FIELD OLD -> NEW")
    pairs = p["tables"][match[1]].setdefault("flows", {}).setdefault(match[2], [])
    pairs += [[match[3], new] for new in re.split(r"[|, ]+", match[4].strip()) if [match[3], new] not in pairs]


def _rename(p: Program, edit: dict[str, Any]) -> None:
    try:
        old, new = edit["at"].split()
    except ValueError:
        raise EditError("expected: rename OLD NEW") from None
    entity = tuple(old.split("."))
    new = new.rpartition(".")[2]
    if not re.fullmatch(r"[A-Za-z_]\w*", new) or new in RESERVED:
        raise EditError(f"{new!r} cannot be a name")
    uses = references(p, entity)
    if not uses:
        raise EditError(f"nothing is called {old}")
    # Right to left, so that earlier offsets in the same text stay valid.
    for use in sorted(uses, key=lambda u: -(u.pos or 0)):
        text = use.key if use.pos == -1 else use.holder[use.key]
        if use.pos is None:
            use.holder[use.key] = new
        elif use.pos >= 0:
            use.holder[use.key] = text[: use.pos] + new + text[use.pos + len(entity[-1]) :]
        else:
            if new in use.holder:
                raise EditError(f"{new!r} already exists")
            items = [(new if k == use.key else k, v) for k, v in use.holder.items()]
            use.holder.clear()
            use.holder.update(items)


def references(p: Program, entity: tuple[str, ...]) -> list[Use]:
    """Every mention of a declaration or OWNER.MEMBER, by what it refers to."""
    seen: set[tuple[Any, ...]] = set()
    out = []
    for use in Compiler(p).uses:
        mark = (id(use.holder), use.key, use.pos)
        if use.entity == entity and mark not in seen:
            seen.add(mark)
            out.append(use)
    return out


_EDITS = {
    "add": _add, "replace": _replace, "delete": _delete, "after": _insert(1), "before": _insert(0),
    "append": _append, "add-field": _add_field, "add-value": _add_value, "add-flow": _add_flow,
    "rename": _rename, "set": _set, "fill": _fill, "apply": _expand,
    # These say something about the change and do nothing to the program.
    "intent": lambda p, edit: None, "keep": lambda p, edit: None,
}


# -- laws about a change


def with_old(new: Program, old: Program, laws: list[str]) -> tuple[Program, list[str]]:
    """The new program plus laws in which `old.f` is the old program's f.

    Everything f uses comes along as `old_...`, except types that are the same."""
    text = "\n".join(f"law {law}" for law in laws)
    wanted = set(re.findall(r"\bold\.(\w+)", text))
    facts = Compiler(old).facts
    if unknown := sorted(n for n in wanted if n not in old["functions"]):
        raise EditError(f"`old.` works for a fn of the program before this change, and {unknown[0]} is not one")
    needed = wanted.union(*(facts[n].calls for n in wanted))
    before = copy.deepcopy(old)
    changed = [n for k in ("enums", "records") for n, d in old[k].items() if strip(d) != strip(new[k].get(n))]
    for name in [*sorted(needed), *changed]:
        _rename(before, {"at": f"{name} old_{name}"})
    merged = copy.deepcopy(new)
    for kind in ("enums", "records", "functions"):
        merged[kind] |= {n: d for n, d in before[kind].items() if n.startswith("old_")}
    found = parse_declarations(re.sub(r"\bold\.(\w+)", r"old_\1", text))
    for _, name, decl in found:
        merged["laws"][name] = decl
    return merged, [name for _, name, _ in found]
