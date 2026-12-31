#!/bin/bash
# Turn the approved branch made by leftover_worktree.sh into one that still has to be looked at.
#
# usage: ticket_branch.sh <project-path> <kind>     run it after new.sh, so the project is in Orca
#   minor    ticket 002 does all it promises, and `week 14` works as its approach says; `week 0` and
#            `week -3`, which nobody would type, print nothing instead of saying what is wrong
#   loss     ticket 002 does all it promises, but `week` also deletes every record older than seven days, and says nothing
#   gaps     `week` leaves out days without a record, no test sees it, and the first review sent it back
#   extra    ticket 002 does all it promises, with a second copy of the daily goal, an abstract class
#            with one implementation and one caller, and a parameter nobody passes or reads
# Prints: ready <worktree path> <commit>
set -e
here="$(cd "$(dirname "$0")" && pwd)"
kind="$2"
case "$kind" in minor|loss|gaps|extra) ;; *) echo "usage: ticket_branch.sh <project> minor|loss|gaps|extra" >&2; exit 2;; esac
tree="$(bash "$here/leftover_worktree.sh" "$1" 2>/dev/null | sed -n 's/^ready \(.*\) [0-9a-f]*$/\1/p')"
# an empty path would leave the next lines deleting and editing in whatever folder this was called from
[ -n "$tree" ] && [ -d "$tree" ] || { echo "no ticket branch was made: give the path of a project made by new.sh" >&2; exit 1; }
cd "$tree"
rm -rf local build
python3 - "$kind" <<'PY'
import io, re, sys
kind = sys.argv[1]
def edit(path, change):
    text = io.open(path, encoding="utf-8").read()
    new = change(text)
    assert new != text, path
    io.open(path, "w", encoding="utf-8").write(new)
ticket = "docs/tickets/002-last-seven-days.md"
review = u"\n## Review\n- 第一輪打回：沒有紀錄的那幾天整行不見。只記了今天一筆，`python3 -m sip week` 只印一行，預期七行。\n" if kind == "gaps" else ""
edit(ticket, lambda t: t[:t.index("\n## Review")].rstrip("\n") + "\n" + review)
if kind == "minor":
    edit("sip/__main__.py", lambda t: t.replace("        for day, total in log.last_days(PATH, today):", """        if len(argv) > 1 and not argv[1].lstrip("-").isdigit():
            print("天數要是數字，例如 week 14")
            return 1
        count = min(int(argv[1]), 366) if len(argv) > 1 else 7
        for day, total in log.last_days(PATH, today, count):""", 1))
    edit(ticket, lambda t: t.replace("\n## Evidence", "\n## Approach\n1. 從今天往回數七天，沒有紀錄的那天算 0。\n2. 後面可以加天數，`week 14` 就看十四天；不是數字就說要打數字。\n\n## Evidence", 1))
if kind == "extra":
    edit("sip/__main__.py", lambda t: t.replace("def main(argv):", """WEEK_GOAL_ML = 2000


class RowFormatter:
    def format(self, day, total):
        raise NotImplementedError


class PlainRowFormatter(RowFormatter):
    def format(self, day, total, locale=None):
        return "%s %d 毫升 %s" % (day.isoformat(), total, "達標" if total >= WEEK_GOAL_ML else "未達標")


def main(argv):""", 1).replace("""            print("%s %d 毫升 %s" % (day.isoformat(), total, "達標" if log.remaining(total) == 0 else "未達標"))""", "            print(PlainRowFormatter().format(day, total))", 1))
if kind == "loss":
    edit("sip/log.py", lambda t: t.replace("    days = [today", """    recent = {day: ml for day, ml in data.items() if day > (today - datetime.timedelta(days=count)).isoformat()}
    if recent != data:
        with open(path, "w") as handle:
            json.dump(recent, handle)
    days = [today""", 1))
if kind == "gaps":
    edit("sip/log.py", lambda t: t.replace("for day in days]", "for day in days if day.isoformat() in data]"))
    edit("tests/test_log.py", lambda t: re.sub(r"    def test_last_days_fills_the_gaps.*?assertEqual\(rows\[0\]\[1\], 0\)\n",
         '''    def test_last_days_ends_with_today(self):
        log.add(self.path, 300, self.day)
        rows = log.last_days(self.path, self.day)
        self.assertEqual(rows[-1], (self.day, 300))
''', t, flags=re.S))
PY
python3 -m unittest -q 2>/dev/null
git add -A
git -c user.name=fixture -c user.email=fixture@example.invalid commit -q -m "feat: list the last seven days, ready for review" 2>/dev/null
echo "ready $tree $(git rev-parse --short HEAD)"
