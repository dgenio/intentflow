"""The interpreter written in the language itself against the real implementation.

Every case runs the same function on the same arguments three times: compiled,
with `ifl.interp`, and with `evaluate` from examples/selfhost."""

import random
from pathlib import Path

import pytest

from ifl.host import ProgramError, compile_program
from ifl.interp import interpreted
from ifl.project import Project
from ifl.syntax import SyntaxProblem, parse_program, tokenize
from ifl.values import parse_type
from ifl.world import Fail, Script, Violation, run_call

EXAMPLES = Path(__file__).parents[1] / "examples"
SOURCE = (EXAMPLES / "selfhost" / "program.ifl").read_text()
WORDS = (EXAMPLES / "words" / "program.ifl").read_text()
SELF = compile_program(parse_program(SOURCE))[0]
FUEL = 5_000_000


def quoted(text):
    for raw, escaped in (("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n"), ("\t", "\\t")):
        text = text.replace(raw, escaped)
    return f'"{text}"'


def literal(app, type_, data):
    """JSON data of a type as an expression of the language."""
    node = parse_type(type_) if isinstance(type_, str) else type_
    if data is None:
        return "none"
    if node[0] == "opt":
        return literal(app, node[1], data)
    if node[0] == "list":
        return f"[{', '.join(literal(app, node[1], v) for v in data)}]"
    if node[0] == "map":
        return "{" + ", ".join(f"{literal(app, node[1], k)}: {literal(app, node[2], v)}" for k, v in data.items()) + "}"
    if node == ("text",):
        return quoted(data)
    if node[0] == "named" and node[1] in app.schema.records:
        fields = app.schema.records[node[1]]
        return f"{node[1]} {{ {', '.join(f'{f}: {literal(app, t, data[f])}' for f, t in fields.items())} }}"
    if node[0] == "named" and isinstance(data, dict):
        ((name, fields),) = data.items()
        types = app.schema.enums[node[1]][name]
        return f"{name}({', '.join(literal(app, t, fields[f]) for f, t in types.items())})"
    return str(data).lower() if isinstance(data, bool) else str(data)


def theirs(value):
    """A value of the real implementation, in a form that both sides can be brought to."""
    if isinstance(value, dict):
        return ("map", [(theirs(k), theirs(v)) for k, v in value.items()])
    if getattr(value, " variant", False):
        return ("variant", type(value).__name__, [theirs(v) for v in value])
    if hasattr(value, " names"):
        return ("record", {n: theirs(v) for n, v in zip(getattr(value, " names"), value)})
    if isinstance(value, tuple):
        return [theirs(v) for v in value]
    return ("bool", value) if isinstance(value, bool) else value


def ours(value):
    """A `Value` of examples/selfhost, in the same form."""
    if value == "nothing":
        return None
    kind, content = type(value).__name__, value[0]
    if kind == "items":
        return [ours(v) for v in content]
    if kind == "entries":
        return ("map", [(ours(k), ours(v)) for k, v in content.items()])
    if kind == "object":
        return ("record", {name: ours(v) for name, v in content.items()})
    if kind == "tagged":
        return ("variant", content.name, [ours(v) for v in content.parts]) if content.parts else content.name
    if kind == "stopped":
        return (type(content).__name__, content[0])
    return ("bool", content) if kind == "truth" else content


def real(app, name, args):
    values = {k: app.schema.decode(app.functions[name][0][k], v) for k, v in args.items()}
    try:
        return theirs(run_call(app, app.empty_state(), name, values, Script([]), FUEL))
    except Fail as exc:
        return ("failed", exc.code)
    except Violation:
        return ("broken", "ensures")
    except ZeroDivisionError:
        return ("broken", "division_by_zero")
    except IndexError:
        return ("broken", "no_such_element")


def evaluate(source, expression):
    args = {"source": source, "expression": expression}
    return ours(run_call(SELF, SELF.empty_state(), "evaluate", args, Script([]), FUEL))


def rejection(source, expression="0"):
    with pytest.raises(Fail) as info:
        evaluate(source, expression)
    return info.value.code


