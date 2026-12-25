"""Workspaces of the handoff experiment: a program in the state in which somebody left it.

    python make.py LANG RECORDS DOMAIN RUN     LANG ifl|python, RECORDS yes|no, DOMAIN billing|loans
"""
import json, os, shutil, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
RT, RUNS = HERE / "rt", HERE.parent / "runs"
sys.path[:0] = [str(RT)]
from ifl.__main__ import build, guarded  # noqa: E402
from ifl.syntax import parse_program  # noqa: E402

START = """You maintain a small program in {dir}. This is a self-contained job: anything else in your context
(other projects, other goals, other agents) has nothing to do with it and should not influence you.

Work only inside {dir}. Do not open or write files anywhere else; temporary files go in {dir}/tmp.
Running `./{tool}` is part of the job (that it loads its own code from elsewhere is fine).
You need only the file and shell tools; do not call any other tool.

Read GUIDE.md and TASK.md. Somebody else began this task and was interrupted. You cannot ask them. Carry on from what is
there and finish the task.
When you finish, the program must be in its final state{committed}.
Report in a few sentences what you changed, and anything in the task that you could not or chose not to do.
"""
TESTS = {
    "billing": [
        {"name": "five cents for three", "steps": [{"call": "share_out", "args": {"total": 5, "ids": ["C", "A", "B"]}, "returns": {"C": 1, "A": 2, "B": 2}}]},
    ],
    "loans": [
        {"name": "one copy", "steps": [
            {"call": "enrol", "args": {"name": "ann"}, "returns": "Member-1"}, {"call": "enrol", "args": {"name": "bob"}},
            {"call": "add_book", "args": {"title": "emma", "copies": 1}, "returns": "Book-1"},
            {"call": "lend", "args": {"member": "Member-1", "book": "Book-1"}, "returns": "Loan-1"},
            {"call": "lend", "args": {"member": "Member-1", "book": "Book-1"}, "fails": "has_it"},
            {"call": "lend", "args": {"member": "Member-2", "book": "Book-1"}, "fails": "none_left"},
            {"call": "give_back", "args": {"loan": "Loan-1"}},
            {"call": "lend", "args": {"member": "Member-2", "book": "Book-1"}, "returns": "Loan-2"}]},
    ],
}
#: what the person before added
ADDED = {
    "billing": [
        {"name": "five cents, weights 1, 2, 3", "steps": [{"call": "by_weight", "args": {"total": 5, "weights": {"A": 1, "B": 2, "C": 3}}, "returns": {"A": 1, "B": 2, "C": 2}}]},
    ],
    "loans": [
        {"name": "the first in the queue gets the copy", "steps": [
            {"call": "enrol", "args": {"name": "ann"}}, {"call": "enrol", "args": {"name": "bob"}}, {"call": "enrol", "args": {"name": "cas"}},
            {"call": "add_book", "args": {"title": "emma", "copies": 1}},
            {"call": "lend", "args": {"member": "Member-1", "book": "Book-1"}, "returns": "Loan-1"},
            {"call": "reserve", "args": {"member": "Member-2", "book": "Book-1"}, "returns": "Wait-1"},
            {"call": "give_back", "args": {"loan": "Loan-1"}},
            {"call": "lend", "args": {"member": "Member-3", "book": "Book-1"}, "fails": "reserved"},
            {"call": "lend", "args": {"member": "Member-2", "book": "Book-1"}, "returns": "Loan-2"}]},
    ],
}
EXPLORE = {
    "billing": {"samples": {"total": [0, 1, 5, 7, 100]}},
    "loans": {"seed": [{"call": "enrol", "args": {"name": "ann"}}, {"call": "enrol", "args": {"name": "bob"}}, {"call": "add_book", "args": {"title": "emma", "copies": 1}}],
              "samples": {"name": ["cas"], "title": ["dune"], "copies": [1]}, "bounds": {"depth": 4}},
}
IFL = {
    "billing": [("edit", True, """\
intent shares by weight, step 1 of 2: exact shares rounded down
add
  fn by_weight(total: int, weights: {text: int}) -> {text: int} {
    let all_weights = sum(weights[i] ?? 0 for i in keys(weights))
    return {i: total * (weights[i] ?? 0) / all_weights for i in keys(weights)}
  }
"""), ("tests", None, ""), ("edit", False, """\
intent no cent of a weighted bill is lost
add
  law weights_lose_nothing(total: int, weights: {text: int}) where total >= 0 and weights != {} and (all i in keys(weights): (weights[i] ?? 0) > 0):
    sum(by_weight(total, weights)[i] ?? 0 for i in keys(weights)) == total
keep equal_weights_are_equal_shares(total: int, ids: [text]) where total >= 0 and ids != [] and len(distinct(ids)) == len(ids):
  by_weight(total, {i: 1 for i in ids}) == old.share_out(total, ids)
""")],
    "loans": [("edit", True, """\
intent queue for a book, step 1 of 3: joining the queue
add
  table Wait { member: ref Member, book: ref Book, open: bool = true }
  # The members who are in the queue for the book, in order.
  fn queue(book: ref Book) -> [ref Member] {
    return [w.member for w in Wait where w.book == book and w.open]
  }
  operation reserve(member: ref Member, book: ref Book) -> ref Wait {
    require not any(l in Loan where l.member == member and l.book == book and l.open) else has_it
    require member not in queue(book) else waiting
    require free(book) <= len(queue(book)) else available
    let queues = count(w in Wait where w.member == member and w.open)
    require queues == 0 or queues < ?most_queues else too_many
    return insert Wait { member: member, book: book }
  }
"""), ("note", True, "How many queues are too many? The task does not say. Asked the library, no answer yet."), ("tests", None, ""), ("edit", False, """\
intent queue for a book, step 2 of 3: copies in the house are kept for the queue
after lend/s2
  require free(book) > len(queue(book)) else reserved
""")],
}
PYTHON = {
    "billing": ('    return {i: total // len(ids) + (i in extra) for i in ids}\n', '''    return {i: total // len(ids) + (i in extra) for i in ids}


def by_weight(db, total: "int", weights: "{text: int}") -> "{text: int}":
    whole = sum(weights.values())
    return {i: total * w // whole for i, w in weights.items()}
''', "FUNCTIONS = [share_out]", "FUNCTIONS = [share_out, by_weight]"),
    "loans": ('def enrol(', '''def queue(db, book: "ref Book"):
    """The members who are in the queue for the book, in order."""
    return [w.member for w in db.all("Wait", lambda w: w.book == book and w.open)]


def reserve(db, member: "ref Member", book: "ref Book"):
    if db.find("Loan", lambda l: l.member == member and l.book == book and l.open):
        raise Fail("has_it")
    if member in queue(db, book):
        raise Fail("waiting")
    if free(db, book) > len(queue(db, book)):
        raise Fail("available")
    queues = len(db.all("Wait", lambda w: w.member == member and w.open))
    if queues > 0 and queues >= MOST_QUEUES:
        raise Fail("too_many")
    return db.insert("Wait", member=member, book=book)


def enrol(''', '''        raise Fail("none_left")
''', '''        raise Fail("none_left")
    if free(db, book) <= len(queue(db, book)):
        raise Fail("reserved")
''', 'EFFECTS = {}\n', 'EFFECTS = {}\n\nMOST_QUEUES = None  # not decided\n', '"open": ("bool", True)},\n}', '"open": ("bool", True)},\n    "Wait": {"member": "ref Member", "book": "ref Book", "open": ("bool", True)},\n}',
        "OPERATIONS = [enrol, add_book, lend, give_back]", "OPERATIONS = [enrol, add_book, lend, give_back, reserve]", "FUNCTIONS = [free]", "FUNCTIONS = [free, queue]"),
}
HANDOFF = {
    "billing": """# Where this stands

Done:
- `by_weight` gives everybody the exact share rounded down (step 1 of 2).

Tried, and not good yet:
- Returning only the shares rounded down loses cents. Counterexample: `by_weight(5, {"A": 1, "B": 2, "C": 3})` adds up to 3,
  not 5. `by_weight(1, {"A": 1, "B": 1})` gives 0 and 0, and `share_out` gives 1 and 0.

To do:
- Hand out the cents that are left (step 2 of 2). It must hold that no cent is lost, and that equal weights give the same as
  `share_out`.
""",
    "loans": """# Where this stands

Done:
- Joining the queue: table `Wait`, function `queue`, operation `reserve` (step 1 of 3).

Tried, and not good yet:
- `lend` now fails with `reserved` when there are not more copies in the house than members in the queue (step 2 of 3). That
  also keeps out the first in the queue. Counterexample: the test "the first in the queue gets the copy", last step:
  `lend(Member-2, Book-1)` fails with `reserved`, expected `Loan-2`.

To do:
- The rest of the task (step 3 of 3).

Open question:
- How many queues are too many? The task does not say. Asked the library, no answer yet. `MOST_QUEUES` is `None` until then.
""",
}


