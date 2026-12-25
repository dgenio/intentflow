"""Run from `lang/`: python -m pytest -q machine/test_machine.py"""
from random import Random

import pytest

from . import alt, programs as P
from .codec import FORMS, KINDS, UnknownTable, decode, encode, encode_for, instruction_sizes, train
from .compounds import compress, discover, random_table
from .core import MACHINES, SIGNATURES, Invalid, Program, replay, run
from .evolve import STRAIGHT, WITH_MEMORY, Space, Straight, operand
from .translate import flow_to_register, register_to_stack

BUILT = {name: P.build(name)[0] for name in P.NAMES}


def alt_tables(*tables):
    return {t.id: list(zip(t.kinds, t.bodies)) for t in tables}


def random_program(r, kind, table=None):
    """Any instructions, with control markers that nest."""
    space, nslots = Space(kind, WITH_MEMORY[kind], table=table), r.randint(1, 6)
    if kind == "flow":
        n = r.randint(1, 14)
        # no store: accesses that a program leaves unordered may differ between two correct schedules
        ops = [op for op in SIGNATURES["flow"] if op not in ("store", "out")] 
        ops += [op for op in space.ops if op[0] == "#"]
        ops = [op for op in ops if not (op[0] == "#" and any(o[0] == "store" for o in table.body(op)))]
        code = [(op, *(operand(r, k, n) for k in space.signature[op])) for op in r.choices(ops, k=n - 1)]
        return Program("flow", n, (*code, ("out", operand(r, "s", n))), table)

    def block(depth):
        out = []
        for _ in range(r.randint(1, 6)):
            what = r.random()
            test = lambda op: (op, *(operand(r, k, nslots) for k in space.signature[op]))
            if depth < 3 and what < .12:
                out += [test("if"), *block(depth + 1), *([("else",), *block(depth + 1)] if r.random() < .5 else []), ("end",)]
            elif depth < 3 and what < .22:
                out += [("loop",), *block(depth + 1), test("while"), *block(depth + 1), ("end",)]
            else:
                ins = space.instruction(r, nslots)
                if ins[0][0] == "#" and any(o[0] in ("if", "loop", "else", "end", "while") for o in table.body(ins[0])):
                    continue
                out.append(ins)
        return out
    end = [("ret", *(operand(r, k, nslots) for k in space.signature["ret"]))] if r.random() < .9 else []
    code = [("const", (3,))] * 3 * (kind == "stack") + block(0) + end
    return Program(kind, nslots, tuple(code), table)


def same(a, b, kind):
    """Two schedules of a graph may meet different traps first; they agree on whether there is a result."""
    return a == b or kind == "flow" and a[0] != "ok" and b[0] != "ok"


@pytest.mark.parametrize("kind", KINDS)
def test_two_implementations_agree_on_random_programs(kind):
    r = Random(1)
    table = discover([BUILT[n][kind] for n in P.NAMES[::2]], 12)
    endings = {}
    for i in range(1500):
        p = random_program(r, kind, table if i % 2 else None)
        args, mem = [r.randint(-9, 9) for _ in range(r.randint(0, 3))], [r.randint(-9, 9) for _ in range(8)]
        limit = r.choice((20, 60, 300))
        want = run(p, args, mem, limit)
        if table and i % 4 == 3 and kind != "flow":
            p = compress(p, table)      # also reaches compounds that end in a branch
        for form in ("byte", "packed"):
            data = encode(p, form)
            assert decode(data, [table]) == p
            got = alt.Code(data, alt_tables(table)).run(args, mem, limit)
            assert same(got, want, kind), (p, args, mem, limit)
        endings[want[0]] = endings.get(want[0], 0) + 1
    assert endings["ok"] > 200 and len(endings) >= 4, endings


