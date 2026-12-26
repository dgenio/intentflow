import json
import random
import re
import shutil
from pathlib import Path

import pytest

from arena.rivals.goals.lang import SpecError, load
from arena.rivals.goals.search import FOUND, Engine, implement, replace
from arena.rivals.goals.tool import changed, run
from ifl.host import compile_program
from ifl.syntax import parse_program
from ifl.values import encode
from ifl.world import Bounds, Crash, Fail, Script, explore, run_call

HERE = Path(__file__).parent
ARENA = HERE.parents[1]
SPEC = (HERE / "payments" / "program.goals").read_text()


def project(directory, name="payments", depth=3):
    """A copy of a program that is explored less deeply, to save time."""
    shutil.copytree(HERE / name, directory, ignore=shutil.ignore_patterns(FOUND))
    config = json.loads((directory / "explore.json").read_text())
    (directory / "explore.json").write_text(json.dumps({**config, "bounds": {"depth": depth}}))
    return directory


@pytest.fixture(scope="module")
def solved(tmp_path_factory):
    directory = project(tmp_path_factory.mktemp("solved") / "p")
    implement(directory)
    return directory


@pytest.fixture
def p(solved, tmp_path):
    shutil.copytree(solved, tmp_path / "p")
    return tmp_path / "p"


def tool(directory, *argv, stdin=""):
    return run(["-C", str(directory), *argv], stdin)


def operation(name, **swap):
    """The text of an operation, with parts replaced."""
    text = SPEC[SPEC.index(f"operation {name}(") :]
    text = text[: text.index("\n}") + 3]
    for old, new in swap.pop("change", {}).items():
        assert old in text
        text = text.replace(old, new)
    return text


# -- the ports


@pytest.mark.parametrize("name", ["payments", "inventory"])
def test_the_port_passes_at_the_given_bounds(name):
    ok, report = tool(HERE / name, "check")
    assert ok and re.search(r"tests: (\d) of \1 pass", report) and "no violation" in report
    for file in ("tests.json", "explore.json"):
        assert (HERE / name / file).read_text() == (ARENA / name / file).read_text()


START = {
    "payments": [("register", ["a@x"]), ("create_payment", ["Customer-1", "o1", 9]), ("capture", ["Payment-1"])],
    "inventory": [
        *[("add_product", ["s1", 10]), ("restock", ["Product-1", 9]), ("receive", ["Purchase-1"])],
        *[("open_order", ["ann"]), ("add_line", ["Order-1", "Product-1", 3]), ("confirm", ["Order-1"])],
    ],
}


@pytest.mark.parametrize("name, no", [("payments", "declined"), ("inventory", "refused")])
def test_what_was_found_behaves_as_the_reference_program(tmp_path, name, no):
    apps = [load(project(tmp_path / "p", name)), compile_program(parse_program((ARENA / name / "program.ifl").read_text()))[0]]
    operations, functions = apps[1].operations, apps[1].functions
    assert set(apps[0].operations) == set(operations) and set(apps[0].functions) >= set(functions)
    values = {"text": ["a@x", "b@x", "o1"], "int": [0, 2, 5]}
    pick, worked = random.Random(7), dict.fromkeys(operations, 0)

    def compare(states, op, args, events=()):
        results = []
        for app, state in zip(apps, states, strict=True):
            try:
                results.append(encode(run_call(app, state, op, dict(args), Script(list(events)))))
                worked[op] = worked.get(op, 0) + 1
            except (Fail, Crash) as exc:
                results.append(repr(exc))
        assert results[0] == results[1], (op, args, events)
        assert encode(states[0]) == encode(states[1]), (op, args, events)

    for _ in range(300):
        states = [app.empty_state() for app in apps]
        for op, given in START[name]:
            compare(states, op, dict(zip(operations[op][0], given, strict=True)), ["ok"] * (op in ("capture", "restock")))
        for op in pick.choices([*operations, *functions], k=15):
            params = {**operations, **functions}[op][0]
            domains = {n: list(states[1]["t"][t[4:]]) if t.startswith("ref ") else values[t] for n, t in params.items()}
            if all(domains.values()):
                events = [pick.choice(["ok", "ok", no, "unknown:applied", "unknown:lost", "crash:applied", "crash:lost"])]
                compare(states, op, {n: pick.choice(d) for n, d in domains.items()}, events)
    assert min(worked.values()) >= 20, worked


# -- what the search finds out by itself


def test_recording_the_intent_first_is_discovered(solved):
    assert "capturing" not in operation("capture")
    ok, body = tool(solved, "found", "capture")
    assert ok and body.index("payment.status = capturing") < body.index("perform charge")


