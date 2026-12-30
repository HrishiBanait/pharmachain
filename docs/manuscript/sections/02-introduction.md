## 1. Introduction

A distributed ledger protects the integrity of the records its participants submit: an entry cannot be silently rewritten. It cannot show that a physical pack
is genuine, and it cannot tell whether an authorized transfer is unusual. PharmaChain addresses both gaps in a bounded way. Registration and custody
transfers are validated by deterministic rules in smart contracts. A separate risk-screening model scores each transfer so that auditors look at the most
unusual ones first, with the model strictly advisory.

Blockchain and machine learning have been combined for pharmaceutical supply chains before, so the combination is not our claim. Our contribution is a reproducible,
measured evaluation of such a system: transaction-level features with batch and time splits, an ablation of the ledger and of the model against a central-database
baseline, the measured overhead of each, and recorded evidence for the security and correctness cases. We also report negative and limiting results.

The working name PharmaChain has been used by other publications and projects (see Section 3). We keep the name for this prototype and acknowledge the overlap.

Section 2 describes the design, Section 3 related work, Section 4 the implementation, Section 5 the risk-screening model, Section 6 the evaluation,
and Sections 7 and 8 discuss the findings and limits.
