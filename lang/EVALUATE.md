# For someone who wants to test this

We would rather hear what is wrong than what is nice. Everything here runs offline, with Python 3.10 or later and no other
packages, from the `lang/` directory.

## Five minutes

**1. Does it run? (1 minute)**

```
python3 demo.py
```

A payment ledger is changed through typed edits. One edit does not type-check and changes nothing. One lets refunds exceed
the payment, and the explorer shows the shortest way to lose money. One changes a rule on purpose.

**2. Does an unfinished program say what it does not know? (1 minute)**

```
python3 examples/allocation/make.py
python3 examples/allocation/ambiguity.py
```

The first builds a bill splitter step by step and prints every command. The second shows how little two good examples
settle: 7 of 12 plausible rules pass both, and differ on up to 2,224 of 3,840 inputs.

**3. Try to break a rule yourself (2 minutes)**

```
mkdir /tmp/ledger
cp examples/payments/explore.json /tmp/ledger/
python3 -m ifl convert graph examples/payments/program.ifl > /tmp/ledger/program.json
python3 -m ifl -C /tmp/ledger show capture reconcile
python3 -m ifl -C /tmp/ledger edit <<'EOF'
delete capture/s1
EOF
python3 -m ifl -C /tmp/ledger status
```

The edit is refused, with the shortest sequence of calls that charges somebody twice. Then try one that you think it will miss.

**4. Look at the evidence against it (1 minute)**

[experiments/maintenance/RESULTS.md](experiments/maintenance/RESULTS.md). To judge any published program again:

```
python3 experiments/maintenance/bench.py rejudge h1-ifl-text-tickets h1-python-text-tickets
```

## If you have longer

- **Bring your own agent.** `experiments/maintenance/bench.py prepare ARM TASK RUN` makes a directory with a guide, a program
  and a task. Give your agent its `START.md`. Then `bench.py judge RUN`. Set `IFL_RUNS` to a place outside the repository,
  because the tasks and the judge are in here.
- **Bring your own task.** That is the best test. We wrote the language and the tasks. A task that we did not think of tells
  more than any of ours.
- **Use a stronger opponent.** Our Python arms use a small library of ours in which lost answers and crashes are explicit. If
  ordinary Python with Hypothesis, or another language for agents, does as well, the case for this one is gone.

## Where we expect it to break

- The explorer only sees short sequences, the sample values, one fault and one interleaving at a time. A program can pass it
  and be wrong.
- Rules are only as good as whoever writes them. If the agent writes both, it can get both wrong.
- `effect in the past` queries assume that the other party can be asked and answers truthfully, and that a request which has not
  arrived when you ask never arrives.
- No modules, no floating point, no real input or output, no large programs. Nothing here has been tried above 1,700 lines.
- Every model that wrote IFL saw it for the first time, from one page. Every one of them had seen Python all its life.

## Questions we cannot answer alone

1. Is there a class of changes for which a closed language finds a mistake that the same checks on Python cannot?
2. Our advantage from rules and the explorer survives in a Python library. What would convince you that a language is needed?
3. When agents name and share their own operations, is that a language growing, or just a library?
4. Which of our tasks look tuned to our own design?
