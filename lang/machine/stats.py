"""Intervals, tests and tables. Small and standard, so that every number in RESULTS.md can be traced."""
import math
from random import Random


def mean(xs):
    return sum(xs) / len(xs)


def interval(xs, times=1000, seed=0):
    """[mean, low, high]: 95% percentile bootstrap."""
    r = Random(seed)
    means = sorted(mean(r.choices(xs, k=len(xs))) for _ in range(times)) if len(xs) > 1 else [xs[0]] * times
    return [round(v, 3) for v in (mean(xs), means[int(.025 * times)], means[int(.975 * times) - 1])]


def nested(groups, times=2000, seed=0):
    """Interval of the mean of group means, drawing groups (tasks, programs) and then runs within them."""
    r, k = Random(seed), len(groups)
    means = sorted(mean([mean(r.choices(g, k=len(g))) for g in r.choices(groups, k=k)]) for _ in range(times))
    return [round(v, 3) for v in (mean(list(map(mean, groups))), means[int(.025 * times)], means[int(.975 * times) - 1])]


def mantel_haenszel(tables):
    """Two-sided p for "same success chance in both arms", stratified. tables: (won a, runs a, won b, runs b)."""
    diff = var = 0
    for wa, na, wb, nb in tables:
        n, won = na + nb, wa + wb
        diff += wa - na * won / n
        var += na * nb * won * (n - won) / (n * n * (n - 1))
    return 1.0 if var == 0 else math.erfc(max(0, abs(diff) - .5) / math.sqrt(var) / math.sqrt(2))


def holm(ps):
    """Adjusted p-values for a family of tests."""
    out, worst = [0] * len(ps), 0
    for rank, i in enumerate(sorted(range(len(ps)), key=ps.__getitem__)):
        worst = max(worst, min(1, ps[i] * (len(ps) - rank)))
        out[i] = worst
    return out


def cell(x):
    if isinstance(x, list) and len(x) == 3:
        return f"{cell(x[0])} [{cell(x[1])}, {cell(x[2])}]"
    if isinstance(x, float):
        return f"{x:.3g}" if abs(x) < 10 else f"{x:.0f}"
    return str(x)


def show(title, head, rows):
    """A Markdown table, so that output can be pasted into RESULTS.md as it is."""
    print(f"\n**{title}**\n")
    print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for row in rows:
        print("| " + " | ".join(map(cell, row)) + " |")
