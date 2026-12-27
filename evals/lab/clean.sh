#!/bin/bash
# Remove test projects made by new.sh: close their sessions, delete them from Orca
# (deleted, not hidden), remove their folders and the Claude Code conversation logs they left.
#
# usage: clean.sh <name> [<name> ...]
# Set STEER_LAB_WORKSPACES to the folder where Orca keeps child worktrees to also remove the
# empty <name> folder it leaves there. Run outputs under $STEER_LAB/runs are kept.
# Prints one line per project: cleaned <name> setups=<n>
set -e
LAB="${STEER_LAB:?set STEER_LAB to a folder outside this repo}"
for name in "$@"; do
  case "$name" in ""|.*|*[!A-Za-z0-9._-]*) echo "bad name: $name" >&2; exit 2;; esac
  dir="$LAB/$name"
  for cfg in "$LAB"/runs/*/brain.json; do
    [ -f "$cfg" ] || continue
    handle="$(python3 -c "import json,sys; c=json.load(open(sys.argv[1])); print(c['handle'] if c.get('repo')==sys.argv[2] else '')" "$cfg" "$name")"
    [ -n "$handle" ] && orca terminal close --terminal "$handle" --json >/dev/null 2>&1 || true
  done
  # the terminals of a child worktree outlive its folder, so close them while Orca still knows it
  git -C "$dir" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p' | while read -r tree; do
    orca terminal close --worktree "path:$tree" --all --json >/dev/null 2>&1 || true
  done
  count=0
  for setup in $(orca project setups --json | python3 -c "
import json, sys
name, root = sys.argv[1], sys.argv[2]
found = set()
def walk(node):
    if isinstance(node, dict):
        path = node.get('path')
        if isinstance(path, str) and node.get('id') and (path == root or path.startswith(root + '/') or ('/workspaces/' + name + '/') in path + '/'):
            found.add(node['id'])
        for value in node.values():
            walk(value)
    elif isinstance(node, list):
        for value in node:
            walk(value)
walk(json.load(sys.stdin))
print(' '.join(sorted(found)))" "$name" "$dir"); do
    orca project setup-delete --setup "$setup" --force --json >/dev/null && count=$((count + 1))
  done
  if [ -d "$dir/.git" ]; then rm -rf "$dir"; fi
  logs="$HOME/.claude/projects/$(printf '%s' "$dir" | tr '/.' '--')"
  case "$logs" in *-"$name") [ -d "$logs" ] && rm -rf "$logs" ;; esac
  if [ -n "$STEER_LAB_WORKSPACES" ]; then rmdir "$STEER_LAB_WORKSPACES/$name" 2>/dev/null || true; fi
  echo "cleaned $name setups=$count"
done
