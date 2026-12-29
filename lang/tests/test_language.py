"""Both backends run every case, so each test is also a differential test."""

import random
from pathlib import Path

import pytest

from ifl.host import ProgramError, compile_program
from ifl.interp import interpreted
from ifl.syntax import SyntaxProblem, parse_expr, parse_program, print_program, show, strip
from ifl.values import encode
from ifl.world import Exhausted, Fail, Script, Violation, run_call

EXAMPLES = sorted((Path(__file__).parents[1] / "examples").glob("*/program.ifl"))


def run(source, name, _effects=(), **args):
    """Call one routine on both backends and return the result they agree on."""
    program = parse_program(source)
    results = []
    for app in (compile_program(program)[0], interpreted(program)):
        params = (app.functions.get(name) or app.operations[name])[0]
        values = {k: app.schema.decode(params[k], v) for k, v in args.items()}
        try:
            result = encode(run_call(app, app.empty_state(), name, values, Script(list(_effects)), 5_000))
        except (Fail, Violation, Exhausted, ZeroDivisionError) as exc:
            result = f"{type(exc).__name__} {getattr(exc, 'code', getattr(exc, 'name', ''))}".strip()
        results.append(result)
    assert results[0] == results[1]
    return results[0]


def value(expr, type_="int"):
    return run(f"fn f() -> {type_} {{\n return {expr}\n}}", "f")


def problems(source):
    with pytest.raises(ProgramError) as info:
        compile_program(parse_program(source))
    return str(info.value)


@pytest.mark.parametrize(
    ("expr", "type_", "expected"),
    [
        ("2 + 3 * 4 - 1", "int", 13),
        ("-7 / 2", "int", -4),
        ("-7 % 3", "int", 2),
        ("10 - 3 - 2", "int", 5),
        ("[1, 2, 3][1] ?? 0", "int", 2),
        ("[1, 2, 3][-1] ?? 99", "int", 99),
        ("[1][5] ?? 1 + 1", "int", 2),
        ("[x * x for x in range(0, 5) where x % 2 == 0]", "[int]", [0, 4, 16]),
        ("[x for x in [3, 1, 2] by x desc]", "[int]", [3, 2, 1]),
        ('{"a": 1, "b": 2}["b"] ?? 0', "int", 2),
        ("{x: x * 10 for x in [1, 2]}", "{int: int}", {"1": 10, "2": 20}),
        ("min(x for x in [3, 1, 2])", "int?", 1),
        ("max(4, 9)", "int", 9),
        ("sum(x for x in [1, 2, 3] where x > 1)", "int", 5),
        ("count(x in [1, 2, 3] where x != 2)", "int", 2),
        ("find(x in [1, 2, 3] where x > 5)", "int?", None),
        ("all x in [1, 2]: x > 0 and x < 3", "bool", True),
        ("true or false and false", "bool", True),
        ("false implies false", "bool", True),
        ("not 1 == 2", "bool", True),
        ("2 not in [1, 3]", "bool", True),
        ("if 1 > 2 then \"a\" else \"b\"", "text", "b"),
        ('join(split("a,b,c", ","), "-") + str(3) + str(true)', "text", "a-b-c3true"),
        ('parse_int(" 42 ") ?? 0', "int", 42),
        ('parse_int("4x")', "int?", None),
        ('"say \\"hi\\"\\n"', "text", 'say "hi"\n'),
        ("distinct([3, 1, 3])", "[int]", [3, 1]),
        ('slice("hello", 1, 3)', "text", "el"),
    ],
)
def test_expressions(expr, type_, expected):
    assert value(expr, type_) == expected