def test_every_translation_keeps_the_results_that_python_gives():
    for name, built in BUILT.items():
        back = register_to_stack(built["register"])
        for args, mem in P.cases(name, 4):
            want = P.oracle(name, args, mem)
            for p in (*built.values(), back):
                assert run(p, args, mem) == want, (name, p.kind)
                assert alt.Code(encode(p)).run(args, mem) == want, (name, p.kind)


def test_constant_conditions_become_graphs_too():
    from . import ir
    from .translate import register_to_flow, stack_to_register
    source = "def f(a):\n    b = 3\n    while a > 0:\n        if 1:\n            b += a\n        else:\n            b = 0\n" \
             "        while 0:\n            b = 9\n        a -= 1\n    return b\n"
    _, params, block = ir.parse(source)
    p = stack_to_register(ir.compile_stack(params, block))
    assert [run(register_to_flow(p, 1), (a,))[1] for a in range(4)] == [run(p, (a,))[1] for a in range(4)] == [3, 4, 6, 9]


def test_graph_without_loops_to_register():
    r = Random(2)
    space, done = Straight("flow", 2), 0
    for _ in range(400):
        p = space.random(r, r.randint(1, 5))
        try:
            q = flow_to_register(p)
        except Invalid:
            continue
        done += 1
        a, b = run(p, (5, -3)), run(q, (5, -3))
        assert a == b or a[0] == "div0"     # a node that nothing uses may trap in the graph and is not translated
    assert done > 50, done


@pytest.mark.parametrize("kind", KINDS)
def test_compounds_and_encodings_change_no_result(kind):
    programs = [BUILT[n][kind] for n in P.NAMES]
    model = train(programs[:18])
    for table in (discover(programs[:18], 12), random_table(programs[:18], 12, Random(3))):
        for name, p in zip(P.NAMES, programs):
            q = compress(p, table)
            if kind != "flow":
                assert tuple(q.flat()[0]) == p.code
            for form in FORMS:
                assert decode(encode(q, form), [table]) == q
            assert decode(encode(p, "range", model), model=model) == p
            for args, mem in P.cases(name, 2):
                assert run(q, args, mem) == run(p, args, mem)


def test_unknown_table_is_refused_and_the_sender_falls_back():
    p = compress(BUILT["gcd"]["register"], discover([BUILT[n]["register"] for n in P.NAMES], 8))
    with pytest.raises(UnknownTable):
        decode(encode(p))
    assert decode(encode_for(p, known=())).code == BUILT["gcd"]["register"].code
    assert decode(encode_for(p, known={p.table.id}), [p.table]) == p
    assert sum(instruction_sizes(p)) == len(encode(p)) - 7


