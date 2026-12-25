# Task

Write a function `order_tasks(needs: {text: [text]}) -> [text]`.

`needs` maps a task to the tasks that must be done before it. A task that only appears in such a list counts as a task too, without needs of its own. Return all tasks in an order that respects every need. Whenever several tasks could come next, the alphabetically first one does. If no order exists, fail with `cycle`.

Examples are in `tests.json`.
