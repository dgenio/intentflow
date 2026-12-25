"""Free time slots within a working day."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def free_slots(db, busy: "[Slot]", start: "int", end: "int", minutes: "int"):
    """Gaps within [start, end) of at least `minutes`, in order.

    `busy` may be unsorted, overlap, and lie partly or wholly outside the day.
    """
    clipped = []
    for appt in busy:
        lo = max(appt["start"], start)
        hi = min(appt["end"], end)
        if lo < hi:
            clipped.append((lo, hi))
    clipped.sort()

    gaps = []
    cursor = start
    for lo, hi in clipped:
        if lo - cursor >= minutes:
            gaps.append({"start": cursor, "end": lo})
        cursor = max(cursor, hi)
    if end - cursor >= minutes:
        gaps.append({"start": cursor, "end": end})
    return gaps


OPERATIONS = []
FUNCTIONS = [free_slots]
