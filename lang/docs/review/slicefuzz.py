import sys, time, random
from h import *
from ifl.edit import apply
from ifl.syntax import walk, print_statement
import ifl.world as W
BASE="""enum S { new, busy, done }
table A { s: S = new, n: int = 1, flag: bool = false
  flow s: new -> busy, busy -> done | new }
table B { a: ref A, m: int = 0 }
effect go(a: ref A) -> ok | no
fn load(a: ref A) -> int { return sum(b.m for b in B where b.a == a) }
fn room(a: ref A) -> int { return a.n - load(a) }
fn half(x: int) -> int ensures result <= x or x < 0 { return x / 2 }
operation make(n: int) { require n > 0 else bad
  insert A { n: n } }
operation attach(a: ref A, m: int) { require m > 0 and m <= room(a) else full
  insert B { a: a, m: m } }
operation start(a: ref A) can go { require a.s == new else busy_
  a.s = busy
  perform go(a: a) { ok { a.s = done } no { a.s = new } unknown { a.flag = true } } }
operation settle() { for a in A where a.s == busy { if any(c in go where c.a == a) { a.s = done } else { a.s = new } } }
operation grow(a: ref A) { a.n = a.n + 1 }
operation drain(a: ref A) { var i = load(a)
  while i > 0 { i -= 1 }
  let q = 10 / a.n
  a.flag = q > 0 }
invariant fits: all a in A: load(a) <= a.n
invariant once: all a in A: count(c in go where c.a == a) <= 1
invariant done_ok: all a in A where a.s == done: any(c in go where c.a == a)
invariant known: all a in A: a.s in [new, busy, done]
law h(x: int) where x >= 0: half(x) >= 0
law k(s: S): s in [new, busy, done]
"""
base=parse_program(BASE); d=project(BASE, explore={"samples":{"n":[1,2],"m":[1]},"bounds":{"depth":3}})
P=Project(d); print(P.verify(base))
seed,secs=int(sys.argv[1]),float(sys.argv[2]); r=random.Random(seed); end=time.time()+secs; n=0; br=0; seen={}
swaps=[("==","!="),("<=","<"),("<=",">="),(">",">="),("+","-"),("new","done"),("busy","new"),("done","busy"),("1","0"),("1","-1"),("true","false"),("m","m + 1"),("a.n","a.n - 1"),(">","!="),("0","1"),("2","1")]
while time.time()<end:
    eds=[]
    for _ in range(r.randint(1,2)):
        k=r.random()
        if k<.75:
            name=r.choice([*base["operations"],*base["functions"]]); decl=base["operations"].get(name) or base["functions"][name]
            st=r.choice(list(walk(decl["body"]))); line=print_statement(st); o,w=r.choice(swaps)
            if r.random()<.2: eds.append({"edit":"delete","at":f"{name}/{st['id']}"})
            elif line.count(o): eds.append({"edit":"set","at":f"{name}/{st['id']} {o} => {w}"})
        else: eds.append(r.choice([{"edit":"add-value","at":"S extra"},{"edit":"add","at":"","content":"invariant z: all a in A: a.n >= 1"},{"edit":"add","at":"","content":"invariant z2: all a in A: not a.flag or a.s != new"},{"edit":"add","at":"","content":"operation zap(a: ref A) { a.n = a.n - 1 }"},{"edit":"add","at":"","content":"operation redo(a: ref A) { require a.s == busy else x\n a.s = new }"},{"edit":"delete","at":"settle"},{"edit":"delete","at":"grow"},{"edit":"delete","at":"known"}]))
    if not eds: continue
    try: new,prob=apply(base,eds)
    except Exception as e: print("CRASH in apply",eds,repr(e)); continue
    if prob: continue
    try: part=P.verify(new,Project._changed_names(base,new)); full=P.verify(new)
    except Exception as e: print("CRASH",eds,repr(e)[:200]); continue
    n+=1; br+=not full[0]
    if part[0]!=full[0]:
        key=str([x for x in full[1].split("\n") if "VIOL" in x or "BROK" in x])
        if key not in seen: seen[key]=1; print("MISSED" if part[0] else "FALSE", eds, "\n   full:", key)
print(n,"edits,",br,"broken by a full check")
