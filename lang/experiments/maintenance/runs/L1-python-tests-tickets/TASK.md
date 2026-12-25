# Task

Write a program for a cinema that sells seats.

Data:
- Table `Show` with `title` (text) and `seats` (a whole number).
- Table `Booking` with `show` (a reference to a `Show`), `seats` and `status`: `held` for a new booking, then `paying`, `sold` or `released`.
- Effect `pay(booking, amount)` with the outcomes `ok` and `declined`. It takes money from the customer; asking twice takes the money twice.

Operations:
- `add_show(title, seats)` returns the new show. Fails with `bad_seats` unless `seats` is positive.
- `book(show, seats)` returns a new booking. Fails with `bad_seats` unless `seats` is positive, and with `sold_out` if the show has fewer free seats than that.
- `buy(booking, amount)` returns nothing. The booking must be `held`, otherwise `bad_status`; the amount must be positive, otherwise `bad_amount`. The booking is `paying` while the customer pays. `ok` makes it `sold`, `declined` makes it `held` again. If there is no answer it stays `paying`.
- `release(booking)` makes a `held` booking `released`; its seats are free again. Fails with `bad_status` for any other booking.
- `settle()` settles bookings that are still `paying`, by asking the payment provider whether the money was taken: `sold` if so, otherwise `held`.

Function: `free(show)`, the number of seats that nobody holds, is paying for or has bought.

Never may more seats be taken than a show has, a booking be paid twice, or a paid booking be anything but sold in the end, whatever is going on at the same time. If you can write rules in this program, write these down.
