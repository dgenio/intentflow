"""Assign jobs to workers, longest first, each to the worker free earliest."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def assign(db, jobs: "[Job]", workers: "int"):
    if workers < 1:
        raise Fail("no_workers")
    names = [[] for _ in range(workers)]
    ends = [0] * workers
    order = sorted(jobs, key=lambda j: (-j["minutes"], j["name"]))
    for job in order:
        # the worker free earliest; among equals, the lowest number
        w = min(range(workers), key=lambda i: (ends[i], i))
        names[w].append(job["name"])
        ends[w] += job["minutes"]
    return [{"jobs": names[i], "ends": ends[i]} for i in range(workers)]


OPERATIONS = []
FUNCTIONS = [assign]