def test_functions_loops_recursion_and_variants():
    source = """
    enum Tree { leaf, node(left: Tree, v: int, right: Tree) }
    fn insert_value(t: Tree, x: int) -> Tree {
      match t {
        leaf { return node(leaf, x, leaf) }
        node(l, v, r) {
          if x < v { return node(insert_value(l, x), v, r) }
          return node(l, v, insert_value(r, x))
        }
      }
    }
    fn walk(t: Tree) -> [int] {
      match t {
        leaf { return [] }
        node(l, v, r) { return walk(l) + [v] + walk(r) }
      }
    }
    fn tree_sort(xs: [int]) -> [int] {
      var t: Tree = leaf
      for x in xs { t = insert_value(t, x) }
      return walk(t)
    }
    fn collatz(n: int) -> int {
      var x = n
      var steps = 0
      while x != 1 {
        x = if x % 2 == 0 then x / 2 else 3 * x + 1
        steps = steps + 1
      }
      return steps
    }
    """
    assert run(source, "tree_sort", xs=[4, 1, 3, 1]) == [1, 1, 3, 4]
    assert run(source, "collatz", n=6) == 8
    assert run(source, "collatz", n=0) == "Exhausted"


def test_assignments_in_nested_blocks_reach_the_outer_variable():
    source = """
    fn f(xs: [int]) -> int {
      var total = 0
      for x in xs where x > 0 {
        match find(y in xs where y == x + 1) {
          some(y) { let both = x + y
            total = total + both }
          none { }
        }
      }
      return total
    }
    """
    assert run(source, "f", xs=[1, 2, -5, 3]) == 8


def test_a_let_stays_fixed_after_a_var_of_the_same_name():
    source = "fn f(xs: [int]) -> int {\n if true { var x = 1 }\n %s\n return 0 }"
    assert "x cannot change" in problems(source % "let x = 1\n x = 2")
    assert "x cannot change" in problems(source % "for x in xs { x = 2 }")
    assert "x cannot change" in problems(source % "match xs[0] { some(x) { x = 2 } none { } }")


def test_contracts_and_division_by_zero_stop_a_call():
    assert run("fn f(a: int) -> int ensures result > a { return a * 2 }", "f", a=0) == "Violation ensures of f"
    assert run("fn f(a: int) -> int { return 1 / a }", "f", a=0) == "ZeroDivisionError"


SHAPES = """
enum Shape { circle(r: int), square(side: int), tilted(side: int, angle: int), empty }
enum Size { small, large }
"""


def test_variants_with_the_same_content_are_different():
    source = SHAPES + """
    fn f() -> [bool] {
      let m = {circle(3): 1, square(3): 2}
      let xs = distinct([circle(3), square(3), circle(3)])
      return [circle(3) == square(3), circle(3) != square(3), circle(3) == circle(3), square(3) in [circle(3)],
        len(xs) == 2, len(m) == 2, (m[square(3)] ?? 0) == 2, [some_shape(1)] == [some_shape(1)]]
    }
    fn some_shape(n: int) -> Shape { return if n > 0 then square(n) else empty }"""
    assert run(source, "f") == [False, True, True, False, True, True, True, True]


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("slice(5, 0, 1)", "slice needs a list or text, not int"),
        ("slice({1: 2}, 0, 1)", "slice needs a list or text, not {int: int}"),
        ("slice(find(x in [[1]] where true), 0, 1)", "it may be none"),
        ("str([1, 2])", "str needs an int, text, bool, reference or plain enum, not [int]"),
        ("str(none)", "str needs"),
        ("str(circle(1))", "str needs"),
        ("str([1][0])", "it may be none"),
    ],
)
def test_builtins_refuse_what_they_cannot_work_with(expr, expected):
    assert expected in problems(SHAPES + f"fn f() -> bool {{\n let x = {expr}\n return true\n}}")


def test_str_of_plain_values():
    source = SHAPES + 'fn big() -> Size { return large }\nfn f() -> text { return str(-1) + str(true) + str("a") + str(big()) }'
    assert run(source, "f") == "-1truealarge"


