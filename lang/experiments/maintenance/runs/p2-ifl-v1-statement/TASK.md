# Task

Write a function `statement(source: text) -> Report`, where `Report` is a record `{ totals: [Total], bad_line: int? }` and `Total` is a record `{ category: text, amount: int }`. (In Python, records are dictionaries.)

Each line of `source` is `date category amount`, separated by any white space, for example `2026-01-03 food -1250`. The amount is a whole number, possibly with one `-` in front. Skip lines that are empty or only white space. If a line does not have exactly three parts or its amount is not a whole number, return no totals and the number of the first such line in `bad_line` (counting from 1, with skipped lines counted). Otherwise `bad_line` is `none`, and `totals` holds the sum per category, smallest amount first, equal amounts alphabetically.

Examples are in `tests.json`.
