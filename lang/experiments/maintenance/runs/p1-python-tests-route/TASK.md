# Task

Write a function `route(grid: [text]) -> int?` (the result may be `none`; `None` in Python).

Each text is a row of a map: `S` is the start, `E` the end, `#` a wall, anything else is free. Return the smallest number of steps (up, down, left, right) from `S` to `E`, or `none` if there is no way. Rows may differ in length. Without an `S`, fail with `no_start`.

Examples are in `tests.json`.
