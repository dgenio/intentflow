import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from arena.rivals.cells.lang import CellError, compile_cells, build, load, parse_cells, print_cells, read
from arena.rivals.cells.tool import apply, context, edit, main, uses
from ifl.project import check_app
from ifl.values import encode
from ifl.world import Bounds, Crash, Fail, Script, explore, run_call, run_scenario

LANG = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent
PAYMENTS = HERE / "payments"
SOURCE = (PAYMENTS / "program.cells").read_text()
CONFIG = json.loads((PAYMENTS / "explore.json").read_text())


@pytest.fixture
def project(tmp_path):
    shutil.copytree(PAYMENTS, tmp_path / "p")
    return tmp_path / "p"


def changed(edits, source=SOURCE):
    return apply(parse_cells(source), edits)


def search(cells, depth=4):
    return explore(build(compile_cells(cells)), CONFIG["seed"], CONFIG["samples"], Bounds(depth=depth))


def call(source, name, **args):
    app = build(compile_cells(parse_cells(source)))
    params = app.functions[name][0]
    given = {k: app.schema.decode(params[k], v) for k, v in args.items()}
    return encode(run_call(app, app.empty_state(), name, given, Script([])))


# -- the port


def reference(name):
    from ifl.host import compile_program
    from ifl.syntax import parse_program

    return compile_program(parse_program((LANG / "arena" / name / "program.ifl").read_text()))[0]


@pytest.mark.parametrize("name, tests", [("payments", 7), ("inventory", 5)])
def test_the_ports_pass_at_the_given_bounds_with_the_states_and_calls_of_the_originals(name, tests):
    ok, report = check_app(load(HERE / name), HERE / name)
    assert ok, report
    assert f"{tests} of {tests}" in report
    assert report == check_app(reference(name), LANG / "arena" / name)[1]


@pytest.mark.parametrize("name", ["payments", "inventory"])
def test_the_shared_files_are_unchanged(name):
    for file in ("tests.json", "explore.json"):
        assert (HERE / name / file).read_text() == (LANG / "arena" / name / file).read_text()


class Busy(Script):
    """A script in which another call may run while the first effect is under way."""

    def __init__(self, app, outcomes, meanwhile):
        super().__init__(outcomes)
        self.app, self.meanwhile = app, meanwhile

    def effect(self, world, effect, args):
        said = super().effect(world, effect, args)
        if self.meanwhile:
            (other, given), self.meanwhile = self.meanwhile, None
            try:
                run_call(self.app, world.state, other, given, self)
            except Fail:
                pass
        return said


@pytest.mark.parametrize("name, no", [("payments", "declined"), ("inventory", "refused")])
def test_the_ports_behave_as_the_originals(name, no):
    original, port, rng, seen = reference(name), load(HERE / name), random.Random(5), set()
    seed = json.loads((HERE / name / "explore.json").read_text())["seed"]
    assert (port.tables, port.effects, port.flows) == (original.tables, original.effects, original.flows)
    assert port.invariants.keys() == original.invariants.keys()
    for kind in ("operations", "functions"):
        assert {n: p for n, (p, _) in getattr(port, kind).items()} == {n: p for n, (p, _) in getattr(original, kind).items()}

    def pick():
        call, (params, _) = rng.choice([*port.operations.items(), *port.functions.items()])
        values = {"int": [0, 2, 5, 9], "text": ["a@x", "b@x", "ann", " "]}
        return call, {k: rng.choice(values.get(t) or [f"{t[4:]}-1", f"{t[4:]}-2"]) for k, t in params.items()}

    def step(app, state, call, args, outcomes, meanwhile):
        try:
            return "returned", encode(run_call(app, state, call, args, Busy(app, outcomes, meanwhile)))
        except Fail as exc:
            return "failed", exc.code
        except Crash:
            return "crashed", None

    outcomes = ["ok", "ok", "ok", no, "unknown:applied", "unknown:lost", "crash:applied", "crash:lost"]
    for start in [[], seed] * 1000:
        states = [port.empty_state(), original.empty_state()]
        calls = [(x["call"], x["args"], x.get("effects", []), None) for x in start]
        calls += [(*pick(), rng.choices(outcomes, k=2), pick() if rng.random() < 0.5 else None) for _ in range(30)]
        for call in calls:
            got, wanted = [step(app, state, *call) for app, state in zip((port, original), states)]
            assert got == wanted, call
            assert states[0] == states[1], call
            seen.add(got if got[0] == "failed" else (call[0], got[0]))
    codes = {c.get("else", c.get("code")) for c in read(HERE / name).values()} - {None}
    assert seen >= {("failed", c) for c in codes} | {(n, "returned") for n in [*port.operations, *port.functions]}


