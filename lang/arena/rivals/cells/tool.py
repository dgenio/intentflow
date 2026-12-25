"""Read, change and check a program of cells. Every command prints plain text."""

from __future__ import annotations

import argparse
import copy
import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

from ifl.project import check_app
from ifl.values import encode
from ifl.world import run_scenario

from .lang import FILE, WORDS, CellError, Cells, Table, address, build, compile_cells, group, ordered, parse_cell, parse_cells
from .lang import print_cell, print_cells, read

EDITS = """\
CELL                 a whole cell; it replaces the one at its address, if there is one
delete ADDRESS ...   cells, or a table, fn or op with everything under it
rename OLD NEW       a name (x, Table.field, op.param, op.name) with every use, or op.10 op.25 to move a cell"""


def hint(name: str, options: Any) -> str:
    close = difflib.get_close_matches(name, list(options), 3)
    return f"; did you mean {' or '.join(close)}?" if close else ""


def select(cells: Table, name: str) -> list[str]:
    """Addresses under a name: one cell, a declaration with its cells, or a kind."""
    if name in cells and cells[name]["kind"] not in ("fn", "op"):
        return [name]
    found = [at for at, c in cells.items() if group(c) == name or c["kind"] == name]
    if not found:
        raise CellError(f"there is no cell {name!r}" + hint(name, {*cells, *map(group, cells.values())}))
    return found


def listing(cells: Table, wanted: Any) -> str:
    return "\n".join(print_cell(c) for c in ordered(cells) if address(c) in wanted)


# -- changing


def rename(cells: Table, old: str, new: str) -> Table:
    if old in cells and cells[old]["kind"] == "step":
        cells[old] |= {"n": parse_cell(f"{new} pass")["n"], "owner": new.partition(".")[0]}
    else:
        owner, _, last = old.rpartition(".")
        entity, new = ((owner, last) if owner else (old,)), new.rpartition(".")[2]
        if not re.fullmatch(r"[A-Za-z_]\w*", new) or new in WORDS:
            raise CellError(f"{new!r} cannot be a name")
        uses = {(id(u.holder), u.key, u.pos): u for u in compile_cells(cells).uses if u.entity == entity}
        if not uses:
            raise CellError(f"nothing is called {old}" + hint(old, cells))
        # Right to left, so that earlier offsets in the same text stay valid.
        for use in sorted(uses.values(), key=lambda u: -(u.pos or 0)):
            holder, key, pos = use.holder, use.key, use.pos
            if pos is None:
                holder[key] = new
            elif pos >= 0:
                holder[key] = holder[key][:pos] + new + holder[key][pos + len(last) :]
            elif new in holder:
                raise CellError(f"{owner}{'.' if owner else ''}{new} already exists")
            else:
                pairs = [(new if k == key else k, v) for k, v in holder.items()]
                holder.clear()
                holder.update(pairs)
        for cell in cells.values():
            if owner and (cell.get("table"), cell.get("field")) == entity:
                cell["field"] = new
            for key in () if owner else ("name", "table", "owner"):
                if cell.get(key) == old and not (key == "name" and cell["kind"] == "step"):
                    cell[key] = new
    out = {address(c): c for c in cells.values()}
    if len(out) != len(cells):
        raise CellError(f"{new} already exists")
    return out


def apply(cells: Table, text: str) -> Table:
    """The program after some edits. Edits run in order, all or nothing."""
    new = copy.deepcopy(cells)
    for number, line in enumerate(text.splitlines(), 1):
        word, *names = line.split() or [""]
        try:
            if word == "delete" and names:
                for name in re.findall(r"flow \S+|\S+", line.partition("delete")[2]):
                    for at in select(new, name):
                        del new[at]
            elif word == "rename" and len(names) == 2:
                new = rename(new, *names)
            elif word in ("delete", "rename"):
                raise CellError(f"expected\n{EDITS}")
            elif word:
                cell = parse_cell(line)
                new[address(cell)] = cell
        except CellError as exc:
            raise CellError(f"edit line {number}: {exc}") from None
    return new


def report_changes(old: Table, new: Table, text: str) -> str:
    """What the sender does not know yet: what was there before, and where names changed."""
    sent = {address(parse_cell(x)) for x in text.splitlines() if x.strip() and x.split()[0] not in ("delete", "rename")}
    lines = [f"deleted: {print_cell(c)}" for c in ordered(old) if address(c) not in new]
    added = [address(c) for c in ordered(new) if address(c) not in old]
    changed = [address(c) for c in ordered(new) if address(c) in old and print_cell(c) != print_cell(old[address(c)])]
    lines += [f"replaced: {print_cell(old[at])}" for at in changed if at in sent]
    lines += [f"added: {', '.join(added)}"] if added else []
    renamed = [at for at in changed if at not in sent]
    return "\n".join(lines + ([f"names changed in: {', '.join(renamed)}"] if renamed else [])) or "nothing is different"


