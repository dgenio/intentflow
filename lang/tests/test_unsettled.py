"""Choices that a change makes and no rule makes are shown with a case, in both languages."""

import json

import pytest

from arena.python import cli
from ifl.project import Project
from ifl.syntax import parse_program

SHOP = """
table Shelf { code: text, load: int = 0 }
table Slot { shelf: ref Shelf }
operation add(code: text, load: int) -> ref Shelf {
  return insert Shelf { code: code, load: load }
}
operation take(shelf: ref Shelf) -> ref Slot {
  return insert Slot { shelf: shelf }
}
"""
APP = '''
from host import Fail

TABLES = {"Shelf": {"code": "text", "load": ("int", 0)}, "Slot": {"shelf": "ref Shelf"}}
EFFECTS = {}


def add(db, code: "text", load: "int"):
    return db.insert("Shelf", code=code, load=load)


def take(db, shelf: "ref Shelf"):
    return db.insert("Slot", shelf=shelf)


FUNCTIONS = []
OPERATIONS = [add, take]
'''
CONFIG = json.dumps({"samples": {"load": [1], "code": ["a"]}, "bounds": {"depth": 2}})
LAWS = """
  law adds_up(total: int, names: [text]) where total >= 0 and names != [] and len(distinct(names)) == len(names):
    sum(share(total, names)[n] ?? 0 for n in names) == total
"""
SPLIT = """
add
  fn share(total: int, names: [text]) -> {text: int} {
    let more = slice([n for n in names by n], 0, total % len(names))
    return {n: total / len(names) + (if n in more then 1 else 0) for n in names}
  }
"""


class Asking(Project):
    def edit(self, text, **options):
        return super().edit(text, **{"ask": True, **options})


@pytest.fixture
def shop(tmp_path):
    (tmp_path / "program.json").write_text(json.dumps(parse_program(SHOP)))
    (tmp_path / "explore.json").write_text(CONFIG)
    return Asking(tmp_path)


def asked(report):
    return report.partition("by no rule:\n")[2].partition("\nDoes the task")[0].splitlines()


def test_who_pays_the_remainder(shop):
    ok, report = shop.edit(SPLIT + LAWS)
    assert ok and any('share(total: 1, names: ["", "b"]) gives {"": 1, "b": 0}. If the results are given out' in x for x in asked(report)), report


def test_a_law_that_settles_it_ends_the_question(shop):
    order = """
  law first_pay_more(total: int, names: [text]) where total >= 0 and names != [] and len(distinct(names)) == len(names):
    all a in names: all b in names: a < b implies (share(total, names)[a] ?? 0) >= (share(total, names)[b] ?? 0)
"""
    ok, report = shop.edit(SPLIT + LAWS + order)
    assert ok and "opposite order" not in report, report


@pytest.mark.parametrize(
    "edit, says",
    [
        ("add\n  fn fee(cents: int) -> int {\n    return cents * 3 / 100\n  }", "is rounded up (fee/s1): 1"),
        ("add\n  fn fullest() -> ref Shelf? {\n    return [s for s in Shelf by s.load desc][0]\n  }", 'gives "Shelf-1". If rows are read from last to first: "Shelf-2"'),
        ("before take/s1\n  require count(s in Slot where s.shelf == shelf) < 3 else too_many", 'gives "fails too_many". With 4 for 3 (take/s3): "Slot-4"'),
    ],
)
def test_rounding_ties_and_limits(shop, edit, says):
    ok, report = shop.edit(edit)
    assert ok and any(says in line for line in asked(report)), report


def test_nothing_to_ask(shop):
    assert "by no rule" not in shop.edit("add\n  fn twice(n: int) -> int {\n    return n + n\n  }")[1]
    assert "by no rule" not in shop.edit(SPLIT, ask=False)[1]


def test_what_was_there_before_is_not_asked(shop):
    shop.edit("add\n  fn fee(cents: int) -> int {\n    return cents * 3 / 100\n  }")
    ok, report = shop.edit("before fee/s1\n  require cents != 1 else too_small")
    assert ok and "rounded" not in report and "for 3" not in report, report


def python(tmp_path, *changes):
    (tmp_path / "app.py").write_text(APP)
    (tmp_path / ".before").write_text(APP)
    (tmp_path / "explore.json").write_text(CONFIG)
    text = APP
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    (tmp_path / "app.py").write_text(text)
    return cli.check(tmp_path)


def test_the_same_for_python_and_only_once(tmp_path, monkeypatch):
    fee = 'def fee(db, cents: "int"):\n    return cents * 3 // 100\n\n\nFUNCTIONS = [fee]'
    limit = '    if len(db.all("Slot", lambda s: s.shelf == shelf)) >= 3:\n        raise Fail("too_many")\n    return db.insert("Slot"'
    monkeypatch.setenv("IFL_ASK", "yes")
    ok, report = python(tmp_path, ("FUNCTIONS = []", fee), ('    return db.insert("Slot"', limit))
    assert ok and any("rounded up" in x for x in asked(report)) and any("With 4 for 3 (take" in x for x in asked(report)), report
    assert "by no rule" not in cli.check(tmp_path)[1]


def test_python_can_leave_a_value_open(tmp_path):
    limit = '    if len(db.all("Slot", lambda s: s.shelf == shelf)) >= undecided("too many"):\n        raise Fail("too_many")\n    return db.insert("Slot"'
    ok, report = python(tmp_path, ('    return db.insert("Slot"', limit))
    assert ok and "calls stopped at ?too many" in report, report
