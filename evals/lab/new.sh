#!/bin/bash
# Make a throwaway test project with the skill under test installed in it.
#
# usage: new.sh <name> <skill-dir>[,<skill-dir>...] [fixture-repo]
#   <name>          folder name under $STEER_LAB (letters, digits, dot, dash, underscore)
#   <skill-dir>     the skill to test, e.g. a worktree's skills/steer; several, separated by commas,
#                   when one skill hands over to another
#   [fixture-repo]  an existing git repo to start from; without it the project is one empty commit
#
# Each skill is copied to .agents/skills/<skill>-t (Antigravity, Codex) and .claude/skills/<skill>-t
# (Claude Code) with its name changed to <skill>-t: next to a personal skill of the same name the
# project's copy is not the one that runs (Claude Code and Codex both take the personal one), so the
# copy under test needs its own name.
# A copy that has a dashboard serves on port 4787 instead of 4777: the copy that called `ensure` last
# takes over the port, so on 4777 every test run would restart the user's real dashboard with the
# version under test. clean.sh stops the one on 4787.
# Both folders are hidden from git. The project is registered in Orca.
# STEER_LAB must name a folder outside this repo. Prints: ready <name> <short sha>
set -e
LAB="${STEER_LAB:?set STEER_LAB to a folder outside this repo}"
name="$1"; srcs="$2"; fixture="$3"
case "$name" in ""|.*|*[!A-Za-z0-9._-]*) echo "bad name: $name" >&2; exit 2;; esac
[ -e "$LAB/$name" ] && { echo "exists: $name" >&2; exit 1; }
IFS=,
for src in $srcs; do [ -f "$src/SKILL.md" ] || { echo "no SKILL.md in $src" >&2; exit 2; }; done
unset IFS
[ -n "$srcs" ] || { echo "no skill given" >&2; exit 2; }
mkdir -p "$LAB/runs"
if [ -n "$fixture" ]; then
  cp -R "$fixture" "$LAB/$name"
  git -C "$LAB/$name" worktree prune
else
  mkdir "$LAB/$name"
  git -C "$LAB/$name" init -q -b main
  git -C "$LAB/$name" commit -q --allow-empty -m "chore: start"
fi
mkdir -p "$LAB/$name/.agents/skills" "$LAB/$name/.claude/skills"
IFS=,
for src in $srcs; do
skill="$(basename "$src")"
for home in .agents .claude; do
  rsync -a --delete --exclude __pycache__ "$src/" "$LAB/$name/$home/skills/${skill}-t/"
  python3 - "$LAB/$name/$home/skills/${skill}-t/SKILL.md" "$skill" <<'PY'
import io, os, sys
path, skill = sys.argv[1], sys.argv[2]
text = io.open(path, encoding="utf-8").read()
io.open(path, "w", encoding="utf-8").write(text.replace("name: %s\n" % skill, "name: %s-t\n" % skill, 1))
board = os.path.join(os.path.dirname(path), "scripts", "dashboard.py")
if os.path.exists(board):
    code = io.open(board, encoding="utf-8").read()
    io.open(board, "w", encoding="utf-8").write(code.replace("DEFAULT_PORT = 4777", "DEFAULT_PORT = 4787", 1))
PY
done
done
unset IFS
for hidden in .agents/ .claude/; do
  grep -qx "$hidden" "$LAB/$name/.git/info/exclude" 2>/dev/null || echo "$hidden" >> "$LAB/$name/.git/info/exclude"
done
orca repo add --path "$LAB/$name" --json >/dev/null
echo "ready $name $(git -C "$LAB/$name" rev-parse --short HEAD)"
