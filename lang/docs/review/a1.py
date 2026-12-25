from h import *
def T(s): print("\n=====", s)
T("1. removed write: slice uses only new facts")
P = """
table T { a: int = 0, ok: bool = true, bad: bool = false }
operation make() { insert T {} }
operation arm(t: ref T) { t.a = 1 }
operation use(t: ref T) { t.bad = t.a == 0 and t.ok }
"""
P = """
table T { armed: bool = false, bad: bool = false }
operation make() {
  let t = insert T { armed: false }
  t.armed = true
}
operation other(t: ref T) { t.bad = not t.armed }
invariant never_bad: all t in T: not t.bad
"""
d = project(P); cli(d, "check"); cli(d, "edit", stdin="delete make/s2"); cli(d, "check")

T("1b removed write only write in op")
P = """
table T { armed: bool = false, bad: bool = false }
operation make() { insert T {} }
operation arm(t: ref T) { t.armed = true }
operation use(t: ref T) {
  if not t.armed { call arm(t: t) }
  t.bad = not t.armed
}
invariant never_bad: all t in T: not t.bad
"""
d = project(P); cli(d, "check"); cli(d, "edit", stdin="delete arm/s1"); cli(d, "check")

T("2. false invariant with no writers")
P = """
table T { a: int = 0 }
operation make() { insert T {} }
"""
d = project(P); cli(d, "edit", stdin="add\n  invariant nonsense: 1 == 2"); cli(d, "check")

T("3. law about an enum")
P = """
enum S { open, closed }
law two(s: S): s == open or s == closed
fn f() -> int { return 1 }
"""
d = project(P); cli(d, "check"); cli(d, "edit", stdin="add-value S third"); cli(d, "check")

T("4. other operation never ends")
P = """
table T { n: int = 1 }
operation make() { insert T {} }
operation put(t: ref T) { t.n = 2 }
operation spin(t: ref T) {
  var i = 0
  while i != t.n { i += 1 }
}
"""
d = project(P, explore={}); cli(d, "check"); cli(d, "edit", stdin="set put/s1 2 => -1"); cli(d, "check")
