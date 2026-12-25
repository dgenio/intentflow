# Task

Write a function `columns(rows: [[text]]) -> [text]` that lays out a table as text.

Rows may be short; missing cells are empty. Every column is as wide as its longest cell, and columns are joined with `" | "`. Cells are padded with spaces: on the left in number columns, on the right in the others. A number column has at least one cell that is not empty, and all its cells are either empty or consist of digits only. Trailing spaces are kept.

Examples are in `tests.json`.
