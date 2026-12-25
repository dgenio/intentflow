# Task

Prices can change.

- A new operation `set_price(product, price)`. A price that is not positive fails with `bad_price`.
- The price of an order is fixed when the order is confirmed. Before that, its total follows the current prices. Afterwards a price change no longer touches it: not when it is shipped, not when the carrier refuses it, and not when it is cancelled.
- Everything that reports the value of an order must follow this.
