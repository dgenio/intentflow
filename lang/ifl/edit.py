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
    Program,
    Stmt,
    SyntaxProblem,
    assign_ids,
    blocks,
    parse_declarations,
    parse_expr,
    parse_statements,
    print_statement,
    show,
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
Content lines are indented by at least one space. Edits run in order, all or nothing."""

_WITH_CONTENT = ("add", "replace", "after", "before", "append")


class EditError(Exception):
    pass


def apply(program: Program, edits: list[dict[str, Any]]) -> tuple[Program, list[Problem]]:
    """Return (new program, problems). With problems, the program is the old one."""
    new = copy.deepcopy(program)
    for kind in KINDS:
        new.setdefault(kind, {})
    for i, edit in enumerate(edits, 1):
        try:
            _EDITS[edit["edit"]](new, edit)
        except KeyError as exc:
            return program, [Problem(f"edit {i}", f"unknown edit or missing argument {exc}")]
        except (EditError, SyntaxProblem) as exc:
            return program, [Problem(f"edit {i} ({edit['edit']} {edit.get('at', '')})".replace(" )", ")"), str(exc))]
    for kind in KINDS:
        for decl in new[kind].values():
            decl.pop("line", None)
            for stmt in walk(decl.get("body", [])):
                stmt.pop("line", None)
    problems = Compiler(new).problems
    return (program, problems) if problems else (new, [])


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
        rest = rest.strip().rstrip(":")
        edit: dict[str, Any] = {"edit": word, "at": rest}
        if word in _WITH_CONTENT:
            edit["content"] = ""
            if word == "add" and rest:  # `add invariant x: ...` on one line
                edit = {"edit": word, "at": "", "content": line.strip()[4:] + "\n"}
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
        new = parse_statements(edit["content"])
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
    if not arrow or line.count(old) != 1:
        raise EditError(f"expected: set {at} OLD => NEW, with OLD exactly once in `{line}`")
    line = line.replace(old, new)
    # Parse the line with empty blocks, then put the old blocks back.
    empty = "{ }" if blocks(body[i]) or "cases" in body[i] else ""
    stmt = parse_statements(f"{line} {empty}")[0]
    if stmt["do"] != body[i]["do"]:
        raise EditError("`set` cannot change the kind of statement; use `replace`")
    kept = ("id", "note", *(("then", "else", "body", "cases") if empty else ()))
    body[i] = {**stmt, **{k: v for k, v in body[i].items() if k in kept}}


def _delete(p: Program, edit: dict[str, Any]) -> None:
    if "/" in edit["at"]:
        _, body, i = _locate(p, edit["at"])
        del body[i]
    else:
        del p[_kind(p, edit["at"])][edit["at"]]


def _insert(offset: int) -> Any:
    def edit_(p: Program, edit: dict[str, Any]) -> None:
        op, body, i = _locate(p, edit["at"])
        body[i + offset : i + offset] = parse_statements(edit["content"])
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
            stmt["cases"].append({"case": branch, "body": []})
        if branch not in blocks(stmt):
            raise EditError(f"{path} has no branch {branch!r} (it has {', '.join(blocks(stmt)) or 'none'})")
        body = blocks(stmt)[branch]
    body += parse_statements(edit["content"])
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
    "rename": _rename, "set": _set,
}
