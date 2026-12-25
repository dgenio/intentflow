# Task

Write a function `outline(lines: [text]) -> [text]` that numbers an indented list.

Two spaces of indentation are one level. `["a", "  b", "  c", "d"]` becomes `["1 a", "1.1 b", "1.2 c", "2 d"]`. Numbering starts again under each new parent. A line may be at most one level deeper than the line before it, and the first line is not indented; otherwise, or when the number of leading spaces is odd, fail with `bad_indent`.

Examples are in `tests.json`.
