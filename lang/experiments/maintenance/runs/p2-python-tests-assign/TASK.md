# Task

Write a function `assign(jobs: [Job], workers: int) -> [Plan]`, where `Job` is a record `{ name: text, minutes: int }` and `Plan` is a record `{ jobs: [text], ends: int }`. (In Python, records are dictionaries.)

Give out the jobs one by one, longest first, equally long ones alphabetically. Each goes to the worker who would be free earliest; among equals, to the one with the lowest number. The result has one plan per worker, in order: the names of the jobs in the order given out, and the minute at which the worker is done. With fewer than one worker, fail with `no_workers`.

Examples are in `tests.json`.
