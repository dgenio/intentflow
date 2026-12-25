"""Structured editing of Python files by entity, for the matched baseline.

Modelled on CodeStruct-style tools: read and change named syntax-tree nodes
instead of text spans. An address is a name (`capture`), a file and a name
(`invariants.py:INVARIANTS`), a dictionary entry (`TABLES.Payment.status`,
`INVARIANTS.charged_at_most_once`), or a statement of a function by its number as
printed by `show` (`capture/3`, `capture/5.1` for the first statement inside it).
"""

from __future__ import annotations

import ast
import re
import sys
import textwrap
from pathlib import Path
from typing import Any

HELP = """\
add                      then top-level code on the following lines (new functions go before OPERATIONS)
replace ADDRESS          then the new code for it
delete ADDRESS
after ADDRESS            then statements to insert after it (or dictionary entries after an entry)
before ADDRESS           then the same, before it
set ADDRESS OLD => NEW   change part of it; OLD must occur exactly once
rename OLD NEW           a function, parameter or variable (`capture.payment`), or a quoted name such as a
                         field, table or status (`'amount'`), wherever it is that exact name
Content lines are indented by at least one space. Edits run in order, all or nothing."""


class EditError(Exception):
    pass


class Source:
    def __init__(self, root: Path) -> None:
        self.files = {p.name: p.read_text() for p in sorted(root.glob("*.py"))}

    def trees(self) -> dict[str, ast.Module]:
        return {name: ast.parse(text, name) for name, text in self.files.items()}

    # -- addresses
    def locate(self, address: str) -> tuple[str, int, int, ast.AST]:
        """(file, first line, last line) of a node, 1-based and inclusive."""
        only, _, path = address.rpartition(":")
        path, _, numbers = path.partition("/")
        head, *keys = re.findall(r"[^.()]+|\([^)]*\)", path)
        for file, tree in self.trees().items():
            if only and only != file:
                continue
            for node in tree.body:
                if name_of(node) != head:
                    continue
                if numbers:
                    node = statement(node, numbers, address)
                    return file, node.lineno, node.end_lineno or node.lineno, node
                if not keys:
                    first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
                    return file, first, node.end_lineno or node.lineno, node
                return (file, *entry(node.value, keys, address))  # type: ignore[attr-defined]
        names = [name_of(n) for t in self.trees().values() for n in t.body if name_of(n)]
        raise EditError(f"nothing is called {head!r} (known: {', '.join(names)})")

    def splice(self, file: str, first: int, last: int, new: list[str]) -> None:
        lines = self.files[file].splitlines()
        lines[first - 1 : last] = new
        self.files[file] = "\n".join(lines) + "\n"

    def indent(self, file: str, line: int) -> str:
        text = self.files[file].splitlines()[line - 1]
        return text[: len(text) - len(text.lstrip())]


def name_of(node: ast.AST) -> str:
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return node.name
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    return ""


def blocks(node: ast.AST) -> list[ast.stmt]:
    out: list[ast.stmt] = []
    for part in ("body", "orelse", "finalbody"):
        out += [s for s in getattr(node, part, []) if isinstance(s, ast.stmt)]
    return out


def statement(node: ast.AST, numbers: str, address: str) -> Any:
    for number in numbers.split("."):
        inside = blocks(node)
        if not number.isdigit() or not 1 <= int(number) <= len(inside):
            raise EditError(f"{address}: there is no such statement; `show` prints the numbers")
        node = inside[int(number) - 1]
    return node


def entry(node: ast.AST, keys: list[str], address: str) -> tuple[int, int, ast.AST]:
    key_node: ast.AST = node
    for key in keys:
        if isinstance(node, ast.Tuple) and node.elts and isinstance(node.elts[0], ast.Dict):
            node = node.elts[0]
        if not isinstance(node, ast.Dict):
            raise EditError(f"{address}: {key} is not inside a dictionary")
        named = {ast.literal_eval(k) if k else None: (k, v) for k, v in zip(node.keys, node.values)}
        named = {k if isinstance(k, str) else "(" + ", ".join(k) + ")": kv for k, kv in named.items()}
        if key not in named:
            raise EditError(f"{address}: no entry {key!r} (it has {', '.join(named)})")
        key_node, node = named[key]
    return key_node.lineno, node.end_lineno or node.lineno, node


def show(root: Path, addresses: list[str]) -> str:
    source, out = Source(root), []
    if not addresses:
        return "\n\n".join(f"### {name}\n{text.rstrip()}" for name, text in source.files.items())
    for address in addresses:
        file, first, last, node = source.locate(address)
        numbers: dict[int, str] = {}
        if isinstance(node, ast.FunctionDef):

            def number(parent: ast.AST, prefix: str, numbers: dict[int, str] = numbers) -> None:
                for i, stmt in enumerate(blocks(parent), 1):
                    numbers.setdefault(stmt.lineno, f"{prefix}{i}")
                    number(stmt, f"{prefix}{i}.")

            number(node, "")
        lines = source.files[file].splitlines()[first - 1 : last]
        out.append("\n".join(f"{numbers.get(first + i, ''):>6} | {line}" for i, line in enumerate(lines)))
    return "\n\n".join(out)


def overview(root: Path) -> str:
    out = []
    for file, tree in Source(root).trees().items():
        out.append(f"### {file}")
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                doc = ast.get_docstring(node)
                out.append(f"def {node.name}({ast.unparse(node.args)})" + (f"  # {doc.splitlines()[0]}" if doc else ""))
            elif isinstance(node, ast.Assign):
                value = node.value
                if isinstance(value, ast.Dict):
                    keys = [ast.unparse(k).strip("'") for k in value.keys if k]
                    out.append(f"{name_of(node)}: {', '.join(keys)}")
                else:
                    out.append(ast.unparse(node))
    return "\n".join(out)


