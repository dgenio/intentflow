"""A ranking of football teams from match results."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def ranking(db, matches: "[Match]"):
    stats = {}

    def team(name):
        if name not in stats:
            stats[name] = {"points": 0, "gf": 0, "ga": 0}
        return stats[name]

    for m in matches:
        h = team(m["home"])
        a = team(m["away"])
        hg = m["home_goals"]
        ag = m["away_goals"]
        h["gf"] += hg
        h["ga"] += ag
        a["gf"] += ag
        a["ga"] += hg
        if hg > ag:
            h["points"] += 3
        elif hg < ag:
            a["points"] += 3
        else:
            h["points"] += 1
            a["points"] += 1

    def key(name):
        s = stats[name]
        return (s["points"], s["gf"] - s["ga"], s["gf"])

    order = sorted(stats, key=lambda n: (-key(n)[0], -key(n)[1], -key(n)[2], n))
    lines = []
    for name in order:
        place = 1 + sum(1 for other in stats if key(other) > key(name))
        lines.append("%d. %s %d" % (place, name, stats[name]["points"]))
    return lines


OPERATIONS = []
FUNCTIONS = [ranking]
