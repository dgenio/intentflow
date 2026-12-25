def check(new, old):
    """Any call that the old version also has and that ends differently now, tried after the same calls."""
    if old is None:
        return []
    pairs, seen = [(0, 0)], {(0, 0)}
    for i, j in pairs:
        mine = {(s.call, repr(sorted(s.args.items())), repr(s.events)): s for s in new.out.get(i, []) if s.calm}
        for s in old.out.get(j, []):
            t = mine.get((s.call, repr(sorted(s.args.items())), repr(s.events))) if s.calm else None
            if t is None:
                continue
            if (s.result, repr(s.value)) != (t.result, repr(t.value)):
                return [f"{s.call}{s.args}: was {s.result}, is {t.result}"]
            for table, rows in old.states[s.after].tables.items():
                for row, values in rows.items():
                    other = new.states[t.after].tables.get(table, {}).get(row)
                    changed = other is None or any(f in other and other[f] != v for f, v in values.items())
                    if changed:
                        return [f"after {s.call}{s.args}, {row} was {values}, is {other}"]
            if (t.after, s.after) not in seen:
                seen.add((t.after, s.after))
                pairs.append((t.after, s.after))
    return []
