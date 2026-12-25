"""A library lends copies of books."""

from host import Fail

ENUMS = {}

# table -> field -> type, or (type, default)
TABLES = {
    "Member": {"name": "text"},
    "Book": {"title": "text", "copies": "int"},
    "Loan": {"member": "ref Member", "book": "ref Book", "open": ("bool", True)},
}

FLOWS = {}

EFFECTS = {}


def free(db, book: "ref Book"):
    """Copies that are in the house."""
    return book.copies - len(db.all("Loan", lambda l: l.book == book and l.open))


def enrol(db, name: "text"):
    if not name.strip():
        raise Fail("bad_name")
    return db.insert("Member", name=name)


def add_book(db, title: "text", copies: "int"):
    if copies <= 0:
        raise Fail("bad_number")
    return db.insert("Book", title=title, copies=copies)


def lend(db, member: "ref Member", book: "ref Book"):
    if db.find("Loan", lambda l: l.member == member and l.book == book and l.open):
        raise Fail("has_it")
    if free(db, book) <= 0:
        raise Fail("none_left")
    return db.insert("Loan", member=member, book=book)


def give_back(db, loan: "ref Loan"):
    if not loan.open:
        raise Fail("already_back")
    loan.open = False


OPERATIONS = [enrol, add_book, lend, give_back]
FUNCTIONS = [free]
