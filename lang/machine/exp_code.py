"""Step 2: compounds found on real programs, against ordinary compression and against random compounds.

python -m machine.exp_code sizes | execution | clocks | sweep     writes results/code-*.json, each under two minutes
python -m machine.exp_code report                                 prints the tables from these files
"""
import json
import math
import re
import sys
import time
import zlib
from pathlib import Path
from random import Random

from . import alt, programs as P
from .codec import encode, instruction_sizes, train
from .compounds import compress, discover, random_table
from .core import MACHINES, PURE, SIGNATURES
from .stats import interval, mean, show

KINDS = tuple(SIGNATURES)
FOUND_ON = sorted(Random(0).sample(P.FAMILIES, 5))
HELD_OUT = [f for f in P.FAMILIES if f not in FOUND_ON]
RESULTS = Path(__file__).parent / "results"
COUNT = 16


def text(program):
    """Assembly as a model would read or write it."""
    prefix = {"stack": "", "register": "r", "flow": "n"}[program.kind]
    show_one = lambda x: str(x[0]) if isinstance(x, tuple) else f"{prefix}{x}"
    lines = [" ".join([op.replace("#", "c"), *map(show_one, xs)]) for op, *xs in program.code]
    if program.kind == "flow":
        lines = [f"n{i} = {line}" for i, line in enumerate(lines)]
    return "\n".join(lines) + "\n"


def lexemes(s):
    """A stand-in for tokens that needs no vocabulary: words, digit groups of up to three, and other characters."""
    return len(re.findall(r"[A-Za-z_]+|\d{1,3}|[^\sA-Za-z0-9_]", s))


def symbols(program):
    """Prediction steps for a model with this machine's own vocabulary: one per opcode and one per operand."""
    return sum(map(len, program.code))


def _traffic(kind, body, operands):
    """Slots and stack cells read and written by one instruction. Values made and used inside a compound are free."""
    if kind == "stack":
        depth = low = slots = 0
        for op, *_ in body:
            takes = 3 if op == "sel" else 2 if op in PURE or op == "store" else op in ("set", "load", "if", "while", "ret")
            gives = op in PURE or op in ("const", "get", "load")
            slots += op in ("get", "set")
            depth -= takes
            low = min(low, depth)
            depth += gives
        return slots + depth - 2 * low
    reads, written = set(), set()
    for op, *xs in body:
        real = [operands[int(x[1:])] if isinstance(x, str) else x for x in xs]
        writes = SIGNATURES[kind][op][:1] == "x"
        reads |= {x for x in real[writes:] if isinstance(x, int) and x not in written}
        written |= set(real[:writes])
    return len(reads) + len(written)


def profile(program, cases):
    """What running the program costs, summed over the cases, counted on the reference machine."""
    out = dict.fromkeys(("operations", "payload", "dispatches", "operand_traffic", "memory_accesses", "bytes_fetched"), 0)
    lead, sizes = program.flat()[1], instruction_sizes(program)
    base = {op: ((op, *(f"h{i}" for i in range(len(k)))),) for op, k in SIGNATURES[program.kind].items()}
    for args, mem in cases:
        m = MACHINES[program.kind](program, args, mem)
        assert m.run()[0] == "ok"
        hits = [h for h, first in zip(m.hits, lead) if first]
        out["operations"] += m.steps
        out["payload"] += sum(h for h, ins in zip(m.hits, m.code) if ins[0] in PURE or ins[0] in ("load", "store"))
        out["dispatches"] += sum(hits)
        out["memory_accesses"] += sum(h for h, ins in zip(m.hits, m.code) if ins[0] in ("load", "store"))
        out["bytes_fetched"] += sum(h * s for h, s in zip(hits, sizes))
        if program.kind == "flow":
            out["operand_traffic"] += m.traffic - 2 * (sum(m.hits) - sum(hits))
            out["rounds"] = out.get("rounds", 0) + m.rounds
            out["peak_waiting"] = max(out.get("peak_waiting", 0), m.peak)
        else:
            out["operand_traffic"] += sum(h * _traffic(program.kind, base.get(ins[0]) or program.table.body(ins[0]), ins[1:])
                                          for h, ins in zip(hits, program.code))
    return out


