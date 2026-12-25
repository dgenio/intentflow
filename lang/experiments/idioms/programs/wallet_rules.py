"""What must be true before and after every operation."""

INVARIANTS = {"no_debt": lambda db: all(a.balance >= 0 for a in db.all("Account"))}
