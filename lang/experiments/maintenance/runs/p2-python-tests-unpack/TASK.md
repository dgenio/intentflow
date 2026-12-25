# Task

Write a function `unpack(source: text) -> text`.

`3[ab]` stands for `ababab`: a whole number followed by a part in square brackets that is repeated that many times. Parts may contain further repetitions: `2[a3[b]]c` is `abbbabbbc`. Zero repetitions give nothing. All other characters stand for themselves. Digits may only appear as a number directly in front of `[`. Fail with `bad_input` for digits elsewhere, a `[` without a number, or brackets that do not match.

Examples are in `tests.json`.
