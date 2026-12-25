# Task

The supplier is quick, so the shop wants to accept orders for goods it does not have yet.

- `Product` gets a field `extra` (a whole number), 0 for new products. A new operation `set_extra(product, extra)` changes it. A negative number fails with `bad_quantity`. Lowering it does not touch existing orders.
- `available(product)` is now the stock plus `extra`, minus what is reserved.
- `ship` now also fails with `out_of_stock`, after the check it has, if the shelf does not hold the goods of the order. Goods of other orders that are being shipped at that moment (status `shipping`) are not free for this one.

This deliberately changes an existing rule: more can be reserved than there is. Change the rules so that they say what is true now. The shelf still can never hold a negative number of goods, whatever is going on at the same time.
