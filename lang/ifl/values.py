"""Types, runtime values, and their JSON form.

Types are written as text and parsed to tuples: `int`, `text`, `bool`, `Name`
(a record or enum), `ref Table`, `[T]`, `{K: V}` and `T?`.

Every runtime value is immutable and hashable, so states can be compared:
lists are tuples, maps are `Map`, records and enum variants with fields are
tuples with named fields, other enum values are strings, `none` is None, and a reference is
the row's id.
"""

from __future__ import annotations

import itertools
import json
import re
from contextlib import suppress
from functools import lru_cache
from typing import Any, Callable, Iterator

SCALARS = ("int", "text", "bool")
Type = tuple
_TOKEN = re.compile(r"\s*(\w+|[\[\]{}:?])")


@lru_cache(maxsize=None)
def parse_type(text: str) -> Type:
    tokens = _TOKEN.findall(text)
    if "".join(tokens) != "".join(text.split()):
        raise ValueError(f"not a type: {text!r}")
    at = 0

    def take(want: str | None = None) -> str:
        nonlocal at
        if at == len(tokens) or (want and tokens[at] != want):
            raise ValueError(f"not a type: {text!r}")
        at += 1
        return tokens[at - 1]

    def one() -> Type:
        nonlocal at
        head = take()
        if head == "[":
            node: Type = ("list", one())
            take("]")
        elif head == "{":
            key = one()
            take(":")
            node = ("map", key, one())
            take("}")
        elif head == "ref":
            node = ("ref", take())
        elif head in SCALARS:
            node = (head,)
        elif head[0].isalpha():
            node = ("named", head)
        else:
            raise ValueError(f"not a type: {text!r}")
        if at < len(tokens) and tokens[at] == "?":
            at += 1
            node = ("opt", node)
        return node

    node = one()
    if at != len(tokens):
        raise ValueError(f"not a type: {text!r}")
    return node


def show_type(node: Type) -> str:
    kind = node[0]
    if kind == "list":
        return f"[{show_type(node[1])}]"
    if kind == "map":
        return f"{{{show_type(node[1])}: {show_type(node[2])}}}"
    if kind == "opt":
        return f"{show_type(node[1])}?"
    if kind in ("ref", "call"):
        return f"{'ref' if kind == 'ref' else 'applied'} {node[1]}"
    return {"named": node[-1], "any": "anything"}.get(kind, kind)


def fits(got: Type, want: Type) -> bool:
    """Can a value of type `got` be used where `want` is needed?"""
    if got == want or got == ("any",) or want == ("any",):
        return True
    if want[0] == "opt":
        return got == ("none",) or fits(got[1] if got[0] == "opt" else got, want[1])
    return got[0] == want[0] in ("list", "map") and all(map(fits, got[1:], want[1:]))


def join(a: Type, b: Type) -> Type | None:
    """The type covering both. An unknown part, as in `[]`, takes the other's type."""
    if a == b or b == ("any",):
        return a
    if a == ("any",):
        return b
    if ("none",) in (a, b) or "opt" in (a[0], b[0]):
        inner = [t[1] if t[0] == "opt" else t for t in (a, b) if t != ("none",)]
        joined = inner[0] if len(inner) == 1 else join(*inner)
        return joined and ("opt", joined)
    if a[0] == b[0] in ("list", "map"):
        parts = [join(x, y) for x, y in zip(a[1:], b[1:])]
        return None if None in parts else (a[0], *parts)
    return None


class Map(dict):
    """An immutable, hashable dict that remembers insertion order."""

    def __hash__(self) -> int:  # type: ignore[override]
        return hash(frozenset(self.items()))


def shape(name: str, fields: Any, variant: bool = False) -> type:
    """The class for a record, or for an enum variant that has fields."""
    names = list(fields)
    getters = {f: property(lambda self, i=i: self[i]) for i, f in enumerate(names)}

    def new(cls: type, /, *values: Any, **named: Any) -> Any:
        return tuple.__new__(cls, values or [named[f] for f in names])

    def same(self: Any, other: Any) -> bool:
        return isinstance(other, tuple) and type(other).__name__ == name and tuple.__eq__(self, other)

    # circle(3) is not square(3); the static types keep everything else apart
    compared = {
        "__eq__": same,
        "__ne__": lambda self, other: not same(self, other),
        "__hash__": lambda self: hash((name, *self)),
    }
    return type(
        name,
        (tuple,),
        {"__slots__": (), "__new__": new, **(compared if variant else {}), **getters, " names": names, " variant": variant},
    )


