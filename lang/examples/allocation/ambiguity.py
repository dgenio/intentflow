"""How much do two good examples leave open?

Twelve rules for the leftover cents, two examples, 3,840 inputs. The rules are written twice: here, and in
`ambiguity.ifl`, which the interpreter runs. Run from `lang/`: python3 examples/allocation/ambiguity.py
"""

import sys
from itertools import permutations, product
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))
from ifl.host import compile_program  # noqa: E402
from ifl.syntax import parse_program  # noqa: E402

FIRST, SECOND = ("remainder", "weight", "nothing"), ("id", "position", "heavier", "lighter")
RULES = list(product(FIRST, SECOND))
REFERENCE = ("remainder", "id")
#: (cents, weight of 0, 1 and 2, order in which they are given)
EXAMPLES = [(5, (1, 1, 1), (0, 1, 2)), (5, (1, 2, 3), (0, 1, 2))]
MORE = [(2, (1, 1, 4), (2, 0, 1)), (2, (4, 1, 1), (1, 2, 0)), (1, (1, 1, 2), (0, 1, 2))]
INPUTS = list(product(range(1, 11), product(range(1, 5), repeat=3), permutations(range(3))))


def split(case: tuple, rule: tuple[str, str]) -> tuple[int, ...]:
    cents, weights, order = case
    whole = sum(weights)
    shares = [cents * w // whole for w in weights]
    first = {"remainder": lambda i: -(cents * weights[i] % whole), "weight": lambda i: -weights[i], "nothing": lambda i: 0}[rule[0]]
    second = {"id": lambda i: i, "position": order.index, "heavier": lambda i: -weights[i], "lighter": lambda i: weights[i]}[rule[1]]
    for i in sorted(range(3), key=lambda i: (first(i), second(i), i))[: cents - sum(shares)]:
        shares[i] += 1
    return tuple(shares)


def in_language():
    app = compile_program(parse_program((HERE / "ambiguity.ifl").read_text()))[0]
    schema, state = app.schema, app.empty_state()
    from ifl.values import encode
    from ifl.world import Script, run_call

    def call(case: tuple, rule: tuple[str, str]) -> tuple[int, ...]:
        cents, weights, order = case
        args = {"total": cents, "claims": [{"id": i, "weight": weights[i], "position": n} for n, i in enumerate(order)], "first": rule[0], "second": rule[1]}
        params = app.functions["shares"][0]
        got = encode(run_call(app, state, "shares", {k: schema.decode(params[k], v) for k, v in args.items()}, Script([])))
        return tuple(got[i] if i in got else got[str(i)] for i in range(3))

    return call


def survivors(cases: list) -> list[tuple[str, str]]:
    return [r for r in RULES if all(split(c, r) == split(c, REFERENCE) for c in cases)]


def main() -> None:
    left = survivors(EXAMPLES)
    wrong = [sum(split(c, r) != split(c, REFERENCE) for c in INPUTS) for r in left]
    print(f"{len(left)} of {len(RULES)} rules pass both examples. Inputs on which they differ from the intended one, of {len(INPUTS)}:")
    for rule, n in zip(left, wrong):
        print(f"  {' then '.join(rule):25} {n}")
    print("after three more examples:", *(" then ".join(r) for r in survivors(EXAMPLES + MORE)))
    call = in_language()
    checked = [(c, r) for c in INPUTS for r in RULES]
    differ = sum(call(c, r) != split(c, r) for c, r in checked)
    print(f"the same rules in the language: {differ} differences in {len(checked)} calls")
    assert (len(left), wrong, survivors(EXAMPLES + MORE), differ) == (7, [0, 598, 108, 108, 1764, 2224, 1782], [REFERENCE], 0)


if __name__ == "__main__":
    main()
