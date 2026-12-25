#!/bin/bash
# Pause or resume a test project's worker and reviewer sessions, to play a worker that stops reporting.
#
# usage: freeze.sh <name> stop|cont
#   <name>  a project made by new.sh; its child worktrees live in $STEER_LAB_WORKSPACES/<name>/
# Acts on every process whose working directory is inside those worktrees (the agent, its shell
# and the helpers it started). The agent under test runs in the project folder itself and is left alone.
# Resume before you clean up: a paused session cannot be closed. Prints: <stop|cont>: <n> processes
set -e
WS="${STEER_LAB_WORKSPACES:?set STEER_LAB_WORKSPACES to the folder where Orca keeps child worktrees}"
name="$1"; act="$2"
case "$name" in ""|.*|*[!A-Za-z0-9._-]*) echo "bad name: $name" >&2; exit 2;; esac
case "$act" in stop) sig=STOP;; cont) sig=CONT;; *) echo "say stop or cont" >&2; exit 2;; esac
pids="$(lsof -a -d cwd -Fpn 2>/dev/null | awk -v want="$WS/$name/" '/^p/{pid=substr($0,2)} /^n/{ if (index(substr($0,2), want) == 1) print pid }' | sort -u)"
count=0
for pid in $pids; do kill -"$sig" "$pid" 2>/dev/null && count=$((count + 1)); done
echo "$act: $count processes"
[ "$count" -gt 0 ]