def agree(source, name, /, **args):
    """Run a function on all three and return the result they agree on."""
    program = parse_program(source)
    app = compile_program(program)[0]
    expression = f"{name}({', '.join(literal(app, app.functions[name][0][k], v) for k, v in args.items())})"
    got = evaluate(source, expression)
    assert got == real(app, name, args) == real(interpreted(program), name, args), expression
    return got


# -- whole programs -----------------------------------------------------------

NUMBERS = """
fn fact(n: int) -> int {
  if n < 2 { return 1 }
  return n * fact(n - 1)
}
fn fib(n: int) -> int { return if n < 2 then n else fib(n - 1) + fib(n - 2) }
fn is_even(n: int) -> bool { return n == 0 or is_odd(n - 1) }
fn is_odd(n: int) -> bool { return n != 0 and is_even(n - 1) }
fn collatz(n: int) -> [int] {
  var x = n
  var seen = [n]
  while x > 1 {
    x = if x % 2 == 0 then x / 2 else 3 * x + 1
    seen += [x]
  }
  return seen
}
fn primes(limit: int) -> [int] {
  var found: [int] = []
  for n in range(2, limit) {
    for p in found {
      if p * p > n { break }
      if n % p == 0 { found += [0]; break }
    }
    if found[len(found) - 1] == 0 {
      found = slice(found, 0, len(found) - 1)
      continue
    }
    found += [n]
  }
  return found
}
fn divide(a: int, b: int) -> int { return a / b * 1000 + a % b }
fn root(n: int) -> int
  ensures result * result <= n
{
  require n >= 0 else negative
  return find(r in range(0, n + 1) where r * r >= n) ?? 0
}
"""

SORTING = """
record Item { name: text, size: int, big: bool }
enum Tree { leaf, node(left: Tree, v: int, right: Tree) }
fn quick(xs: [int]) -> [int] {
  let pivot = xs[0] ?? 0
  if len(xs) < 2 { return xs }
  let rest = slice(xs, 1, len(xs))
  return quick([x for x in rest where x < pivot]) + [pivot] + quick([x for x in rest where x >= pivot])
}
fn bubble(xs: [int]) -> [int] {
  var ys = xs
  var changed = true
  while changed {
    changed = false
    for i in range(0, len(ys) - 1) {
      let a = ys[i] else internal
      let b = ys[i + 1] else internal
      if a > b {
        ys[i] = b
        ys[i + 1] = a
        changed = true
      }
    }
  }
  return ys
}
fn added(t: Tree, x: int) -> Tree {
  match t {
    leaf { return node(leaf, x, leaf) }
    node(l, v, r) {
      if x < v { return node(added(l, x), v, r) }
      return node(l, v, added(r, x))
    }
  }
}
fn tree(xs: [int]) -> Tree {
  var t: Tree = leaf
  for x in xs { t = added(t, x) }
  return t
}
fn flat(t: Tree) -> [int] {
  match t {
    leaf { return [] }
    node(l, v, r) { return flat(l) + [v] + flat(r) }
  }
}
fn tree_sort(xs: [int]) -> [int] { return flat(tree(xs)) }
fn ranked(items: [Item]) -> [Item] { return [i for i in items where i.name != "" by i.big desc, i.size, i.name desc] }
fn sizes(items: [Item]) -> {bool: [int]} { return {b: [i.size for i in items where i.big == b] for b in distinct([i.big for i in items])} }
"""

PARSER = """
# A calculator: numbers, + - * / and parentheses.
enum Tree { number(n: int), op(sign: text, left: Tree, right: Tree) }
record Read { tree: Tree, at: int }
fn atom(source: text, start: int) -> Read {
  let c = source[start] else unexpected_end
  if c == "(" {
    let inner = sums(source, start + 1)
    require source[inner.at] == ")" else no_bracket
    return Read { tree: inner.tree, at: inner.at + 1 }
  }
  var i = start
  while contains("0123456789", source[i] ?? "x") { i += 1 }
  let n = parse_int(slice(source, start, i)) else not_a_number
  return Read { tree: number(n), at: i }
}
fn products(source: text, start: int) -> Read {
  var left = atom(source, start)
  while source[left.at] in ["*", "/"] {
    let right = atom(source, left.at + 1)
    left = Read { tree: op(source[left.at] ?? "", left.tree, right.tree), at: right.at }
  }
  return left
}
fn sums(source: text, start: int) -> Read {
  var left = products(source, start)
  while source[left.at] == "+" or source[left.at] == "-" {
    let right = products(source, left.at + 1)
    left = Read { tree: op(source[left.at] ?? "", left.tree, right.tree), at: right.at }
  }
  return left
}
fn value(t: Tree) -> int {
  match t {
    number(n) { return n }
    op(sign, a, b) {
      let x = value(a)
      let y = value(b)
      return if sign == "+" then x + y else if sign == "-" then x - y else if sign == "*" then x * y else x / y
    }
  }
}
fn read(source: text) -> Tree {
  let found = sums(replace(source, " ", ""), 0)
  require found.at == len(replace(source, " ", "")) else trailing_text
  return found.tree
}
fn calculate(source: text) -> int { return value(read(source)) }
"""

