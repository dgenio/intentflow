import json
import subprocess
import sys
from pathlib import Path

import pytest

from ifl.__main__ import build, guarded
from ifl.edit import EditError, apply, parse_edits, references
from ifl.host import compile_program
from ifl.project import Project, semantic_diff
from ifl.syntax import parse_program, print_program, strip

LANG = Path(__file__).parents[1]
PAYMENTS = LANG / "examples" / "payments"
SOURCE = (PAYMENTS / "program.ifl").read_text()


@pytest.fixture
def project(tmp_path):
    (tmp_path / "program.json").write_text(json.dumps(parse_program(SOURCE)))
    (tmp_path / "explore.json").write_text((PAYMENTS / "explore.json").read_text())
    return Project(tmp_path)


def edited(source, edits):
    program, problems = apply(parse_program(source), parse_edits(edits))
    assert not problems, problems
    return program


def test_a_batch_is_applied_whole_or_not_at_all(project):
    before = project.graph.read_text()
    ok, text = project.edit("add-value PaymentStatus disputed\nafter cancel/s2\n  payment.stats = disputed\n")
    assert not ok
    assert "did you mean 'status'?" in text
    assert project.graph.read_text() == before


def test_a_passing_edit_is_committed_and_can_be_undone(project):
    start = project.overview().split()[1]
    ok, text = project.edit("add\n  fn double(x: int) -> int { return x * 2 }\n")
    assert ok, text
    assert "+ fn double(x: int) -> int {" in text
    assert project.log().count("\n") == 1
    project.rollback(start)
    assert project.overview().split()[1] == start


def test_an_edit_that_breaks_an_invariant_is_not_committed(project):
    before = project.graph.read_text()
    ok, text = project.edit("set capture/s2 capturing => capturing\ndelete capture/s2\n")
    assert not ok
    assert "VIOLATED" in text
    assert "not committed" in text
    assert project.graph.read_text() == before
    # The draft can be repaired in place, and is then committed.
    ok, text = project.edit("before capture/s3\n  payment.status = capturing\n")
    assert ok, text
    assert not project.draft.exists()


@pytest.mark.parametrize(
    "edits",
    [
        "delete charged_at_most_once\n",
        "replace charged_at_most_once\n  invariant charged_at_most_once: all p in Payment: count(c in charge where c.payment == p) <= 2\n",
        "add-flow Payment status failed -> capturing\n",
    ],
)
def test_rules_change_only_when_asked_to(project, edits):
    ok, text = project.edit(edits)
    assert not ok
    assert "--change-contracts" in text
    ok, text = project.edit(edits, change_contracts=True)
    assert ok, text


def test_renaming_inside_a_rule_is_not_a_change_to_the_rule(project):
    ok, text = project.edit("rename Payment.amount total\nrename charge take_money\nrename PaymentStatus.captured paid\n")
    assert ok, text
    program = project.load()
    assert "p.total" in program["invariants"]["refunds_within_payment"]["expr"]
    assert "Payment.amount" not in program["invariants"]["charged_the_right_amount"]["expr"]
    assert "c.amount == c.payment.total" in program["invariants"]["charged_the_right_amount"]["expr"]


def test_expected_revision(project):
    ok, text = project.edit("add-value PaymentStatus x\n", at="00000000")
    assert not ok
    assert "is at revision" in text


def test_rename_follows_meaning_not_spelling():
    source = """
    record A { size: int }
    record B { size: int }
    table size_log { size: int }
    fn f(size: int, a: A, b: B) -> int {
      let size2 = a.size + b.size + size
      return size2 + sum(size3.size for size3 in size_log)
    }
    """
    program = edited(source, "rename A.size width\nrename f.size n\n")
    text = print_program(program)
    assert "record A { width: int }" in text
    assert "record B { size: int }" in text
    assert "fn f(n: int, a: A, b: B)" in text
    assert "a.width + b.size + n" in text
    assert "sum(size3.size for size3 in size_log)" in text


def test_every_declaration_can_be_renamed_and_still_compiles():
    program = parse_program(SOURCE)
    for kind in ("enums", "tables", "effects", "functions", "operations", "invariants"):
        for name in list(program[kind]):
            program, problems = apply(program, [{"edit": "rename", "at": f"{name} {name}_new"}])
            assert not problems, (name, problems)
            assert not references(program, (name,))
    compile_program(program)


