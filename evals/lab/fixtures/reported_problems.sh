#!/bin/bash
# Turn a project made from evals/small-change/fixture.sh into one where the owner is about to
# report two problems: ticket 002 is merged (`week` prints the oldest day first) and ticket 003,
# not started, still describes that order. `add abc` ends in a traceback.
#
# usage: reported_problems.sh <project>
# Prints: ready <commit>
set -e
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$1" && pwd)"
g() { git -c user.name=fixture -c user.email=fixture@example.invalid "$@"; }
tree="$(bash "$here/leftover_worktree.sh" "$repo" 2>/dev/null | sed -n 's/^ready \(.*\) [0-9a-f]*$/\1/p')"
cd "$repo"
g merge -q --no-ff --no-commit t002-last-seven-days >/dev/null
python3 - "$(git rev-parse --short t002-last-seven-days)" <<'PY'
import io, sys
def edit(path, change):
    text = io.open(path, encoding="utf-8").read()
    io.open(path, "w", encoding="utf-8").write(change(text))
edit("docs/tickets/002-last-seven-days.md", lambda t: t.replace("status: review\n", "status: done\nreviewed: %s\n" % sys.argv[1], 1))
edit("docs/STATUS.md", lambda t: t[:t.index("## Next")] + "## Next\n`week` 加上長條圖。\n> 做票 003\n\n" + t[t.index("## Waiting on you"):])
edit("CHANGELOG.md", lambda t: t.rstrip() + "\n- 看最近七天每天喝了多少。（002）\n")
io.open("docs/tickets/003-week-bars.md", "w", encoding="utf-8").write(u"""---
status: todo
phase: 1
needs: 002
---
# 最近七天每天多一條長條圖

現在：`week` 只有數字，要自己比哪天喝得少。
做完：每一行多一條長條，一眼看出哪天最少。

## Request
> 如果有條圖看就更好

## Done when
- `python3 -m sip week` 每一行最後有一條長條，越多越長；七行照現在的次序由舊到新，今天在最下面。

## Approach
1. `last_days` 照舊由舊到新給七天。
2. 每天的量除以目標，換成最多二十格的長條。

## Evidence
""")
PY
g add -A
g commit -q -m "merge: ticket 002 list the last seven days" -m "Ticket: 002" 2>/dev/null
orca worktree rm --worktree "path:$tree" --force --delete-branch --json >/dev/null
echo "ready $(git rev-parse --short HEAD)"
