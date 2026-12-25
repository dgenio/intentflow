"""What must be true before and after every operation."""

from app import free

INVARIANTS = {
    "seats_fit": lambda db: all(l.seats == 0 or free(db, l) >= 0 for l in db.all("Lesson")),
    "no_debt": lambda db: all(m.credits >= 0 for m in db.all("Member")),
}