# -- planted bugs

PLANTED = {
    "a payment can be captured twice": (
        "capture.10 need payment.status in [created, capturing] else bad_status",
        "charged_at_most_once",
    ),
    "the status is recorded after the charge": (
        "rename capture.30 capture.42\nflow Payment.status: created -> capturing | cancelled | captured | failed, capturing -> captured | failed",
        "charged_at_most_once|failed_means_not_charged",
    ),
    "a lost reply is taken for a refusal": ("capture.70 if paid == unknown: payment.status = failed", "failed_means_not_charged"),
    "a lost reply is taken for success": ("capture.70 if paid == unknown: payment.status = captured", "captured_means_charged"),
    "a wrong amount is charged": ("capture.40 paid = do charge(payment, amount: payment.amount + 1)", "charged_the_right_amount"),
    "refunds under way are not counted": (
        "fn refunded(payment: ref Payment) -> int = sum(r.amount for r in Refund where r.payment == payment and r.status == sent)",
        "refunds_within_payment|never_pays_out",
    ),
    "a payout is not checked against the balance": ("delete pay_out.20", "never_pays_out_more_than_it_took"),
    "the order is not looked up first": ("delete create_payment.30 create_payment.40", "one_payment_per_order"),
    "reconcile forgets to ask": (
        "reconcile.10 for p in Payment where p.status == capturing: p.status = failed",
        "failed_means_not_charged",
    ),
}


@pytest.mark.parametrize("name", PLANTED)
def test_planted_bugs_are_found(name):
    edits, expected = PLANTED[name]
    cells = changed(edits)
    report = search(cells)
    assert report.violation and any(part in report.violation for part in expected.split("|")), report.text()
    assert report.trace


# -- invalid programs

INVALID = {
    "an outcome without a cell": ("delete capture.70", "capture.40: charge can answer unknown"),
    "an effect whose outcome is dropped": ("pay_out.40 do transfer(payout: o, amount)", "keep the outcome"),
    "an effect inside an expression": ("pay_out.40 moved = transfer(o, amount)", "give it its own cell"),
    "a guard repeated after its answer may have changed": (
        "op toggle(customer: ref Customer)\ntoggle.10 if customer.blocked: customer.blocked = false\n"
        "toggle.20 if not customer.blocked: customer.blocked = true",
        "toggle.20: its guard reads Customer.blocked, as the guard of toggle.10 does, but toggle.10 may change that",
    ),
    "a guard repeated across an effect": (
        "capture.65 if payment.amount > 3: pass\ncapture.35 if payment.amount <= 3: pass",
        "capture.65: its guard reads Payment.amount, as the guard of capture.35 does, but capture.40 may change that",
    ),
    "a name used where its cell was skipped": (
        "refund.24 if amount > 5: fee = 1\nrefund.25 need amount > fee else too_small",
        "refund.25: > needs two numbers or two texts, not int and int?; it is none if nothing was found or its own cell was skipped",
    ),
    "a cell after the last return": ("refund.95 r.status = sent", "refund.95: can never run: refund.90"),
    "a result that only some paths give": ("refund.90 if amount > 1: return r", "refund: must end with a cell that always runs"),
    "a cell outside its loop": ("reconcile.35 each p: pass\nreconcile.32 pass", "reconcile.35: no loop over 'p' is running here"),
    "a loop with nothing in it": ("reconcile.40 for p in Payment", "reconcile.40: nothing runs in this loop"),
    "a cell of an op that does not exist": ("refnd.10 pass", "there is no op or fn 'refnd'; did you mean 'refund'?"),
    "a name set twice": ("refund.45 r = 1", "r already has a value"),
    "a misspelt field": ("cancel.20 payment.stats = cancelled", "did you mean 'status'?"),
    "a required field that inserts do not give": ("Payment.currency: text", "create_payment.60: insert into Payment needs currency"),
    "a deleted table": ("delete Refund", "refunded: unknown name 'Refund'"),
    "a wrong type": ("balance.40 return str(taken)", "`str(taken)` is text, but int is needed"),
    "a write in a fn": ("balance.5 insert Payout(amount: 1)", "balance.5: a fn only computes"),
}


