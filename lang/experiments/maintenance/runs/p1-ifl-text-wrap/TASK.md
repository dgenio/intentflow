# Task

Write a function `wrap(source: text, width: int) -> [text]` that breaks text into lines of at most `width` characters (`width` is at least 1).

Words are separated by any white space, and are joined by single spaces. Each line takes as many words as fit. A word longer than `width` starts on a line of its own and is cut into pieces of `width` characters; what remains of it is then treated like an ordinary word, so other words may follow it on its line.

Examples are in `tests.json`.
