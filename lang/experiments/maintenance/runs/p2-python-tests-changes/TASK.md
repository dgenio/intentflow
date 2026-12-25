# Task

Write a function `changes(old: [text], new: [text]) -> [text]` that shows how to turn the lines `old` into `new`.

Each result line starts with `"  "` (kept), `"- "` (removed) or `"+ "` (added), followed by the line. As many lines as possible are kept. Work from the top: if the next old and new line are equal, keep it. Otherwise remove the old line, unless adding the new line allows strictly more lines to be kept from there on.

Examples are in `tests.json`.
