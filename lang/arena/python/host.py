"""Run a hand-written Python module on the shared execution model.

This is the conventional-language side of the comparison, so it is meant to be
pleasant Python: rows with attributes, lambdas for queries, plain functions."""

from __future__ import annotations

import ast
import dataclasses
import sys
import types
from pathlib import Path
from typing import Any, Callable

from ifl.project import check_app
from ifl.values import Schema
from ifl.world import App, Fail, Undecided, World

SCALARS = ("int", "text", "bool")


class Row:
    """A live view of one row: attribute reads and writes go to the state."""

    __slots__ = ("_db", "_t", "id")

    def __init__(self, db: "Db", table: str, id: str) -> None:
        for name, value in (("_db", db), ("_t", table), ("id", id)):
            object.__setattr__(self, name, value)

    def __getattr__(self, name: str) -> Any:
        spec = self._db.app.tables[self._t].get(name)
        if spec is None:
            raise AttributeError(f"{self._t} has no field {name!r}")
        value = self._db.read(self._t, self.id, name)
        return Row(self._db, spec[0][4:], value) if spec[0].startswith("ref ") else value

    def __setattr__(self, name: str, value: Any) -> None:
        self._db.write(self._t, self.id, name, plain(value))

    def __eq__(self, other: object) -> bool:
        return self.id == (other.id if isinstance(other, Row) else other)

    def __hash__(self) -> int:
        return hash(self.id)

    def __repr__(self) -> str:
        return self.id


class Call:
    """One applied effect."""

    def __init__(self, args: dict[str, Any]) -> None:
        self.__dict__.update(args)


def plain(value: Any) -> Any:
    return value.id if isinstance(value, Row) else value


class Db(World):
    def get(self, table: str, id: Any) -> Row:
        self.exists(table, plain(id))
        return Row(self, table, plain(id))

    def all(self, table: str, where: Callable[[Row], bool] | None = None) -> list[Row]:
        rows = [Row(self, table, i) for i in self.rows(table)]
        return [r for r in rows if where(r)] if where else rows

    def find(self, table: str, where: Callable[[Row], bool]) -> Row | None:
        return next(iter(self.all(table, where)), None)

    def insert(self, table: str, **values: Any) -> Row:  # type: ignore[override]
        return Row(self, table, super().insert(table, **{k: plain(v) for k, v in values.items()}))

    def applied(self, effect: str, where: Callable[[Any], bool] | None = None) -> list[Any]:  # type: ignore[override]
        params = self.app.effects[effect][0]
        calls = [
            Call({k: Row(self, params[k][4:], v) if params[k].startswith("ref ") else v for k, v in c.items()})
            for c in super().applied(effect)
        ]
        return [c for c in calls if where(c)] if where else calls

    def perform(self, effect: str, **args: Any) -> str:
        return super().perform(effect, **{k: plain(v) for k, v in args.items()})


