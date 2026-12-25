"""The Python library of the experiments must refuse and find what the language refuses and finds."""

import pytest

from arena.python import host

APP = """
from host import Fail
ENUMS = {"Status": ["waiting", "running", "done"]}
TABLES = {"Job": {"status": ("Status", "waiting"), "asked": ("bool", False)}}
FLOWS = {("Job", "status"): [("waiting", "running"), ("running", "done"), ("running", "waiting")]}
EFFECTS = {"work": ({"job": "ref Job"}, ("ok",))}

def add(db):
    return db.insert("Job")

def start(db, job: "ref Job"):
    if job.status != "waiting":
        raise Fail("bad_status")
    job.status, job.asked = "running", True
    outcome = db.perform("work", job=job)
    job.asked = False
    if outcome == "ok":
        job.status = "done"

def settle(db):
    for j in db.all("Job", lambda j: j.status == "running" and not j.asked):
        j.status = "done" if db.applied("work", lambda c: c.job == j) else "waiting"

OPERATIONS = [add, start, settle]
"""


def check(tmp_path, source):
    (tmp_path / "app.py").write_text(source)
    (tmp_path / "invariants.py").write_text("INVARIANTS = {}")
    (tmp_path / "explore.json").write_text('{"bounds": {"depth": 3}}')
    return host.check(tmp_path)


@pytest.fixture(autouse=True)
def importable(monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "host", host)


def test_a_stuck_row_is_found_and_the_repair_accepted(tmp_path):
    ok, report = check(tmp_path, APP)
    assert not ok and "Job-1 is stuck: its status is running" in report, report
    ok, report = check(tmp_path, APP.replace(" and not j.asked", ""))
    assert ok, report


@pytest.mark.parametrize(
    "wrong",
    [
        'FLOWS = {"Job.status": {"waiting": ["running"], "running": ["done", "waiting"]}}',  # what seven of eight agents wrote
        'FLOWS = {("Job", "state"): [("waiting", "running")]}',
        'FLOWS = {("Job", "asked"): [("no", "yes")]}',
        'FLOWS = {("Job", "status"): [("waiting", "runing")]}',
        'FLOWS = {("Job", "status"): ["waiting"]}',
    ],
)
def test_a_flow_that_would_not_be_enforced_is_refused(tmp_path, wrong):
    lines = [wrong if line.startswith("FLOWS") else line for line in APP.splitlines()]
    ok, report = check(tmp_path, "\n".join(lines))
    assert not ok and "FLOWS" in report, report