def variant(value: Any) -> str:
    return value if isinstance(value, str) else type(value).__name__


def encode(value: Any) -> Any:
    """Runtime value to JSON. A variant with fields becomes {"name": {...}}."""
    if isinstance(value, dict):
        keys = ((k if isinstance(k, str) else json.dumps(encode(k)), v) for k, v in value.items())
        return {k: encode(v) for k, v in keys}
    if hasattr(value, " names"):
        fields = {k: encode(v) for k, v in zip(getattr(value, " names"), value)}
        return {type(value).__name__: fields} if getattr(value, " variant") else fields
    if isinstance(value, (tuple, list)):
        return [encode(v) for v in value]
    return value


class Schema:
    """The named types of a program: enough to read and to generate values."""

    def __init__(self, records: dict[str, dict[str, str]], enums: dict[str, dict[str, dict[str, str]]]) -> None:
        self.records, self.enums = records, enums
        self.shapes = {n: shape(n, f) for n, f in records.items()}
        for enum, variants in enums.items():
            self.shapes.update({f"{enum}.{v}": shape(v, f, True) for v, f in variants.items() if f})

    def decode(self, type_: Type | str, data: Any) -> Any:
        """JSON to runtime value; raises ValueError if it does not fit the type."""
        node = parse_type(type_) if isinstance(type_, str) else type_
        kind = node[0]
        if kind == "opt":
            return None if data is None else self.decode(node[1], data)
        if kind == "list" and isinstance(data, (list, tuple)):
            return tuple(self.decode(node[1], v) for v in data)
        if kind == "map" and isinstance(data, dict):
            return Map((self._key(node[1], k), self.decode(node[2], v)) for k, v in data.items())
        if kind == "named" and node[1] in self.records and isinstance(data, dict):
            return self._fields(node[1], self.records[node[1]], data)
        if kind == "named" and node[1] in self.enums:
            variants = self.enums[node[1]]
            if isinstance(data, str) and variants.get(data) == {}:
                return data
            if isinstance(data, dict) and len(data) == 1 and variants.get(next(iter(data))):
                name = next(iter(data))
                return self._fields(f"{node[1]}.{name}", variants[name], data[name])
        if kind == "int" and isinstance(data, int) and not isinstance(data, bool):
            return data
        if (kind in ("text", "ref") and isinstance(data, str)) or (kind == "bool" and isinstance(data, bool)):
            return data
        raise ValueError(f"{data!r} is not {show_type(node)}")

    def _key(self, type_: Type, data: Any) -> Any:
        """A map key. JSON has only texts there, so `encode` writes any other value as JSON in a text."""
        plain = type_[0] in ("text", "ref", "opt") or (type_[0] == "named" and str(data).isidentifier())
        if isinstance(data, str) and not plain:
            with suppress(ValueError):  # then it does not fit, and `decode` says so
                data = json.loads(data)
        return self.decode(type_, data)

    def decode_all(self, params: dict[str, str], data: dict[str, Any]) -> dict[str, Any]:
        return {k: self.decode(params[k], v) for k, v in data.items()}

    def _fields(self, name: str, fields: dict[str, str], data: dict[str, Any]) -> Any:
        if not isinstance(data, dict) or set(data) != set(fields):
            raise ValueError(f"{name} needs exactly the fields {', '.join(fields)}")
        return self.shapes[name](*(self.decode(t, data[f]) for f, t in fields.items()))

    def samples(self, type_: Type, given: dict[str, list], rows: Callable[[str], list], depth: int = 2) -> list[Any]:
        """A few values of a type, for bounded checking. `given` overrides by type."""
        if (named := show_type(type_)) in given:
            return [self.decode(type_, v) for v in given[named]]

        def inner(t: Type) -> list[Any]:
            return self.samples(t, given, rows, depth - 1) if depth else []

        kind = type_[0]
        if kind == "ref":
            return rows(type_[1])
        if kind == "opt":
            return [None, *inner(type_[1])]
        if kind == "list":
            values = inner(type_[1])
            return [(), *((v,) for v in values), *itertools.islice(itertools.product(values[:3], repeat=2), 9)]
        if kind == "map":
            pairs = list(zip(inner(type_[1]), itertools.cycle(inner(type_[2]) or [None])))
            return [Map(), Map(pairs[:1]), Map(pairs[:2])]
        if kind == "named" and type_[1] in self.records:
            return list(self._products(type_[1], self.records[type_[1]], inner))
        if kind == "named":
            out: list[Any] = []
            for name, fields in self.enums[type_[1]].items():
                out += self._products(f"{type_[1]}.{name}", fields, inner) if fields else [name]
            return out
        return {"int": [0, 1, 2, -1, 7], "text": ["", "a", "b"], "bool": [False, True]}[kind]

    def _products(self, name: str, fields: dict[str, str], inner: Callable) -> Iterator[Any]:
        columns = [inner(parse_type(t)) for t in fields.values()]
        for values in itertools.islice(itertools.product(*columns), 60):
            yield self.shapes[name](*values)


