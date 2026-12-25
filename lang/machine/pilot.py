"""Reproduce the binary instruction pilot (seed 25), then challenge it: python -m machine.pilot

`original(seed)` keeps the pilot's order of random draws, so seed 25 gives the published numbers.
Everything else here asks whether its conclusions hold with other seeds and ordinary coders.
"""
import json
import math
import zlib
from collections import Counter
from pathlib import Path
from random import Random

from .codec import Model, RangeCoder
from .stats import interval, show

MENU = [bytes(x) for x in [(1, 2), (5, 3), (0, 2), (1, 6), (4,), (7,)]]
SHIFTED = [bytes(x) for x in [(5, 2), (0, 6), (0, 3), (4, 7)]]
FIXED = [bytes(x) for x in [(1, 2), (1, 6), (5, 3), (5, 2), (0, 2), (0, 6), (0, 3), (4, 7)]]


def run(p, x):
    """Stack operations: input, one, add, multiply, negate, duplicate, subtract, absolute."""
    s = []
    for op in p:
        if op == 0: s.append(x)
        elif op == 1: s.append(1)
        elif op == 4: s[-1] = -s[-1]
        elif op == 5: s.append(s[-1])
        elif op == 7: s[-1] = abs(s[-1])
        else:
            b, a = s.pop(), s.pop()
            s.append({2: a + b, 3: a * b, 6: a - b}[op])
    assert len(s) == 1
    return s[0]


def corpus(r, menu, n):
    return [bytes([0]) + b"".join(r.choice(menu) for _ in range(6)) for _ in range(n)]


def encode(p, table):
    for i, pair in enumerate(table):
        p = p.replace(pair, bytes([8 + i]))
    return p


def expand(p, table):
    for i in reversed(range(len(table))):
        p = p.replace(bytes([8 + i]), table[i])
    return p


def learn(train, n=8):
    table = []
    for _ in range(n):
        counts = Counter(p[j:j + 2] for raw in train for p in [encode(raw, table)] for j in range(len(p) - 1))
        if not counts:      # a single short program can run out of pairs
            break
        table.append(counts.most_common(1)[0][0])
    return table


def pack(seq, bits):
    n = 0
    for op in seq:
        n = n << bits | op
    return bytes([len(seq)]) + n.to_bytes((bits * len(seq) + 7) // 8, "big")


def unpack(data, bits):
    n = int.from_bytes(data[1:], "big")
    return bytes(n >> bits * i & (1 << bits) - 1 for i in reversed(range(data[0])))


def original(seed=25):
    """The pilot itself: sizes for byte-wide, packed, learned and fixed, on both families."""
    r = Random(seed)
    train, test, other = corpus(r, MENU, 120), corpus(r, MENU, 40), corpus(r, SHIFTED, 40)
    table = learn(train)
    header = bytes(a * 16 + b for a, b in table)
    decoder = [bytes([o >> 4, o & 15]) for o in header]
    rows = []
    for group in (test, other):
        size = [0, 0, len(header), 8]
        for p in group:
            e = encode(p, table)
            q = expand(unpack(pack(e, 4), 4), decoder)
            assert q == p == unpack(pack(p, 3), 3)
            for x in range(-4, 5):
                assert run(q, x) == run(p, x)
            f = pack(encode(p, FIXED), 4)
            assert expand(unpack(f, 4), FIXED) == p
            for i, n in enumerate((1 + len(p), len(pack(p, 3)), len(pack(e, 4)), len(f))):
                size[i] += n
        rows.append({"distinct": len(set(group)), "in_training": len(set(group) & set(train)), "bytes": size})
    return {"rows": rows, "table": header.hex()}


# --- the challenge. Every coder keeps the pilot's framing: each program alone, a one-byte count, whole bytes.

def blind_table(r):
    """Pairs learned from random valid programs of the same length: uses the operations, but neither family."""
    out = []
    while len(out) < 120:
        p, depth = [0], 1
        while len(p) < 12 or depth != 1:
            op = r.choice([o for o in range(8) if o not in (2, 3, 6) or depth > 1])
            depth += (op in (0, 1, 5)) - (op in (2, 3, 6))
            p.append(op)
            if len(p) > 14:
                p, depth = [0], 1
        out.append(bytes(p))
    return learn(out)


def shortest(p, table):
    """The fewest symbols that spell p: exact, where `encode` replaces pairs greedily."""
    words = [bytes([i]) for i in range(8)]
    for pair in table:
        words.append(words[pair[0]] + words[pair[1]])
    best = [0] + [99] * len(p)
    for end in range(1, len(p) + 1):
        best[end] = 1 + min(best[end - len(w)] for w in words if p[:end].endswith(w))
    return best[-1]


def context_model(train, order):
    """One byte per probability: 7 for order 0, 63 for order 1 (eight operations and the start)."""
    counts = Counter()
    for p in train:
        for before, op in zip((8, *p), p):
            node = 1
            for i in (2, 1, 0):
                bit = op >> i & 1
                counts[before if order else 0, node, bit] += 1
                node = node * 2 + bit
    model = Model()
    for c in range(9 if order else 1):
        for node in range(1, 8):
            zero, one = counts[c, node, 0] + .5, counts[c, node, 1] + .5
            q = min(255, max(1, round(256 * zero / (zero + one))))
            model.counts[c, node] = [q, 256 - q]
    return model


def arithmetic(p, model, order):
    coder = RangeCoder(model=model, adapt=False)
    _walk(coder, p, len(p), order)
    data = bytes([len(p)]) + coder.finish()
    assert _walk(RangeCoder(data[1:], model, adapt=False), None, data[0], order) == p
    return len(data)


def _walk(coder, p, n, order):
    out, before = bytearray(), 8
    for k in range(n):
        node = 1
        for i in (2, 1, 0):
            node = node * 2 + coder.code((before if order else 0, node), None if p is None else p[k] >> i & 1)
        before = node - 8
        out.append(before)
    return bytes(out)


def deflate(p, dictionary):
    z = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=dictionary)
    return len(z.compress(p) + z.flush())