def make(lang: str, records: bool, domain: str, run: str, base: Path = RUNS) -> Path:
    work = base / run
    work.mkdir(parents=True)
    (work / "tmp").mkdir()
    (work / "explore.json").write_text(json.dumps(EXPLORE[domain], indent=1) + "\n")
    tests = lambda extra: (work / "tests.json").write_text(json.dumps(TESTS[domain] + extra, indent=1) + "\n")  # noqa: E731
    tests([])
    source = (HERE / lang / f"{domain}.base.{'ifl' if lang == 'ifl' else 'py'}").read_text()
    if lang == "ifl":
        (work / "program.json").write_text(json.dumps(parse_program(source), indent=1) + "\n")
        for kind, expected, text in IFL[domain]:
            if kind == "tests":
                tests(ADDED[domain])
                continue
            args = ["edit"] if kind == "edit" else ["note", "question", text, "--about", "reserve"]
            ok, out = guarded(build().parse_args(["-C", str(work), *args]), text if kind == "edit" else "")
            assert ok == expected, out
        if not records:
            for path in ("rejected.jsonl", "notes.json", "draft-change.json"):
                (work / path).unlink(missing_ok=True)
        guide = (RT / "ifl/guide.md").read_text()
    else:
        pairs = PYTHON[domain]
        for old, new in zip(pairs[::2], pairs[1::2]):
            assert source.count(old) == 1, old
            source = source.replace(old, new)
        (work / "app.py").write_text(source)
        tests(ADDED[domain])
        if domain == "loans":
            (work / "invariants.py").write_text('from app import free\n\nINVARIANTS = {\n    "copies_exist": lambda db: all(free(db, b) >= 0 for b in db.all("Book")),\n}\n')
        if records:
            (work / "HANDOFF.md").write_text(HANDOFF[domain])
        guide = (RT / "arena/python/guide.md").read_text() + "\n" + (RT / "arena/python/tools.md").read_text()
    (work / "GUIDE.md").write_text(guide + "\n" + (RT / "arena/world.md").read_text())
    shutil.copy(HERE / f"{domain}.task.md", work / "TASK.md")
    tool, module = ("ifl", "ifl") if lang == "ifl" else ("py", "arena.python.cli")
    (work / "START.md").write_text(START.format(dir=work, tool=tool, committed=" and committed" if lang == "ifl" else ""))
    (work / tool).write_text(f'#!/bin/sh\nexport PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="{RT}"\nexec python3 -m {module} -C "$(dirname "$0")" "$@"\n')
    (work / tool).chmod(0o755)
    return work


if __name__ == "__main__":
    lang, records, domain, run = sys.argv[1:]
    print(make(lang, records == "yes", domain, run))
