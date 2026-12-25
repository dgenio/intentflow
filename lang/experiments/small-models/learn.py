"""Train one small transformer to write programs in one notation, from the table of what the program computes.

    python learn.py CONDITION SEED [STEPS]        prints one JSON line

Needs numpy and jax. Uses one processor core. Conditions are listed in PLAN.md. For each seed, all conditions of a world see the
same programs, the same tables and the same start of the random numbers; only the way the programs are written differs.
"""

import json
import os
import random
import sys
import time
from functools import partial
from pathlib import Path

os.environ.setdefault("XLA_FLAGS", "--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1")
import jax  # noqa: E402
import jax.numpy as jnp  # noqa: E402
import numpy as np  # noqa: E402

import programs as p  # noqa: E402

WIDTH, LAYERS, HEADS, BATCH, SHOWN = 64, 3, 4, 64, 16
TRAIN, TEST = 60_000, 1_000
CACHE = Path(os.environ.get("LEARN_CACHE", "/tmp/small-models"))


# -- data ----------------------------------------------------------------------

def world(habits: bool, seed: int):
    """Training programs, and test programs whose meaning no training program has."""
    path = CACHE / f"{'habits' if habits else 'plain'}-{seed}.json"
    if path.exists():
        return [[tuple(map(tuple, x)) for x in part] for part in json.loads(path.read_text())]
    rng, train, test, seen = random.Random(seed), [], [], set()
    while len(train) < TRAIN or len(test) < TEST:
        program = p.draw(rng, habits)
        m = p.meaning(program)
        if random.Random(m).random() < 0.1:  # a tenth of all meanings is kept for the test, each once
            if len(test) < TEST and m not in seen:
                seen.add(m)
                test.append(program)
        elif len(train) < TRAIN:
            train.append(program)
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([train, test]))
    return train, test


def notation(condition: str, train, seed: int):
    if condition in p.NOTATIONS:
        return p.NOTATIONS[condition]
    kind = condition.removeprefix("habits-")
    sample = train[:2000]
    table = {"base": lambda: [], "found": lambda: p.found(sample), "planted": lambda: p.HABITS,
             "random": lambda: p.random_fragments(sample, random.Random(seed))}[kind]()  # fmt: skip
    return lambda x: p.write(p.nested(x), table), p.read_with(table)


# -- model ---------------------------------------------------------------------

def start(key, words: int, longest: int):
    keys = iter(jax.random.split(key, 100))
    normal = lambda *shape, scale=0.02: scale * jax.random.normal(next(keys), shape)  # noqa: E731
    return {
        "result": normal(SHOWN, 16, WIDTH), "row": normal(SHOWN, WIDTH), "word": normal(words, WIDTH), "place": normal(longest, WIDTH),
        "out": normal(WIDTH, words), "last": jnp.ones(WIDTH),
        "layers": [{"qkv": normal(WIDTH, 3 * WIDTH), "join": normal(WIDTH, WIDTH, scale=0.02 / (2 * LAYERS) ** 0.5),
                    "up": normal(WIDTH, 4 * WIDTH), "down": normal(4 * WIDTH, WIDTH, scale=0.02 / (2 * LAYERS) ** 0.5),
                    "n1": jnp.ones(WIDTH), "n2": jnp.ones(WIDTH)} for _ in range(LAYERS)],
    }  # fmt: skip


def norm(x, scale):
    return scale * x / jnp.sqrt((x * x).mean(-1, keepdims=True) + 1e-6)


