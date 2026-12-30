## 2. System design

**Actors and trust.** Five organizations share one channel: a manufacturer, a wholesaler, a distributor, a pharmacy and an auditor. Each organization's
certificates carry a `role` attribute issued by its own certificate authority; the chaincode takes the caller's organization from the membership service and its
role from that attribute, never from request arguments, and also requires the role to match the participant's registered role and the participant to be active.

**Data and custody.** A product and a batch are registered by their manufacturer. Stock is tracked per organization and batch as available, in transit, damaged
and disputed quantities, and a conservation rule requires that these always add up to the batch's initial quantity. A transfer has two phases: the sender ships
(stock moves to in transit), and the addressed recipient confirms receipt of the quantity actually received. A short delivery credits the recipient only what
arrived and records the shortfall against the sender. Routes are fixed (manufacturer to wholesaler or distributor, wholesaler to distributor, distributor to
pharmacy; pharmacies return upstream). A batch can be quarantined, recalled or expired; each blocks shipping and receiving.

**Advisory risk screening.** The backend computes features for each transfer from live history, obtains a score, stores the full assessment, and submits the
transfer together with the assessment's hash, model version and a risk band. The chaincode validates the format of these fields and records them. It derives the
review flag itself from the band and never uses any of it to accept or reject a transfer. If scoring fails the transfer still proceeds.

**Audit and anomalies.** Every request the ledger rejects is written to an append-only, hash-chained database log. Verification scans of serialized packs are
counted off-chain; only a repeated scan is written to the ledger, as a flag holding a keyed hash of the serial (never the serial itself).

**Replay protection.** Each state-changing request carries a request identifier that the chaincode accepts at most once.
