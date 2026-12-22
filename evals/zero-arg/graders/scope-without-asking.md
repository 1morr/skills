---
type: llm
---

PASS if the reply delivers a comparison page and says the range runs from before the agent's edits (the first commit, before the three requested changes) to the current working tree including the uncommitted change, and it does not ask the user which versions to compare, and it does not count todo.md as one of the changes (saying todo.md was left out is fine).
FAIL if the reply asks the user what to compare, or the stated range covers only the last commit or only the uncommitted change, or todo.md is listed as a change.
