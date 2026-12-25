from h import *
import time, subprocess
def T(s): print("\n=====", s)
T("21. step budget")
src = """
fn f(n: int) -> int {
  var c = 0
  for a in range(0, n) {
    for b in range(0, n) {
      c += 1
    }
  }
  return c
}
fn g(n: int) -> int { return sum(1 for a in range(0, n)) }
"""
t = time.time(); print(both(src, "f", n=1100), round(time.time()-t,1), "s: 1,210,000 loop steps against a budget of 1,000,000")
src = "fn f(n: int) -> int { return if n == 0 then 0 else 1 + f(n - 1) }"
for n in (200, 300, 400, 900, 1100): print(n, both(src, "f", n=n))
src = "fn f(n: int) -> text { return str(n * n) }"
print(both("fn f() -> int {\n  var x = 10\n  var i = 0\n  while i < 13 {\n    x = x * x\n    i += 1\n  }\n  return len(str(x))\n}", "f"))
T("22. rule weakened through the function it uses")
P = """
table T { n: int = 0 }
fn valid(n: int) -> bool { return n >= 0 }
operation make() { insert T {} }
operation bump(t: ref T, amount: int) { t.n += amount }
invariant fine: all t in T: valid(t.n)
"""
d = project(P); cli(d, "edit", stdin="replace valid\n  fn valid(n: int) -> bool { return true }\nreplace bump\n  operation bump(t: ref T, amount: int) { t.n -= amount }")
T("23. malformed input to the command line")
d = project(P)
cli(d, "run", '[{"call":"make"}]'); cli(d, "run", '{"call":"make"}'); cli(d, "call", "valid", "5"); cli(d, "call", "valid", "[]")
cli(d, "try", "?x", "1"); cli(d, "deps", "T.zzz"); cli(d, "note", "question", "x", "--about", "nope")
(d/"explore.json").write_text('{"bounds": {"dept": 3}}'); cli(d, "check")
(d/"explore.json").write_text('{"seed": [{"call": "nope", "args": {}}]}'); cli(d, "check")
(d/"tests.json").write_text('[{"steps": [{"call": "make", "args": {}, "returns": 3}]}]'); cli(d, "check")
T("24. MCP server")
d = project("fn half(a: int) -> int { return a / 2 }\nlaw l(a: int, b: int) where a / b > 1: half(a) >= 0")
req = "\n".join(json.dumps({"jsonrpc":"2.0","id":i,"method":"tools/call","params":{"name":n,"arguments":a}}) for i,(n,a) in enumerate([("check",{}),("overview",{})]))
r = subprocess.run([sys.executable,"-m","ifl","-C",str(d),"mcp"],input=req,capture_output=True,text=True,cwd=HERE.parents[1])
print("stdout:", r.stdout[:300], "\nstderr:", r.stderr[-300:], "\nexit", r.returncode)
T("25. facts: fails")
P = """
table T { n: int = 0 }
operation touch(t: ref T?) -> int { return 1 }
fn first(ts: [ref T]) -> int {
  match find(t in ts) { some(t) { return t.n } none { return 0 } }
}
"""
d = project(P); cli(d, "deps", "touch"); cli(d, "call", "touch", '{"t":"T-9"}'); cli(d, "call", "first", '{"ts":["T-9"]}')
