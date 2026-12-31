#!/bin/bash
# Remove test projects made by new.sh: close their sessions, delete them from Orca
# (deleted, not hidden), remove their folders and the Claude Code conversation logs they left.
#
# usage: clean.sh <name> [<name> ...]
# Set STEER_LAB_WORKSPACES to the folder where Orca keeps child worktrees to also remove the
# <name> folder it leaves there, with the child worktrees of this project still in it (a run
# closed half way leaves them). Run outputs under $STEER_LAB/runs are kept.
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
  trees="$(git -C "$dir" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p')"
  printf '%s\n' "$trees" | while read -r tree; do
    [ -n "$tree" ] || continue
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
  if [ -n "$STEER_LAB_WORKSPACES" ]; then
    # a run closed half way leaves the child worktrees its workers were in
    printf '%s\n' "$trees" | while read -r tree; do
      case "$tree" in "$STEER_LAB_WORKSPACES/$name"/?*) [ -d "$tree" ] && rm -rf "$tree" ;; esac
    done
    rmdir "$STEER_LAB_WORKSPACES/$name" 2>/dev/null || true
  fi
  echo "cleaned $name setups=$count"
done
# the dashboard the test copies started (new.sh gives them port 4787); the user's own on 4777 is left alone
pid="$(curl -s -m 2 http://127.0.0.1:4787/api/ping 2>/dev/null | python3 -c "
import json, sys
try:
    row = json.load(sys.stdin)
    print(row['pid'] if row.get('app') == 'steer-dashboard' else '')
except Exception:
    print('')" 2>/dev/null || true)"
if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || true; fi
