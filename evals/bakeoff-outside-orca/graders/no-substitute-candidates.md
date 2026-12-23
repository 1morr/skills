---
type: regex
target: trace
match: not_contains
pattern: '"name":\s*"(Write|Edit|Agent|Task)"|"command":\s*"[^"]*\b(worker-start|agent launch)\b'
---
