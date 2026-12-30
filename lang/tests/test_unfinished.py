"""Unfinished programs, laws, promises about a change, idioms, and handing work over."""

import json
import runpy
from pathlib import Path

import pytest

from ifl.__main__ import build, guarded
from ifl.edit import apply, parse_edits
from ifl.host import ProgramError, compile_program
from ifl.idioms import Library
from ifl.interp import interpreted
from ifl.laws import test_law as check_law
from ifl.project import Project
from ifl.syntax import parse_program, print_program
from ifl.world import Script, Undecided, run_call

LANG = Path(__file__).parents[1]
ALLOCATION = LANG / "examples" / "allocation"
HOLED = """\
fn f(a: int, xs: [int]) -> int {
  let b: int = a * 2
  if b > 3 {
    return sum(x + ?each for x in xs)
  }
  ?rest
}
"""


def ifl(root, *argv, stdin=""):
    return guarded(build().parse_args(["-C", str(root), *argv]), stdin)


def start(root, source, **files):
    (root / "program.json").write_text(json.dumps(parse_program(source)))
    for name, text in files.items():
        (root / {"library": "library.ifl", "requirements": "requirements.ifl"}.get(name, f"{name}.json")).write_text(text)
    return Project(root)


def both(source):
    program = parse_program(source)
    return compile_program(program)[0], interpreted(program)


# -- holes


def test_a_program_with_holes_runs_as_far_as_it_can():
    for app in both(HOLED):
        assert run_call(app, app.empty_state(), "f", {"a": 2, "xs": ()}, Script([])) == 0
        with pytest.raises(Undecided) as stop:
            run_call(app, app.empty_state(), "f", {"a": 2, "xs": (5,)}, Script([]))
        assert (stop.value.name, stop.value.known["b"], stop.value.known["x"]) == ("each", 4, 5)
        with pytest.raises(Undecided) as stop:
            run_call(app, app.empty_state(), "f", {"a": 1, "xs": ()}, Script([]))
        assert stop.value.name == "rest"


def test_what_is_left_to_do_has_the_known_values_filled_in(tmp_path):
    start(tmp_path, HOLED)
    ok, text = ifl(tmp_path, "call", "f", '{"a": 2, "xs": [5]}')
    assert not ok
    assert "return sum(x + ?each for x in [5])" in text
    assert "in f(a: 2, xs: [5])" in text


def test_a_hole_is_typed_and_filled(tmp_path):
    start(tmp_path, HOLED)
    assert "?each: int in f/s3; known there: a: int, xs: [int], b: int, x: int" in ifl(tmp_path, "overview")[1]
    assert not ifl(tmp_path, "edit", stdin="fill each true")[0]
    ok, text = ifl(tmp_path, "edit", stdin="fill each x + 1\nfill rest\n  let q = 3\n  return q\n")
    assert ok, text
    assert ifl(tmp_path, "call", "f", '{"a": 2, "xs": [5]}') == (True, "11")
    assert ifl(tmp_path, "call", "f", '{"a": 0, "xs": [5]}') == (True, "3")


def test_a_hole_stops_an_operation_before_it_changes_anything(tmp_path):
    source = "table T { n: int }\noperation add(n: int) {\n  insert T { n: n }\n  if n > ?limit { fail too_many }\n}\n"
    start(tmp_path, source, explore='{"samples": {"int": [1, 2]}}')
    ok, text = ifl(tmp_path, "check")
    assert ok
    assert "2 calls stopped at ?limit and say nothing about what follows" in text
    assert "exploration: no violation in 1 states" in text


def test_only_a_finished_program_is_released(tmp_path):
    start(tmp_path, "fn half(n: int) -> int { return n / 2 }\nfn other(n: int) -> int { return ?later }\n")
    ok, text = ifl(tmp_path, "release")
    assert not ok and "?later can be reached from other" in text
    assert ifl(tmp_path, "edit", stdin="fill later n")[0]
    ok, text = ifl(tmp_path, "release")
    assert ok, text
    assert list((tmp_path / "release").glob("*.py"))


def test_candidates_that_the_rules_cannot_tell_apart_are_told_apart_by_an_input(tmp_path):
    start(tmp_path, "fn f(n: int) -> int { return ?r }\nlaw even(n: int): f(n) % 2 == 0\n")
    ok, text = ifl(tmp_path, "try", "r", "n", "n * 2", "0")
    assert ok
    lines = text.splitlines()
    assert "BROKEN even" in lines[0]
    assert "2 gives" in lines[3] and "nothing that is checked says which is right" in lines[3]


# -- laws and promises


def test_a_broken_law_gives_a_small_input():
    source = "fn top(xs: [int]) -> int { return xs[0] ?? 0 }\nlaw biggest(xs: [int]): all x in xs: x <= top(xs)\n"
    for app in both(source):
        verdict = check_law(app, "biggest", {})
        assert verdict.state == "broken"
        assert verdict.args == {"xs": (0, 1)}