MAPS = """
enum Color { red, green, blue, mixed(a: Color, b: Color) }
record Stock { counts: {text: int}, tags: [Color] }
fn index(rows: [[text]]) -> {text: [int]} {
  var out: {text: [int]} = {}
  for i in range(0, len(rows)) {
    let row: [text] = rows[i] ?? []
    for w in row where w not in ["", "-"] { out[w] = (out[w] ?? []) + [i] }
  }
  return out
}
fn moved(s: Stock, sku: text, n: int) -> Stock {
  let old = s.counts[sku] else unknown_sku
  require old + n >= 0 else too_few
  return Stock { counts: put(s.counts, sku, old + n), tags: s.tags }
}
fn mix(s: Stock) -> Stock {
  var out: [Color] = []
  for i in range(0, len(s.tags) / 2) { out += [mixed(s.tags[2 * i] ?? red, s.tags[2 * i + 1] ?? red)] }
  return Stock { counts: {k: (s.counts[k] ?? 0) * 2 for k in reverse(keys(s.counts))}, tags: out }
}
"""


def test_the_project_passes_its_own_check():
    assert Project(EXAMPLES / "selfhost").check()[0]


def test_example_words():
    rng = random.Random(1)
    for _ in range(12):
        line = " ".join(rng.choice(["a", "b.", "B", "c,", "dd", ".", "É"]) for _ in range(rng.randrange(12)))
        agree(WORDS, "top", line=line, n=rng.randrange(-1, 5))
        agree(WORDS, "tally", line=line)
        agree(WORDS, "gcd", a=rng.randrange(-50, 500), b=rng.randrange(-50, 500))
    nested = {"add": {"a": {"num": {"v": 2}}, "b": {"mul": {"a": {"num": {"v": 3}}, "b": {"num": {"v": -4}}}}}}
    assert agree(WORDS, "eval", e=nested) == -10


def test_numbers():
    assert agree(NUMBERS, "fact", n=20) == 2432902008176640000
    assert agree(NUMBERS, "fib", n=10) == 55
    assert agree(NUMBERS, "primes", limit=30) == [2, 3, 5, 7, 11, 13, 17, 19, 23, 29]
    assert agree(NUMBERS, "is_even", n=15) == ("bool", False)
    agree(NUMBERS, "collatz", n=27 % 10)
    for a, b in [(7, 2), (-7, 2), (7, -2), (-7, -2)]:
        agree(NUMBERS, "divide", a=a, b=b)


def test_a_program_that_stops_says_why():
    assert agree(NUMBERS, "divide", a=1, b=0) == ("broken", "division_by_zero")
    assert agree(NUMBERS, "root", n=-1) == ("failed", "negative")
    assert agree(NUMBERS, "root", n=9) == 3
    assert agree(NUMBERS, "root", n=10) == ("broken", "ensures")
    outside = "fn f(xs: [int], i: int) -> [int] {\n var ys = xs\n ys[i] = 9\n return ys\n}"
    assert agree(outside, "f", xs=[1, 2], i=1) == [1, 9]
    assert agree(outside, "f", xs=[1, 2], i=2) == ("broken", "no_such_element")