def edit(root: Path, text: str) -> tuple[bool, str]:
    old = read(root)
    try:
        new = apply(old, text)
        compiled = compile_cells(new)
    except CellError as exc:
        return False, f"nothing was changed:\n{exc}"
    path = root / FILE
    path.with_suffix(".new").write_text(print_cells(new))
    path.with_suffix(".new").replace(path)
    ok, report = verify(compiled, root)
    return ok, f"saved\n{report_changes(old, new, text)}\n{report}" + ("" if ok else "\nThe check fails, but the edit is saved: edit again.")


# -- asking


def verify(compiled: Cells, root: Path) -> tuple[bool, str]:
    ok, report = check_app(build(compiled), root)
    return ok, "\n".join([report, *(f"note: {n}" for n in compiled.unused())])


def uses(cells: Table, name: str) -> str:
    """Every cell that mentions a name, by what the name refers to."""
    compiled = compile_cells(cells)
    owner, _, last = name.rpartition(".")
    found = {u.where for u in compiled.uses if u.entity == ((owner, last) if owner else (name,))}
    if not found:
        raise CellError(f"nothing is called {name!r}" + hint(name, {".".join(u.entity) for u in compiled.uses}))
    return listing(cells, found)


def context(cells: Table, name: str) -> str:
    """The cells of a fn or op, and every declaration needed to read or change them."""
    compiled = compile_cells(cells)
    if name not in compiled.steps:
        raise CellError(f"there is no fn or op {name!r}" + hint(name, compiled.steps))
    entities = {u.entity for u in compiled.uses if u.where.partition(".")[0] == name}
    facts = compiled.facts
    wanted = {at for at, c in cells.items() if group(c) == name}
    for at, cell in cells.items():
        if cell["kind"] in ("field", "flow"):
            keys = {(cell["table"], cell["field"]), (cell["table"],)} if (cell["table"],) in entities else {(cell["table"], cell["field"])}
            wanted |= {at} if keys & entities else set()
        elif cell["kind"] == "invariant":
            wanted |= {at} if facts[at].reads & facts[name].writes else set()
        elif cell["kind"] != "step":
            wanted |= {at} if any(e[0] == at for e in entities) else set()
    return listing(cells, wanted)


def run(cells: Table, steps: str) -> tuple[bool, str]:
    app, seen = build(compile_cells(cells)), {}
    app.invariants["_"] = lambda world: bool(seen.update(world.state) or True)
    problem = run_scenario(app, {"steps": json.loads(steps)}, check=True)
    lines = [f"{i}: {json.dumps(encode(r))}" for rows in seen.get("t", {}).values() for i, r in rows.items()]
    lines += [f"applied {e}: {json.dumps(encode(c))}" for e, calls in seen.get("l", {}).items() for c in calls]
    return not problem, "\n".join([problem or "ran to the end", *lines])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cells", description=__doc__)
    parser.add_argument("-C", dest="root", type=Path, default=Path("."), help="project directory")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("guide", help="the language on one page")
    show = sub.add_parser("show", help="cells: all, or those of an address, table, fn, op, or kind (op, invariant, ...)")
    show.add_argument("names", nargs="*")
    sub.add_parser("context", help="a fn or op with every declaration it touches").add_argument("name")
    sub.add_parser("uses", help="every cell that mentions a name: x, Table.field, op.name").add_argument("name")
    raw = argparse.RawDescriptionHelpFormatter
    sub.add_parser("edit", help="apply edits from stdin, save, check", epilog=EDITS, formatter_class=raw)
    sub.add_parser("check", help="check cells, run tests, explore")
    sub.add_parser("run", help="run scenario steps (JSON) and print the final state").add_argument("steps")
    args = parser.parse_args(argv)
    try:
        if args.command == "guide":
            ok, text = True, (Path(__file__).parent / "guide.md").read_text().rstrip()
        elif args.command == "edit":
            ok, text = edit(args.root, sys.stdin.read())
        elif args.command == "check":
            ok, text = verify(compile_cells(read(args.root)), args.root)
        elif args.command == "run":
            ok, text = run(read(args.root), args.steps)
        else:
            cells, ok = read(args.root), True
            if args.command == "show":
                text = listing(cells, {a for n in args.names for a in select(cells, n)}) if args.names else print_cells(cells).rstrip()
            else:
                text = {"context": context, "uses": uses}[args.command](cells, args.name)
    except (CellError, OSError, ValueError) as exc:
        ok, text = False, str(exc)
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