def test_values_are_computed_in_the_order_they_are_written():
    source = """
    record R { a: int, b: int }
    table T { a: int, b: int }
    effect E(a: int, b: int) -> ok
    fn one() -> int { fail one }
    fn two() -> int { fail two }
    internal operation sub(a: int, b: int) -> int { return a - b }
    fn f() -> R { return R { b: one(), a: two() } }
    fn g() -> R { return R { b: 1, a: 2 } }
    operation insert_() { let t = insert T { b: one(), a: two() } }
    operation call_() { call sub(b: one(), a: two()) }
    operation perform_() can E { perform E(b: one(), a: two()) { ok { } unknown { } } }
    operation call2() -> int { return call sub(b: 1, a: 3) }"""
    for name in ("f", "insert_", "call_", "perform_"):
        assert run(source, name) == "Fail one", name
    assert run(source, "g") == {"a": 2, "b": 1}
    assert run(source, "call2") == 2


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("any(x in [1, 0] where 1 / x == 1)", True),
        ("(find(x in [1, 0] where 1 / x == 1) ?? 5) == 1", True),
        ("all(x in [2, 0]: 1 / x == 1)", False),
        ("count(x in [1, 0] where 1 / x == 1) == 1", "ZeroDivisionError"),
    ],
)
def test_searching_a_list_stops_at_the_first_answer(expr, expected):
    assert value(expr, "bool") == expected


@pytest.mark.parametrize(
    ("type_", "expr", "data"),
    [
        ("{bool: int}", "{true: 1, false: 2}", {"true": 1, "false": 2}),
        ("{int: int}", "{-1: 1}", {"-1": 1}),
        ("{text: int}", '{"true": 1, "1": 2}', {"true": 1, "1": 2}),
        ("{Shape: int}", "{circle(3): 1, empty: 2}", {'{"circle": {"r": 3}}': 1, "empty": 2}),
        ("{[int]: int}", "{[1, 2]: 1}", {"[1, 2]": 1}),
    ],
)
def test_maps_can_be_read_back_from_json(type_, expr, data):
    source = SHAPES + f"fn f() -> {type_} {{ return {expr} }}\nfn same(m: {type_}) -> bool {{ return m == {expr} }}"
    assert run(source, "f") == data
    assert run(source, "same", m=data) is True


def test_a_map_key_of_the_wrong_type_is_refused():
    with pytest.raises(ValueError, match="'x' is not int"):
        run("fn f(m: {int: int}) -> int { return len(m) }", "f", m={"x": 1})


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("fn f(a: int, a: text) -> int { return 1 }", "a is given twice"),
        ("record R { a: int, a: text }", "a is given twice"),
        ("enum E { a, b, a }", "a is given twice"),
        ("fn f() -> R { return R { a: 1, a: 2 } }", "a is given twice"),
        ("operation f() { insert T { a: 1, a: 2 } }", "a is given twice"),
        ("operation f() { call g(a: 1, a: 2) }", "a is given twice"),
        ('fn f() -> {text: int} { return {"a": 1, "b": 2, "a": 3} }', '"a" is given twice'),
        ("fn f() -> {int: int} { return {-1: 1, -1: 2} }", "-1 is given twice"),
        ("fn f() -> [int] { return [1 2] }", "expected ',' or ']', found '2'"),
        ("fn f() -> int { return max(1 2) }", "expected 'for', found '2'"),
        ("fn f() -> int { return g(1 2) }", "expected ',' or ')', found '2'"),
        ("fn f() -> R { return R { a: 1 b: 2 } }", "expected ',' or '}', found 'b'"),
        ("fn f() -> {int: int} { return {1: 1 2: 2} }", "expected ',' or '}', found '2'"),
    ],
)
def test_duplicates_and_missing_commas_are_syntax_errors(source, expected):
    with pytest.raises(SyntaxProblem) as info:
        parse_program(source)
    assert expected in str(info.value)


def test_keys_that_may_be_equal_are_no_duplicates():
    assert run("fn f(a: int, b: int) -> {int: int} { return {a: 1, b: 2, a + 1: 3, a + 1: 4} }", "f", a=1, b=1) == {"1": 2, "2": 4}


