from h import *
def T(s): print("\n=====", s)
T("11. rename variant onto local")
P = """
enum Status { open, closed }
fn done(s: Status) -> bool { return s == closed }
law l(x: int): x == x
"""
d = project(P); cli(d, "call", "done", '{"s":"open"}'); cli(d, "edit", stdin="rename Status.closed s"); cli(d, "show", "done"); cli(d, "call", "done", '{"s":"open"}')
T("11b. rename local onto a variant")
d = project(P); cli(d, "edit", stdin="rename done.s closed"); cli(d, "show", "done"); cli(d, "call", "done", '{"closed":"open"}')
T("11c. rename table onto comprehension var / effect")
P = """
table Order { total: int }
operation add_order(total: int) { insert Order { total: total } }
fn pairs(orders: [int]) -> int { return len(orders) + len(Order) }
"""
d = project(P); cli(d, "edit", stdin="rename Order orders"); cli(d, "show", "pairs")
T("12. fill touches a string")
P = """
fn f(n: int) -> text {
  return "limit ?max: " + str(min(n, ?max))
}
"""
d = project(P); cli(d, "edit", stdin="fill max 3"); 
T("13. set drops statements")
P = """
fn f(n: int) -> int {
  var x = 1
  x = n
  return x
}
"""
d = project(P); cli(d, "edit", stdin="set f/s2 n => n; x += 5"); cli(d, "show", "f")
T("14. comments")
P = """
table Order {
  # in cents, never negative
  total: int
  paid: bool = false   # set by the bank only
}
fn f(n: int) -> int {
  let a = n      # the base
  let b = a + 1
  return b       # done
  # end
}
enum S { a, b }  # about S
enum U { c, d }
"""
print(print_program(parse_program(P)))
T("15. map order")
P = """
table T { m: {text: int} = {} }
operation make() { insert T {} }
operation mark(t: ref T, k: text) { t.m[k] = 1 }
invariant a_first: all t in T: len(t.m) < 2 or keys(t.m)[0] == "a"
fn eq() -> bool { return {"a": 1, "b": 1} == {"b": 1, "a": 1} }
fn eqk() -> bool { return keys({"a": 1, "b": 1}) == keys({"b": 1, "a": 1}) }
"""
d = project(P, explore={"samples": {"k": ["a", "b"]}}); cli(d, "check"); cli(d,"call","eq"); cli(d,"call","eqk")
cli(d, "run", '[{"call":"make","args":{}},{"call":"mark","args":{"t":"T-1","k":"b"}},{"call":"mark","args":{"t":"T-1","k":"a"}}]')
T("16. own test violates own invariant; seed; empty")
P = """
table T { n: int = 0 }
operation make() { insert T {} }
operation add(t: ref T, by: int) { t.n += by }
invariant never_negative: all t in T: t.n >= 0
"""
P = P.replace("operation add(", "operation plus(")
tests = [{"name": "minus", "steps": [{"call": "make", "args": {}}, {"call": "plus", "args": {"t": "T-1", "by": -5}, "expect": {"T-1.n": -5}}]}]
d = project(P, tests=tests); cli(d, "check"); cli(d, "release")
T("16b default samples miss 0 and negative")
