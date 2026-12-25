# Task

Write a function `csv(source: text) -> [[text]]` that reads comma-separated text into rows of cells.

Rows end with a line break; the last one may lack it. An empty line is a row with one empty cell. A cell that starts with `"` is quoted: it runs to the closing `"`, may contain commas and line breaks, and `""` inside it stands for one `"`. Text after the closing quote, up to the next comma or line break, is added to the cell as it is. A `"` later in an unquoted cell is an ordinary character. Spaces are kept. If a quote is never closed, fail with `open_quote`. Empty text has no rows.

Examples are in `tests.json`.