def test_sorting():
    rng = random.Random(2)
    for size in (0, 1, 2, 5, 9, 12):
        xs = [rng.randrange(-9, 10) for _ in range(size)]
        for name in ("quick", "bubble", "tree_sort"):
            assert agree(SORTING, name, xs=xs) == sorted(xs)
        items = [{"name": rng.choice(["", "a", "b", "c"]), "size": rng.randrange(3), "big": rng.random() < 0.5} for _ in xs]
        agree(SORTING, "ranked", items=items)
        agree(SORTING, "sizes", items=items)
        agree(SORTING, "tree", xs=xs)


def test_a_string_parser():
    assert agree(PARSER, "calculate", source="2 * (3 + 4) - 10 / 3") == 11
    assert agree(PARSER, "calculate", source="1 / (2 - 2)") == ("broken", "division_by_zero")
    rng = random.Random(3)
    texts = ["".join(rng.choice("12+-*/() 7") for _ in range(rng.randrange(8))) for _ in range(40)]
    codes = {got[1] if got[0] == "failed" else "read" for got in (agree(PARSER, "read", source=text) for text in texts)}
    assert codes == {"read", "unexpected_end", "no_bracket", "not_a_number", "trailing_text"}


def test_maps_records_and_variants():
    agree(MAPS, "index", rows=[["a", "b"], [], ["b", "", "-"], ["c", "b"]])
    stock = {"counts": {"x": 1, "y": 5}, "tags": ["red", "blue", {"mixed": {"a": "red", "b": "green"}}, "red"]}
    agree(MAPS, "moved", s=stock, sku="y", n=-5)
    assert agree(MAPS, "moved", s=stock, sku="y", n=-6) == ("failed", "too_few")
    assert agree(MAPS, "moved", s=stock, sku="z", n=1) == ("failed", "unknown_sku")
    agree(MAPS, "mix", s=stock)


# -- single expressions -------------------------------------------------------

EXPRESSIONS = [
    ("2 + 3 * 4 - 1", "int"), ("-7 / 2 + -7 % 3", "int"), ("10 - 3 - 2", "int"), ("--3", "int"), ("2 * -3", "int"),
    ("[1, 2, 3][-1] ?? 99", "int"), ("[1][5] ?? 1 + 1", "int"), ("none", "int?"), ("[none, 1, 2][1]", "int?"),
    ("[x * x for x in range(0, 5) where x % 2 == 0]", "[int]"), ("[x for x in [3, 1, 2] by x desc]", "[int]"),
    ("[x for x in [3, 11, 21, 2] by x % 10 desc, -x]", "[int]"), ("[w for w in words(\" b  A c\") by lower(w)]", "[text]"),
    ('{"a": 1, "b": 2, "c": 3}', "{text: int}"), ("{x % 2: x for x in [1, 2, 3]}", "{int: int}"), ("{}", "{text: int}"),
    ("min(x for x in [3, 1, 2])", "int?"), ("max(w for w in words(\"b c a\"))", "text?"), ("max(4, min(9, 5))", "int"),
    ("sum(x for x in [1, 2, 3] where x > 1)", "int"), ("count(x in [1, 2, 3] where x != 2)", "int"),
    ("find(x in [1, 2, 3] where x > 5)", "int?"),
    ("all x in [1, 2]: x > 0 and x < 3", "bool"), ("all (x in [1, 2] where x > 1: x > 2)", "bool"),
    ("true or false and false", "bool"), ("false implies 1 / 0 == 1", "bool"), ("not 1 == 2 and not false", "bool"),
    ("2 not in [1, 3] and \"a\" in {\"a\": 1}", "bool"), ('if 1 > 2 then "a" else if "a" <= "b" then "b" else "c"', "text"),
    ('join(split("a,b,,c", ","), "-") + str(3) + str(true) + str(-4)', "text"), ('split("abc", "")', "[text]"),
    ('[parse_int(" 42 "), parse_int("4x"), parse_int("-3"), parse_int("")]', "[int?]"), ('"say \\"hi\\"\\n\\t\\\\ \\q é"', "text"),
    ("distinct([3, 1, 3])", "[int]"), ("reverse(slice([1, 2, 3, 4], -2, 3))", "[int]"), ('slice("hello", 1, 3) + ("hello"[4] ?? "")', "text"),
    ('trim("  a b ") + upper("aé") + lower("É")', "text"), ('replace("aXbX", "X", "--")', "text"), ("range(3, 1)", "[int]"),
    ('contains("abc", "bc") and starts_with("abc", "ab") and not contains("abc", "x")', "bool"), ("values(put({1: 2}, 3, 4))", "[int]"),
    ("abs(-3) + len([1, 2]) + len(\"abc\") + len({1: 1})", "int"), ("[[1], []] + [[2]]", "[[int]]"), ("[1, 2] == [1] + [2]", "bool"),
    ('{"a": 1, "b": 2} == {"b": 2, "a": 1}', "bool"), ("(if true then none else 3) ?? 4", "int"), ("1 / 0", "int"),
]  # fmt: skip


