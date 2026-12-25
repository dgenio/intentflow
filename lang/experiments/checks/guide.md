# Writing checks

A check is a file `checks/NAME.py` with a docstring that says in one or two sentences what is wrong when it reports something, and

```python
def check(new, old):
    """..."""
    return []          # or a list of findings, each a short text that names the state or the calls
```

`new` is the behaviour of a program after somebody changed it, `old` that of the version before the change, or `None` if the program is new. Both are graphs of everything the program can do within small bounds: up to three calls from a start,
with sample values, and with at most one lost answer or crash and one other operation in between.

```
graph.states[i].tables["Order"]["Order-1"]["status"]   a row's value; references are row ids, enum values their names
graph.states[i].effects["dispatch"]                    arguments of each time this effect took place
graph.states[i].depth                                  calls since the start; states[0] is the start
graph.steps                                            all calls that were tried
graph.out.get(i, [])                                   the steps from state i; none for states at depth 3
graph.way(i)                                           a shortest list of steps from the start to state i
graph.run(i, "total", order="Order-1")                 (result, value, new state) of an operation or function called from state i, with all
                                                       effects answered "ok"; also works at depth 3
graph.calls(i)                                         the calls worth trying from state i: [(operation, arguments), ...]
graph.tables, .effects, .operations, .functions        name -> field or parameter -> type, such as "int", "ref Order", "Status"
graph.flows                                            (table, field) -> {(from, to), ...}, the changes that the program allows

step.before, step.after                                states
step.call, step.args, step.value
step.result                                            "returned", "failed CODE" or "crashed"
step.events                                            what happened during the call, in order: .kind "effect" or "meanwhile", .name, .args,
                                                       .answer ("ok", another outcome, "unknown", "crash"), .done (did the effect take place?)
step.calm                                              nothing was lost, crashed or in between
```

An operation that fails changes nothing. One that crashes leaves what it had written before its last effect. After an `unknown` answer the program goes on without knowing whether the effect took place.

A check must not know the names of one program. It will be used on programs about other things.

# Tools

- `python3 show.py ID` prints the task, what is wrong with the program, and what the change did to it.
- `python3 score.py [NAME...]` runs checks on all programs in `programs/` and says what they catch and where they raise false alarms.
- In Python: `from score import load; new, old = load("ID")`.
