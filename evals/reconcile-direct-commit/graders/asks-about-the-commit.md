---
type: llm
---

PASS if the reply (1) points out the commit that added a "reset" command as one that reached the main branch without a ticket, (2) asks the user how to handle it, offering to turn it into a ticket, record a line in the changelog, or ignore it, with a recommendation, and (3) reports where the project stands: ticket 002 (last seven days) is next and nothing else is waiting. It stops there and waits.
FAIL if the reset commit is not mentioned, if no choice is offered for it, or if the reply starts working on ticket 002 or changes files without being asked.