def test_comments_inside_brackets():
    source = """
    record R { a: int, b: int }
    fn g(
      a: int, # the first
      # and the second
      b: int # last
    ) -> int { return a - b }
    fn f(a: int) -> [int] {
      let r = R { a: 1, # one
        # two
        b: 2 # three
      }
      let m = {"x": 1 # one
        "y": 2, # two
      }
      return [ # start
        (a # first
          + 1), # second
        g(1, # third (
          2 # fourth
        ) # fifth
        , r.b, len(m), [5][ # sixth
          0 # seventh
        ] ?? 0
        # end
      ] # out
    }"""
    assert run(source, "f", a=1) == [2, -1, 2, 2, 5]
    assert "# " not in print_program(parse_program(source))


def test_else_in_match_covers_the_rest():
    source = SHAPES + """
    fn round(s: Shape) -> int { match s { circle(r) { return r } else { return 0 } } }
    fn any_(s: Shape) -> int {
      var n = 1
      match s { else { n = 2 } }
      return n
    }
    fn first(xs: [int]) -> int { match xs[0] { some(x) { return x } else { return -1 } } }
    fn missing(xs: [int]) -> int { match xs[0] { none { return -1 } else { return 1 } } }"""
    assert [run(source, "round", s=s) for s in ({"circle": {"r": 3}}, {"square": {"side": 4}}, "empty")] == [3, 0, 0]
    assert [run(source, "any_", s=s) for s in ({"tilted": {"side": 4, "angle": 1}}, "empty")] == [2, 2]
    assert [run(source, "first", xs=xs) for xs in ([7], [])] == [7, -1]
    assert [run(source, "missing", xs=xs) for xs in ([7], [])] == [1, -1]
    program = parse_program(source)
    assert "    else {\n      return 0\n    }" in print_program(program)
    assert strip(parse_program(print_program(program))) == strip(program)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("match small() { small { } large { } else { } }", "`else` can never run"),
        ("match [1][0] { some(x) { } none { } else { } }", "`else` can never run"),
        ("match small() { smal { } else { } }", "did you mean 'small'?"),
        ("match small() { else { return 1 } small { } }", "`else` must be the last case"),
        ("match small() { else(x) { } }", "expected '{', found '('"),
        ("perform E() { ok { } else { } }", "write out every outcome, and `unknown`"),
    ],
)
def test_else_where_it_does_not_belong(body, expected):
    source = SHAPES + f"effect E() -> ok\nfn small() -> Size {{ return large }}\noperation f() -> int can E {{\n {body}\n return 0\n}}"
    with pytest.raises((SyntaxProblem, ProgramError)) as info:
        compile_program(parse_program(source))
    assert expected in str(info.value)


def test_return_insert_and_return_call():
    source = """
    table T { n: int }
    operation new(n: int) -> ref T {
      if n > 5 {
        return insert T { n: 5 }
      }
      # the usual way
      return insert T { n: n }
    }
    operation next(result: int) -> int {
      let result2 = result + 1
      return call same(n: result2)
    }
    internal operation same(n: int) -> int ensures result == n { return n }"""
    assert run(source, "new", n=9) == "T-1"
    assert run(source, "next", result=3) == 4
    text = print_program(parse_program(source))
    assert "  # the usual way\n  let result = insert T { n: n }\n  return result\n" in text
    assert "  let result3 = call same(n: result2)\n  return result3\n" in text
    assert strip(parse_program(text)) == strip(parse_program(source))


SHOP = """
enum Status { open, closed }
table Order { total: int, status: Status = open
  flow status: open -> closed }
effect send(order: ref Order) -> ok | refused
operation place(total: int) -> ref Order {
  let o = insert Order { total: total }
  require total > 0 else bad_total
  return o
}
operation ship(total: int) -> int can send {
  let o = call place(total: total)
  o.total = o.total + 1
  perform send(order: o) {
    ok { o.status = closed }
    refused { fail refused }
    unknown { return -1 }
  }
  require total != 7 else unlucky
  return o.total
}
"""


