from h import *
def T(s): print("\n=====", s)
T("29. a promise that holds only because the old helper replaces the new one")
P = """
fn price(x: int) -> int { return x + 1 }
fn old_price(x: int) -> int { return x + 1 }
"""
d = project(P); cli(d, "edit", stdin="""keep same(x: int): price(x) == old.price(x)
replace price
  fn price(x: int) -> int { return old_price(x) }
replace old_price
  fn old_price(x: int) -> int { return x + 2 }""")
cli(d, "call", "price", '{"x": 1}')
T("30. a promise across a new variant")
P = """
enum Shape { square(a: int), dot }
fn area(s: Shape) -> int { return match_area(s) }
fn match_area(s: Shape) -> int {
  match s {
    square(a) { return a * a }
    dot { return 0 }
  }
}
"""
d = project(P); cli(d, "edit", stdin="""keep same(a: int): area(square(a)) == old.area(square(a))
replace Shape
  enum Shape { square(a: int), dot, line(l: int) }
append match_area/s1.line
  return 0""")
d = project(P.replace("dot }","dot, line }",1).replace("dot { return 0 }","else { return 0 }")); cli(d, "edit", stdin="""keep same(a: int): area(square(a)) == old.area(square(a))
add-value Shape cross""")
T("31. version of an idiom does not cover a table it uses")
lib = """# adds a function that returns the limit
table Config { limit: int = 5 }
operation add_limit(name: text) {
  let c = insert Config {}
  emit add {
    fn $name() -> int { return $(c.limit) }
  }
}
"""
d = project("fn f() -> int { return 1 }", library__ifl=lib)
ok, t = cli(d, "idioms"); v = t.split("@")[1].split(":")[0]
(d/"library.ifl").write_text(lib.replace("= 5", "= 6")); cli(d, "idioms")
cli(d, "edit", stdin=f"apply add_limit@{v}(name: cap)"); 
T("32. edits and unicode line ends")
d = project("fn f() -> text { return \"a\" }"); cli(d, "edit", stdin='set f/s1 "a" => "a\u2028b"')
print(both('fn f() -> int { return len("a\u2028b") }', "f"))
T("33. a hole behind deep recursion")
d = project("fn f(n: int) -> int {\n  if n == 0 { return ?base }\n  return f(n - 1)\n}"); cli(d, "call", "f", '{"n": 3}'); cli(d, "call", "f", '{"n": 300}')
T("34. optional record in list of refs; try with -x")
T("35. rename of a routine with result/ensures")
P="fn f(x: int) -> int ensures result >= 0 {\n  let result = abs(x)\n  return result\n}"
d=project(P); cli(d,"check"); cli(d,"edit",stdin="rename f.result y")
