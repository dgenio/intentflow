"""Numbers an indented list."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def outline(db, lines: "[text]"):
    numbers = []   # counter per open level
    result = []
    prev_level = -1
    for line in lines:
        spaces = len(line) - len(line.lstrip(" "))
        if spaces % 2 != 0:
            raise Fail("bad_indent")
        level = spaces // 2
        if level > prev_level + 1:   # also covers an indented first line
            raise Fail("bad_indent")
        if level > prev_level:
            numbers.append(0)
        else:
            del numbers[level + 1:]
        numbers[level] += 1
        label = ".".join(str(n) for n in numbers)
        result.append(label + " " + line.lstrip(" "))
        prev_level = level
    return result


OPERATIONS = []
FUNCTIONS = [outline]
