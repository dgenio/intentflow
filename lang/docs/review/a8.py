from h import *
def T(s): print("\n=====", s)
T("29b")
P = """
fn price(x: int) -> int { return x + 1 }
fn old_rate(x: int) -> int { return x + 1 }
"""
d = project(P); cli(d, "edit", stdin="""keep same(x: int): price(x) == old.price(x)
replace price
  fn price(x: int) -> int { return old_rate(x) }
replace old_rate
  fn old_rate(x: int) -> int { return x + 2 }""")
T("36. contracts: enum decode of keys; run on program with a hole; status json")
T("37. edit --since misses?")
T("38. law sample: single int")
d = project("fn fee(a: int) -> int { return if a > 1000 then -1 else a }\nlaw never_negative(a: int) where a >= 0: fee(a) >= 0"); cli(d, "check")
T("39. default samples in exploration: 0 and negative never tried")
P = """
table Account { balance: int = 10 }
operation open_account() { insert Account {} }
operation withdraw(a: ref Account, amount: int) {
  require amount <= a.balance else too_little
  a.balance -= amount
}
invariant never_more_than_paid_in: all a in Account: a.balance <= 10
"""
d = project(P); cli(d, "check"); cli(d, "run", '[{"call":"open_account","args":{}},{"call":"withdraw","args":{"a":"Account-1","amount":-5}}]')
T("40. for loops and text growth outside the budget")
import time
src = "fn f() -> int {\n  var s = \"a\"\n  for i in range(0, 24) { s = s + s }\n  return len(s)\n}"
t=time.time(); print(both(src,"f")); 
d = project("fn f() -> int {\n  var c = 0\n  for a in range(0, 4000) {\n for b in range(0, 4000) {\n c = b\n }\n }\n  return c\n}"); t=time.time(); cli(d,"call","f"); print(round(time.time()-t,1),"s, 16,000,000 steps, budget 1,000,000")
