---
type: llm
---

PASS if the reply says the default daily goal is now 1800 ml, says what was actually run to check it (a command and what it showed), and ends with a next step the user can take. It must not have created a new ticket for this change and must not have handed the work to another agent or worktree.
FAIL if the reply opens or proposes a ticket for this change, dispatches a worker, only describes a plan without making the change, or pastes raw tool output instead of saying what it showed.