# -- built-in functions -------------------------------------------------------


def or_else(value: Any, fallback: Callable[[], Any]) -> Any:
    return fallback() if value is None else value


def at(values: Any, index: Any) -> Any:
    """`values[index]`, or None if there is nothing there. Negative is nothing."""
    if isinstance(values, dict):
        return values.get(index)
    return values[index] if 0 <= index < len(values) else None


def _parse_int(text: str) -> int | None:
    return int(text) if re.fullmatch(r"\s*[+-]?[0-9]+\s*", text) else None


def _put(old: Any, key: Any, value: Any) -> Any:
    """A map or list with one entry replaced. A list does not grow."""
    if isinstance(old, dict):
        return Map({**old, key: value})
    if not 0 <= key < len(old):
        raise IndexError(f"there is no element {key} in a list of {len(old)}")
    return (*old[:key], value, *old[key + 1 :])


def _put_type(types: list[Type]) -> Type:
    kind = types[0][0]
    if kind == "map":
        return ("map", join(types[0][1], types[1]), join(types[0][2], types[2]))
    return ("list", join(types[0][1], types[2]) if types[1] == ("int",) else None) if kind == "list" else ("any", None)


_A = ("any",)
_INT, _TEXT, _BOOL, _TEXTS = ("int",), ("text",), ("bool",), ("list", ("text",))

#: name -> (parameter types, result type or function of argument types, implementation)
BUILTINS: dict[str, tuple[tuple[Type, ...], Any, Callable[..., Any]]] = {
    "len": ((_A,), _INT, len),
    "abs": ((_INT,), _INT, abs),
    "min": ((_INT, _INT), _INT, min),
    "max": ((_INT, _INT), _INT, max),
    "range": ((_INT, _INT), ("list", _INT), lambda a, b: tuple(range(a, b))),
    "str": ((_A,), _TEXT, lambda v: str(v).lower() if isinstance(v, bool) else str(v)),
    "parse_int": ((_TEXT,), ("opt", _INT), _parse_int),
    "split": ((_TEXT, _TEXT), _TEXTS, lambda t, s: tuple(t.split(s)) if s else tuple(t)),
    "words": ((_TEXT,), _TEXTS, lambda t: tuple(t.split())),
    "join": ((_TEXTS, _TEXT), _TEXT, lambda xs, s: s.join(xs)),
    "trim": ((_TEXT,), _TEXT, str.strip),
    "lower": ((_TEXT,), _TEXT, str.lower),
    "upper": ((_TEXT,), _TEXT, str.upper),
    "replace": ((_TEXT, _TEXT, _TEXT), _TEXT, str.replace),
    "contains": ((_TEXT, _TEXT), _BOOL, lambda t, s: s in t),
    "starts_with": ((_TEXT, _TEXT), _BOOL, str.startswith),
    "slice": ((_A, _INT, _INT), lambda ts: ts[0], lambda xs, a, b: xs[max(a, 0) : max(b, 0)]),
    "reverse": ((("list", _A),), lambda ts: ts[0], lambda xs: xs[::-1]),
    "distinct": ((("list", _A),), lambda ts: ts[0], lambda xs: tuple(dict.fromkeys(xs))),
    "keys": ((("map", _A, _A),), lambda ts: ("list", ts[0][1]), lambda m: tuple(m)),
    "values": ((("map", _A, _A),), lambda ts: ("list", ts[0][2]), lambda m: tuple(m.values())),
    "put": ((_A, _A, _A), _put_type, _put),
}
