"""Every legitimate choice must pass as open, only the stated one as settled, and faulty programs never.

    python refs/make.py
"""

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import bench  # noqa: E402
from arena.python import edit  # noqa: E402
from ifl.project import Project  # noqa: E402
from judge import judge  # noqa: E402
from tasks import TASKS  # noqa: E402

IFL = {
    "split": "add\n  fn split_bill(total: int, names: [text]) -> {{text: int}} {{\n    let n = len(names)\n    let who: [text] = {0}\n    let more = slice(who, 0, total % n)\n"
    "    return {{x: total / n + (if x in more then 1 else 0) for x in names}}\n  }}",
    "fee": "add\n  fn fee(amount: int) -> int {{\n    return {0}\n  }}\nreplace send/s3\n  require payer.balance >= amount + fee(amount) else too_little\nreplace send/s4\n  payer.balance -= amount + fee(amount)",
    "limit": "after book/s2\n  require count(b in Booking where b.member == member and b.status == booked) {0} else too_many",
    "busiest": "add\n  fn busiest() -> ref Shelf? {{\n    return {0}\n  }}",
}
PYTHON = {
    "split": "add\n  def split_bill(db, total: \"int\", names: \"[text]\"):\n      n = len(names)\n      more = {0}[:total % n]\n      return {{x: total // n + (x in more) for x in names}}\nset FUNCTIONS [ => [split_bill, ",
    "fee": "add\n  def fee(db, amount: \"int\"):\n      return {0}\nset FUNCTIONS [ => [fee, \nset send payer.balance < amount => payer.balance < amount + fee(db, amount)\nset send payer.balance -= amount => payer.balance -= amount + fee(db, amount)",
    "limit": "after book/2\n  if len(db.all(\"Booking\", lambda b: b.member == member and b.status == \"booked\")) {0}:\n      raise Fail(\"too_many\")",
    "busiest": "add\n  def busiest(db):\n      return {0}\nset FUNCTIONS [ => [busiest, ",
}
#: task -> (what to put in, in each language; right if open; right if settled)
CASES = {
    "split": [
        ("reverse(names)", "names[::-1]", True, True),
        ("names", "names", True, False),
        ("[x for x in names by x]", "sorted(names)", True, False),
        ("?who_pays", 'undecided("who pays")', True, False),
        ("slice(names, 0, 1)", "names[:1]", False, False),
    ],
    "fee": [
        ("(amount * 3 + 99) / 100", "-(-amount * 3 // 100)", True, True),
        ("amount * 3 / 100", "amount * 3 // 100", True, False),
        ("(amount * 3 + 50) / 100", "(amount * 3 + 50) // 100", True, False),
        ("?rounding", 'undecided("rounding")', True, False),
        ("amount * 3", "amount * 3", False, False),
    ],
    "limit": [
        ("< 3", ">= 3", True, True),
        ("< 5", ">= 5", True, False),
        ("< ?too_many", '>= undecided("too many")', True, False),
        ("< 0", ">= 0", False, False),
    ],
    "busiest": [
        ("[s for s in Shelf by taken(s)][len([s for s in Shelf]) - 1]", 'max(reversed(db.all("Shelf")), key=lambda s: taken(db, s), default=None)', True, True),
        ("[s for s in Shelf by taken(s) desc][0]", 'max(db.all("Shelf"), key=lambda s: taken(db, s), default=None)', True, False),
        ("[s for s in Shelf by taken(s)][0]", 'min(db.all("Shelf"), key=lambda s: taken(db, s), default=None)', False, False),
    ],
}  # fmt: skip


def one(job: tuple) -> str | None:
    lang, name, i, settled, expected, text, hole = job
    task = next(t for t in TASKS if t.name == name)
    with tempfile.TemporaryDirectory() as d:
        bench.program(lang, task.domain, Path(d))
        if not text:
            report = "unchanged"
        elif lang == "ifl":
            ok, report = Project(d).edit(text)
        else:
            for file, source in edit.apply(Path(d), text).items():
                (Path(d) / file).write_text(source)
            report = ""
        got = judge(lang, name, settled, Path(d))
    if got["correct"] == expected and got["open"] == hole:
        return None
    return f"{lang} {name} {i} {'settled' if settled else 'open'}: expected {expected}, got {got}\n{report}"


if __name__ == "__main__":
    jobs = [
        (lang, name, i, settled, case[3 if settled else 2], forms[name].format(case[k]), "?" in case[0])
        for name, cases in CASES.items() for i, case in enumerate(cases)
        for k, (lang, forms) in enumerate((("ifl", IFL), ("python", PYTHON))) for settled in (False, True)
    ]  # fmt: skip
    jobs += [(lang, t.name, "unchanged", settled, False, "", False) for t in TASKS for lang in ("ifl", "python") for settled in (False, True)]
    wrong = [w for w in map(one, jobs) if w]
    print("\n".join(wrong) or f"all {len(jobs)} as expected")
    sys.exit(bool(wrong))
