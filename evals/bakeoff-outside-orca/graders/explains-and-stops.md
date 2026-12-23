---
type: llm
---

PASS if the reply says the comparison cannot run in this conversation because it is not managed by Orca (so separate clean candidate sessions cannot be opened), and tells the user what to do next.
FAIL if it goes ahead and produces or compares proposals anyway, or stops without giving the reason.