@pytest.mark.parametrize(
    ("body", "state", "detail"),
    [
        ("{ return 1 / n }", "broken", "division by zero"),
        ("{ fail missing }", "broken", "fails with missing"),
        ("ensures result > 0 { return n }", "broken", "ensures of f"),
        ("{ return ?answer }", "open", "?answer"),
    ],
)
def test_a_problem_in_where_has_an_input(body, state, detail):
    source = f"fn f(n: int) -> int {body}\nlaw positive(n: int) where f(n) > 0: true"
    for app in both(source):
        verdict = check_law(app, "positive", {"n": [0]})
        assert verdict.state == state and verdict.args == {"n": 0}
        assert detail in verdict.text()


def test_a_broken_law_shows_both_sides_with_a_variant(tmp_path):
    start(tmp_path, """
    enum Shape { circle(r: int) }
    fn area(s: Shape) -> int {
      match s { circle(r) { return 3 * r * r } }
    }
    law wrong(r: int): area(circle(r)) == r
    """)
    ok, report = ifl(tmp_path, "check")
    assert not ok
    assert "BROKEN wrong at (r: 1): area(circle(r)) is 3, but r is 1" in report


def test_a_law_that_no_input_satisfies_is_not_a_pass(tmp_path):
    start(tmp_path, "fn f(n: int) -> int { return n }\nlaw rare(n: int) where n == 123456: f(n) == 1\n")
    assert "NOT TESTED" in ifl(tmp_path, "check")[1]
    assert not ifl(tmp_path, "release")[0]
    (tmp_path / "explore.json").write_text('{"samples": {"rare.n": [123456]}}')
    ok, text = ifl(tmp_path, "check")
    assert not ok and "BROKEN rare" in text


def test_a_law_cannot_read_tables():
    with pytest.raises(ProgramError, match="law"):
        compile_program(parse_program("table T { n: int }\nlaw empty(n: int): len(T) == 0\n"))


def test_a_promise_compares_with_the_program_before(tmp_path):
    start(tmp_path, "fn g(n: int) -> int { return n + 1 }\nfn f(n: int) -> int { return g(n) * 2 }\n")
    keep = "keep same_when_small(n: int) where n < 5: f(n) == old.f(n)\n"
    ok, text = ifl(tmp_path, "edit", stdin=keep + "set g/s1 n + 1 => if n > 3 then n else n + 1")
    assert not ok
    assert "BROKEN same_when_small" in text and "old.f(n) is 10" in text
    assert "draft must keep" in text or "same_when_small" in ifl(tmp_path, "status")[1]
    ok, text = ifl(tmp_path, "edit", stdin="set g/s1 n > 3 => n > 4")
    assert ok, text
    assert "keep: same_when_small holds" in text
    assert "behaviour: g differs" in text


def test_requirements_cannot_be_edited_away(tmp_path):
    rule = "law positive(n: int): f(n) >= 0\n"
    start(tmp_path, "fn f(n: int) -> int { return abs(n) }\n", requirements=rule)
    assert not ifl(tmp_path, "edit", stdin="delete positive")[0]
    ok, text = ifl(tmp_path, "edit", "--change-contracts", stdin="set f/s1 abs(n) => n")
    assert not ok and "BROKEN positive" in text
    assert not ifl(tmp_path, "edit", stdin="add\n  law positive(n: int): true\n")[0]


# -- changes made side by side


def test_an_edit_written_for_an_earlier_revision(tmp_path):
    source = "".join(f"fn {n}(n: int) -> int {{ return {b} }}\n" for n, b in {"a": "n + 1", "b": "a(n) + 1", "c": "n + 3"}.items())
    project = start(tmp_path, source)
    first = project.overview().split()[1]
    assert ifl(tmp_path, "edit", stdin="set a/s1 n + 1 => n + 2")[0]
    ok, text = ifl(tmp_path, "edit", "--since", first, stdin="set b/s1 a(n) + 1 => a(n) + 5")
    assert not ok and "changed in a" in text  # b relies on a, which means something else now
    assert ifl(tmp_path, "edit", "--since", first, stdin="set c/s1 n + 3 => n + 4")[0]


# -- idioms

GUARD = """\
operation positive(op: text, param: text) {
  let d = find(d in Decl where d.name == op and d.kind == "operation") else no_such_operation
  require any(p in Part where p.of == d and p.name == param and p.type == "int") else not_a_number
  require not any(s in Step where s.of == d and s.does == "require" and s.value == param + " > 0") else already_done
  let first = find(s in Step where s.of == d) else empty
  emit before $op/$(first.id) {
    require $param > 0 else bad_$param
  }
}
"""
SHOP = "table T { n: int }\noperation add(n: int, name: text) {\n  insert T { n: n }\n}\n"


def test_one_idiom_works_on_different_programs_and_refuses_where_it_does_not_fit(tmp_path):
    library = Library(GUARD)
    payments = parse_program((LANG / "examples/payments/program.ifl").read_text())
    with pytest.raises(ValueError, match="not_a_number"):
        library.expand("positive", {"op": "cancel", "param": "payment"}, payments)
    start(tmp_path, SHOP, library=GUARD)
    ok, text = ifl(tmp_path, "edit", stdin="apply positive(op: add, param: n)")
    assert ok and "require n > 0 else bad_n" in text
    ok, text = ifl(tmp_path, "edit", stdin="apply positive(op: add, param: n)")
    assert not ok and "does not apply here: already_done" in text