def test_the_explorer_rules_out_charging_first(tmp_path):
    guide = (HERE / "guide.md").read_text().split("```")[1]
    start = """
operation start(order: text, amount: int) -> ref Payment {
  after: result.order == order and result.amount == amount
}
"""
    (tmp_path / "program.goals").write_text(guide + start)
    (tmp_path / "explore.json").write_text('{"samples": {"order": ["o1"], "amount": [5]}}')
    ok, text = tool(tmp_path, "why", "pay")
    assert ok and "payment.status is paying" in text
    assert "2. pay(payment=Payment-1) -> ok, meanwhile pay(payment=Payment-1); ok" in text
    assert "breaks invariant charged_once" in text


def test_a_guard_against_overlapping_operations_is_discovered(tmp_path):
    ok, body = tool(project(tmp_path / "i", "inventory"), "found", "ship")
    assert ok and re.search(r"ok \{\s+if order.status == shipping \{\s+order.status = shipped\s+for l in Line", body)


# -- planted bugs

WRONG_CHOICES = {
    "charges before recording it": ("capture, before charge", "payment.status", None, "flow Payment.status"),
    "records success too early": ("capture, before charge", "payment.status", "captured", "flow Payment.status"),
    "guesses that a lost charge failed": (
        "capture, after charge unknown",
        "payment.status",
        "failed",
        "failed_means_not_charged",
    ),
    "guesses that a lost charge worked": (
        "capture, after charge unknown",
        "payment.status",
        "captured",
        "captured_means_charged",
    ),
    "forgets the answer": ("refund, after repay ok", "result.status", None, "refund, after ok: result.status == sent"),
    "settles everything as failed": ("reconcile, at the start", "p.status", "failed", "failed_means_not_charged"),
    "creates a second payment": ("create_payment, at the start", "result", "new", "one_payment_per_order"),
}


@pytest.mark.parametrize("bug", WRONG_CHOICES)
def test_a_bug_planted_in_the_implementation_is_found(p, bug):
    where, what, option, breaks = WRONG_CHOICES[bug]
    found = implement(p)
    slot = next(i for i, s in enumerate(found.lang.slots) if (s.where, s.what) == (where, what))
    found.pick[slot] = found.lang.slots[slot].options.index(option)
    config = json.loads((p / "explore.json").read_text())
    app = found.lang.app(found.option)
    problem = explore(app, config["seed"], config["samples"], Bounds(depth=4))
    assert breaks in str(problem)


WRONG_SPECIFICATIONS = {
    "refunds more than was paid": (
        operation("refund", change={"  refuse too_much when amount > refundable(payment)\n": ""}),
        "expected failure 'too_much'",
    ),
    "forgets refunds under way": (
        "fn refunded(payment: ref Payment) -> int =\n  sum(r.amount for r in Refund where r.payment == payment and r.status == sent)\n",
        "meanwhile",
    ),
    "charges the wrong amount": (
        operation("capture", change={"amount: payment.amount": "amount: payment.amount + 1"}),
        "invariant charged_the_right_amount",
    ),
    "captures twice": (
        operation("capture", change={"payment.status != created": "payment.status in [failed, cancelled]"}),
        "unexpected effect charge(payment=Payment-1, amount=50)",
    ),
    "calls a lost charge failed": (
        operation("capture", change={"after declined:": "after unknown: payment.status == failed\n  after declined:"}),
        "capture, after unknown: payment.status == failed",
    ),
    "cancels what was charged": (
        operation("cancel", change={"payment.status != created": "payment.status not in [created, capturing]"}),
        "capture(payment=Payment-1) -> ok, meanwhile cancel(payment=Payment-1)",
    ),
    "sends a refund again without recording it": (
        """operation again(refund: ref Refund) {
  refuse bad_status when refund.status != rejected
  perform repay(refund: refund, amount: refund.amount)
}""",
        "again(refund=Refund-1)",
    ),
}


@pytest.mark.parametrize("bug", WRONG_SPECIFICATIONS)
def test_a_bug_planted_in_the_specification_is_found(p, bug):
    text, expected = WRONG_SPECIFICATIONS[bug]
    ok, report = tool(p, "put", stdin=text)
    assert not ok and report.startswith("NOT IMPLEMENTED") and "Nothing was changed." in report
    assert expected in report
    assert (p / "program.goals").read_text() == SPEC


# -- invalid changes

