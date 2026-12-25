def moves(graph, i, table, row, field):
    """Whether one or two undisturbed calls from state i change the field."""
    now = graph.states[i].tables[table][row][field]
    todo = [(i, 2)]
    while todo:
        at, left = todo.pop()
        steps = [s for s in graph.out.get(at, []) if s.calm]
        after = [s.after for s in steps] if steps else [graph.run(at, op, **args)[2] for op, args in graph.calls(at)] if left else []
        for j in after:
            state = graph.states[j] if isinstance(j, int) else j
            if state is None:
                continue
            if state.tables[table].get(row, {}).get(field) != now:
                return True
            if left > 1 and isinstance(j, int):
                todo.append((j, left - 1))
    return False


def check(new, old):
    """A row whose flow still allows a change, but that nothing can change any more, although other rows do leave that value."""
    leaves = set()
    for step in new.steps:
        for (table, field), pairs in new.flows.items():
            for row, values in new.states[step.before].tables[table].items():
                was, now = values[field], new.states[step.after].tables[table].get(row, {}).get(field)
                if was != now:  # a call can pass through a value that no state between calls shows
                    leaves |= {(table, field, was)} | {(table, field, v) for u, v in pairs if u == was and (v, now) in pairs}
    for i, state in enumerate(new.states):
        for (table, field), pairs in new.flows.items():
            for row, values in state.tables[table].items():
                value = values[field]
                if any(a == value for a, _ in pairs) and (table, field, value) in leaves and not moves(new, i, table, row, field):
                    return [f"{row}.{field} stays {value} for ever after {[(s.call, s.args) for s in new.way(i)]}"]
    return []
