"""Shared expenses: split each expense evenly and settle all debts."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def settle_debts(db, expenses: "[Expense]") -> "[Transfer]":
    # Net balance per person: positive = is owed money, negative = owes money.
    net = {}
    for expense in expenses:
        payer = expense["payer"]
        amount = expense["amount"]
        sharers = expense["shared_by"]
        if not sharers:
            raise ValueError("expense has nobody to share it")
        # Split evenly; the first people in the list pay one more each for the remainder.
        base, remainder = divmod(amount, len(sharers))
        for index, person in enumerate(sharers):
            share = base + (1 if index < remainder else 0)
            net[person] = net.get(person, 0) - share
        net[payer] = net.get(payer, 0) + amount

    # Repeatedly let the biggest debtor pay the biggest creditor as much as possible.
    transfers = []
    while True:
        debtors = [p for p in net if net[p] < 0]
        creditors = [p for p in net if net[p] > 0]
        if not debtors or not creditors:
            break
        debtor = min(debtors, key=lambda p: (net[p], p))      # owes most, then alphabetical
        creditor = min(creditors, key=lambda p: (-net[p], p))  # is owed most, then alphabetical
        amount = min(-net[debtor], net[creditor])
        transfers.append({"from_whom": debtor, "to_whom": creditor, "amount": amount})
        net[debtor] += amount
        net[creditor] -= amount
    return transfers


OPERATIONS = []
FUNCTIONS = [settle_debts]