def deflated(data, dictionary=b""):
    z = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=dictionary) if dictionary else zlib.compressobj(9, zlib.DEFLATED, -15)
    return min(len(data), len(z.compress(data) + z.flush()))


def built():
    return {name: P.build(name)[0] for name in P.NAMES}


def weights_of(programs, names):
    """How often each operation runs, as a share of its program, so that no program dominates."""
    out = []
    for p, name in zip(programs, names):
        hits = [0] * len(p.code)
        for args, mem in P.cases(name):
            m = MACHINES[p.kind](p, args, mem)
            m.run()
            hits = [a + b for a, b in zip(hits, m.hits)]
        out.append([h / sum(hits) for h in hits])
    return out


def tables_for(kind, all_, names, draws=10, count=COUNT):
    seen = [all_[n][kind] for n in names]
    return {"found, for size": [discover(seen, count)],
            "found, for dispatches": [discover(seen, count, "dispatch", weights_of(seen, names))],
            "random": [random_table(seen, count, Random(f"{kind}/{i}")) for i in range(draws)]}


def code_sizes(all_):
    """Leave one family out: every program is measured with a table and a model that never saw its family."""
    rows = {}
    for kind in KINDS:
        rows[kind] = {}
        put = lambda label, form, name, v: rows[kind].setdefault(f"{label} | {form}", {}).__setitem__(name, v)
        table_cost = {}
        for family in P.FAMILIES:
            names = [n for n in P.NAMES if P.FAMILY[n] != family]
            seen = [all_[n][kind] for n in names]
            model, dictionary = train(seen), b"".join(encode(p) for p in seen)
            tables = tables_for(kind, all_, names, 3)
            models = {label: train([compress(p, ts[0]) for p in seen]) for label, ts in tables.items() if len(ts) == 1}
            for label, ts in tables.items():
                table_cost.setdefault(label, []).extend(len(t.data()) for t in ts)
            for name in (n for n in P.NAMES if P.FAMILY[n] == family):
                p = all_[name][kind]
                for form in ("byte", "packed"):
                    put("base", form, name, len(encode(p, form)))
                put("base", "deflate", name, deflated(encode(p)))
                put("base", "deflate, dictionary", name, deflated(encode(p), dictionary))
                put("base", "range, no model", name, len(encode(p, "range")))
                put("base", "range, model", name, len(encode(p, "range", model)))
                put("base", "symbols", name, symbols(p))
                put("base", "instructions", name, len(p.code))
                for label, ts in tables.items():
                    qs = [compress(p, t) for t in ts]
                    for form in ("byte", "packed"):
                        put(label, form, name, mean([len(encode(q, form)) for q in qs]))
                    if len(ts) == 1:
                        put(label, "range, model", name, len(encode(qs[0], "range", models[label])))
                    put(label, "symbols", name, mean([symbols(q) for q in qs]))
                    put(label, "instructions", name, mean([len(q.code) for q in qs]))
        rows[kind]["table_bytes"] = {k: mean(v) for k, v in table_cost.items()}
        rows[kind]["model_contexts"] = len(model.counts)
    return rows


def execution(all_, random_draws=10):
    """The main split: tables from five families, programs from the other four."""
    out, names = {}, [n for n in P.NAMES if P.FAMILY[n] in HELD_OUT]
    for kind in KINDS:
        tables = {"base": [None], **tables_for(kind, all_, [n for n in P.NAMES if P.FAMILY[n] in FOUND_ON], random_draws)}
        for label, ts in ((label, ts) for label, ts in tables.items() if ts):
            for name in names:
                runs = []
                for t in ts:
                    q = compress(all_[name][kind], t) if t else all_[name][kind]
                    runs.append(profile(q, P.cases(name)))
                out.setdefault(f"{kind} | {label}", {})[name] = {k: mean([x[k] for x in runs]) for k in runs[0]}
    return out