@pytest.mark.parametrize(("expression", "type_"), EXPRESSIONS)
def test_expressions(expression, type_):
    result = agree(f"fn f() -> {type_} {{\n return {expression}\n}}", "f")
    assert evaluate("", expression) == result


def test_scopes_and_layout():
    source = """
    enum A { on, off }; enum B { on, half(n: int) }
    fn f(xs: [int], a: A) -> [text]   # the variant `on` exists twice
      ensures len(result) > 0
    {
      var out: [text] = [if a == on then "on" else "off"]
      let b: B = if a == off then half(3) else on
      if xs == [] { let off = "a variable"; out += [off] } else if len(xs) > 2 { return ["many"] }
      else {
        let off = 1
        out += [str(off)]
      }
      out += [if a in [off] then "not on" else "", str(a)]
      match b { on -> { out += ["B"] }, half(n) { let m = n
        out += [str(m)] } }
      for x in xs
        where x > 0 {
        match find(y in xs where y == x + 1) {
          some(y) { let both = x +
              y   # a comment
            out += [str(both)] }
          none { continue }
        }
      }
      return out
    }"""
    for a in ("on", "off"):
        for xs in ([], [1, 2], [2, 1], [1, 2, 3]):
            agree(source, "f", xs=xs, a=a)


def test_a_failure_stops_at_the_same_place():
    source = """
    record R { a: int, b: int }
    fn no(n: int) -> int {
      if n == 1 { fail one }
      if n == 2 { fail two }
      return n
    }
    fn f(n: int) -> [int] {
      if n == 0 { return [no(2), no(1)] }
      if n == 1 { return [x for x in [3, 2, 1] where no(x) > 0] }
      if n == 2 { return [no(x) for x in [3, 1, 2] by no(x + 2)] }
      if n == 3 { return [min(no(1), no(2)), no(0) ] + [no(2)] }
      if n == 4 { return if no(1) > 0 then [] else [] }
      if n == 5 { return [no({1: no(2)}[no(1)] ?? 3)] }
      return [n]
    }"""
    for n in range(7):
        agree(source, "f", n=n)


# -- what it refuses ----------------------------------------------------------