def test_ids_survive_edits_elsewhere_and_replacement():
    program = edited(SOURCE, "before capture/s1\n  require payment.amount < 1000 else too_big\n")
    ids = [s["id"] for s in program["operations"]["capture"]["body"]]
    assert ids == ["s7", "s1", "s2", "s3"] or ids[1:] == ["s1", "s2", "s3"]
    text = print_program({**program, "functions": {}}).split("operation cancel")[1].split("\n}\n")[0]
    again = edited(SOURCE, "replace cancel\n  operation cancel" + text.replace("cancelled", "cancelled") + "\n  }\n")
    assert strip(again) == strip(parse_program(SOURCE))


SHAPES = """
enum Shape { circle(r: int), square(side: int), empty }
table T { n: int }
fn size(s: Shape) -> int {
  match s {
    circle(r) { return r }
    else { return 0 }
  }
}
operation make(n: int) -> ref T {
  let result = insert T { n: n }
  return result
}
"""


def test_else_can_be_addressed_and_stays_the_last_case():
    old = parse_program(SHAPES)
    new = edited(SHAPES, "before size/s3\n  require true else odd\nappend size/s1.empty\n  return 1\nrename Shape.circle disc\n")
    assert "    empty {\n      return 1\n    }\n    else {\n      require true else odd\n" in print_program(new)
    diff = semantic_diff(old, new)
    assert "in s1.else: require true else odd" in diff
    assert "in s1.empty: return 1" in diff
    short = "fn f(x: int?) -> int {\n match x { none { return 0 } }\n}"
    assert "    else {\n      return 2\n" in print_program(edited(short, "append f/s1.else\n  return 2\n"))


def test_return_insert_in_an_edit_takes_a_free_name():
    program = edited(SHAPES, "replace make/s2\n  return insert T { n: n + 1 }\n")
    assert "  let result2 = insert T { n: n + 1 }\n  return result2\n" in print_program(program)


def test_diff_shows_renames_moves_and_statement_changes():
    old = parse_program(SOURCE)
    new, problems = apply(
        old,
        parse_edits(
            "rename cancel void\nset capture/s1 bad_status => not_new\n"
            "append refund/s4.unknown\n  r.status = failed\nadd-field Payment note text = \"\"\n"
        ),
    )
    assert not problems
    diff = semantic_diff(old, new)
    assert "~ cancel is now called void" in diff
    assert "~ s1: require payment.status == created else bad_status  =>  require payment.status == created else not_new" in diff
    assert "+ s8 in s4.unknown: r.status = failed" in diff or "in s4.unknown: r.status = failed" in diff
    assert '+ note: text = ""' in diff
    assert "create_payment" not in diff


def test_add_field_can_fill_existing_inserts():
    program = edited(SOURCE, "add-field Refund reason text using \"none given\"\n")
    assert 'reason: "none given"' in print_program(program)


@pytest.mark.parametrize(
    ("edits", "expected"),
    [
        ("explode capture\n", "unknown edit"),
        ("  stray\n", "does not follow"),
        ("delete capture/s99\n", "has no statement"),
        ("append capture/s3.maybe\n", None),
        ("add\n  fn capture(x: int) -> int { return x }\n", "already exists"),
        ("rename cancel if\n", "cannot be a name"),
        ("rename cancel capture\n", "already exists"),
        ("set capture/s1 created\n", "OLD => NEW"),
    ],
)
def test_bad_edits_are_explained(edits, expected):
    try:
        program, problems = apply(parse_program(SOURCE), parse_edits(edits))
        text = "\n".join(map(str, problems))
    except EditError as exc:
        text = str(exc)
    assert (expected or "maybe") in text


