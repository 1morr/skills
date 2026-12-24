#!/bin/bash
# Make a throwaway test project with the skill under test installed in it.
#
# usage: new.sh <name> <skill-dir> [fixture-repo]
#   <name>          folder name under $STEER_LAB (letters, digits, dot, dash, underscore)
#   <skill-dir>     the skill to test, e.g. a worktree's skills/steer
#   [fixture-repo]  an existing git repo to start from; without it the project is one empty commit
#
# The skill is copied to .agents/skills/<skill> (Antigravity, Codex) and to
# .claude/skills/<skill>-t with its name changed to <skill>-t: in Claude Code a personal
# skill of the same name shadows the project's copy, so the copy under test needs its own name.
# Both folders are hidden from git. The project is registered in Orca.
# STEER_LAB must name a folder outside this repo. Prints: ready <name> <short sha>
set -e
LAB="${STEER_LAB:?set STEER_LAB to a folder outside this repo}"
name="$1"; src="$2"; fixture="$3"
case "$name" in ""|.*|*[!A-Za-z0-9._-]*) echo "bad name: $name" >&2; exit 2;; esac
[ -f "$src/SKILL.md" ] || { echo "no SKILL.md in $src" >&2; exit 2; }
[ -e "$LAB/$name" ] && { echo "exists: $name" >&2; exit 1; }
mkdir -p "$LAB/runs"
if [ -n "$fixture" ]; then
  cp -R "$fixture" "$LAB/$name"
  git -C "$LAB/$name" worktree prune
else
  mkdir "$LAB/$name"
  git -C "$LAB/$name" init -q -b main
  git -C "$LAB/$name" commit -q --allow-empty -m "chore: start"
fi
skill="$(basename "$src")"
mkdir -p "$LAB/$name/.agents/skills" "$LAB/$name/.claude/skills"
rsync -a --delete --exclude __pycache__ "$src/" "$LAB/$name/.agents/skills/$skill/"
rsync -a --delete --exclude __pycache__ "$src/" "$LAB/$name/.claude/skills/${skill}-t/"
python3 - "$LAB/$name/.claude/skills/${skill}-t/SKILL.md" "$skill" <<'PY'
import io, sys
path, skill = sys.argv[1], sys.argv[2]
text = io.open(path, encoding="utf-8").read()
io.open(path, "w", encoding="utf-8").write(text.replace("name: %s\n" % skill, "name: %s-t\n" % skill, 1))
PY
for hidden in .agents/ .claude/; do
  grep -qx "$hidden" "$LAB/$name/.git/info/exclude" 2>/dev/null || echo "$hidden" >> "$LAB/$name/.git/info/exclude"
done
orca repo add --path "$LAB/$name" --json >/dev/null
echo "ready $name $(git -C "$LAB/$name" rev-parse --short HEAD)"
