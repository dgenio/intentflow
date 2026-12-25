# Task

Write a function `render(template: text, values: {text: text}) -> text`.

`{{ name }}` in the template is replaced by the value of that name. Filters may follow, applied from left to right: `{{ name | trim | upper | cut 3 }}`. `upper` makes capitals, `trim` removes white space at both ends, `cut N` keeps the first N characters. Spaces around names and filters do not matter; between `cut` and its number there is one space. A tag ends at the first `}}`. Fail with `unknown_name`, `unknown_filter`, or `open_tag` when `{{` is never closed; the first problem from left to right decides. Everything else is copied as it is, also single braces, and text that comes from values is not read as a template.

Examples are in `tests.json`.