def result(value: Any) -> Any:
    """A Python return value in the shared JSON form."""
    if isinstance(value, Row):
        return value.id
    if dataclasses.is_dataclass(value):
        return result(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {str(k): result(v) for k, v in value.items()}
    return [result(v) for v in value] if isinstance(value, (list, tuple)) else value


class Loose(Schema):
    """Python takes JSON values as they are, except where the type is known."""

    def decode(self, type_: Any, data: Any) -> Any:
        simple = isinstance(type_, str) and (type_ in (*SCALARS, *self.enums) or type_.startswith("ref "))
        return super().decode(type_, data) if simple else data


def app_from(names: dict[str, Any], rules: dict[str, Any], strict: bool = False) -> App:
    """Needs TABLES, EFFECTS and OPERATIONS; ENUMS, FLOWS, FUNCTIONS and
    INVARIANTS are optional. OPERATIONS and FUNCTIONS are lists of functions
    `(db, **args)` whose parameters are annotated with type names. `strict` refuses a flow
    that would never be enforced, which programs of earlier experiments have."""
    enums = {n: {v: {} for v in values} for n, values in names.get("ENUMS", {}).items()}
    flows = {key: frozenset(map(tuple, pairs)) for key, pairs in names.get("FLOWS", {}).items()}
    for key, pairs in flows.items() if strict else ():
        table, name = key if isinstance(key, tuple) and len(key) == 2 else ("", "")
        type_ = names["TABLES"].get(table, {}).get(name, "")
        values = {*enums.get(type_[0] if isinstance(type_, tuple) else type_, ())}
        if not values or any(len(pair) != 2 or not values.issuperset(pair) for pair in pairs):
            raise TypeError(f'FLOWS[{key!r}]: write ("Table", "field"): [("from", "to"), ...] with values of the enum of that field')
    known = {*SCALARS, *enums, *(f"ref {t}" for t in names["TABLES"])}

    def routines(kind: str) -> dict[str, Any]:
        out = {}
        for fn in names.get(kind, []):
            # A postponed annotation arrives with its quotes on.
            params = {k: str(v).strip("'\"") for k, v in fn.__annotations__.items() if k != "return"}
            for name in fn.__code__.co_varnames[1 : fn.__code__.co_argcount]:
                # An unknown type would leave the explorer calling with junk values.
                if name not in params or (kind == "OPERATIONS" and params[name] not in known):
                    raise TypeError(f"{fn.__name__}: annotate {name} with one of {sorted(known)}")
            out[fn.__name__] = (params, _bind(fn, params))
        return out

    return App(
        tables={
            table: {f: spec if isinstance(spec, tuple) else (spec, ...) for f, spec in fields.items()}
            for table, fields in names["TABLES"].items()
        },
        effects={n: (dict(params), tuple(outcomes)) for n, (params, outcomes) in names["EFFECTS"].items()},
        operations=routines("OPERATIONS"),
        functions=routines("FUNCTIONS"),
        invariants=dict(rules.get("INVARIANTS", {})),
        schema=Loose({}, enums),
        flows=flows,
        world=Db,
    )


def _bind(fn: Callable[..., Any], params: dict[str, str]) -> Callable[..., Any]:
    """Turn ids into rows on the way in, and rows into ids on the way out."""

    def call(db: Db, **args: Any) -> Any:
        given = {k: db.get(params[k][4:], v) if params[k].startswith("ref ") else v for k, v in args.items()}
        return result(fn(db, **given))

    return call


def load(root: str | Path, instead: str | None = None, strict: bool = False) -> App:
    """Load `app.py` (or other source `instead` of it) and, if present, `invariants.py`, without leaving a cache.

    They may import a `library.py` that lies beside them."""
    spaces = []
    sys.modules.pop("library", None)
    sys.path.insert(0, str(root))
    try:
        for name in ("app.py", "invariants.py"):
            path, module = Path(root) / name, types.ModuleType(name[:-3])
            if path.exists():
                sys.modules[module.__name__] = module
                module.__dict__["undecided"] = undecided  # needs no import
                source = instead if instead is not None and name == "app.py" else path.read_text()
                exec(compile(source, str(path), "exec", dont_inherit=True), module.__dict__)  # noqa: S102
            spaces.append(module.__dict__)
    finally:
        sys.path.remove(str(root))
    return app_from(*spaces, strict)


def undecided(question: str) -> Any:
    """Stands where a value is missing that nobody has decided. A call that needs it stops here."""
    raise Undecided(question, {})


def problems(root: Path) -> list[str]:
    """What a competent Python setup would report before running anything."""
    found = []
    for path in sorted(root.glob("*.py")):
        try:
            ast.parse(path.read_text(), str(path))
        except SyntaxError as exc:
            found.append(f"{path.name}:{exc.lineno}: {exc.msg}")
    return found


def check(root: str | Path) -> tuple[bool, str]:
    root = Path(root)
    if found := problems(root):
        return False, "\n".join(found)
    try:
        app = load(root, strict=True)
    except Exception as exc:  # noqa: BLE001 - shown to the author
        return False, f"cannot load the program: {type(exc).__name__}: {exc}"
    return check_app(app, root)


__all__ = ["Fail", "check", "load", "undecided"]