def uses(root: Path, name: str) -> str:
    """Where a function, field, table, effect or status is mentioned."""
    out = []
    for file, tree in Source(root).trees().items():
        for top in tree.body:
            hits = sum(
                getattr(n, "id", getattr(n, "attr", getattr(n, "arg", getattr(n, "value", None)))) == name
                for n in ast.walk(top)
                if isinstance(n, (ast.Name, ast.Attribute, ast.arg, ast.keyword, ast.Constant))
            )
            if hits:
                out.append(f"{file}: {name_of(top)} ({hits})")
    return "\n".join(out) or f"{name} is not mentioned"


# -- edits


def apply(root: Path, text: str) -> dict[str, str]:
    """Return the new files, or raise EditError and change nothing."""
    source = Source(root)
    for word, argument, content in parse(text):
        code = textwrap.dedent(content).rstrip().splitlines()
        if word == "add":
            tree = source.trees()["app.py"]
            lists = [n for n in tree.body if name_of(n) in ("OPERATIONS", "FUNCTIONS")]
            line = lists[0].lineno if lists else len(source.files["app.py"].splitlines()) + 1
            source.splice("app.py", line, line - 1, [*code, "", ""])
        elif word == "rename":
            rename(source, argument)
        elif word == "set":
            address, _, change = argument.partition(" ")
            old, arrow, new = (part.strip() for part in change.partition("=>"))
            file, first, last, _ = source.locate(address)
            block = "\n".join(source.files[file].splitlines()[first - 1 : last])
            if not arrow or block.count(old) != 1:
                raise EditError(f"set {address}: OLD must occur exactly once in it, found {block.count(old)}")
            source.splice(file, first, last, block.replace(old, new).splitlines())
        else:
            file, first, last, _ = source.locate(argument)
            pad = source.indent(file, first)
            code = [pad + line if line else line for line in code]
            if word == "after":
                first = last + 1
            source.splice(file, first, last if word in ("replace", "delete") else first - 1, code)
        try:
            source.trees()
        except SyntaxError as exc:
            raise EditError(f"{word} {argument}: the result does not parse: {exc}") from None
    return source.files


def parse(text: str) -> list[list[str]]:
    edits: list[list[str]] = []
    for line in text.splitlines():
        if not line.strip():
            if edits:
                edits[-1][2] += "\n"
        elif line[0] in " \t":
            if not edits:
                raise EditError("content before any edit")
            edits[-1][2] += line + "\n"
        else:
            word, _, argument = line.strip().partition(" ")
            if word not in ("add", "replace", "delete", "after", "before", "set", "rename"):
                raise EditError(f"unknown edit {word!r}. Edits:\n{HELP}")
            edits.append([word, argument.strip(), ""])
    return edits


def rename(source: Source, argument: str) -> None:
    try:
        old, new = argument.split()
    except ValueError:
        raise EditError("expected: rename OLD NEW") from None
    quoted, scope = old[0] in "'\"", ""
    old, new = old.strip("'\""), new.strip("'\"").rpartition(".")[2]
    if not quoted:
        scope, _, old = old.rpartition(".")
    found = 0
    for file, tree in source.trees().items():
        lines, spots = source.files[file].splitlines(), set()
        for top in tree.body:
            if scope and name_of(top) != scope:
                continue
            for node in ast.walk(top):
                if quoted and isinstance(node, ast.Constant) and node.value == old:
                    spots.add((node.lineno, node.col_offset + 1))
                elif quoted and isinstance(node, ast.Attribute) and node.attr == old:
                    spots.add((node.end_lineno, node.end_col_offset - len(old)))
                elif isinstance(node, ast.keyword) and node.arg == old and not scope:
                    spots.add((node.lineno, node.col_offset))
                elif quoted:
                    continue
                elif isinstance(node, ast.Name) and node.id == old:
                    spots.add((node.lineno, node.col_offset))
                elif isinstance(node, ast.arg) and node.arg == old:
                    spots.add((node.lineno, node.col_offset))
                elif isinstance(node, ast.FunctionDef) and node.name == old and not scope:
                    spots.add((node.lineno, node.col_offset + 4))
        for line, column in sorted(spots, reverse=True):
            text = lines[line - 1]
            if text[column : column + len(old)] == old:
                lines[line - 1] = text[:column] + new + text[column + len(old) :]
                found += 1
        source.files[file] = "\n".join(lines) + "\n"
    if not found:
        raise EditError(f"nothing is called {argument.split()[0]}")


def main(root: Path, argv: list[str], check: Any) -> int:
    command, *rest = argv or ["help"]
    try:
        if command == "overview":
            print(overview(root))
        elif command == "show":
            print(show(root, rest))
        elif command == "uses" and rest:
            print(uses(root, rest[0]))
        elif command == "edit":
            for name, text in apply(root, sys.stdin.read()).items():
                (root / name).write_text(text)
            ok, report = check(root)
            print(report)
            return 0 if ok else 1
        elif command == "check":
            ok, report = check(root)
            print(report)
            return 0 if ok else 1
        else:
            print(f"commands: overview, show [ADDRESS...], uses NAME, check, edit (from stdin):\n{HELP}")
    except (EditError, SyntaxError) as exc:
        print(f"nothing was changed: {exc}")
        return 1
    return 0
