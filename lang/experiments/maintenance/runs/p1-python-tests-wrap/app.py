"""An empty program."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}

def wrap(db, source: "text", width: "int"):
    lines = []
    current = ""
    for word in source.split():
        # A word longer than width starts on its own line and is cut into pieces.
        if len(word) > width:
            if current:
                lines.append(current)
                current = ""
            while len(word) > width:
                lines.append(word[:width])
                word = word[width:]
        # What remains (or an ordinary word) is placed like any other word.
        if not word:
            continue
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= width:
            current = current + " " + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


OPERATIONS = []
FUNCTIONS = [wrap]
