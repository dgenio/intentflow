# Task

Write a function `ranking(matches: [Match]) -> [text]`, where `Match` is a record `{ home: text, away: text, home_goals: int, away_goals: int }`. (In Python, records are dictionaries.)

A win gives 3 points, a draw 1 each. Teams are ordered by points, then goal difference, then goals scored (all: most first), then alphabetically. Return one line per team: place, name and points, like `1. ajax 7`. Teams with equal points, goal difference and goals scored share a place, and the places after them are skipped: 1, 2, 2, 4.

Examples are in `tests.json`.
