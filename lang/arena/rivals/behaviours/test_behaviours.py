"""The port behaves like the original, planted bugs are found, and programs whose
rules do not fit together are refused."""

import json
import random
import re
import shutil
import sys
from pathlib import Path

import pytest

LANG = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(LANG))

from ifl.host import compile_program
from ifl.project import check_app
from ifl.syntax import parse_program
from ifl.world import Bounds, explore, run_scenario

from arena.rivals.behaviours.lang import (
    FILE,
    ProgramProblem,
    compile_source,
    load,
    read,
)
from arena.rivals.behaviours.tool import build, execute

HERE = Path(__file__).parent
PORT = HERE / "payments"
SOURCE = (PORT / FILE).read_text()
CONFIG = json.loads((PORT / "explore.json").read_text())
START = [
    {"call": "register", "args": {"email": "a@x"}},
    {"call": "create_payment", "args": {"customer": "Customer-1", "order": "o1", "amount": 50}},
]


def tool(root, *argv, stdin=""):
    return execute(build().parse_args(["-C", str(root), *argv]), stdin)


@pytest.fixture
def project(tmp_path):
    shutil.copytree(PORT, tmp_path / "p")
    config = {**CONFIG, "bounds": {"depth": 2}}
    (tmp_path / "p" / "explore.json").write_text(json.dumps(config))
    return tmp_path / "p"


def look(source, depth=3):
    return explore(compile_source(source)[0], CONFIG["seed"], CONFIG["samples"], Bounds(depth=depth))


def replaced(old, new):
    assert SOURCE.count(old) == 1, old
    return SOURCE.replace(old, new)


# -- the port


@pytest.mark.parametrize("name", ["payments", "inventory"])
def test_the_ports_pass_at_the_given_bounds(name):
    ok, report = check_app(load(HERE / name), HERE / name)
    assert ok, report


@pytest.mark.parametrize("name", ["payments", "inventory"])
def test_the_ports_reach_the_same_states_as_the_originals(name):
    original, _ = compile_program(parse_program((LANG / "arena" / name / "program.ifl").read_text()))
    ours, config = load(HERE / name), json.loads((HERE / name / "explore.json").read_text())
    assert (ours.tables, ours.effects, ours.flows) == (original.tables, original.effects, original.flows)
    for kind in ("operations", "functions"):
        assert {n: p for n, (p, _) in getattr(ours, kind).items()} == {n: p for n, (p, _) in getattr(original, kind).items()}
    a, b = (explore(app, config["seed"], config["samples"], Bounds(depth=2)) for app in (original, ours))
    assert (a.states, a.calls) == (b.states, b.calls)


def test_the_guide_compiles():
    first, second = re.findall(r"```\n(.*?)```", (HERE / "guide.md").read_text(), re.DOTALL)
    app = compile_source("table Payment { amount: int }\noperation pay()\nrule p on pay add Payment { amount: 1 }\n" + first + second)[0]
    steps = [{"call": "longest", "args": {"xs": ["a", "bbb", "cc"], "best": ""}, "returns": "bbb"}]
    steps += [{"call": "pay", "args": {}}, {"call": "refund", "args": {"payment": "Payment-1", "amount": 2}, "fails": "too_much"}]
    assert run_scenario(app, {"steps": steps}) is None


def test_the_order_of_declarations_means_nothing():
    parts = [SOURCE[d.start : d.end] for d in read(SOURCE)]
    before = look(SOURCE, depth=2)
    for seed in range(3):
        random.Random(seed).shuffle(parts)
        after = look("\n\n".join(parts), depth=2)
        assert (after.states, after.calls, after.violation) == (before.states, before.calls, None)


# -- planted bugs

PLANTED = {
    "a payment can be captured twice": (
        "on cancel, capture if payment.status != created",
        "on cancel, capture if payment.status not in [created, capturing]",
        "charged_at_most_once|flow",
    ),
    "a lost response is taken for a refusal": (
        "rule response_lost on charge unknown, repay",
        "rule given_up on charge unknown set payment.status = failed\nrule response_lost on repay",
        "failed_means_not_charged",
    ),
    "a lost response is taken for success": (
        "rule response_lost on charge unknown, repay",
        "rule hoped on charge unknown set payment.status = captured\nrule response_lost on repay",
        "captured_means_charged",
    ),
    "a wrong amount": ("charge(payment: p, amount: p.amount)", "charge(payment: p, amount: p.amount + 1)", "charged_the_right_amount"),
    "refunds under way are not counted": ("r.payment == payment and r.status != rejected", "r.payment == payment and r.status == sent", "refund|never"),
    "no limit on refunds": (
        "rule within_payment on refund if amount > refundable(payment) refuse too_much\n",
        "",
        "refunds_within_payment|never",
    ),
    "a second payment for one order": ("  stop with p\n", "  if p.status != created\n  stop with p\n", "one_payment_per_order"),
    "reconcile does not ask": ("if any(c in charge where c.payment == p) then captured else failed", "failed", "failed_means_not_charged"),
}


