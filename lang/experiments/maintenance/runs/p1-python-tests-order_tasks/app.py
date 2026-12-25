"""Task ordering."""

import heapq

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def order_tasks(db, needs: "{text: [text]}"):
    # Every task, including ones that appear only as a prerequisite.
    tasks = set(needs)
    for before in needs.values():
        tasks.update(before)

    # Count unmet prerequisites per task, and record who waits for each task.
    waiting_for = {t: 0 for t in tasks}
    dependents = {t: [] for t in tasks}
    for task, before in needs.items():
        for pre in set(before):
            waiting_for[task] += 1
            dependents[pre].append(task)

    # Kahn's algorithm; a min-heap yields the alphabetically first ready task.
    ready = [t for t in tasks if waiting_for[t] == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        task = heapq.heappop(ready)
        order.append(task)
        for nxt in dependents[task]:
            waiting_for[nxt] -= 1
            if waiting_for[nxt] == 0:
                heapq.heappush(ready, nxt)

    if len(order) != len(tasks):
        raise Fail("cycle")
    return order


OPERATIONS = []
FUNCTIONS = [order_tasks]
