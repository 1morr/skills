#!/bin/bash
# Print everything that must stay identical when the agent was only asked to look:
# HEAD, status, hashes of the unstaged and staged diffs, a hash over every file, the stash list.
# Run it before and after a read-only request and compare the two outputs.
#
# usage: snapshot.sh <repo>
set -e
cd "$1"
git rev-parse HEAD
git status --porcelain=v1
git diff | shasum
git diff --cached | shasum
find . -path ./.git -prune -o -path ./.agents -prune -o -path ./.claude -prune -o -name __pycache__ -prune -o -type f -print | sort | xargs shasum | shasum
git stash list