@pytest.mark.parametrize("kind", KINDS)
def test_step_inspect_replay_and_limit(kind):
    p, (args, mem) = BUILT["insertion_sort"][kind], P.cases("insertion_sort", 1)[0]
    m, seen = MACHINES[kind](p, args, mem), []
    while m.step():
        seen.append(m.inspect())
    for n in (1, len(seen) // 2, len(seen)):
        assert replay(p, args, mem, n).inspect() == seen[n - 1]
    assert run(p, args, mem, limit=m.steps) == m.outcome()
    assert run(p, args, mem, limit=m.steps - 1)[0] == "limit"


@pytest.mark.parametrize("data", [b"", b"\x03", b"\x00", b"\x00\x01\x05\x01", b"\x00\x01\x01\xff", b"\x01\x01\x01\x00\x07\x00"])
def test_bad_bytes_are_refused(data):
    with pytest.raises(Invalid):
        decode(data)


@pytest.mark.parametrize("kind", STRAIGHT)
def test_the_evaluator_used_by_the_search_agrees_with_the_machines(kind):
    r = Random(4)
    found_in = "flow" if kind == "tree" else kind
    table = discover([BUILT[n][found_in] for n in P.NAMES], 6, only=STRAIGHT[found_in])
    inputs = [(r.randint(-9, 9), r.randint(-9, 9)) for _ in range(5)]
    good = 0
    for i in range(1500):
        space = Straight(kind, 2, table if i % 2 else None)
        x = space.random(r, r.randint(1, 9))
        for _ in range(r.randint(0, 6)):
            x = space.mutate(r, x)
        out, _ = space.evaluate(x, [list(c) for c in zip(*inputs)])
        if kind == "tree":
            from .ir import compile_stack
            x = compile_stack(["x0", "x1"], [("ret", space.space.write_out(x) if space.table else x)])
        want = [run(x, a) for a in inputs]
        if out is None:
            assert any(w[0] != "ok" for w in want), (kind, x)
        else:
            assert out == [w[1] for w in want], (kind, x)
            good += 1
    assert good > 50, good      # most random stack programs run out of values


def test_total_semantics_only_adds_answers():
    """Where the strict machine has a result, the total one gives the same. A total stack program is a strict one
    with the skipped operations left out."""
    r, columns = Random(5), [[3, -4, 7], [2, 9, -1]]
    for kind in STRAIGHT:
        space = Straight(kind, 2)
        for _ in range(500):
            x = space.random(r, r.randint(1, 9))
            strict, total = space.evaluate(x, columns)[0], space.evaluate(x, columns, total=True)[0]
            assert total is not None and strict in (None, total)
            if kind == "stack":
                depth, kept = 0, []
                for ins in x.code[:-1]:
                    takes = 0 if ins[0] in ("const", "get") else 1 if ins[0] == "set" else 3 if ins[0] == "sel" else 2
                    if takes <= depth:
                        kept.append(ins)
                        depth += (ins[0] != "set") - takes
                if depth:
                    out = [run(Program("stack", x.nslots, (*kept, x.code[-1])), a) for a in zip(*columns)]
                    assert any(o[0] != "ok" for o in out) or [o[1] for o in out] == total


def test_wasm_gives_the_same_results():
    pytest.importorskip("wasmtime")
    from . import wasm
    names, texts, sets = P.NAMES[::3], {}, {}
    for kind in ("stack", "register"):
        table = discover([BUILT[n][kind] for n in P.NAMES], 8)
        for n in names:
            texts[f"{kind}_{n}"] = wasm.direct(BUILT[n][kind], f"{kind}_{n}")
        for label, ps in (("base", [BUILT[n][kind] for n in names]), ("compounds", [compress(BUILT[n][kind], table) for n in names])):
            texts[f"{label}_{kind}"], forms = wasm.interpreter(ps, f"{label}_{kind}")
            sets[f"{label}_{kind}"] = dict(zip(names, ps)), forms
    module = wasm.Module(texts)
    for n in names:
        for args, mem in P.cases(n, 3):
            want = P.oracle(n, args, mem)
            assert all(module.run(f"{kind}_{n}", args, mem) == want for kind in ("stack", "register"))
            for name, (ps, forms) in sets.items():
                assert module.run(name, args, mem, wasm.code_words(ps[n], forms)) == want


def test_wasm_arithmetic_at_the_edges():
    pytest.importorskip("wasmtime")
    from . import wasm
    edge = [-2 ** 63, -2 ** 63 + 1, -7, -1, 0, 1, 2, 7, 63, 64, 2 ** 63 - 1]
    ops = [op for op in STRAIGHT["flow"] if op != "sel"]
    programs = {op: Program("register", 3, ((op, 2, 0, 1), ("ret", 2))) for op in ops}
    module = wasm.Module({"t_" + op: wasm.direct(p, "t_" + op) for op, p in programs.items()})
    for op, p in programs.items():
        for a in edge:
            for b in edge:
                want, got = run(p, (a, b), [0] * 64), module.run("t_" + op, (a, b), [0] * 64)
                assert got[:2] == want[:2] or want[0] == "div0" and got[0] == "trap", (op, a, b)
                assert alt.Code(encode(p)).run((a, b), [0] * 64) == want