def clocks(all_, rounds=9):
    """Microseconds per run on the held-out programs, in Python and (if installed) inside wasm; and time to decode.

    Every round measures everything once and the fastest round counts, as other work shares the machine."""
    names = [n for n in P.NAMES if P.FAMILY[n] in HELD_OUT]
    found_on = [n for n in P.NAMES if P.FAMILY[n] in FOUND_ON]
    jobs, versions, note = [], {}, "ok"         # jobs: (row, column, program, function, runs in one call)
    for kind in KINDS:
        versions[kind] = {"base": {n: all_[n][kind] for n in P.NAMES}}
        for label, ts in tables_for(kind, all_, found_on, 3).items():
            for i, t in enumerate(ts):
                versions[kind][label + f" {i + 1}" * (len(ts) > 1)] = {n: compress(all_[n][kind], t) for n in P.NAMES}
        for label, ps in versions[kind].items():
            t, row = ps[names[0]].table, f"{kind} | {label}"
            known = {t.id: list(zip(t.kinds, t.bodies))} if t else {}
            for n in names:
                data, packed, cases = encode(ps[n]), encode(ps[n], "packed"), P.cases(n)
                code = alt.Code(data, known)
                jobs += [(row, "python", n, lambda code=code, cases=cases: [code.run(*c) for c in cases], len(cases)),
                         (row, "decode", n, lambda data=data, known=known: alt.Code(data, known), 1),
                         (row, "decode packed", n, lambda packed=packed, known=known: alt.Code(packed, known), 1)]
    try:
        jobs += _wasm_jobs(all_, versions, names)
    except ImportError:
        note = "wasmtime is not installed: no wasm times"
    out = {}
    for _ in range(rounds):
        for row, column, n, run, runs in jobs:
            began = time.perf_counter()
            run()
            took = (time.perf_counter() - began) / runs * 1e6
            cell = out.setdefault(row, {}).setdefault(column, {})
            cell[n] = min(took, cell.get(n, took))
    return out, note


def _wasm_jobs(all_, versions, names, repeat=2000):
    from . import wasm
    texts, forms, jobs = {}, {}, []
    for kind in ("stack", "register"):
        for n in names:
            texts[f"{kind}_{n}"] = wasm.direct(all_[n][kind], f"{kind}_{n}")
        for i, ps in enumerate(versions[kind].values()):
            texts[f"i{i}_{kind}"], forms[f"i{i}_{kind}"] = wasm.interpreter(list(ps.values()), f"i{i}_{kind}")
    module = wasm.Module(texts)
    for kind in ("stack", "register"):
        for n in names:
            args, mem = P.cases(n)[0]
            todo = [(f"{kind} | compiled to wasm", f"{kind}_{n}", b"")]
            todo += [(f"{kind} | {label}", f"i{i}_{kind}", wasm.code_words(ps[n], forms[f"i{i}_{kind}"]))
                     for i, (label, ps) in enumerate(versions[kind].items())]
            for row, function, code in todo:
                assert module.run(function, args, mem, code) == P.oracle(n, args, mem)
                jobs.append((row, "wasm interpreter", n, lambda f=function, a=args, m=mem, c=code: module.run(f, a, m, c, repeat),
                             repeat))
    return jobs


def sweep(all_):
    """How size falls with the number of compounds, table included, for one and for many programs per table."""
    out, names = {}, [n for n in P.NAMES if P.FAMILY[n] in FOUND_ON]
    for kind in KINDS:
        for count in (0, 4, 8, 16, 32, 64):
            t = discover([all_[n][kind] for n in names], count)
            for part, group in (("found on", names), ("held out", [n for n in P.NAMES if n not in names])):
                qs = [compress(all_[n][kind], t) if t.bodies else all_[n][kind] for n in group]
                out[f"{kind} | {count} | {part}"] = {"used": len(t.bodies), "table": len(t.data()), **{
                    f: sum(len(encode(q, f)) for q in qs) for f in ("byte", "packed")}}
    return out


def ratio(new, old):
    """Geometric means would hide the total; this is the total ratio, with an interval over programs."""
    names = list(old)
    r, draws = Random(0), []
    for _ in range(1000):
        pick = r.choices(names, k=len(names))
        draws.append(sum(new[n] for n in pick) / sum(old[n] for n in pick))
    draws.sort()
    return [round(sum(new.values()) / sum(old.values()), 3), round(draws[24], 3), round(draws[974], 3)]


def total(per):
    return sum(per.values())


