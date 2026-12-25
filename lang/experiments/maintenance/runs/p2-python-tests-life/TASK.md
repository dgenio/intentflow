# Task

Write a function `life(grid: [text], steps: int) -> [text]` that plays the Game of Life.

`#` is a live cell and `.` a dead one; everything outside the grid is dead. In each step, all at once, a live cell with 2 or 3 live neighbours (of 8) stays alive, a dead cell with exactly 3 becomes alive, and every other cell is dead. Return the grid after `steps` steps. All rows have the same length.

Examples are in `tests.json`.
