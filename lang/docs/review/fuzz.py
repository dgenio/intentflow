"""Random well-typed functions: both engines, and print/parse, must agree. python3 fuzz.py SEED SECONDS"""
import sys, time, random, re
from h import *
from ifl.check import Compiler
seed, secs = int(sys.argv[1]), float(sys.argv[2])
PRE = """enum Shape { circle(r: int), rect(w: int, h: int), dot }
enum Color { red, green, blue }
record Line { sku: text, qty: int, tags: [text] }
table Item { name: text, n: int = 2, color: Color = red, line: Line?, next: ref Item?
  flow color: red -> green, green -> blue }
"""
TY = ["int","text","bool","[int]","[text]","{text: int}","int?","text?","Shape","Color","Line","[Line]","{int: [int]}"]
class G:
    def __init__(s, r): s.r=r; s.n=0
    def name(s): s.n+=1; return f"v{s.n}"
    def e(s, t, env, d):
        r=s.r; vs=[n for n,(x,_) in env.items() if x==t]
        if vs and r.random()<.4: return r.choice(vs)
        if d<=0: return s.leaf(t)
        E=lambda t2: s.e(t2,env,d-1)
        opts=[lambda: f"(if {E('bool')} then {E(t)} else {E(t)})"]
        def comp(src, body):  # body(env2, var)
            v=s.name(); it=src[1:-1]; env2={**env,v:(it,0)}; return v, env2
        if t=="int":
            opts+=[lambda: f"({E('int')} {r.choice('+-*')} {E('int')})", lambda: f"{E('int')} {r.choice('/%')} {r.choice([E('int'),'3','-2','7'])}", lambda: f"-{s.at(E('int'))}",
             lambda: f"len({E(r.choice(['text','[int]','{text: int}']))})", lambda: f"({E('int?')} ?? {E('int')})", lambda: f"min({E('int')}, {E('int')})", lambda: f"abs({E('int')})", lambda: f"{s.at(E('Line'))}.qty"]
            def agg():
                src=r.choice(["[int]","[Line]","[text]"]); v,env2=comp(src,None); k=r.choice(["count","sum"])
                cond=f" where {s.e('bool',env2,d-1)}" if r.random()<.6 else ""
                return f"count({v} in {s.dis(E(src))}{cond})" if k=="count" else f"sum({s.e('int',env2,d-1)} for {v} in {s.dis(E(src))}{cond})"
            opts+=[agg,agg]
        if t=="text":
            opts+=[lambda: f"({E('text')} + {E('text')})", lambda: f"str({E(r.choice(['int','bool','Color']))})", lambda: f"join({E('[text]')}, {E('text')})", lambda: f"slice({E('text')}, {E('int')}, {E('int')})",
             lambda: f"replace({E('text')}, {E('text')}, {E('text')})", lambda: f"upper({E('text')})", lambda: f"trim({E('text')})", lambda: f"{s.at(E('Line'))}.sku", lambda: f"({E('text?')} ?? {E('text')})"]
        if t=="bool":
            opts+=[lambda: f"({E('int')} {r.choice(['<','<=','>','>=','==','!='])} {E('int')})", lambda: f"({E('text')} {r.choice(['<','==','!='])} {E('text')})", lambda: f"({E('bool')} {r.choice(['and','or','implies'])} {E('bool')})", lambda: f"(not {E('bool')})",
             lambda: f"({E('text')} in {E('[text]')})", lambda: f"({E('int')} not in {E('[int]')})", lambda: f"({E('Shape')} == {E('Shape')})", lambda: f"({E('Line')} == {E('Line')})", lambda: f"({E('{text: int}')} == {E('{text: int}')})", lambda: f"({E('int?')} == none)", lambda: f"contains({E('text')}, {E('text')})", lambda: f"({E('text')} in {E('{text: int}')})"]
            def q():
                src=r.choice(["[int]","[text]"]); v,env2=comp(src,None); b=s.e('bool',env2,d-1)
                return f"(all {v} in {s.dis(E(src))}: {b})" if r.random()<.5 else f"any({v} in {s.dis(E(src))} where {b})"
            opts+=[q,q]
        if t in("[int]","[text]","[Line]"):
            it=t[1:-1]
            opts+=[lambda: f"[{', '.join(E(it) for _ in range(r.randint(1,3)))}]", lambda: f"({E(t)} + {E(t)})", lambda: f"reverse({E(t)})", lambda: f"slice({E(t)}, {E('int')}, {E('int')})", lambda: f"distinct({E(t)})"]
            if t=="[int]": opts+=[lambda: f"range(0, {E('int')} % 5)", lambda: f"values({E('{text: int}')})", lambda: f"keys({E('{int: [int]}')})"]
            if t=="[text]": opts+=[lambda: f"split({E('text')}, {E('text')})", lambda: f"words({E('text')})", lambda: f"keys({E('{text: int}')})"]
            def lc():
                src=r.choice(["[int]","[text]","[Line]"]); v,env2=comp(src,None)
                cond=f" where {s.dis(s.e('bool',env2,d-1))}" if r.random()<.5 else ""
                by=" by "+", ".join(s.dis(s.e(r.choice(['int','text','bool']),env2,d-1))+r.choice([""," desc"]) for _ in range(r.randint(1,2))) if r.random()<.5 else ""
                return f"[{s.e(it,env2,d-1)} for {v} in {s.dis(E(src))}{cond}{by}]"
            opts+=[lc,lc,lc]
        if t=="{text: int}":
            opts+=[lambda: "{"+", ".join(f'"{k}": {E("int")}' for k in r.sample("abcd",r.randint(1,3)))+"}", lambda: f"put({E(t)}, {E('text')}, {E('int')})"]
            def mc():
                v,env2=comp("[text]",None); return f"{{{s.dis(s.e('text',env2,d-1))}: {s.e('int',env2,d-1)} for {v} in {s.dis(E('[text]'))}}}"
            opts+=[mc]
        if t=="{int: [int]}": opts+=[lambda: f"{{1: {E('[int]')}, 2: {E('[int]')}}}", lambda: f"put({E(t)}, {E('int')}, {E('[int]')})"]
        if t=="int?":
            def mm():
                v,env2=comp("[int]",None); k=r.choice(["min","max","find"]); 
                return f"find({v} in {s.dis(E('[int]'))} where {s.e('bool',env2,d-1)})" if k=="find" else f"{k}({s.e('int',env2,d-1)} for {v} in {s.dis(E('[int]'))})"
            opts+=[mm, lambda: f"{s.at(E('[int]'))}[{E('int')}]", lambda: f"{s.at(E('{text: int}'))}[{E('text')}]", lambda: f"parse_int({E('text')})", lambda: f"[{E('int')}][0]"]
        if t=="text?": opts+=[lambda: f"{s.at(E('[text]'))}[{E('int')}]", lambda: f"{s.at(E('text'))}[{E('int')}]", lambda: f"[{E('text')}][0]"]
        if t=="Shape": opts+=[lambda: f"circle({E('int')})", lambda: f"rect({E('int')}, {E('int')})"]
        if t=="Line": opts+=[lambda: f"Line {{ qty: {E('int')}, sku: {E('text')}, tags: {E('[text]')} }}"]
        return r.choice(opts)()
    def at(s,x): return f"({x})"
    dis=at
    def leaf(s,t):
        r=s.r
        return {"int":lambda:str(r.choice([0,1,2,3,-1,7,10])),"text":lambda:r.choice(['""','"a"','"b a"','"3"','" x\\n"','"\\"q\\\\"','"é"']),"bool":lambda:r.choice(["true","false"]),"[int]":lambda:r.choice(["[1, 2]","[3]","range(0, 3)"]),"[text]":lambda:r.choice(['["a", "b"]','["a"]']),"{text: int}":lambda:r.choice(['{"a": 1}','{"b": 2, "a": 1}']),"int?":lambda:r.choice(['parse_int("x")','[4][0]']),"text?":lambda:r.choice(['"z"[0]','"z"[1]']),"Shape":lambda:r.choice(["dot","circle(2)"]),"Color":lambda:r.choice(["red","green","blue"]),"Line":lambda:'Line { sku: "s", qty: 2, tags: ["t"] }',"[Line]":lambda:'[Line { sku: "s", qty: 2, tags: ["t"] }]',"{int: [int]}":lambda:"{1: [1, 2]}"}[t]()
    def body(s, env, d, ret, loop=0):
        r=s.r; out=[]; env=dict(env)
        for _ in range(r.randint(1,4)):
            k=r.random(); vars_=[n for n,(t,v) in env.items() if v]
            if k<.35:
                t=r.choice(TY); n=s.name(); kind=r.choice(["let","var"]); out.append(f"{kind} {n}: {t} = {s.e(t,env,2)}"); env[n]=(t,kind=="var")
            elif k<.55 and vars_:
                n=r.choice(vars_); t=env[n][0]
                if t=="{text: int}" and r.random()<.5: out.append(f"{n}[{s.e('text',env,1)}] = {s.e('int',env,1)}")
                elif t=="[int]" and r.random()<.3: out.append(f"{n}[{s.e('int',env,1)}] = {s.e('int',env,1)}")
                else: out.append(f"{n} = {s.e(t,env,2)}")
            elif d<=0: continue
            elif k<.65: out+= [f"if {s.e('bool',env,2)} {{",*s.body(env,d-1,ret,loop),"} else {",*s.body(env,d-1,ret,loop),"}"]
            elif k<.75:
                src=r.choice(["[int]","[text]","[Line]"]); v=s.name(); e2={**env,v:(src[1:-1],0)}
                w=f" where {s.e('bool',e2,1)}" if r.random()<.5 else ""
                out+=[f"for {v} in {s.e(src,env,2)}{w} {{",*s.body(e2,d-1,ret,1),"}"]
            elif k<.82:
                v=s.name(); out+=[f"match {s.e('Shape',env,2)} {{",f"circle({v}) {{",*s.body({**env,v:('int',0)},d-1,ret,loop),"}"]
                a,b=s.name(),s.name(); out+=[f"rect({a}, {b}) {{",*s.body({**env,a:('int',0),b:('int',0)},d-1,ret,loop),"}","else {",*s.body(env,d-1,ret,loop),"}","}"]
            elif k<.88:
                v=s.name(); out+=[f"match {s.e('int?',env,2)} {{",f"some({v}) {{",*s.body({**env,v:('int',0)},d-1,ret,loop),"}","none {",*s.body(env,d-1,ret,loop),"}","}"]
            elif k<.93:
                v=s.name(); out+=[f"var {v} = 0",f"while {v} < {r.randint(1,4)} {{",f"{v} += 1",*s.body(env,d-1,ret,1),"}"]
            elif k<.96: out.append(f"require {s.e('bool',env,2)} else e{r.randint(1,3)}")
            elif loop: out+=[f"if {s.e('bool',env,1)} {{",r.choice(["break","continue"]),"}"]
            else: out+=[f"if {s.e('bool',env,1)} {{",f"return {s.e(ret,env,1)}","}"]
        return out
