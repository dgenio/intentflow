from h import *
def T(s): print("\n=====", s)
T("4. other operation never ends")
P = """
table T { n: int = 1 }
operation make() { insert T {} }
operation assign(t: ref T) { t.n = 2 }
operation spin(t: ref T) {
  var i = 0
  while i != t.n { i += 1 }
}
"""
d = project(P, explore={}); cli(d, "check"); cli(d, "edit", stdin="set assign/s1 2 => -1"); cli(d, "check")
T("5. law side with a variant that has fields")
P = """
enum Shape { circle(r: int), square(side: int) }
fn area(s: Shape) -> int {
  match s {
    circle(r) { return 3 * r * r }
    square(a) { return a * a }
  }
}
law wrong(r: int): area(circle(r)) == r
"""
d = project(P); cli(d, "check")
T("6. where divides by zero / fails ensures / reaches a hole")
d = project("fn half(a: int) -> int { return a / 2 }\nlaw l(a: int, b: int) where a / b > 1: half(a) >= 0"); cli(d, "check")
d = project("fn half(a: int) -> int { return ?h }\nlaw l(a: int) where half(a) > 1: half(a) >= 0"); cli(d, "check")
d = project("fn half(a: int) -> int ensures result > 0 { return a / 2 }\nlaw l(a: int) where half(a) > 1: half(a) >= 0"); cli(d, "check")
T("7. defaults")
d = project("fn one() -> int { return 1 }\ntable T { a: int = one() }"); cli(d, "check")
d = project("table T { a: int = 1 / 0 }"); cli(d, "check")
d = project("table A { x: int }\ntable T { a: int = len(A) }"); cli(d, "check")
T("8. unicode names")
d = project("fn f() -> int {\n  let x² = 1\n  return x²\n}"); cli(d, "check")
print(both("fn f() -> int {\n  let aﬁ = 1\n  let afi = 2\n  return aﬁ\n}", "f"))
T("9. nesting")
n = 21
src = "fn f() -> int {\n  var n = 0\n" + "".join("  "*(i+1) + f"for a{i} in [1] {{\n" for i in range(n)) + "n += 1\n" + "}\n"*n + "  return n\n}"
d = project(src); cli(d, "check"); print(both(src, "f"))
src = "fn f(x: int) -> int {\n  " + " else ".join(f"if x == {i} {{ return {i} }}" for i in range(100)) + " else { return -1 }\n}"
d = project(src); cli(d, "check"); print(both(src, "f", x=3))
src = "fn f() -> int { return " + " + ".join(["1"]*201) + " }"
d = project(src); cli(d, "check")
T("10. flow to a variant with fields")
P = """
enum State { open, paid(amount: int) }
table Bill { state: State = open, flow state: open -> paid }
operation make() -> ref Bill { return insert Bill {} }
operation pay(b: ref Bill, amount: int) {
  require b.state == open else not_open
  b.state = paid(amount)
}
"""
P = P.replace("open, flow", "open\n  flow")
d = project(P, explore={}); cli(d, "check")
