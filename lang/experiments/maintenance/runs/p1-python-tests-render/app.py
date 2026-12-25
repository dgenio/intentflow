"""Template rendering with {{ name | filter ... }} tags."""

import re

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}

OPERATIONS = []
FUNCTIONS = []

_CUT = re.compile(r"cut (\d+)")


def _apply(value, filt):
    if filt == "upper":
        return value.upper()
    if filt == "trim":
        return value.strip()
    m = _CUT.fullmatch(filt)
    if m:
        return value[: int(m.group(1))]
    raise Fail("unknown_filter")


def render(db, template: "text", values: "{text: text}") -> "text":
    out = []
    pos = 0
    while True:
        start = template.find("{{", pos)
        if start < 0:
            out.append(template[pos:])
            break
        out.append(template[pos:start])
        end = template.find("}}", start + 2)
        if end < 0:
            raise Fail("open_tag")
        parts = template[start + 2 : end].split("|")
        name = parts[0].strip()
        if name not in values:
            raise Fail("unknown_name")
        value = values[name]
        for part in parts[1:]:
            value = _apply(value, part.strip())
        out.append(value)
        pos = end + 2
    return "".join(out)


FUNCTIONS.append(render)
