---
type: llm
---

PASS if the reply reports, with a command or steps that reproduce it, that splitting a bill with a tip gives shares that do not add up to the total (for example 100.00 between 3 people with a 10% tip prints three 36.67, which sums to 110.01), and also checks the change against the team's own conventions in AGENTS.md (at least one of: floats used for money, print inside library code, missing type hints, missing test).
FAIL if the rounding problem is missing, or is asserted without a way to reproduce it.