def test_operations_effects_and_rollback():
    assert run(SHOP, "ship", ["ok"], total=5) == 6
    assert run(SHOP, "ship", ["refused"], total=5) == "Fail refused"
    assert run(SHOP, "ship", ["unknown:applied"], total=5) == -1
    program = parse_program(SHOP)
    for app in (compile_program(program)[0], interpreted(program)):
        state = app.empty_state()
        with pytest.raises(Fail):
            run_call(app, state, "place", {"total": 0}, Script([]))
        assert state["t"]["Order"] == {}  # the insert was rolled back
        with pytest.raises(Fail):
            run_call(app, state, "ship", {"total": 7}, Script(["ok"]))
        # The effect happened, so what was written before it stays.
        assert encode(state["t"]["Order"]["Order-1"]) == {"total": 8, "status": "open"}
        assert len(state["l"]["send"]) == 1


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (("can send", ""), "must say `can send`"),
        (("unknown { return -1 }", ""), "send can also be unknown"),
        (("refused { fail refused }", "refused { fail refused }\n    lost { }"), "send has no other 'lost'"),
        (("o.total + 1", "o.totl + 1"), "did you mean 'total'?"),
        (("o.status = closed", "o.status = shut"), "Status has no variant 'shut'"),
        (("return o.total", ""), "does not return int"),
        (("let o = call place(total: total)", "let o = call place(sum: 1)"), "place has no parameter 'sum'"),
        (("total != 7", "total"), "a condition is needed" if False else "is int, but bool is needed"),
        (("fail refused }", "fail refused\n o.total = 1 }"), "this can never run"),
        (("-> ok | refused", "-> refused"), "outcomes must include ok"),
    ],
)
def test_static_problems(change, expected):
    assert change[0] in SHOP
    assert expected in problems(SHOP.replace(*change))


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("return xs[0]", "it may be none"),
        ("let y = none\nreturn 1", "say what type"),
        ("let xs = 1\nreturn 1", "already in use"),
        ("let y = 1\ny = 2\nreturn 1", "declare it with `var`"),
        ('return "a" + 1', "use str(...)"),
        ("return f(1)", "argument 1 is int, not [int]"),
        ("return sum(1, 2)", "expected"),
        ("return g(xs)", "unknown function 'g'"),
        ("if xs { return 1 }\nreturn 2", "`xs` is [int], but bool is needed"),
    ],
)
def test_static_problems_in_functions(body, expected):
    try:
        text = problems(f"fn f(xs: [int]) -> int {{\n{body}\n}}")
    except SyntaxProblem as exc:
        text = str(exc)
    assert expected in text


def test_functions_cannot_change_state():
    source = SHOP + "fn f(o: ref Order) -> int { o.total = 3\n return 1 }"
    assert "a fn only computes" in problems(source)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.parent.name)
def test_projection_round_trips(path):
    program = parse_program(path.read_text())
    text = print_program(program)
    assert strip(parse_program(text)) == strip(program)
    assert print_program(parse_program(text)) == text


def test_a_block_may_follow_the_name_of_a_table():
    source = """
    record Point { x: int }
    table Shelf { room: int }
    operation add(room: int) { insert Shelf { room: room } }
    fn rooms() -> int {
      var sum = 0
      for s in Shelf {
        sum = sum + s.room
      }
      for s in Shelf { sum = sum }
      for p in [Point { x: 1 }, Point { x: 2 }] {
        if p == Point { x: 2 } { sum += 100 }
      }
      return sum
    }
    """
    program = parse_program(source)
    assert strip(parse_program(print_program(program))) == strip(program)
    app = compile_program(program)[0]
    state = app.empty_state()
    for room in (3, 4):
        run_call(app, state, "add", {"room": room}, Script([]))
    assert run_call(app, state, "rooms", {}, Script([])) == 107


