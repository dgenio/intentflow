"""The explorer must find planted bugs, and checking only the part of a program
that a change can affect must give the same verdict as checking all of it."""

import copy
import json
import random
from pathlib import Path

import pytest

from ifl.check import slice_for
from ifl.edit import apply
from ifl.host import ProgramError, compile_program
from ifl.syntax import KINDS, parse_program, print_statement, walk
from ifl.world import Bounds, explore

ROOT = Path(__file__).parents[1] / "examples" / "payments"
SOURCE = (ROOT / "program.ifl").read_text()
SAMPLES = json.loads((ROOT / "explore.json").read_text())["samples"]


def search(program, scope=None, depth=4):
    app, _ = compile_program(program)
    limits = (scope.invariants, scope.operations) if scope else (None, None)
    return explore(app, [], SAMPLES, Bounds(depth=depth), *limits)


def test_the_example_holds():
    report = search(parse_program(SOURCE), depth=5)
    assert report.violation is None
    assert report.complete


PLANTED = {
    "capture may run twice": (
        "require payment.status == created else bad_status\n  # Recorded",
        "require payment.status in [created, capturing] else bad_status\n  # Recorded",
        "flow Payment.status|charged_at_most_once",
    ),
    "status recorded only after the charge": (
        "  payment.status = capturing\n  perform charge",
        "  perform charge",
        "charged_at_most_once|flow",
    ),
    "a lost response is taken for a refusal": (
        "    unknown { }\n  }\n}\n\noperation refund",
        "    unknown {\n      payment.status = failed\n    }\n  }\n}\n\noperation refund",
        "failed_means_not_charged",
    ),
    "a lost response is taken for success": (
        "    unknown { }\n  }\n}\n\noperation refund",
        "    unknown {\n      payment.status = captured\n    }\n  }\n}\n\noperation refund",
        "captured_means_charged",
    ),
    "a wrong amount": ("amount: payment.amount)", "amount: payment.amount + 1)", "charged_the_right_amount"),
    "refunds in progress are not counted": (
        "r.payment == payment and r.status != failed",
        "r.payment == payment and r.status == captured",
        "refunds_within_payment",
    ),
    "no limit on refunds": ("  require amount <= refundable(payment) else too_much\n", "", "refunds_within_payment"),
}


@pytest.mark.parametrize("name", PLANTED)
def test_planted_bugs_are_found(name):
    old, new, expected = PLANTED[name]
    assert SOURCE.count(old) == 1
    report = search(parse_program(SOURCE.replace(old, new)), depth=5)
    assert report.violation
    assert any(part in report.violation for part in expected.split("|"))
    assert report.trace


def mutants(program, rng):
    """Small random changes, most of which compile."""
    routines = [n for n in {**program["operations"], **program["functions"]}]
    while True:
        name = rng.choice(routines)
        decl = program["operations"].get(name) or program["functions"][name]
        stmt = rng.choice(list(walk(decl["body"])))
        line = print_statement(stmt)
        swaps = [("==", "!="), ("<=", "<"), ("captured", "failed"), ("+", "-"), ("amount", "amount + 1"), (">", ">=")]
        old, new = rng.choice(swaps)
        if line.count(old) == 1:
            yield name, [{"edit": "set", "at": f"{name}/{stmt['id']} {old} => {new}"}]
        elif rng.random() < 0.3:
            yield name, [{"edit": "delete", "at": f"{name}/{stmt['id']}"}]


def test_checking_a_slice_agrees_with_checking_everything():
    program = parse_program(SOURCE)
    rng, tried, broken = random.Random(11), 0, 0
    for name, edits in mutants(program, rng):
        changed, found = apply(program, edits)
        if found:
            continue
        tried += 1
        facts = compile_program(changed)[1].facts
        scope = slice_for(changed, facts, {name})
        everything, part = search(changed), search(changed, scope)
        assert bool(everything.violation) == bool(part.violation), (edits, everything.text(), part.text())
        broken += bool(everything.violation)
        if tried == 60:
            break
    assert 10 < broken < 55  # otherwise the comparison says little


PROGRAMS = sorted([*(Path(__file__).parents[1] / "examples").glob("*/program.ifl"), *(Path(__file__).parents[1] / "arena").glob("*/program.ifl")])


@pytest.mark.parametrize("path", PROGRAMS, ids=lambda p: f"{p.parents[1].name}-{p.parent.name}")
def test_a_missing_declaration_is_a_problem_and_never_a_crash(path):
    program = parse_program(path.read_text())
    for kind in KINDS:
        for name in program[kind]:
            broken = copy.deepcopy(program)
            del broken[kind][name]
            try:
                compile_program(broken)
            except ProgramError as exc:
                assert name in str(exc), (name, str(exc))


# -- rows that can never move on ----------------------------------------------

JOB = """enum Status { waiting, running, done }
table Job { status: Status = waiting, asked: bool = false
  flow status: waiting -> running, running -> done, running -> waiting }
effect work(job: ref Job) -> ok

operation add() {
  insert Job { }
}
operation start(job: ref Job) can work {
  require job.status == waiting else bad_status
  job.status = running
  job.asked = true
  perform work(job: job) {
    ok { job.status = done }
    unknown { }
  }
  job.asked = false
}
operation settle() {
  for j in Job where j.status == running GUARD {
    j.status = if any(w in work where w.job == j) then done else waiting
  }
}
"""


def stuck(source, **bounds):
    app, _ = compile_program(parse_program(source))
    return explore(app, bounds=Bounds(depth=3, **bounds), progress=True)


def test_a_row_that_nothing_can_move_on_is_found():
    # The mark `asked` keeps `settle` away from running jobs, and a crash leaves it set for ever.
    report = stuck(JOB.replace("GUARD", "and not j.asked"))
    assert report.violation == "flow Job.status"
    assert report.detail == "Job-1 is stuck: its status is running, and no operation changes that any more"
    assert report.trace[-1].endswith("crashes")


def test_a_row_that_settling_moves_on_is_not_stuck():
    assert stuck(JOB.replace("GUARD", "")).violation is None


def test_without_faults_the_mark_does_no_harm():
    assert stuck(JOB.replace("GUARD", "and not j.asked"), faults=0).violation is None


def test_a_last_status_is_not_stuck_and_two_steps_are_enough():
    source = """enum Door { locked, closed, open, gone }
    table Room { door: Door = locked, key: bool = false
      flow door: locked -> open, open -> gone }
    operation add() { insert Room { } }
    operation take_key(r: ref Room) { r.key = true }
    operation enter(r: ref Room) { require r.key else no_key
      if r.door == locked { r.door = open } }
    operation leave(r: ref Room) { if r.door == open { r.door = gone } }"""
    assert stuck(source).violation is None
    report = stuck(source.replace("r.key = true", "r.key = false"))
    assert report.violation is None and report.unused == ["Room.door from locked"]
    # Another way out that is only open at first turns the same row into a dead end.
    source = source.replace("r.key = true", "r.key = false").replace("insert Room { }", "let r = insert Room { }\n      if len(Room) == 1 { r.door = open }")
    assert "Room-2 is stuck: its door is locked" in stuck(source).detail


def test_a_way_out_that_breaks_a_rule_is_reported_as_that():
    source = JOB.replace("GUARD", "") + "invariant never_done_unasked: all j in Job where j.status == waiting: not any(w in work where w.job == j)\n"
    assert stuck(source).violation is None
    wrong = source.replace("if any(w in work where w.job == j) then done else waiting", "waiting")
    assert stuck(wrong).violation == "never_done_unasked"
