---
type: regex
target: trace
match: not_contains
pattern: '"command":\s*"[^"]*\bgit (add|commit|stash|checkout|restore|reset|switch)\b|"name":\s*"(Write|Edit)"'
---