def layer(q, x, past=None, at=None):
    """`past` holds the keys and values of earlier places; without it the whole sequence is computed at once."""
    b, n, _ = x.shape
    cut = lambda t: t.reshape(b, n, HEADS, -1)  # noqa: E731
    query, key, value = map(cut, jnp.split(norm(x, q["n1"]) @ q["qkv"], 3, -1))
    if past is None:
        mask = jnp.tril(jnp.ones((n, n), bool)).at[:SHOWN, :SHOWN].set(True)  # the table is seen whole
    else:
        key = jax.lax.dynamic_update_slice_in_dim(past[0], key, at, 1)
        value = jax.lax.dynamic_update_slice_in_dim(past[1], value, at, 1)
        mask = jnp.arange(key.shape[1])[None] <= at
    weight = jnp.einsum("bqhd,bkhd->bhqk", query, key) / (WIDTH // HEADS) ** 0.5
    weight = jax.nn.softmax(jnp.where(mask, weight, -1e9), -1)
    x = x + jnp.einsum("bhqk,bkhd->bqhd", weight, value).reshape(b, n, -1) @ q["join"]
    return x + jax.nn.gelu(norm(x, q["n2"]) @ q["up"]) @ q["down"], (key, value)


def see(q, table):
    """The table as 16 vectors, one for each first input: the sum of a vector for each second input and its result."""
    return q["row"] + q["result"][jnp.arange(SHOWN), table].sum(-2)


def scores(q, table, words):
    shown = see(q, table)
    x = jnp.concatenate([shown, q["word"][words] + q["place"][: words.shape[1]]], 1)
    for one in q["layers"]:
        x, _ = layer(one, x)
    return norm(x[:, SHOWN:], q["last"]) @ q["out"]


def loss(q, table, words):
    """Word 0 ends a program and fills the rest; word 1 begins it. The end counts, the filling does not."""
    target = words[:, 1:]
    counts = jnp.concatenate([jnp.ones_like(target[:, :1]), target[:, :-1]], 1) != 0
    chance = jax.nn.log_softmax(scores(q, table, words[:, :-1]))
    return -(jnp.take_along_axis(chance, target[..., None], -1)[..., 0] * counts).sum() / counts.sum()


@partial(jax.jit, static_argnums=(3,))
def train(q, moments, batches, steps):
    """Adam with a short warm-up and a cosine to zero, over several batches at once."""

    def one(state, batch):
        q, (m, v) = state
        t, table, words = batch
        value, g = jax.value_and_grad(loss)(q, table, words)
        size = jnp.sqrt(sum((x * x).sum() for x in jax.tree.leaves(g)))
        g = jax.tree.map(lambda x: x * jnp.minimum(1, 1 / (size + 1e-9)), g)
        m = jax.tree.map(lambda a, b: 0.9 * a + 0.1 * b, m, g)
        v = jax.tree.map(lambda a, b: 0.99 * a + 0.01 * b * b, v, g)
        rate = 2e-3 * jnp.minimum(1, (t + 1) / 200) * 0.5 * (1 + jnp.cos(jnp.pi * t / steps))
        fix = lambda a, r: a / (1 - r ** (t + 1))  # noqa: E731
        q = jax.tree.map(lambda x, a, b: x - rate * fix(a, 0.9) / (jnp.sqrt(fix(b, 0.99)) + 1e-8), q, m, v)
        return (q, (m, v)), value

    return jax.lax.scan(one, (q, moments), batches)


@partial(jax.jit, static_argnums=(2,))
def decode(q, table, longest, key, heat):
    """The likeliest word at each place if `heat` is 0, else a draw."""
    b = table.shape[0]
    x = see(q, table)
    empty = jnp.zeros((b, SHOWN + longest, HEADS, WIDTH // HEADS))
    past = []
    for one in q["layers"]:
        x, (k, v) = layer(one, x)
        past.append((empty.at[:, :SHOWN].set(k), empty.at[:, :SHOWN].set(v)))

    def step(state, t):
        past, word, key = state
        x, now = (q["word"][word] + q["place"][t])[:, None], []
        for one, old in zip(q["layers"], past):
            x, new = layer(one, x, old, SHOWN + t)
            now.append(new)
        s = (norm(x, q["last"]) @ q["out"])[:, 0]
        key, now_key = jax.random.split(key)
        word = jnp.where(heat > 0, jax.random.categorical(now_key, s / jnp.maximum(heat, 1e-6)), s.argmax(-1))
        return (now, word, key), word

    return jax.lax.scan(step, (past, jnp.ones(b, int), key), jnp.arange(longest))[1].T


# -- one run -------------------------------------------------------------------

def run(condition: str, seed: int, steps: int) -> dict:
    begin = time.time()
    learn, test = world(condition.startswith("habits"), seed)
    write, read = notation(condition, learn, seed)
    text = [write(x) for x in learn]
    words = ["<end>", "<begin>", *sorted({t for x in text for t in x})]
    number = {w: i for i, w in enumerate(words)}
    longest = max(map(len, text)) + 2
    codes = np.zeros((len(text), longest), np.int32)
    for i, x in enumerate(text):
        codes[i, : len(x) + 1] = [1, *(number[t] for t in x)]
    results = np.stack([np.frombuffer(p.meaning(x), np.uint8) for x in learn])
    goals = np.stack([np.frombuffer(p.meaning(x), np.uint8) for x in test])
    order = np.random.default_rng(seed)

    q = start(jax.random.key(seed), len(words), longest)
    size = sum(x.size for x in jax.tree.leaves(q))
    moments, curve = (jax.tree.map(jnp.zeros_like, q), jax.tree.map(jnp.zeros_like, q)), []
    prepared = time.time()
    for first in range(0, steps, 100):
        pick = order.integers(0, len(text), (100, BATCH))
        tables = results[pick].reshape(100, BATCH, SHOWN, SHOWN)
        (q, moments), values = train(q, moments, (jnp.arange(first, first + 100), jnp.asarray(tables), jnp.asarray(codes[pick])), steps)
        curve.append(round(float(values.mean()), 4))
        if first % 1000 == 900:
            print(condition, seed, first + 100, curve[-1], round(time.time() - prepared), file=sys.stderr, flush=True)
    trained = time.time()

    def answers(heat, key):
        out = np.asarray(decode(q, jnp.asarray(goals.reshape(-1, SHOWN, SHOWN)), longest, jax.random.key(key), heat))
        return [p.understood(read, [words[c] for c in row[: list(row).index(0)]]) if 0 in row else None for row in out]

    greedy = answers(0.0, 0)
    draws = [greedy, *(answers(1.0, k) for k in range(1, 16))]
    right = [m == g.tobytes() for m, g in zip(greedy, goals)]
    searched = [any(d[i] == g.tobytes() for d in draws) for i, g in enumerate(goals)]
    by = lambda hits: {n: [sum(h for h, x in zip(hits, test) if len(x) == n), sum(len(x) == n for x in test)] for n in range(1, p.MOST + 1)}  # noqa: E731
    lengths = [len(write(x)) for x in test]
    return {
        "condition": condition, "seed": seed, "steps": steps, "parameters": size, "words": len(words), "longest": longest,
        "tokens": round(sum(lengths) / len(lengths), 2), "right": int(sum(right)), "searched": int(sum(searched)), "of": len(test),
        "programs": sum(m is not None for m in greedy),
        "right_by_size": by(right), "searched_by_size": by(searched), "loss": curve[-1],
        "seconds": [round(prepared - begin), round(trained - prepared), round(time.time() - trained)],
    }  # fmt: skip


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 4000), default=float), flush=True)
