# Task

Write a function `free_slots(busy: [Slot], start: int, end: int, minutes: int) -> [Slot]`, where `Slot` is a record `{ start: int, end: int }`.

`busy` holds appointments in any order; they may overlap or lie partly or wholly outside the day, which runs from `start` to `end`. Return the gaps within the day of at least `minutes`, in order. `minutes` is at least 1. (In Python, a `Slot` is a dictionary with the keys `start` and `end`.)

Examples are in `tests.json`.
