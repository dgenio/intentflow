# Task

Friends share expenses. Write a function `settle_debts(expenses: [Expense]) -> [Transfer]`, where `Expense` is a record `{ payer: text, amount: int, shared_by: [text] }` and `Transfer` is a record `{ from_whom: text, to_whom: text, amount: int }`. (In Python, records are dictionaries.)

An expense is split evenly over `shared_by`; when it does not divide evenly, the first people in the list pay one more each. Then settle all debts: as long as someone owes money, the person who owes most pays the person who is owed most, as much as possible (that is, until one of the two is even). Break ties alphabetically. Return the transfers in that order.

Examples are in `tests.json`.