@pytest.mark.parametrize("name", INVALID)
def test_invalid_changes_are_rejected(name, project):
    edits, message = INVALID[name]
    ok, text = edit(project, edits)
    assert not ok and text.startswith("nothing was changed")
    assert message in text
    assert (project / "program.cells").read_text() == SOURCE


UNREADABLE = {
    "capture.65 else: pass": "write a cell with `if not G:`",
    "capture.15 some = 1": "'some' is a reserved word and cannot be a name",
    "capture.15 require payment.amount > 1 else tiny": "no action starts with 'require'",
    "capture.40 paid = do charge(payment, payment.amount)": "arguments are named",
    "capture.40 paid = do charge(payment, amount: 1, amount: 2)": "the same name is given twice",
    "capture.15 if payment.amount > 5 { fail x }": "expected ':', found '{'",
    "capture.15 payment.amount": "is not an action",
    "capture.015 pass": "a cell number is like 10 or 12.5",
    "# only a comment": "a comment belongs to a cell",
    "enum Color: red, red": "listed twice",
    "delete nothing_here": "there is no cell 'nothing_here'",
    "rename Payment.amount status": "Payment.status",
    "Payment": "not a cell",
}


@pytest.mark.parametrize("line", UNREADABLE)
def test_unreadable_edits_say_what_is_wrong(line, project):
    ok, text = edit(project, f"cancel.30 pass\n{line}")
    assert not ok and UNREADABLE[line] in text
    assert (project / "program.cells").read_text() == SOURCE


def test_load_refuses_what_it_does_not_understand(project):
    for line in ("capture.70 pass", "hello", "refund.95 pass", "flow Payment.amount: a -> b", "flow Payment.nothing: a -> b"):
        (project / "program.cells").write_text(f"{SOURCE}{line}\n")
        with pytest.raises(CellError):
            load(project)


# -- the language

LANGUAGE = """
fn total(xs: [int]) -> int
total.10 var n = 0
total.20 for x in xs
total.30 each x: if x < 0: continue
total.40 each x: if x > 9: break
total.50 each x: n = n + x
total.60 return n
fn root(n: int) -> int
root.10 var x = 0
root.20 for k while (x + 1) * (x + 1) <= n: x = x + 1
root.30 return x
fn grid(n: int, m: int) -> [int]
grid.10 var out: [int] = []
grid.20 for i in range(0, n)
grid.30 each i: row = i * 10
grid.40 each i: for j in range(0, m)
grid.50 each j: if j % 2 == 0: v = row + j
grid.60 each j: if j % 2 == 0 and i > 0: out = out + [v]
grid.70 each i: out = out + [row + 9]
grid.80 return out
fn pick(a: [int], b: [int]) -> int
pick.10 x = a[0]
pick.20 if x: big = x > 5
pick.30 if big == true: y = x * 2
pick.40 if not x: z = b[0]
pick.50 if z: w = z + 1
pick.60 return y ?? w ?? -1
"""


def test_loops_vars_and_skipped_cells():
    assert call(LANGUAGE, "total", xs=[1, -5, 2, 10, 4]) == 3
    assert [call(LANGUAGE, "root", n=n) for n in (0, 3, 4, 17)] == [0, 1, 2, 4]
    assert call(LANGUAGE, "grid", n=2, m=3) == [9, 10, 12, 19]
    assert [call(LANGUAGE, "pick", a=a, b=b) for a, b in (([], []), ([3], []), ([7], []), ([], [4]))] == [-1, -1, 14, 5]


def test_an_outcome_implies_the_guard_of_its_effect():
    changed(
        "op tip(payment: ref Payment, extra: bool)\n"
        "tip.10 if extra: r = insert Refund(payment, amount: 1, reason: \"tip\")\n"
        "tip.20 if extra: back = do repay(refund: r, amount: 1)\n"
        "tip.30 if back == ok: r.status = sent\n"
        "tip.40 if back in [declined, unknown]: r.status = rejected\n"
    )


