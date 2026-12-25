# Task

Bills are also shared out by weight. Add `by_weight(total: int, weights: {text: int}) -> {text: int}`.

- Everybody first gets their exact share, `total * weight / sum of the weights`, rounded down to whole cents.
- The cents that are left go, one each, to those who lost most by the rounding down. If two lost the same, the id that
  comes first in the alphabet gets the cent first.
- The shares add up to the total. The order in which the weights are given makes no difference.
- If all weights are equal, the result is the same as that of `share_out`.
- `total` is not negative, there is at least one id, and all weights are positive.

Everything else stays as it is.
