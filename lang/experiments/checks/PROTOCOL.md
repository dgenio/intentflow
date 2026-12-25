# Can agents extend the language with checks that work on other programs? Protocol

**State: ready, not run. No agent has written a check yet, so there is no result.**

Written before any run. Results go to `RESULTS.md`, whatever they are.

## Why

In [the tournament](../tournament/RESULTS.md) the notation hardly mattered, and one mistake appeared in three notations because no check looked for it. We added [that
check](../stuck/RESULTS.md) by hand. A language for agents could grow in this way: agents meet mistakes that nothing catches, write a check that does, and leave it to
the next ones. In [an earlier experiment](../idioms/RESULTS.md) agents left each other *shorthand*, and it saved nobody work. A check could be worth more, because it adds something that
the next agent cannot do by being careful.

**Question.** Do checks that agents write from observed mistakes catch mistakes in programs of another domain and another notation, without false alarms? Does
handing them on over generations help, compared with as many agents who each begin from nothing?

## Material

A program is given as a graph of all it can do within small bounds ([`graph.py`](graph.py)): states, calls, lost answers, crashes, operations in between, also for the version before the
change. The graph does not show the notation, so one check serves Python and all four languages. A check is a Python function `check(new, old)` that returns findings.

| Set | Wrong programs | Right programs |
|---|---|---|
| **Training**: inventory | 15 written by agents, 30 planted | 40 written by agents |
| **Same domain, unseen** | 14 planted | the other correct ones |
| **Other domains, unseen**: payments, cinema | 5 written by agents, 40 planted | all correct ones |

*Written by agents* means final programs of earlier experiments, right or wrong by the hidden judge. *Planted* means a correct program in which one small change to one statement breaks something that the hidden judge notices and
the program's own tests, rules and exploration do not. Right programs are changed programs too: they do what their task asked for. So a check that reports every change raises false alarms.
We had planned 60 planted mistakes for the inventory. The generator found 44 different ones that the programs' own tests and rules do not notice, and no more.

## Agents

All are of the larger tier. Each gets the same guide, the training set with the judge's complaint for every wrong program, and a scoring tool for the training set. Each may leave up to three checks and is told
that they will be used on other programs. They are not told of an experiment, of other agents beyond the files they find, or of the unseen sets.

- **Lineage**, two lines of three generations of two agents. A generation finds the library that the one before left, with its scores. It may add, repair, combine or delete checks.
- **Alone**, two groups of six agents. Each starts from nothing.

After each generation, or for all six of a group, the same rule builds the library: a check with a false alarm on a training program is out; then take the check that catches most training programs not caught
yet, until none adds any. 24 agents in all.

## Measures

**Primary:** share of wrong programs of the *other domains* that a final library catches, and its false alarms there.

Secondary: the same for the unseen programs of the same domain; catches among the programs that agents wrote; both after each generation; output tokens per agent; what kinds of checks come out, and whether
one of them is the check of stuck rows that we wrote by hand. Reference: that hand-written check, and "any call that both versions have ends differently", which catches a lot and alarms a lot.

With two libraries in each condition we report the numbers and make no claim about chance.

## Expected

Checks for stuck rows and for lost or changed behaviour come out in every group. They carry over to other notations fully and to other domains mostly. Lineage does not beat Alone, because the first generation takes
the easy ones. More than half of the planted mistakes are caught by nothing, because only the task text says that they are mistakes.

## Limits

We know the hand-written check, and chose this experiment after seeing that it works. The planted mistakes are of kinds that we thought of. Learning checkers from known bugs exists for ordinary code
([KNighter](https://arxiv.org/abs/2503.09002)); we ask about passing them on and about notations.

## How to run it

```
export C_WORK=/somewhere C_RUNS=/somewhere/else      # outside the repository, and apart
python3 evolve.py sets                               # graphs of all programs, about 15 minutes on three processors
python3 evolve.py prepare a1-1                       # a workspace; give its START.md to an agent
python3 evolve.py select a1 a1-1 a1-2                # the library that the first generation leaves
python3 evolve.py prepare a2-1 a1                    # the next generation inherits it
python3 evolve.py final a3 alone-1                   # only at the end: the unseen programs
```

On the training programs our two reference checks do this (`reference/`): *stuck rows* catches 4 of 45 wrong programs, *any call ends differently* catches 5, neither raises a false alarm on the 40 right ones. The
second was expected to alarm a lot and does not. Neither has been run on the unseen sets. Many planted mistakes need inputs that the graph does not try, such as 0 or an empty text. A check can try
them with `graph.run`.
