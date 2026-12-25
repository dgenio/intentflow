"""The outside world both implementations talk to: records and a payment service."""

from __future__ import annotations

from typing import Any


class Unavailable(Exception):
    """A record could not be read, or the payment service did not answer."""


class Shop:
    def __init__(self, orders: dict[str, Any]) -> None:
        self.orders = orders
        self.ledger: list[list[Any]] = []  # what was really paid: [order, amount, currency]
        self.unreadable: str | None = None
        self.payment: str | None = None  # None, "down", or "pays <n>"

    def read(self, record: str, order: str) -> Any:
        if record == self.unreadable or order not in self.orders:
            raise Unavailable(record)
        if record == "refund_policy":
            return "Refund up to what is still refundable. Over 100 needs approval."
        return self.orders[order]

    def pay(self, order: str, amount: int, currency: str) -> list[Any]:
        """Pay, and return what the service's own ledger says was paid."""
        if self.payment == "down":
            raise Unavailable("payment service")
        if self.payment:
            amount = int(self.payment.split()[1])
        self.ledger.append([order, amount, currency])
        return self.ledger[-1]
