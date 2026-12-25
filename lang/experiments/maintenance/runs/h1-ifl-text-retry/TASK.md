# Task

Support staff need to finish a payment whose charge was interrupted, without waiting for `reconcile`.

Add an operation `retry(payment)`:

- It applies only to a payment in status `capturing`; otherwise it fails with `bad_status`.
- If the provider has already taken the money for this payment, the payment becomes `captured` and nothing is charged again.
- Otherwise the payment's amount is charged now, and the result is handled the way `capture` handles it.
- It returns nothing.

A customer must never be charged twice for one payment, whatever else is going on at the same time.