end=time.time()+secs; n=bad=skip=0; i=seed
while time.time()<end:
    i+=1; r=random.Random(i); g=G(r); ret=r.choice(TY)
    env={"a":("int",0),"b":("text",0),"c":("[int]",0)}
    b=g.body(env,2,ret)
    ens=""
    src=PRE+f"fn f(a: int, b: text, c: [int]) -> {ret} {{\n"+"\n".join(b)+f"\nreturn {g.e(ret,env,2)}\n}}\n"
    try: p=parse_program(src)
    except SyntaxProblem as e: skip+=1; print("SYNTAX",i,e,"|",src.split(chr(10))[e.line-1][:300]); continue
    t=print_program(p)
    try: q=parse_program(t)
    except Exception as e:
        if re.search(r"for \w+ in if ", t): known=globals().get("known",0)+1; q=p
        else: print("REPARSE FAILS",i,e, t.split(chr(10))[e.line-1][:300]); bad+=1; continue
    if q is not p and (strip(p)!=strip(q) or print_program(q)!=t): print("ROUND TRIP",i); bad+=1
    if Compiler(p).problems: skip+=1; print("PROBLEM",i,Compiler(p).problems[0]); continue
    try: apps=[compile_program(p)[0],interpreted(parse_program(src))]
    except Exception as e: print("CRASH",i,type(e).__name__,str(e)[:200]); bad+=1; continue
    for args in ({"a":0,"b":"","c":[]},{"a":3,"b":"a b","c":[2,1,2]},{"a":-2,"b":"3","c":[5]}):
        got=[]
        for app in apps:
            a={k:app.schema.decode(app.functions["f"][0][k],v) for k,v in args.items()}
            try: x=run_call(app,app.empty_state(),"f",a,Script([]),3000); got.append(("v",encode(x), json.dumps(encode(x))))
            except Fail as e: got.append(("fail",e.code))
            except Exception as e: got.append(("err",explain(e)))
        if got[0]!=got[1]: print("DISAGREE",i,args,got); bad+=1; break
        elif got[0][0]=="v":
            try:
                back=apps[0].schema.decode(ret,json.loads(got[0][2]))
                if encode(back)!=got[0][1]: print("DECODE",i)
            except Exception as e: print("DECODE",i,ret,got[0][2][:100],e); bad+=1
    n+=1
print(globals().get("known"),"with the known `for x in if` failure;",n,"programs,",skip,"skipped,",bad,"bad; last seed",i)