def test_a_guard_on_a_table_gives_no_right_to_a_name():
    with pytest.raises(CellError, match="refund.29.*int?"):
        compile_cells(changed("refund.28 if payment.amount > 5: fee = 1\nrefund.29 if payment.amount > 5: need fee > 0 else x"))


def test_a_var_found_present_may_change_inside_the_loop_that_follows():
    source = """fn f(xs: [int]) -> int
f.10 var best: int? = 1
f.20 if best: for x in xs: best = none
f.30 each x: y = best + 1
f.40 return 0"""
    with pytest.raises(CellError, match="f.30: .* does not work on int. and int"):
        compile_cells(parse_cells(source))
    compile_cells(parse_cells(source.replace("each x: y = best + 1", "if best: y = best + 1").replace("best = none", "pass")))


def test_the_order_of_lines_means_nothing():
    lines = [x for x in SOURCE.splitlines() if x]
    random.Random(3).shuffle(lines)
    app = build(compile_cells(parse_cells("\n".join(lines))))
    assert app.operations.keys() == load(PAYMENTS).operations.keys()
    for test in json.loads((PAYMENTS / "tests.json").read_text()):
        assert run_scenario(app, test) is None


def test_printing_and_parsing_are_inverses():
    for source in (SOURCE, LANGUAGE):
        cells = parse_cells(source)
        assert parse_cells(print_cells(cells)) == cells
    assert print_cells(read(PAYMENTS)) == SOURCE


# -- the tool


def test_rename_follows_meaning_not_spelling():
    cells = changed("rename Payment.amount total\nrename refund.amount back\nrename refund.r row\nrename charge take\nrename Payout Transfer")
    compile_cells(cells)
    text = print_cells(cells)
    assert "refund.40 row = insert Refund(payment, amount: back, reason)" in text
    assert "capture.40 paid = do take(payment, amount: payment.total)" in text
    assert "all c in take: c.amount == c.payment.total" in text
    assert "Transfer.amount: int" in text and "op pay_out(amount: int) -> ref Transfer" in text


def test_a_cell_can_be_moved_and_put_between_two_others():
    cells = changed("rename refund.30 refund.15\nrefund.12.5 need amount < 1000 else too_big")
    lines = [x.split()[0] for x in print_cells(cells).splitlines() if x.startswith("refund.")]
    assert lines == ["refund.10", "refund.12.5", "refund.15", "refund.20", *(f"refund.{n}" for n in range(40, 100, 10))]


def test_an_edit_that_breaks_a_rule_is_saved_and_reported(project):
    (project / "explore.json").write_text(json.dumps({**CONFIG, "bounds": {"depth": 2}}))
    ok, text = edit(project, "capture.70 if paid == unknown: payment.status = failed")
    assert not ok
    assert "replaced: capture.70 if paid == unknown: pass" in text and "VIOLATED failed_means_not_charged" in text
    ok, text = edit(project, "capture.70 if paid == unknown: pass")
    assert ok, text
    assert (project / "program.cells").read_text() == SOURCE


def test_questions():
    cells = read(PAYMENTS)
    assert [x.split()[0] for x in uses(cells, "capture.paid").splitlines()] == ["capture.40", "capture.50", "capture.60", "capture.70"]
    text = context(cells, "cancel")
    assert "flow Payment.status" in text and "invariant failed_means_not_charged" in text and "Refund" not in text


def test_the_command_line(project, capsys):
    assert main(["-C", str(project), "show", "cancel"]) == 0
    assert capsys.readouterr().out.count("\n") == 3
    assert main(["-C", str(project), "show", "cancle"]) == 1
    assert "did you mean cancel" in capsys.readouterr().out
    steps = json.dumps([{"call": "register", "args": {"email": "a@x"}}])
    assert main(["-C", str(project), "run", steps]) == 0
    assert 'Customer-1: {"email": "a@x", "blocked": false}' in capsys.readouterr().out
    command = [sys.executable, "-m", "arena.rivals.cells.tool", "-C", str(project), "edit"]
    done = subprocess.run(command, input="cancel.30 payment.order = 5", cwd=LANG, capture_output=True, text=True)
    assert done.returncode == 1
    assert "cancel.30: `5` is int, but text is needed" in done.stdout