INVALID = {
    "misspelled field": (operation("cancel", change={"after: payment.status": "after: payment.state"}), "did you mean 'status'"),
    "wrong type": ("operation x(payment: ref Payment) {\n  after: payment.amount == cancelled\n}", r"x \(line \d+\)"),
    "unknown effect": ("operation x(payment: ref Payment) {\n  perform chargee(payment: payment)\n}", "did you mean 'charge'"),
    "unknown outcome": (operation("capture", change={"after ok": "after okay"}), "which can end in declined, ok, unknown"),
    "outcome without an effect": (operation("cancel", change={"after:": "after ok:"}), "performs no effect"),
    "a step": ("operation x(payment: ref Payment) {\n  payment.status = failed\n}", "expected refuse, perform, after or change"),
    "a let": ("operation x() {\n  let y = 1\n}", "say what must hold, not how"),
    "says nothing": ("operation x(amount: int) {\n  refuse bad when amount < 0\n}", "says nothing about what it does"),
    "result not described": ("operation x() -> int {\n  perform charge()\n}", "must say what `result` is"),
    "before in a refusal": (
        "operation x() {\n  refuse bad when before(balance()) > 1\n  after: true\n}",
        "only makes sense in an `after`",
    ),
    "an open decision": ("fn x() -> int = ?later", "not with `\\?`"),
    "function with statements": ("fn x() -> int {\n  return 1\n}", "a fn is one expression"),
    "change without a field": (
        "operation x(payment: ref Payment) {\n  after: true\n  change payment\n}",
        "name a field of a row",
    ),
    "unknown declaration": ("class X { }", "expected enum, record, table"),
    "the same effect twice": (
        "operation x(p: ref Payment) {\n  perform charge(payment: p, amount: 1)\n  perform charge(payment: p, amount: 1)\n}",
        "performs charge twice",
    ),
}


@pytest.mark.parametrize("mistake", INVALID)
def test_an_invalid_change_is_rejected(p, mistake):
    text, expected = INVALID[mistake]
    before = (p / FOUND).read_text()
    ok, report = tool(p, "put", stdin=text)
    assert not ok and re.search(expected, report) and report.endswith("Nothing was changed."), report
    assert (p / "program.goals").read_text() == SPEC and (p / FOUND).read_text() == before


def test_an_invalid_program_does_not_load(p):
    (p / "program.goals").write_text(SPEC.replace("payment.status == cancelled", "payment.status == gone"))
    with pytest.raises(SpecError, match=r"cancel \(line \d+\).*gone"):
        load(p)


# -- the search


def test_a_test_outside_the_samples_can_conflict_with_an_invariant(tmp_path: Path) -> None:
    text = """table Product { stock: int }
operation add(stock: int) -> ref Product {
  after: result.stock == stock
}
"""
    (tmp_path / "program.goals").write_text(text)
    (tmp_path / "explore.json").write_text('{"samples": {"add.stock": [1]}}')
    steps = [{"call": "add", "args": {"stock": -1}, "returns": "Product-1"}]
    (tmp_path / "tests.json").write_text(json.dumps([{"name": "negative stock", "steps": steps}]))
    ok, report = tool(tmp_path, "put", stdin="invariant nonnegative: all p in Product: p.stock >= 0")
    assert not ok and report.startswith("NOT IMPLEMENTED"), report
    assert "test 'negative stock'" in report and "violated nonnegative" in report


def test_the_result_does_not_depend_on_how_it_was_found(p):
    known = implement(p).bodies()
    for text in (operation("cancel", change={"payment.status != created": "false"}), "operation x() {\n  after: false\n}"):
        assert not tool(p, "put", stdin=text)[0]
    (p / FOUND).unlink()
    assert implement(p).bodies() == known
    detour = "operation unblock(customer: ref Customer) {\n  after: not customer.blocked\n}"
    assert tool(p, "put", stdin=detour)[0] and "customer.blocked = false" in tool(p, "found", "unblock")[1]
    assert tool(p, "remove", "unblock")[0]
    assert implement(p).bodies() == known and (p / "program.goals").read_text() == SPEC


def test_the_record_is_used_and_cannot_be_edited(p, monkeypatch):
    known = implement(p).bodies()
    record = json.loads((p / FOUND).read_text())
    record["pick"] = [None if option == "capturing" else option for option in record["pick"]]
    replace(p / FOUND, json.dumps(record))
    assert implement(p).bodies() == known
    monkeypatch.setattr(Engine, "hunt", None)
    assert implement(p).note == "on record"


def test_a_search_that_runs_out_of_time_has_no_result(p):
    (p / FOUND).unlink()
    with pytest.raises(SpecError, match="NOT IMPLEMENTED: the search stopped after 0 s"):
        load(p, seconds=0.01)
    ok, report = tool(p, "--seconds", "0.01", "put", stdin=operation("cancel", change={"cancelled": "failed"}))
    assert not ok and "NOT IMPLEMENTED: the search stopped" in report
    assert not (p / FOUND).exists() and (p / "program.goals").read_text() == SPEC