@pytest.mark.parametrize("name", PLANTED)
def test_planted_bugs_are_found(name):
    old, new, expected = PLANTED[name]
    report = look(replaced(old, new), depth=4)
    assert report.violation and re.search(expected, report.violation), report.text()
    assert "after" in report.detail or "by" in report.detail  # names the rules involved


def test_an_override_that_forgets_to_say_so_is_found():
    """Two rules that give one field two values are stopped, not resolved."""
    late = "rule start_late on capture if payment.amount > 4 set payment.status = cancelled\n"
    app, woven = compile_source(SOURCE + late)
    assert any("start_capture and start_late may both set Payment.status" in n or "start_late and start_capture" in n for n in woven.notes)
    report = explore(app, CONFIG["seed"], CONFIG["samples"], Bounds(depth=2))
    assert report.violation == "contradiction" and "start_late" in report.detail and "start_capture" in report.detail
    said = compile_source(SOURCE + late.replace("set", "instead of start_capture set"))[0]
    assert explore(said, CONFIG["seed"], CONFIG["samples"], Bounds(depth=2)).violation is None


# -- programs that are refused

REFUSED = {
    "refusals without an order": ("rule limit on refund if amount > balance() / 2 refuse limit", "limit: it could end refund.*within_payment.*after"),
    "a certain contradiction": ("rule skip on capture set payment.status = captured", "skip: contradicts start_capture"),
    "two effects without an order": ("rule twice on Payment.status = capturing as x perform charge(payment: x, amount: 1)", "both perform effects.*after"),
    "an event that never happens": ("rule gone on new Payment as p if p.amount > 9 nothing\nrule never on Payment.status = created as p nothing\nrule x on Customer.email = \"a\" as c nothing\ntable T { a: int }\nrule y on new T as t nothing", "y: never applies.*new T"),
    "an outcome nobody handles": ("effect mail(to: text) -> ok | bounced\nrule greet on block perform mail(to: customer.email)", "mail: no rule says what follows `mail ok`"),
    "refusing after an effect": ("rule late on charge declined refuse card_declined", "late: .refuse. does not work on .charge declined.*use|report an error with .fail."),
    "refusing a state that an effect can cause": ("rule late on Payment.status = captured as p if p.amount > 9 refuse big", "late: it could refuse what follows `charge ok`"),
    "two refusals of one row": ("rule tiny on new Refund as r if r.amount < 2 refuse tiny", "tiny: it could end refund.*refund_within_balance"),
    "an unknown field, with a hint": ("rule typo on charge ok set payment.sttus = failed", "typo.*did you mean 'status'"),
    "a value of the wrong type": ("rule wrong on block set customer.blocked = 3", "wrong.*`3` is int, but bool is needed"),
    "replacing a rule elsewhere": ("rule odd on cancel instead of start_capture nothing", "odd: cannot apply instead of start_capture"),
    "replacing in a circle": ("rule a on block instead of b nothing\nrule b on block instead of a nothing", "circle"),
    "an order that means nothing": ("rule a on block after block_customer nothing", "no order with block_customer is needed"),
    "an operation that does nothing": ("operation wait(payment: ref Payment)", "wait: nothing happens"),
    "an operation without an answer": ("operation ask(payment: ref Payment) -> int\nrule a on ask if payment.amount > 1 return 1", "ask: exactly one rule must always `return` int"),
    "a lost update": ("rule add_up on charge ok set payment.amount = payment.amount + 1", r"add_up: write `\+=`"),
    "reading a row before it exists": ("operation o()\nrule a on o add c = Customer { email: \"x\" } add d = Customer { email: c.email }", "only being added"),
    "a clause that does not exist": ("rule a on block unless customer.blocked nothing", "expected on, if, .*found 'unless customer'"),
    "a field given twice": ("operation o()\nrule a on o add Customer { email: \"x\", email: \"y\" }", "'email' is given twice"),
    "a name used twice": ("rule charge_worked on charge ok nothing", "charge_worked is declared twice"),
}  # fmt: skip


@pytest.mark.parametrize("name", REFUSED)
def test_invalid_programs_are_refused_with_a_useful_message(name):
    text, message = REFUSED[name]
    with pytest.raises(ProgramProblem) as caught:
        compile_source(SOURCE + "\n" + text)
    assert re.search(message, re.sub(r" \(line \d+\)", "", str(caught.value))), caught.value


# -- how rules combine


def run(source, *steps):
    app = compile_source(source)[0]
    assert run_scenario(app, {"steps": [*START, *steps]}, check=True) is None


def test_a_rule_on_a_state_applies_however_the_state_came_about():
    source = replaced("  blocked: bool = false\n", "  blocked: bool = false\n  points: int = 0\n")
    source += "rule points on Payment.status = captured as p set p.customer.points += p.amount / 10\n"
    capture = {"call": "capture", "args": {"payment": "Payment-1"}}
    run(source, {**capture, "effects": ["ok"], "expect": {"Customer-1.points": 5}})
    lost = {**capture, "effects": ["unknown:applied"], "expect": {"Customer-1.points": 0}}
    run(source, lost, {"call": "reconcile", "args": {}, "expect": {"Customer-1.points": 5}})


