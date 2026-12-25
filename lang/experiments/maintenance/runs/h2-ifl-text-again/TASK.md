# Task

The carrier's system often gives no answer, and staff do not want to wait for `settle`. When `ship` gets no answer, it must ask the carrier again, up to three requests in total. If all of them are lost, the order stays `shipping`, as now. If it turns out that the carrier did take the order, the order is simply shipped.

An order must never be sent twice, whatever else is going on at the same time.
