"""Wallets: people send each other money. Large amounts wait for a check."""

from host import Fail

ENUMS = {"TransferStatus": ("done", "held", "reversed")}

# table -> field -> type, or (type, default)
TABLES = {
    "Account": {"owner": "text", "balance": ("int", 0), "frozen": ("bool", False)},
    "Transfer": {
        "payer": "ref Account",
        "payee": "ref Account",
        "amount": "int",
        "status": ("TransferStatus", "done"),
    },
}

# (table, field) -> allowed changes
FLOWS = {("Transfer", "status"): [("held", "done"), ("held", "reversed"), ("done", "reversed")]}

EFFECTS = {}


def open_account(db, owner: "text"):
    if not owner.strip():
        raise Fail("bad_owner")
    return db.insert("Account", owner=owner)


def deposit(db, account: "ref Account", amount: "int"):
    """Returns the new balance."""
    if amount <= 0:
        raise Fail("bad_amount")
    account.balance += amount
    return account.balance


def send(db, payer: "ref Account", payee: "ref Account", amount: "int"):
    """Above 100 the payee gets the money only once somebody has checked it."""
    if amount <= 0:
        raise Fail("bad_amount")
    if payer.frozen:
        raise Fail("frozen")
    if payer.balance < amount:
        raise Fail("too_little")
    payer.balance -= amount
    if amount > 100:
        return db.insert("Transfer", payer=payer, payee=payee, amount=amount, status="held")
    payee.balance += amount
    return db.insert("Transfer", payer=payer, payee=payee, amount=amount)


def approve(db, transfer: "ref Transfer"):
    if transfer.status != "held":
        raise Fail("bad_status")
    transfer.status = "done"
    transfer.payee.balance += transfer.amount


def reverse_transfer(db, transfer: "ref Transfer"):
    if transfer.status == "reversed":
        raise Fail("bad_status")
    if transfer.status == "done":
        if transfer.payee.balance < transfer.amount:
            raise Fail("too_little")
        transfer.payee.balance -= transfer.amount
    transfer.status = "reversed"
    transfer.payer.balance += transfer.amount


def freeze(db, account: "ref Account"):
    """Nothing leaves a frozen account, and what is held goes back."""
    account.frozen = True
    for t in db.all("Transfer", lambda t: t.payer == account and t.status == "held"):
        t.status = "reversed"
        account.balance += t.amount


OPERATIONS = [open_account, deposit, send, approve, reverse_transfer, freeze]
FUNCTIONS = []
