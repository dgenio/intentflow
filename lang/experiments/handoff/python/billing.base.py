"""Shares a bill out in whole cents."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def share_out(db, total: "int", ids: "[text]") -> "{text: int}":
    """What does not divide goes, one cent each, to the first ids."""
    extra = sorted(ids)[: total % len(ids)]
    return {i: total // len(ids) + (i in extra) for i in ids}


OPERATIONS = []
FUNCTIONS = [share_out]
