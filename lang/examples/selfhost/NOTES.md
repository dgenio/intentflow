# An interpreter for the language, in the language: results and complaints

Written against the language as it was at commit 5dd2e91. What was fixed or added because of it is marked below.

## Result

- `evaluate(source, expression)` tokenizes, parses, type-checks and runs `enum`, `record` and `fn`: every statement, expression and built-in that a `fn` can use, and `ensures`. It covers more than it needs itself.
- **It runs itself.** Three levels deep works too: real implementation > `evaluate` > `evaluate` > `evaluate` > `f(21)`.
- Not covered, refused with `outside_subset`: `table`, `effect`, `operation`, `invariant`, `law`, `ref` and `?name`. Also refused: names with non-ASCII letters (`bad_token`).
- Weaker than the original: a refusal is only a code, without a line number, and only the first problem is found. Recursion is limited to about 197 calls (original: 990) and about 39 at the second level; deeper ends as `Exhausted`, not as a wrong value.
- Checked with about 7,000 random well-typed programs (every result equal to the compiled backend) and about 11,000 mutated ones (it accepted `return` followed by a line end; fixed). The generators are not in the repository; a small mutation test is.
- Size: 1,642 lines, 1,470 without blanks and comments, 332 of them only a bracket. Parser 523, types 404, running 446. `check`: 0.4 s.
- Speed: `fib(15)` takes 0.4 ms compiled and 70 ms in `evaluate` (about 160 times slower); the second level is about 35 times slower again. Reading and checking its own source takes 1.0 s and 340,000 steps. Level 3 takes 19 s and 17 million steps, more than the fixed budget of 1 million, so it only runs from Python.

## Bugs found in the implementation

All are fixed now, with tests in `tests/` that run both backends.

1. **Wrong result, no message.** Statements that use a variable from `... ?? []` were left out of the compiled code, and `check` passed:
   `fn f(m: {text: [int]}) -> int { var n = 0; for x in m["a"] ?? [] { n += x }; return n }` gave 0 for `{"a": [1, 2, 3]}`.
2. **Wrong result.** Two variants with equal fields were equal: `circle(3) == square(3)`. Also in `distinct`, `in` and map keys.
3. **Crash that `check` allowed.** `slice(5, 0, 1)` ended in a Python `TypeError`; `str([1, 2])` gave the Python text `(1, 2)`.
4. **Python traceback from `./ifl call`** for division by zero, `xs[9] = 1` outside the list, a broken `ensures`, and too deep recursion.
5. **The two backends differed** in the order in which the fields of a record are computed, and in whether `any`, `all` and `find` stop early. One difference is left: a recursion of 400 calls gives a result when compiled and `Exhausted` in `interp.py`.
6. **Map keys in JSON.** `{true: 1}` was printed as `{"True": 1}`, which could not be read back.
7. **Accepted without a word:** `fn f(a: int, a: text)`, `R { a: 1, a: 2 }`, `[1 2]`, and assignment to a `let` if an earlier block had a `var` of that name.
8. **A comment inside brackets broke the expression:** `(a # first` + line end + `+ 1)`.

## What the language made hard, worst first

1. **A failure cannot be caught, and carries nothing but a fixed word.** An interpreter must survive the failure of the program it runs, so every evaluation returns a value that may be `stopped(...)`, followed by `if is_stopped(v) { return v }`: 26 times. For its own errors it can say `fail wrong_type`, but not on which line. Also, `fail c` with a variable `c` fails with the code "c".
2. **`match` had no default case** (now it may end with `else`). Asking one question of a value with nine variants took nine cases, and 85 places said `internal` for what cannot happen; with `else` it is 26. Ten small functions still only ask for a variant or take a value out of it. `_` is an ordinary name, so `node(_, v, _)` is refused as "already in use".
3. **No pairs and no generics.** A parser returns "what I read, and where I am": seven records (`ExprAt`, `TypeAt`, ...) that differ in one type, and six copies of the loop "items with commas up to a bracket".
4. **No `match` on texts or numbers.** `run_builtin` is 21 times `if name == "..."`.
5. **No constants.** The table of built-ins is a function, and its result has to be passed along to avoid building it again.
6. **No way to change one field of a record.** `Program { ...p, fns: x }` does not exist; I kept four variables and built the record at the end.
7. **Common words are reserved everywhere:** `call`, `by`, `desc`, `some`, `all`, `insert`. My first version failed on a parameter called `call`, my first test on one called `by`.
8. **A line cannot start with an operator**, and `if` cannot be an operand without brackets: `1 + if a then b else c` gives "expected an expression, found 'if'".
9. **A function call is not a statement**, so a check that only fails needs an unused `let ok = check(p)` or a `require check(p) else internal`.

## Tools, messages, guide

- `./ifl call` says `fails wrong_type` and nothing else, and 35 places in this program do that. I had to read local variables out of Python tracebacks. The statement and the arguments of the functions around it would have been enough. There is no trace or print.
- An error names `builtin_type/s30`, but `show` prints no ids for a text project. The line number saved me.
- The step budget is fixed and not mentioned in the guide; there is no option for `call`.
- Not in the guide, found in the source: which escapes exist, that `==` compares by content, that line ends separate items, `-=` and `*=`, `sum` being 0 and `min` `none` for no items and evaluation order.
- Undocumented second spellings that every other implementation has to copy: `else fail code`, `R { a = 1 }`, `case -> { }`, `all (x in xs: c)`.
- This example adds about 9 s to `tests/test_checking.py`, which mutates every example.

## I would add / remove

- Add, in this order: `else` in `match` (done) and `_` for unused values; a way to turn a failure into a value (`let r = try f(x)`); one value with a code (`fail bad_syntax(line)`); record update; constants.
- Remove: `str` of anything that is not a scalar or a plain variant (done); the second spellings above; reserving words that are only special in one place.

## What worked well

- 1,600 lines written from one page of guide had one syntax error and two type errors at the first `check`. The type checker found nearly every slip, with the right line.
- After that, one more fix made it run itself; that fix was bug 1, found because this checker refused what the original had dropped.
- Having to handle every variant is right for syntax trees: after adding a kind of statement, `check` names every place that must change.
- Comprehensions with `by a desc, b`, `m[k] = v` on values that never change, and `let x = e else code` are short and did what I expected every time.
- The two backends made it cheap to see which side was wrong.
