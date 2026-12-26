#!/bin/bash
# Start the agent under test in a test project and send it the first message.
#
# usage: start.sh <run> <name> <neon|sonnet|opus> "<first message>"
#   <run>   a label for this conversation; its handle is written to $STEER_LAB/runs/<run>/brain.json
#   <name>  a project made by new.sh
#   neon runs Antigravity at medium effort. sonnet and opus run Claude Code and spend the
#   user's Claude quota; there a leading "/<skill> " in the message is sent as "/<skill>-t "
#   so the copy under test is the one invoked (see new.sh).
#   Claude Code only runs the command when the message is a single line: a message of several
#   lines arrives as pasted text and the skill never loads. Send the command line alone here,
#   then the rest with chat.py say.
# Model ids can be overridden with STEER_LAB_NEON, STEER_LAB_SONNET, STEER_LAB_OPUS.
# Prints the Orca terminal handle. Talk to the run with chat.py.
set -e
LAB="${STEER_LAB:?set STEER_LAB to a folder outside this repo}"
run="$1"; name="$2"; who="$3"; msg="$4"
[ -d "$LAB/$name/.git" ] || { echo "no project: $name" >&2; exit 2; }
mkdir -p "$LAB/runs/$run"
case "$who" in
  neon)   set -- --agent antigravity --model "${STEER_LAB_NEON:-gemini-4-neon}" --effort medium ;;
  sonnet) set -- --agent claude --model "${STEER_LAB_SONNET:-claude-sonnet-5-6}" --surface terminal ;;
  opus)   set -- --agent claude --model "${STEER_LAB_OPUS:-claude-opus-5-6}" --surface terminal ;;
  *) echo "agent must be neon, sonnet or opus" >&2; exit 2 ;;
esac
if [ "$who" != neon ]; then
  case "$msg" in
    /*"
"*) echo "a slash command with more lines after it does not load the skill in Claude Code: send the command line alone, then the rest with chat.py say" >&2; exit 2 ;;
  esac
  msg="$(printf '%s' "$msg" | python3 -c 'import re,sys; print(re.sub(r"^/([A-Za-z0-9-]+)(?=\s|$)", lambda m: "/" + m.group(1) + "-t", sys.stdin.read()), end="")')"
fi
orca agent launch "$@" --worktree "path:$LAB/$name" --prompt "$msg" --json | python3 -c "
import json, sys
out = json.load(sys.stdin)['result']['outcome']
json.dump({'handle': out['handle'], 'repo': sys.argv[2], 'pane': out['paneKey']}, open(sys.argv[1], 'w'))
print(out['handle'])" "$LAB/runs/$run/brain.json" "$name"
