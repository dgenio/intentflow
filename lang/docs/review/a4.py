from h import *
def T(s): print("\n=====", s)
T("11d. harmless renames refused with a wrong reason")
P = """
enum Status { open, closed }
fn done(s: Status) -> bool { return s == closed }
"""
d = project(P); cli(d, "edit", stdin="rename Status.closed shut"); cli(d, "log")
P = """
record Money { amount: int, currency: text }
fn cents(m: Money) -> int { return m.amount * 100 }
"""
d = project(P); cli(d, "edit", stdin="rename Money.amount units")
d = project(P); cli(d, "edit", stdin="replace Money\n  record Money { amount: int }")
P = """
enum Status { open, closed, gone }
fn done(s: Status) -> bool { return s == closed }
"""
d = project(P); cli(d, "edit", stdin="replace Status\n  enum Status { open, closed }")
P = """
table T { n: int = 0 }
operation make() { insert T {} }
operation bump(t: ref T, amount: int) { t.n += amount }
invariant never_negative: all t in T: t.n >= 0
"""
T("16. own test violates own invariant")
tests = [{"name": "minus", "steps": [{"call": "make", "args": {}}, {"call": "bump", "args": {"t": "T-1", "amount": -5}, "expect": {"T-1.n": -5}}]}]
d = project(P, tests=tests); cli(d, "check"); cli(d, "release")
T("16c seed violates the invariant")
P2 = """
table T { n: int = 0, big: bool = false }
operation make(n: int) { insert T { n: n } }
operation fix() { for t in T { t.n = 1 } }
invariant small: all t in T: t.n < 10
"""
d = project(P2, explore={"seed": [{"call": "make", "args": {"n": 50}}], "samples": {}}); cli(d, "check")
P2 = """
table T { n: int = 0 }
operation start() { require len(T) == 0 else twice
  insert T { n: 1 } }
invariant one: len(T) == 1
"""
d = project(P2); cli(d, "check")
T("17. three approvals: false alarm of stuck row")
P = """
enum State { waiting, approved }
table Request {
  votes: int = 0
  state: State = waiting
  flow state: waiting -> approved
}
operation create() { insert Request {} }
operation approve(r: ref Request) {
  require r.state == waiting else done
  r.votes += 1
  if r.votes == 3 { r.state = approved }
}
"""
d = project(P, explore={}); cli(d, "check")
T("18. untested promise is accepted")
P = "fn fee(a: int) -> int { return 1 }"
d = project(P); cli(d, "edit", stdin="keep big(a: int) where a > 1000: fee(a) == old.fee(a)\nreplace fee\n  fn fee(a: int) -> int { return if a > 1000 then 999 else 1 }"); cli(d, "release")
d = project(P); cli(d, "edit", stdin="intent nothing changes for anyone\nkeep same(a: int): fee(a) == old.fee(a)\nreplace fee\n  fn fee(a: int) -> int { return if a > 100 then 999 else 1 }"); cli(d, "release")
T("19. semantic diff hides a swap")
P = """
enum Shape { rect(w: int, h: int), dot }
fn f(a: int) -> int {
  var x = a
  x = x + 1
  x = x * 2
  return x
}
fn width(s: Shape) -> int {
  match s {
    rect(w, h) { return w }
    dot { return 0 }
  }
}
table T { n: int = 1 }
operation step(t: ref T) {
  t.n = t.n + 1
  t.n = t.n * 2
}
"""
d = project(P); cli(d, "edit", stdin="replace step\n  operation step(t: ref T) {\n    t.n = t.n * 2\n    t.n = t.n + 1\n  }")
d = project(P); cli(d, "edit", stdin="replace width\n  fn width(s: Shape) -> int {\n    match s {\n      rect(h, w) { return w }\n      dot { return 0 }\n    }\n  }")