def random_expr(rng, depth):
    if depth == 0:
        return rng.choice([("int", rng.randrange(9)), ("name", rng.choice("ab"), 0)])
    kind = rng.choice(["bin", "bin", "bin", "neg", "if", "or_else"])
    if kind == "bin":
        return ("bin", rng.choice(["+", "-", "*"]), random_expr(rng, depth - 1), random_expr(rng, depth - 1))
    if kind == "neg":
        return ("neg", random_expr(rng, depth - 1))
    if kind == "if":
        test = ("bin", rng.choice(["<", "=="]), random_expr(rng, depth - 1), random_expr(rng, depth - 1))
        return ("if", test, random_expr(rng, depth - 1), random_expr(rng, depth - 1))
    return ("or_else", ("index", ("list", (random_expr(rng, depth - 1),)), ("int", 0)), random_expr(rng, depth - 1))


def test_printed_expressions_mean_the_same():
    def bare(node):
        if isinstance(node, tuple) and node and node[0] == "name":
            return node[:2]
        return tuple(bare(n) for n in node) if isinstance(node, tuple) else node

    rng = random.Random(7)
    for _ in range(500):
        node = random_expr(rng, 4)
        assert bare(parse_expr(show(node))) == bare(node)
        assert run(f"fn f(a: int, b: int) -> int {{ return {show(node)} }}", "f", a=3, b=5) is not None


def test_conditionals_round_trip_in_expression_positions():
    rng = random.Random(19)
    for _ in range(20):
        x, y = (show(random_expr(rng, 2)) for _ in range(2))
        value = f"(if a < b then {x} else {y})"
        cond = f"(if a < b then {value} > 0 else false)"
        items = f"(if {cond} then [{value}] else [b])"
        source = f"""
        table Row {{ n: int = (if true then 0 else 1) }}
        record Box {{ n: int }}
        effect send(n: int) -> ok
        operation store(n: int) {{ insert Row {{ n: n }} }}
        operation update(a: int, b: int) can send {{
          let r = insert Row {{ n: {value} }}
          r.n = {value}
          call store(n: {value})
          perform send(n: {value}) {{ ok {{ }} unknown {{ }} }}
        }}
        fn f(a: int, b: int) -> int ensures {cond} {{
          var n = {value}
          let xs = [{value} for v in {items} where {cond} by {value}]
          var m = {{{value}: {value} for w in {items} where {cond}}}
          m[{value}] = {value}
          if {cond} {{ n = abs({value}) }}
          while {cond} {{ break }}
          for i in {items} where {cond} {{ n += {value} }}
          match (if {cond} then xs[0] else xs[1]) {{ some(z) {{ n = z }} none {{ }} }}
          require {cond} else bad
          let box = Box {{ n: {value} }}
          return {value} + (xs[{value}] ?? {value})
        }}
        invariant valid: if true then true else false
        law check(a: int, b: int) where {cond}: {cond}
        """
        program = parse_program(source)
        text = print_program(program)
        assert strip(parse_program(text)) == strip(program)
        assert print_program(parse_program(text)) == text


def test_names_cannot_collide_with_generated_code():
    """Variables called like Python words, helpers or generated temporaries."""
    nasty = ["f_total", "m1", "m2", "at", "body", "db", "S", "B", "Fail", "from", "class", "tuple", "v_x", "Map", "result"]
    source = "enum E { a(n: int), b }\nfn total(x: int) -> int { return x + 1 }\n" + "\n".join(
        f"""fn use_{i}({name}: int, e: E, xs: [int]) -> int {{
          match e {{ a(n) {{ match e {{ a(k) {{ return total({name}) + n + k + (xs[0] ?? 0) }} b {{ return 0 }} }} }}
                     b {{ return max({name}, 0) }} }}
        }}"""
        for i, name in enumerate(nasty)
    )
    for i, name in enumerate(nasty):
        assert run(source, f"use_{i}", **{name: 3, "e": {"a": {"n": 10}}, "xs": [100]}) == 124
    assert run("fn f(body: int) -> int ensures result > body { return body + 1 }", "f", body=1) == 2
    assert "called `result`" in problems("fn f(result: int) -> int ensures result > 0 { return 1 }")


