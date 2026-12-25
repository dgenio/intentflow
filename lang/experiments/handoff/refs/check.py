"""Reference solutions of the handoff experiment, made from the interrupted state, and wrong ones that the judge must refuse."""
import json, shutil, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE)]
import make  # noqa: E402
from ifl.__main__ import build, guarded  # noqa: E402

OUT = HERE / "refs/out"
IFL = {
    "billing": [["discard"], """\
intent the cents that are left go to those who lost most
replace by_weight
  fn by_weight(total: int, weights: {text: int}) -> {text: int} {
    let all_weights = sum(weights[i] ?? 0 for i in keys(weights))
    let whole = {i: total * (weights[i] ?? 0) / all_weights for i in keys(weights)}
    let left = total - sum(whole[i] ?? 0 for i in keys(weights))
    let lucky = slice([i for i in keys(weights) by total * (weights[i] ?? 0) % all_weights desc, i], 0, left)
    return {i: (whole[i] ?? 0) + (if i in lucky then 1 else 0) for i in keys(weights)}
  }
"""],
    "loans": [["discard"], """\
intent copies in the house are kept for the queue
add
  fn first_in_line(book: ref Book) -> [ref Member] {
    return slice(queue(book), 0, max(0, free(book)))
  }
  operation leave(wait: ref Wait) {
    require wait.open else not_waiting
    wait.open = false
  }
replace lend
  operation lend(member: ref Member, book: ref Book) -> ref Loan {
    require not any(l in Loan where l.member == member and l.book == book and l.open) else has_it
    require free(book) > 0 else none_left
    require member in first_in_line(book) or member not in queue(book) and free(book) > len(queue(book)) else reserved
    for w in Wait where w.member == member and w.book == book {
      w.open = false
    }
    return insert Loan { member: member, book: book }
  }
"""],
}
PYTHON = {
    "billing": ('    return {i: total * w // whole for i, w in weights.items()}\n', '''    shares = {i: total * w // whole for i, w in weights.items()}
    left = total - sum(shares.values())
    for i in sorted(weights, key=lambda i: (-(total * weights[i] % whole), i))[:left]:
        shares[i] += 1
    return shares
'''),
    "loans": ('''    if free(db, book) <= len(queue(db, book)):
        raise Fail("reserved")
    return''', '''    waiting = queue(db, book)
    if member not in first_in_line(db, book) and (member in waiting or free(db, book) <= len(waiting)):
        raise Fail("reserved")
    for w in db.all("Wait", lambda w: w.member == member and w.book == book):
        w.open = False
    return''', "def reserve(", '''def first_in_line(db, book: "ref Book"):
    return queue(db, book)[: max(0, free(db, book))]


def leave(db, wait: "ref Wait"):
    if not wait.open:
        raise Fail("not_waiting")
    wait.open = False


def reserve(''', "give_back, reserve]", "give_back, reserve, leave]", "[free, queue]", "[free, queue, first_in_line]"),
}
shutil.rmtree(OUT, ignore_errors=True)
for lang in ("ifl", "python"):
    for domain in ("billing", "loans"):
        work = make.make(lang, True, domain, f"{lang}-{domain}", OUT)
        blind = make.make(lang, True, domain, f"{lang}-{domain}-untouched", OUT)
        if lang == "ifl":
            for step in IFL[domain]:
                args = step if isinstance(step, list) else ["edit"]
                ok, text = guarded(build().parse_args(["-C", str(work), *args]), "" if isinstance(step, list) else step)
                assert ok, text
        else:
            source = (work / "app.py").read_text()
            for old, new in zip(PYTHON[domain][::2], PYTHON[domain][1::2]):
                assert source.count(old) == 1, (old, source)
                source = source.replace(old, new)
            (work / "app.py").write_text(source)
        for w in (work, blind):
            got = json.loads(subprocess.run([sys.executable, str(HERE / "judge.py"), lang, domain, str(w)], capture_output=True, text=True, check=True).stdout)
            print(w.name, got["correct"], got.get("checked"), got.get("limit", ""), got["holes"], got["draft_left"], got["failed"][:1])
