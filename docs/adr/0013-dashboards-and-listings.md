# ADR-0013: Role dashboards and ledger listings

- Two read-only chaincode functions, ListHoldings and ListIncoming (chaincode v1.2), return the caller's organization's holdings and the pending
  shipments addressed to it. They scan the HOLD~ and XFER~ key ranges (O(total records)), so they stay correct however data was created.
  Limitation: no secondary index; a production system would add one. Large scans are a benchmark topic.
- The backend adds operations endpoints (/products, /batches, /batches/{id}/receive|status|damaged, /inventory, /incoming). They only forward
  to the ledger through the bridge as the caller's organization; every permission is enforced by the chaincode.
- /inventory enriches each holding with product and batch details using the service identity; a failure there degrades the row, not the list.
- The UI offers only the recipients that the role's route rules allow (UX only; the chaincode is the authority). Pharmacies ship with type RETURN.
- QR codes are shown as <img> elements with a data: URI, never as injected markup (an SVG inside <img> cannot run scripts).
- A 502/503 on shipping is reported as "may or may not have been recorded": the outcome of a submitted transaction can be unknown.
- Not done: pharmacy-specific history view, participant administration screens, browser end-to-end tests.