def test_command_line_and_mcp_agree(project):
    def cli(*args, stdin=""):
        command = [sys.executable, "-m", "ifl", "-C", str(project.root), *args]
        return subprocess.run(command, input=stdin, capture_output=True, text=True, cwd=LANG, check=False).stdout.strip()

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "deps", "arguments": {"name": "refund"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "edit", "arguments": {"edits": "delete nope\n"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "show", "arguments": {"names": ["cancel"]}}},
    ]
    replies = [json.loads(line) for line in cli("mcp", stdin="\n".join(map(json.dumps, requests))).splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4, 5]
    assert {t["name"] for t in replies[1]["result"]["tools"]} >= {"edit", "show", "deps", "check"}
    assert replies[2]["result"]["content"][0]["text"] == cli("deps", "refund")
    assert replies[3]["result"]["isError"]
    assert replies[4]["result"]["content"][0]["text"] == cli("show", "cancel")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("divide", "division by zero"),
        ("replace_at", "there is no element 5 in a list of 1"),
        ("grow", "violated ensures of grow result > 1"),
        ("deep", "recursion too deep"),
        ("endless", "did not finish within the step budget"),
        ("pay", "unexpected effect Pay(n=1)"),
    ],
)
def test_an_error_in_the_program_is_one_readable_line(tmp_path, name, expected):
    (tmp_path / "program.ifl").write_text("""
effect Pay(n: int) -> ok
fn divide() -> int { return 1 / 0 }
fn replace_at() -> [int] { var xs = [1]
  xs[5] = 1
  return xs }
fn grow() -> int ensures result > 1 { return 1 }
fn deep() -> int { return 1 + deep() }
fn endless() -> int { while true { } }
operation pay() can Pay { perform Pay(n: 1) { ok { } unknown { } } }
""")
    ask = build().parse_args
    assert guarded(ask(["-C", str(tmp_path), "call", name])) == (False, expected)
    steps = json.dumps([{"call": name, "args": {}}])
    ok, text = guarded(ask(["-C", str(tmp_path), "run", steps]))
    assert (ok, text.splitlines()[0]) == (False, f"step 1 {name}(): {expected}")


def test_a_seed_that_no_longer_fits_is_reported_and_not_a_traceback(tmp_path):
    source = "table T { n: int }\noperation store(n: int) -> ref T { return insert T { n: n } }\ninvariant small: all t in T: t.n < 9\n"
    (tmp_path / "program.json").write_text(json.dumps(parse_program(source)))
    (tmp_path / "explore.json").write_text('{"seed": [{"call": "store", "args": {"n": 1}}]}')
    ok, text = Project(tmp_path).edit("replace store\n  operation store(request: text, n: int) -> ref T { return insert T { n: n } }\n")
    assert not ok
    assert "FAILED seed of explore.json: step 1 store(n=1): there is no store(n)" in text


def test_a_scenario_cannot_break_an_invariant_and_repair_it_later(tmp_path):
    source = """
table T { n: int = 0 }
operation make() { insert T {} }
operation bump(t: ref T, amount: int) { t.n += amount }
invariant never_negative: all t in T: t.n >= 0
"""
    steps = [
        {"call": "make", "args": {}},
        {"call": "bump", "args": {"t": "T-1", "amount": -5}, "expect": {"T-1.n": -5}},
        {"call": "bump", "args": {"t": "T-1", "amount": 5}},
    ]
    (tmp_path / "program.json").write_text(json.dumps(parse_program(source)))
    (tmp_path / "tests.json").write_text(json.dumps([{"name": "minus", "steps": steps}]))
    project = Project(tmp_path)
    ok, text = project.check()
    assert not ok
    assert "FAILED test 'minus': step 2 bump(t=T-1, amount=-5): violated never_negative" in text
    assert not project.release()[0]


def test_a_failure_in_an_invariant_is_not_the_expected_refusal(tmp_path):
    source = """
table T { n: int }
operation store(n: int) { insert T { n: n } }
fn fine(n: int) -> bool {
  require n >= 0 else negative
  return true
}
invariant nonnegative: all t in T: fine(t.n)
"""
    steps = [{"call": "store", "args": {"n": -5}, "fails": "negative"}]
    (tmp_path / "program.json").write_text(json.dumps(parse_program(source)))
    (tmp_path / "tests.json").write_text(json.dumps([{"name": "refusal", "steps": steps}]))
    project = Project(tmp_path)
    ok, text = project.check()
    assert not ok
    assert "FAILED test 'refusal': step 1 store(n=-5): violated nonnegative" in text
    assert "could not be evaluated: Fail: negative" in text
    assert not project.release()[0]