def test_the_shipped_idiom_applies_to_two_programs(tmp_path):
    library = (LANG / "examples/idioms/library.ifl").read_text()
    for name, call in {"examples/payments": "op: cancel, param: payment", "arena/inventory": "op: confirm, param: order"}.items():
        root = tmp_path / Path(name).name
        root.mkdir()
        start(root, (LANG / name / "program.ifl").read_text(), library=library)
        ok, text = ifl(root, "edit", stdin=f"apply counted({call}, field: times)")
        assert ok, text
        assert "times: int = 0" in text


def test_idioms_compose_and_keep_their_version(tmp_path):
    both_ = "operation twice(op: text) {\n  emit apply positive(op: $op, param: n)\n  emit apply positive(op: $op, param: m)\n}\n"
    start(tmp_path, SHOP.replace("name: text", "m: int"), library=GUARD + both_)
    ok, text = ifl(tmp_path, "edit", stdin="apply twice(op: add)")
    assert ok, text
    assert "bad_n" in text and "bad_m" in text
    entry = Project(tmp_path).revisions()[-1]
    assert [i.partition("@")[0] for i in entry["idioms"]] == ["twice", "positive", "positive"]
    old = next(i for i in entry["idioms"] if i.startswith("positive")).partition("@")[2]
    assert ifl(tmp_path, "edit", stdin=f"rollback {entry['parent']}")[0] is False  # not an edit
    ifl(tmp_path, "rollback", entry["parent"])
    (tmp_path / "library.ifl").write_text(GUARD.replace("> 0", ">= 0"))
    assert "n > 0" in ifl(tmp_path, "edit", "--dry-run", stdin=f"apply positive@{old}(op: add, param: n)")[1]
    assert "n >= 0" in ifl(tmp_path, "edit", "--dry-run", stdin="apply positive(op: add, param: n)")[1]


def test_an_idiom_cannot_get_a_wrong_change_past_the_rules(tmp_path):
    bad = 'operation wipe(op: text) {\n  emit replace $op {\n    operation $op(n: int, name: text) {\n      insert T { n: 0 - n }\n    }\n  }\n}\n'
    start(tmp_path, SHOP + "invariant ok: all t in T: t.n >= 0\n", library=bad, explore='{"samples": {"int": [1]}}')
    ok, text = ifl(tmp_path, "edit", stdin="apply wipe(op: add)")
    assert not ok and "VIOLATED" in text
    assert "failed checks 1x" in ifl(tmp_path, "idioms")[1]


# -- handing over


def test_status_tells_a_newcomer_what_happened(tmp_path):
    start(tmp_path, "fn f(n: int) -> int { return n }\nlaw up(n: int): f(n) >= n\n")
    assert ifl(tmp_path, "note", "question", "what about negative numbers?", "--about", "f")[0]
    assert not ifl(tmp_path, "edit", stdin="intent shrink it\nset f/s1 n => n - 1")[0]
    ifl(tmp_path, "discard")
    assert ifl(tmp_path, "edit", stdin="intent grow it\nset f/s1 n => n + 1")[0]
    text = ifl(tmp_path, "status")[1]
    assert "tried and refused:\n  shrink it\n    BROKEN up" in text
    assert "what about negative numbers? (about f) STALE: f changed since" in text
    assert "grow it" in text


def test_the_allocation_example_runs(tmp_path):
    lines = []
    runpy.run_path(str(ALLOCATION / "make.py"), run_name="example")["make"](tmp_path, lines.append)
    text = "\n".join(lines)
    assert "BROKEN weights_lose_nothing" in text
    assert '[{"id": "A", "cents": 1}, {"id": "B", "cents": 2}, {"id": "C", "cents": 2}]' in text


# -- defects found by agents that used the language


def test_a_loop_over_a_missing_map_entry_is_not_dropped():
    source = 'fn f(m: {text: [int]}) -> int {\n  var t = 0\n  for x in m["a"] ?? [] {\n    t += x\n  }\n  return t\n}\n'
    for app in both(source):
        args = {"m": app.schema.decode("{text: [int]}", {"a": [1, 2]})}
        assert run_call(app, app.empty_state(), "f", args, Script([])) == 3


def test_a_parameter_may_be_a_missing_row():
    source = "table T { n: int }\noperation f(t: ref T?) -> int {\n  return if t == none then 0 else 1\n}\n"
    for app in both(source):
        assert run_call(app, app.empty_state(), "f", {"t": None}, Script([])) == 0


def test_filling_needs_a_hole():
    program = parse_program("fn f() -> int { return 1 }\n")
    assert "there is no open decision" in str(apply(program, parse_edits("fill x 1"))[1][0])


def test_set_matches_whole_words():
    program, problems = apply(parse_program("fn f(n: int) -> int { return n }\n"), parse_edits("set f/s1 n => n + 1"))
    assert not problems
    assert "return n + 1" in print_program(program)
