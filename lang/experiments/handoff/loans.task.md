# Task

Members can queue for a book.

- `reserve(member, book)` puts the member at the end of the queue for the book and returns a `ref Wait`. It fails with
  `has_it` if the member has the book now, with `waiting` if they are already in the queue, and with `available` if
  they could borrow the book at once.
- Nobody may be in too many queues at the same time: `reserve` then fails with `too_many`.
- Copies in the house are kept for the first members in the queue: with two copies in the house, the first two in the
  queue can each borrow one with `lend`, in any order. Everybody else can borrow only if there are more copies in the
  house than members in the queue; otherwise `lend` fails with `reserved` if a copy is in the house, and with `none_left` if not.
- Borrowing the book takes the member out of the queue.
- `leave(wait)` takes a member out of the queue. It fails with `not_waiting` if they are not in it any more.
- `first_in_line(book)` is a function that returns the members who can borrow a kept copy now, in the order of the queue.

Everything else stays as it is.
