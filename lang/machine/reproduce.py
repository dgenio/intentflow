"""The headline tables in under two minutes: python -m machine.reproduce   (from lang/)

Recomputes the pilot, the code sizes and executions on the main split, and a share of the search, and stops if any
number differs from the saved one. The tables about the full search, landscape and repair are printed from results/.
Times are not recomputed.
"""
import json
import time

from . import exp_code as C, exp_evolve as E, pilot, programs as P

SAME = ("task", "kind", "variant", "seed", "shown", "left", "solved", "evaluations", "operations")


def main():
    began = time.time()
    pilot.main(seeds=40)

    all_ = C.built()
    saved = json.loads((C.RESULTS / "code-execution.json").read_text())
    fresh = C.execution(all_, random_draws=0)
    assert all(fresh[k] == saved[k] for k in fresh), "execution differs from results/code-execution.json"
    print(f"\nrecomputed {len(fresh)} rows of the execution table: identical to the saved ones")

    rows = E.load("search")
    tables = E.pure_tables(all_, 0)
    tasks = ("polynomial", "clear the lowest bit")
    again = [E.solve(t, k, v, tables[v][k], 0) for t in tasks for k in E.REPS for v in E.VARIANTS]
    old = [x for t in tasks for x in E.pick(rows, task=t, seed=0)]
    assert [[x[k] for k in SAME] for x in again] == [[x[k] for k in SAME] for x in old], "search differs from results/"
    print(f"repeated {len(again)} of {len(rows)} searches: identical to the saved ones")

    C.main("report")
    for name, (_, print_tables) in E.RUNS.items():
        print_tables(E.load(name))
    print(f"\n{len(P.NAMES)} programs, {time.time() - began:.0f} seconds")


if __name__ == "__main__":
    main()