def test_a_point_that_no_run_reaches_is_not_implemented(p):
    text = operation(
        "cancel", change={"operation cancel": "operation expire", "payment.status != created": "payment.amount != 99"}
    )
    ok, report = tool(p, "put", stdin=text)
    assert not ok and "no run within the bounds gets to these points" in report and "expire, at the start" in report


def test_an_effect_that_waits_for_approval(p):
    text = """enum TransferStatus { waiting, sending, sent, rejected }
table Refund {
  payment: ref Payment
  amount: int
  reason: text
  status: TransferStatus = sending
  flow status: waiting -> sending | rejected, sending -> sent | rejected
}
operation approve(refund: ref Refund) {
  refuse bad_status when refund.status != waiting
  perform repay(refund: refund, amount: refund.amount)
  after ok: refund.status == sent
  after declined: refund.status == rejected
}
invariant approved_first: all r in Refund where r.status == waiting: not any(c in repay where c.refund == r)
"""
    text += operation(
        "refund",
        change={
            "amount: amount)": "amount: amount) when amount < 100",
            "  after ok:": "  after: amount >= 100 implies result.status == waiting\n  after ok:",
        },
    )
    config = json.loads((p / "explore.json").read_text())
    config["seed"][1]["args"]["amount"], config["samples"]["amount"] = 500, [3, 200]
    (p / "explore.json").write_text(json.dumps(config))
    ok, report = tool(p, "put", stdin=text)
    assert ok, report
    assert "status: if amount >= 100 then waiting else sending" in tool(p, "found", "refund")[1]
    assert re.search(r"refund.status = sending\s+perform repay", tool(p, "found", "approve")[1])


def test_a_result_about_what_was_there_before(p):
    text = """operation cancel_all(customer: ref Customer) -> int {
  after: all p in Payment where p.customer == customer and before(p.status) == created: p.status == cancelled
  after: result == before(count(p in Payment where p.customer == customer and p.status == created))
}"""
    ok, report = tool(p, "put", stdin=text)
    assert ok and "return was_1" in report


def test_what_a_specification_leaves_open_is_pointed_out(p):
    text = """operation refund_all(payment: ref Payment) -> ref Refund {
  refuse none_left when refundable(payment) <= 0
  refuse low_balance when refundable(payment) > balance()
  perform repay(refund: result)
  after: result.payment == payment
  after ok: result.status == sent
  after declined: result.status == rejected
}"""
    ok, report = tool(p, "put", stdin=text)
    assert ok and "refund_all, performing repay: repay.amount is refundable(payment), a GUESS" in report
    assert "refund_all, new Refund: Refund.reason is payment.order, a GUESS" in report
    assert "capture, after charge" not in report


def test_a_conflict_shows_the_values_that_differ(p):
    text = """operation refund_all(payment: ref Payment) -> ref Refund {
  refuse none_left when refundable(payment) <= 0
  after: result.payment == payment and result.amount == refundable(payment)
}"""
    ok, report = tool(p, "put", stdin=text)
    assert not ok and "(result.amount is 2, refundable(payment) is 0)" in report


def test_a_conflict_names_the_change_that_a_flow_does_not_allow(p):
    text = """enum PaymentStatus { created, capturing, captured, failed, cancelled, disputed }
operation dispute(payment: ref Payment) {
  refuse bad_status when payment.status != captured
  after: payment.status == disputed
}"""
    ok, report = tool(p, "put", stdin=text)
    assert not ok and "flow Payment.status: no change from captured to disputed" in report
    assert "dispute: payment.status" in report


def test_tools(p):
    assert tool(p, "show", "cancel")[1] == operation("cancel").rstrip()
    assert changed(SPEC, operation("cancel"), []) == SPEC
    with pytest.raises(SpecError, match="did you mean 'capture'"):
        tool(p, "show", "captur")
    steps = [{"call": "register", "args": {"email": "a@x"}, "returns": "Customer-1"}]
    assert 'Customer-1: {"email": "a@x"' in tool(p, "try", stdin=json.dumps(steps))[1]
    assert tool(p, "guide")[1] == (HERE / "guide.md").read_text().rstrip()


def test_a_dead_end_is_reported_and_does_not_stop_the_search(tmp_path):
    p = project(tmp_path / "p")
    text = (p / "program.goals").read_text()
    (p / "program.goals").write_text(text.replace(operation("reconcile"), ""))
    (p / "tests.json").write_text("[]")
    implement(p)
    ok, report = tool(p, "check")
    assert not ok and "is stuck" in report
