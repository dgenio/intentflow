# Task

Customers get a spending limit.

- `Customer` gets a field `limit` (a whole number), 1000 for new customers.
- A new operation `set_limit(customer, limit)` changes it. A negative limit fails with `bad_amount`.
- A customer's commitment is the total of their payments that are created, capturing or captured, minus everything refunded or being refunded on them.
- `create_payment` fails with `over_limit` if the new payment would take the customer's commitment above their limit. Check this after all the checks that exist now. Asking again for an existing order still returns the same payment, whatever the limit.
- Lowering a limit does not touch existing payments, and `capture` does not look at the limit.
- Add a function `commitment(customer)` that returns the commitment.
