"""What must be true before and after every operation."""

from app import taken

INVARIANTS = {"shelves_hold": lambda db: all(taken(db, s) <= s.room for s in db.all("Shelf"))}
