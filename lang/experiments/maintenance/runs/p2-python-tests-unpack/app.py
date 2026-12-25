"""Expansion of repeat groups such as 3[ab] and 2[a3[b]]c."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def unpack(db, source: "text"):
    n = len(source)

    def block(i, depth):
        # Parse characters from index i until the end of input (depth 0)
        # or a closing bracket (depth > 0). Returns (text, next_index).
        out = []
        while i < n:
            c = source[i]
            if c.isdigit():
                j = i
                while j < n and source[j].isdigit():
                    j += 1
                if j >= n or source[j] != "[":
                    raise Fail("bad_input")
                count = int(source[i:j])
                inner, k = block(j + 1, depth + 1)
                # block() stopped at the matching ']' at index k
                out.append(inner * count)
                i = k + 1
            elif c == "[":
                raise Fail("bad_input")
            elif c == "]":
                if depth == 0:
                    raise Fail("bad_input")
                return "".join(out), i
            else:
                out.append(c)
                i += 1
        if depth > 0:
            raise Fail("bad_input")
        return "".join(out), i

    text, _ = block(0, 0)
    return text


OPERATIONS = []
FUNCTIONS = [unpack]