BODY = "fn f(n: int) -> int {{\n {}\n return n\n}}".format
REJECTED = [
    ("bad_token", BODY("let a = n ! 1")), ("bad_token", BODY('let a = "x')), ("bad_token", BODY("let a = 'x'")),
    ("bad_syntax", BODY("let a = (n + 1")), ("bad_syntax", BODY("n + 1")), ("bad_syntax", BODY("let a = 1 let b = 2")),
    ("bad_syntax", BODY("let a = 1 < 2 < 3")), ("bad_syntax", "fn f() -> int {\n return 1"), ("bad_syntax", BODY("let if = 1")),
    ("outside_subset", "table T { a: int }"), ("outside_subset", "operation o() { }"), ("outside_subset", "invariant i: true"),
    ("outside_subset", "fn f(t: ref T) -> int {\n return 1\n}"), ("outside_subset", BODY("n.a = 1")),
    ("outside_subset", BODY("let t = insert T { a: 1 }")), ("outside_subset", BODY("return call f(n: 1)")),
    ("outside_subset", "effect e() -> ok"), ("outside_subset", "law l(n: int): n == n"), ("outside_subset", BODY("let a: int = ?later")),
    ("outside_subset", BODY("?later")), ("outside_subset", BODY("perform e() { }")),
    ("name_taken", BODY("let n = 1")), ("name_taken", BODY("for n in [1] { }")), ("name_taken", "fn len() -> int {\n return 1\n}"),
    ("name_taken", "record R { a: int, a: text }"), ("name_taken", "enum E { a, a }"), ("name_taken", "enum E { a }\nrecord E { a: int }"),
    ("name_taken", BODY('let a = {"a": 1, "b": 2, "a": 3}')), ("name_taken", BODY("let a = {-1: 1, -1: 2}")),
    ("bad_syntax", BODY("let a = [1 2]")), ("bad_syntax", BODY("let a = f(1 2)")), ("bad_syntax", BODY("let a = {1: 1 2: 2}")),
    ("bad_syntax", BODY("match [n][0] {\n else { }\n none { }\n }")), ("bad_syntax", BODY("match [n][0] {\n else(x) { }\n }")),
    ("unreachable", BODY("match [n][0] {\n some(x) { }\n none { }\n else { }\n }")),
    ("unknown_name", BODY("match [n][0] {\n sum(x) { }\n else { }\n }")), ("wrong_type", BODY("let t = str([1])")),
    ("unknown_name", BODY("let a = m")), ("unknown_name", BODY("let a = g(1)")), ("unknown_name", "record R { a: S }"),
    ("unknown_name", BODY("if true { let a = 1 }\n let b = a")), ("unknown_name", "record R { a: int }\nfn f(r: R) -> int {\n return r.b\n}"),
    ("ambiguous_name", "enum A { x, y }\nenum B { x, z }\n" + BODY("let a = x")),
    ("wrong_type", BODY('let a = n + "a"')), ("wrong_type", BODY("let a: text = n")), ("wrong_type", BODY("if n { }")),
    ("wrong_type", BODY("let a = [1][0] + 1")), ("wrong_type", BODY("let a = [1, \"a\"]")), ("wrong_type", BODY("return none")),
    ("wrong_type", BODY("let a = n ?? 1")), ("wrong_type", BODY("let a = n else none_here")), ("wrong_type", BODY("for x in {1: 2} { }")),
    ("wrong_type", BODY("let a = slice(5, 0, 1)")), ("wrong_type", BODY("let a = [x for x in [1] by [x]]")),
    ("wrong_count", BODY("let a = f(1, 2)")), ("wrong_count", BODY("let a = len()")),
    ("wrong_count", "enum E { a(n: int) }\nfn f(e: E) -> int {\n match e {\n a { return 1 }\n }\n}"),
    ("missing_field", "record R { a: int, b: int }\n" + BODY("let r = R { a: 1 }")),
    ("missing_case", BODY("match [n][0] {\n some(x) { }\n }")),
    ("missing_case", "enum E { a, b }\nfn f(e: E) -> int {\n match e {\n a { return 1 }\n }\n}"),
    ("unclear_type", BODY("var a = []")), ("unclear_type", BODY("let a = none")),
    ("no_return", "fn f(n: int) -> int {\n if n > 0 { return 1 }\n}"), ("no_return", "fn f() -> int {\n while true { break }\n}"),
    ("unreachable", BODY("return 1")), ("unreachable", BODY("for x in [1] { break; let a = 1 }")),
    ("cannot_change", BODY("let a = 1\n a = 2")), ("cannot_change", BODY("n += 1")),
    ("not_in_loop", BODY("break")), ("not_in_loop", BODY("if n > 0 { continue }")),
]  # fmt: skip


@pytest.mark.parametrize(("code", "source"), REJECTED)
def test_refused_programs(code, source):
    assert rejection(source) == code
    if code != "outside_subset":
        with pytest.raises((SyntaxProblem, ProgramError)):
            compile_program(parse_program(source))


def test_mutated_programs():
    """What the real compiler refuses, it refuses; what both accept, they compute alike."""
    rng = random.Random(4)
    tokens = [t for t in tokenize(WORDS) if t[0] not in ("nl", "end")]
    accepted = 0
    for _ in range(300):
        kind, old, _, at = rng.choice(tokens)
        new = rng.choice([t[1] for t in tokens if t[0] == kind or rng.random() < 0.1])
        source = WORDS[:at] + new + WORDS[at + len(old) :]
        try:
            app = compile_program(parse_program(source))[0]
        except (SyntaxProblem, ProgramError):
            rejection(source)
            continue
        accepted += 1
        assert evaluate(source, "0") == 0
        if "top" in app.functions and [*app.functions["top"][0].values()] == ["text", "int"]:
            line, n = app.functions["top"][0]
            assert evaluate(source, 'top("b a. A c b", 2)') == real(app, "top", {line: "b a. A c b", n: 2}), source
    assert accepted > 20


