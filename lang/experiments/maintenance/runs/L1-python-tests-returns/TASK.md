# Task

Buyers can send goods back.

- A new table `Pickup` with the fields `line` (a reference to a `Line`), `qty` and `status`, which is `collecting` (for a new pickup), `collected` or `rejected`.
- A new effect `collect(pickup, qty)` with the outcomes `ok` and `refused`: the carrier fetches the goods. Asking twice sends two vans.
- A new operation `take_back(line, qty)`. The line's order must be `shipped`, otherwise it fails with `bad_status`. `qty` must be positive, otherwise `bad_quantity`. All pickups of a line together, not counting rejected ones, may not be more than the line's quantity, otherwise `too_many`. It creates a pickup and asks the carrier. When the answer is `ok` the pickup is `collected` and the goods are back on the shelf. When it is `refused` the pickup is `rejected`. It returns the pickup in every case.
- `settle` also settles pickups that are still `collecting`, by asking the carrier: `collected` if the carrier did collect, otherwise `rejected`.
- `spent` no longer counts goods that were collected.
- The rules must say what is true now.

Goods go back on the shelf exactly once, whatever else is going on at the same time.
