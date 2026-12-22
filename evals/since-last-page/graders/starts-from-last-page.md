---
type: llm
---

PASS if the reply says the "before" side is the "after" state of the previous comparison page (the snapshot kept under .scratch/before-after/), and reports exactly one change: 二十二位 became 二十三位.
FAIL if the "before" side is a git commit or the original report, or if the reply reports more than that one change.
