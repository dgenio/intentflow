# Task

Write a function `calculate(source: text) -> int`.

It evaluates a sum such as `2 + 3 * (4 - 1)`: whole numbers, `+ - * /`, parentheses, spaces anywhere between symbols, and `-` in front of a number or parenthesis (also several times: `--2`). `*` and `/` bind tighter than `+` and `-`; equal ones go from left to right; `/` rounds down. A minus sign in front binds tightest: `-2 * 3` is `(-2) * 3`. Fail with `division_by_zero` when that happens, and with `bad_input` for anything that is not a complete sum.

Examples are in `tests.json`.