def test_amounts_added_at_once_add_up():
    source = SOURCE + "rule both on block for p in Payment where p.customer == customer set p.amount += 1\n"
    source += "rule more on block for p in Payment set p.amount += 10\nrule on_change on Payment.amount as p nothing\n"
    run(source, {"call": "block", "args": {"customer": "Customer-1"}, "expect": {"Payment-1.amount": 61}})


def test_an_exception_to_a_refusal():
    source = SOURCE + "rule small_is_fine on capture if payment.amount <= 50 instead of blocked_cannot_pay nothing\n"
    block = {"call": "block", "args": {"customer": "Customer-1"}}
    run(source, block, {"call": "capture", "args": {"payment": "Payment-1"}, "effects": ["ok"]})


def test_effects_in_one_moment_follow_the_stated_order():
    mail = "effect mail(to: text) -> ok\nrule mailed on mail ok, mail unknown nothing\n"
    mail += "rule notify on Payment.status = capturing as p {} charge_payment perform mail(to: p.customer.email)\n"
    for word, applied in (("before", 0), ("after", 1)):
        app = compile_source(SOURCE + mail.format(word))[0]
        crash = {"call": "capture", "args": {"payment": "Payment-1"}, "effects": ["ok"] * applied + ["crash:lost"]}
        assert run_scenario(app, {"steps": [*START, {**crash, "applied": {"charge": applied}}]}) is None


def test_a_refusal_of_a_state_guards_operations_added_later():
    source = SOURCE + "operation rest(payment: ref Payment)\n"
    source += 'rule give_rest on rest add Refund { payment: payment, amount: refundable(payment), reason: "" }\n'
    capture = {"call": "capture", "args": {"payment": "Payment-1"}, "effects": ["ok"]}
    out = {"call": "pay_out", "args": {"amount": 30}, "effects": ["ok"]}
    run(source, capture, out, {"call": "rest", "args": {"payment": "Payment-1"}, "fails": "low_balance", "applied": {"repay": 0}})


def test_an_error_about_an_effect_undoes_nothing():
    source = SOURCE + "rule tell on charge declined fail card_declined\n"
    step = {"call": "capture", "args": {"payment": "Payment-1"}, "effects": ["declined"], "fails": "card_declined"}
    run(source, {**step, "expect": {"Payment-1.status": "failed"}})


# -- the tool


def test_edit_is_all_or_nothing_and_can_be_undone(project):
    text = (project / FILE).read_text()
    with pytest.raises(ProgramProblem, match="sttus"):
        tool(project, "edit", stdin="rule fine on block nothing\nrule bad on charge ok set payment.sttus = failed")
    assert (project / FILE).read_text() == text
    ok, report = tool(project, "edit", stdin="drop start_capture\nrule begin on capture\n  set payment.status = capturing")
    assert ok and "capture now involves: begin" in report
    assert "start_capture" not in (project / FILE).read_text()
    tool(project, "undo")
    assert (project / FILE).read_text() == text


def test_edit_replaces_in_place_and_reports_failures(project):
    ok, report = tool(project, "edit", stdin="rule charge_worked on charge ok nothing")
    assert not ok and "FAILED test" in report and "undo" in report
    assert SOURCE.replace(" set payment.status = captured\n", " nothing\n", 1) == (project / FILE).read_text()


def test_an_edit_can_mend_a_broken_file(project):
    (project / FILE).write_text(SOURCE.replace("set payment.status = captured", "set payment.sttus = captured"))
    assert tool(project, "edit", stdin="rule charge_worked on charge ok set payment.status = captured")[0]


def test_invariants_and_flows_are_guarded(project):
    with pytest.raises(ProgramProblem, match="--change-invariants"):
        tool(project, "edit", stdin="drop one_payment_per_order")
    assert tool(project, "edit", "--change-invariants", stdin="drop one_payment_per_order")[0]


def test_show_an_operation_gathers_every_rule_that_takes_part(project):
    text = tool(project, "show", "refund")[1]
    order = ["amount_is_positive", "within_payment", "open_refund", "send_refund", "refund_within_balance", "refund_worked", "response_lost"]
    places = [text.index(f"rule {name}") for name in order]
    assert places == sorted(places) and "fact balance" in text and "refunds_within_payment" in text


def test_run_tells_which_rules_applied(project):
    steps = [*START, {"call": "capture", "args": {"payment": "Payment-1"}, "effects": ["ok"]}, {"call": "balance", "args": {}}]
    ok, text = tool(project, "run", json.dumps(steps))
    assert ok and "rules: start_capture, charge_payment, charge_worked" in text and "balance() returns 50" in text
