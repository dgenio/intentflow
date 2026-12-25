"""What must be true before and after every operation."""

INVARIANTS = {"no_credit": lambda db: all(p.debt >= 0 for p in db.all("Patient"))}