def sizes(group, table, train, blind):
    """Bytes for the programs alone, and the bytes of the table or model that a receiver needs first."""
    pairs = [len(pack(encode(p, table), 4)) for p in group]
    packed = [len(pack(p, 3)) for p in group]
    raw = b"".join(train)
    models = [context_model(train, k) for k in (0, 1)]
    return {
        "one byte per operation": (sum(1 + len(p) for p in group), 0),
        "packed operations": (sum(packed), 0),
        "learned pairs": (sum(pairs), 8),
        "learned pairs, shortest parse": (sum(1 + (shortest(p, table) + 1) // 2 for p in group), 8),
        "learned pairs or packed, one bit in the count": (sum(map(min, pairs, packed)), 8),
        "pairs chosen after seeing both families": (sum(len(pack(encode(p, FIXED), 4)) for p in group), 8),
        "pairs chosen blind": (sum(len(pack(encode(p, blind), 4)) for p in group), 8),
        "arithmetic coding, order 0": (sum(arithmetic(p, models[0], 0) for p in group), 7),
        "arithmetic coding, order 1": (sum(arithmetic(p, models[1], 1) for p in group), 63),
        "deflate, 64 bytes of training programs": (sum(deflate(p, raw[:64]) for p in group), 64),
        "deflate, all training programs": (sum(deflate(p, raw) for p in group), len(raw)),
    }


def challenge(seeds=200):
    rows, penalty, payback, curve = [], [], [], {n: [] for n in (1, 2, 5, 10, 30, 120)}
    for seed in range(1000, 1000 + seeds):
        r = Random(seed)
        train, test, other = corpus(r, MENU, 120), corpus(r, MENU, 40), corpus(r, SHIFTED, 40)
        table, blind = learn(train), blind_table(r)
        rows.append([sizes(g, table, train, blind) for g in (test, other)])
        wide = sum(1 + (len(p) + 1) // 2 for p in other) - rows[-1][1]["packed operations"][0]
        used = sum(1 + (len(p) + 1) // 2 for p in other) - rows[-1][1]["learned pairs"][0]
        penalty.append({"wider field": wide, "table": 8, "saved by pairs": -used})
        for n in curve:
            t = learn(train[:n])
            curve[n].append(sum(len(pack(p, 3)) - len(pack(encode(p, t), 4)) for p in test) / 40)
        payback.append(8 / curve[120][-1])
    total = lambda group, name: [row[group][name][0] + row[group][name][1] for row in rows]
    names = list(rows[0][0])
    out = {"seeds": seeds, "table_bytes": {n: rows[0][0][n][1] for n in names},
           "bytes": {n: [interval(total(g, n)) for g in (0, 1)] for n in names},
           "without_table": {n: [interval([row[g][n][0] for row in rows]) for g in (0, 1)] for n in names},
           "floor": [round(40 * 6 * math.log2(len(menu)) / 8) for menu in (MENU, SHIFTED)],
           "learned_beats_packed": [sum(a < b for a, b in zip(total(g, "learned pairs"), total(g, "packed operations")))
                                    for g in (0, 1)],
           "learned_beats_order1_with_model": sum(a < b for a, b in zip(total(0, "learned pairs"), total(0, "arithmetic coding, order 1"))),
           "learned_beats_order1_without": sum(a[0]["learned pairs"][0] < a[0]["arithmetic coding, order 1"][0] for a in rows),
           "shift_penalty": {k: interval([p[k] for p in penalty]) for k in penalty[0]},
           "programs_to_pay_back": interval(payback),
           "bytes_saved_per_program_by_training_size": {n: interval(v) for n, v in curve.items()}}
    return out


def main(seeds=200):
    first = original()
    assert [row["bytes"] for row in first["rows"]] == [[479, 225, 188, 204], [560, 240, 328, 208]]
    out = {"original": first, "challenge": challenge(seeds)}
    c = out["challenge"]
    show(f"Pilot, {seeds} seeds: bytes for 40 programs, table included (95% interval of the mean)",
         ["coder", "table", "training family", "shifted family"],
         [[n, c["table_bytes"][n], *c["bytes"][n]] for n in c["bytes"]] + [["entropy of the generator, no framing", 0, *c["floor"]]])
    print({k: v for k, v in c.items() if k not in ("bytes", "without_table", "table_bytes")})
    return out


if __name__ == "__main__":
    result = main()
    (Path(__file__).parent / "results" / "pilot.json").write_text(json.dumps(result, indent=1))