def report_sizes(sizes):
    rows, made = [], []
    for kind, s in sizes.items():
        for key in s:
            label, _, form = key.partition(" | ")
            if not form or form in ("symbols", "instructions"):
                continue
            with_model = form == "range, model"
            cost = s["table_bytes"].get(label, 0) + with_model * s["model_contexts"]
            plain = total(s[f"base | {'packed' if with_model else form}"])
            saved = (plain - total(s[key])) / len(P.NAMES)
            pays = "-" if not cost else math.ceil(cost / saved) if saved > 0 else "never"
            rows.append([kind, label, form, round(total(s[key])), ratio(s[key], s["base | byte"]), round(cost) or "-", pays])
        for label in ("base", "found, for size", "found, for dispatches", "random"):
            made.append([kind, label, *(round(total(s[f"{label} | {k}"])) for k in ("instructions", "symbols"))])
    show("Stored bytes, 36 programs, each measured with a table or model that never saw its family",
         ["machine", "instructions", "encoding", "bytes", "relative to base, byte form", "table or model bytes",
          "programs until it pays, against the same encoding (range: against packed)"], rows)
    show("Prediction steps, 36 programs, tables as above",
         ["machine", "instructions", "number of instructions", "symbols: opcodes and operands"], made)


def report_tokens():
    """Counted once with a public byte-pair vocabulary of 200,000 entries, on `text`; lexemes need no vocabulary."""
    tokens, all_ = json.loads((RESULTS / "tokens.json").read_text()), built()
    lex = {"source": sum(lexemes(P.source(n)) for n in P.NAMES),
           **{k: sum(lexemes(text(all_[n][k])) for n in P.NAMES) for k in KINDS}}
    show("Tokens that a language model sees, 36 programs", ["text", "tokens", "lexemes"],
         [[k, sum(v[k] for v in tokens.values()), lex.get(k, "-")] for k in tokens["gcd"]])


def report_sweep(sweep_):
    show("Size against the number of compounds, bytes for all programs of the part",
         ["machine", "asked for", "part", "found", "table", "byte form", "packed", "packed and table"],
         [[*key.split(" | "), v["used"], v["table"], v["byte"], v["packed"], v["packed"] + v["table"]]
          for key, v in sweep_.items()])


def report_execution(ex):
    columns, rows = ("operations", "payload", "dispatches", "operand_traffic", "memory_accesses", "bytes_fetched"), []
    for key, per in ex.items():
        dispatches, base = ({n: v["dispatches"] for n, v in x.items()} for x in (per, ex[f"{key.split(' | ')[0]} | base"]))
        rows.append([*key.split(" | "), *(round(sum(v[k] for v in per.values())) for k in columns), ratio(dispatches, base)])
    show("Execution of the held-out programs (8 inputs each, all results correct)",
         ["machine", "instructions", "base operations", "of these arithmetic or memory", "dispatches", "operand traffic",
          "data accesses", "bytes fetched", "dispatches, relative"], rows)
    flow = ex["flow | base"].values()
    print(f"\nflow, base: {sum(v['operations'] for v in flow) / sum(v['rounds'] for v in flow):.1f} operations per round; "
          f"at most {max(v['peak_waiting'] for v in flow):.0f} values waiting at once")


def report_clocks(clocks_):
    rows, (times, wasm) = [], clocks_
    for key, per in times.items():
        base, row = times[f"{key.split(' | ')[0]} | base"], key.split(" | ")
        for k in ("python", "wasm interpreter", "decode", "decode packed"):
            v = per.get(k)
            if not v or per is base:
                row.append(f"1 = {mean(list(v.values())):.3g} us" if v else "-")
            else:
                row.append([round(math.exp(x), 2) for x in interval([math.log(v[n] / base[k][n]) for n in v])])
        rows.append(row)
    show(f"Wall-clock on the held-out programs, relative to base: geometric mean over 16 programs (wasm: {wasm})",
         ["machine", "instructions", "Python interpreter", "interpreter in wasm", "decode, byte", "decode, packed"], rows)


SECTIONS = {"sizes": code_sizes, "execution": execution, "clocks": clocks, "sweep": sweep}


REPORTS = {"sizes": report_sizes, "execution": report_execution, "clocks": report_clocks, "sweep": report_sweep}


def main(what):
    if what == "report":
        report_tokens()
        for name, print_tables in REPORTS.items():
            print_tables(json.loads((RESULTS / f"code-{name}.json").read_text()))
    else:
        (RESULTS / f"code-{what}.json").write_text(json.dumps(SECTIONS[what](built()), indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