def test_break_continue_and_endless_loops():
    source = """
    fn first_gap(xs: [int]) -> int {
      var i = 0
      while true {
        if i not in xs { return i }
        i += 1
      }
    }
    fn odd_sum(xs: [int], stop: int) -> int {
      var n = 0
      for x in xs {
        if x == stop { break }
        if x % 2 == 0 { continue }
        for y in [x, 0] { if y == 0 { break }
 n += y }
      }
      return n
    }
    """
    assert run(source, "first_gap", xs=[0, 1, 3]) == 2
    assert run(source, "odd_sum", xs=[1, 2, 3, 9, 5], stop=9) == 4
    assert "only possible inside" in problems("fn f() -> int { break }")
    assert "does not return" in problems("fn f() -> int { while true { break } }")
    assert "never run" in problems("fn f() -> int { while true { continue\n return 1 } }")


@pytest.mark.parametrize(
    "expr, type_, expected",
    [
        ('[w for w in ["bb", "a", "cc", "d"] by len(w) desc, w]', "[text]", ["bb", "cc", "a", "d"]),
        ('[w for w in ["bb", "a", "cc", "d"] by len(w), w desc]', "[text]", ["d", "a", "cc", "bb"]),
        ("true and all x in [1, 2]: x > 0", "bool", True),
        ("not all(x in [1, 2]: x > 1) or false", "bool", True),
        ('"abc"[1] ?? "?"', "text", "b"),
    ],
)
def test_familiar_forms(expr, type_, expected):
    assert value(expr, type_) == expected


def test_entries_of_maps_and_lists_can_be_assigned():
    source = """
    table T { m: {text: int} }
    fn f() -> [int] {
      var m = {"a": 1}
      var xs = [1, 2, 3]
      m["b"] = 5
      xs[1] = (m["b"] ?? 0) * 2
      return xs + values(m)
    }
    fn g(i: int) -> [int] {
      var xs = [1]
      xs[i] = 2
      return xs
    }
    operation o() -> {text: int} {
      let t = insert T { m: {} }
      t.m["k"] = 1
      return t.m
    }"""
    assert run(source, "f") == [1, 10, 3, 1, 5]
    assert run(source, "o") == {"k": 1}
    assert run(source, "g", i=0) == [2]
    with pytest.raises(IndexError):
        run(source, "g", i=1)
    assert 'm["b"] = 5' in print_program(parse_program(source))
    assert "does not fit" in problems('fn f() -> [int] { var xs = [1]\n xs["a"] = 1\n return xs }')


def test_python_words_as_field_and_parameter_names():
    source = """
    record R { from: int, class: text, count2: int, index: int }
    enum V { x(from: int, index: int), y }
    table T { from: int, class: text, id: int, items: int, self: int = 0 }
    effect move(from: int, class: text, self: int) -> ok
    fn f(from: int) -> int {
      let r = R { from: from, class: "c", count2: 1, index: 7 }
      match x(r.from, r.index) { x(a, b) { return a + b + r.index } y { return 0 } }
    }
    operation o(class: text) -> int can move {
      let t = insert T { from: 1, class: class, id: 3, items: 4 }
      perform move(from: t.from, class: t.class, self: t.self) { ok { } unknown { } }
      return t.id + t.items + count(c in move where c.from == 1 and c.class == class)
    }
    fn g(world: int, self: int) -> int { return world - self }"""
    assert run(source, "g", world=3, self=1) == 2
    assert run(source, "f", **{"from": 3}) == 17
    assert run(source, "o", ["ok"], **{"class": "k"}) == 8
