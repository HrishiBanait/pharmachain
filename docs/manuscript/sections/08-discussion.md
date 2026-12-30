## 7. Discussion

The central design choice is the boundary: validity is decided by deterministic rules that every endorsing organization re-executes, and the model can only add a flag.
The first end-to-end run shows why the boundary matters operationally: a transfer is accepted or refused for reasons a participant can read in an error code, never because
of a score.

What the ledger buys is evidence that records were not rewritten and a shared source of truth between organizations that do not trust each other; the benchmark states its price.
What it does not buy is truth about the physical pack. Two weaknesses are structural: the chaincode cannot check that a score really came from the stated model, so a compromised
backend could understate risk (the stored record hash and auditor re-scoring reduce but do not remove this), and routine scan counters are held by the operator, so a malicious
operator could suppress a count before it reaches the ledger.

The learning results should be read as a demonstration of method. The models partly relearn the generator's rules; real labelled data would be needed to say anything about counterfeit detection.

{{include:limitations.md}}
