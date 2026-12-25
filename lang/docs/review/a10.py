from h import *
def T(s): print("\n=====", s)
T("47. str of a reference changes with a rename; int limits")
d=project("fn f(x: int) -> int {\n  var y = x\n  for i in range(0, 13) { \ny = y * y\n }\n  return y\n}"); 
try: cli(d,"call","f",'{"x": 10}')
except BaseException as e: print(repr(e)[:200])
T("48. rename local let onto a variant: behaviour is shown, commit goes through")
P = """
enum Status { open, closed }
operation close_all() { for t in T { t.s = closed } }
table T { s: Status = open }
operation make() { insert T {} }
operation shut(t: ref T) -> bool {
  let before = t.s
  t.s = closed
  return before == closed
}
"""
d=project(P); cli(d,"edit",stdin="rename shut.before closed"); cli(d,"show","shut")
T("49. flow variant with fields, smallest")
T("50. refused apply still writes")
lib="operation bad_one(name: text) {\n  emit delete $name\n}\n"
d=project("fn f() -> int { return 1 }", library__ifl=lib); print(sorted(p.name for p in d.rglob("*"))); cli(d,"edit","--dry-run",stdin="apply bad_one(name: nothing)"); print(sorted(p.name for p in d.rglob("*")))
T("51. law on enum: rename variant used by function: minimal, via real CLI")
