#!/bin/bash
# Start the agent under test in a test project and send it the first message.
#
# usage: start.sh <run> <name> <agent>:<model>[:<effort>] "<first message>"
#   <run>     a label for this conversation; its handle is written to $STEER_LAB/runs/<run>/brain.json
#   <name>    a project made by new.sh
#   <agent>   claude, codex or antigravity
#   <model>   an id `orca agent models` lists for that agent, e.g. claude:claude-sonnet-5-6
#   <effort>  defaults to medium
#   Every agent spends the user's quota with that provider.
#   Write the message the Claude Code way, "/<skill> ...". The leading "/<skill>" is sent as
#   "/<skill>-t" so the copy under test is the one invoked (see new.sh).
#   Codex only loads a skill picked from its "$" menu, so for codex the session starts empty and
#   "$<skill>-t" is typed into it, picked with Enter, then the rest of the message is typed.
#   Claude Code only runs the command when the message is a single line: a message of several
#   lines arrives as pasted text and the skill never loads. Send the command line alone here,
#   then the rest with chat.py say.
# Prints the Orca terminal handle. Talk to the run with chat.py.
set -e
LAB="${STEER_LAB:?set STEER_LAB to a folder outside this repo}"
run="$1"; name="$2"; who="$3"; msg="$4"
[ -d "$LAB/$name/.git" ] || { echo "no project: $name" >&2; exit 2; }
agent="${who%%:*}"; tail="${who#*:}"
[ "$tail" != "$who" ] || { echo "say <agent>:<model>, e.g. claude:claude-sonnet-5-6" >&2; exit 2; }
model="${tail%%:*}"; effort="medium"
[ "$model" = "$tail" ] || effort="${tail#*:}"
[ -n "$model" ] || { echo "say <agent>:<model>, e.g. claude:claude-sonnet-5-6" >&2; exit 2; }
skill="$(printf '%s' "$msg" | sed -n '1s|^/\([A-Za-z0-9-]*\).*|\1|p')"
rest="$msg"
if [ -n "$skill" ]; then
  rest="${msg#/${skill}}"
  msg="/${skill}-t${rest}"
fi
typed=""
case "$agent" in
  claude)
    case "$msg" in
      /*"
"*) echo "a slash command with more lines after it does not load the skill in Claude Code: send the command line alone, then the rest with chat.py say" >&2; exit 2 ;;
    esac
    set -- --surface terminal --prompt "$msg" ;;
  codex)
    if [ -n "$skill" ]; then typed="\$${skill}-t"; set -- --surface terminal; else set -- --surface terminal --prompt "$msg"; fi ;;
  antigravity) set -- --prompt "$msg" ;;
  *) echo "agent must be claude, codex or antigravity" >&2; exit 2 ;;
esac
mkdir -p "$LAB/runs/$run"
handle="$(orca agent launch --agent "$agent" --model "$model" --effort "$effort" "$@" --worktree "path:$LAB/$name" --json | python3 -c "
import json, sys
out = json.load(sys.stdin)['result']['outcome']
json.dump({'handle': out['handle'], 'repo': sys.argv[2], 'pane': out['paneKey'], 'agent': sys.argv[3]}, open(sys.argv[1], 'w'))
print(out['handle'])" "$LAB/runs/$run/brain.json" "$name" "$who")"
if [ -n "$typed" ]; then
  orca terminal wait --terminal "$handle" --for tui-idle --timeout-ms 60000 --json >/dev/null
  orca terminal send --terminal "$handle" --text "$typed" --json >/dev/null
  sleep 2
  orca terminal send --terminal "$handle" --enter --json >/dev/null
  sleep 1
  if [ -n "$rest" ]; then orca terminal send --terminal "$handle" --text "$rest" --json >/dev/null; fi
  orca terminal send --terminal "$handle" --enter --json >/dev/null
fi
echo "$handle"