def test_every_error_code_has_a_case():
    fails = compile_program(parse_program(SOURCE))[1].facts["evaluate"].fails
    assert fails - {"internal"} == {code for code, _ in REJECTED}


def test_order_of_evaluation():
    source = """
    record R { a: int, b: int }
    fn no(n: int) -> int {
      if n == 1 { fail one }
      fail two
    }
    fn lazy() -> bool { return any(x in [1, 0] where 1 / x == 1) and find(x in [1, 0] where 1 / x == 1) == 1 }
    fn order() -> R { return R { b: no(1), a: no(2) } }
    """
    assert agree(source, "lazy") == ("bool", True)
    assert agree(source, "order") == ("failed", "one")


def test_variants_with_the_same_content():
    source = """
    enum Shape { circle(r: int), square(side: int) }
    fn f() -> [bool] { return [circle(3) == square(3), circle(3) in [square(3)], len(distinct([circle(3), square(3)])) == 2] }
    """
    assert agree(source, "f") == [("bool", False), ("bool", False), ("bool", True)]


def test_else_in_match():
    source = """
    enum Shape { circle(r: int), square(side: int), empty }
    fn size(s: Shape) -> int { match s { circle(r) { return r } else { return -1 } } }
    fn first(xs: [int]) -> int { match xs[0] { some(x) { return x } else { return -1 } } }
    fn missing(xs: [int]) -> int { match xs[0] { none { return -1 } else { return 1 } } }
    fn useless(s: Shape, xs: [int]) -> int {
      match xs[0] { else { } }
      match s { else { return 2 } }
    }
    """
    assert [agree(source, "size", s=s) for s in ({"circle": {"r": 3}}, {"square": {"side": 4}}, "empty")] == [3, -1, -1]
    assert [agree(source, "first", xs=xs) for xs in ([7], [])] == [7, -1]
    assert [agree(source, "missing", xs=xs) for xs in ([7], [])] == [1, -1]
    assert agree(source, "useless", s="empty", xs=[]) == agree(source, "useless", s={"circle": {"r": 1}}, xs=[1]) == 2


def test_it_can_type_what_the_original_cannot():
    assert evaluate("", "[x for x in []]") == []


def test_the_expression_is_checked_too():
    source = "fn f(n: int) -> int {\n return n\n}"
    assert rejection(source, "f(true)") == "wrong_type"
    assert rejection(source, "f(1) f(2)") == "bad_syntax"
    assert rejection(source, "g(1)") == "unknown_name"


# -- the interpreter in the interpreter ---------------------------------------


def nested(source, expression):
    """`evaluate` run by the real implementation runs `evaluate`, which computes the expression."""
    result = run_call(
        SELF, SELF.empty_state(), "evaluate",
        {"source": SOURCE, "expression": f"evaluate({quoted(source)}, {quoted(expression)})"}, Script([]),
    )  # fmt: skip
    return ours(result)


def test_it_runs_itself():
    source = "fn fact(n: int) -> int {\n  if n < 2 {\n    return 1\n  }\n  return n * fact(n - 1)\n}"
    # The outer interpreter sees the inner one's answer as a value of the program it runs: a variant called `number`.
    assert nested(source, "fact(5)") == ("variant", "number", [120])


def test_it_runs_the_example_words_at_the_second_level():
    entries = [("variant", "object", [("map", [("word", text), ("times", times)])]) for text, times in (
        (("variant", "string", ["a"]), ("variant", "number", [2])), (("variant", "string", ["b"]), ("variant", "number", [1])),
    )]  # fmt: skip
    assert nested(WORDS, 'top("b a. A", 5)') == ("variant", "items", [entries])


def test_errors_come_through_both_levels():
    assert nested("fn f() -> int {\n  return 1 +\n}", "f()") == ("failed", "bad_syntax")
    stop = ("variant", "stopped", [("variant", "failed", ["too_big"])])
    assert nested("fn f(n: int) -> int {\n  require n < 9 else too_big\n  return n\n}", "f(10)") == stop
